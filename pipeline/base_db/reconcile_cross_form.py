# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.reconcile_cross_form` split from `pipeline/base_db.py` (Drop 99)."""

from __future__ import annotations

import csv
import json
import ntpath
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata
from .. import keys
from ..cleansing.address import clean_address
from ..cleansing.name import clean_name
from ..cleansing.occupation import clean_occupation, is_address_like_occupation
from ..diet_members_db import init_diet_members_schema
from ..domain import PREF_NAME_TO_CODE, strip_pdf_noise
from ..entity_id.registry import init_entity_schema, register_or_get_entity
from ..extractor import OcrEngineProtocol, _is_non_form_attachment, _looks_like_usable_text, extract_structured_form_page
from ..forms import (
    _DATE_CELL_RE,
    _match_form_by_title,
    classify_detail_page_category,
    detect_form_number,
    extract_row_amount_candidates,
)
from ..io_utils import safe_replace, utc_now_iso as _utc_now
from ..validator import resolve_amounts_subset_sum

from .inserters import (
    validate_form02_consistency,
    validate_form13_consistency,
)
from .metadata import (
    _clean_val,
)
from .reconcile_donations import (
    _DONATION_FLAG_PREFIXES,
    _FORM07_VALID_CATS,
    _append_flag,
    _dedup_form07_duplicate_pages_by_category,
    _dedup_superseded_duplicate_pages,
    _detail_row_candidates_from_raw,
    _load_s7_totals_by_category,
    _reconcile_form07_category_subset_sum,
    _replace_prefixed_flags,
    evaluate_donation_5checks,
    reclassify_form07_leaked_subtotals,
    recover_form07_split_amount_date,
    sanitize_form07_impossible_amounts,
    sanitize_form11_12_rows,
)
from .reconcile_summary import (
    repair_and_sanitize_detail_outliers,
    repair_form02_summary_identities,
    sanitize_form02_impossible_amounts,
    validate_income_breakdown_consistency,
)

def reconcile_form02_and_form07_by_category(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Run deterministic 5-check repairs and cross-form category reconciliation for a report."""
    actions: List[Dict[str, Any]] = []
    actions.extend(recover_form07_split_amount_date(t_conn, report_uid))
    actions.extend(reclassify_form07_leaked_subtotals(t_conn, report_uid))
    actions.extend(sanitize_form07_impossible_amounts(t_conn, report_uid))
    actions.extend(sanitize_form02_impossible_amounts(t_conn, report_uid))

    f2_row = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    if f2_row is None:
        return actions

    f2 = dict(f2_row)
    orig_vals = {
        k: _clean_val(f2.get(k))
        for k in (
            "donation_individual", "donation_corp", "donation_political_org",
            "donation_subtotal", "donation_anonymous", "donation_total",
        )
    }
    orig_flags = f2.get("confidence_flags")

    s7_by_cat = _load_s7_totals_by_category(t_conn, report_uid)
    repair_flags: List[str] = []

    cat_col_pairs = (
        ("個人", "donation_individual"),
        ("法人その他の団体", "donation_corp"),
        ("政治団体", "donation_political_org"),
    )

    # (a) Suppress form_07 other_aggregate blank-box OCR noise when detail already matches その2 category
    for cat, col in cat_col_pairs:
        s2_cat = _clean_val(f2.get(col))
        s7_det = s7_by_cat[cat]["detail"]
        s7_oth = s7_by_cat[cat]["other"]
        if s2_cat is not None and int(s2_cat) > 0 and s7_det == int(s2_cat) and 0 < s7_oth < 1000:
            oth_rows = t_conn.execute(
                """
                SELECT id, amount, confidence_flags
                FROM form_07_donations
                WHERE report_uid = ? AND donor_category = ? AND row_kind = 'other_aggregate' AND COALESCE(amount, 0) > 0
                """,
                (report_uid, cat),
            ).fetchall()
            for o_r in oth_rows:
                old_amt = int(o_r["amount"])
                new_f7_flags = _append_flag(o_r["confidence_flags"], f"NOISE_OTHER_AGGREGATE_ZEROED:{old_amt}")
                t_conn.execute(
                    "UPDATE form_07_donations SET amount = 0, confidence_flags = ? WHERE id = ?",
                    (new_f7_flags, int(o_r["id"])),
                )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_07_donations",
                    "column_name": f"amount({cat},other_aggregate)",
                    "old_value": old_amt,
                    "new_value": 0,
                    "reason": "s7_detail == s2_category and 0 < s7_other < 1000",
                })
            if oth_rows:
                s7_by_cat[cat]["other"] = 0
                s7_by_cat[cat]["total"] = s7_det

    # (a-ext / W3_5) When form_02 passes C1 & C2 cleanly and その7 detail matches その2 category exactly, clear spurious other_aggregate
    _di0_a = int(_clean_val(f2.get("donation_individual")) or 0)
    _dc0_a = int(_clean_val(f2.get("donation_corp")) or 0)
    _dp0_a = int(_clean_val(f2.get("donation_political_org")) or 0)
    _ds_a = _clean_val(f2.get("donation_subtotal"))
    _da_a = _clean_val(f2.get("donation_anonymous"))
    _dt_a = _clean_val(f2.get("donation_total"))
    if (
        _ds_a is not None
        and int(_ds_a) > 0
        and (_di0_a + _dc0_a + _dp0_a) == int(_ds_a)
        and _dt_a is not None
        and (int(_ds_a) + int(_da_a or 0)) == int(_dt_a)
    ):
        for cat, col in cat_col_pairs:
            s2_cat = _clean_val(f2.get(col))
            s7_det = s7_by_cat[cat]["detail"]
            s7_oth = s7_by_cat[cat]["other"]
            if s2_cat is not None and int(s2_cat) > 0 and s7_det == int(s2_cat) and s7_oth > 0:
                oth_rows = t_conn.execute(
                    """
                    SELECT id, amount, confidence_flags
                    FROM form_07_donations
                    WHERE report_uid = ? AND donor_category = ? AND row_kind = 'other_aggregate' AND COALESCE(amount, 0) > 0
                    """,
                    (report_uid, cat),
                ).fetchall()
                for o_r in oth_rows:
                    old_amt = int(o_r["amount"])
                    new_f7_flags = _append_flag(o_r["confidence_flags"], f"NOISE_OTHER_AGGREGATE_ZEROED_DETAIL_EXACT:{old_amt}")
                    t_conn.execute(
                        "UPDATE form_07_donations SET amount = 0, confidence_flags = ? WHERE id = ?",
                        (new_f7_flags, int(o_r["id"])),
                    )
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_07_donations",
                        "column_name": f"amount({cat},other_aggregate)",
                        "old_value": old_amt,
                        "new_value": 0,
                        "reason": "W3_5_s2_c1c2_ok_and_s7_detail_eq_s2",
                    })
                if oth_rows:
                    s7_by_cat[cat]["other"] = 0
                    s7_by_cat[cat]["total"] = s7_det

    actions.extend(_dedup_form07_duplicate_pages_by_category(t_conn, report_uid, f2, s7_by_cat))
    actions.extend(_reconcile_form07_category_subset_sum(t_conn, report_uid, f2, s7_by_cat))

    s7_all = sum(s7_by_cat[c]["total"] for c in _FORM07_VALID_CATS)

    # Query form_09 once for anonymous-donation checks
    try:
        f9_cnt = t_conn.execute(
            "SELECT COUNT(*) FROM form_09_anonymous_donations WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()[0]
    except sqlite3.OperationalError:
        f9_cnt = 0

    # (a1 / W3_6) Income == 0 verified by positive carry_over_prev == total_income and s7_all == 0 -> zero spurious donation noise
    cur_inc = _clean_val(f2.get("income_current_year"))
    prev_co = _clean_val(f2.get("carry_over_prev"))
    tot_inc = _clean_val(f2.get("total_income"))
    if (
        cur_inc is not None
        and int(cur_inc) == 0
        and prev_co is not None
        and tot_inc is not None
        and int(prev_co) > 0
        and int(prev_co) == int(tot_inc)
        and s7_all == 0
        and f9_cnt == 0
    ):
        for col in (
            "donation_individual", "donation_corp", "donation_political_org",
            "donation_subtotal", "donation_anonymous", "donation_total",
        ):
            v = _clean_val(f2.get(col))
            if v is not None and int(v) > 0:
                old_v = int(v)
                f2[col] = 0
                repair_flags.append(f"AUTO_REPAIRED_ZERO_INC_{col.upper()}:{old_v}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col,
                    "old_value": old_v,
                    "new_value": 0,
                    "reason": "W3_6_zero_income_verified_by_carryover",
                })

    # (a1b / W3_2) Current-year income identity: other_inc + s7_all == income_current_year
    other_inc = sum(
        int(_clean_val(f2.get(k)) or 0)
        for k in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
    )
    if (
        cur_inc is not None
        and int(cur_inc) > 0
        and s7_all > 0
        and (other_inc + s7_all == int(cur_inc))
        and f9_cnt == 0
        and (prev_co is None or tot_inc is None or int(prev_co) + int(cur_inc) == int(tot_inc))
    ):
        desired_w32 = (
            ("donation_individual", s7_by_cat["個人"]["total"]),
            ("donation_corp", s7_by_cat["法人その他の団体"]["total"]),
            ("donation_political_org", s7_by_cat["政治団体"]["total"]),
            ("donation_subtotal", s7_all),
            ("donation_total", s7_all),
        )
        for col, target_v in desired_w32:
            cur_v = _clean_val(f2.get(col))
            if (int(cur_v) if cur_v is not None else 0) != target_v:
                f2[col] = target_v
                old_lbl = "NULL" if cur_v is None else str(int(cur_v))
                repair_flags.append(f"AUTO_REPAIRED_W3_2_{col.upper()}:{old_lbl}->{target_v}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col,
                    "old_value": cur_v,
                    "new_value": target_v,
                    "reason": "W3_2_other_inc_plus_s7_eq_cur_inc",
                })
        cur_anon = _clean_val(f2.get("donation_anonymous"))
        if cur_anon is not None and int(cur_anon) != 0:
            old_a = int(cur_anon)
            f2["donation_anonymous"] = 0
            repair_flags.append(f"AUTO_REPAIRED_W3_2_DONATION_ANONYMOUS:{old_a}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_anonymous",
                "old_value": old_a,
                "new_value": 0,
                "reason": "W3_2_other_inc_plus_s7_eq_cur_inc",
            })

    # (a2) T1d: s7_all == donation_total (>0) with missing/corrupted donation_subtotal (incl. >=2/3 category match)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        d_tot is not None
        and int(d_tot) > 0
        and s7_all == int(d_tot)
        and f9_cnt == 0
        and (d_anon is None or int(d_anon) == 0 or (0 < int(d_anon) < 1000))
    ):
        if d_sub is None or int(d_sub) != int(d_tot):
            sub_i = int(d_sub) if d_sub is not None else None
            tot_s = str(int(d_tot))
            matched_cat_cnt = sum(
                1
                for c, col in cat_col_pairs
                if (int(_clean_val(f2.get(col))) if _clean_val(f2.get(col)) is not None else 0) == s7_by_cat[c]["total"]
            )
            sub_is_drop_or_null = (
                sub_i is None
                or sub_i == 0
                or (0 < sub_i < 1000)
                or (str(sub_i) in tot_s)
                or (tot_s in str(sub_i))
            )
            if sub_is_drop_or_null or matched_cat_cnt >= 2:
                reason_t1d = "T1d_s7_all == d_tot_and_d_sub_drop_or_null" if sub_is_drop_or_null else "W3_4d_s7_eq_tot_and_2of3_cats_match"
                old_lbl = "NULL" if d_sub is None else str(int(d_sub))
                f2["donation_subtotal"] = int(d_tot)
                repair_flags.append(f"AUTO_REPAIRED_DONATION_SUBTOTAL_FROM_TOTAL:{old_lbl}->{int(d_tot)}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "donation_subtotal",
                    "old_value": d_sub,
                    "new_value": int(d_tot),
                    "reason": reason_t1d,
                })
                if d_anon is not None and 0 < int(d_anon) < 1000:
                    old_a = int(d_anon)
                    f2["donation_anonymous"] = 0
                    repair_flags.append(f"AUTO_REPAIRED_ANON_NOISE:{old_a}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": "donation_anonymous",
                        "old_value": old_a,
                        "new_value": 0,
                        "reason": "T1d_anon_blank_noise_lt1000",
                    })

    # (b) Suppress donation_anonymous blank-box noise or duplicate-subtotal copy when form_09 == 0
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        d_sub is not None
        and d_tot is not None
        and int(d_sub) == int(d_tot)
        and d_anon is not None
        and f9_cnt == 0
    ):
        if 0 < int(d_anon) < 1000:
            old_anon = int(d_anon)
            f2["donation_anonymous"] = 0
            repair_flags.append(f"AUTO_REPAIRED_ANON_NOISE:{old_anon}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_anonymous",
                "old_value": old_anon,
                "new_value": 0,
                "reason": "d_sub == d_tot and 0 < d_anon < 1000 and form_09 == 0",
            })
        elif int(d_sub) > 0 and int(d_anon) == int(d_sub):
            old_anon = int(d_anon)
            f2["donation_anonymous"] = 0
            repair_flags.append(f"AUTO_REPAIRED_ANON_DUP_SUBTOTAL:{old_anon}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_anonymous",
                "old_value": old_anon,
                "new_value": 0,
                "reason": "T1f_d_anon_dup_of_subtotal_and_form_09 == 0",
            })

    # (c) Single/certain category repair on form_02_summary when その7 total matches donation_subtotal
    d_sub = _clean_val(f2.get("donation_subtotal"))
    if d_sub is not None and s7_all == int(d_sub):
        mismatches = [
            (c, col, _clean_val(f2.get(col)), s7_by_cat[c]["total"])
            for c, col in cat_col_pairs
            if (int(_clean_val(f2.get(col))) if _clean_val(f2.get(col)) is not None else 0) != s7_by_cat[c]["total"]
        ]
        if mismatches:
            eligible_repairs: List[Tuple[str, Optional[int], int, str]] = []
            for _c, col, s2_val, s7_val in mismatches:
                reason = None
                if s2_val is None and s7_val > 0:
                    reason = "s2_null_and_s7_all == d_sub"
                elif s2_val is not None and int(s2_val) > 0 and s7_val > 0 and (
                    str(int(s2_val)) in str(int(s7_val)) or str(int(s7_val)) in str(int(s2_val))
                ):
                    reason = "s2_substring_relation_with_s7_and_s7_all == d_sub"
                elif s7_val == 0 and s2_val is not None and 0 < int(s2_val) < 1000:
                    reason = "s2_blank_noise_lt1000_and_s7_val == 0"
                elif len(mismatches) == 1:
                    reason = "single_variable_algebraic_identity"
                if reason is not None:
                    eligible_repairs.append((col, s2_val, int(s7_val), reason))

            # Commit Step (c) only when all mismatched categories are deterministically resolved together
            if len(eligible_repairs) == len(mismatches):
                for col, old_v, new_v, reason in eligible_repairs:
                    f2[col] = new_v
                    old_lbl = "NULL" if old_v is None else str(int(old_v))
                    repair_flags.append(f"AUTO_REPAIRED_{col.upper()}:{old_lbl}->{new_v}")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": col,
                        "old_value": old_v,
                        "new_value": new_v,
                        "reason": reason,
                    })

    # (c2 / W5B & W5C) Slot permutation, blank breakdown, or subtotal spillover when s7_all == d_sub == d_tot > 0
    _di_c2 = int(_clean_val(f2.get("donation_individual")) or 0)
    _dc_c2 = int(_clean_val(f2.get("donation_corp")) or 0)
    _dp_c2 = int(_clean_val(f2.get("donation_political_org")) or 0)
    _ds_c2 = _clean_val(f2.get("donation_subtotal"))
    _dt_c2 = _clean_val(f2.get("donation_total"))
    _da_c2 = _clean_val(f2.get("donation_anonymous"))
    _s7_ind = s7_by_cat["個人"]["total"]
    _s7_corp = s7_by_cat["法人その他の団体"]["total"]
    _s7_pol = s7_by_cat["政治団体"]["total"]
    if (
        _ds_c2 is not None
        and _dt_c2 is not None
        and int(_ds_c2) == int(_dt_c2) > 0
        and s7_all == int(_ds_c2)
        and (_da_c2 is None or int(_da_c2) == 0)
        and f9_cnt == 0
        and (_di_c2, _dc_c2, _dp_c2) != (_s7_ind, _s7_corp, _s7_pol)
    ):
        _s2_nz = sorted(v for v in (_di_c2, _dc_c2, _dp_c2) if v > 0)
        _s7_nz = sorted(v for v in (_s7_ind, _s7_corp, _s7_pol) if v > 0)
        _c2_reason: Optional[str] = None
        if _s2_nz == _s7_nz:
            _c2_reason = "W5_T1_slot_permutation"
        elif all(_clean_val(f2.get(col)) in (None, 0) for _c, col in cat_col_pairs):
            _c2_reason = "W5_T1_all_cats_blank_s7_eq_sub_tot"
        else:
            _sub_i = int(_ds_c2)
            _mism = [
                (col, _clean_val(f2.get(col)), s7_by_cat[c]["total"])
                for c, col in cat_col_pairs
                if (int(_clean_val(f2.get(col))) if _clean_val(f2.get(col)) is not None else 0) != s7_by_cat[c]["total"]
            ]
            _matched_cnt = 3 - len(_mism)
            if _matched_cnt >= 1 and all(
                (v in (None, 0))
                or (0 < int(v) < 1000)
                or (int(v) == _sub_i)
                or (int(v) > 0 and s7_v > 0 and (str(int(v)) in str(s7_v) or str(s7_v) in str(int(v))))
                for _col, v, s7_v in _mism
            ):
                _c2_reason = "W5_T1_subtotal_spill_or_blank"
        if _c2_reason is not None:
            for c, col in cat_col_pairs:
                cur_v = _clean_val(f2.get(col))
                s7_v = s7_by_cat[c]["total"]
                if (int(cur_v) if cur_v is not None else 0) != s7_v:
                    f2[col] = s7_v
                    old_lbl = "NULL" if cur_v is None else str(int(cur_v))
                    repair_flags.append(f"AUTO_REPAIRED_{_c2_reason.upper()}_{col.upper()}:{old_lbl}->{s7_v}")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": col,
                        "old_value": cur_v,
                        "new_value": s7_v,
                        "reason": _c2_reason,
                    })

    # (d) T2 NULL subtotal / total completion when components strictly agree with その7 total
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if d_sub is None and s7_all > 0 and (di0 + dc0 + dp0) == s7_all:
        f2["donation_subtotal"] = s7_all
        repair_flags.append(f"AUTO_REPAIRED_DONATION_SUBTOTAL:NULL->{s7_all}")
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_02_summary",
            "column_name": "donation_subtotal",
            "old_value": None,
            "new_value": s7_all,
            "reason": "T2_null_subtotal_matches_parts_and_s7",
        })
        d_sub = s7_all
    if (
        d_tot is None
        and d_sub is not None
        and (d_anon is None or int(d_anon) == 0)
        and (di0 + dc0 + dp0) == int(d_sub) == s7_all
    ):
        f2["donation_total"] = int(d_sub)
        repair_flags.append(f"AUTO_REPAIRED_DONATION_TOTAL:NULL->{int(d_sub)}")
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_02_summary",
            "column_name": "donation_total",
            "old_value": None,
            "new_value": int(d_sub),
            "reason": "T2_null_total_matches_subtotal_and_s7",
        })

    # (e) T1e: parts == d_sub == s7_all (>0) and no anonymous donations -> align corrupted/missing d_tot
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        d_sub is not None
        and int(d_sub) > 0
        and (di0 + dc0 + dp0) == int(d_sub) == s7_all
        and (d_anon is None or int(d_anon) == 0)
        and f9_cnt == 0
        and (d_tot is None or int(d_tot) != int(d_sub))
    ):
        old_tot = d_tot
        f2["donation_total"] = int(d_sub)
        old_lbl = "NULL" if old_tot is None else str(int(old_tot))
        repair_flags.append(f"AUTO_REPAIRED_DONATION_TOTAL_FROM_SUBTOTAL:{old_lbl}->{int(d_sub)}")
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_02_summary",
            "column_name": "donation_total",
            "old_value": old_tot,
            "new_value": int(d_sub),
            "reason": "T1e_parts_eq_sub_eq_s7_and_no_anon",
        })

    # (f) T1a / T1b: zero-donation reports with <1000 blank-box OCR noise
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        s7_all == 0
        and (d_sub is None or int(d_sub) == 0)
        and (d_tot is None or int(d_tot) == 0)
        and f9_cnt == 0
    ):
        if d_anon is not None and 0 < int(d_anon) < 1000:
            old_a = int(d_anon)
            f2["donation_anonymous"] = 0
            repair_flags.append(f"AUTO_REPAIRED_ANON_ZERO_REPORT_NOISE:{old_a}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_anonymous",
                "old_value": old_a,
                "new_value": 0,
                "reason": "T1a_zero_report_blank_noise_lt1000",
            })
        for _c, col in cat_col_pairs:
            v = _clean_val(f2.get(col))
            if v is not None and 0 < int(v) < 1000:
                old_v = int(v)
                f2[col] = 0
                repair_flags.append(f"AUTO_REPAIRED_{col.upper()}_ZERO_REPORT_NOISE:{old_v}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col,
                    "old_value": old_v,
                    "new_value": 0,
                    "reason": "T1b_zero_report_blank_noise_lt1000",
                })

    # (f2 / W4E) Zero-donation report (d_tot == 0 and s7_all == 0) with tiny <100 OCR noise across fields
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        s7_all == 0
        and d_tot is not None
        and int(d_tot) == 0
        and f9_cnt == 0
        and d_sub is not None
        and 0 < int(d_sub) < 100
    ):
        tiny_cols = ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous")
        if all(_clean_val(f2.get(c)) is None or 0 <= int(_clean_val(f2.get(c))) < 100 for c in tiny_cols):
            for col in ("donation_individual", "donation_corp", "donation_political_org", "donation_subtotal", "donation_anonymous"):
                v = _clean_val(f2.get(col))
                if v is not None and int(v) > 0:
                    old_v = int(v)
                    f2[col] = 0
                    repair_flags.append(f"AUTO_REPAIRED_W4_TINY_NOISE_{col.upper()}:{old_v}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": col,
                        "old_value": old_v,
                        "new_value": 0,
                        "reason": "W4_zero_tot_tiny_lt100_noise",
                    })

    # (f3 / W5D) Non-donation income accounts for 100% of cur_inc (>0) verified by carryover -> donations must be 0
    if (
        cur_inc is not None
        and int(cur_inc) > 0
        and prev_co is not None
        and tot_inc is not None
        and (int(prev_co) + int(cur_inc) == int(tot_inc))
        and other_inc == int(cur_inc)
        and s7_all == 0
        and f9_cnt == 0
    ):
        for col in (
            "donation_individual", "donation_corp", "donation_political_org",
            "donation_subtotal", "donation_anonymous", "donation_total",
        ):
            v = _clean_val(f2.get(col))
            if v is not None and int(v) > 0:
                old_v = int(v)
                f2[col] = 0
                repair_flags.append(f"AUTO_REPAIRED_W5_ZERO_DON_{col.upper()}:{old_v}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col,
                    "old_value": old_v,
                    "new_value": 0,
                    "reason": "W5_other_inc_eq_cur_inc_implies_zero_donations",
                })

    # (f4 / Drop 90) Single corrupted donation component when d_sub == d_tot > 0 and other two are consistent
    d_sub_f4 = _clean_val(f2.get("donation_subtotal"))
    d_tot_f4 = _clean_val(f2.get("donation_total"))
    d_anon_f4 = _clean_val(f2.get("donation_anonymous"))
    if (
        d_sub_f4 is not None
        and d_tot_f4 is not None
        and int(d_sub_f4) == int(d_tot_f4) > 0
        and (d_anon_f4 is None or int(d_anon_f4) == 0)
    ):
        sub_f4 = int(d_sub_f4)
        don_cat_cols = ("donation_individual", "donation_corp", "donation_political_org")
        cur_sum_f4 = sum(int(_clean_val(f2.get(k)) or 0) for k in don_cat_cols)
        if cur_sum_f4 != sub_f4:
            rep_f4: List[Tuple[str, int, int]] = []
            for k in don_cat_cols:
                others = [_clean_val(f2.get(o)) for o in don_cat_cols if o != k]
                if any(o is None for o in others):
                    continue
                rem = sub_f4 - sum(int(o) for o in others if o is not None)
                if rem < 0:
                    continue
                kv = _clean_val(f2.get(k))
                if kv is not None and int(kv) > rem:
                    kvs, rs = str(int(kv)), str(rem)
                    if (
                        (rem == 0 and int(kv) < 1000)
                        or (rem > 0 and len(rs) >= 4 and (kvs.endswith(rs[-4:]) or kvs.startswith(rs[:4]) or rs in kvs))
                    ):
                        rep_f4.append((k, int(kv), rem))
            if len(rep_f4) == 1:
                col_f4, old_f4, new_f4 = rep_f4[0]
                f2[col_f4] = new_f4
                repair_flags.append(f"AUTO_REPAIRED_DON_COMPONENT_{col_f4.upper()}:{old_f4}->{new_f4}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col_f4,
                    "old_value": old_f4,
                    "new_value": new_f4,
                    "reason": "drop90_single_corrupted_don_component_with_d_sub_eq_d_tot",
                })

    # (g) T4d2: all 3 categories match s7 individually, no anon, d_sub has digit-drop/extra-digit OCR error
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        s7_all > 0
        and di0 == s7_by_cat["個人"]["total"]
        and dc0 == s7_by_cat["法人その他の団体"]["total"]
        and dp0 == s7_by_cat["政治団体"]["total"]
        and (d_anon is None or int(d_anon) == 0)
        and f9_cnt == 0
        and (d_sub is None or int(d_sub) != s7_all)
    ):
        s7_s = str(s7_all)
        sub_eligible = (
            d_sub is None
            or int(d_sub) == 0
            or (int(d_sub) > 0 and (s7_s in str(int(d_sub)) or str(int(d_sub)) in s7_s))
        )
        if sub_eligible:
            old_sub = d_sub
            f2["donation_subtotal"] = s7_all
            old_lbl = "NULL" if old_sub is None else str(int(old_sub))
            repair_flags.append(f"AUTO_REPAIRED_DONATION_SUBTOTAL_T4D2:{old_lbl}->{s7_all}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_subtotal",
                "old_value": old_sub,
                "new_value": s7_all,
                "reason": "T4d2_all_3_cats_match_s7_and_sub_drop_or_extra",
            })
            tot_eligible = (
                d_tot is None
                or int(d_tot) == 0
                or (old_sub is not None and int(d_tot) == int(old_sub))
                or (int(d_tot) > 0 and (s7_s in str(int(d_tot)) or str(int(d_tot)) in s7_s))
            )
            if tot_eligible and (d_tot is None or int(d_tot) != s7_all):
                old_tot = d_tot
                f2["donation_total"] = s7_all
                tot_lbl = "NULL" if old_tot is None else str(int(old_tot))
                repair_flags.append(f"AUTO_REPAIRED_DONATION_TOTAL_T4D2:{tot_lbl}->{s7_all}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "donation_total",
                    "old_value": old_tot,
                    "new_value": s7_all,
                    "reason": "T4d2_tot_follows_repaired_subtotal",
                })

    # (h) T4d internal 1-item <1000 blank noise when remaining 2 categories sum strictly to d_sub
    d_sub = _clean_val(f2.get("donation_subtotal"))
    if d_sub is not None and int(d_sub) > 0:
        cur_cat_vals = [(col, _clean_val(f2.get(col))) for _c, col in cat_col_pairs]
        small_cols = [(col, v) for col, v in cur_cat_vals if v is not None and 0 < int(v) < 1000]
        if len(small_cols) == 1:
            noise_col, noise_val = small_cols[0]
            other_sum = sum(int(v or 0) for col, v in cur_cat_vals if col != noise_col)
            if other_sum == int(d_sub):
                f2[noise_col] = 0
                repair_flags.append(f"AUTO_REPAIRED_S2_INTERNAL_BLANK_NOISE:{noise_col}:{int(noise_val)}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": noise_col,
                    "old_value": int(noise_val),
                    "new_value": 0,
                    "reason": "T4d_internal_other_two_sum_eq_subtotal",
                })

    # (i / W3_3) C1 OK and other_inc + d_sub == cur_inc -> clear spurious anon or repair d_tot
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        d_sub is not None
        and int(d_sub) > 0
        and (di0 + dc0 + dp0) == int(d_sub)
        and cur_inc is not None
        and (other_inc + int(d_sub) == int(cur_inc))
        and f9_cnt == 0
    ):
        if d_tot is not None and int(d_tot) == int(d_sub) and d_anon is not None and int(d_anon) > 0:
            old_a = int(d_anon)
            f2["donation_anonymous"] = 0
            repair_flags.append(f"AUTO_REPAIRED_W3_3_ANON:{old_a}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_anonymous",
                "old_value": old_a,
                "new_value": 0,
                "reason": "W3_3_anon_cleared_by_income_identity",
            })
        elif (d_anon is None or int(d_anon) == 0) and (d_tot is None or int(d_tot) != int(d_sub)):
            old_tot = d_tot
            f2["donation_total"] = int(d_sub)
            tot_lbl = "NULL" if old_tot is None else str(int(old_tot))
            repair_flags.append(f"AUTO_REPAIRED_W3_3_TOTAL:{tot_lbl}->{int(d_sub)}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_total",
                "old_value": old_tot,
                "new_value": int(d_sub),
                "reason": "W3_3_total_repaired_by_income_identity",
            })

    # (j / W5E) Income identity confirms parts sum (calc) over digit-corrupted d_sub == d_tot
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    calc_parts_j = di0 + dc0 + dp0
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if (
        d_sub is not None
        and d_tot is not None
        and int(d_sub) == int(d_tot) > 0
        and (d_anon is None or int(d_anon) == 0)
        and f9_cnt == 0
        and calc_parts_j > 0
        and calc_parts_j != int(d_sub)
        and cur_inc is not None
        and prev_co is not None
        and tot_inc is not None
        and (int(prev_co) + int(cur_inc) == int(tot_inc))
        and (other_inc + calc_parts_j == int(cur_inc))
        and (str(calc_parts_j) in str(int(d_sub)) or str(int(d_sub)) in str(calc_parts_j))
    ):
        old_s = int(d_sub)
        old_t = int(d_tot)
        f2["donation_subtotal"] = calc_parts_j
        f2["donation_total"] = calc_parts_j
        repair_flags.append(f"AUTO_REPAIRED_W5E_SUB_TOT:{old_s}->{calc_parts_j}")
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_02_summary",
            "column_name": "donation_subtotal",
            "old_value": old_s,
            "new_value": calc_parts_j,
            "reason": "W5_income_identity_confirms_calc_over_sub",
        })
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_02_summary",
            "column_name": "donation_total",
            "old_value": old_t,
            "new_value": calc_parts_j,
            "reason": "W5_income_identity_confirms_calc_over_sub",
        })

    # Re-evaluate all 5 checks and update flags/needs_review
    consistency_flags = validate_form02_consistency(f2)
    eval_res = evaluate_donation_5checks(f2, s7_by_cat)
    new_eval_flags = list(consistency_flags)

    s2_don_ref: Optional[int] = None
    if f2.get("donation_anonymous") is not None and int(f2["donation_anonymous"]) > 0 and f2.get("donation_subtotal") is not None:
        s2_don_ref = int(f2["donation_subtotal"])
    elif f2.get("donation_total") is not None:
        s2_don_ref = int(f2["donation_total"])
    elif f2.get("donation_subtotal") is not None:
        s2_don_ref = int(f2["donation_subtotal"])
    if s2_don_ref is not None and s2_don_ref != eval_res["s7_all"]:
        new_eval_flags.append(f"CROSS_FORM_DONATION_MISMATCH:s2={s2_don_ref},s7={eval_res['s7_all']}")

    if not eval_res["ok3"]:
        new_eval_flags.append(f"CROSS_FORM_DONATION_IND_MISMATCH:s2={eval_res['di0']},s7={eval_res['s7_ind']}")
    if not eval_res["ok4"]:
        new_eval_flags.append(f"CROSS_FORM_DONATION_CORP_MISMATCH:s2={eval_res['dc0']},s7={eval_res['s7_corp']}")
    if not eval_res["ok5"]:
        new_eval_flags.append(f"CROSS_FORM_DONATION_POL_MISMATCH:s2={eval_res['dp0']},s7={eval_res['s7_pol']}")
    new_eval_flags.extend(repair_flags)

    upd_flags = _replace_prefixed_flags(orig_flags, _DONATION_FLAG_PREFIXES, new_eval_flags)
    vals_changed = any(
        _clean_val(f2.get(k)) != orig_vals[k]
        for k in orig_vals
    )
    if vals_changed or upd_flags != orig_flags:
        t_conn.execute(
            """
            UPDATE form_02_summary
            SET donation_individual = ?, donation_corp = ?, donation_political_org = ?,
                donation_subtotal = ?, donation_anonymous = ?, donation_total = ?,
                confidence_flags = ?
            WHERE report_uid = ?
            """,
            (
                _clean_val(f2.get("donation_individual")),
                _clean_val(f2.get("donation_corp")),
                _clean_val(f2.get("donation_political_org")),
                _clean_val(f2.get("donation_subtotal")),
                _clean_val(f2.get("donation_anonymous")),
                _clean_val(f2.get("donation_total")),
                upd_flags,
                report_uid,
            ),
        )

    if (not eval_res["all_ok"] or (s2_don_ref is not None and s2_don_ref != eval_res["s7_all"])) and f2.get("job_id") is not None:
        t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(f2["job_id"]),))

    return actions


def load_politician_name_map(t_conn: sqlite3.Connection) -> Dict[str, str]:
    """Load normalized_no_space -> canonical_name map from core_politicians (or {} if absent)."""
    has_tbl = t_conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_politicians'"
    ).fetchone()
    if not has_tbl:
        return {}
    pmap: Dict[str, str] = {}
    for r in t_conn.execute(
        "SELECT name FROM core_politicians WHERE name IS NOT NULL AND TRIM(name) != ''"
    ).fetchall():
        canon = str(r[0]).strip()
        norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", canon))
        if norm and norm not in pmap:
            pmap[norm] = canon
    return pmap


def verify_and_repair_diet_candidate_name(
    t_conn: sqlite3.Connection,
    report_uid: int,
    politician_map: Optional[Dict[str, str]] = None,
) -> Optional[Dict[str, Any]]:
    """Detect and deterministically repair OCR-corrupted diet_candidate_name on form_01_cover."""
    if politician_map is None:
        politician_map = load_politician_name_map(t_conn)
    if not politician_map:
        return None

    row = t_conn.execute(
        """
        SELECT id, job_id, org_name_raw, representative_name_raw, diet_candidate_name, confidence_flags
        FROM form_01_cover
        WHERE report_uid = ?
        """,
        (report_uid,),
    ).fetchone()
    if not row:
        return None

    cand_raw = _clean_val(row["diet_candidate_name"])
    if not cand_raw:
        return None
    cand_s = str(cand_raw).strip()
    cand_norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", cand_s))
    if not cand_norm or cand_norm in politician_map:
        return None

    rep_raw = _clean_val(row["representative_name_raw"])
    rep_norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(rep_raw))) if rep_raw else ""
    org_raw = _clean_val(row["org_name_raw"])
    org_norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(org_raw))) if org_raw else ""

    if rep_norm and rep_norm in politician_map:
        canonical = politician_map[rep_norm]
        cond_org = bool(org_norm and rep_norm in org_norm)
        cand_kanji = {ch for ch in cand_norm if "\u4e00" <= ch <= "\u9fff"}
        rep_kanji = {ch for ch in rep_norm if "\u4e00" <= ch <= "\u9fff"}
        cond_kanji = (abs(len(cand_norm) - len(rep_norm)) <= 1) and bool(cand_kanji & rep_kanji)
        if cond_org or cond_kanji:
            upd_flags = _append_flag(row["confidence_flags"], f"AUTO_REPAIRED_CANDIDATE_NAME:{cand_s}->{canonical}")
            t_conn.execute(
                "UPDATE form_01_cover SET diet_candidate_name = ?, confidence_flags = ? WHERE report_uid = ?",
                (canonical, upd_flags, report_uid),
            )
            return {
                "report_uid": report_uid,
                "table_name": "form_01_cover",
                "column_name": "diet_candidate_name",
                "old_value": cand_s,
                "new_value": canonical,
                "reason": "rep_exact_match_and_org_or_kanji_guard",
            }

    if org_norm:
        cand_chars = set(cand_norm)
        for p_norm, p_canon in politician_map.items():
            if len(p_norm) >= 3 and p_norm in org_norm and bool(cand_chars & set(p_norm)):
                upd_flags = _append_flag(
                    row["confidence_flags"],
                    f"CANDIDATE_NAME_OCR_SUSPECT:raw={cand_s},hint={p_canon}",
                )
                if upd_flags != row["confidence_flags"]:
                    t_conn.execute(
                        "UPDATE form_01_cover SET confidence_flags = ? WHERE report_uid = ?",
                        (upd_flags, report_uid),
                    )
                if row["job_id"] is not None:
                    t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(row["job_id"]),))
                return {
                    "report_uid": report_uid,
                    "table_name": "form_01_cover",
                    "column_name": "diet_candidate_name",
                    "old_value": cand_s,
                    "new_value": cand_s,
                    "reason": f"CANDIDATE_NAME_OCR_SUSPECT(hint={p_canon})",
                    "flagged_only": True,
                }

    return None


def _reconcile_report_cross_forms(
    t_conn: sqlite3.Connection,
    report_uid: int,
    politician_map: Optional[Dict[str, str]] = None,
) -> None:
    """Reconcile その2/その13 summary totals with その7/その15 details using deterministic identities."""
    repair_form02_summary_identities(t_conn, report_uid)
    sanitize_form02_impossible_amounts(t_conn, report_uid)
    repair_and_sanitize_detail_outliers(t_conn, report_uid)
    sanitize_form11_12_rows(t_conn, report_uid)
    f2_row = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    f13_row = t_conn.execute("SELECT * FROM form_13_expense_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    f7_rows = t_conn.execute(
        "SELECT id, job_id, row_kind, amount, date_str, raw_text FROM form_07_donations WHERE report_uid = ? ORDER BY page_no, row_index, id",
        (report_uid,),
    ).fetchall()
    f15_rows = t_conn.execute(
        "SELECT id, job_id, row_kind, amount, date_str, raw_text FROM form_15_political_expenses WHERE report_uid = ? ORDER BY page_no, row_index, id",
        (report_uid,),
    ).fetchall()
    f14_sum_row = t_conn.execute(
        "SELECT SUM(COALESCE(amount, 0)) AS s, COUNT(*) AS cnt FROM form_14_ordinary_expenses WHERE report_uid = ? AND row_kind IN ('detail', 'other_aggregate')",
        (report_uid,),
    ).fetchone()
    f14_sum = int(f14_sum_row["s"] or 0) if f14_sum_row else 0
    f14_cnt = int(f14_sum_row["cnt"] or 0) if f14_sum_row else 0

    f7_active = [r for r in f7_rows if r["row_kind"] in ("detail", "other_aggregate")]
    f15_active = [r for r in f15_rows if r["row_kind"] in ("detail", "other_aggregate")]

    # --- A. その2 <-> その7 Donations Reconciliation ---
    s2_don_ref: Optional[int] = None
    s7_sum = sum(int(r["amount"] or 0) for r in f7_active)
    if f2_row is not None:
        f2 = dict(f2_row)
        d_sub = f2.get("donation_subtotal")
        d_tot = f2.get("donation_total")
        d_anon = f2.get("donation_anonymous")
        if d_anon is not None and int(d_anon) > 0 and d_sub is not None:
            s2_don_ref = int(d_sub)
        elif d_tot is not None:
            s2_don_ref = int(d_tot)
        elif d_sub is not None:
            s2_don_ref = int(d_sub)

        if s2_don_ref is not None and s7_sum != s2_don_ref and f7_active:
            if _dedup_superseded_duplicate_pages(t_conn, "form_07_donations", report_uid, s2_don_ref):
                f7_rows = t_conn.execute(
                    "SELECT id, job_id, row_kind, amount, date_str, raw_text FROM form_07_donations WHERE report_uid = ? ORDER BY page_no, row_index, id",
                    (report_uid,),
                ).fetchall()
                f7_active = [r for r in f7_rows if r["row_kind"] in ("detail", "other_aggregate")]
                s7_sum = sum(int(r["amount"] or 0) for r in f7_active)

        if s2_don_ref is not None and s7_sum != s2_don_ref and f7_active:
            cands_list = [_detail_row_candidates_from_raw(r, max_val=max(s2_don_ref, 0)) for r in f7_active]
            chosen, matched = resolve_amounts_subset_sum(cands_list, s2_don_ref, max_branch_rows=14, max_states=8192)
            if matched and len(chosen) == len(f7_active):
                for r, new_amt in zip(f7_active, chosen):
                    if new_amt is not None and new_amt != r["amount"]:
                        t_conn.execute("UPDATE form_07_donations SET amount = ? WHERE id = ?", (int(new_amt), int(r["id"])))
                s7_sum = s2_don_ref

        cur_inc = f2.get("income_current_year")
        other_inc = sum(
            int(f2.get(k) or 0)
            for k in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
        )
        calc_parts = sum(int(f2.get(k) or 0) for k in ("donation_individual", "donation_corp", "donation_political_org"))
        all_dated_or_oth = bool(f7_active) and all((r["date_str"] is not None or r["row_kind"] == "other_aggregate") and r["amount"] is not None for r in f7_active)

        # Repair *1000 scaling on その2 when its trailing '○○○' box was missed (e.g. 5,000 vs 5,000,000)
        if (
            s2_don_ref is not None
            and s2_don_ref > 0
            and s2_don_ref * 1000 == s7_sum
            and all_dated_or_oth
            and (cur_inc is None or s7_sum <= int(cur_inc))
        ):
            for dk in ("donation_individual", "donation_corp", "donation_political_org"):
                dv = f2.get(dk)
                if dv is not None and int(dv) > 0:
                    f2[dk] = int(dv) * 1000
            f2["donation_subtotal"] = s7_sum
            f2["donation_total"] = s7_sum + int(d_anon or 0)
            new_flags = validate_form02_consistency(f2)
            t_conn.execute(
                "UPDATE form_02_summary SET donation_individual = ?, donation_corp = ?, donation_political_org = ?, donation_subtotal = ?, donation_total = ?, confidence_flags = ? WHERE report_uid = ?",
                (
                    f2.get("donation_individual"),
                    f2.get("donation_corp"),
                    f2.get("donation_political_org"),
                    f2["donation_subtotal"],
                    f2["donation_total"],
                    json.dumps(new_flags, ensure_ascii=False) if new_flags else None,
                    report_uid,
                ),
            )
            s2_don_ref = int(f2["donation_subtotal"] if (d_anon is not None and int(d_anon) > 0) else f2["donation_total"])

        if s2_don_ref is None and not f7_active:
            has_f7_page = (
                t_conn.execute(
                    "SELECT 1 FROM page_jobs j JOIN pdf_files pf ON pf.file_id = j.file_id WHERE pf.report_uid = ? AND j.form_no = 7 LIMIT 1",
                    (report_uid,),
                ).fetchone()
                is not None
            )
            detail_other_inc = other_inc
            for k_col, tbl_name in (
                ("business_income_total", "form_03_business_income"),
                ("loan_income_total", "form_04_loans"),
                ("grant_income_total", "form_05_grant_income"),
                ("other_income_total", "form_06_other_income"),
            ):
                if f2.get(k_col) is None:
                    tbl_s = t_conn.execute(
                        f"SELECT COALESCE(SUM(amount), 0) AS s FROM {tbl_name} WHERE report_uid = ? AND row_kind IN ('detail', 'other_aggregate')",
                        (report_uid,),
                    ).fetchone()
                    if tbl_s and tbl_s["s"]:
                        detail_other_inc += int(tbl_s["s"])
            if (
                cur_inc == 0
                or (cur_inc is not None and detail_other_inc == int(cur_inc))
                or (
                    not has_f7_page
                    and all(
                        f2.get(k) in (None, 0)
                        for k in ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous")
                    )
                )
            ):
                f2["donation_subtotal"] = 0 if f2.get("donation_subtotal") is None else f2["donation_subtotal"]
                f2["donation_total"] = 0 if f2.get("donation_total") is None else f2["donation_total"]
                t_conn.execute(
                    "UPDATE form_02_summary SET donation_subtotal = ?, donation_total = ? WHERE report_uid = ?",
                    (f2["donation_subtotal"], f2["donation_total"], report_uid),
                )
                s2_don_ref = 0
        elif all_dated_or_oth and s7_sum > 0 and (cur_inc is None or s7_sum <= int(cur_inc)):
            is_prefix_suffix_drop = (
                s2_don_ref is not None
                and s2_don_ref > 0
                and s2_don_ref != s7_sum
                and (str(s7_sum).startswith(str(s2_don_ref)) or str(s7_sum).endswith(str(s2_don_ref)))
                and (calc_parts == s7_sum or (cur_inc is not None and other_inc + s7_sum == int(cur_inc)) or d_sub == s7_sum)
            )
            is_missing_summary = s2_don_ref is None and (
                calc_parts == s7_sum
                or (cur_inc is not None and other_inc + s7_sum == int(cur_inc))
                or any(f2.get(k) is not None for k in ("donation_individual", "donation_corp", "donation_political_org"))
            )
            if is_prefix_suffix_drop or is_missing_summary:
                new_sub = s7_sum
                new_tot = s7_sum + int(d_anon or 0)
                f2["donation_subtotal"] = new_sub
                f2["donation_total"] = new_tot
                new_flags = validate_form02_consistency(f2)
                t_conn.execute(
                    "UPDATE form_02_summary SET donation_subtotal = ?, donation_total = ?, confidence_flags = ? WHERE report_uid = ?",
                    (new_sub, new_tot, json.dumps(new_flags, ensure_ascii=False) if new_flags else None, report_uid),
                )
                s2_don_ref = new_sub if (d_anon is not None and int(d_anon) > 0) else new_tot

        # Category-level 5-check evaluation & CROSS_FORM_DONATION_*_MISMATCH flagging runs after Section C
        # via reconcile_form02_and_form07_by_category() so inferred donor_category values are reflected.

    # --- B. その2/その13 <-> その15 Political Activity Expense Reconciliation ---
    f2_cur = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    f13_cur = t_conn.execute("SELECT * FROM form_13_expense_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    pol_ref = (
        int(f13_cur["political_expense_total"])
        if (f13_cur is not None and f13_cur["political_expense_total"] is not None)
        else (int(f2_cur["political_expense_total"]) if (f2_cur is not None and f2_cur["political_expense_total"] is not None) else None)
    )
    tot_exp = (
        int(f13_cur["expense_grand_total"])
        if (f13_cur is not None and f13_cur["expense_grand_total"] is not None)
        else (int(f2_cur["total_expense"]) if (f2_cur is not None and f2_cur["total_expense"] is not None) else None)
    )
    ord_exp = (
        int(f13_cur["ordinary_expense_total"])
        if (f13_cur is not None and f13_cur["ordinary_expense_total"] is not None)
        else (int(f2_cur["ordinary_expense_total"]) if (f2_cur is not None and f2_cur["ordinary_expense_total"] is not None) else None)
    )
    s15_sum = sum(int(r["amount"] or 0) for r in f15_active)

    if pol_ref is not None and s15_sum != pol_ref and f15_active:
        if _dedup_superseded_duplicate_pages(t_conn, "form_15_political_expenses", report_uid, pol_ref):
            f15_rows = t_conn.execute(
                "SELECT id, job_id, row_kind, amount, date_str, raw_text FROM form_15_political_expenses WHERE report_uid = ? ORDER BY page_no, row_index, id",
                (report_uid,),
            ).fetchall()
            f15_active = [r for r in f15_rows if r["row_kind"] in ("detail", "other_aggregate")]
            s15_sum = sum(int(r["amount"] or 0) for r in f15_active)

    if pol_ref is not None and s15_sum != pol_ref and f15_active:
        cap15 = min(pol_ref, tot_exp) if (tot_exp is not None and tot_exp > 0) else pol_ref
        cands15 = [_detail_row_candidates_from_raw(r, max_val=max(cap15, 0)) for r in f15_active]
        chosen15, matched15 = resolve_amounts_subset_sum(cands15, pol_ref, max_branch_rows=14, max_states=8192)
        if not matched15 and tot_exp is not None and tot_exp > pol_ref:
            cands15_unbounded = [_detail_row_candidates_from_raw(r, max_val=None) for r in f15_active]
            chosen15, matched15 = resolve_amounts_subset_sum(cands15_unbounded, pol_ref, max_branch_rows=14, max_states=8192)
        if matched15 and len(chosen15) == len(f15_active):
            for r, new_amt in zip(f15_active, chosen15):
                if new_amt is not None and new_amt != r["amount"]:
                    t_conn.execute("UPDATE form_15_political_expenses SET amount = ? WHERE id = ?", (int(new_amt), int(r["id"])))
            s15_sum = pol_ref

    if pol_ref is None and (f13_cur is not None or f2_cur is not None):
        inferred_pol: Optional[int] = None
        inferred_ord: Optional[int] = ord_exp
        if tot_exp == 0 and not f15_active:
            inferred_pol = 0
            if inferred_ord is None:
                inferred_ord = 0
        elif tot_exp is not None and ord_exp is not None and 0 <= tot_exp - ord_exp == s15_sum:
            inferred_pol = s15_sum
        elif tot_exp is not None and not f15_active and ((ord_exp is not None and ord_exp == tot_exp) or (f14_cnt > 0 and f14_sum == tot_exp)):
            inferred_pol = 0
            if inferred_ord is None:
                inferred_ord = tot_exp
        elif tot_exp is not None and f13_cur is None and 0 <= tot_exp - f14_sum == s15_sum and (f14_sum > 0 or s15_sum > 0):
            inferred_pol = s15_sum
            if inferred_ord is None:
                inferred_ord = f14_sum

        if inferred_pol is not None:
            pol_ref = inferred_pol
            if f13_cur is not None:
                t_conn.execute(
                    "UPDATE form_13_expense_summary SET political_expense_total = ?, ordinary_expense_total = COALESCE(ordinary_expense_total, ?) WHERE report_uid = ?",
                    (inferred_pol, inferred_ord, report_uid),
                )
            elif f2_cur is not None:
                t_conn.execute(
                    "UPDATE form_02_summary SET political_expense_total = ?, ordinary_expense_total = COALESCE(ordinary_expense_total, ?) WHERE report_uid = ?",
                    (inferred_pol, inferred_ord, report_uid),
                )

    def _is_subseq_drop(corrupt_v: int, target_v: int) -> bool:
        if corrupt_v <= 0 or target_v <= 0:
            return False
        cs = str(int(corrupt_v))
        ts = str(int(target_v))
        if len(cs) < 2 or len(ts) < len(cs):
            return False
        if ts.startswith(cs) or ts.endswith(cs):
            return True
        if len(cs) >= 3 and cs[0] == ts[0] and ts.endswith(cs[-2:]):
            return True
        if len(cs) >= 4 and cs[0] == ts[0] and cs[-1] == ts[-1]:
            it = iter(ts)
            return all(ch in it for ch in cs)
        return False

    if (
        pol_ref is not None
        and pol_ref != s15_sum
        and tot_exp is not None
        and ord_exp is not None
        and s15_sum > 0
        and ord_exp >= 0
        and ord_exp + s15_sum == tot_exp
        and f15_active
        and all(r["amount"] is not None for r in f15_active if r["row_kind"] == "detail" and r["date_str"])
    ):
        f13d = dict(f13_cur) if f13_cur is not None else {}
        calc_pol_parts = sum(
            int(f13d.get(k) or 0)
            for k in ("exp_org_activity", "exp_election", "exp_business_total", "exp_research", "exp_grants", "exp_other")
        )
        if _is_subseq_drop(pol_ref, s15_sum) or (calc_pol_parts == s15_sum):
            pol_ref = s15_sum
            if f13_cur is not None:
                f13d["political_expense_total"] = s15_sum
                f13d["expense_grand_total"] = tot_exp
                new13_flags = validate_form13_consistency(f13d)
                t_conn.execute(
                    "UPDATE form_13_expense_summary SET political_expense_total = ?, expense_grand_total = ?, confidence_flags = ? WHERE report_uid = ?",
                    (s15_sum, tot_exp, json.dumps(new13_flags, ensure_ascii=False) if new13_flags else None, report_uid),
                )
            elif f2_cur is not None:
                t_conn.execute(
                    "UPDATE form_02_summary SET political_expense_total = ? WHERE report_uid = ?",
                    (s15_sum, report_uid),
                )

    if (
        f13_cur is not None
        and pol_ref is not None
        and pol_ref != s15_sum
        and tot_exp is not None
        and s15_sum > 0
        and 0 <= tot_exp - s15_sum
        and f15_active
        and all(r["amount"] is not None for r in f15_active if r["row_kind"] == "detail" and r["date_str"])
    ):
        implied_ord = tot_exp - s15_sum
        raw13 = str(f13_cur["raw_text"] or "")
        if _is_subseq_drop(pol_ref, s15_sum) and (
            ord_exp == implied_ord
            or (ord_exp is not None and _is_subseq_drop(ord_exp, implied_ord))
            or (len(str(implied_ord)) >= 3 and str(implied_ord)[-3:] in raw13)
        ):
            f13d = dict(f13_cur)
            f13d["ordinary_expense_total"] = implied_ord
            f13d["political_expense_total"] = s15_sum
            f13d["expense_grand_total"] = tot_exp
            new13_flags = validate_form13_consistency(f13d)
            t_conn.execute(
                "UPDATE form_13_expense_summary SET ordinary_expense_total = ?, political_expense_total = ?, expense_grand_total = ?, confidence_flags = ? WHERE report_uid = ?",
                (implied_ord, s15_sum, tot_exp, json.dumps(new13_flags, ensure_ascii=False) if new13_flags else None, report_uid),
            )
            pol_ref = s15_sum
            ord_exp = implied_ord

    if pol_ref != s15_sum:
        target_tbl = "form_13_expense_summary" if f13_cur is not None else ("form_02_summary" if f2_cur is not None else None)
        if target_tbl is not None:
            cur_r = t_conn.execute(f"SELECT confidence_flags, job_id FROM {target_tbl} WHERE report_uid = ?", (report_uid,)).fetchone()
            if cur_r:
                upd = _append_flag(cur_r["confidence_flags"], f"CROSS_FORM_POLITICAL_EXPENSE_MISMATCH:pol={pol_ref},s15={s15_sum}")
                t_conn.execute(f"UPDATE {target_tbl} SET confidence_flags = ? WHERE report_uid = ?", (upd, report_uid))
                t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (cur_r["job_id"],))

    # --- C. Infer missing detail categories (donor_category / item_category) from continuation & summary totals ---
    def _reconcile_missing_table_categories(
        table_name: str,
        cat_col: str,
        cat_targets: List[Tuple[str, Optional[int]]],
        also_fill_subcat: bool = False,
    ) -> None:
        all_rows = t_conn.execute(
            f"SELECT id, page_no, job_id, row_kind, {cat_col} AS cat_val, COALESCE(amount, 0) AS amount "
            f"FROM {table_name} WHERE report_uid = ? ORDER BY page_no, row_index, id",
            (report_uid,),
        ).fetchall()
        active_rows = [r for r in all_rows if r["row_kind"] in ("detail", "other_aggregate")]
        if not active_rows:
            return

        # Group rows by page_no in order
        pages_map: Dict[int, List[sqlite3.Row]] = {}
        page_has_end: Dict[int, bool] = {}
        for r in all_rows:
            pno = int(r["page_no"])
            pages_map.setdefault(pno, []).append(r)
            if r["row_kind"] in ("other_aggregate", "total"):
                page_has_end[pno] = True
            else:
                page_has_end.setdefault(pno, False)

        sorted_pages = sorted(pages_map.keys())
        page_cat: Dict[int, Optional[str]] = {}
        for pno in sorted_pages:
            cats_in_p = [str(r["cat_val"]).strip() for r in pages_map[pno] if r["row_kind"] in ("detail", "other_aggregate") and str(r["cat_val"] or "").strip()]
            page_cat[pno] = cats_in_p[0] if cats_in_p else None

        # Pass 1: propagate page_cat forward to continuation pages that lack section terminator on previous page
        for i_p in range(1, len(sorted_pages)):
            prev_p = sorted_pages[i_p - 1]
            cur_p = sorted_pages[i_p]
            if page_cat[cur_p] is None and page_cat[prev_p] is not None and not page_has_end.get(prev_p, False):
                page_cat[cur_p] = page_cat[prev_p]

        def _apply_page_cat(pno_list: Sequence[int], label: str) -> None:
            for pno_t in pno_list:
                page_cat[pno_t] = label
                if also_fill_subcat:
                    t_conn.execute(
                        f"UPDATE {table_name} SET {cat_col} = ?, sub_category = COALESCE(NULLIF(sub_category, ''), ?) "
                        f"WHERE report_uid = ? AND page_no = ? AND COALESCE({cat_col}, '') = ''",
                        (label, label, report_uid, pno_t),
                    )
                else:
                    t_conn.execute(
                        f"UPDATE {table_name} SET {cat_col} = ? "
                        f"WHERE report_uid = ? AND page_no = ? AND COALESCE({cat_col}, '') = ''",
                        (label, report_uid, pno_t),
                    )

        # Fill any missing rows within already-resolved pages
        for pno in sorted_pages:
            if page_cat[pno]:
                _apply_page_cat([pno], page_cat[pno])  # type: ignore[arg-type]

        # Compute remaining category targets after subtracting already-categorized active sums
        known_sum_by_cat: Dict[str, int] = {}
        for pno in sorted_pages:
            c_lbl = page_cat[pno]
            if c_lbl:
                p_amt = sum(int(r["amount"] or 0) for r in pages_map[pno] if r["row_kind"] in ("detail", "other_aggregate"))
                known_sum_by_cat[c_lbl] = known_sum_by_cat.get(c_lbl, 0) + p_amt

        rem_targets: List[Tuple[str, int]] = []
        for lbl, tgt in cat_targets:
            if tgt is not None and int(tgt) > 0:
                rem_v = int(tgt) - known_sum_by_cat.get(lbl, 0)
                if rem_v > 0:
                    rem_targets.append((lbl, rem_v))
        if not rem_targets:
            return

        unknown_pages = [
            pno for pno in sorted_pages
            if page_cat[pno] is None
            and any(r["row_kind"] in ("detail", "other_aggregate") for r in pages_map[pno])
        ]
        if not unknown_pages:
            return

        if len(rem_targets) == 1:
            _apply_page_cat(unknown_pages, rem_targets[0][0])
            return

        # Build contiguous unknown sections (broken when page_has_end is True or page numbers are non-adjacent)
        sections: List[Tuple[List[int], int]] = []
        cur_p_group: List[int] = []
        cur_sum = 0
        for pno in sorted_pages:
            if page_cat[pno] is not None:
                if cur_p_group:
                    sections.append((cur_p_group, cur_sum))
                    cur_p_group = []
                    cur_sum = 0
                continue
            p_act = [r for r in pages_map[pno] if r["row_kind"] in ("detail", "other_aggregate")]
            if not p_act:
                continue
            p_sum = sum(int(r["amount"] or 0) for r in p_act)
            if cur_p_group and (pno != cur_p_group[-1] + 1):
                sections.append((cur_p_group, cur_sum))
                cur_p_group = [pno]
                cur_sum = p_sum
            else:
                cur_p_group.append(pno)
                cur_sum += p_sum
            if page_has_end.get(pno, False):
                sections.append((cur_p_group, cur_sum))
                cur_p_group = []
                cur_sum = 0
        if cur_p_group:
            sections.append((cur_p_group, cur_sum))

        total_unk_sum = sum(sv for _, sv in sections)
        full_match_lbls = [lbl for lbl, rv in rem_targets if rv == total_unk_sum and total_unk_sum > 0]
        if len(full_match_lbls) == 1:
            _apply_page_cat(unknown_pages, full_match_lbls[0])
            return

        # Exact unique amount match between sections and remaining targets
        rem_amt_counts: Dict[int, List[str]] = {}
        for lbl, rem_v in rem_targets:
            rem_amt_counts.setdefault(rem_v, []).append(lbl)
        matched_sections: Set[int] = set()
        used_labels: Set[str] = set()
        for s_idx, (p_list, s_sum) in enumerate(sections):
            lbls = [l for l in rem_amt_counts.get(s_sum, []) if l not in used_labels]
            if len(lbls) == 1 and len(rem_amt_counts.get(s_sum, [])) == 1:
                _apply_page_cat(p_list, lbls[0])
                matched_sections.add(s_idx)
                used_labels.add(lbls[0])

        # Exact sum assignment for remaining sections -> remaining targets when small
        rem_secs = [(s_idx, sections[s_idx]) for s_idx in range(len(sections)) if s_idx not in matched_sections]
        rem_lbl_targets = [(lbl, rv) for lbl, rv in rem_targets if lbl not in used_labels]
        if rem_secs and rem_lbl_targets and len(rem_secs) <= 10 and len(rem_lbl_targets) <= 6:
            total_sec_sum = sum(sv for _, (_, sv) in rem_secs)
            total_tgt_sum = sum(rv for _, rv in rem_lbl_targets)
            if total_sec_sum == total_tgt_sum:
                n_sec = len(rem_secs)
                n_cat = len(rem_lbl_targets)
                tgt_vals = [rv for _, rv in rem_lbl_targets]
                caps = list(tgt_vals)
                assign: List[int] = [-1] * n_sec
                solutions: List[List[int]] = []

                def _bt(idx_s: int) -> None:
                    if len(solutions) >= 2:
                        return
                    if idx_s == n_sec:
                        if all(c == 0 for c in caps):
                            solutions.append(list(assign))
                        return
                    sv = rem_secs[idx_s][1][1]
                    for c_i in range(n_cat):
                        if caps[c_i] >= sv:
                            caps[c_i] -= sv
                            assign[idx_s] = c_i
                            _bt(idx_s + 1)
                            caps[c_i] += sv
                            assign[idx_s] = -1

                _bt(0)
                if len(solutions) == 1:
                    sol = solutions[0]
                    for idx_s, c_i in enumerate(sol):
                        _apply_page_cat(rem_secs[idx_s][1][0], rem_lbl_targets[c_i][0])

    if f2_cur is not None:
        _reconcile_missing_table_categories(
            "form_07_donations",
            "donor_category",
            [
                ("個人", f2_cur["donation_individual"]),
                ("法人その他の団体", f2_cur["donation_corp"]),
                ("政治団体", f2_cur["donation_political_org"]),
            ],
        )

    reconcile_form02_and_form07_by_category(t_conn, report_uid)
    validate_income_breakdown_consistency(t_conn, report_uid)
    verify_and_repair_diet_candidate_name(t_conn, report_uid, politician_map=politician_map)

    exp_src = f13_cur if f13_cur is not None else f2_cur
    if exp_src is not None:
        _reconcile_missing_table_categories(
            "form_14_ordinary_expenses",
            "item_category",
            [
                ("光熱水費", exp_src["exp_utility"]),
                ("備品・消耗品費", exp_src["exp_supplies"]),
                ("事務所費", exp_src["exp_office"]),
            ],
        )
        _reconcile_missing_table_categories(
            "form_15_political_expenses",
            "item_category",
            [
                ("組織活動費", exp_src["exp_org_activity"]),
                ("選挙関係費", exp_src["exp_election"]),
                ("機関紙誌の発行その他の事業費", exp_src["exp_business_total"]),
                ("調査研究費", exp_src["exp_research"]),
                ("寄附・交付金", exp_src["exp_grants"]),
                ("その他の経費", exp_src["exp_other"]),
            ],
            also_fill_subcat=True,
        )
