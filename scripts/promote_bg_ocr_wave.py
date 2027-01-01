# -*- coding: utf-8 -*-
"""Controlled foreground wave promotion gate from isolated bg_ocr_queue.db into base.db (Drop 230).

Strict quality-invariant flow (`--dry-run` default, `--execute` to commit):
1. Select completed (`pending=0, processing=0, error=0`), unpromoted (`promoted_at IS NULL`) files.
2. Run L1 Enrich (ABR Port 8013 + NTA 5.86M) ONLY inside `bg_ocr_queue.db` (50-file commit batches).
3. Sync non-zero files into `base.db` (`allow_pdf_fallback=False`, 50-file commit batches).
4. Mark confirmed zero-activity files in `r7_org_catalog` as `zero_excluded`.
5. Run scoped L2 deterministic repairs ONLY on newly synced `report_uid`s.
6. Audit all 4 accounting equations (core_etl effective ord/pol), save mismatch JSON & optional PNGs.
7. Stamp `promoted_at` in `bg_ocr_queue.db` (strictly idempotent on re-run).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.base_db import sync_batch_db_to_base_db
from pipeline.cleansing import AbrGeocoderResolver
from pipeline.db import (
    connect_db,
    consolidate_cross_page_groups,
    get_promotable_file_ids,
    init_schema,
    mark_file_enriched,
    mark_files_promoted,
)
from pipeline.entity_id import (
    DEFAULT_NTA_INDEX_DB_PATH,
    LocalNtaCorporateResolver,
    sync_entity_sequences,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio
from pipeline.paths import get_default_base_db
from pipeline.postprocess import enrich_file_rows, prefetch_batch_addresses
from scripts.run_l2_repairs import run_l2_repairs

configure_utf8_stdio()

INC_BD_COLS = (
    "dues_amount",
    "donation_individual",
    "donation_corp",
    "donation_political_org",
    "donation_anonymous",
    "business_income_total",
    "loan_income_total",
    "grant_income_total",
    "other_income_total",
)


def _n(v: Any) -> int:
    return int(v) if v is not None else 0


def _enrich_queue_files(
    qconn: sqlite3.Connection,
    base_db: Path,
    file_ids: Sequence[int],
    *,
    commit_batch_size: int = 50,
    abr_mode: str = "rest",
    nta_index_db: Optional[str] = DEFAULT_NTA_INDEX_DB_PATH,
    address_resolver: Optional[Any] = None,
    corp_resolver: Optional[Any] = None,
) -> Dict[str, int]:
    """Run L1 enrich ONLY on unenriched non-zero file_ids inside queue DB."""
    if not file_ids:
        return {"enriched_files": 0, "enriched_rows": 0, "assigned_entity_ids": 0}
    ph = ",".join("?" for _ in file_ids)
    unenriched = [
        int(r[0])
        for r in qconn.execute(
            f"SELECT file_id FROM pdf_files WHERE file_id IN ({ph}) AND COALESCE(is_enriched, 0) = 0 ORDER BY file_id ASC",
            tuple(file_ids),
        ).fetchall()
    ]
    if not unenriched:
        return {"enriched_files": 0, "enriched_rows": 0, "assigned_entity_ids": 0}

    # Sync entity_sequences HWM from base.db (read-only) before allocating new entity IDs
    b_ro = sqlite3.connect(f"file:{base_db.resolve()}?mode=ro", uri=True, timeout=30.0)
    try:
        hwm = sync_entity_sequences(b_ro, qconn)
        qconn.commit()
        print(f"[SEQ-SYNC] queue_db synced from base.db: {hwm}", flush=True)
    finally:
        b_ro.close()

    owned_abr = None
    owned_corp = None
    abr = address_resolver
    corp = corp_resolver
    if abr is None:
        owned_abr = AbrGeocoderResolver(mode=abr_mode)
        abr = owned_abr
        abr.preflight_check()
    if corp is None:
        owned_corp = LocalNtaCorporateResolver(index_db_path=nta_index_db)
        corp = owned_corp
        corp.preflight_check()

    enriched_files = 0
    enriched_rows = 0
    assigned_ids = 0
    t0 = time.monotonic()
    try:
        for start in range(0, len(unenriched), commit_batch_size):
            chunk = unenriched[start : start + commit_batch_size]
            prefetch_batch_addresses(qconn, chunk, abr, only_unenriched=True)
            with qconn:
                for fid in chunk:
                    consolidate_cross_page_groups(qconn, fid, auto_commit=False)
                    est = enrich_file_rows(
                        qconn,
                        fid,
                        address_resolver=abr,
                        corp_resolver=corp,
                        is_private=True,
                        only_unenriched=True,
                        auto_commit=False,
                    )
                    mark_file_enriched(qconn, fid, auto_commit=False)
                    enriched_files += 1
                    enriched_rows += int(est.get("enriched_rows", 0))
                    assigned_ids += int(est.get("assigned_entity_ids", 0))
            if len(unenriched) >= 50:
                print(
                    f"[ENRICH] {min(start + len(chunk), len(unenriched))}/{len(unenriched)} "
                    f"ids={assigned_ids} elapsed={time.monotonic() - t0:.1f}s",
                    flush=True,
                )
    finally:
        if owned_abr is not None:
            owned_abr.close()
        if owned_corp is not None:
            owned_corp.close()
    return {
        "enriched_files": enriched_files,
        "enriched_rows": enriched_rows,
        "assigned_entity_ids": assigned_ids,
    }


def _mark_catalog_rows_status(
    bconn: sqlite3.Connection,
    file_paths: Sequence[str],
    *,
    new_status: str,
    fiscal_year: str = "R7",
) -> int:
    if not file_paths:
        return 0
    names = sorted({Path(fp).name for fp in file_paths if fp})
    updated = 0
    for i in range(0, len(names), 50):
        chunk = names[i : i + 50]
        ph = ",".join("?" for _ in chunk)
        cur = bconn.execute(
            f"""
            UPDATE r7_org_catalog
               SET status = ?
             WHERE fiscal_year = ?
               AND status = 'undigitized'
               AND sample_pdf_name IN ({ph})
            """,
            [new_status, fiscal_year, *chunk],
        )
        updated += cur.rowcount
        bconn.commit()
    return updated


def _mark_zero_catalog_rows(
    bconn: sqlite3.Connection,
    zero_file_paths: Sequence[str],
    *,
    fiscal_year: str = "R7",
) -> int:
    return _mark_catalog_rows_status(
        bconn,
        zero_file_paths,
        new_status="zero_excluded",
        fiscal_year=fiscal_year,
    )


def _audit_and_render_uids(
    bconn: sqlite3.Connection,
    uids: Sequence[int],
    uid_to_pdf: Dict[int, str],
    *,
    out_dir: Path,
    wave_label: str,
    render: bool = False,
    dpi: int = 150,
) -> Dict[str, Any]:
    reason_counts: Counter[str] = Counter()
    mismatches: List[Dict[str, Any]] = []
    exact = 0

    for uid in sorted(set(uids)):
        br = bconn.execute(
            "SELECT report_uid, pref_code, org_name_listed FROM base_reports WHERE report_uid = ?",
            (uid,),
        ).fetchone()
        f1 = bconn.execute(
            "SELECT page_no FROM form_01_cover WHERE report_uid = ? ORDER BY page_no LIMIT 1",
            (uid,),
        ).fetchone()
        f2 = bconn.execute(
            "SELECT * FROM form_02_summary WHERE report_uid = ? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        f13 = bconn.execute(
            "SELECT * FROM form_13_expense_summary WHERE report_uid = ? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        reasons: List[str] = []
        diffs: Dict[str, int] = {}
        current_vals: Dict[str, Any] = {}

        if f1 is None:
            reasons.append("missing_form_01")
        if f2 is None:
            reasons.append("missing_form_02")
        else:
            d2 = dict(f2)
            d13 = dict(f13) if f13 else {}
            ti = _n(d2.get("total_income"))
            cp = _n(d2.get("carry_over_prev"))
            ic = _n(d2.get("income_current_year"))
            te = _n(d2.get("total_expense"))
            cn = _n(d2.get("carry_over_next"))
            inc_bd = sum(_n(d2.get(c)) for c in INC_BD_COLS)
            if f13 and (d13.get("ordinary_expense_total") is not None or d13.get("political_expense_total") is not None):
                ord_e = _n(d13.get("ordinary_expense_total"))
                pol_e = _n(d13.get("political_expense_total"))
            else:
                ord_e = _n(d2.get("ordinary_expense_total"))
                pol_e = _n(d2.get("political_expense_total"))

            if cp + ic != ti:
                reasons.append("inc_total_mismatch")
                diffs["inc_total_diff"] = (cp + ic) - ti
            if ti - te != cn:
                reasons.append("carry_next_mismatch")
                diffs["carry_next_diff"] = (ti - te) - cn
            if inc_bd != ic:
                reasons.append("inc_breakdown_mismatch")
                diffs["inc_bd_diff"] = inc_bd - ic
            if ord_e + pol_e != te:
                reasons.append("exp_breakdown_mismatch")
                diffs["exp_bd_diff"] = (ord_e + pol_e) - te

            current_vals = {
                "total_income": ti,
                "carry_over_prev": cp,
                "income_current_year": ic,
                "total_expense": te,
                "carry_over_next": cn,
                "dues_amount": _n(d2.get("dues_amount")),
                "donation_individual": _n(d2.get("donation_individual")),
                "donation_corp": _n(d2.get("donation_corp")),
                "donation_political_org": _n(d2.get("donation_political_org")),
                "donation_anonymous": _n(d2.get("donation_anonymous")),
                "business_income_total": _n(d2.get("business_income_total")),
                "loan_income_total": _n(d2.get("loan_income_total")),
                "grant_income_total": _n(d2.get("grant_income_total")),
                "other_income_total": _n(d2.get("other_income_total")),
                "ordinary_expense_total": ord_e,
                "political_expense_total": pol_e,
            }

        if not reasons:
            exact += 1
            continue
        for r in reasons:
            reason_counts[r] += 1
        extra_pgs = [1, 2, 3, 4]
        if f1:
            extra_pgs.append(int(f1["page_no"]))
        if f2:
            extra_pgs.append(int(f2["page_no"]))
        if f13:
            extra_pgs.append(int(f13["page_no"]))
        pgs = sorted({p for p in extra_pgs if p >= 1})
        fp = uid_to_pdf.get(uid, "")
        mismatches.append(
            {
                "report_uid": uid,
                "pref_code": br["pref_code"] if br else "",
                "org_name": br["org_name_listed"] if br else "",
                "pdf_path": fp,
                "pdf_filename": Path(fp).name if fp else "",
                "reasons": reasons,
                "diffs": diffs,
                "max_abs_diff": max((abs(v) for v in diffs.values()), default=0),
                "f02_page": int(f2["page_no"]) if f2 else None,
                "f13_page": int(f13["page_no"]) if f13 else None,
                "current": current_vals,
                "pages_to_render": pgs[:8],
            }
        )

    mismatches.sort(key=lambda x: (-x["max_abs_diff"], x["report_uid"]))

    if render and mismatches:
        import pypdfium2 as pdfium

        rroot = out_dir / f"verify_{wave_label}"
        rroot.mkdir(parents=True, exist_ok=True)
        rendered = 0
        for m in mismatches:
            fp = m["pdf_path"]
            if not fp or not os.path.exists(fp):
                continue
            rdir = rroot / f"r{m['report_uid']}"
            rdir.mkdir(parents=True, exist_ok=True)
            doc = pdfium.PdfDocument(fp)
            max_p = len(doc)
            pngs = []
            for pno in m["pages_to_render"]:
                if 1 <= pno <= max_p:
                    op = rdir / f"p{pno:02d}.png"
                    if not op.exists():
                        doc[pno - 1].render(scale=dpi / 72.0).to_pil().save(op)
                        rendered += 1
                    pngs.append(str(op))
            doc.close()
            m["pngs"] = pngs
            m["pdf_total_pages"] = max_p
        print(f"[RENDER] newly rendered PNGs={rendered} -> {rroot}", flush=True)

    out_json = out_dir / f"promote_{wave_label}_mismatches.json"
    summary = {
        "wave": wave_label,
        "total_checked": len(uids),
        "exact_count": exact,
        "mismatch_count": len(mismatches),
        "reason_counts": dict(reason_counts.most_common()),
        "output_json": str(out_json),
    }
    atomic_write_json(str(out_json), {"summary": summary, "mismatches": mismatches})
    return summary


def promote_wave(
    queue_db: Path,
    base_db: Path,
    *,
    wave_tag: Optional[str] = None,
    priority_rank: Optional[int] = None,
    limit: int = 0,
    execute: bool = False,
    render: bool = False,
    dpi: int = 150,
    out_dir: Optional[Path] = None,
    commit_batch_size: int = 50,
    abr_mode: str = "rest",
    nta_index_db: Optional[str] = DEFAULT_NTA_INDEX_DB_PATH,
    address_resolver: Optional[Any] = None,
    corp_resolver: Optional[Any] = None,
    fiscal_year: str = "R7",
) -> Dict[str, Any]:
    """Promote completed unpromoted files from queue_db to base_db with strict L1->L1.5->L2->audit gate."""
    qconn = connect_db(str(queue_db), timeout=30.0)
    try:
        init_schema(qconn)
        non_zero_fids, zero_fids = get_promotable_file_ids(
            qconn,
            wave_tag=wave_tag,
            priority_rank=priority_rank,
            limit=limit,
        )
        res: Dict[str, Any] = {
            "mode": "execute" if execute else "dry_run",
            "wave_tag": wave_tag or "ALL",
            "priority_rank": priority_rank,
            "promotable_non_zero_files": len(non_zero_fids),
            "promotable_zero_files": len(zero_fids),
        }
        if not execute or (not non_zero_fids and not zero_fids):
            return res

        # Snapshot file paths before closing/syncing
        all_fids = non_zero_fids + zero_fids
        fid_to_path: Dict[int, str] = {}
        for i in range(0, len(all_fids), 200):
            chunk = all_fids[i : i + 200]
            ph = ",".join("?" for _ in chunk)
            for fid, fp in qconn.execute(
                f"SELECT file_id, file_path FROM pdf_files WHERE file_id IN ({ph})",
                tuple(chunk),
            ).fetchall():
                fid_to_path[int(fid)] = str(fp)

        # Step 1: L1 Enrich non-zero files strictly inside queue_db
        enrich_stats = _enrich_queue_files(
            qconn,
            base_db,
            non_zero_fids,
            commit_batch_size=commit_batch_size,
            abr_mode=abr_mode,
            nta_index_db=nta_index_db,
            address_resolver=address_resolver,
            corp_resolver=corp_resolver,
        )
        res["enrich"] = enrich_stats
        # Close qconn write txn before sync opens its own read connection
        qconn.commit()
    finally:
        qconn.close()

    # Step 2: L1.5 pure DB->DB sync into base.db
    sync_stats: Dict[str, Any] = {"reports": 0, "files": 0, "detail_rows": 0}
    if non_zero_fids:
        sync_stats = sync_batch_db_to_base_db(
            str(queue_db),
            str(base_db),
            only_file_ids=non_zero_fids,
            allow_pdf_fallback=False,
            commit_batch_size=commit_batch_size,
        )
    res["sync"] = sync_stats

    # Step 3: Mark zero_activity files in r7_org_catalog + Step 4: Scoped L2 + Step 5: Audit
    bconn = sqlite3.connect(str(base_db), timeout=30.0)
    bconn.row_factory = sqlite3.Row
    bconn.execute("PRAGMA journal_mode = WAL")
    bconn.execute("PRAGMA busy_timeout = 30000")
    try:
        zero_paths = [fid_to_path[f] for f in zero_fids if f in fid_to_path]
        zero_updated = _mark_zero_catalog_rows(bconn, zero_paths, fiscal_year=fiscal_year)
        res["zero_catalog_updated"] = zero_updated
        synced_paths = [fid_to_path[f] for f in non_zero_fids if f in fid_to_path]
        dig_updated = _mark_catalog_rows_status(
            bconn, synced_paths, new_status="digitized", fiscal_year=fiscal_year
        )
        res["digitized_catalog_updated"] = dig_updated

        new_uids: List[int] = []
        uid_to_pdf: Dict[int, str] = {}
        for fid in non_zero_fids:
            fp = fid_to_path.get(fid, "")
            if not fp:
                continue
            fn = Path(fp).name
            r = bconn.execute(
                "SELECT report_uid FROM pdf_files WHERE file_path LIKE ? ORDER BY file_id DESC LIMIT 1",
                (f"%{fn}",),
            ).fetchone()
            if r:
                u = int(r[0])
                if u not in uid_to_pdf:
                    new_uids.append(u)
                    uid_to_pdf[u] = fp
        res["synced_report_uids"] = len(new_uids)

        if new_uids:
            l2_stats = run_l2_repairs(bconn, new_uids, execute=True, commit_every=commit_batch_size)
            res["l2_repairs"] = l2_stats

            wave_label = str(wave_tag or f"p{priority_rank if priority_rank is not None else 'all'}")
            target_out = out_dir or (base_db.parent / "drop230_visual")
            target_out.mkdir(parents=True, exist_ok=True)
            audit_stats = _audit_and_render_uids(
                bconn,
                new_uids,
                uid_to_pdf,
                out_dir=target_out,
                wave_label=wave_label,
                render=render,
                dpi=dpi,
            )
            res["audit"] = audit_stats
    finally:
        bconn.close()

    # Step 6: Mark promoted inside queue_db (strictly idempotent)
    qconn2 = connect_db(str(queue_db), timeout=30.0)
    try:
        promoted_cnt = mark_files_promoted(qconn2, all_fids)
        res["marked_promoted"] = promoted_cnt
    finally:
        qconn2.close()

    return res


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Promote completed bg_ocr_queue.db wave into base.db (Drop 230).")
    ap.add_argument("--queue-db", default=str(get_default_base_db().parent / "bg_ocr_queue.db"))
    ap.add_argument("--base-db", default=str(get_default_base_db()))
    ap.add_argument("--wave", default=None)
    ap.add_argument("--priority", type=int, default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--commit-batch-size", type=int, default=50)
    ap.add_argument("--abr-mode", choices=["rest", "cli"], default="rest")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args(argv)

    res = promote_wave(
        Path(args.queue_db),
        Path(args.base_db),
        wave_tag=args.wave,
        priority_rank=args.priority,
        limit=int(args.limit),
        execute=(bool(args.execute) and not bool(args.dry_run)),
        render=bool(args.render),
        dpi=int(args.dpi),
        out_dir=Path(args.out_dir) if args.out_dir else None,
        commit_batch_size=int(args.commit_batch_size),
        abr_mode=args.abr_mode,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
