# -*- coding: utf-8 -*-
"""Drop 182 Step 2: Targeted local re-OCR of ALL remaining detail-page subtotal mismatches ($0).

Re-OCRs ONLY mismatched pages (NEVER full PDFs) using Drop 180/181 enhanced L0:
  - Primary engine: NdlOcrEngine (assigned across NPU/GPU/CPU workers via run_batch device policy)
  - Second opinion (ONLY when primary still yields diff != 0): RapidOcrEngine() (PPOCRV6 / small / japan)
  - HSV red-stamp 2-pass ink removal is automatically enabled inside extract_page_raw().
  - Strict adoption gate: adopt ONLY when new_abs_diff == 0 OR (new_abs_diff < old_abs_diff
    AND new_detail_rows >= old_detail_rows AND new_sub is plausible).
  - Drop 179 collision protection: inherit existing entity_id / cleaned_* on matching rows;
    sync_entity_sequences() before any new entity allocation via register_or_get_entity() + ABR/NTA.
  - Resumable JSONL progress log so interrupted runs resume cleanly without duplicate work.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import multiprocessing
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.base_db.inserters import _insert_detail_row
from pipeline.base_db.metadata import _parse_era_to_iso
from pipeline.cleansing import AbrGeocoderResolver, clean_address, clean_name
from pipeline.detail_page_auditor import audit_detail_page_subtotals
from pipeline.entity_id import LocalNtaCorporateResolver, register_or_get_entity, sync_entity_sequences
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso
from pipeline.paths import get_default_base_db, get_default_batch_db, get_default_public_db, get_private_data_dir
from run_batch import _assign_worker_devices

configure_utf8_stdio()

TABLES: Dict[int, Dict[str, str]] = {
    5: {"table": "form_05_grant_income", "name": "grantor_name_raw", "addr": "office_address_raw", "occ": "", "item": ""},
    7: {"table": "form_07_donations", "name": "donor_name_raw", "addr": "address_raw", "occ": "occupation_raw", "item": "donor_category"},
    14: {"table": "form_14_ordinary_expenses", "name": "payee_name_raw", "addr": "address_raw", "occ": "", "item": "item_category"},
    15: {"table": "form_15_political_expenses", "name": "payee_name_raw", "addr": "address_raw", "occ": "", "item": "item_category"},
    16: {"table": "form_16_grants_detail", "name": "recipient_name_raw", "addr": "office_address_raw", "occ": "", "item": "expense_item_raw"},
}

CAT_PRIORITY = {"政党": 0, "政治資金団体": 1, "政党の支部": 2, "国会議員関係政治団体": 2, "その他の政治団体": 3}
FORM_PRIORITY = {5: 0, 16: 1, 15: 2, 7: 3, 14: 4}

# Per-worker singletons
_W_NDL: Any = None
_W_RAPID: Any = None
_W_CACHE: Any = None
_W_DEV: str = "cpu"
_W_THREADS: Optional[int] = 2


def _init_worker(device_queue: Any) -> None:
    global _W_NDL, _W_RAPID, _W_CACHE, _W_DEV, _W_THREADS
    import os as _os

    # Pin BLAS/OMP threads BEFORE importing ONNX/OpenVINO engines to prevent CPU thrashing
    _os.environ["OMP_NUM_THREADS"] = "2"
    _os.environ["OPENBLAS_NUM_THREADS"] = "2"
    _os.environ["MKL_NUM_THREADS"] = "2"

    from pipeline.extractor import PdfDocumentCache, RapidOcrEngine

    dev, threads = device_queue.get()
    _W_DEV = dev
    _W_THREADS = max(1, min(int(threads or 2), 2))
    _W_RAPID = RapidOcrEngine(intra_threads=2)  # Drop 181 default: PPOCRV6 / small / japan (ONNX threads capped to avoid thrashing)
    _W_NDL = None  # Lazy-init ONLY for selective second-opinion pages
    _W_CACHE = PdfDocumentCache()


def _get_ndl_engine() -> Any:
    global _W_NDL
    if _W_NDL is None:
        from pipeline.extractor import NdlOcrEngine
        _W_NDL = NdlOcrEngine(device=_W_DEV, intra_threads=_W_THREADS)
    return _W_NDL


def _pick_amount(row: Dict[str, Any]) -> Optional[int]:
    if row.get("amount") is not None:
        try:
            return int(row["amount"])
        except Exception:
            pass
    cands = row.get("amount_candidates") or []
    if cands:
        try:
            return int(cands[0])
        except Exception:
            pass
    return None


def _eval_extraction(res: Any) -> Tuple[int, int, int, Optional[int], Optional[int]]:
    """Return (det_rows, non_null_det_rows, det_sum, sub_amt, abs_diff_or_none)."""
    raw_rows = res.raw_rows or []
    det_rows = 0
    non_null_det_rows = 0
    det_sum = 0
    sub_from_row: Optional[int] = None
    for r in raw_rows:
        rk = str(r.get("row_kind") or "detail")
        a = _pick_amount(r)
        if rk == "detail":
            det_rows += 1
            if a is not None:
                det_sum += int(a)
                if int(a) > 0:
                    non_null_det_rows += 1
        elif rk == "page_subtotal" and a is not None and sub_from_row is None:
            sub_from_row = int(a)
    sub_amt = int(res.page_total) if res.page_total is not None else sub_from_row
    if sub_amt is None or sub_amt < 0:
        return det_rows, non_null_det_rows, det_sum, None, None
    return det_rows, non_null_det_rows, det_sum, sub_amt, abs(det_sum - sub_amt)


def _should_adopt(
    old_abs: int,
    old_det_rows: int,
    old_non_null_rows: int,
    old_sub: int,
    new_det_rows: int,
    new_non_null_rows: int,
    new_det_sum: int,
    new_sub: Optional[int],
    new_abs: Optional[int],
) -> Tuple[bool, str]:
    """Strict safety adoption gate with Drop 183 refinements for genuine empty/cleaned exact pages."""
    if new_sub is None or new_abs is None or new_sub < 0:
        return False, "no_subtotal"
    if new_abs == 0:
        if new_sub == 0 and new_non_null_rows == 0:
            if old_sub == 0:
                return True, "adopted_exact"
            return False, "false_zero_blocked"
        if new_sub == 0 and new_det_rows > 0 and old_sub == 0:
            return True, "adopted_exact"
        if new_non_null_rows >= old_non_null_rows or old_non_null_rows == 0:
            return True, "adopted_exact"
        if new_non_null_rows > 0 and new_sub > 0:
            if new_sub == old_sub or new_non_null_rows >= max(1, old_non_null_rows - 3):
                return True, "adopted_exact"
        return False, "exact_but_lost_amounts"
    # Never replace valid detail rows with empty or bogus tiny subtotal
    if new_det_rows == 0 and old_det_rows > 0:
        return False, "empty_drop"
    if new_sub <= 100 and new_det_sum >= 1000:
        return False, "bogus_tiny_sub"
    if new_non_null_rows < old_non_null_rows:
        return False, "lost_amounts"
    if new_abs < old_abs and new_abs <= old_abs * 0.5 and new_det_rows >= old_det_rows:
        return True, "adopted_improved"
    return False, "not_improved"


def _norm_key(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000・･'\"`´!！。、,.]+", "", unicodedata.normalize("NFKC", str(s or ""))).lower()


def _serialize_res(res: Any, engine_tag: str, dev_tag: str) -> Dict[str, Any]:
    rows_out: List[Dict[str, Any]] = []
    for r in (res.raw_rows or []):
        rows_out.append({
            "row_kind": str(r.get("row_kind") or "detail"),
            "item_name": r.get("item_name"),
            "amount": _pick_amount(r),
            "date_str": r.get("date_str"),
            "payer_or_payee": r.get("payer_or_payee"),
            "address": r.get("address"),
            "occupation": r.get("occupation"),
            "remarks": r.get("remarks"),
            "raw_text": r.get("raw_text"),
            "confidence": r.get("confidence"),
            "confidence_flags": r.get("confidence_flags"),
            "page_category": r.get("page_category"),
        })
    det_rows, non_null_det_rows, det_sum, sub_amt, abs_diff = _eval_extraction(res)
    return {
        "engine": engine_tag,
        "device": dev_tag,
        "has_red_stamp": bool(res.has_red_stamp),
        "page_total": int(res.page_total) if res.page_total is not None else None,
        "det_rows": det_rows,
        "non_null_det_rows": non_null_det_rows,
        "det_sum": det_sum,
        "sub_amt": sub_amt,
        "abs_diff": abs_diff,
        "rows": rows_out,
    }


def _reocr_one_page(task: Dict[str, Any]) -> Dict[str, Any]:
    """Worker: run RapidOCR PPOCRV6 first (fast, new Drop 181 engine) + selective NdlOcrEngine second opinion."""
    from pipeline.extractor import extract_page_raw

    t0 = time.perf_counter()
    fn = int(task["form_no"])
    fp = str(task["file_path"])
    fid = int(task["file_id"])
    pg = int(task["page_no"])
    old_abs = int(task["abs_diff_yen"])
    old_det_rows = int(task["detail_rows"])
    old_non_null_rows = int(task.get("old_non_null_rows", 0))
    old_sub = int(task.get("subtotal_amount") or 0)

    try:
        # Pass 1: RapidOcrEngine (PPOCRV6 / small / japan + HSV red-stamp 2-pass decode)
        r1 = extract_page_raw(
            _W_CACHE, _W_RAPID, fid, fp, pg,
            dpi=300, enable_column_constraints=True, forms_mode="all",
            subdivide_tall_bands=False, force_form_no=fn,
        )
        best = _serialize_res(r1, "rapid_ppocrv6", "cpu")

        # Pass 1b: RapidOcrEngine with subdivide_tall_bands=True when Pass 1 got 0 rows or missed subtotal
        if best["abs_diff"] != 0 and (best["det_rows"] == 0 or best["sub_amt"] is None):
            r1b = extract_page_raw(
                _W_CACHE, _W_RAPID, fid, fp, pg,
                dpi=300, enable_column_constraints=True, forms_mode="all",
                subdivide_tall_bands=True, force_form_no=fn,
            )
            cand_b = _serialize_res(r1b, "rapid_ppocrv6_subdiv", "cpu")
            if cand_b["abs_diff"] == 0 or (
                cand_b["abs_diff"] is not None
                and (best["abs_diff"] is None or cand_b["abs_diff"] < best["abs_diff"])
                and cand_b["det_rows"] >= best["det_rows"]
            ):
                best = cand_b

        # Pass 2: Selective NdlOcrEngine second opinion ONLY when --with-ndl is explicitly passed
        need_ndl = (
            bool(task.get("use_ndl"))
            and best["abs_diff"] != 0
            and (
                best["has_red_stamp"]
                or old_det_rows == 0
                or best["det_rows"] == 0
                or fn in (5, 16)
                or old_abs >= 1_000_000
            )
        )
        if need_ndl:
            ndl = _get_ndl_engine()
            use_subdiv = (old_det_rows == 0 or best["det_rows"] == 0)
            r2 = extract_page_raw(
                _W_CACHE, ndl, fid, fp, pg,
                dpi=300, enable_column_constraints=True, forms_mode="all",
                subdivide_tall_bands=use_subdiv, force_form_no=fn,
            )
            cand_n = _serialize_res(r2, "ndl_subdiv" if use_subdiv else "ndl", _W_DEV)
            if cand_n["abs_diff"] == 0 or (
                cand_n["abs_diff"] is not None
                and (best["abs_diff"] is None or cand_n["abs_diff"] < best["abs_diff"])
                and cand_n["det_rows"] >= best["det_rows"]
                and cand_n["non_null_det_rows"] >= best["non_null_det_rows"]
            ):
                best = cand_n

        adopt, reason = _should_adopt(
            old_abs, old_det_rows, old_non_null_rows, old_sub,
            best["det_rows"], best["non_null_det_rows"], best["det_sum"], best["sub_amt"], best["abs_diff"],
        )
        return {
            "ok": True,
            "task": task,
            "adopt": adopt,
            "reason": reason,
            "best": best,
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }
    except Exception as exc:
        return {
            "ok": False,
            "task": task,
            "adopt": False,
            "reason": f"error:{type(exc).__name__}:{exc}",
            "best": None,
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }


def _apply_adopted_page(
    base_conn: sqlite3.Connection,
    addr_resolver: Any,
    corp_resolver: Any,
    task: Dict[str, Any],
    best: Dict[str, Any],
    reason: str,
    now: str,
) -> Dict[str, int]:
    """Replace page rows in base.db while inheriting existing entity_id/cleaned_* and protecting entity_sequences."""
    fn = int(task["form_no"])
    spec = TABLES[fn]
    tbl = spec["table"]
    uid = int(task["report_uid"])
    fid = int(task["file_id"])
    pg = int(task["page_no"])
    ncol = spec["name"]
    acol = spec["addr"]

    old_rows = base_conn.execute(
        f"SELECT job_id, row_kind, {ncol}, amount, date_iso, {acol}, cleaned_name, name_entity_key, "
        f"cleaned_address, address_entity_key, postal_code, prefecture, cleaned_occupation, entity_id "
        f"FROM {tbl} WHERE report_uid=? AND file_id=? AND page_no=?",
        (uid, fid, pg),
    ).fetchall()
    job_id = int(old_rows[0][0]) if old_rows else 0
    if job_id == 0:
        jr = base_conn.execute(
            "SELECT job_id FROM page_jobs WHERE file_id=? AND page_no=? LIMIT 1", (fid, pg)
        ).fetchone()
        job_id = int(jr[0]) if jr else 0

    # Build inheritance lookup keyed by (date_iso, amount, norm_name) and (amount, norm_name)
    by_dam: Dict[Tuple[str, Optional[int], str], Tuple[Any, ...]] = {}
    by_am: Dict[Tuple[Optional[int], str], Tuple[Any, ...]] = {}
    for rr in old_rows:
        if rr[1] != "detail" or not rr[13]:
            continue
        nk = _norm_key(rr[6] or rr[2])
        if not nk:
            continue
        ent_tup = (rr[6], rr[7], rr[8], rr[9], rr[10], rr[11], rr[12], rr[13])
        by_dam[(str(rr[4] or ""), rr[3], nk)] = ent_tup
        by_am[(rr[3], nk)] = ent_tup

    # Get report hint_prefecture
    pr_r = base_conn.execute("SELECT pref_code FROM base_reports WHERE report_uid=?", (uid,)).fetchone()
    hint_pref = ""
    if pr_r and pr_r[0]:
        from pipeline.base_db.schema import PREF_CODE_TO_NAME
        hint_pref = PREF_CODE_TO_NAME.get(str(pr_r[0]).zfill(2), "")

    # Delete existing rows for this exact (report_uid, file_id, page_no) and insert new rows
    base_conn.execute(f"DELETE FROM {tbl} WHERE report_uid=? AND file_id=? AND page_no=?", (uid, fid, pg))

    flag_tag = f"DROP182_REOCR_{best['engine'].upper()}_{reason.upper()}"
    inherited_cnt = 0
    new_alloc_cnt = 0
    rows_to_insert = list(best["rows"])

    # Ensure single page_subtotal row exists matching best['sub_amt'] if not already present in raw_rows
    has_sub_row = any(r.get("row_kind") == "page_subtotal" and r.get("amount") is not None for r in rows_to_insert)
    if not has_sub_row and best.get("sub_amt") is not None:
        rows_to_insert.append({
            "row_kind": "page_subtotal",
            "item_name": "この頁の小計",
            "amount": int(best["sub_amt"]),
            "date_str": None,
            "payer_or_payee": None,
            "address": None,
            "occupation": None,
            "remarks": None,
            "raw_text": f"この頁の小計 | {int(best['sub_amt']):,}",
            "confidence": 0.9,
            "confidence_flags": json.dumps([flag_tag], ensure_ascii=False),
            "page_category": None,
        })

    for r_idx, pr in enumerate(rows_to_insert):
        pr_copy = dict(pr)
        cf_arr: List[str] = []
        raw_cf = pr_copy.get("confidence_flags")
        if raw_cf:
            try:
                parsed = json.loads(raw_cf)
                cf_arr = parsed if isinstance(parsed, list) else [str(parsed)]
            except Exception:
                cf_arr = [str(raw_cf)]
        if flag_tag not in cf_arr:
            cf_arr.append(flag_tag)
        pr_copy["confidence_flags"] = json.dumps(cf_arr, ensure_ascii=False)

        if pr_copy.get("row_kind") == "detail":
            nk = _norm_key(pr_copy.get("payer_or_payee"))
            amt = pr_copy.get("amount")
            diso = _parse_era_to_iso(pr_copy.get("date_str")) or ""
            inh = by_dam.get((diso, amt, nk)) or by_am.get((amt, nk)) if nk else None
            if inh is not None:
                (
                    pr_copy["cleaned_name"],
                    pr_copy["name_entity_key"],
                    pr_copy["cleaned_address"],
                    pr_copy["address_entity_key"],
                    pr_copy["postal_code"],
                    pr_copy["prefecture"],
                    pr_copy["cleaned_occupation"],
                    pr_copy["entity_id"],
                ) = inh
                inherited_cnt += 1
            elif nk and pr_copy.get("payer_or_payee"):
                # Genuinely new counterparty row: clean + ABR/NTA + safe register_or_get_entity
                cn = clean_name(str(pr_copy["payer_or_payee"]))
                pr_copy["cleaned_name"] = cn.cleaned_text or str(pr_copy["payer_or_payee"])
                pr_copy["name_entity_key"] = cn.entity_key or pr_copy["cleaned_name"]
                ca = clean_address(str(pr_copy.get("address") or ""), resolver=addr_resolver, hint_prefecture=hint_pref)
                pr_copy["cleaned_address"] = ca.cleaned_text or ""
                pr_copy["address_entity_key"] = ca.entity_key or ""
                pr_copy["postal_code"] = str(ca.extra.get("postal_code") or "")
                pr_copy["prefecture"] = str(ca.extra.get("prefecture") or hint_pref or "")
                is_org = bool(cn.extra.get("is_organization"))
                cname_s = pr_copy["cleaned_name"]
                is_pol = any(k in cname_s for k in ("党", "支部", "後援会", "政治", "連盟", "協議会", "政経", "連合会", "選挙"))
                if fn in (5, 16) or is_pol:
                    etype = "political_org"
                elif fn == 7 and pr_copy.get("item_name") == "個人" and not is_org:
                    etype = "individual"
                elif is_org:
                    etype = "corporation"
                else:
                    etype = "individual" if fn == 7 else "unidentified_corp"
                eid = register_or_get_entity(
                    base_conn,
                    entity_type=etype,
                    canonical_name=cname_s,
                    entity_key=pr_copy["name_entity_key"],
                    prefecture=pr_copy["prefecture"],
                    address=pr_copy["cleaned_address"],
                    address_key=pr_copy["address_entity_key"],
                    resolver=corp_resolver if etype in ("corporation", "unidentified_corp", "political_org") else None,
                    is_private=True,
                )
                pr_copy["entity_id"] = eid
                new_alloc_cnt += 1

        _insert_detail_row(
            base_conn, fn, uid, fid, job_id, pg, r_idx, pr_copy, now,
            page_category=pr_copy.get("page_category"),
            hint_prefecture=hint_pref,
            address_resolver=addr_resolver,
        )
    return {"inserted": len(rows_to_insert), "inherited": inherited_cnt, "new_alloc": new_alloc_cnt}


def _load_done_keys(progress_path: Path) -> Set[Tuple[int, int, int, int]]:
    done: Set[Tuple[int, int, int, int]] = set()
    if not progress_path.is_file():
        return done
    with open(progress_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                done.add((int(rec["form_no"]), int(rec["report_uid"]), int(rec["file_id"]), int(rec["page_no"])))
            except Exception:
                continue
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Drop 182 Step 2 targeted re-OCR of all remaining mismatched pages.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--batch-db", default=str(get_default_batch_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--progress-jsonl", default=str(get_private_data_dir() / "drop182_reocr_progress.jsonl"))
    parser.add_argument("--prev-progress-jsonl", default="", help="Optional previous run JSONL to filter by --only-statuses")
    parser.add_argument("--only-statuses", default="", help="Optional comma-separated statuses from --prev-progress-jsonl")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--device", default="auto", choices=["auto", "npu", "gpu", "cpu"])
    parser.add_argument("--with-ndl", action="store_true", help="Enable optional selective NdlOcrEngine Pass 2 (default: RapidOCR PPOCRV6 only)")
    parser.add_argument("--max-pages", type=int, default=0, help="0 = ALL remaining mismatched pages (default)")
    parser.add_argument("--commit-chunk", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    progress_path = Path(args.progress_jsonl)
    done_keys = _load_done_keys(progress_path)

    allowed_prev_keys: Optional[Set[Tuple[int, int, int, int]]] = None
    if args.prev_progress_jsonl and args.only_statuses:
        want_statuses = {s.strip() for s in args.only_statuses.split(",") if s.strip()}
        prev_p = Path(args.prev_progress_jsonl)
        if not prev_p.is_file():
            raise FileNotFoundError(f"--prev-progress-jsonl not found: {prev_p}")
        allowed_prev_keys = set()
        with open(prev_p, encoding="utf-8") as pf:
            for line in pf:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if str(rec.get("status") or "") in want_statuses:
                        allowed_prev_keys.add(
                            (int(rec["form_no"]), int(rec["report_uid"]), int(rec["file_id"]), int(rec["page_no"]))
                        )
                except Exception:
                    continue

    b_ro = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    p_ro = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0) if Path(args.public_db).is_file() else None
    non_null_map: Dict[Tuple[int, int, int, int], int] = {}
    try:
        audit = audit_detail_page_subtotals(b_ro, public_conn=p_ro, min_diff=1)
        mismatches = audit["mismatches"]
        for fn, spec in TABLES.items():
            tbl = spec["table"]
            for uid, fid, pg, nn_cnt in b_ro.execute(
                f"SELECT report_uid, file_id, page_no, "
                f"SUM(CASE WHEN row_kind='detail' AND amount IS NOT NULL AND amount > 0 THEN 1 ELSE 0 END) "
                f"FROM {tbl} GROUP BY report_uid, file_id, page_no"
            ).fetchall():
                non_null_map[(int(fn), int(uid), int(fid), int(pg))] = int(nn_cnt or 0)
    finally:
        b_ro.close()
        if p_ro is not None:
            p_ro.close()

    # Filter out already processed (resumable), non-matching previous status, and missing PDFs
    targets: List[Dict[str, Any]] = []
    skipped_done = 0
    skipped_missing = 0
    skipped_status = 0
    for m in mismatches:
        key = (int(m["form_no"]), int(m["report_uid"]), int(m["file_id"]), int(m["page_no"]))
        if allowed_prev_keys is not None and key not in allowed_prev_keys:
            skipped_status += 1
            continue
        if key in done_keys:
            skipped_done += 1
            continue
        fp = str(m.get("file_path") or "")
        if not fp or not os.path.isfile(fp):
            skipped_missing += 1
            continue
        m["old_non_null_rows"] = non_null_map.get(key, 0)
        m["use_ndl"] = bool(args.with_ndl)
        targets.append(m)

    # Sort: priority org category -> priority form -> descending abs_diff_yen
    targets.sort(
        key=lambda m: (
            CAT_PRIORITY.get(str(m.get("org_category") or ""), 9),
            FORM_PRIORITY.get(int(m["form_no"]), 9),
            -int(m["abs_diff_yen"]),
        )
    )
    if args.max_pages and args.max_pages > 0:
        targets = targets[: args.max_pages]

    by_form = Counter(int(t["form_no"]) for t in targets)
    by_cat = Counter(str(t.get("org_category") or "") for t in targets)
    print(
        f"[PLAN] total_mismatches={len(mismatches)} skipped_status={skipped_status} already_done={skipped_done} "
        f"missing_pdf={skipped_missing} selected={len(targets)} "
        f"workers={args.workers} device={args.device}",
        flush=True,
    )
    print(f"[PLAN] by_form={dict(sorted(by_form.items()))} by_cat={dict(by_cat.most_common())}", flush=True)

    if not args.execute or args.dry_run:
        print("[DRY-RUN] Exiting without running OCR.")
        return

    if not targets:
        print("[EXECUTE] No remaining pages to process.")
        return

    # Sync entity_sequences between batch.db and base.db before opening pool (Drop 179 protection)
    base_conn = sqlite3.connect(args.base_db, timeout=30.0)
    base_conn.execute("PRAGMA journal_mode=WAL")
    base_conn.execute("PRAGMA busy_timeout=30000")
    batch_path = Path(args.batch_db)
    if batch_path.is_file():
        batch_conn = sqlite3.connect(str(batch_path), timeout=30.0)
        batch_conn.execute("PRAGMA journal_mode=WAL")
        batch_conn.execute("PRAGMA busy_timeout=30000")
        try:
            hwm = sync_entity_sequences(batch_conn, base_conn)
            base_conn.commit()
            sync_entity_sequences(base_conn, batch_conn)
            batch_conn.commit()
            print(f"[SEQ-SYNC] synced base.db <-> batch.db: {hwm}", flush=True)
        finally:
            batch_conn.close()

    addr_resolver = AbrGeocoderResolver(mode="rest")
    addr_resolver.preflight_check()
    corp_resolver = LocalNtaCorporateResolver()

    worker_cfgs = _assign_worker_devices(max(1, args.workers), args.device)
    print(f"[EXECUTE] Starting Pool with devices={worker_cfgs}", flush=True)

    ctx = multiprocessing.get_context("spawn")
    dev_q = ctx.Queue()
    for cfg in worker_cfgs:
        dev_q.put(cfg)

    stats = Counter()
    total_inh = 0
    total_new_alloc = 0
    t_start = time.perf_counter()
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()
    uncommitted = 0

    try:
        with open(progress_path, "a", encoding="utf-8") as logf:
            with ctx.Pool(processes=len(worker_cfgs), initializer=_init_worker, initargs=(dev_q,)) as pool:
                for idx, res in enumerate(pool.imap_unordered(_reocr_one_page, targets, chunksize=1), 1):
                    task = res["task"]
                    best = res.get("best")
                    reason = res["reason"]
                    adopt = bool(res.get("adopt") and best is not None)
                    eng = best["engine"] if best else "none"
                    if adopt:
                        ap = _apply_adopted_page(base_conn, addr_resolver, corp_resolver, task, best, reason, now)
                        total_inh += ap["inherited"]
                        total_new_alloc += ap["new_alloc"]
                        stats[reason] += 1
                        stats[f"eng:{eng}"] += 1
                        uncommitted += 1
                        if uncommitted >= args.commit_chunk:
                            base_conn.commit()
                            uncommitted = 0
                    else:
                        stats[reason.split(":", 1)[0]] += 1

                    rec = {
                        "form_no": int(task["form_no"]),
                        "report_uid": int(task["report_uid"]),
                        "file_id": int(task["file_id"]),
                        "page_no": int(task["page_no"]),
                        "adopt": adopt,
                        "status": reason[:80],
                        "engine": eng,
                        "old_abs": int(task["abs_diff_yen"]),
                        "new_abs": best["abs_diff"] if best else None,
                        "old_rows": int(task["detail_rows"]),
                        "old_non_null": int(task.get("old_non_null_rows", 0)),
                        "new_rows": best["det_rows"] if best else None,
                        "new_non_null": best["non_null_det_rows"] if best else None,
                        "has_red_stamp": best["has_red_stamp"] if best else False,
                        "elapsed_s": res["elapsed_s"],
                    }
                    logf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    if idx % 25 == 0 or idx == len(targets):
                        logf.flush()
                        el = max(0.01, time.perf_counter() - t_start)
                        rate = idx / el
                        eta = (len(targets) - idx) / rate if rate > 0 else 0
                        print(
                            f"[PROGRESS] {idx}/{len(targets)} ({idx/len(targets)*100:.1f}%) "
                            f"rate={rate:.2f}p/s eta={eta/60:.1f}m "
                            f"exact={stats['adopted_exact']} improved={stats['adopted_improved']} "
                            f"unchanged={stats['not_improved']} err={stats['error']}",
                            flush=True,
                        )
        if uncommitted > 0:
            base_conn.commit()
        # Keep batch.db sequences synced forward after any new entity allocations
        if batch_path.is_file() and total_new_alloc > 0:
            batch_conn = sqlite3.connect(str(batch_path), timeout=30.0)
            try:
                sync_entity_sequences(base_conn, batch_conn)
                batch_conn.commit()
            finally:
                batch_conn.close()
    finally:
        addr_resolver.close()
        base_conn.close()

    elapsed = round(time.perf_counter() - t_start, 2)
    print(
        json.dumps(
            {
                "elapsed_s": elapsed,
                "processed": len(targets),
                "rate_ps": round(len(targets) / max(0.01, elapsed), 2),
                "stats": dict(stats),
                "inherited_entities": total_inh,
                "new_allocated_entities": total_new_alloc,
            },
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
