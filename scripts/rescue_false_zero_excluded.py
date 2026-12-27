# -*- coding: utf-8 -*-
"""
scripts/rescue_false_zero_excluded.py - Phase 0: 偽 0円除外 (is_zero_activity=1) 疑義団体の全頁再 OCR 救済スクリプト

対象集合（和集合）:
1. r7_org_catalog.status='zero_excluded' のうち batch.db pdf_files.total_pages >= 6 頁
2. r7_org_catalog.status='zero_excluded' のうち旧 raw_text を現行 parse_son2_summary_structured() で再パースすると正金額が出るもの
3. r7_org_catalog.status='zero_excluded' のうち P1〜P4 取引先（P5）に一致するもの（pref_code 衝突・支店番号誤読・偽0円をすべて含む）

--dry-run で対象一覧・総頁数を確認したのち、--execute で強化済 L0（NdlOcrEngine 主系 + RapidOcrEngine 第二意見 + HSV）
により全頁を再 OCR し、L1 差分エンリッチ → base.db 50件分割コミット同期 → r7_org_catalog.status 更新を行う。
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
from pipeline.org_matching import extract_political_org_reconcile_keys
from run_batch import run_batch

configure_utf8_stdio()

_COMMA_AMOUNT_RE = re.compile(r"(?<!\d)(\d{1,3}(?:,\d{3})+)(?!\d)")
_REC_NO_RE = re.compile(r"REC\s*No\.?", re.IGNORECASE)


def _load_p5_reconcile_keys(cbase: sqlite3.Connection, fiscal_year: str) -> Set[str]:
    tables = {
        str(r[0])
        for r in cbase.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')").fetchall()
    }
    if "core_inter_org_reconciliation" not in tables or "v_public_organizations" not in tables:
        return set()
    pub_orgs = {
        str(oid): (str(cat or ""), int(dm or 0))
        for oid, cat, dm in cbase.execute(
            "SELECT unique_entity_id, org_category, COALESCE(is_diet_member_related_org, 0) FROM v_public_organizations"
        ).fetchall()
        if oid is not None
    }
    p14 = {
        oid for oid, (cat, dm) in pub_orgs.items() if cat in ("政党", "政治資金団体", "政党の支部") or dm == 1
    }
    keys: Set[str] = set()
    for s_uid, r_uid, s_name, r_name in cbase.execute(
        """
        SELECT sender_unique_entity_id, receiver_unique_entity_id, sender_name, receiver_name
        FROM core_inter_org_reconciliation
        WHERE fiscal_year = ?
        """,
        (fiscal_year,),
    ).fetchall():
        su, ru = str(s_uid or ""), str(r_uid or "")
        if su in p14 and ru and ru not in p14 and ru not in pub_orgs:
            keys.update(extract_political_org_reconcile_keys(str(r_name or "")))
        if ru in p14 and su and su not in p14 and su not in pub_orgs:
            keys.update(extract_political_org_reconcile_keys(str(s_name or "")))
    return keys


def discover_suspect_zero_excluded(
    base_db: Path,
    batch_db: Path,
    fiscal_year: str = "R7",
) -> List[Dict[str, Any]]:
    cbase = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=30.0)
    cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    try:
        p5_keys = _load_p5_reconcile_keys(cbase, fiscal_year)
        zero_rows = cbase.execute(
            """
            SELECT org_key, pref_code, official_org_name, org_category, sample_pdf_name
            FROM r7_org_catalog
            WHERE fiscal_year = ? AND status = 'zero_excluded'
            ORDER BY org_category, pref_code, org_key
            """,
            (fiscal_year,),
        ).fetchall()

        bt_by_fn: Dict[str, Tuple[int, str, int, int]] = {}
        for fid, fp, tp, iz in cbatch.execute(
            "SELECT file_id, file_path, total_pages, is_zero_activity FROM pdf_files"
        ).fetchall():
            fn = os.path.basename(str(fp or ""))
            if fn:
                bt_by_fn[fn] = (int(fid), str(fp or ""), int(tp or 0), int(iz or 0))

        # Preload form-2 structured_json in a single scan (much faster than N queries)
        f2_by_fid: Dict[int, List[str]] = {}
        for fid, sj in cbatch.execute(
            "SELECT file_id, structured_json FROM page_jobs WHERE detected_form_no = 2 AND structured_json IS NOT NULL"
        ).fetchall():
            f2_by_fid.setdefault(int(fid), []).append(str(sj))

        targets: List[Dict[str, Any]] = []
        for ok, pc, nm, cat, sfn in zero_rows:
            fn = os.path.basename(str(sfn or ""))
            info = bt_by_fn.get(fn)
            reasons: List[str] = []
            nm_keys = extract_political_org_reconcile_keys(str(nm or ""))
            if nm_keys & p5_keys:
                reasons.append("p5_match")
            fid: Optional[int] = None
            fpath = ""
            tpages = 0
            if info:
                fid, fpath, tpages, _iz = info
                if tpages >= 6:
                    reasons.append(f"pages>={tpages}")
                for sj in f2_by_fid.get(fid, ()):
                    try:
                        d = json.loads(sj)
                    except json.JSONDecodeError:
                        continue
                    rt = str(d.get("raw_text") or "")
                    if not rt:
                        continue
                    if _REC_NO_RE.search(rt):
                        reasons.append("rec_no")
                    allowed = {
                        int(d.get(k) or 0)
                        for k in ("carry_over_prev", "carry_over_next", "total_income")
                        if not isinstance(d.get(k), bool)
                    }
                    for m in _COMMA_AMOUNT_RE.finditer(rt):
                        v = int(m.group(1).replace(",", ""))
                        if v > 0 and v not in allowed:
                            reasons.append("real_comma")
                            break
                    if "rec_no" in reasons and "real_comma" in reasons:
                        break
            if not reasons:
                continue
            targets.append(
                {
                    "org_key": str(ok),
                    "pref_code": str(pc),
                    "official_org_name": str(nm),
                    "org_category": str(cat),
                    "sample_pdf_name": fn,
                    "file_id": fid,
                    "file_path": fpath,
                    "total_pages": tpages,
                    "reasons": reasons,
                }
            )
        return targets
    finally:
        cbatch.close()
        cbase.close()


def _reset_batch_files_for_full_reocr(batch_db: Path, file_ids: List[int]) -> int:
    if not file_ids:
        return 0
    conn = sqlite3.connect(str(batch_db), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    try:
        reset_jobs = 0
        for i in range(0, len(file_ids), 50):
            chunk = file_ids[i : i + 50]
            ph = ",".join("?" for _ in chunk)
            with conn:
                conn.execute(
                    f"UPDATE pdf_files SET is_zero_activity = 0 WHERE file_id IN ({ph})",
                    chunk,
                )
                conn.execute(
                    f"DELETE FROM extracted_rows WHERE job_id IN (SELECT job_id FROM page_jobs WHERE file_id IN ({ph}))",
                    chunk,
                )
                cur = conn.execute(
                    f"""
                    UPDATE page_jobs
                       SET status = 'pending',
                           is_skipped = 0,
                           needs_review = 0,
                           detected_form_no = NULL,
                           structured_json = NULL,
                           error_message = NULL
                     WHERE file_id IN ({ph})
                    """,
                    chunk,
                )
                reset_jobs += int(cur.rowcount or 0)
        return reset_jobs
    finally:
        conn.close()


def _update_catalog_after_rescue(
    base_db: Path,
    batch_db: Path,
    targets: List[Dict[str, Any]],
    fiscal_year: str = "R7",
) -> Dict[str, int]:
    """Promote rescued non-zero orgs to 'digitized'; keep genuinely 0-yen orgs as 'zero_excluded'."""
    cbase = sqlite3.connect(str(base_db), timeout=60.0)
    cbase.execute("PRAGMA journal_mode=WAL")
    cbase.execute("PRAGMA busy_timeout=60000")
    cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    stats = {"promoted_digitized": 0, "kept_zero_excluded": 0, "no_report_in_base": 0}
    try:
        base_rep_by_fn: Dict[str, Tuple[int, int, int]] = {}
        for ruid, fp, inc, exp in cbase.execute(
            """
            SELECT br.report_uid, pf.file_path,
                   COALESCE(cr.income_current_year, f2.income_current_year, 0),
                   COALESCE(cr.total_expense, f2.total_expense, 0)
            FROM base_reports br
            JOIN pdf_files pf ON pf.report_uid = br.report_uid
            LEFT JOIN core_reports cr ON cr.report_uid = br.report_uid
            LEFT JOIN form_02_summary f2 ON f2.report_uid = br.report_uid
            WHERE br.fiscal_year = ?
            """,
            (fiscal_year,),
        ).fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn:
                base_rep_by_fn[bn] = (int(ruid), int(inc or 0), int(exp or 0))

        batch_zero_by_fn: Dict[str, int] = {
            os.path.basename(str(fp or "")): int(iz or 0)
            for fp, iz in cbatch.execute("SELECT file_path, is_zero_activity FROM pdf_files").fetchall()
            if fp
        }

        updates: List[Tuple[str, Optional[int], str, str]] = []
        for t in targets:
            fn = t["sample_pdf_name"]
            ok = t["org_key"]
            rep = base_rep_by_fn.get(fn)
            if rep is not None:
                ruid, inc, exp = rep
                if inc > 0 or exp > 0:
                    updates.append(("digitized", ruid, fiscal_year, ok))
                    stats["promoted_digitized"] += 1
                else:
                    # Wait: check if batch flagged genuine zero or if base has form_02 = 0
                    if batch_zero_by_fn.get(fn, 0) == 1:
                        updates.append(("zero_excluded", ruid, fiscal_year, ok))
                        stats["kept_zero_excluded"] += 1
                    else:
                        updates.append(("digitized", ruid, fiscal_year, ok))
                        stats["promoted_digitized"] += 1
            else:
                if batch_zero_by_fn.get(fn, 0) == 1:
                    stats["kept_zero_excluded"] += 1
                else:
                    stats["no_report_in_base"] += 1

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
    parser = argparse.ArgumentParser(description="Rescue false zero_excluded organizations via full-page re-OCR.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--batch-db", default=str(pf_paths.get_default_batch_db()))
    parser.add_argument("--fiscal-year", default="R7")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--device", default="auto", choices=["auto", "npu", "gpu", "cpu"])
    parser.add_argument("--commit-batch-size", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--sync-only", action="store_true")
    args = parser.parse_args()

    base_db = Path(args.base_db)
    batch_db = Path(args.batch_db)
    targets = discover_suspect_zero_excluded(base_db, batch_db, args.fiscal_year)
    by_cat = Counter(t["org_category"] for t in targets)
    by_reason = Counter(r.split(">=")[0] for t in targets for r in t["reasons"])
    valid_paths = [t["file_path"] for t in targets if t["file_path"] and os.path.isfile(t["file_path"])]
    valid_fids = sorted({int(t["file_id"]) for t in targets if t["file_id"] is not None and t["file_path"] and os.path.isfile(t["file_path"])})
    missing = [t["sample_pdf_name"] for t in targets if not t["file_path"] or not os.path.isfile(t["file_path"])]
    tot_pages = sum(int(t["total_pages"]) for t in targets if t["file_path"] and os.path.isfile(t["file_path"]))

    print(f"[RESCUE-PLAN] targets={len(targets)} valid_files={len(valid_fids)} missing={len(missing)} total_pages={tot_pages:,}")
    print(f"[RESCUE-PLAN] by_cat={dict(by_cat)} by_reason={dict(by_reason)}")
    if missing:
        print(f"[RESCUE-PLAN] missing_sample={missing[:10]}")

    if args.sync_only:
        cb_ro = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
        try:
            active_fids = sorted(
                fid
                for fid in valid_fids
                if (
                    (row := cb_ro.execute("SELECT is_zero_activity FROM pdf_files WHERE file_id=?", (fid,)).fetchone())
                    is not None
                    and int(row[0] or 0) == 0
                )
            )
        finally:
            cb_ro.close()
        print(f"[RESCUE-SYNC-ONLY] active_fids={len(active_fids)} / valid_fids={len(valid_fids)}", flush=True)
        resolver = AbrGeocoderResolver(mode="rest")
        resolver.preflight_check()
        try:
            sync_stats = sync_batch_db_to_base_db(
                batch_db_path=str(batch_db),
                base_db_path=str(base_db),
                ocr_engine=None,
                address_resolver=resolver,
                skip_zero_activity=True,
                commit_batch_size=args.commit_batch_size,
                only_file_ids=active_fids,
                allow_pdf_fallback=False,
            )
            cat_stats = _update_catalog_after_rescue(base_db, batch_db, targets, args.fiscal_year)
            print(f"[DONE] sync={sync_stats} catalog={cat_stats}")
        finally:
            resolver.close()
        return

    if not args.execute or args.dry_run:
        print("[DRY-RUN] Sample targets:")
        for t in targets[:20]:
            print(f"  {t['pref_code']} {t['org_category']} {t['official_org_name']} ({t['total_pages']}p) {t['reasons']}")
        return

    # 1. Reset batch.db page_jobs with son2_zero_skip=False for full re-OCR of suspect files
    reset_jobs = _reset_batch_files_for_full_reocr(batch_db, valid_fids)
    print(f"[RESCUE-RESET] file_ids={len(valid_fids)} reset_jobs={reset_jobs}", flush=True)

    # 2. Full-page re-OCR with son2_zero_skip=False so multi-page files never get cut off prematurely
    t0 = time.perf_counter()
    summary = run_batch(
        pdf_list=valid_paths,
        db_path=str(batch_db),
        base_db_path=None,
        workers=max(1, int(args.workers)),
        device=args.device,
        son2_zero_skip=False,
        commit_batch_size=args.commit_batch_size,
        retry_errors=True,
    )
    elapsed = time.perf_counter() - t0
    print(f"[RESCUE-OCR] elapsed_s={elapsed:.1f} summary={json.dumps(summary, ensure_ascii=False)}", flush=True)

    # 3. Check genuinely 0-activity files after full OCR via hardened is_son2_zero_activity
    #    (skip_zero_activity=False isn't used — we inspect form_02_summary directly in base sync!)
    cbatch = sqlite3.connect(str(batch_db), timeout=60.0)
    cbatch.execute("PRAGMA journal_mode=WAL")
    try:
        from pipeline.extractor import is_son2_zero_activity

        re_zero_fids: List[int] = []
        for fid in valid_fids:
            tp_row = cbatch.execute("SELECT total_pages FROM pdf_files WHERE file_id=?", (fid,)).fetchone()
            tp_val = int(tp_row[0] or 0) if tp_row else 0
            if tp_val >= 6:
                continue
            f2_rows = cbatch.execute(
                "SELECT structured_json FROM page_jobs WHERE file_id=? AND detected_form_no=2 AND structured_json IS NOT NULL",
                (fid,),
            ).fetchall()
            if len(f2_rows) == 1:
                try:
                    d = json.loads(f2_rows[0][0])
                except json.JSONDecodeError:
                    continue
                if is_son2_zero_activity(d, total_pages=tp_val):
                    re_zero_fids.append(fid)
        if re_zero_fids:
            with cbatch:
                cbatch.executemany(
                    "UPDATE pdf_files SET is_zero_activity = 1 WHERE file_id = ?",
                    [(fid,) for fid in re_zero_fids],
                )
        active_fids = sorted(set(valid_fids) - set(re_zero_fids))
        print(f"[RESCUE-CLASSIFY] re_confirmed_zero={len(re_zero_fids)} active_to_sync={len(active_fids)}", flush=True)
    finally:
        cbatch.close()

    # 4. Sync active rescued files into base.db (50-batch commit)
    resolver = AbrGeocoderResolver(mode="rest")
    resolver.preflight_check()
    try:
        sync_stats = sync_batch_db_to_base_db(
            batch_db_path=str(batch_db),
            base_db_path=str(base_db),
            ocr_engine=None,
            address_resolver=resolver,
            skip_zero_activity=True,
            commit_batch_size=args.commit_batch_size,
            only_file_ids=active_fids,
            allow_pdf_fallback=False,
        )
        print(f"[RESCUE-SYNC] {sync_stats}", flush=True)
    finally:
        resolver.close()

    # 5. Update r7_org_catalog status for rescued files
    cat_stats = _update_catalog_after_rescue(base_db, batch_db, targets, args.fiscal_year)
    print(f"[RESCUE-CATALOG] {cat_stats}", flush=True)


if __name__ == "__main__":
    main()
