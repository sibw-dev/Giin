# -*- coding: utf-8 -*-
"""Stratified OCR Gold Set builder & offline accuracy evaluator (Priority 1 / Drop 180).

Builds a reproducible, stratified benchmark manifest from verified ground-truth entries
in `seijishikin_overrides/R7_verified.json`, and scores raw `base.db` OCR or Gemini VLM
outputs on report-level exact match, field-level exact match, 6-identity pass rate,
silent false-pass rate, source-error overcorrection count, U/V & K/L/M swaps, and cost.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .gemini_summary_verifier import (
    ALL_18_KEYS,
    _distinct_pages,
    compare_record_against_truth,
    select_summary_pages,
)
from .io_utils import safe_replace, utc_now_iso
from scripts.sync_muse_sheet_overrides import validate_accounting_identities

GOLDSET_STRATA: Tuple[str, ...] = (
    "source_error",
    "correction_or_handwritten",
    "dual_column_pref",
    "multipage_56",
    "national_soumu",
    "standard_pref",
)

_DUAL_COL_PREFS = frozenset({"東京都", "鳥取県"})


def classify_goldset_stratum(entry: Dict[str, Any], meta: Dict[str, Any]) -> str:
    """Deterministically assign one stratum label for stratified evaluation."""
    note = str(entry.get("note") or "")
    pdf_name = str(meta.get("source_pdf_name") or "")
    pref = str(meta.get("prefecture") or "")
    if "原本" in note and any(k in note for k in ("不整合", "誤", "空欄", "欠落", "差")):
        return "source_error"
    if any(k in note for k in ("手書き", "訂正", "取消線", "訂正印")):
        return "correction_or_handwritten"
    if (
        "都団体" in note
        or "県団体" in note
        or "2欄" in note
        or pref in _DUAL_COL_PREFS
        or any(p in pdf_name for p in _DUAL_COL_PREFS)
    ):
        return "dual_column_pref"
    if bool(meta.get("has_multipage_56")):
        return "multipage_56"
    if "総務省" in pdf_name or pref == "総務省":
        return "national_soumu"
    return "standard_pref"


def _save_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    safe_replace(tmp, path)


def build_stratified_goldset(
    verified_json_path: Path,
    public_conn: sqlite3.Connection,
    base_conn: sqlite3.Connection,
    *,
    n: int = 240,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build a deterministic stratified Gold Set manifest from `R7_verified.json`."""
    ver_data = json.loads(Path(verified_json_path).read_text(encoding="utf-8"))
    by_stratum: Dict[str, List[Dict[str, Any]]] = {s: [] for s in GOLDSET_STRATA}
    seen_uids: set[int] = set()

    for pdf_name, entry in sorted(ver_data.items()):
        if not isinstance(entry, dict) or not str(entry.get("report_uid", "")).isdigit():
            continue
        uid = int(entry["report_uid"])
        if uid in seen_uids:
            continue
        if any(entry.get(k) is None for k in ALL_18_KEYS):
            continue
        try:
            truth = {k: int(entry[k]) for k in ALL_18_KEYS}
        except (TypeError, ValueError):
            continue

        row = public_conn.execute(
            "SELECT r.org_unique_entity_id, r.source_pdf_name, e.canonical_name, "
            "e.prefecture, o.org_category "
            "FROM reports r "
            "JOIN entities e ON e.unique_entity_id = r.org_unique_entity_id "
            "JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id "
            "WHERE r.report_uid = ?",
            (uid,),
        ).fetchone()
        if row is None:
            continue

        pinfo = select_summary_pages(base_conn, uid)
        fp = str(pinfo.get("file_path") or "")
        if not fp or not Path(fp).is_file():
            continue

        has_multipage_56 = (
            len(_distinct_pages(base_conn, "form_05_grant_income", uid)) >= 2
            or len(_distinct_pages(base_conn, "form_06_other_income", uid)) >= 2
        )
        meta = {
            "report_uid": uid,
            "org_unique_entity_id": str(row[0] or ""),
            "source_pdf_name": str(row[1] or pdf_name),
            "canonical_name": str(row[2] or entry.get("name") or ""),
            "prefecture": str(row[3] or ""),
            "org_category": str(row[4] or ""),
            "file_path": fp,
            "page_nos": list(pinfo.get("page_nos") or []),
            "form13_missing": bool(pinfo.get("form13_missing")),
            "multi_part_pdf": bool(pinfo.get("multi_part_pdf")),
            "has_multipage_56": has_multipage_56,
            "truth_note": str(entry.get("note") or ""),
            "truth_identity_errors": validate_accounting_identities(truth),
        }
        stratum = classify_goldset_stratum(entry, meta)
        meta["stratum"] = stratum
        meta["truth"] = truth
        by_stratum[stratum].append(meta)
        seen_uids.add(uid)

    for s in GOLDSET_STRATA:
        by_stratum[s].sort(key=lambda x: x["report_uid"])

    quota = max(1, int(n) // len(GOLDSET_STRATA))
    selected: List[Dict[str, Any]] = []
    picked_uids: set[int] = set()
    for s in GOLDSET_STRATA:
        for item in by_stratum[s][:quota]:
            if len(selected) >= n:
                break
            selected.append(item)
            picked_uids.add(item["report_uid"])

    # Fill remainder deterministically from non-empty strata in priority order.
    if len(selected) < n:
        for s in GOLDSET_STRATA:
            for item in by_stratum[s]:
                if len(selected) >= n:
                    break
                if item["report_uid"] in picked_uids:
                    continue
                selected.append(item)
                picked_uids.add(item["report_uid"])

    selected.sort(key=lambda x: (GOLDSET_STRATA.index(x["stratum"]), x["report_uid"]))
    counts = Counter(x["stratum"] for x in selected)
    manifest: Dict[str, Any] = {
        "schema_version": "goldset_r7_v1",
        "created_at": utc_now_iso(),
        "source_verified_json": str(verified_json_path),
        "requested_n": int(n),
        "total_items": len(selected),
        "available_by_stratum": {s: len(by_stratum[s]) for s in GOLDSET_STRATA},
        "selected_by_stratum": {s: int(counts.get(s, 0)) for s in GOLDSET_STRATA},
        "items": selected,
    }
    if output_path is not None:
        _save_json_atomic(Path(output_path), manifest)
    return manifest


def extract_base_db_raw_summary_predictions(
    base_conn: sqlite3.Connection,
    report_uids: Sequence[int],
) -> Dict[int, Dict[str, int]]:
    """Read raw pre-override OCR summary rows (`form_02_summary` + `form_13_expense_summary`)."""
    out: Dict[int, Dict[str, int]] = {}
    if not report_uids:
        return out

    f2_map: Dict[str, str] = {
        "carried_over_prev": "carry_over_prev",
        "income_current_year": "income_current_year",
        "income_total": "total_income",
        "expenditure_total": "total_expense",
        "carried_over_next": "carry_over_next",
        "dues_amount": "dues_amount",
        "donation_individual": "donation_individual",
        "donation_corp": "donation_corp",
        "donation_political_org": "donation_political_org",
        "donation_subtotal": "donation_subtotal",
        "donation_anonymous": "donation_anonymous",
        "donation_total": "donation_total",
        "business_income_total": "business_income_total",
        "loan_income_total": "loan_income_total",
        "grant_income_total": "grant_income_total",
        "other_income_total": "other_income_total",
        "ordinary_expense_total": "ordinary_expense_total",
        "political_expense_total": "political_expense_total",
    }
    f2_cols = ", ".join(f2_map.values())
    chunk_size = 500
    uids = [int(u) for u in report_uids]
    for i in range(0, len(uids), chunk_size):
        chunk = uids[i : i + chunk_size]
        ph = ",".join("?" * len(chunk))
        f2_rows = base_conn.execute(
            f"SELECT report_uid, {f2_cols} FROM form_02_summary "
            f"WHERE report_uid IN ({ph}) ORDER BY id ASC",
            chunk,
        ).fetchall()
        for r in f2_rows:
            uid = int(r[0])
            vals = out.setdefault(uid, {k: 0 for k in ALL_18_KEYS})
            for idx, k in enumerate(f2_map.keys(), start=1):
                v = r[idx]
                vals[k] = int(v) if v is not None else 0

        f13_rows = base_conn.execute(
            f"SELECT report_uid, ordinary_expense_total, political_expense_total "
            f"FROM form_13_expense_summary WHERE report_uid IN ({ph}) ORDER BY id ASC",
            chunk,
        ).fetchall()
        for uid_raw, ord_v, pol_v in f13_rows:
            uid = int(uid_raw)
            vals = out.setdefault(uid, {k: 0 for k in ALL_18_KEYS})
            if ord_v is not None:
                vals["ordinary_expense_total"] = int(ord_v)
            if pol_v is not None:
                vals["political_expense_total"] = int(pol_v)
    return out


def _empty_bucket() -> Dict[str, Any]:
    return {
        "total": 0,
        "evaluated": 0,
        "report_exact_all18": 0,
        "field_exact_count": 0,
        "field_total_count": 0,
        "identity_pass_count": 0,
        "false_pass_count": 0,
        "source_error_overcorrection_count": 0,
        "uv_swap_count": 0,
        "klm_swap_count": 0,
        "vlm_escalated_count": 0,
        "total_cost_usd": 0.0,
    }


def _finalize_bucket(b: Dict[str, Any]) -> Dict[str, Any]:
    n = int(b["total"])
    ev = int(b["evaluated"])
    ft = int(b["field_total_count"])
    id_pass = int(b["identity_pass_count"])
    return {
        "total": n,
        "evaluated": ev,
        "report_exact_all18": int(b["report_exact_all18"]),
        "report_exact_all18_rate": round(b["report_exact_all18"] / ev, 4) if ev else 0.0,
        "field_exact_count": int(b["field_exact_count"]),
        "field_total_count": ft,
        "field_exact_rate": round(b["field_exact_count"] / ft, 4) if ft else 0.0,
        "identity_pass_count": id_pass,
        "identity_pass_rate": round(id_pass / ev, 4) if ev else 0.0,
        "false_pass_count": int(b["false_pass_count"]),
        "false_pass_rate": round(b["false_pass_count"] / id_pass, 4) if id_pass else 0.0,
        "source_error_overcorrection_count": int(b["source_error_overcorrection_count"]),
        "uv_swap_count": int(b["uv_swap_count"]),
        "klm_swap_count": int(b["klm_swap_count"]),
        "vlm_escalated_count": int(b["vlm_escalated_count"]),
        "total_cost_usd": round(float(b["total_cost_usd"]), 6),
        "avg_cost_usd": round(float(b["total_cost_usd"]) / ev, 6) if ev else 0.0,
    }


def evaluate_predictions_against_goldset(
    goldset_items: Sequence[Dict[str, Any]],
    predictions_by_uid: Dict[int, Optional[Dict[str, int]]],
    *,
    meta_by_uid: Optional[Dict[int, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Score predictions against a fixed Gold Set manifest (overall + per stratum)."""
    overall = _empty_bucket()
    by_stratum: Dict[str, Dict[str, Any]] = {s: _empty_bucket() for s in GOLDSET_STRATA}
    meta_map = meta_by_uid or {}

    for item in goldset_items:
        uid = int(item["report_uid"])
        stratum = str(item.get("stratum") or "standard_pref")
        truth = {k: int(item["truth"][k]) for k in ALL_18_KEYS}
        truth_has_err = bool(item.get("truth_identity_errors") or validate_accounting_identities(truth))

        sb = by_stratum.setdefault(stratum, _empty_bucket())
        for b in (overall, sb):
            b["total"] += 1

        pred = predictions_by_uid.get(uid)
        run_meta = meta_map.get(uid) or {}
        if pred is None:
            for b in (overall, sb):
                b["total_cost_usd"] += float(run_meta.get("total_cost_usd") or 0.0)
                if run_meta.get("vlm_escalated"):
                    b["vlm_escalated_count"] += 1
            continue

        norm_pred: Dict[str, int] = {}
        valid_complete = True
        for k in ALL_18_KEYS:
            v = pred.get(k)
            if v is None or isinstance(v, bool):
                valid_complete = False
                norm_pred[k] = -1
            else:
                norm_pred[k] = int(v)

        cmp = compare_record_against_truth(norm_pred, truth)
        id_ok = valid_complete and (len(validate_accounting_identities(norm_pred)) == 0)
        field_ok = len(ALL_18_KEYS) - len(cmp["mismatch_keys"])
        overcorr = bool(stratum == "source_error" and truth_has_err and id_ok and not cmp["exact_all18"])

        for b in (overall, sb):
            b["evaluated"] += 1
            b["field_exact_count"] += field_ok
            b["field_total_count"] += len(ALL_18_KEYS)
            if cmp["exact_all18"]:
                b["report_exact_all18"] += 1
            if id_ok:
                b["identity_pass_count"] += 1
                if not cmp["exact_all18"]:
                    b["false_pass_count"] += 1
            if overcorr:
                b["source_error_overcorrection_count"] += 1
            if cmp["uv_swap"]:
                b["uv_swap_count"] += 1
            if cmp["klm_swap"]:
                b["klm_swap_count"] += 1
            if run_meta.get("vlm_escalated"):
                b["vlm_escalated_count"] += 1
            b["total_cost_usd"] += float(run_meta.get("total_cost_usd") or 0.0)

    return {
        "overall": _finalize_bucket(overall),
        "by_stratum": {s: _finalize_bucket(by_stratum[s]) for s in GOLDSET_STRATA if by_stratum[s]["total"] > 0},
    }
