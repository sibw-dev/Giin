# -*- coding: utf-8 -*-
"""Digitize top undigitized R7 counterparties ranked by non-matched reconciliation diff.

Uses O(1) flat-directory lookup in Reports/2025 via r7_org_catalog.sample_pdf_name,
skips non-report PDFs, already-base.db PDFs, and batch.db zero-activity PDFs,
filters to 1 <= pages <= --max-single-pages (default 60), caps by --max-pdfs (default 45)
and --max-pages (default 750), and runs local ndlocr-lite L0 + L1 (ABR/NTA) +
differential base.db sync via run_batch() (no paid API, no full-52k directory scan).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import pypdfium2 as pdfium

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.entity_id import sync_entity_sequences
from pipeline.io_utils import configure_utf8_stdio
from run_batch import run_batch
from scripts.build_r7_org_catalog import (
    DEFAULT_REPORTS_2025_DIR,
    clean_official_org_name,
    is_non_report_pdf,
    normalize_org_key,
)
from scripts.digitize_catalog_targets import (
    _check_batch_db_status,
    _run_differential_base_sync,
)

configure_utf8_stdio()


def select_top_missing_counterparties(
    base_db: Path,
    batch_db: Path,
    reports_dir: Path,
    *,
    fiscal_year: str = "R7",
    counterparties_of: Optional[List[str]] = None,
    include_below_50k: bool = False,
    max_single_pages: int = 60,
    max_pdfs: int = 45,
    max_pages: int = 750,
) -> Dict[str, Any]:
    if not base_db.is_file():
        raise FileNotFoundError(f"base.db not found: {base_db}")
    if not reports_dir.is_dir():
        raise FileNotFoundError(f"Reports directory not found: {reports_dir}")

    cbase = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=30.0)
    try:
        filter_eids: Optional[Set[str]] = None
        if counterparties_of:
            want_cats = [c.strip() for c in counterparties_of if c.strip()]
            if want_cats:
                ph = ",".join("?" for _ in want_cats)
                pub_db = pf_paths.get_default_public_db()
                if pub_db.is_file():
                    cpub = sqlite3.connect(f"file:{pub_db}?mode=ro", uri=True, timeout=30.0)
                    try:
                        filter_eids = {
                            str(r[0])
                            for r in cpub.execute(
                                f"SELECT unique_entity_id FROM organizations WHERE org_category IN ({ph})",
                                want_cats,
                            ).fetchall()
                            if r[0]
                        }
                    finally:
                        cpub.close()
                if not filter_eids:
                    org_cols = {c[1] for c in cbase.execute("PRAGMA table_info(core_organizations)").fetchall()}
                    id_col = "unique_entity_id" if "unique_entity_id" in org_cols else "org_entity_id"
                    filter_eids = {
                        str(r[0])
                        for r in cbase.execute(
                            f"SELECT {id_col} FROM core_organizations WHERE org_category IN ({ph})",
                            want_cats,
                        ).fetchall()
                        if r[0]
                    }

        # Rank undigitized counterparties by total ABS(diff_amount) across missing-side pairs
        diff_by_key: Dict[str, int] = defaultdict(int)
        pair_count_by_key: Dict[str, int] = defaultdict(int)
        triage_cond = "" if include_below_50k else "AND COALESCE(triage_category, '') != 'below_50k_threshold'"
        for s_eid, r_eid, ms, s_uid, r_uid, sn, rn, da in cbase.execute(
            f"""
            SELECT sender_unique_entity_id, receiver_unique_entity_id,
                   match_status, sender_report_uid, receiver_report_uid,
                   sender_name, receiver_name, COALESCE(diff_amount, 0)
              FROM core_inter_org_reconciliation
             WHERE fiscal_year = ? AND match_status IN ('sender_only', 'receiver_only') {triage_cond}
            """,
            (fiscal_year,),
        ).fetchall():
            target_name: Optional[str] = None
            if ms == "sender_only" and r_uid is None and rn:
                if filter_eids is None or str(s_eid or "") in filter_eids:
                    target_name = str(rn)
            elif ms == "receiver_only" and s_uid is None and sn:
                if filter_eids is None or str(r_eid or "") in filter_eids:
                    target_name = str(sn)
            if not target_name:
                continue
            k = normalize_org_key(clean_official_org_name(target_name))
            if k:
                diff_by_key[k] += abs(int(da or 0))
                pair_count_by_key[k] += 1

        undig_rows = cbase.execute(
            """
            SELECT org_key, pref_code, official_org_name, org_category,
                   pdf_count, sample_pdf_name, sample_pdf_url
              FROM r7_org_catalog
             WHERE fiscal_year = ? AND status = 'undigitized'
            """,
            (fiscal_year,),
        ).fetchall()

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
    if batch_db.is_file():
        cbatch = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
        try:
            batch_zero_fns = {
                os.path.basename(str(r[0] or ""))
                for r in cbatch.execute("SELECT file_path FROM pdf_files WHERE is_zero_activity = 1").fetchall()
                if r[0]
            }
        finally:
            cbatch.close()

    # Build normalized candidate list ranked by covered diff descending
    candidates: List[Tuple[int, int, str, str, str, str, str]] = []
    seen_fns: Set[str] = set()
    for _ok, pc, name, cat, _pcnt, sfn, surl in undig_rows:
        sfn_s = str(sfn or "").strip()
        if not sfn_s or sfn_s in seen_fns:
            continue
        k = normalize_org_key(clean_official_org_name(str(name or "")))
        d = diff_by_key.get(k, 0)
        if d <= 0:
            continue
        seen_fns.add(sfn_s)
        candidates.append((d, pair_count_by_key.get(k, 0), str(pc or "00"), str(name or ""), str(cat or ""), sfn_s, str(surl or "")))

    candidates.sort(key=lambda x: (-x[0], -x[1], x[5]))

    selected: List[Dict[str, Any]] = []
    matched_pdfs: List[str] = []
    total_pages = 0
    total_diff = 0
    skipped_missing = 0
    skipped_non_report = 0
    skipped_in_base = 0
    skipped_zero = 0
    skipped_too_long = 0
    bad_pdfs: List[str] = []

    for d, pcnt, pc, name, cat, sfn, surl in candidates:
        if len(selected) >= max_pdfs:
            break
        if is_non_report_pdf(sfn, name, surl):
            skipped_non_report += 1
            continue
        if sfn in base_fns:
            skipped_in_base += 1
            continue
        if sfn in batch_zero_fns:
            skipped_zero += 1
            continue
        full_path = os.path.abspath(os.path.join(str(reports_dir), sfn))
        if not os.path.isfile(full_path):
            skipped_missing += 1
            continue
        try:
            doc = pdfium.PdfDocument(full_path)
            n_pages = len(doc)
            doc.close()
        except Exception as exc:
            bad_pdfs.append(f"{sfn}: {exc}")
            continue
        if n_pages < 1 or n_pages > max_single_pages:
            skipped_too_long += 1
            continue
        if total_pages + n_pages > max_pages:
            continue
        selected.append(
            {
                "org_name": name,
                "pref_code": pc,
                "org_category": cat,
                "covered_diff": d,
                "pair_count": pcnt,
                "pages": n_pages,
                "filename": sfn,
                "pdf_path": full_path,
            }
        )
        matched_pdfs.append(full_path)
        total_pages += n_pages
        total_diff += d

    return {
        "candidates_total": len(candidates),
        "selected": selected,
        "matched_pdfs": matched_pdfs,
        "total_pages": total_pages,
        "total_diff": total_diff,
        "skipped": {
            "missing_on_disk": skipped_missing,
            "non_report": skipped_non_report,
            "already_in_base": skipped_in_base,
            "already_zero": skipped_zero,
            "pages_out_of_range": skipped_too_long,
            "bad_pdfs": len(bad_pdfs),
        },
        "bad_pdfs": bad_pdfs[:10],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Digitize top undigitized counterparties ranked by diff.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--batch-db", default=str(pf_paths.get_default_batch_db()))
    parser.add_argument("--reports-dir", default=str(DEFAULT_REPORTS_2025_DIR))
    parser.add_argument("--fiscal-year", default="R7")
    parser.add_argument("--counterparties-of", default="", help="Optional comma-separated org_category filter (e.g. 政党,政治資金団体)")
    parser.add_argument("--include-below-50k", action="store_true", help="Include below_50k_threshold missing-side pairs")
    parser.add_argument("--max-single-pages", type=int, default=60)
    parser.add_argument("--max-pdfs", type=int, default=45)
    parser.add_argument("--max-pages", type=int, default=750)
    parser.add_argument("--workers", type=int, default=5, help="Parallel worker count (auto assigns npu/gpu/cpu)")
    parser.add_argument("--device", default="auto", choices=["auto", "npu", "gpu", "cpu"])
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--commit-batch-size", type=int, default=50)
    parser.add_argument("--no-base-sync", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    base_db = Path(args.base_db)
    batch_db = Path(args.batch_db)
    reports_dir = Path(args.reports_dir)

    t_sel = time.perf_counter()
    cp_filter = [c.strip() for c in args.counterparties_of.split(",") if c.strip()] or None
    plan = select_top_missing_counterparties(
        base_db=base_db,
        batch_db=batch_db,
        reports_dir=reports_dir,
        fiscal_year=args.fiscal_year,
        counterparties_of=cp_filter,
        include_below_50k=bool(args.include_below_50k),
        max_single_pages=args.max_single_pages,
        max_pdfs=args.max_pdfs,
        max_pages=args.max_pages,
    )
    sel_s = time.perf_counter() - t_sel
    batch_status = _check_batch_db_status(batch_db, plan["matched_pdfs"])

    print(
        f"[PLAN] select_s={sel_s:.2f} candidates={plan['candidates_total']} "
        f"selected_pdfs={len(plan['selected'])} total_pages={plan['total_pages']} "
        f"covered_diff=¥{plan['total_diff']:,}"
    )
    print(f"[PLAN] skipped={plan['skipped']} batch_status={batch_status}")
    for i, item in enumerate(plan["selected"][:25], 1):
        print(
            f"  {i:2d}. ¥{item['covered_diff']:>11,} ({item['pair_count']:2d}p) "
            f"{item['pages']:2d}pg pref={item['pref_code']} {item['org_category']} "
            f"{item['org_name']} [{item['filename']}]"
        )
    if len(plan["selected"]) > 25:
        print(f"  ... ({len(plan['selected']) - 25} more)")

    if not args.execute or args.dry_run:
        print("[DRY-RUN] Exiting without running OCR.")
        return

    if not plan["matched_pdfs"]:
        print("[EXECUTE] No target PDFs to process.")
        return

    # Drop 179 protection: sync entity_sequences bidirectionally before running batch OCR/L1
    if base_db.is_file() and batch_db.is_file():
        b_rw = sqlite3.connect(str(base_db), timeout=30.0)
        b_rw.execute("PRAGMA journal_mode=WAL")
        t_rw = sqlite3.connect(str(batch_db), timeout=30.0)
        t_rw.execute("PRAGMA journal_mode=WAL")
        try:
            hwm = sync_entity_sequences(t_rw, b_rw)
            b_rw.commit()
            sync_entity_sequences(b_rw, t_rw)
            t_rw.commit()
            print(f"[SEQ-SYNC] synced base.db <-> batch.db: {hwm}", flush=True)
        finally:
            t_rw.close()
            b_rw.close()

    print(
        f"[EXECUTE] Starting run_batch: pdfs={len(plan['matched_pdfs'])} "
        f"pages={plan['total_pages']} workers={args.workers} device={args.device} "
        f"dpi={args.dpi} commit_batch_size={args.commit_batch_size}",
        flush=True,
    )
    t0 = time.perf_counter()
    summary = run_batch(
        pdf_list=plan["matched_pdfs"],
        db_path=str(batch_db),
        base_db_path=None,
        workers=max(1, int(args.workers)),
        device=args.device,
        dpi=args.dpi,
        skip_postprocess=False,
        son2_zero_skip=True,
        commit_batch_size=args.commit_batch_size,
        retry_errors=True,
    )
    elapsed = max(0.01, time.perf_counter() - t0)
    print(
        f"[BATCH-DONE] elapsed_s={elapsed:.2f} processed={summary.get('processed_in_run', 0)} "
        f"rate_ps={summary.get('processed_in_run', 0) / elapsed:.2f}",
        flush=True,
    )
    if not args.no_base_sync and not summary.get("interrupted"):
        summary["diff_sync"] = _run_differential_base_sync(
            batch_db=batch_db,
            base_db=base_db,
            target_pdfs=plan["matched_pdfs"],
            commit_batch_size=args.commit_batch_size,
        )
    print(f"[DONE] summary={json.dumps(summary, ensure_ascii=False)}", flush=True)
    if summary.get("interrupted"):
        sys.exit(130)


if __name__ == "__main__":
    main()
