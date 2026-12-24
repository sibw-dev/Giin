# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.reconcile_summary` split from `pipeline/base_db.py` (Drop 99)."""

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
    parse_son2_summary_structured,
)
from ..io_utils import safe_replace, utc_now_iso as _utc_now
from ..validator import resolve_amounts_subset_sum

from .inserters import (
    validate_form02_consistency,
)
from .metadata import (
    _clean_val,
)
from .reconcile_donations import (
    _append_flag,
    _extract_split_amount_date_from_raw,
    _extract_western_date_split_from_raw,
    _strip_flags_by_prefix,
)

def repair_form02_summary_identities(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Repair deterministic OCR errors on form_02_summary core 5 fields.

    - Pattern A: spurious leading border digit '1' on income_current_year
      (e.g. 12822 -> 2822 when carry_over_prev + 2822 == total_income).
    - Pattern B: total_expense mistakenly copied from carry_over_next/total_income
      when total_expense == total_income == carry_over_next > 0 and zero expenses
      exist in form_13/14/15/16.
    """
    f2_row = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    if f2_row is None:
        return []
    f2 = dict(f2_row)
    actions: List[Dict[str, Any]] = []
    added_flags: List[str] = []
    tot_inc = _clean_val(f2.get("total_income"))
    prev_co = _clean_val(f2.get("carry_over_prev"))
    cur_inc = _clean_val(f2.get("income_current_year"))
    tot_exp = _clean_val(f2.get("total_expense"))
    next_co = _clean_val(f2.get("carry_over_next"))

    # Pattern A: spurious leading '1' from vertical border line on income_current_year
    if (
        tot_inc is not None
        and prev_co is not None
        and cur_inc is not None
        and int(prev_co) + int(cur_inc) != int(tot_inc)
    ):
        expected = int(tot_inc) - int(prev_co)
        cs = str(int(cur_inc))
        es = str(expected)
        if expected > 0 and len(es) >= 2 and len(cs) == len(es) + 1 and cs.startswith("1") and cs[1:] == es:
            f2["income_current_year"] = expected
            added_flags.append(f"AUTO_REPAIRED_LEADING_DIGIT_INCOME:{int(cur_inc)}->{expected}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "income_current_year",
                "old_value": int(cur_inc),
                "new_value": expected,
                "reason": "leading_border_digit_1_with_exact_total_income_identity",
            })

    # Pattern B: zero-expense report where carry_over_next leaked into total_expense
    if (
        tot_inc is not None
        and int(tot_inc) > 0
        and tot_exp is not None
        and next_co is not None
        and int(tot_exp) == int(tot_inc)
        and int(next_co) == int(tot_inc)
        and int(_clean_val(f2.get("ordinary_expense_total")) or 0) == 0
        and int(_clean_val(f2.get("political_expense_total")) or 0) == 0
    ):
        f13_row = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        has_f13_exp = bool(
            f13_row is not None
            and any(
                int(_clean_val(f13_row[c]) or 0) > 0
                for c in ("ordinary_expense_total", "political_expense_total", "expense_grand_total")
            )
        )
        has_detail_exp = False
        for tbl_exp in ("form_14_ordinary_expenses", "form_15_political_expenses", "form_16_grants_detail"):
            s_row = t_conn.execute(
                f"SELECT COALESCE(SUM(COALESCE(amount, 0)), 0) AS s FROM {tbl_exp} WHERE report_uid = ?",
                (report_uid,),
            ).fetchone()
            if s_row and int(s_row["s"] or 0) > 0:
                has_detail_exp = True
                break
        if not has_f13_exp and not has_detail_exp:
            f2["total_expense"] = 0
            added_flags.append(f"AUTO_REPAIRED_ZERO_EXPENSE_CARRYOVER:{int(tot_exp)}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "total_expense",
                "old_value": int(tot_exp),
                "new_value": 0,
                "reason": "zero_expense_carryover_equals_total_income_no_expense_rows",
            })

    # Pattern B2 (Drop 126): zero-expense report where total_income == carry_over_next
    # and no positive expense exists in form_13/14/15/16 (e.g. border noise '40' on total_expense).
    cur_te_b2 = _clean_val(f2.get("total_expense"))
    if (
        tot_inc is not None
        and int(tot_inc) >= 0
        and next_co is not None
        and int(next_co) == int(tot_inc)
        and cur_te_b2 is not None
        and int(cur_te_b2) > 0
        and (prev_co is None or cur_inc is None or int(prev_co) + int(cur_inc) == int(tot_inc))
        and int(_clean_val(f2.get("ordinary_expense_total")) or 0) == 0
        and int(_clean_val(f2.get("political_expense_total")) or 0) == 0
    ):
        f13_b2 = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        has_f13_b2 = bool(
            f13_b2 is not None
            and any(
                int(_clean_val(f13_b2[c]) or 0) > 0
                for c in ("ordinary_expense_total", "political_expense_total", "expense_grand_total")
            )
        )
        has_det_b2 = False
        for tbl_b2 in ("form_14_ordinary_expenses", "form_15_political_expenses", "form_16_grants_detail"):
            s_b2 = t_conn.execute(
                f"SELECT COALESCE(SUM(COALESCE(amount, 0)), 0) AS s FROM {tbl_b2} WHERE report_uid = ?",
                (report_uid,),
            ).fetchone()
            if s_b2 and int(s_b2["s"] or 0) > 0:
                has_det_b2 = True
                break
        if not has_f13_b2 and not has_det_b2:
            old_te_b2 = int(cur_te_b2)
            f2["total_expense"] = 0
            added_flags.append(f"AUTO_REPAIRED_ZERO_EXPENSE_EQ_NEXT:{old_te_b2}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "total_expense",
                "old_value": old_te_b2,
                "new_value": 0,
                "reason": "drop126_zero_expense_total_income_equals_next_no_expense_rows",
            })

    # Pattern C: spurious prefix on F2 total_expense (e.g. '13' + '174486025') when form_13 ord + pol is consistent
    if tot_exp is not None and int(tot_exp) >= 1_000_000_000:
        f13_chk = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        if f13_chk is not None:
            o13 = _clean_val(f13_chk["ordinary_expense_total"])
            p13 = _clean_val(f13_chk["political_expense_total"])
            g13 = _clean_val(f13_chk["expense_grand_total"])
            if o13 is not None and p13 is not None:
                s13 = int(o13) + int(p13)
                if (
                    0 < s13 < 1_000_000_000
                    and str(int(tot_exp)).endswith(str(s13))
                    and (g13 is None or int(g13) == s13 or str(int(g13)).endswith(str(s13)))
                ):
                    f2["total_expense"] = s13
                    if (
                        (tot_inc is None or int(tot_inc) == 0)
                        and prev_co is not None
                        and cur_inc is not None
                        and next_co is not None
                        and int(prev_co) + int(cur_inc) - s13 == int(next_co)
                    ):
                        f2["total_income"] = int(prev_co) + int(cur_inc)
                    added_flags.append(f"AUTO_REPAIRED_PREFIX_TOTAL_EXPENSE:{int(tot_exp)}->{s13}")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": "total_expense",
                        "old_value": int(tot_exp),
                        "new_value": s13,
                        "reason": "spurious_prefix_on_total_expense_with_consistent_form13",
                    })

    # Pattern D: total_expense corrupted (>= 500M or >= 100M exceeding sub-500M total_income) while form_13 / carry-over satisfies prev + cur - exp == next
    cur_tot_exp = _clean_val(f2.get("total_expense"))
    tot_inc_cur_d = _clean_val(f2.get("total_income"))
    is_exp_outlier_d = cur_tot_exp is not None and (
        int(cur_tot_exp) >= 500_000_000
        or (tot_inc_cur_d is not None and 0 < int(tot_inc_cur_d) < 500_000_000 and int(cur_tot_exp) >= 100_000_000 and int(cur_tot_exp) > int(tot_inc_cur_d))
    )
    if is_exp_outlier_d and prev_co is not None and cur_inc is not None and next_co is not None:
        f13_chk_d = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        f13_cands_d: List[int] = []
        if f13_chk_d is not None:
            if f13_chk_d["ordinary_expense_total"] is not None and f13_chk_d["political_expense_total"] is not None:
                cand_s13 = int(f13_chk_d["ordinary_expense_total"]) + int(f13_chk_d["political_expense_total"])
                if 0 <= cand_s13 < 500_000_000:
                    f13_cands_d.append(cand_s13)
            if f13_chk_d["expense_grand_total"] is not None:
                cand_g13 = int(f13_chk_d["expense_grand_total"])
                if 0 <= cand_g13 < 500_000_000 and cand_g13 not in f13_cands_d:
                    f13_cands_d.append(cand_g13)
        f13_match_d = next((cv for cv in f13_cands_d if int(prev_co) + int(cur_inc) - cv == int(next_co)), None)
        if f13_match_d is not None:
            old_e_d = int(cur_tot_exp)
            f2["total_expense"] = f13_match_d
            if tot_inc_cur_d is None or int(tot_inc_cur_d) != int(prev_co) + int(cur_inc):
                f2["total_income"] = int(prev_co) + int(cur_inc)
            added_flags.append(f"AUTO_REPAIRED_TOTAL_EXPENSE_FROM_CARRYOVER_F13:{old_e_d}->{f13_match_d}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "total_expense",
                "old_value": old_e_d,
                "new_value": f13_match_d,
                "reason": "carryover_equation_and_form13_sum_exact",
            })
        elif (
            tot_inc_cur_d is not None
            and 0 < int(tot_inc_cur_d) < 500_000_000
            and int(prev_co) + int(cur_inc) == int(tot_inc_cur_d)
            and 0 <= int(next_co) <= int(tot_inc_cur_d)
        ):
            solved_exp_d = int(tot_inc_cur_d) - int(next_co)
            old_e_d = int(cur_tot_exp)
            f2["total_expense"] = solved_exp_d
            added_flags.append(f"AUTO_REPAIRED_TOTAL_EXPENSE_FROM_TI_MINUS_CN:{old_e_d}->{solved_exp_d}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "total_expense",
                "old_value": old_e_d,
                "new_value": solved_exp_d,
                "reason": "total_income_verified_solve_expense",
            })

    # Pattern E: missing/stale total_expense + noisy income_current_year resolved jointly via f13 + breakdown sum
    tot_inc_e = _clean_val(f2.get("total_income"))
    cur_inc_e = _clean_val(f2.get("income_current_year"))
    tot_exp_e = _clean_val(f2.get("total_expense"))
    if tot_inc_e is not None and prev_co is not None and next_co is not None:
        don_e = _clean_val(f2.get("donation_total"))
        if don_e is None:
            don_e = _clean_val(f2.get("donation_subtotal"))
        inc_bd_e = int(don_e or 0) + sum(
            int(_clean_val(f2.get(c)) or 0)
            for c in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
        )
        expected_inc_e = int(tot_inc_e) - int(prev_co)
        f13_e = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        f13_exp_ok = False
        f13_val_e: Optional[int] = None
        if f13_e is not None:
            o13_e = _clean_val(f13_e["ordinary_expense_total"])
            p13_e = _clean_val(f13_e["political_expense_total"])
            g13_e = _clean_val(f13_e["expense_grand_total"])
            if o13_e is not None and p13_e is not None and g13_e is not None and int(o13_e) + int(p13_e) == int(g13_e):
                if int(tot_inc_e) - int(g13_e) == int(next_co):
                    f13_exp_ok = True
                    f13_val_e = int(g13_e)
        if (
            f13_exp_ok
            and f13_val_e is not None
            and expected_inc_e > 0
            and expected_inc_e == inc_bd_e
            and (
                cur_inc_e is None
                or (
                    int(cur_inc_e) > expected_inc_e
                    and len(str(expected_inc_e)) >= 3
                    and str(int(cur_inc_e)).startswith(str(expected_inc_e)[:3])
                )
            )
        ):
            old_ic_e = cur_inc_e
            old_te_e = tot_exp_e
            f2["income_current_year"] = expected_inc_e
            if old_ic_e != expected_inc_e:
                added_flags.append(f"AUTO_REPAIRED_INCOME_WITH_F13_AND_BREAKDOWN:{old_ic_e}->{expected_inc_e}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "income_current_year",
                    "old_value": old_ic_e,
                    "new_value": expected_inc_e,
                    "reason": "carryover_eq_and_breakdown_and_form13_exact",
                })
            if old_te_e is None or int(old_te_e) != f13_val_e:
                f2["total_expense"] = f13_val_e
                added_flags.append(f"AUTO_REPAIRED_EXPENSE_FROM_F13_CARRYOVER:{old_te_e}->{f13_val_e}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "total_expense",
                    "old_value": old_te_e,
                    "new_value": f13_val_e,
                    "reason": "carryover_eq_and_form13_exact",
                })

    # Pattern F (Drop 90): total_expense >= 100M inflated by leading empty-box prefix while form_13 ord+pol is < 10M
    cur_te_f = _clean_val(f2.get("total_expense"))
    if cur_te_f is not None and int(cur_te_f) >= 100_000_000:
        f13_f = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        if f13_f is not None:
            o13_f = _clean_val(f13_f["ordinary_expense_total"])
            p13_f = _clean_val(f13_f["political_expense_total"])
            g13_f = _clean_val(f13_f["expense_grand_total"])
            if o13_f is not None and p13_f is not None:
                s13_f = int(o13_f) + int(p13_f)
                if 0 < s13_f < 10_000_000:
                    tot_inc_f = _clean_val(f2.get("total_income"))
                    cur_inc_f = _clean_val(f2.get("income_current_year"))
                    matches_suffix_or_eq = (
                        str(int(cur_te_f)).endswith(str(s13_f))
                        or abs(int(cur_te_f) - s13_f) == 100_000_000
                        or (int(p13_f) >= 1000 and str(int(cur_te_f)).endswith(str(int(p13_f))))
                        or (
                            prev_co is not None
                            and cur_inc_f is not None
                            and tot_inc_f is not None
                            and next_co is not None
                            and int(prev_co) + int(cur_inc_f) == int(tot_inc_f)
                            and int(tot_inc_f) - s13_f == int(next_co)
                        )
                    )
                    grand_ok = (
                        g13_f is None
                        or int(g13_f) == s13_f
                        or str(int(g13_f)).endswith(str(s13_f))
                        or (int(p13_f) >= 1000 and str(int(g13_f)).endswith(str(int(p13_f))))
                    )
                    if matches_suffix_or_eq and grand_ok:
                        old_te_f = int(cur_te_f)
                        f2["total_expense"] = s13_f
                        added_flags.append(f"AUTO_REPAIRED_TOTAL_EXPENSE_PREFIX_SUB10M_F13:{old_te_f}->{s13_f}")
                        actions.append({
                            "report_uid": report_uid,
                            "table_name": "form_02_summary",
                            "column_name": "total_expense",
                            "old_value": old_te_f,
                            "new_value": s13_f,
                            "reason": "drop90_sub10m_f13_suffix_or_carryover_repair",
                        })

    # Pattern G (Drop 91): zero-denominator income_current_year (NULL/0) recovered from exact identity + inc_bd
    tot_inc_g = _clean_val(f2.get("total_income"))
    cur_inc_g = _clean_val(f2.get("income_current_year"))
    tot_exp_g = _clean_val(f2.get("total_expense"))
    if cur_inc_g is None or int(cur_inc_g) == 0:
        don_g = _clean_val(f2.get("donation_total"))
        if don_g is None:
            don_g = _clean_val(f2.get("donation_subtotal"))
        if don_g is None:
            di_g = _clean_val(f2.get("donation_individual")) or 0
            dc_g = _clean_val(f2.get("donation_corp")) or 0
            dp_g = _clean_val(f2.get("donation_political_org")) or 0
            da_g = _clean_val(f2.get("donation_anonymous")) or 0
            don_g = int(di_g) + int(dc_g) + int(dp_g) + int(da_g)
        inc_bd_g = int(don_g or 0) + sum(
            int(_clean_val(f2.get(c)) or 0)
            for c in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
        )
        if 0 < inc_bd_g < 100_000_000:
            if (
                tot_inc_g is not None
                and int(tot_inc_g) > 0
                and prev_co is not None
                and int(prev_co) >= 0
                and int(tot_inc_g) - int(prev_co) == inc_bd_g
            ):
                f2["income_current_year"] = inc_bd_g
                added_flags.append(f"AUTO_REPAIRED_ZERO_DENOM_INCOME_FROM_TOTAL:{cur_inc_g}->{inc_bd_g}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "income_current_year",
                    "old_value": cur_inc_g,
                    "new_value": inc_bd_g,
                    "reason": "drop91_zero_denom_income_from_total_minus_prev",
                })
            elif (
                (prev_co is None or int(prev_co) == 0)
                and (tot_inc_g is None or int(tot_inc_g) == 0)
                and tot_exp_g is not None
                and int(tot_exp_g) > 0
                and next_co is not None
                and int(next_co) >= 0
                and int(tot_exp_g) + int(next_co) == inc_bd_g
            ):
                f2["income_current_year"] = inc_bd_g
                f2["total_income"] = inc_bd_g
                added_flags.append(f"AUTO_REPAIRED_ZERO_DENOM_INCOME_FROM_EXP_NEXT:{cur_inc_g}->{inc_bd_g}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "income_current_year",
                    "old_value": cur_inc_g,
                    "new_value": inc_bd_g,
                    "reason": "drop91_zero_denom_income_from_expense_plus_next",
                })

    # Pattern H (Drop 91): zero-denominator total_expense (NULL/0) recovered from carryover identity or exact f13
    tot_inc_h = _clean_val(f2.get("total_income"))
    cur_te_h = _clean_val(f2.get("total_expense"))
    next_co_h = _clean_val(f2.get("carry_over_next"))
    if cur_te_h is None or int(cur_te_h) == 0:
        f13_h = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        if f13_h is not None:
            o13_h = _clean_val(f13_h["ordinary_expense_total"])
            p13_h = _clean_val(f13_h["political_expense_total"])
            g13_h = _clean_val(f13_h["expense_grand_total"])
            if o13_h is not None and p13_h is not None:
                exp_bd_h = int(o13_h) + int(p13_h)
                if 0 < exp_bd_h < 100_000_000:
                    if (
                        tot_inc_h is not None
                        and int(tot_inc_h) > 0
                        and next_co_h is not None
                        and int(next_co_h) >= 0
                        and int(tot_inc_h) - int(next_co_h) == exp_bd_h
                    ):
                        f2["total_expense"] = exp_bd_h
                        added_flags.append(f"AUTO_REPAIRED_ZERO_DENOM_EXPENSE_FROM_TOTAL:{cur_te_h}->{exp_bd_h}")
                        actions.append({
                            "report_uid": report_uid,
                            "table_name": "form_02_summary",
                            "column_name": "total_expense",
                            "old_value": cur_te_h,
                            "new_value": exp_bd_h,
                            "reason": "drop91_zero_denom_expense_from_total_minus_next",
                        })
                    elif (
                        cur_te_h is None
                        and g13_h is not None
                        and int(g13_h) == exp_bd_h
                        and (tot_inc_h is None or int(tot_inc_h) == 0 or next_co_h is None or int(tot_inc_h) != int(next_co_h))
                    ):
                        f2["total_expense"] = exp_bd_h
                        added_flags.append(f"AUTO_REPAIRED_ZERO_DENOM_EXPENSE_FROM_F13_GRAND:{cur_te_h}->{exp_bd_h}")
                        actions.append({
                            "report_uid": report_uid,
                            "table_name": "form_02_summary",
                            "column_name": "total_expense",
                            "old_value": cur_te_h,
                            "new_value": exp_bd_h,
                            "reason": "drop91_zero_denom_expense_from_f13_grand",
                        })
                        if tot_inc_h is not None and int(tot_inc_h) >= exp_bd_h and next_co_h is None:
                            f2["carry_over_next"] = int(tot_inc_h) - exp_bd_h

    # Pattern I (Drop 92): 5-column carryover identity holds while a single income column exceeds income_current_year
    tot_inc_i = _clean_val(f2.get("total_income"))
    cur_inc_i = _clean_val(f2.get("income_current_year"))
    tot_exp_i = _clean_val(f2.get("total_expense"))
    next_co_i = _clean_val(f2.get("carry_over_next"))
    if (
        tot_inc_i is not None
        and int(tot_inc_i) > 0
        and prev_co is not None
        and int(prev_co) >= 0
        and cur_inc_i is not None
        and int(cur_inc_i) > 0
        and tot_exp_i is not None
        and int(tot_exp_i) >= 0
        and next_co_i is not None
        and int(next_co_i) >= 0
        and int(prev_co) + int(cur_inc_i) == int(tot_inc_i)
        and int(tot_inc_i) - int(tot_exp_i) == int(next_co_i)
    ):
        inc_cols_i = (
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
        vals_i = {c: int(_clean_val(f2.get(c)) or 0) for c in inc_cols_i}
        inc_bd_i = sum(vals_i.values())
        cur_ic_val = int(cur_inc_i)
        if inc_bd_i > cur_ic_val:
            big_cols = [(c, v) for c, v in vals_i.items() if v > cur_ic_val]
            if len(big_cols) == 1:
                col_i, val_i = big_cols[0]
                rem_i = cur_ic_val - (inc_bd_i - val_i)
                if rem_i > 0:
                    repaired_reason_i: Optional[str] = None
                    # I1: double-count (val == 2 * rem) on sub-income columns
                    if (
                        col_i in ("business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
                        and val_i == 2 * rem_i
                    ):
                        repaired_reason_i = "drop92_inflated_inc_col_double_count"

                    # I2: detail-table exact match
                    if repaired_reason_i is None:
                        tbl_map_i = {
                            "business_income_total": "form_03_business_income",
                            "loan_income_total": "form_04_loans",
                            "grant_income_total": "form_05_grant_income",
                            "other_income_total": "form_06_other_income",
                        }
                        if col_i in tbl_map_i:
                            drows_i = t_conn.execute(
                                f"SELECT row_kind, amount FROM {tbl_map_i[col_i]} WHERE report_uid = ?",
                                (report_uid,),
                            ).fetchall()
                            det_sum_i = sum(
                                int(dr["amount"])
                                for dr in drows_i
                                if (dr["row_kind"] or "detail") in ("detail", "other_aggregate") and dr["amount"] is not None
                            )
                            has_tot_match_i = any(
                                dr["row_kind"] in ("total", "page_subtotal", "subtotal")
                                and dr["amount"] is not None
                                and int(dr["amount"]) == rem_i
                                for dr in drows_i
                            )
                            if (drows_i and det_sum_i == rem_i) or has_tot_match_i:
                                repaired_reason_i = "drop92_inflated_inc_col_detail_match"
                        elif col_i in ("donation_individual", "donation_corp", "donation_political_org"):
                            cat_map_i = {
                                "donation_individual": ("個人", "1", "1.個人"),
                                "donation_corp": ("法人その他の団体", "2", "2.法人・その他の団体", "法人"),
                                "donation_political_org": ("政治団体", "3", "3.政治団体"),
                            }
                            drows_7 = t_conn.execute(
                                "SELECT row_kind, donor_category, amount FROM form_07_donations WHERE report_uid = ?",
                                (report_uid,),
                            ).fetchall()
                            matched_7 = [
                                dr for dr in drows_7
                                if (dr["donor_category"] or "").strip() in cat_map_i[col_i]
                            ]
                            det_sum_7 = sum(
                                int(dr["amount"])
                                for dr in matched_7
                                if (dr["row_kind"] or "detail") in ("detail", "other_aggregate") and dr["amount"] is not None
                            )
                            has_tot_7 = any(
                                dr["row_kind"] in ("total", "page_subtotal", "subtotal")
                                and dr["amount"] is not None
                                and int(dr["amount"]) == rem_i
                                for dr in matched_7
                            )
                            if (matched_7 and det_sum_7 == rem_i) or has_tot_7:
                                repaired_reason_i = "drop92_inflated_inc_col_form07_match"

                    # I3: empty-box prefix (<=3 digits) or trailing noise (<=2 digits) containment
                    if repaired_reason_i is None and rem_i >= 10:
                        s_val_i = str(val_i)
                        s_rem_i = str(rem_i)
                        if len(s_val_i) > len(s_rem_i) and (
                            (s_val_i.endswith(s_rem_i) and (len(s_val_i) - len(s_rem_i)) <= 3)
                            or (s_val_i.startswith(s_rem_i) and (len(s_val_i) - len(s_rem_i)) <= 2)
                        ):
                            repaired_reason_i = "drop92_inflated_inc_col_prefix_suffix_trim"

                    if repaired_reason_i is not None:
                        f2[col_i] = rem_i
                        if col_i in ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous"):
                            di_n = int(_clean_val(f2.get("donation_individual")) or 0)
                            dc_n = int(_clean_val(f2.get("donation_corp")) or 0)
                            dp_n = int(_clean_val(f2.get("donation_political_org")) or 0)
                            da_n = int(_clean_val(f2.get("donation_anonymous")) or 0)
                            f2["donation_subtotal"] = di_n + dc_n + dp_n
                            f2["donation_total"] = di_n + dc_n + dp_n + da_n
                        added_flags.append(f"AUTO_REPAIRED_INFLATED_INC_COL_CORE5:{col_i}:{val_i}->{rem_i}")
                        actions.append({
                            "report_uid": report_uid,
                            "table_name": "form_02_summary",
                            "column_name": col_i,
                            "old_value": val_i,
                            "new_value": rem_i,
                            "reason": repaired_reason_i,
                        })

    # Pattern J (Drop 95): Empty-box noise in form_13 ordinary_expense_total when political_expense_total == total_expense
    # and form_14 has zero positive detail rows.
    te_j = _clean_val(f2.get("total_expense"))
    if te_j is not None and int(te_j) > 0:
        f13_j = t_conn.execute(
            """
            SELECT ordinary_expense_total, political_expense_total, expense_grand_total
              FROM form_13_expense_summary
             WHERE report_uid = ?
            """,
            (report_uid,),
        ).fetchone()
        if f13_j is not None:
            ord_j = _clean_val(f13_j["ordinary_expense_total"])
            pol_j = _clean_val(f13_j["political_expense_total"])
            if (
                pol_j is not None
                and int(pol_j) == int(te_j)
                and ord_j is not None
                and int(ord_j) in (1, 10, 11, 100, 111, 196, 197, 198, 199, 200, 201, 202)
            ):
                cnt14_j = t_conn.execute(
                    "SELECT COUNT(*) FROM form_14_ordinary_expenses WHERE report_uid = ? AND amount > 0",
                    (report_uid,),
                ).fetchone()[0]
                if int(cnt14_j or 0) == 0:
                    old_ord_j = int(ord_j)
                    t_conn.execute(
                        "UPDATE form_13_expense_summary SET ordinary_expense_total = 0 WHERE report_uid = ?",
                        (report_uid,),
                    )
                    if _clean_val(f2.get("ordinary_expense_total")) == old_ord_j:
                        f2["ordinary_expense_total"] = 0
                    added_flags.append(f"AUTO_REPAIRED_F13_EMPTY_BOX_NOISE:ordinary:{old_ord_j}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_13_expense_summary",
                        "column_name": "ordinary_expense_total",
                        "old_value": old_ord_j,
                        "new_value": 0,
                        "reason": "f13_empty_box_noise_zeroed_matching_total_expense",
                    })

    # Pattern K (Drop 95): Trailing-000 truncation on donation_individual when donation_total restores 1-yen exact identity.
    inc_k = _clean_val(f2.get("income_current_year"))
    di_k = _clean_val(f2.get("donation_individual"))
    dt_k = _clean_val(f2.get("donation_total"))
    dc_k = int(_clean_val(f2.get("donation_corp")) or 0)
    dp_k = int(_clean_val(f2.get("donation_political_org")) or 0)
    da_k = int(_clean_val(f2.get("donation_anonymous")) or 0)
    if (
        inc_k is not None
        and dt_k is not None
        and di_k is not None
        and int(dt_k) > 0
        and int(di_k) > 0
        and dc_k == 0
        and dp_k == 0
        and da_k == 0
        and int(di_k) * 1000 == int(dt_k)
    ):
        dues_k = int(_clean_val(f2.get("dues_amount")) or 0)
        biz_k = int(_clean_val(f2.get("business_income_total")) or 0)
        loan_k = int(_clean_val(f2.get("loan_income_total")) or 0)
        grant_k = int(_clean_val(f2.get("grant_income_total")) or 0)
        oth_k = int(_clean_val(f2.get("other_income_total")) or 0)
        if dues_k + int(dt_k) + biz_k + loan_k + grant_k + oth_k == int(inc_k):
            old_di_k = int(di_k)
            new_di_k = int(dt_k)
            f2["donation_individual"] = new_di_k
            f2["donation_subtotal"] = new_di_k
            added_flags.append(f"AUTO_REPAIRED_DONATION_IND_X1000_FROM_TOTAL:{old_di_k}->{new_di_k}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "donation_individual",
                "old_value": old_di_k,
                "new_value": new_di_k,
                "reason": "donation_individual_x1000_matches_total_and_income",
            })

    # Pattern L1 (Phase A / CR-BA-04): income_current_year repaired from verified total_income - carry_over_prev == inc_bd (Bucket A5)
    tot_inc_l = _clean_val(f2.get("total_income"))
    cur_inc_l = _clean_val(f2.get("income_current_year"))
    tot_exp_l = _clean_val(f2.get("total_expense"))
    next_co_l = _clean_val(f2.get("carry_over_next"))
    if tot_inc_l is not None and int(tot_inc_l) > 0 and prev_co is not None and int(prev_co) >= 0:
        expected_inc_l = int(tot_inc_l) - int(prev_co)
        don_l = _clean_val(f2.get("donation_total"))
        if don_l is None:
            don_l = _clean_val(f2.get("donation_subtotal"))
        if don_l is None:
            don_l = (
                int(_clean_val(f2.get("donation_individual")) or 0)
                + int(_clean_val(f2.get("donation_corp")) or 0)
                + int(_clean_val(f2.get("donation_political_org")) or 0)
                + int(_clean_val(f2.get("donation_anonymous")) or 0)
            )
        inc_bd_l = int(don_l or 0) + sum(
            int(_clean_val(f2.get(c)) or 0)
            for c in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
        )
        if (
            expected_inc_l > 0
            and inc_bd_l == expected_inc_l
            and (cur_inc_l is None or int(cur_inc_l) != expected_inc_l)
        ):
            carry_exp_ok_l = (
                tot_exp_l is not None
                and next_co_l is not None
                and int(tot_inc_l) - int(tot_exp_l) == int(next_co_l)
            )
            cur_s_l = str(int(cur_inc_l)) if cur_inc_l is not None else ""
            exp_s_l = str(expected_inc_l)
            digit_corrob_l = bool(
                cur_inc_l is not None
                and min(len(cur_s_l), len(exp_s_l)) >= 3
                and (
                    exp_s_l.endswith(cur_s_l)
                    or cur_s_l.endswith(exp_s_l)
                    or exp_s_l.startswith(cur_s_l)
                    or cur_s_l.startswith(exp_s_l)
                )
            )
            if carry_exp_ok_l or digit_corrob_l:
                old_ic_l = cur_inc_l
                f2["income_current_year"] = expected_inc_l
                added_flags.append(f"AUTO_REPAIRED_INCOME_FROM_CARRYOVER_AND_BREAKDOWN:{old_ic_l}->{expected_inc_l}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "income_current_year",
                    "old_value": old_ic_l,
                    "new_value": expected_inc_l,
                    "reason": "phase_a_carryover_minus_prev_equals_breakdown_exact",
                })

    # Pattern L2 (Phase A / CR-BA-04): form_13 10-subitem exact sum matching total_expense (Buckets B2/B3/B5)
    tot_exp_l2 = _clean_val(f2.get("total_expense"))
    if tot_exp_l2 is not None and int(tot_exp_l2) > 0:
        f13_l2 = t_conn.execute(
            """
            SELECT ordinary_expense_total, political_expense_total, expense_grand_total,
                   exp_personnel, exp_utility, exp_supplies, exp_office,
                   exp_org_activity, exp_election, exp_business_total, exp_research, exp_grants, exp_other
              FROM form_13_expense_summary
             WHERE report_uid = ?
            """,
            (report_uid,),
        ).fetchone()
        if f13_l2 is not None:
            ord_sub_cols_l2 = ("exp_personnel", "exp_utility", "exp_supplies", "exp_office")
            pol_sub_cols_l2 = ("exp_org_activity", "exp_election", "exp_business_total", "exp_research", "exp_grants", "exp_other")
            any_sub_l2 = any(_clean_val(f13_l2[c]) is not None for c in ord_sub_cols_l2 + pol_sub_cols_l2)
            sub_ord_l2 = sum(int(_clean_val(f13_l2[c]) or 0) for c in ord_sub_cols_l2)
            sub_pol_l2 = sum(int(_clean_val(f13_l2[c]) or 0) for c in pol_sub_cols_l2)
            cur_o13_l2 = int(_clean_val(f13_l2["ordinary_expense_total"]) or 0)
            cur_p13_l2 = int(_clean_val(f13_l2["political_expense_total"]) or 0)
            if (
                any_sub_l2
                and (sub_ord_l2 + sub_pol_l2) == int(tot_exp_l2)
                and (cur_o13_l2 + cur_p13_l2) != int(tot_exp_l2)
            ):
                t_conn.execute(
                    """
                    UPDATE form_13_expense_summary
                       SET ordinary_expense_total = ?,
                           political_expense_total = ?,
                           expense_grand_total = ?
                     WHERE report_uid = ?
                    """,
                    (sub_ord_l2, sub_pol_l2, int(tot_exp_l2), report_uid),
                )
                f2["ordinary_expense_total"] = sub_ord_l2
                f2["political_expense_total"] = sub_pol_l2
                added_flags.append(
                    f"AUTO_REPAIRED_F13_FROM_10_SUBITEMS:{cur_o13_l2}+{cur_p13_l2}->{sub_ord_l2}+{sub_pol_l2}"
                )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_13_expense_summary",
                    "column_name": "ordinary_expense_total/political_expense_total",
                    "old_value": cur_o13_l2 + cur_p13_l2,
                    "new_value": int(tot_exp_l2),
                    "reason": "phase_a_f13_10_subitems_exact_sum",
                })

    # Pattern M (Drop 122): Carry-over / total_income exact identity proves 9-col inc_sum is exact income_current_year
    tot_inc_m = _clean_val(f2.get("total_income"))
    prev_co_m = _clean_val(f2.get("carry_over_prev"))
    cur_inc_m = _clean_val(f2.get("income_current_year"))
    tot_exp_m = _clean_val(f2.get("total_expense"))
    next_co_m = _clean_val(f2.get("carry_over_next"))
    inc_bd_cols_m = (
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
    inc_sum_m = sum(int(_clean_val(f2.get(c)) or 0) for c in inc_bd_cols_m)
    if (
        inc_sum_m > 0
        and cur_inc_m != inc_sum_m
        and prev_co_m is not None
        and tot_exp_m is not None
        and next_co_m is not None
    ):
        cur_ic_int = int(cur_inc_m or 0)
        cond_m1 = (
            (int(prev_co_m) + cur_ic_int - int(tot_exp_m) != int(next_co_m))
            and (int(prev_co_m) + inc_sum_m - int(tot_exp_m) == int(next_co_m))
            and (
                tot_inc_m is None
                or int(prev_co_m) + inc_sum_m == int(tot_inc_m)
                or int(prev_co_m) + cur_ic_int != int(tot_inc_m)
            )
        )
        cond_m2 = (
            tot_inc_m is not None
            and int(tot_inc_m) > 0
            and (int(prev_co_m) + cur_ic_int != int(tot_inc_m))
            and (int(tot_inc_m) - int(prev_co_m) == inc_sum_m)
            and (int(tot_inc_m) - int(tot_exp_m) == int(next_co_m))
        )
        if cond_m1 or cond_m2:
            old_ic_m = cur_inc_m
            f2["income_current_year"] = inc_sum_m
            if (int(prev_co_m) + inc_sum_m - int(tot_exp_m) == int(next_co_m)) and (
                tot_inc_m is None or int(tot_inc_m) != int(prev_co_m) + inc_sum_m
            ):
                f2["total_income"] = int(prev_co_m) + inc_sum_m
            added_flags.append(f"AUTO_REPAIRED_INCOME_FROM_CARRYOVER_BREAKDOWN_IDENTITY:{old_ic_m}->{inc_sum_m}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "income_current_year",
                "old_value": old_ic_m,
                "new_value": inc_sum_m,
                "reason": "drop122_carryover_or_total_income_proves_inc_sum",
            })

    # Pattern N (Drop 122): Carry-over / total_income exact identity proves form_13 exp_sum is exact total_expense
    tot_inc_n = _clean_val(f2.get("total_income"))
    prev_co_n = _clean_val(f2.get("carry_over_prev"))
    cur_inc_n = _clean_val(f2.get("income_current_year"))
    cur_exp_n = _clean_val(f2.get("total_expense"))
    next_co_n = _clean_val(f2.get("carry_over_next"))
    f13_n = t_conn.execute(
        "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?",
        (report_uid,),
    ).fetchone()
    if f13_n is not None and next_co_n is not None:
        o13_n = _clean_val(f13_n["ordinary_expense_total"])
        p13_n = _clean_val(f13_n["political_expense_total"])
        g13_n = _clean_val(f13_n["expense_grand_total"])
        if o13_n is not None or p13_n is not None:
            exp_sum_n = int(o13_n or 0) + int(p13_n or 0)
            if exp_sum_n > 0 and cur_exp_n != exp_sum_n and (g13_n is None or int(g13_n) == exp_sum_n):
                cur_exp_int = int(cur_exp_n or 0)
                cond_n1 = (
                    prev_co_n is not None
                    and cur_inc_n is not None
                    and (int(prev_co_n) + int(cur_inc_n) - cur_exp_int != int(next_co_n))
                    and (int(prev_co_n) + int(cur_inc_n) - exp_sum_n == int(next_co_n))
                )
                cond_n2 = (
                    tot_inc_n is not None
                    and int(tot_inc_n) > 0
                    and (int(tot_inc_n) - cur_exp_int != int(next_co_n))
                    and (int(tot_inc_n) - int(next_co_n) == exp_sum_n)
                    and (prev_co_n is None or cur_inc_n is None or int(prev_co_n) + int(cur_inc_n) == int(tot_inc_n))
                )
                if cond_n1 or cond_n2:
                    old_exp_n = cur_exp_n
                    f2["total_expense"] = exp_sum_n
                    added_flags.append(f"AUTO_REPAIRED_EXPENSE_FROM_CARRYOVER_F13_IDENTITY:{old_exp_n}->{exp_sum_n}")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": "total_expense",
                        "old_value": old_exp_n,
                        "new_value": exp_sum_n,
                        "reason": "drop122_carryover_or_total_income_proves_f13_exp_sum",
                    })

    # === Phase 2 (Drop 142): Rules L2-2 .. L2-7 (strictly over-determined identities) ===
    inc_bd_cols_p2 = (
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

    def _cur_inc_bd() -> int:
        return sum(int(_clean_val(f2.get(c)) or 0) for c in inc_bd_cols_p2)

    # Rule L2-2 (Pattern M2): Over-determined F = G - E == inc_bd (even without next_co)
    e_m2 = _clean_val(f2.get("carry_over_prev"))
    f_m2 = _clean_val(f2.get("income_current_year"))
    g_m2 = _clean_val(f2.get("total_income"))
    h_m2 = _clean_val(f2.get("total_expense"))
    i_m2 = _clean_val(f2.get("carry_over_next"))
    inc_bd_m2 = _cur_inc_bd()
    if (
        e_m2 is not None
        and g_m2 is not None
        and int(g_m2) >= int(e_m2) >= 0
        and (int(e_m2) + int(f_m2 or 0) != int(g_m2))
        and int(f_m2 or 0) != inc_bd_m2
        and (int(g_m2) - int(e_m2) == inc_bd_m2)
    ):
        safe_m2 = inc_bd_m2 > 0 or (
            inc_bd_m2 == 0
            and int(e_m2) == int(g_m2) > 0
            and h_m2 is not None
            and i_m2 is not None
            and int(g_m2) - int(h_m2) == int(i_m2)
        )
        if safe_m2:
            old_f_m2 = f_m2
            f2["income_current_year"] = inc_bd_m2
            added_flags.append(f"AUTO_REPAIRED_M2_INCOME_FROM_G_MINUS_E:{old_f_m2}->{inc_bd_m2}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "income_current_year",
                "old_value": old_f_m2,
                "new_value": inc_bd_m2,
                "reason": "drop142_m2_g_minus_e_equals_inc_bd",
            })

    # Rule L2-3 (Pattern N2): Over-determined H = G - I == exp_bd (even without E/F)
    g_n2 = _clean_val(f2.get("total_income"))
    h_n2 = _clean_val(f2.get("total_expense"))
    i_n2 = _clean_val(f2.get("carry_over_next"))
    f13_n2 = t_conn.execute(
        "SELECT * FROM form_13_expense_summary WHERE report_uid = ?",
        (report_uid,),
    ).fetchone()
    if f13_n2 is not None:
        o_n2 = int(_clean_val(f13_n2["ordinary_expense_total"]) or 0)
        p_n2 = int(_clean_val(f13_n2["political_expense_total"]) or 0)
    else:
        o_n2 = int(_clean_val(f2.get("ordinary_expense_total")) or 0)
        p_n2 = int(_clean_val(f2.get("political_expense_total")) or 0)
    exp_bd_n2 = o_n2 + p_n2
    if (
        g_n2 is not None
        and i_n2 is not None
        and int(g_n2) >= int(i_n2) >= 0
        and (int(g_n2) - int(h_n2 or 0) != int(i_n2))
        and int(h_n2 or 0) != exp_bd_n2
        and (int(g_n2) - int(i_n2) == exp_bd_n2)
    ):
        safe_n2 = exp_bd_n2 > 0
        if not safe_n2 and exp_bd_n2 == 0 and int(g_n2) == int(i_n2) > 0:
            has_f13_gt = bool(f13_n2 is not None and int(_clean_val(f13_n2["expense_grand_total"]) or 0) > 0)
            e_chk = _clean_val(f2.get("carry_over_prev"))
            f_chk = _clean_val(f2.get("income_current_year"))
            if not has_f13_gt and e_chk is not None and f_chk is not None and int(e_chk) + int(f_chk) == int(g_n2):
                has_pos_exp = False
                for tbl_e in ("form_14_ordinary_expenses", "form_15_political_expenses", "form_16_grants_detail"):
                    sr = t_conn.execute(
                        f"SELECT COALESCE(SUM(COALESCE(amount,0)),0) FROM {tbl_e} WHERE report_uid = ? AND amount > 0",
                        (report_uid,),
                    ).fetchone()
                    if sr and int(sr[0] or 0) > 0:
                        has_pos_exp = True
                        break
                safe_n2 = not has_pos_exp
        if safe_n2:
            old_h_n2 = h_n2
            f2["total_expense"] = exp_bd_n2
            added_flags.append(f"AUTO_REPAIRED_N2_EXPENSE_FROM_G_MINUS_I:{old_h_n2}->{exp_bd_n2}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "total_expense",
                "old_value": old_h_n2,
                "new_value": exp_bd_n2,
                "reason": "drop142_n2_g_minus_i_equals_exp_bd",
            })

    # Rule L2-4 (Pattern P): Single-category donation subtotal/total & zero-donation stray noise
    f_p = _clean_val(f2.get("income_current_year"))
    inc_bd_p = _cur_inc_bd()
    if f_p is not None and int(f_p) != inc_bd_p:
        j_p = int(_clean_val(f2.get("dues_amount")) or 0)
        k_p = int(_clean_val(f2.get("donation_individual")) or 0)
        l_p = int(_clean_val(f2.get("donation_corp")) or 0)
        m_p = int(_clean_val(f2.get("donation_political_org")) or 0)
        o_p = int(_clean_val(f2.get("donation_anonymous")) or 0)
        q_p = int(_clean_val(f2.get("business_income_total")) or 0)
        r_p = int(_clean_val(f2.get("loan_income_total")) or 0)
        s_p = int(_clean_val(f2.get("grant_income_total")) or 0)
        t_p = int(_clean_val(f2.get("other_income_total")) or 0)
        don_sub_p = int(_clean_val(f2.get("donation_subtotal")) or 0)
        don_tot_p = int(_clean_val(f2.get("donation_total")) or 0)
        non_don_p = j_p + q_p + r_p + s_p + t_p
        nz_klm_p = [
            col_k
            for col_k, val_k in (("donation_individual", k_p), ("donation_corp", l_p), ("donation_political_org", m_p))
            if val_k > 0
        ]
        # P1: uniquely 1 nonzero K/L/M category & donation_subtotal / donation_total closes F
        p1_applied = False
        if int(f_p) > 0 and len(nz_klm_p) == 1:
            target_col_p = nz_klm_p[0]
            if don_sub_p > 0 and (non_don_p + don_sub_p + o_p) == int(f_p):
                old_vp = int(_clean_val(f2.get(target_col_p)) or 0)
                f2[target_col_p] = don_sub_p
                f2["donation_total"] = don_sub_p + o_p
                p1_applied = True
                added_flags.append(f"AUTO_REPAIRED_P1_SINGLE_DONATION_SUBTOTAL:{target_col_p}:{old_vp}->{don_sub_p}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": target_col_p,
                    "old_value": old_vp,
                    "new_value": don_sub_p,
                    "reason": "drop142_p1_single_klm_matches_donation_subtotal",
                })
            elif don_tot_p > 0 and o_p == 0 and (non_don_p + don_tot_p) == int(f_p):
                old_vp = int(_clean_val(f2.get(target_col_p)) or 0)
                f2[target_col_p] = don_tot_p
                f2["donation_subtotal"] = don_tot_p
                p1_applied = True
                added_flags.append(f"AUTO_REPAIRED_P1_SINGLE_DONATION_TOTAL:{target_col_p}:{old_vp}->{don_tot_p}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": target_col_p,
                    "old_value": old_vp,
                    "new_value": don_tot_p,
                    "reason": "drop142_p1_single_klm_matches_donation_total",
                })
        # P2: zero donation_subtotal & donation_total & J+Q+R+S+T == F & zero form_07 detail rows
        if not p1_applied and don_sub_p == 0 and don_tot_p == 0 and non_don_p == int(f_p) and (k_p + l_p + m_p + o_p) > 0:
            f7_sum_row = t_conn.execute(
                "SELECT COALESCE(SUM(COALESCE(amount,0)),0) FROM form_07_donations WHERE report_uid = ? AND row_kind IN ('detail','other_aggregate') AND amount > 0",
                (report_uid,),
            ).fetchone()
            if not f7_sum_row or int(f7_sum_row[0] or 0) == 0:
                old_klmo = k_p + l_p + m_p + o_p
                for dc in ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous"):
                    if int(_clean_val(f2.get(dc)) or 0) > 0:
                        f2[dc] = 0
                added_flags.append(f"AUTO_REPAIRED_P2_ZERO_DONATION_NOISE:{old_klmo}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": "donation_klmo",
                    "old_value": old_klmo,
                    "new_value": 0,
                    "reason": "drop142_p2_zero_donation_stray_noise",
                })

    # Rule L2-5 (Pattern Q): form_13 one subtotal == H and counterpart has zero sub-items & zero detail rows
    h_q = _clean_val(f2.get("total_expense"))
    if h_q is not None and int(h_q) > 0 and f13_n2 is not None:
        u_q = int(_clean_val(f13_n2["ordinary_expense_total"]) or 0)
        v_q = int(_clean_val(f13_n2["political_expense_total"]) or 0)
        if (u_q + v_q) != int(h_q):
            if v_q == int(h_q) and 0 < u_q < int(h_q):
                ord_sub_q = sum(
                    int(_clean_val(f13_n2[c]) or 0)
                    for c in ("exp_personnel", "exp_utility", "exp_supplies", "exp_office")
                )
                f14_pos = t_conn.execute(
                    "SELECT COALESCE(SUM(COALESCE(amount,0)),0) FROM form_14_ordinary_expenses WHERE report_uid = ? AND amount > 0",
                    (report_uid,),
                ).fetchone()
                if ord_sub_q == 0 and (not f14_pos or int(f14_pos[0] or 0) == 0):
                    t_conn.execute(
                        "UPDATE form_13_expense_summary SET ordinary_expense_total = 0 WHERE report_uid = ?",
                        (report_uid,),
                    )
                    if f2.get("ordinary_expense_total") is not None:
                        f2["ordinary_expense_total"] = 0
                    added_flags.append(f"AUTO_REPAIRED_Q_STRAY_ORDINARY_NOISE:{u_q}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_13_expense_summary",
                        "column_name": "ordinary_expense_total",
                        "old_value": u_q,
                        "new_value": 0,
                        "reason": "drop142_q_pol_eq_h_zero_ord_subitems",
                    })
            elif u_q == int(h_q) and 0 < v_q < int(h_q):
                pol_cols_q = (
                    "exp_org_activity",
                    "exp_election",
                    "exp_business_total",
                    "exp_business_media",
                    "exp_business_pr",
                    "exp_business_party",
                    "exp_business_other",
                    "exp_research",
                    "exp_grants",
                    "exp_other",
                )
                pol_sub_q = sum(int(_clean_val(f13_n2[c]) or 0) for c in pol_cols_q)
                f15_pos = t_conn.execute(
                    "SELECT COALESCE(SUM(COALESCE(amount,0)),0) FROM form_15_political_expenses WHERE report_uid = ? AND amount > 0",
                    (report_uid,),
                ).fetchone()
                if pol_sub_q == 0 and (not f15_pos or int(f15_pos[0] or 0) == 0):
                    t_conn.execute(
                        "UPDATE form_13_expense_summary SET political_expense_total = 0 WHERE report_uid = ?",
                        (report_uid,),
                    )
                    if f2.get("political_expense_total") is not None:
                        f2["political_expense_total"] = 0
                    added_flags.append(f"AUTO_REPAIRED_Q_STRAY_POLITICAL_NOISE:{v_q}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_13_expense_summary",
                        "column_name": "political_expense_total",
                        "old_value": v_q,
                        "new_value": 0,
                        "reason": "drop142_q_ord_eq_h_zero_pol_subitems",
                    })

    # Rule L2-6 (Pattern R): Spurious leading border digit '1'/'4'/'7' on uniquely 1 component with core-5 anchor
    e_r = _clean_val(f2.get("carry_over_prev"))
    f_r = _clean_val(f2.get("income_current_year"))
    g_r = _clean_val(f2.get("total_income"))
    h_r = _clean_val(f2.get("total_expense"))
    i_r = _clean_val(f2.get("carry_over_next"))
    inc_bd_r = _cur_inc_bd()
    if (
        e_r is not None
        and f_r is not None
        and g_r is not None
        and int(f_r) > 0
        and int(e_r) + int(f_r) == int(g_r)
        and inc_bd_r > int(f_r)
    ):
        excess_r1 = inc_bd_r - int(f_r)
        hits_r1: List[Tuple[str, int, int]] = []
        for col_r1 in inc_bd_cols_p2:
            v_r1 = int(_clean_val(f2.get(col_r1)) or 0)
            sv_r1 = str(v_r1)
            if v_r1 >= 100 and sv_r1[0] in ("1", "4", "7"):
                stripped_r1 = int(sv_r1[1:])
                if (v_r1 - stripped_r1) == excess_r1:
                    hits_r1.append((col_r1, v_r1, stripped_r1))
        if len(hits_r1) == 1:
            col_hit, old_vr, new_vr = hits_r1[0]
            f2[col_hit] = new_vr
            if col_hit in ("donation_individual", "donation_corp", "donation_political_org"):
                new_sub = (
                    int(_clean_val(f2.get("donation_individual")) or 0)
                    + int(_clean_val(f2.get("donation_corp")) or 0)
                    + int(_clean_val(f2.get("donation_political_org")) or 0)
                )
                f2["donation_subtotal"] = new_sub
                f2["donation_total"] = new_sub + int(_clean_val(f2.get("donation_anonymous")) or 0)
            elif col_hit == "donation_anonymous":
                f2["donation_total"] = int(_clean_val(f2.get("donation_subtotal")) or 0) + new_vr
            added_flags.append(f"AUTO_REPAIRED_R1_LEAD_DIGIT:{col_hit}:{old_vr}->{new_vr}")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": col_hit,
                "old_value": old_vr,
                "new_value": new_vr,
                "reason": "drop142_r1_leading_border_digit_income_component",
            })

    if g_r is not None and h_r is not None and i_r is not None and int(h_r) > 0 and int(g_r) - int(h_r) == int(i_r):
        f13_r2 = t_conn.execute(
            "SELECT ordinary_expense_total, political_expense_total FROM form_13_expense_summary WHERE report_uid = ?",
            (report_uid,),
        ).fetchone()
        if f13_r2 is not None:
            u_r2 = int(_clean_val(f13_r2["ordinary_expense_total"]) or 0)
            v_r2 = int(_clean_val(f13_r2["political_expense_total"]) or 0)
        else:
            u_r2 = int(_clean_val(f2.get("ordinary_expense_total")) or 0)
            v_r2 = int(_clean_val(f2.get("political_expense_total")) or 0)
        if (u_r2 + v_r2) > int(h_r):
            excess_r2 = (u_r2 + v_r2) - int(h_r)
            hits_r2: List[Tuple[str, int, int]] = []
            for col_r2, val_r2 in (("ordinary_expense_total", u_r2), ("political_expense_total", v_r2)):
                sv_r2 = str(val_r2)
                if val_r2 >= 100 and sv_r2[0] in ("1", "4", "7"):
                    stripped_r2 = int(sv_r2[1:])
                    if (val_r2 - stripped_r2) == excess_r2:
                        hits_r2.append((col_r2, val_r2, stripped_r2))
            if len(hits_r2) == 1:
                col_hit2, old_vr2, new_vr2 = hits_r2[0]
                if f13_r2 is not None:
                    t_conn.execute(
                        f"UPDATE form_13_expense_summary SET {col_hit2} = ? WHERE report_uid = ?",
                        (new_vr2, report_uid),
                    )
                if f2.get(col_hit2) is not None or f13_r2 is None:
                    f2[col_hit2] = new_vr2
                added_flags.append(f"AUTO_REPAIRED_R2_LEAD_DIGIT:{col_hit2}:{old_vr2}->{new_vr2}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_13_expense_summary" if f13_r2 is not None else "form_02_summary",
                    "column_name": col_hit2,
                    "old_value": old_vr2,
                    "new_value": new_vr2,
                    "reason": "drop142_r2_leading_border_digit_expense_subtotal",
                })

    # Rule L2-7 (Pattern S): Unbacked power-of-10 empty-box noise with exact core-5 anchor
    inc_bd_s = _cur_inc_bd()
    if (
        e_r is not None
        and f_r is not None
        and g_r is not None
        and int(e_r) + int(f_r) == int(g_r)
        and inc_bd_s > int(f_r)
    ):
        excess_s = inc_bd_s - int(f_r)
        if excess_s in (1, 10, 100, 1000, 10000, 100000):
            tbl_for_s = {
                "business_income_total": "form_03_business_income",
                "loan_income_total": "form_04_loans",
                "grant_income_total": "form_05_grant_income",
                "other_income_total": "form_06_other_income",
            }
            hits_s: List[str] = []
            for col_s in (
                "dues_amount",
                "donation_anonymous",
                "business_income_total",
                "loan_income_total",
                "grant_income_total",
                "other_income_total",
            ):
                if int(_clean_val(f2.get(col_s)) or 0) != excess_s:
                    continue
                if col_s == "dues_amount" and int(_clean_val(f2.get("dues_member_count")) or 0) > 0:
                    continue
                if col_s in tbl_for_s:
                    t_chk = t_conn.execute(
                        f"SELECT COALESCE(SUM(COALESCE(amount,0)),0) FROM {tbl_for_s[col_s]} WHERE report_uid = ? AND amount > 0",
                        (report_uid,),
                    ).fetchone()
                    if t_chk and int(t_chk[0] or 0) > 0:
                        continue
                hits_s.append(col_s)
            if len(hits_s) == 1:
                col_s_hit = hits_s[0]
                f2[col_s_hit] = 0
                if col_s_hit == "donation_anonymous":
                    f2["donation_total"] = int(_clean_val(f2.get("donation_subtotal")) or 0)
                added_flags.append(f"AUTO_REPAIRED_S_POW10_NOISE:{col_s_hit}:{excess_s}->0")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col_s_hit,
                    "old_value": excess_s,
                    "new_value": 0,
                    "reason": "drop142_s_unbacked_pow10_empty_box_noise",
                })

    if actions:
        identity_prefixes = (
            "SUMMARY_INCOME_MISMATCH",
            "SUMMARY_EXPENSE_MISMATCH",
            "CARRY_OVER_MISMATCH",
            "TOTAL_EXPENSE_OVER_INCOME",
            "DONATION_SUBTOTAL_MISMATCH",
            "DONATION_TOTAL_MISMATCH",
            "EXPENSE_SUMMARY_MISMATCH",
            "DONATION_SPECIFIED_EXCEEDS_IND",
        )
        cur_flags_json = _strip_flags_by_prefix(f2.get("confidence_flags"), identity_prefixes)
        for nf in validate_form02_consistency(f2):
            cur_flags_json = _append_flag(cur_flags_json, nf)
        for af in added_flags:
            cur_flags_json = _append_flag(cur_flags_json, af)
        t_conn.execute(
            """
            UPDATE form_02_summary
               SET income_current_year = ?,
                   total_income = ?,
                   total_expense = ?,
                   carry_over_next = ?,
                   dues_amount = ?,
                   donation_individual = ?,
                   donation_corp = ?,
                   donation_political_org = ?,
                   donation_anonymous = ?,
                   donation_subtotal = ?,
                   donation_total = ?,
                   business_income_total = ?,
                   loan_income_total = ?,
                   grant_income_total = ?,
                   other_income_total = ?,
                   ordinary_expense_total = ?,
                   political_expense_total = ?,
                   confidence_flags = ?
             WHERE report_uid = ?
            """,
            (
                f2.get("income_current_year"),
                f2.get("total_income"),
                f2.get("total_expense"),
                f2.get("carry_over_next"),
                f2.get("dues_amount"),
                f2.get("donation_individual"),
                f2.get("donation_corp"),
                f2.get("donation_political_org"),
                f2.get("donation_anonymous"),
                f2.get("donation_subtotal"),
                f2.get("donation_total"),
                f2.get("business_income_total"),
                f2.get("loan_income_total"),
                f2.get("grant_income_total"),
                f2.get("other_income_total"),
                f2.get("ordinary_expense_total"),
                f2.get("political_expense_total"),
                cur_flags_json,
                report_uid,
            ),
        )
    return actions


def _compute_income_form_total(t_conn: sqlite3.Connection, table_name: str, report_uid: int) -> Tuple[int, bool]:
    """Compute income form total (use detail+other_aggregate sum unless an authoritative valid total > detail sum)."""
    rows = t_conn.execute(
        f"SELECT row_kind, amount FROM {table_name} WHERE report_uid = ?",
        (report_uid,),
    ).fetchall()
    if not rows:
        return 0, False
    det_sum = sum(
        int(r["amount"])
        for r in rows
        if r["row_kind"] in ("detail", "other_aggregate") and r["amount"] is not None
    )
    tot_vals = [
        int(r["amount"])
        for r in rows
        if r["row_kind"] == "total" and r["amount"] is not None and 0 <= int(r["amount"]) < 100_000_000_000
    ]
    if tot_vals:
        tot_max = max(tot_vals)
        if det_sum == 0 or tot_max > det_sum:
            return tot_max, True
    if det_sum > 0:
        return det_sum, True
    sub_vals = [int(r["amount"]) for r in rows if r["row_kind"] == "page_subtotal" and r["amount"] is not None]
    if sub_vals:
        return sum(sub_vals), True
    return 0, True


_EXP13_ONLY_KWS: Tuple[str, ...] = (
    "経常経費",
    "人件費",
    "光熱水費",
    "備品",
    "消耗品費",
    "事務所費",
    "政治活動費",
    "組織活動費",
    "選挙関係費",
    "その他の事業費",
    "機関紙誌の発行事業費",
    "宣伝事業費",
    "パーティー開催事業費",
    "調査研究費",
    "寄附・交付金",
    "寄附交付金",
    "その他の経費",
)


def rescue_misrouted_form13_from_income_tables(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> int:
    """Rescue misclassified その13 expense-summary pages dumped into form_03..07 (Phase A / CR-BA-04)."""
    from ..forms import (
        parse_son13_expense_summary_structured,
        reconcile_son13_with_summary2,
    )
    from .inserters import validate_form13_consistency

    rescued = 0
    f2_row = t_conn.execute(
        "SELECT total_expense, business_income_total, loan_income_total, grant_income_total, other_income_total FROM form_02_summary WHERE report_uid = ?",
        (report_uid,),
    ).fetchone()
    f2_tot_exp = _clean_val(f2_row["total_expense"]) if f2_row is not None else None

    specs: Tuple[Tuple[str, Optional[str], Optional[str]], ...] = (
        ("form_03_business_income", "business_income_total", None),
        ("form_04_loans", "loan_income_total", None),
        ("form_05_grant_income", "grant_income_total", "date_iso"),
        ("form_06_other_income", "other_income_total", None),
        ("form_07_donations", None, "date_iso"),
    )
    f13_cols = (
        "ordinary_expense_total", "exp_personnel", "exp_utility", "exp_supplies", "exp_office",
        "political_expense_total", "exp_org_activity", "exp_election",
        "exp_business_total", "exp_business_media", "exp_business_pr", "exp_business_party", "exp_business_other",
        "exp_research", "exp_grants", "exp_other", "expense_grand_total",
    )

    for tbl_name, f2_col, date_col_name in specs:
        date_expr = f"{date_col_name}" if date_col_name else "NULL AS date_iso"
        all_rows = t_conn.execute(
            f"SELECT id, file_id, job_id, page_no, row_index, confidence, raw_text, {date_expr} FROM {tbl_name} WHERE report_uid = ? ORDER BY page_no, row_index, id",
            (report_uid,),
        ).fetchall()
        if not all_rows:
            continue
        by_page: Dict[Any, List[sqlite3.Row]] = {}
        for r in all_rows:
            by_page.setdefault(r["page_no"], []).append(r)

        old_tbl_sum, _ = _compute_income_form_total(t_conn, tbl_name, report_uid)
        deleted_any_on_tbl = False

        for page_no, page_rows in by_page.items():
            raw_joined = "\n".join(str(r["raw_text"] or "") for r in page_rows if r["raw_text"])
            if not raw_joined.strip():
                continue
            comp_page = re.sub(r"[\s\|｜・･（）()]+", "", unicodedata.normalize("NFKC", raw_joined))
            if any(bad in comp_page for bad in ("収入総額", "前年からの繰越額", "党費又は会費")):
                continue
            exp_hits = sum(1 for kw in _EXP13_ONLY_KWS if kw in comp_page)
            # Also catch minor OCR garbling like '(2)選挙関係費' -> '謎挙関係費', '(5)寄附交付金' -> '寄附交付金'
            if "挙関係費" in comp_page and "選挙関係費" not in comp_page:
                exp_hits += 1
            if exp_hits < 3:
                continue
            dated_rows = sum(
                1
                for r in page_rows
                if r["date_iso"] or (r["raw_text"] and _DATE_CELL_RE.search(str(r["raw_text"])))
            )
            if dated_rows >= 2:
                continue

            # Reconstruct grid and parse as その13
            grid13: List[List[Tuple[str, float]]] = []
            for r in page_rows:
                rt = str(r["raw_text"] or "").strip()
                if not rt:
                    continue
                conf_r = float(r["confidence"]) if r["confidence"] is not None else 0.9
                cells = [(p.strip(), conf_r) for p in rt.split(" | ") if p.strip()]
                if cells:
                    grid13.append(cells)

            if grid13:
                f13_cur = t_conn.execute(
                    "SELECT ordinary_expense_total, political_expense_total FROM form_13_expense_summary WHERE report_uid = ?",
                    (report_uid,),
                ).fetchone()
                f13_empty = (
                    f13_cur is None
                    or (int(_clean_val(f13_cur["ordinary_expense_total"]) or 0) + int(_clean_val(f13_cur["political_expense_total"]) or 0) == 0)
                )
                if f13_empty:
                    s13 = parse_son13_expense_summary_structured(grid13, fallback_text=raw_joined)
                    reconcile_son13_with_summary2(s13, f2_tot_exp, s13.get("_cands"))
                    has_s13_val = any(
                        s13.get(k) is not None
                        for k in ("ordinary_expense_total", "political_expense_total", "expense_grand_total")
                    )
                    if has_s13_val:
                        flags13 = validate_form13_consistency(s13)
                        flags13.append(f"AUTO_RESCUED_FROM_{tbl_name}_P{page_no}")
                        flags13_json = json.dumps(flags13, ensure_ascii=False)
                        if f13_cur is None:
                            first_r = page_rows[0]
                            col_list = ["report_uid", "file_id", "job_id", "page_no", "row_index", "confidence", "confidence_flags", "raw_text", "extracted_at"] + list(f13_cols)
                            placeholders = ", ".join("?" for _ in col_list)
                            vals13 = [
                                report_uid,
                                first_r["file_id"],
                                first_r["job_id"],
                                page_no,
                                0,
                                s13.get("confidence"),
                                flags13_json,
                                raw_joined,
                                _utc_now(),
                            ] + [s13.get(c) for c in f13_cols]
                            t_conn.execute(
                                f"INSERT INTO form_13_expense_summary ({', '.join(col_list)}) VALUES ({placeholders})",
                                vals13,
                            )
                        else:
                            set_sql13 = ", ".join(f"{c} = ?" for c in f13_cols) + ", confidence_flags = ?, raw_text = ?"
                            vals13_u = [s13.get(c) for c in f13_cols] + [flags13_json, raw_joined, report_uid]
                            t_conn.execute(
                                f"UPDATE form_13_expense_summary SET {set_sql13} WHERE report_uid = ?",
                                vals13_u,
                            )

            t_conn.execute(
                f"DELETE FROM {tbl_name} WHERE report_uid = ? AND page_no = ?",
                (report_uid, page_no),
            )
            deleted_any_on_tbl = True
            rescued += 1

        if deleted_any_on_tbl and f2_col is not None and f2_row is not None:
            cur_f2_val = _clean_val(f2_row[f2_col])
            new_tbl_sum, new_has = _compute_income_form_total(t_conn, tbl_name, report_uid)
            if cur_f2_val is not None and old_tbl_sum > 0 and int(cur_f2_val) == int(old_tbl_sum):
                t_conn.execute(
                    f"UPDATE form_02_summary SET {f2_col} = ? WHERE report_uid = ?",
                    (new_tbl_sum if new_has else 0, report_uid),
                )
    return rescued


def repair_income_detail_forms_from_raw(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> int:
    """Recover misclassified total rows, misrouted その13 pages, and under/over-extracted detail rows from raw_text."""
    from ..forms import (
        extract_row_amount_candidates,
        join_split_amount_cells,
        parse_form_detail_grid,
    )

    repaired = rescue_misrouted_form13_from_income_tables(t_conn, report_uid)
    f2_inc_row = t_conn.execute(
        "SELECT income_current_year FROM form_02_summary WHERE report_uid = ?",
        (report_uid,),
    ).fetchone()
    cur_inc_val = _clean_val(f2_inc_row["income_current_year"]) if f2_inc_row is not None else None
    specs = (
        (3, "form_03_business_income", "business_type"),
        (4, "form_04_loans", "lender_name_raw"),
        (5, "form_05_grant_income", "grantor_name_raw"),
        (6, "form_06_other_income", "summary_text"),
    )
    for form_no, tbl_name, name_col in specs:
        date_sel = "date_str" if form_no == 5 else "NULL AS date_str"
        rows = t_conn.execute(
            f"SELECT id, row_kind, {name_col} AS nm, amount, {date_sel}, raw_text FROM {tbl_name} WHERE report_uid = ? ORDER BY page_no, row_index, id",
            (report_uid,),
        ).fetchall()
        for r in rows:
            rid = int(r["id"])
            rk = str(r["row_kind"] or "detail")
            nm_comp = re.sub(r"[\s\|｜\(\)（）\[\]]+", "", unicodedata.normalize("NFKC", str(r["nm"] or "")))
            raw_t = str(r["raw_text"] or "").strip()

            # 1) Remove leaked column/section header rows (e.g. '号番行 | 借 入 先 | ...', '(5)本部又は支部から供与された交付')
            if nm_comp in ("号番行", "行番号", "項目", "事業の種類", "借入先", "摘要") or (
                re.match(r"^(?:[3-6]|\([3-6]\))", unicodedata.normalize("NFKC", str(r["nm"] or "")).strip())
                and any(kw in nm_comp for kw in ("機関紙誌", "借入金", "本部又は支部", "その他の収入"))
            ):
                t_conn.execute(f"DELETE FROM {tbl_name} WHERE id = ?", (rid,))
                repaired += 1
                continue

            if not raw_t:
                continue

            # 2) Reclassify leaked 合計/小計 rows stored as detail, and re-parse truncated total amount
            first_tok = re.sub(r"[\s\|｜\(\)（）\[\]]+", "", unicodedata.normalize("NFKC", raw_t.split(" | ")[0]))
            if rk == "detail" and (
                nm_comp in ("合計", "総計", "計", "合")
                or first_tok in ("合計", "総計", "合")
            ):
                cells = [p.strip() for p in raw_t.split(" | ") if p.strip()]
                new_tot = join_split_amount_cells(cells[1:], allow_zero=True) if len(cells) > 1 else r["amount"]
                if new_tot is None and len(cells) > 1:
                    c_tot = extract_row_amount_candidates(cells[1:], allow_zero=True, include_summary_trims=False)
                    new_tot = c_tot[0] if c_tot else r["amount"]
                t_conn.execute(
                    f"UPDATE {tbl_name} SET row_kind = 'total', amount = ? WHERE id = ?",
                    (new_tot if new_tot is not None else r["amount"], rid),
                )
                repaired += 1
                continue

            if rk == "detail" and (
                nm_comp in ("この頁の小計", "この頁計", "この計", "小計")
                or first_tok in ("この頁の小計", "この頁計", "この計", "小計")
            ):
                t_conn.execute(f"UPDATE {tbl_name} SET row_kind = 'page_subtotal' WHERE id = ?", (rid,))
                repaired += 1
                continue

            # 2b) Separate split-box amount+date concatenation on form_05_grant_income & western YYYY/MM/DD leading '20'
            if form_no == 5 and rk == "detail" and "|" in raw_t:
                rec_s = _extract_split_amount_date_from_raw(
                    raw_t,
                    _clean_val(r["amount"]),
                    None,
                    None,
                    existing_date_str=r["date_str"],
                )
                if rec_s is not None:
                    true_amt_s, rec_dstr_s, rec_diso_s, _old_lbl_s = rec_s
                    t_conn.execute(
                        f"UPDATE {tbl_name} SET amount = ?, date_str = COALESCE(date_str, ?), date_iso = COALESCE(date_iso, ?) WHERE id = ?",
                        (true_amt_s, rec_dstr_s, rec_diso_s, rid),
                    )
                    repaired += 1
                    continue
            if rk == "detail" and "|" in raw_t:
                rec_w = _extract_western_date_split_from_raw(
                    raw_t,
                    _clean_val(r["amount"]),
                    existing_date_str=r["date_str"],
                )
                if rec_w is not None:
                    true_amt_w, rec_dstr_w, rec_diso_w = rec_w
                    if form_no == 5:
                        t_conn.execute(
                            f"UPDATE {tbl_name} SET amount = ?, date_str = ?, date_iso = COALESCE(?, date_iso) WHERE id = ?",
                            (true_amt_w, rec_dstr_w, rec_diso_w, rid),
                        )
                    else:
                        t_conn.execute(
                            f"UPDATE {tbl_name} SET amount = ? WHERE id = ?",
                            (true_amt_w, rid),
                        )
                    repaired += 1
                    continue

            # 2c) Clear blank/strikethrough box noise rows inflating detail totals (>= 100M with zero meaningful name)
            cur_r_amt_chk = _clean_val(r["amount"])
            norm_rt_chk = unicodedata.normalize("NFKC", raw_t)
            if (
                rk in ("detail", "other_aggregate")
                and cur_r_amt_chk is not None
                and cur_r_amt_chk >= 100_000_000
                and re.search(r"\b(?:19[89]|10\.00|20\.00)\b|\$1|一一", norm_rt_chk)
            ):
                nm_meaningful = re.sub(
                    r"(?:\([3-6]\)|[0-9一二三四五六七八九十―\-ー\s\|｜\.・,、。]|その他の収入|事業の種類|借入先|交付者|摘要|備考|小計|合計)+",
                    "",
                    unicodedata.normalize("NFKC", str(r["nm"] or "")),
                )
                if not nm_meaningful:
                    t_conn.execute(
                        f"UPDATE {tbl_name} SET amount = NULL WHERE id = ?",
                        (rid,),
                    )
                    repaired += 1
                    continue

            # 3) Recover NULL-amount, under-extracted (Phase A signatures), or ratio-inflated/noisy detail rows via deterministic parser
            norm_rt_row = unicodedata.normalize("NFKC", raw_t)
            cur_r_amt = _clean_val(r["amount"])
            is_underextracted_nonnull = (
                rk in ("detail", "other_aggregate", "total")
                and cur_r_amt is not None
                and (
                    bool(re.search(r"\d{1,3}\s*,\s*(?:\d{3}\s*,\s*)*0{4,5}(?!\d)", norm_rt_row))
                    or bool(re.search(r"\|\s*\d{3}\s*\|\s*0\s+0(?:\s*\||$)", norm_rt_row))
                    or (
                        cur_r_amt == 0
                        and bool(re.match(r"^[01289]\s*\|\s*\d\s*\|\s*[01]\s*\|\s*0\s*\|", norm_rt_row))
                    )
                    or bool(re.search(r"(?:自力|白力|白カ|白万|百百|Bor)\s*\d", norm_rt_row))
                )
            )
            is_corrupted_nonnull = (
                rk in ("detail", "other_aggregate", "total")
                and cur_r_amt is not None
                and (
                    cur_r_amt == 100_100_100
                    or (cur_inc_val is not None and cur_inc_val > 0 and cur_r_amt > cur_inc_val and cur_r_amt >= 1_000_000)
                    or bool(re.search(r"(\d{3}),\s*\1,\s*\d{2,3}|\b(?:0|1|10),\s*00\b|\b10\.00\b", norm_rt_row))
                )
            )
            if rk in ("detail", "other_aggregate") and cur_r_amt is None:
                if (
                    (not nm_comp and raw_t.count(" | ") < 1)
                    or re.fullmatch(r"\(\d+\)[^0-9]*", nm_comp)
                    or nm_comp in ("該当なし", "該当無し")
                ):
                    continue
                grid = [[(p.strip(), 0.9) for p in raw_t.split(" | ") if p.strip()]]
                parsed, _ = parse_form_detail_grid(form_no, grid)
                cand_val: Optional[int] = None
                if parsed and parsed[0].get("amount_candidates"):
                    cand_val = int(parsed[0]["amount_candidates"][0])
                elif len(grid[0]) >= 2:
                    c_row = extract_row_amount_candidates([c[0] for c in grid[0][1:]], allow_zero=(rk == "other_aggregate"), include_summary_trims=False)
                    if c_row:
                        cand_val = int(c_row[0])
                if cand_val is not None and 0 < cand_val < 10_000_000_000:
                    t_conn.execute(f"UPDATE {tbl_name} SET amount = ? WHERE id = ?", (cand_val, rid))
                    repaired += 1
            elif is_underextracted_nonnull and cur_r_amt is not None and not is_corrupted_nonnull:
                grid_u = [[(p.strip(), 0.9) for p in raw_t.split(" | ") if p.strip()]]
                parsed_u, _ = parse_form_detail_grid(form_no, grid_u)
                cand_u: Optional[int] = None
                if parsed_u and parsed_u[0].get("amount_candidates"):
                    cand_u = int(parsed_u[0]["amount_candidates"][0])
                elif len(grid_u[0]) >= 2:
                    c_row_u = extract_row_amount_candidates(
                        [c[0] for c in grid_u[0][1:]],
                        allow_zero=(rk == "other_aggregate"),
                        include_summary_trims=False,
                    )
                    if c_row_u:
                        cand_u = int(c_row_u[0])
                has_trailing_4plus_zero = bool(re.search(r"\d{1,3}\s*,\s*(?:\d{3}\s*,\s*)*0{4,5}(?!\d)", norm_rt_row))
                is_exact_10x_over = bool(
                    has_trailing_4plus_zero and cand_u is not None and cand_u > 0 and cur_r_amt == cand_u * 10
                )
                if (
                    cand_u is not None
                    and (cand_u > cur_r_amt or is_exact_10x_over)
                    and cand_u < 10_000_000_000
                    and (cur_inc_val is None or cur_inc_val <= 0 or cand_u <= cur_inc_val)
                ):
                    t_conn.execute(f"UPDATE {tbl_name} SET amount = ? WHERE id = ?", (cand_u, rid))
                    repaired += 1
            elif is_corrupted_nonnull and cur_r_amt is not None:
                cells_raw = [p.strip() for p in norm_rt_row.split(" | ") if p.strip()]
                if cur_r_amt == 100_100_100 and re.search(r"100\s*\|\s*100\s*\|\s*100", norm_rt_row):
                    t_conn.execute(f"UPDATE {tbl_name} SET amount = NULL WHERE id = ?", (rid,))
                    repaired += 1
                    continue
                if form_no == 6 and len(cells_raw) >= 2 and re.fullmatch(r"(1[0-2]|0?[1-9])/(3[01]|[12]\d|0?[1-9])", cells_raw[-1]):
                    cells_raw = cells_raw[:-1]
                tail_cells = cells_raw[1:] if len(cells_raw) >= 2 else cells_raw
                j_clean = join_split_amount_cells(tail_cells, allow_zero=(rk == "other_aggregate"))
                c_all = extract_row_amount_candidates(tail_cells, allow_zero=(rk == "other_aggregate"), include_summary_trims=False)
                # Prefer candidates strictly smaller than cur_r_amt (and <= cur_inc_val when positive)
                if j_clean is not None and j_clean < cur_r_amt and (cur_inc_val is None or cur_inc_val <= 0 or j_clean <= cur_inc_val):
                    best_v: Optional[int] = int(j_clean)
                else:
                    smaller = [
                        int(v) for v in c_all
                        if 0 <= int(v) < cur_r_amt and (cur_inc_val is None or cur_inc_val <= 0 or int(v) <= cur_inc_val)
                    ]
                    best_v = smaller[0] if smaller else None
                if best_v is not None and best_v != cur_r_amt:
                    t_conn.execute(f"UPDATE {tbl_name} SET amount = ? WHERE id = ?", (best_v, rid))
                    repaired += 1
    return repaired


def validate_income_breakdown_consistency(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Backfill form_02 income category totals from forms 03/04/05/06 and verify sum == income_current_year."""
    f2_row = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    if f2_row is None:
        return []
    f2 = dict(f2_row)
    actions: List[Dict[str, Any]] = []
    cur_inc = _clean_val(f2.get("income_current_year"))
    has_any_income_detail_form = False
    updated_cols: Dict[str, int] = {}

    for col_name, tbl_name in (
        ("business_income_total", "form_03_business_income"),
        ("loan_income_total", "form_04_loans"),
        ("grant_income_total", "form_05_grant_income"),
        ("other_income_total", "form_06_other_income"),
    ):
        tbl_sum, has_rows = _compute_income_form_total(t_conn, tbl_name, report_uid)
        if has_rows:
            has_any_income_detail_form = True
        cur_val = _clean_val(f2.get(col_name))
        if cur_val is None and has_rows:
            # Never backfill corrupted OCR detail sums (e.g. 163B/400B concatenations) that exceed impossible bounds
            if tbl_sum >= 100_000_000_000:
                continue
            if cur_inc is not None and (
                (int(cur_inc) < 1_000_000_000 and tbl_sum >= 1_000_000_000)
                or (int(cur_inc) < 100_000_000 and tbl_sum >= 100_000_000)
                or (tbl_sum >= 10_000_000_000 and tbl_sum > max(int(cur_inc), 0))
            ):
                continue
            f2[col_name] = tbl_sum
            updated_cols[col_name] = tbl_sum
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": col_name,
                "old_value": None,
                "new_value": tbl_sum,
                "reason": f"synced_from_{tbl_name}",
            })
        elif cur_val is not None and cur_val != tbl_sum and has_rows and int(cur_val) >= 1_000_000_000 and 0 <= tbl_sum < 1_000_000_000:
            f2[col_name] = tbl_sum
            updated_cols[col_name] = tbl_sum
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": col_name,
                "old_value": cur_val,
                "new_value": tbl_sum,
                "reason": f"repaired_outlier_from_{tbl_name}",
            })
        elif (
            cur_val is not None
            and cur_val != tbl_sum
            and has_rows
            and cur_inc is not None
            and int(cur_inc) > 0
            and int(cur_val) > int(cur_inc)
            and 0 <= tbl_sum <= int(cur_inc)
        ):
            f2[col_name] = tbl_sum
            updated_cols[col_name] = tbl_sum
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": col_name,
                "old_value": cur_val,
                "new_value": tbl_sum,
                "reason": f"repaired_ratio_outlier_from_{tbl_name}",
            })
        elif cur_val is not None and cur_val != tbl_sum and tbl_sum > 0 and cur_inc is not None:
            other_known = (
                int(_clean_val(f2.get("dues_amount")) or 0)
                + int(_clean_val(f2.get("donation_total")) or _clean_val(f2.get("donation_subtotal")) or 0)
                + sum(
                    int(_clean_val(f2.get(c)) or 0)
                    for c in ("business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
                    if c != col_name
                )
            )
            if (other_known + tbl_sum) == int(cur_inc) or (
                cur_val == 0 and abs((other_known + tbl_sum) - int(cur_inc)) < abs(other_known - int(cur_inc))
            ):
                f2[col_name] = tbl_sum
                updated_cols[col_name] = tbl_sum
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col_name,
                    "old_value": cur_val,
                    "new_value": tbl_sum,
                    "reason": f"repaired_from_{tbl_name}",
                })

    if not has_any_income_detail_form:
        f7_has = t_conn.execute("SELECT 1 FROM form_07_donations WHERE report_uid = ? LIMIT 1", (report_uid,)).fetchone()
        if f7_has is not None:
            has_any_income_detail_form = True

    don_tot = _clean_val(f2.get("donation_total"))
    if don_tot is None:
        don_sub = _clean_val(f2.get("donation_subtotal"))
        don_anon = _clean_val(f2.get("donation_anonymous"))
        if don_sub is not None:
            don_tot = int(don_sub) + int(don_anon or 0)
        elif any(_clean_val(f2.get(k)) is not None for k in ("donation_individual", "donation_corp", "donation_political_org")):
            don_tot = (
                sum(int(_clean_val(f2.get(k)) or 0) for k in ("donation_individual", "donation_corp", "donation_political_org"))
                + int(don_anon or 0)
            )

    breakdown_vals = [
        _clean_val(f2.get("dues_amount")),
        _clean_val(f2.get("business_income_total")),
        _clean_val(f2.get("loan_income_total")),
        _clean_val(f2.get("grant_income_total")),
        _clean_val(f2.get("other_income_total")),
        don_tot,
    ]
    any_comp_known = any(v is not None for v in breakdown_vals)
    calc_income = sum(int(v or 0) for v in breakdown_vals)

    flags_json = _strip_flags_by_prefix(f2.get("confidence_flags"), ("INCOME_BREAKDOWN_MISMATCH",))
    if cur_inc is not None and calc_income != int(cur_inc):
        dues_v = _clean_val(f2.get("dues_amount"))
        prev_co = _clean_val(f2.get("carry_over_prev"))
        tot_inc_v = _clean_val(f2.get("total_income"))
        tot_exp_v = _clean_val(f2.get("total_expense"))
        next_co_v = _clean_val(f2.get("carry_over_next"))
        carryover_verified = (
            prev_co is None
            or tot_inc_v is None
            or (int(prev_co) + int(cur_inc) == int(tot_inc_v))
        )
        core5_exact = (
            tot_inc_v is not None
            and prev_co is not None
            and tot_exp_v is not None
            and next_co_v is not None
            and int(prev_co) + int(cur_inc) == int(tot_inc_v)
            and int(tot_inc_v) - int(tot_exp_v) == int(next_co_v)
        )
        if (
            dues_v is not None
            and 0 < int(dues_v) < 1000
            and int(_clean_val(f2.get("dues_member_count")) or 0) == 0
            and carryover_verified
            and (calc_income - int(dues_v)) == int(cur_inc)
        ):
            f2["dues_amount"] = 0
            updated_cols["dues_amount"] = 0
            calc_income = int(cur_inc)
            flags_json = _append_flag(flags_json, f"AUTO_REPAIRED_NOISE_DUES_ZEROED:{int(dues_v)}->0")
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_02_summary",
                "column_name": "dues_amount",
                "old_value": int(dues_v),
                "new_value": 0,
                "reason": "spurious_lt1000_dues_cleared_by_exact_income_breakdown",
            })

        # Pattern O (Drop 122): Exact core-5 identity proves income_current_year, and uniquely 1
        # column-specific raw_text candidate hits exact missing/inflated breakdown column.
        inc_bd_cols_op = (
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
        cur_bd_vals_op = {c: int(_clean_val(f2.get(c)) or 0) for c in inc_bd_cols_op}
        inc_sum_op = sum(cur_bd_vals_op.values())
        if core5_exact and int(cur_inc) > 0 and inc_sum_op != int(cur_inc) and (f2.get("raw_text") or "").strip():
            raw_o = str(f2["raw_text"])
            grid_o = [
                [(pt.strip(), 0.9) for pt in ln.strip().split(" | ") if pt.strip()]
                for ln in raw_o.splitlines()
                if ln.strip()
            ]
            parsed_o = parse_son2_summary_structured(grid_o, fallback_text=raw_o)
            cands_by_col_o = parsed_o.get("_cands_by_col") or {}
            cand_hits_o: List[Tuple[str, int, int]] = []
            for col_o in (
                "dues_amount",
                "donation_individual",
                "donation_corp",
                "donation_political_org",
                "donation_anonymous",
            ):
                old_o = cur_bd_vals_op[col_o]
                target_o = int(cur_inc) - (inc_sum_op - old_o)
                if target_o >= 0 and target_o != old_o and target_o in (cands_by_col_o.get(col_o) or []):
                    cand_hits_o.append((col_o, old_o, target_o))
            if len(cand_hits_o) == 1:
                col_o, old_o, target_o = cand_hits_o[0]
                f2[col_o] = target_o
                updated_cols[col_o] = target_o
                if col_o in ("donation_individual", "donation_corp", "donation_political_org") and int(_clean_val(f2.get("donation_anonymous")) or 0) == 0:
                    new_don_s = (
                        int(_clean_val(f2.get("donation_individual")) or 0)
                        + int(_clean_val(f2.get("donation_corp")) or 0)
                        + int(_clean_val(f2.get("donation_political_org")) or 0)
                    )
                    f2["donation_subtotal"] = new_don_s
                    f2["donation_total"] = new_don_s
                    updated_cols["donation_subtotal"] = new_don_s
                    updated_cols["donation_total"] = new_don_s
                calc_income = int(cur_inc)
                flags_json = _append_flag(flags_json, f"AUTO_REPAIRED_F2_BREAKDOWN_FROM_RAW_CAND:{col_o}:{old_o}->{target_o}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": col_o,
                    "old_value": old_o,
                    "new_value": target_o,
                    "reason": "drop122_core5_exact_and_column_raw_candidate",
                })

        # Pattern P (Drop 122): Exact core-5 identity proves income_current_year, and uniquely 1
        # small OCR border-noise cell (0 < excess < 10_000) equals exact excess with no detail evidence.
        cur_bd_vals_p = {c: int(_clean_val(f2.get(c)) or 0) for c in inc_bd_cols_op}
        inc_sum_p = sum(cur_bd_vals_p.values())
        excess_p = inc_sum_p - int(cur_inc)
        if core5_exact and 0 < excess_p < 10_000:
            match_cols_p = [c for c, v in cur_bd_vals_p.items() if v == excess_p]
            if len(match_cols_p) == 1:
                col_p = match_cols_p[0]
                has_corrob_p = False
                if col_p == "dues_amount":
                    has_corrob_p = int(_clean_val(f2.get("dues_member_count")) or 0) > 0
                elif col_p in ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous"):
                    cnt7_p = t_conn.execute(
                        "SELECT COUNT(*) FROM form_07_donations WHERE report_uid = ? AND amount > 0",
                        (report_uid,),
                    ).fetchone()[0]
                    has_corrob_p = int(cnt7_p or 0) > 0
                else:
                    tbl_map_p = {
                        "business_income_total": "form_03_business_income",
                        "loan_income_total": "form_04_loans",
                        "grant_income_total": "form_05_grant_income",
                        "other_income_total": "form_06_other_income",
                    }
                    cnt_p = t_conn.execute(
                        f"SELECT COUNT(*) FROM {tbl_map_p[col_p]} WHERE report_uid = ? AND amount > 0",
                        (report_uid,),
                    ).fetchone()[0]
                    has_corrob_p = int(cnt_p or 0) > 0
                if not has_corrob_p:
                    f2[col_p] = 0
                    updated_cols[col_p] = 0
                    if col_p in ("donation_individual", "donation_corp", "donation_political_org", "donation_anonymous"):
                        di_p = int(_clean_val(f2.get("donation_individual")) or 0)
                        dc_p = int(_clean_val(f2.get("donation_corp")) or 0)
                        dp_p = int(_clean_val(f2.get("donation_political_org")) or 0)
                        da_p = int(_clean_val(f2.get("donation_anonymous")) or 0)
                        f2["donation_subtotal"] = di_p + dc_p + dp_p
                        f2["donation_total"] = di_p + dc_p + dp_p + da_p
                        updated_cols["donation_subtotal"] = f2["donation_subtotal"]
                        updated_cols["donation_total"] = f2["donation_total"]
                    calc_income = int(cur_inc)
                    flags_json = _append_flag(flags_json, f"AUTO_REPAIRED_F2_SMALL_NOISE_BREAKDOWN:{col_p}:{excess_p}->0")
                    actions.append({
                        "report_uid": report_uid,
                        "table_name": "form_02_summary",
                        "column_name": col_p,
                        "old_value": excess_p,
                        "new_value": 0,
                        "reason": "drop122_core5_exact_small_noise_no_detail_evidence",
                    })

    if cur_inc is not None and (any_comp_known or (int(cur_inc) > 0 and has_any_income_detail_form)):
        if calc_income != int(cur_inc):
            mismatch_flag = f"INCOME_BREAKDOWN_MISMATCH:calc={calc_income},income={int(cur_inc)},diff={calc_income - int(cur_inc)}"
            flags_json = _append_flag(flags_json, mismatch_flag)
            if f2.get("job_id") is not None:
                t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(f2["job_id"]),))

    if updated_cols or flags_json != f2_row["confidence_flags"]:
        set_parts = [f"{col} = ?" for col in updated_cols] + ["confidence_flags = ?"]
        params: List[Any] = list(updated_cols.values()) + [flags_json, report_uid]
        t_conn.execute(f"UPDATE form_02_summary SET {', '.join(set_parts)} WHERE report_uid = ?", params)
    return actions


_DETAIL_DATE_STOP_RE = re.compile(
    r"^(?:R\.?\s*[5-8](?:[/\.\-\s]+\d{1,2}(?:[/\.\-\s]+\d{1,2})?)?|令和|H\.?\d{1,2}[/\.\-]|[5-8]\.\s*\d{1,2}\.\s*\d{1,2}|202\d[/\.\-]\d{1,2}[/\.\-]\d{1,2}|\d{1,2}\s*/\s*\d{1,2}|〃+)$",
    re.IGNORECASE,
)


def _recover_corrupted_detail_amount_from_raw(
    raw_text: Optional[str],
    cur_amt: int,
    eff_max: int,
) -> Optional[int]:
    """Deterministically recover true detail amount from raw_text for split-date, PARSEQ-stutter, or doubled-token outliers."""
    amt_str = str(int(cur_amt))
    if not raw_text:
        return None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))

    # 0) Comma-grouped trailing 4..5-zero inflation typo (e.g. '8,000,00000' -> 8,000,000; '4,400,00000' -> 4,400,000)
    for m_z5 in re.finditer(r"(\d{1,3}(?:\s*,\s*\d{3})*)\s*,\s*0{4,5}(?!\d)", norm_rt):
        cand_z5 = re.sub(r"[,\s]", "", m_z5.group(1)) + "000"
        if cand_z5.isdigit():
            zv = int(cand_z5)
            if 0 < zv < cur_amt and zv <= eff_max:
                return zv

    # 1) PARSEQ 3-digit comma group stutter (e.g. '953,839,839' -> 953839, '1,288,413,413' -> 1288413, '11,536,536,883' -> 11536883)
    for m_c in re.finditer(r"(\d{1,3}(?:,\s*\d{3}){2,4})", norm_rt):
        grps = [re.sub(r"\s+", "", g) for g in m_c.group(1).split(",")]
        for i in range(len(grps) - 1):
            if grps[i] == grps[i + 1] and len(grps[i]) == 3 and grps[i] != "000":
                collapsed = "".join(grps[:i] + grps[i + 1 :]).lstrip("0")
                if collapsed.isdigit():
                    cv = int(collapsed)
                    if 0 < cv < cur_amt and cv <= eff_max:
                        return cv

    # 2) Exact doubled token in cell or digits (e.g. '260745 260745' -> 260745, '260745260745' -> 260745)
    if len(amt_str) >= 8 and len(amt_str) % 2 == 0:
        half_k = len(amt_str) // 2
        if amt_str[:half_k] == amt_str[half_k:]:
            hv = int(amt_str[:half_k])
            if 0 < hv < cur_amt and hv <= eff_max:
                return hv

    # 3) Cell-split pre-date digit-box extraction (stop before explicit date / '〃', or strip trailing (era, mo, dy) / (era, mmdd) / (mo, dy) boxes)
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    if len(cells) >= 2:
        box_runs: List[List[str]] = []
        cur_run: List[str] = []
        for idx_c, cell in enumerate(cells):
            if idx_c == 0 and len(cells) >= 2 and re.search(r"[\u3040-\u9fffA-Za-z]", cells[1]) and re.fullmatch(r"\d{1,3}", cell):
                continue
            if cell in ("十億", "百万", "千円", "千", "万", "円"):
                continue
            if _DETAIL_DATE_STOP_RE.match(cell):
                if cur_run:
                    box_runs.append(cur_run)
                break
            if (
                len(cur_run) >= 2
                and re.fullmatch(r"[5678]\s+(1[0-2]|0?[1-9])\s+(3[01]|[12]\d|0?[1-9])", cell)
                and idx_c + 1 < len(cells)
                and re.search(r"[\u4e00-\u9fff]", cells[idx_c + 1])
            ):
                box_runs.append(cur_run)
                break
            c_clean = re.sub(r"[\s+$¥￥]+", "", cell)
            c_clean = re.sub(r"[\.,]+$", "", c_clean)
            if re.fullmatch(r"\d{1,3}", c_clean):
                cur_run.append(c_clean)
            else:
                if cur_run:
                    box_runs.append(cur_run)
                    cur_run = []
        if cur_run:
            box_runs.append(cur_run)

        for run in box_runs:
            if not run:
                continue
            joined_all = "".join(run).lstrip("0")
            # Case 3a: explicit stop at date / ditto cell already isolated pure amount boxes (e.g. '8 1 6 | 4 4 0. | 7. 7. 3' -> ['816', '440'])
            if len(run) >= 2 and joined_all and amt_str.startswith(joined_all):
                jv = int(joined_all)
                if 100 <= jv < cur_amt and jv <= eff_max and len(amt_str) - len(joined_all) >= 2:
                    return jv
            # Case 3b: trailing 3-cell date (era 5..8, mo 1..12, dy 1..31) or 2-cell (era 5..8, mo|mmdd) or 2-cell (mo, dy)
            for trim_k in (3, 2):
                if len(run) <= trim_k + 1:
                    continue
                tail = run[-trim_k:]
                is_dt_tail = False
                if trim_k == 3 and tail[0] in ("5", "6", "7", "8") and 1 <= int(tail[1]) <= 12 and 1 <= int(tail[2]) <= 31:
                    is_dt_tail = True
                elif trim_k == 2 and tail[0] in ("5", "6", "7", "8") and 1 <= int(tail[1]) <= 1231:
                    is_dt_tail = True
                elif trim_k == 2 and 1 <= int(tail[0]) <= 12 and 1 <= int(tail[1]) <= 31:
                    is_dt_tail = True
                if is_dt_tail:
                    pref_digits = "".join(run[:-trim_k]).lstrip("0")
                    if pref_digits and amt_str.startswith(pref_digits):
                        pv = int(pref_digits)
                        if 100 <= pv < cur_amt and pv <= eff_max:
                            return pv
    return None


def repair_and_sanitize_detail_outliers(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Repair recoverable split-date/stutter detail outliers or NULL out physically impossible amounts (> cap)."""
    f2_row = t_conn.execute("SELECT income_current_year, total_expense FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    f13_row = t_conn.execute("SELECT expense_grand_total FROM form_13_expense_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    br_row = t_conn.execute("SELECT report_group_key FROM base_reports WHERE report_uid = ?", (report_uid,)).fetchone()
    pref_code = "00"
    if br_row is not None and br_row["report_group_key"] and "|" in str(br_row["report_group_key"]):
        pref_code = str(br_row["report_group_key"]).split("|")[1]
    is_pref = (pref_code != "00")

    inc_cap = _clean_val(f2_row["income_current_year"]) if f2_row is not None else None
    exp_cap = _clean_val(f2_row["total_expense"]) if f2_row is not None else None
    if exp_cap is None and f13_row is not None:
        exp_cap = _clean_val(f13_row["expense_grand_total"])

    table_specs: Tuple[Tuple[str, bool], ...] = (
        ("form_03_business_income", True),
        ("form_04_loans", True),
        ("form_05_grant_income", True),
        ("form_06_other_income", True),
        ("form_07_donations", True),
        ("form_11_party_payments", True),
        ("form_12_party_mediation", True),
        ("form_14_ordinary_expenses", False),
        ("form_15_political_expenses", False),
        ("form_16_grants_detail", False),
    )

    actions: List[Dict[str, Any]] = []
    for tbl_name, is_inc in table_specs:
        cap = inc_cap if is_inc else exp_cap
        eff_max = int(cap) if (cap is not None and int(cap) > 0) else (100_000_000 if is_pref else 1_000_000_000)
        extra_sel = "donor_category, occupation_raw" if tbl_name == "form_07_donations" else "NULL AS donor_category, NULL AS occupation_raw"
        rows = t_conn.execute(
            f"""
            SELECT id, job_id, row_kind, amount, raw_text, confidence_flags, {extra_sel}
            FROM {tbl_name}
            WHERE report_uid = ?
              AND row_kind IN ('detail', 'other_aggregate')
              AND amount IS NOT NULL
              AND (
                  amount >= 10000000000
                  OR (? IS NOT NULL AND amount > ? AND amount >= 10000000)
                  OR (? = 1 AND (? IS NULL OR ? <= 0) AND amount >= 300000000)
                  OR (? IS NULL AND amount >= 100000000 AND raw_text LIKE '(%)%' AND raw_text NOT LIKE '%R[5-8]%' AND raw_text NOT LIKE '%202%')
                  OR (? = 'form_07_donations' AND amount >= 100000000)
                  OR (amount >= 40000000 AND (raw_text LIKE '%00000%' OR (raw_text LIKE '%|%' AND (raw_text LIKE '%.%.%' OR raw_text LIKE '%| 7.%' OR raw_text LIKE '%| 6.%'))))
              )
            """,
            (report_uid, cap, cap if cap is not None else 0, 1 if is_pref else 0, cap, cap if cap is not None else 0, cap, tbl_name),
        ).fetchall()
        for r in rows:
            cur_amt = int(r["amount"])
            is_ind_gt_limit = bool(
                tbl_name == "form_07_donations"
                and r["row_kind"] == "detail"
                and cur_amt >= 100_000_000
                and (r["donor_category"] == "個人" or bool(str(r["occupation_raw"] or "").strip()))
            )
            is_leaked_f13_hdr = bool(
                cap is None
                and cur_amt >= 100_000_000
                and tbl_name in ("form_14_ordinary_expenses", "form_15_political_expenses")
                and re.match(r"^\(\d+\)\s*(?:人件費|光熱水費|備品|事務所費|組織活動|選挙関係|機関紙誌|調査研究|寄附|その他)", unicodedata.normalize("NFKC", str(r["raw_text"] or "")).strip())
            )
            within_cap = (cur_amt <= eff_max and cur_amt < 10_000_000_000) or (cap is not None and int(cap) > 0 and cur_amt <= int(cap))
            is_recover_only = (not is_leaked_f13_hdr and not is_ind_gt_limit and within_cap)
            row_eff_max = min(eff_max, 20_000_000) if is_ind_gt_limit else eff_max
            rec_val = None if is_leaked_f13_hdr else _recover_corrupted_detail_amount_from_raw(r["raw_text"], cur_amt, row_eff_max)
            if is_ind_gt_limit and rec_val is None:
                continue
            if is_recover_only and (rec_val is None or rec_val == cur_amt):
                continue
            if rec_val is not None and rec_val != cur_amt:
                new_flags = _append_flag(r["confidence_flags"], f"AUTO_REPAIRED_DETAIL_OUTLIER:{cur_amt}->{rec_val}")
                t_conn.execute(
                    f"UPDATE {tbl_name} SET amount = ?, confidence_flags = ? WHERE id = ?",
                    (rec_val, new_flags, int(r["id"])),
                )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": tbl_name,
                    "column_name": "amount(detail_outlier_repaired)",
                    "old_value": cur_amt,
                    "new_value": rec_val,
                    "reason": "detail_outlier_recovered_from_raw",
                })
            else:
                new_flags = _append_flag(r["confidence_flags"], f"OUTLIER_DETAIL_IMPOSSIBLE_CLEARED:{cur_amt}")
                t_conn.execute(
                    f"UPDATE {tbl_name} SET amount = NULL, confidence_flags = ? WHERE id = ?",
                    (new_flags, int(r["id"])),
                )
                if r["job_id"] is not None:
                    t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(r["job_id"]),))
                actions.append({
                    "report_uid": report_uid,
                    "table_name": tbl_name,
                    "column_name": "amount(detail_outlier_cleared)",
                    "old_value": cur_amt,
                    "new_value": None,
                    "reason": "detail_outlier_exceeds_cap_unrecoverable",
                })
    return actions


def sanitize_form02_impossible_amounts(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Null out physically/accountingly impossible OCR amounts in form_02_summary and flag for review."""
    f2_row = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    f2 = dict(f2_row) if f2_row is not None else {}
    br_row = t_conn.execute("SELECT report_group_key FROM base_reports WHERE report_uid = ?", (report_uid,)).fetchone()
    pref_code: Optional[str] = None
    if br_row is not None and br_row["report_group_key"]:
        parts_gk = str(br_row["report_group_key"]).split("|")
        if len(parts_gk) >= 2:
            pref_code = parts_gk[1]
    is_pref = (pref_code is not None and pref_code != "00")
    actions: List[Dict[str, Any]] = []
    tot_exp = _clean_val(f2.get("total_expense"))
    if f2_row is not None:
        cur_inc = _clean_val(f2.get("income_current_year"))
        tot_inc_v = _clean_val(f2.get("total_income"))
        prev_co_v = _clean_val(f2.get("carry_over_prev"))
        next_co_v = _clean_val(f2.get("carry_over_next"))
        identities_valid = (
            tot_inc_v is not None
            and prev_co_v is not None
            and cur_inc is not None
            and tot_exp is not None
            and next_co_v is not None
            and int(tot_inc_v) >= 0
            and int(prev_co_v) >= 0
            and int(cur_inc) >= 0
            and int(tot_exp) >= 0
            and int(next_co_v) >= 0
            and (int(prev_co_v) + int(cur_inc) == int(tot_inc_v))
            and (int(tot_inc_v) - int(tot_exp) == int(next_co_v))
        )
        cur_inc_lt_1b = (cur_inc is not None and 0 <= int(cur_inc) < 1_000_000_000) or (is_pref and cur_inc is None)
        cur_inc_lt_500m_known = is_pref and (cur_inc is not None and 0 <= int(cur_inc) < 500_000_000)
        tot_exp_lt_1b = (tot_exp is not None and 0 <= int(tot_exp) < 1_000_000_000) or (is_pref and tot_exp is None)
        tot_exp_lt_500m_known = is_pref and (tot_exp is not None and 0 <= int(tot_exp) < 500_000_000)
        donation_cols = (
            "donation_individual",
            "donation_specified",
            "donation_corp",
            "donation_political_org",
            "donation_subtotal",
            "donation_mediated",
            "donation_anonymous",
            "donation_total",
        )
        other_income_cols = (
            "dues_amount",
            "business_income_total",
            "loan_income_total",
            "grant_income_total",
            "other_income_total",
        )
        expense_cols = (
            "ordinary_expense_total",
            "exp_personnel",
            "exp_utility",
            "exp_supplies",
            "exp_office",
            "political_expense_total",
            "exp_org_activity",
            "exp_election",
            "exp_business_total",
            "exp_business_media",
            "exp_business_pr",
            "exp_business_party",
            "exp_business_other",
            "exp_research",
            "exp_grants",
            "exp_other",
        )
        core5_cols = (
            "total_income",
            "carry_over_prev",
            "income_current_year",
            "total_expense",
            "carry_over_next",
        )
        target_cols = donation_cols + other_income_cols + expense_cols + core5_cols
        upd_cols: Dict[str, Any] = {}
        flags = f2.get("confidence_flags")
        for col in target_cols:
            val = _clean_val(f2.get(col))
            if val is None:
                continue
            iv = int(val)
            reason = None
            if col in donation_cols:
                if iv >= 10_000_000_000:
                    reason = "f02_field_ge_10B_yen"
                elif iv >= 1_000_000_000 and cur_inc_lt_1b:
                    reason = "f02_field_ge_1B_exceeds_sub1B_income"
                elif iv >= 500_000_000 and (cur_inc_lt_500m_known or (is_pref and cur_inc is None and not identities_valid)):
                    reason = "f02_pref_field_ge_500M_exceeds_income"
                elif iv >= 100_000_000 and cur_inc is not None and int(cur_inc) == 0 and (
                    (tot_inc_v is not None and int(tot_inc_v) == 0)
                    or (prev_co_v is not None and tot_inc_v is not None and int(prev_co_v) == int(tot_inc_v))
                ):
                    reason = "f02_field_ge_100M_when_verified_zero_income"
            elif col in other_income_cols:
                if iv >= 100_000_000_000:
                    reason = "f02_field_ge_100B_yen"
                elif iv >= 10_000_000_000 and (cur_inc is None or iv > int(cur_inc)):
                    reason = "f02_field_ge_10B_exceeds_income"
                elif iv >= 1_000_000_000 and cur_inc_lt_1b:
                    reason = "f02_field_ge_1B_exceeds_sub1B_income"
                elif iv >= 500_000_000 and (cur_inc_lt_500m_known or (is_pref and cur_inc is None and not identities_valid)):
                    reason = "f02_pref_field_ge_500M_exceeds_income"
                elif iv >= 100_000_000 and cur_inc is not None and int(cur_inc) == 0 and (
                    (tot_inc_v is not None and int(tot_inc_v) == 0)
                    or (prev_co_v is not None and tot_inc_v is not None and int(prev_co_v) == int(tot_inc_v))
                ):
                    reason = "f02_field_ge_100M_when_verified_zero_income"
            elif col in expense_cols:
                if iv >= 100_000_000_000:
                    reason = "f02_expense_ge_100B_yen"
                elif iv >= 10_000_000_000 and (tot_exp is None or iv > int(tot_exp)):
                    reason = "f02_expense_ge_10B_exceeds_expense"
                elif iv >= 1_000_000_000 and tot_exp_lt_1b:
                    reason = "f02_expense_ge_1B_exceeds_sub1B_expense"
                elif iv >= 500_000_000 and (tot_exp_lt_500m_known or (is_pref and tot_exp is None and not identities_valid)):
                    reason = "f02_pref_expense_ge_500M_exceeds_expense"
            elif col in core5_cols:
                if iv >= 100_000_000_000:
                    reason = "f02_core5_ge_100B_yen"
                elif is_pref and iv >= 1_000_000_000 and not identities_valid:
                    reason = "f02_pref_core5_ge_1B_unverified"
            if reason is not None:
                upd_cols[col] = None
                flags = _append_flag(flags, f"OUTLIER_F02_IMPOSSIBLE_AMOUNT_CLEARED:{col}:{iv}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_02_summary",
                    "column_name": f"{col}(outlier_cleared)",
                    "old_value": iv,
                    "new_value": None,
                    "reason": reason,
                })

        if upd_cols:
            set_sql = ", ".join(f"{c} = NULL" for c in upd_cols) + ", confidence_flags = ?"
            t_conn.execute(f"UPDATE form_02_summary SET {set_sql} WHERE report_uid = ?", (flags, report_uid))
            if f2.get("job_id") is not None:
                t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(f2["job_id"]),))

    # Sanitize form_13_expense_summary impossible outliers as well (>= 100B yen or >= 1B when f2 total_expense < 1B)
    f13_row = t_conn.execute("SELECT * FROM form_13_expense_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    if f13_row is not None:
        f13 = dict(f13_row)
        f13_upd: Dict[str, Any] = {}
        f13_flags = f13.get("confidence_flags")
        f13_tot_raw = _clean_val(f13.get("expense_grand_total"))
        f2_tot_clean = None if (f2_row is not None and "total_expense" in upd_cols) else tot_exp
        eff_tot_exp = f2_tot_clean if (f2_tot_clean is not None and int(f2_tot_clean) < 100_000_000_000) else f13_tot_raw
        eff_tot_exp_lt_1b = (eff_tot_exp is not None and 0 <= int(eff_tot_exp) < 1_000_000_000) or (is_pref and eff_tot_exp is None)
        eff_tot_exp_lt_500m = is_pref and (eff_tot_exp is None or 0 <= int(eff_tot_exp) < 500_000_000)
        f2_identities_ok = bool(f2_row is not None and identities_valid and "total_expense" not in upd_cols)
        f13_sub_cols = (
            "ordinary_expense_total", "exp_personnel", "exp_utility", "exp_supplies", "exp_office",
            "political_expense_total", "exp_org_activity", "exp_election",
            "exp_business_total", "exp_business_media", "exp_business_pr", "exp_business_party", "exp_business_other",
            "exp_research", "exp_grants", "exp_other",
        )
        for col13 in f13_sub_cols + ("expense_grand_total",):
            val13 = _clean_val(f13.get(col13))
            if val13 is None:
                continue
            iv13 = int(val13)
            r13 = None
            if iv13 >= 100_000_000_000:
                r13 = "f13_ge_100B_yen"
            elif col13 in f13_sub_cols and iv13 >= 10_000_000_000 and (eff_tot_exp is None or iv13 > int(eff_tot_exp)):
                r13 = "f13_sub_ge_10B_exceeds_expense"
            elif col13 in f13_sub_cols and eff_tot_exp_lt_1b and iv13 >= 1_000_000_000:
                r13 = "f13_sub_ge_1B_exceeds_sub1B_expense"
            elif col13 in f13_sub_cols and eff_tot_exp_lt_500m and iv13 >= 500_000_000:
                r13 = "f13_pref_sub_ge_500M_exceeds_expense"
            elif col13 == "expense_grand_total" and ((tot_exp is not None and 0 <= int(tot_exp) < 1_000_000_000) or (is_pref and tot_exp is None)) and iv13 >= 1_000_000_000:
                r13 = "f13_grand_ge_1B_exceeds_sub1B_f2_expense"
            elif col13 == "expense_grand_total" and f2_tot_clean is not None and iv13 >= 10_000_000:
                f13_bd = int(_clean_val(f13.get("ordinary_expense_total")) or 0) + int(_clean_val(f13.get("political_expense_total")) or 0)
                if iv13 != f13_bd and iv13 >= max(5 * max(int(f2_tot_clean), 1), 5 * max(f13_bd, 1)):
                    r13 = "f13_grand_ge_10M_5x_inflated_vs_f2_and_bd"
            elif is_pref and iv13 >= 1_000_000_000 and not f2_identities_ok:
                r13 = "f13_pref_ge_1B_unverified"
            if r13 is not None:
                f13_upd[col13] = None
                f13_flags = _append_flag(f13_flags, f"OUTLIER_F13_IMPOSSIBLE_AMOUNT_CLEARED:{col13}:{iv13}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_13_expense_summary",
                    "column_name": f"{col13}(outlier_cleared)",
                    "old_value": iv13,
                    "new_value": None,
                    "reason": r13,
                })
        # Clear duplicated half-column leak when ordinary_expense_total == political_expense_total >= 10M > total_expense
        o13_dup = _clean_val(f13.get("ordinary_expense_total"))
        p13_dup = _clean_val(f13.get("political_expense_total"))
        if (
            "ordinary_expense_total" not in f13_upd
            and "political_expense_total" not in f13_upd
            and o13_dup is not None
            and p13_dup is not None
            and int(o13_dup) == int(p13_dup) >= 10_000_000
            and eff_tot_exp is not None
            and (int(o13_dup) + int(p13_dup)) > 2 * max(int(eff_tot_exp), 1)
        ):
            for col13_dup in ("ordinary_expense_total", "political_expense_total"):
                iv_dup = int(f13[col13_dup])
                f13_upd[col13_dup] = None
                f13_flags = _append_flag(f13_flags, f"OUTLIER_F13_DUPLICATED_HALF_CLEARED:{col13_dup}:{iv_dup}")
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_13_expense_summary",
                    "column_name": f"{col13_dup}(outlier_cleared)",
                    "old_value": iv_dup,
                    "new_value": None,
                    "reason": "f13_ord_eq_pol_duplicated_exceeds_expense",
                })
        if f13_upd:
            set_sql13 = ", ".join(f"{c} = NULL" for c in f13_upd) + ", confidence_flags = ?"
            t_conn.execute(f"UPDATE form_13_expense_summary SET {set_sql13} WHERE report_uid = ?", (f13_flags, report_uid))
    return actions
