# -*- coding: utf-8 -*-
"""
scripts/digitize_catalog_targets.py - Digitize undigitized R7 orgs in r7_org_catalog via run_batch.

Maps ALL disk PDFs in Reports/2025 belonging to r7_org_catalog rows where
`org_category IN (--categories) AND status = 'undigitized'`, skips explicit
non-report guidance PDFs, reports counts/pages on --dry-run, and runs local
ndlocr-lite L0 + L1 (ABR/NTA) + base.db sync via run_batch() on --execute.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import pypdfium2 as pdfium

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.base_db import sync_batch_db_to_base_db
from pipeline.cleansing import AbrGeocoderResolver
from pipeline.io_utils import configure_utf8_stdio
from pipeline.org_matching import (
    build_political_org_reconcile_key,
    extract_political_org_reconcile_keys,
    find_unique_prefix_match,
)
from run_batch import run_batch
from scripts.build_r7_org_catalog import (
    DEFAULT_CACHE_JSON,
    DEFAULT_DOWNLOAD_LIST_CSV,
    DEFAULT_REPORTS_2025_DIR,
    _pref_code_for_source,
    clean_official_org_name,
    is_non_report_pdf,
    normalize_org_key,
)

configure_utf8_stdio()


def _load_priority5_reconcile_keys(conn: sqlite3.Connection, fiscal_year: str) -> Set[str]:
    """Return normalized reconcile keys of undigitized/unlinked counterparties transacting with P1-P4."""
    tables = {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
    }
    if "core_inter_org_reconciliation" not in tables:
        return set()

    if "v_public_organizations" in tables:
        org_rows = conn.execute(
            "SELECT unique_entity_id, org_category, COALESCE(is_diet_member_related_org, 0) "
            "FROM v_public_organizations"
        ).fetchall()
    elif "core_organizations" in tables:
        org_rows = conn.execute(
            "SELECT entity_id, org_category, COALESCE(is_diet_member_related_org, 0) "
            "FROM core_organizations"
        ).fetchall()
    else:
        return set()

    pub_orgs: Dict[str, Tuple[str, int]] = {
        str(oid): (str(cat or ""), int(dm or 0))
        for oid, cat, dm in org_rows
        if oid is not None
    }
    p1_4_uids = {
        oid
        for oid, (cat, dm) in pub_orgs.items()
        if cat in ("政党", "政治資金団体", "政党の支部") or dm == 1
    }
    if not p1_4_uids:
        return set()

    keys_set: Set[str] = set()
    for s_uid, r_uid, s_name, r_name in conn.execute(
        """
        SELECT sender_unique_entity_id, receiver_unique_entity_id, sender_name, receiver_name
        FROM core_inter_org_reconciliation
        WHERE fiscal_year = ?
        """,
        (fiscal_year,),
    ).fetchall():
        su = str(s_uid or "")
        ru = str(r_uid or "")
        if su in p1_4_uids and ru and ru not in p1_4_uids and ru not in pub_orgs:
            keys_set.update(extract_political_org_reconcile_keys(str(r_name or "")))
        if ru in p1_4_uids and su and su not in p1_4_uids and su not in pub_orgs:
            keys_set.update(extract_political_org_reconcile_keys(str(s_name or "")))
    return keys_set


def resolve_target_pdfs(
    base_db: Path,
    reports_dir: Path,
    categories: List[str],
    batch_db: Optional[Path] = None,
    cache_path: Path = DEFAULT_CACHE_JSON,
    download_list_csv: Path = DEFAULT_DOWNLOAD_LIST_CSV,
    fiscal_year: str = "R7",
    diet_only: bool = False,
    fund_only: bool = False,
    priority5_only: bool = False,
) -> Dict[str, Any]:
    """Resolve all disk PDFs belonging to undigitized catalog rows in target categories (or diet_only/fund_only/priority5_only)."""
    if not base_db.is_file():
        raise FileNotFoundError(f"base.db not found: {base_db}")
    if not reports_dir.is_dir():
        raise FileNotFoundError(f"Reports directory not found: {reports_dir}")

    where_parts = ["fiscal_year = ?", "status = 'undigitized'"]
    params: List[Any] = [fiscal_year]
    if categories:
        cat_placeholders = ",".join("?" for _ in categories)
        where_parts.append(f"org_category IN ({cat_placeholders})")
        params.extend(categories)
    if diet_only:
        where_parts.append("is_diet_member_related_org = 1")
    if fund_only:
        where_parts.append("is_fund_management_org = 1")
    where_sql = " AND ".join(where_parts)

    cbase = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=30.0)
    cbase.row_factory = sqlite3.Row
    try:
        pref_rows = cbase.execute("SELECT pref_code, pref_name FROM core_prefectures").fetchall()
        pref_name_to_code = {str(r["pref_name"]): str(r["pref_code"]) for r in pref_rows}
        p5_keys: Optional[Set[str]] = (
            _load_priority5_reconcile_keys(cbase, fiscal_year) if priority5_only else None
        )
        target_rows = cbase.execute(
            f"""
            SELECT org_key, pref_code, official_org_name, org_category, pdf_count, sample_pdf_name, sample_pdf_url
            FROM r7_org_catalog
            WHERE {where_sql}
            ORDER BY org_category, pref_code, org_key
            """,
            tuple(params),
        ).fetchall()
        if p5_keys is not None:
            # Build candidate index of undigitized catalog orgs for strict unique prefix matching
            cand_tuples: List[Tuple[str, str, str]] = []
            for r in target_rows:
                okey = str(r["org_key"] or "")
                pc_r = str(r["pref_code"] or "00").zfill(2)
                for ak in extract_political_org_reconcile_keys(str(r["official_org_name"] or "")):
                    cand_tuples.append((ak, pc_r, okey))
            matched_okeys: Set[str] = set()
            for r in target_rows:
                okey = str(r["org_key"] or "")
                r_keys = extract_political_org_reconcile_keys(str(r["official_org_name"] or ""))
                if r_keys & p5_keys:
                    matched_okeys.add(okey)
            # Also allow strict unique >=9-char prefix matches from truncated P5 counterparty keys
            for pk in p5_keys:
                if len(pk) < 9:
                    continue
                hit_ok = find_unique_prefix_match(pk, cand_tuples, min_len=9)
                if hit_ok:
                    matched_okeys.add(hit_ok)
            target_rows = [r for r in target_rows if str(r["org_key"] or "") in matched_okeys]
        base_fns: Set[str] = {
            os.path.basename(str(r[0] or ""))
            for r in cbase.execute(
                """
                SELECT pf.file_path
                FROM pdf_files pf
                JOIN base_reports br ON br.report_uid = pf.report_uid
                WHERE br.fiscal_year = ?
                """,
                (fiscal_year,),
            ).fetchall()
            if r[0]
        }
    finally:
        cbase.close()

    batch_zero_fns: Set[str] = set()
    if batch_db is not None and batch_db.is_file():
        cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
        try:
            batch_zero_fns = {
                os.path.basename(str(r[0] or ""))
                for r in cbatch.execute(
                    "SELECT file_path FROM pdf_files WHERE is_zero_activity = 1"
                ).fetchall()
                if r[0]
            }
        finally:
            cbatch.close()

    org_counts_by_cat: Counter = Counter()
    target_u_keys: Dict[Tuple[str, str], str] = {}
    target_sample_fns: Dict[str, str] = {}
    for r in target_rows:
        cat = str(r["org_category"])
        pcode = str(r["pref_code"] or "00").zfill(2)
        okey = str(r["org_key"] or "")
        sfn = str(r["sample_pdf_name"] or "").strip()
        org_counts_by_cat[cat] += 1
        prefix = f"{pcode}:U:"
        if okey.startswith(prefix):
            target_u_keys[(pcode, okey[len(prefix):])] = cat
        if sfn:
            target_sample_fns[sfn] = cat

    html_by_url: Dict[str, Dict[str, str]] = {}
    html_by_pref_title: Dict[Tuple[str, str], Dict[str, str]] = {}
    if cache_path.is_file():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        for e in cache.get("entries") or []:
            u = (e.get("pdf_url") or "").strip()
            src = (e.get("source") or "").strip()
            pc = _pref_code_for_source(src)
            if u and u not in html_by_url:
                html_by_url[u] = e
            nt = normalize_org_key(clean_official_org_name(e.get("title") or ""))
            if nt and (pc, nt) not in html_by_pref_title:
                html_by_pref_title[(pc, nt)] = e

    dl_by_filename: Dict[str, Dict[str, str]] = {}
    if download_list_csv.is_file():
        with open(download_list_csv, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                fn = (row.get("保存ファイル名") or "").strip()
                if fn:
                    dl_by_filename[fn] = {
                        "url": (row.get("ダウンロードURL") or "").strip(),
                        "title": (row.get("政治団体名/リンク名") or "").strip(),
                    }

    matched_pdfs: List[str] = []
    matched_fn_set: Set[str] = set()
    pdf_counts_by_cat: Counter = Counter()
    pref_counts_by_cat: Dict[str, Counter] = {c: Counter() for c in categories}
    skipped_non_report: List[Dict[str, str]] = []
    skipped_already_in_base = 0
    skipped_already_zero = 0
    pdf_pages: Dict[str, int] = {}
    bad_pdfs: List[str] = []
    total_pages = 0

    for dp, _dns, fns in os.walk(reports_dir):
        for fn in sorted(fns):
            if not fn.lower().endswith(".pdf"):
                continue
            m_pref = re.match(r"^2025_([^_]+)_(.+)\.pdf$", fn, flags=re.IGNORECASE)
            raw_pref = m_pref.group(1) if m_pref else "総務省"
            raw_fn_org = m_pref.group(2) if m_pref else Path(fn).stem
            pref_code = "00" if raw_pref == "総務省" else pref_name_to_code.get(raw_pref, _pref_code_for_source(raw_pref))

            dl = dl_by_filename.get(fn) or {}
            pdf_url = dl.get("url") or ""
            html_entry = html_by_url.get(pdf_url) if pdf_url else None
            if html_entry is None:
                nt_fn = normalize_org_key(clean_official_org_name(dl.get("title") or raw_fn_org))
                if nt_fn:
                    html_entry = html_by_pref_title.get((pref_code, nt_fn))

            raw_html_title = (html_entry or {}).get("title") or dl.get("title") or raw_fn_org
            clean_name = clean_official_org_name(raw_html_title) or clean_official_org_name(raw_fn_org) or raw_fn_org
            norm_k = normalize_org_key(clean_name)
            u_sub = norm_k or normalize_org_key(fn)

            cat = target_u_keys.get((pref_code, u_sub)) or target_sample_fns.get(fn)
            if not cat:
                continue

            matched_fn_set.add(fn)
            if is_non_report_pdf(fn, raw_html_title, pdf_url):
                skipped_non_report.append(
                    {"category": cat, "pref_code": pref_code, "filename": fn, "title": raw_html_title, "url": pdf_url}
                )
                continue
            if fn in base_fns:
                skipped_already_in_base += 1
                continue
            if fn in batch_zero_fns:
                skipped_already_zero += 1
                continue

            full_path = os.path.abspath(os.path.join(dp, fn))
            matched_pdfs.append(full_path)
            pdf_counts_by_cat[cat] += 1
            pref_counts_by_cat.setdefault(cat, Counter())[pref_code] += 1
            try:
                doc = pdfium.PdfDocument(full_path)
                n_pages = len(doc)
                doc.close()
                pdf_pages[full_path] = n_pages
                total_pages += n_pages
            except Exception as exc:
                bad_pdfs.append(f"{full_path}: {exc}")

    missing_sample_fns = sorted(sfn for sfn in target_sample_fns if sfn not in matched_fn_set)

    return {
        "categories": categories,
        "target_orgs_total": len(target_rows),
        "org_counts_by_cat": dict(org_counts_by_cat),
        "matched_pdfs": matched_pdfs,
        "pdf_counts_by_cat": dict(pdf_counts_by_cat),
        "pref_counts_by_cat": {k: dict(v.most_common(12)) for k, v in pref_counts_by_cat.items()},
        "skipped_non_report": skipped_non_report,
        "skipped_already_in_base": skipped_already_in_base,
        "skipped_already_zero": skipped_already_zero,
        "missing_sample_fns": missing_sample_fns,
        "bad_pdfs": bad_pdfs,
        "total_pages": total_pages,
    }


def _check_batch_db_status(batch_db: Path, pdf_paths: List[str]) -> Dict[str, int]:
    if not batch_db.is_file() or not pdf_paths:
        return {"already_in_batch": 0, "pending": 0, "done": 0, "error": 0}
    target_names = {os.path.basename(p) for p in pdf_paths}
    conn = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    try:
        fn_to_fid: Dict[str, int] = {}
        for fid, fp in conn.execute("SELECT file_id, file_path FROM pdf_files").fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn in target_names:
                fn_to_fid[bn] = int(fid)
        if not fn_to_fid:
            return {"already_in_batch": 0, "pending": 0, "done": 0, "error": 0}
        fids = list(fn_to_fid.values())
        counts = Counter()
        for i in range(0, len(fids), 500):
            chunk = fids[i : i + 500]
            ph = ",".join("?" for _ in chunk)
            for st, cnt in conn.execute(
                f"SELECT status, COUNT(*) FROM page_jobs WHERE file_id IN ({ph}) GROUP BY status",
                chunk,
            ).fetchall():
                counts[str(st)] += int(cnt)
        return {
            "already_in_batch": len(fn_to_fid),
            "pending": counts["pending"],
            "done": counts["done"],
            "error": counts["error"],
            "processing": counts["processing"],
        }
    finally:
        conn.close()


def _collect_target_report_file_ids(batch_db: Path, pdf_paths: List[str]) -> Tuple[List[int], Dict[str, int]]:
    """Return batch.db file_ids for target PDFs with is_zero_activity=0 and >=1 report form (1..20)."""
    if not batch_db.is_file() or not pdf_paths:
        return [], {"matched_in_batch": 0, "zero_activity": 0, "no_report_form": 0, "selected": 0}
    target_names = {os.path.basename(p) for p in pdf_paths}
    conn = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    try:
        rows = conn.execute(
            """
            SELECT
                pf.file_id,
                pf.file_path,
                pf.is_zero_activity,
                SUM(CASE WHEN pj.detected_form_no BETWEEN 1 AND 20 THEN 1 ELSE 0 END) AS form_cnt
            FROM pdf_files pf
            LEFT JOIN page_jobs pj ON pj.file_id = pf.file_id
            GROUP BY pf.file_id, pf.file_path, pf.is_zero_activity
            ORDER BY pf.file_id
            """
        ).fetchall()
    finally:
        conn.close()

    selected: List[int] = []
    matched = 0
    zero_cnt = 0
    no_form_cnt = 0
    for fid, fp, is_z, form_cnt in rows:
        bn = os.path.basename(str(fp or ""))
        if bn not in target_names:
            continue
        matched += 1
        if int(is_z or 0) == 1:
            zero_cnt += 1
            continue
        if int(form_cnt or 0) == 0:
            no_form_cnt += 1
            continue
        selected.append(int(fid))
    return selected, {
        "matched_in_batch": matched,
        "zero_activity": zero_cnt,
        "no_report_form": no_form_cnt,
        "selected": len(selected),
    }


def _run_differential_base_sync(
    batch_db: Path,
    base_db: Path,
    target_pdfs: List[str],
    commit_batch_size: int,
) -> Dict[str, Any]:
    """Differentially sync only newly completed target report PDFs from batch.db to base.db."""
    file_ids, sel_stats = _collect_target_report_file_ids(batch_db, target_pdfs)
    print(f"[SYNC-SELECT] {sel_stats}", flush=True)
    if not file_ids:
        return {"selected": sel_stats, "sync_stats": None}
    resolver = AbrGeocoderResolver(mode="rest")
    resolver.preflight_check()
    try:
        t0 = time.perf_counter()
        sync_stats = sync_batch_db_to_base_db(
            batch_db_path=str(batch_db),
            base_db_path=str(base_db),
            ocr_engine=None,
            address_resolver=resolver,
            skip_zero_activity=True,
            commit_batch_size=commit_batch_size,
            only_file_ids=file_ids,
            allow_pdf_fallback=False,
        )
        elapsed = max(0.01, time.perf_counter() - t0)
        print(
            f"[DIFF-SYNC] elapsed_s={elapsed:.2f} reports={sync_stats.get('reports', 0)} "
            f"files={sync_stats.get('files', 0)} fixed_forms={sync_stats.get('fixed_forms', 0)} "
            f"detail_rows={sync_stats.get('detail_rows', 0)} commits={sync_stats.get('commits', 0)}",
            flush=True,
        )
        return {"selected": sel_stats, "sync_stats": sync_stats, "elapsed_s": round(elapsed, 2)}
    finally:
        resolver.close()


def _update_catalog_status_for_pdfs(
    base_db: Path,
    batch_db: Path,
    target_pdfs: List[str],
    fiscal_year: str = "R7",
) -> Dict[str, int]:
    """Update r7_org_catalog status for newly processed target PDFs in 50-row commits."""
    if not target_pdfs:
        return {"digitized": 0, "zero_excluded": 0, "non_report": 0}
    target_fns = {os.path.basename(p) for p in target_pdfs}
    cbase = sqlite3.connect(str(base_db), timeout=60.0)
    cbase.execute("PRAGMA journal_mode=WAL")
    cbase.execute("PRAGMA busy_timeout=60000")
    cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    stats = {"digitized": 0, "zero_excluded": 0, "non_report": 0}
    try:
        base_by_fn: Dict[str, Tuple[int, str]] = {}
        for ruid, fy_raw, fp in cbase.execute(
            "SELECT br.report_uid, br.fiscal_year, pf.file_path FROM base_reports br JOIN pdf_files pf ON pf.report_uid = br.report_uid"
        ).fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn in target_fns:
                base_by_fn[bn] = (int(ruid), str(fy_raw or ""))
        batch_by_fn: Dict[str, Tuple[int, int]] = {}
        for fp, is_z, form_cnt in cbatch.execute(
            """
            SELECT pf.file_path, pf.is_zero_activity,
                   SUM(CASE WHEN pj.detected_form_no BETWEEN 1 AND 20 THEN 1 ELSE 0 END)
            FROM pdf_files pf
            LEFT JOIN page_jobs pj ON pj.file_id = pf.file_id
            GROUP BY pf.file_id, pf.file_path, pf.is_zero_activity
            """
        ).fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn in target_fns:
                batch_by_fn[bn] = (int(is_z or 0), int(form_cnt or 0))

        updates: List[Tuple[str, Optional[int], str, str]] = []
        for ok, sfn in cbase.execute(
            "SELECT org_key, sample_pdf_name FROM r7_org_catalog WHERE fiscal_year = ? AND status = 'undigitized'",
            (fiscal_year,),
        ).fetchall():
            bn = os.path.basename(str(sfn or ""))
            if bn not in target_fns:
                continue
            b_hit = base_by_fn.get(bn)
            if b_hit is not None:
                ruid, fy_val = b_hit
                if fy_val == fiscal_year:
                    updates.append(("digitized", ruid, fiscal_year, str(ok)))
                    stats["digitized"] += 1
                else:
                    updates.append(("non_report", None, fiscal_year, str(ok)))
                    stats["non_report"] += 1
            elif bn in batch_by_fn:
                is_z, form_cnt = batch_by_fn[bn]
                if is_z == 1:
                    updates.append(("zero_excluded", None, fiscal_year, str(ok)))
                    stats["zero_excluded"] += 1
                elif form_cnt == 0:
                    updates.append(("non_report", None, fiscal_year, str(ok)))
                    stats["non_report"] += 1

        for i in range(0, len(updates), 50):
            with cbase:
                cbase.executemany(
                    "UPDATE r7_org_catalog SET status = ?, report_uid = ? WHERE fiscal_year = ? AND org_key = ?",
                    updates[i : i + 50],
                )
        return stats
    finally:
        cbatch.close()
        cbase.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Digitize undigitized R7 orgs from r7_org_catalog via run_batch.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--batch-db", default=str(pf_paths.get_default_batch_db()))
    parser.add_argument("--reports-dir", default=str(DEFAULT_REPORTS_2025_DIR))
    parser.add_argument("--categories", default=None, help="Comma-separated org_category filter (default: 政党の支部,未判定; omitted when --diet-only or --fund-only)")
    parser.add_argument("--diet-only", action="store_true", help="Filter r7_org_catalog rows to is_diet_member_related_org = 1")
    parser.add_argument("--fund-only", action="store_true", help="Filter r7_org_catalog rows to is_fund_management_org = 1")
    parser.add_argument(
        "--priority5-only",
        action="store_true",
        help="Filter r7_org_catalog rows to undigitized counterparties transacting with Priority 1-4 orgs",
    )
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--device", default="auto", choices=["auto", "npu", "gpu", "cpu"])
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--commit-batch-size", type=int, default=50)
    parser.add_argument("--limit", type=int, default=None, help="Maximum pending pages to process in this run")
    parser.add_argument("--skip-postprocess", action="store_true", help="Skip L1 enrich/postprocess in this run")
    parser.add_argument("--no-base-sync", action="store_true", help="Skip syncing batch.db to base.db in this run")
    parser.add_argument("--sync-only", action="store_true", help="Skip OCR/enrich and run differential base.db sync only")
    parser.add_argument("--no-son2-zero-skip", action="store_true")
    parser.add_argument("--update-catalog", action="store_true", help="Update r7_org_catalog status for processed target PDFs")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    if args.categories is None:
        categories = [] if (args.diet_only or args.fund_only or args.priority5_only) else ["政党の支部", "未判定"]
    else:
        categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    if not categories and not (args.diet_only or args.fund_only or args.priority5_only):
        raise ValueError("--categories must not be empty unless --diet-only, --fund-only, or --priority5-only is specified")

    base_db = Path(args.base_db)
    batch_db = Path(args.batch_db)
    reports_dir = Path(args.reports_dir)

    res = resolve_target_pdfs(
        base_db=base_db,
        reports_dir=reports_dir,
        categories=categories,
        batch_db=batch_db,
        diet_only=args.diet_only,
        fund_only=args.fund_only,
        priority5_only=args.priority5_only,
    )
    batch_status = _check_batch_db_status(batch_db, res["matched_pdfs"])

    print(
        f"[PLAN] categories={categories or 'ALL'} diet_only={args.diet_only} "
        f"fund_only={args.fund_only} priority5_only={args.priority5_only}"
    )
    print(f"[PLAN] target_orgs={res['target_orgs_total']} by_cat={res['org_counts_by_cat']}")
    print(f"[PLAN] matched_pdfs={len(res['matched_pdfs'])} by_cat={res['pdf_counts_by_cat']} total_pages={res['total_pages']:,}")
    print(f"[PLAN] pref_top_by_cat={res['pref_counts_by_cat']}")
    print(
        f"[PLAN] skipped_non_report={len(res['skipped_non_report'])} "
        f"skipped_already_in_base={res['skipped_already_in_base']} "
        f"skipped_already_zero={res['skipped_already_zero']}"
    )
    for item in res["skipped_non_report"]:
        print(f"  [SKIP-NON-REPORT] {item['category']} pref={item['pref_code']} {item['filename']} title={item['title']!r}")
    print(f"[PLAN] missing_sample_fns={len(res['missing_sample_fns'])} bad_pdfs={len(res['bad_pdfs'])}")
    if res["missing_sample_fns"]:
        print("  missing sample:", res["missing_sample_fns"][:10])
    if res["bad_pdfs"]:
        print("  bad pdfs:", res["bad_pdfs"][:10])
    print(f"[BATCH] existing_status={batch_status}")

    if args.sync_only:
        sync_res = _run_differential_base_sync(
            batch_db=batch_db,
            base_db=base_db,
            target_pdfs=res["matched_pdfs"],
            commit_batch_size=args.commit_batch_size,
        )
        print(f"[DONE] sync_only={json.dumps(sync_res, ensure_ascii=False)}")
        return

    if not args.execute or args.dry_run:
        print("[DRY-RUN] Exiting without running OCR.")
        return

    if not res["matched_pdfs"]:
        print("[EXECUTE] No target PDFs to process.")
        return

    print(
        f"[EXECUTE] Starting run_batch: pdfs={len(res['matched_pdfs'])} "
        f"workers={args.workers} device={args.device} dpi={args.dpi} "
        f"limit={args.limit} skip_postprocess={args.skip_postprocess} "
        f"base_sync={not args.no_base_sync} "
        f"commit_batch_size={args.commit_batch_size} son2_zero_skip={not args.no_son2_zero_skip}",
        flush=True,
    )
    t0 = time.perf_counter()
    summary = run_batch(
        pdf_list=res["matched_pdfs"],
        db_path=str(batch_db),
        base_db_path=None,
        workers=max(1, int(args.workers)),
        device=args.device,
        dpi=args.dpi,
        limit=args.limit,
        skip_postprocess=args.skip_postprocess,
        son2_zero_skip=not args.no_son2_zero_skip,
        commit_batch_size=args.commit_batch_size,
        retry_errors=True,
    )
    elapsed = max(0.01, time.perf_counter() - t0)
    proc_now = int(summary.get("processed_in_run", 0))
    rate = proc_now / elapsed
    print(
        f"[BENCH] workers={args.workers} device={args.device} processed_now={proc_now} "
        f"elapsed_s={elapsed:.2f} overall_rate_ps={rate:.2f}"
    )
    if not args.no_base_sync and not summary.get("interrupted"):
        summary["diff_sync"] = _run_differential_base_sync(
            batch_db=batch_db,
            base_db=base_db,
            target_pdfs=res["matched_pdfs"],
            commit_batch_size=args.commit_batch_size,
        )
    if args.update_catalog and not summary.get("interrupted"):
        summary["catalog_update"] = _update_catalog_status_for_pdfs(
            base_db=base_db,
            batch_db=batch_db,
            target_pdfs=res["matched_pdfs"],
            fiscal_year="R7",
        )
        print(f"[CATALOG-UPDATE] {summary['catalog_update']}", flush=True)
    print(f"[DONE] summary={json.dumps(summary, ensure_ascii=False)}")
    if summary.get("interrupted"):
        sys.exit(130)


if __name__ == "__main__":
    main()
