# -*- coding: utf-8 -*-
"""
scripts/ocr_and_register_dissolution_r7.py - Phase 3.5: Local OCR + strict R7 政治資金収支報告書 catalog registration.

Strictly rejects:
- 政党交付金使途等報告書 (/SK202, /KSS-, page-1 第8号様式 / 使途)
- Non-R7 Soumu dissolution releases (SD20261127 [R8-only], SD20251114/0829/0530/0228 [R2-R6])
- Explicit R8-only / R1-R6-only reports (checked against metadata, cover raw_text, AND extracted_rows dates)

Strips `^解散_` from base_reports.org_name_listed before registering genuine R7 reports into r7_org_catalog.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.base_db import sync_batch_db_to_base_db
from pipeline.cleansing import AbrGeocoderResolver
from pipeline.io_utils import configure_utf8_stdio
from pipeline.org_matching import clean_listed_org_name
from run_batch import run_batch
from scripts.build_r7_org_catalog import _pref_code_for_source, normalize_org_key

configure_utf8_stdio()

DEFAULT_DISS_DIR = REPO_ROOT / "Reports" / "2025"  # Consolidated by year (Drop 236)
DEFAULT_MANIFEST_JSON = pf_paths.get_phase1_refresh_dir() / "r7_dissolution_manifest.json"
_PARTY_WORDS = (
    "自由民主党", "立憲民主党", "公明党", "日本共産党", "国民民主党",
    "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "日本保守党",
)
_EXCLUDED_SOUMU_URL_PAT = re.compile(
    r"(?:/SK202|/KSS-|SD20261127|SD20251114|SD20250829|SD20250530|SD20250228|政党交付金使途等報告書)",
    re.IGNORECASE,
)
_SHITO_COVER_PAT = re.compile(r"(?:第\s*8\s*号[様樣]式|使\s*途\s*(?:等|報|朝|位|笙)|政党交付金使途)")
_R8_META_PAT = re.compile(r"(?:令和\s*8\s*年分|\(R8\)|08kaisan|kaisan08)", re.IGNORECASE)
_R1_6_META_PAT = re.compile(r"(?:令和\s*[1-6]\s*年\s*[~〜～]\s*令和\s*[1-6]\s*年分|令和\s*[1-6]\s*年分)", re.IGNORECASE)
_COVER_R8_PAT = re.compile(r"令和\s*[8８]\s*年\s*分")
_COVER_R7_PAT = re.compile(r"令和\s*[7７]\s*年\s*分")
_COVER_R1_6_PAT = re.compile(r"令和\s*[1-6１-６]\s*年\s*分")
_DATE_R7_PAT = re.compile(r"(?:^|[^0-9])(?:R0?7|令和\s*7|2025)[./\-年]")
_DATE_PRIOR_PAT = re.compile(r"(?:^|[^0-9])(?:R0?[1-6]|令和\s*[1-6]|2019|202[0-4])[./\-年]")


def _classify_dissolution_pdf(
    bn: str,
    meta: Dict[str, Any],
    cover_json: str,
    row_dates: List[str],
) -> Tuple[bool, str]:
    """Return (is_genuine_r7_shushi, reason_code)."""
    pt = str(meta.get("page_title") or "")
    pu = str(meta.get("pdf_url") or "")
    if _EXCLUDED_SOUMU_URL_PAT.search(f"{pt} {pu}"):
        return False, "excluded_shito_or_non_r7_url"

    cover_rt = ""
    if cover_json:
        try:
            d = json.loads(cover_json)
            cover_rt = " ".join(str(d.get(k) or "") for k in ("raw_text", "fiscal_year_label", "title"))
        except json.JSONDecodeError:
            pass

    if _SHITO_COVER_PAT.search(cover_rt):
        return False, "excluded_shito_cover"
    if _R8_META_PAT.search(f"{pt} {pu} {bn}") and not re.search(r"令和\s*7\s*年|R0?7|07kaisan", f"{pt} {pu}"):
        return False, "excluded_r8_meta"
    if _R1_6_META_PAT.search(pt) and not re.search(r"令和\s*7\s*年", pt):
        return False, "excluded_r1_6_meta"
    if _COVER_R8_PAT.search(cover_rt) and not _COVER_R7_PAT.search(cover_rt):
        return False, "excluded_r8_cover"
    if _COVER_R1_6_PAT.search(cover_rt) and not _COVER_R7_PAT.search(cover_rt):
        return False, "excluded_r1_6_cover"

    # Mixed-year pages check: inspect extracted_rows transaction dates
    r7_cnt = sum(1 for dt in row_dates if _DATE_R7_PAT.search(dt))
    pr_cnt = sum(1 for dt in row_dates if _DATE_PRIOR_PAT.search(dt))
    if pr_cnt > 0 and r7_cnt == 0:
        return False, "excluded_prior_dates_only"

    return True, "ok_r7_shushi"


def _sync_and_register(
    base_db: Path,
    batch_db: Path,
    pdf_paths: List[str],
    meta_by_fn: Dict[str, Dict[str, Any]],
    commit_batch_size: int = 50,
    fiscal_year: str = "R7",
) -> Dict[str, Any]:
    target_fns = {os.path.basename(p) for p in pdf_paths}
    cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    try:
        batch_rows = cbatch.execute(
            """
            SELECT pf.file_id, pf.file_path, pf.is_zero_activity,
                   SUM(CASE WHEN pj.detected_form_no BETWEEN 1 AND 20 THEN 1 ELSE 0 END) AS form_cnt
            FROM pdf_files pf
            LEFT JOIN page_jobs pj ON pj.file_id = pf.file_id
            GROUP BY pf.file_id, pf.file_path, pf.is_zero_activity
            ORDER BY pf.file_id
            """
        ).fetchall()
        cover_json_by_fid: Dict[int, str] = {
            int(fid): str(sj or "")
            for fid, sj in cbatch.execute(
                "SELECT file_id, structured_json FROM page_jobs WHERE detected_form_no = 1 AND structured_json IS NOT NULL"
            ).fetchall()
        }
        target_fids = [int(fid) for fid, fp, _iz, _fc in batch_rows if os.path.basename(str(fp or "")) in target_fns]
        dates_by_fid: Dict[int, List[str]] = {}
        for i in range(0, len(target_fids), 200):
            ch = target_fids[i : i + 200]
            ph = ",".join("?" for _ in ch)
            for fid, dt in cbatch.execute(
                f"""
                SELECT pj.file_id, COALESCE(er.date_str, '')
                FROM extracted_rows er
                JOIN page_jobs pj ON pj.job_id = er.job_id
                WHERE pj.file_id IN ({ph}) AND COALESCE(er.date_str, '') != ''
                """,
                ch,
            ).fetchall():
                dates_by_fid.setdefault(int(fid), []).append(str(dt))
    finally:
        cbatch.close()

    reasons = Counter()
    active_fids: List[int] = []
    zero_fns: Set[str] = set()
    for fid, fp, is_z, form_cnt in batch_rows:
        bn = os.path.basename(str(fp or ""))
        if bn not in target_fns:
            continue
        ok, reason = _classify_dissolution_pdf(
            bn,
            meta_by_fn.get(bn) or {},
            cover_json_by_fid.get(int(fid), ""),
            dates_by_fid.get(int(fid), []),
        )
        reasons[reason] += 1
        if not ok:
            continue
        if int(is_z or 0) == 1:
            zero_fns.add(bn)
        elif int(form_cnt or 0) > 0:
            active_fids.append(int(fid))

    print(f"[DISS-FILTER] {dict(reasons)} active_fids={len(active_fids)} zero_fns={len(zero_fns)}", flush=True)

    sync_stats: Dict[str, Any] = {}
    if active_fids:
        resolver = AbrGeocoderResolver(mode="rest")
        resolver.preflight_check()
        try:
            sync_stats = sync_batch_db_to_base_db(
                batch_db_path=str(batch_db),
                base_db_path=str(base_db),
                ocr_engine=None,
                address_resolver=resolver,
                skip_zero_activity=True,
                commit_batch_size=commit_batch_size,
                only_file_ids=active_fids,
                allow_pdf_fallback=False,
            )
        finally:
            resolver.close()

    # Strip `^解散_` from base_reports.org_name_listed and register into r7_org_catalog
    cbase = sqlite3.connect(str(base_db), timeout=60.0)
    cbase.execute("PRAGMA journal_mode=WAL")
    cbase.execute("PRAGMA busy_timeout=60000")
    reg_counts = Counter()
    cleaned_names = 0
    try:
        cols = {str(r[1]) for r in cbase.execute("PRAGMA table_info(r7_org_catalog)").fetchall()}
        existing_keys = {
            (str(pc).zfill(2), str(ok))
            for pc, ok in cbase.execute(
                "SELECT pref_code, org_key FROM r7_org_catalog WHERE fiscal_year = ?",
                (fiscal_year,),
            ).fetchall()
        }
        existing_fns = {
            str(fn)
            for (fn,) in cbase.execute(
                "SELECT sample_pdf_name FROM r7_org_catalog WHERE fiscal_year = ? AND COALESCE(sample_pdf_name, '') != ''",
                (fiscal_year,),
            ).fetchall()
        }
        base_by_fn: Dict[str, Tuple[int, str, str, str, int, int, str]] = {}
        name_fixes: List[Tuple[str, int]] = []
        url_fixes: List[Tuple[str, int]] = []
        for ruid, fy_val, pc, nm, fid_pf, fp, spu, is_fund_c, is_diet_c, cat_c in cbase.execute(
            """
            SELECT br.report_uid, br.fiscal_year, br.pref_code, br.org_name_listed,
                   pf.file_id, pf.file_path, COALESCE(pf.source_pdf_url, ''),
                   COALESCE(co.is_fund_management_org, 0),
                   COALESCE(co.is_diet_member_related_org, 0),
                   COALESCE(co.org_category, '')
            FROM base_reports br
            JOIN pdf_files pf ON pf.report_uid = br.report_uid
            LEFT JOIN core_reports cr ON cr.report_uid = br.report_uid
            LEFT JOIN core_organizations co ON co.entity_id = COALESCE(cr.org_entity_id, br.org_entity_id)
            """
        ).fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn not in target_fns:
                continue
            nm_s = str(nm or "")
            nm_clean = clean_listed_org_name(nm_s) or nm_s
            if nm_s.startswith("解散_") and nm_clean and nm_clean != nm_s:
                name_fixes.append((nm_clean, int(ruid)))
            meta_url = str((meta_by_fn.get(bn) or {}).get("pdf_url") or "").strip()
            if not str(spu or "").strip().startswith(("http://", "https://")) and meta_url.startswith(("http://", "https://")):
                url_fixes.append((meta_url, int(fid_pf)))
            base_by_fn[bn] = (int(ruid), str(fy_val or ""), str(pc or "00").zfill(2), nm_clean, int(is_fund_c or 0), int(is_diet_c or 0), str(cat_c or ""))

        if name_fixes:
            for i in range(0, len(name_fixes), 50):
                with cbase:
                    cbase.executemany(
                        "UPDATE base_reports SET org_name_listed = ? WHERE report_uid = ?",
                        name_fixes[i : i + 50],
                    )
                cleaned_names += len(name_fixes[i : i + 50])
        if url_fixes:
            for i in range(0, len(url_fixes), 50):
                with cbase:
                    cbase.executemany(
                        "UPDATE pdf_files SET source_pdf_url = ? WHERE file_id = ?",
                        url_fixes[i : i + 50],
                    )

        rows_to_insert: List[Dict[str, Any]] = []
        for p in pdf_paths:
            bn = os.path.basename(p)
            if bn in existing_fns:
                reg_counts["skipped_existing_fn"] += 1
                continue
            m = meta_by_fn.get(bn) or {}
            status = ""
            ruid_out: Optional[int] = None
            pc = str(m.get("pref_code") or "").zfill(2)
            if not pc or pc == "00":
                m_pref = re.match(r"^2025_([^_]+)_", bn)
                if m_pref:
                    pc = _pref_code_for_source(m_pref.group(1))
            org_nm = clean_listed_org_name(str(m.get("title") or ""))
            if not org_nm:
                m_nm = re.match(r"^2025_[^_]+_解散_(.+)\.pdf$", bn)
                org_nm = clean_listed_org_name(m_nm.group(1)) if m_nm else Path(bn).stem

            is_fund_val = 0
            is_diet_val = 0
            cat_base = ""
            if bn in base_by_fn:
                ruid_b, fy_b, pc_b, nm_b, is_fund_val, is_diet_val, cat_base = base_by_fn[bn]
                if fy_b != fiscal_year:
                    reg_counts[f"skipped_fy_{fy_b or 'unknown'}"] += 1
                    continue
                status = "digitized"
                ruid_out = ruid_b
                if pc_b:
                    pc = pc_b
                if not org_nm:
                    org_nm = clean_listed_org_name(nm_b) or nm_b
            elif bn in zero_fns:
                status = "zero_excluded"
                ruid_out = None
            else:
                reg_counts["skipped_filtered_or_unsynced"] += 1
                continue

            nk = normalize_org_key(org_nm)
            if not nk:
                reg_counts["skipped_empty_key"] += 1
                continue
            okey = f"{pc}:DISS:{nk}"
            if (pc, okey) in existing_keys or (pc, f"{pc}:U:{nk}") in existing_keys:
                reg_counts["skipped_existing_key"] += 1
                continue
            cat = cat_base if cat_base in ("政党", "政治資金団体", "政党の支部", "その他の政治団体") else (
                "政党の支部" if ("支部" in org_nm and any(pw in org_nm for pw in _PARTY_WORDS)) else "その他の政治団体"
            )
            rows_to_insert.append(
                {
                    "fiscal_year": fiscal_year,
                    "org_key": okey,
                    "pref_code": pc,
                    "official_org_name": org_nm,
                    "org_category": cat,
                    "is_fund_management_org": is_fund_val,
                    "is_diet_member_related_org": is_diet_val,
                    "category_source": "dissolution_r7",
                    "status": status,
                    "report_uid": ruid_out,
                    "pdf_count": 1,
                    "sample_pdf_name": bn,
                    "sample_pdf_url": str(m.get("pdf_url") or ""),
                    "sample_page_url": str(m.get("page_url") or ""),
                }
            )
            existing_keys.add((pc, okey))
            existing_fns.add(bn)
            reg_counts[f"inserted_{status}"] += 1

        if rows_to_insert:
            use_cols = [c for c in rows_to_insert[0].keys() if c in cols]
            ph = ",".join("?" for _ in use_cols)
            sql = f"INSERT OR IGNORE INTO r7_org_catalog ({','.join(use_cols)}) VALUES ({ph})"
            for i in range(0, len(rows_to_insert), 50):
                chunk = [tuple(r[c] for c in use_cols) for r in rows_to_insert[i : i + 50]]
                with cbase:
                    cbase.executemany(sql, chunk)
    finally:
        cbase.close()

    return {
        "filter_reasons": dict(reasons),
        "active_fids": len(active_fids),
        "zero_fns": len(zero_fns),
        "cleaned_diss_names": cleaned_names,
        "sync_stats": sync_stats,
        "catalog_counts": dict(reg_counts),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="OCR downloaded R7 dissolution PDFs and register confirmed R7 rows.")
    parser.add_argument("--diss-dir", default=str(DEFAULT_DISS_DIR))
    parser.add_argument("--pdf-list-json", default="", help="Optional JSON array of PDF paths to process instead of globbing --diss-dir")
    parser.add_argument("--manifest-json", default=str(DEFAULT_MANIFEST_JSON))
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--batch-db", default=str(pf_paths.get_default_batch_db()))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--device", default="auto", choices=["auto", "npu", "gpu", "cpu"])
    parser.add_argument("--commit-batch-size", type=int, default=50)
    parser.add_argument("--sync-only", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    if args.pdf_list_json:
        pdf_paths = [str(Path(p).resolve()) for p in json.loads(Path(args.pdf_list_json).read_text(encoding="utf-8"))]
    else:
        diss_dir = Path(args.diss_dir)
        pdf_paths = sorted(str(p.resolve()) for p in diss_dir.glob("*.pdf"))
    meta_by_fn: Dict[str, Dict[str, Any]] = {}
    if Path(args.manifest_json).is_file():
        m = json.loads(Path(args.manifest_json).read_text(encoding="utf-8"))
        for d in m.get("downloaded") or []:
            fn = str(d.get("filename") or "")
            if fn:
                meta_by_fn[fn] = d
    print(f"[DISS-OCR] pdf_paths={len(pdf_paths)} meta_entries={len(meta_by_fn)}", flush=True)
    if not pdf_paths:
        print("[DISS-OCR] Nothing to process.")
        return

    if args.sync_only:
        res = _sync_and_register(Path(args.base_db), Path(args.batch_db), pdf_paths, meta_by_fn, args.commit_batch_size)
        print(f"[DISS-DONE] {json.dumps(res, ensure_ascii=False)}")
        return

    if not args.execute:
        print("[DRY-RUN] Pass --execute to run local OCR + sync + catalog registration.")
        return

    t0 = time.perf_counter()
    summary = run_batch(
        pdf_list=pdf_paths,
        db_path=str(args.batch_db),
        base_db_path=None,
        workers=max(1, int(args.workers)),
        device=args.device,
        son2_zero_skip=True,
        commit_batch_size=args.commit_batch_size,
        retry_errors=True,
    )
    elapsed = time.perf_counter() - t0
    print(f"[DISS-OCR-DONE] elapsed_s={elapsed:.1f} summary={json.dumps(summary, ensure_ascii=False)}", flush=True)
    res = _sync_and_register(Path(args.base_db), Path(args.batch_db), pdf_paths, meta_by_fn, args.commit_batch_size)
    print(f"[DISS-SYNC-REG] {json.dumps(res, ensure_ascii=False)}", flush=True)


if __name__ == "__main__":
    main()
