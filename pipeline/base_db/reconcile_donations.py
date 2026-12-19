# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.reconcile_donations` split from `pipeline/base_db.py` (Drop 99)."""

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

from .metadata import (
    _clean_val,
    _parse_era_to_iso,
)

_FORM07_VALID_CATS = ("個人", "法人その他の団体", "政治団体")


def _normalize_form07_donor_category(raw: Optional[str]) -> Optional[str]:
    """Normalize form_07/11/12 donor or payer category strictly to one of the 3 statutory categories or None."""
    if raw is None:
        return None
    s = unicodedata.normalize("NFKC", str(raw)).strip()
    if not s or "|" in s or len(s) > 25:
        return None
    sc = re.sub(r"\s+", "", s)
    sc = re.sub(r"^(?:\d+[.．、\)]?|\([ア-ウa-cA-C1-3]\))", "", sc)
    if sc.endswith("からの寄附"):
        sc = sc[: -len("からの寄附")]
    if sc == "個人":
        return "個人"
    if sc in ("法人その他の団体", "法人・その他の団体", "法人", "法人等"):
        return "法人その他の団体"
    if sc == "政治団体":
        return "政治団体"
    return None


def _is_party_header_leaked_name(raw_name: Optional[str]) -> bool:
    """Return True if a form_11/form_12 payer/mediator name is a leaked section header."""
    if not raw_name:
        return False
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(raw_name)))
    return any(k in s for k in ("パーティーの対", "政治資金パーティーの", "対価に係る収入", "行番号", "支払者の氏名"))


def _resolve_statutory_category_from_row(
    raw_candidates: Sequence[Optional[str]],
    row_kind: Optional[str],
    eid: Optional[str],
) -> Tuple[Optional[str], bool]:
    """Return (normalized_category, is_nonstatutory_garbage).

    If any raw candidate is non-empty and none normalize to the 3 statutory categories,
    marks is_nonstatutory_garbage=True so leaked expenditure rows are neutralized.
    """
    has_nonempty_raw = False
    for raw_c in raw_candidates:
        if raw_c is None:
            continue
        s = str(raw_c).strip()
        if not s:
            continue
        has_nonempty_raw = True
        norm = _normalize_form07_donor_category(s)
        if norm is not None:
            return norm, False
    if has_nonempty_raw:
        return None, True
    if row_kind == "detail" and eid:
        eid_s = str(eid).strip()
        if eid_s.startswith("D"):
            return "政治団体", False
        if eid_s.startswith(("P", "M")):
            return "個人", False
        if eid_s.startswith("U") or eid_s.isdigit():
            return "法人その他の団体", False
    return None, False


def _is_form07_impossible_amount(
    donor_category: Optional[str],
    row_kind: Optional[str],
    amount: Optional[int],
) -> Optional[str]:
    """Return a reason code when a form_07 row amount is physically/legally impossible (OCR date/box concat)."""
    if amount is None or row_kind not in ("detail", "other_aggregate"):
        return None
    v = int(amount)
    if v >= 1_000_000_000:
        return "single_row_ge_1B_yen"
    if donor_category == "個人" and row_kind == "detail" and v > 20_000_000:
        return "individual_detail_gt_20M_limit"
    return None


def _append_flag(flags_json: Optional[str], flag_name: str) -> str:
    try:
        arr = json.loads(flags_json) if flags_json else []
        if not isinstance(arr, list):
            arr = [str(arr)]
    except Exception:
        arr = []
    if flag_name not in arr:
        arr.append(flag_name)
    return json.dumps(arr, ensure_ascii=False)


def _strip_flags_by_prefix(flags_json: Optional[str], prefixes: Sequence[str]) -> Optional[str]:
    try:
        arr = json.loads(flags_json) if flags_json else []
        if not isinstance(arr, list):
            arr = [str(arr)]
    except Exception:
        arr = []
    kept = [str(x) for x in arr if not any(str(x).startswith(p) for p in prefixes)]
    return json.dumps(kept, ensure_ascii=False) if kept else None


def _detail_row_candidates_from_raw(row: sqlite3.Row, max_val: Optional[int] = None) -> List[int]:
    """Re-derive ordered unique candidate amounts for cross-form subset-sum reconciliation."""
    cands: List[int] = []
    cur_amt = row["amount"]
    if cur_amt is not None and (max_val is None or int(cur_amt) <= max_val):
        cands.append(int(cur_amt))
    raw_t = row["raw_text"] or ""
    rk = row["row_kind"] or "detail"
    parts = [p.strip() for p in str(raw_t).split(" | ") if p.strip()]

    amt_slice: List[str] = []
    if rk == "other_aggregate":
        seen_kw = False
        for p in parts:
            pc = re.sub(r"\s+", "", unicodedata.normalize("NFKC", p))
            if not seen_kw:
                if any(k in pc for k in ("寄附", "支出", "その他", "の他", "未満")):
                    seen_kw = True
                continue
            if any(nf in pc for nf in ("(注", "（注", "1万円", "5万円", "10万円", "記載", "最後の頁")):
                break
            amt_slice.append(p)
    else:
        for p in parts:
            md = _DATE_CELL_RE.search(p)
            if md:
                prefix = p[: md.start()].strip()
                rem_len = len(re.sub(r"\s+", "", prefix + p[md.end() :]))
                if rem_len <= 12 or not any(_DATE_CELL_RE.search(q) and q != p for q in parts):
                    if prefix and re.search(r"\d", prefix):
                        amt_slice.append(prefix)
                    break
            amt_slice.append(p)
        if len(amt_slice) >= 2:
            # Skip leading index/label tokens when no date split trimmed the head
            while len(amt_slice) >= 2 and (re.fullmatch(r"\d{1,3}\.?", amt_slice[0]) or not re.search(r"[\d]", amt_slice[0])):
                amt_slice = amt_slice[1:]

    if amt_slice:
        for trim_mode in (False, True):
            for cv in extract_row_amount_candidates(amt_slice, allow_zero=(rk == "other_aggregate"), include_summary_trims=trim_mode):
                if (max_val is None or cv <= max_val) and cv not in cands:
                    cands.append(cv)
        if rk == "other_aggregate":
            amt_raw = " ".join(amt_slice).strip()
            if not re.search(r"[,，円千百万]", amt_raw):
                if 0 not in cands:
                    cands.append(0)
    if not cands and cur_amt is not None:
        cands.append(int(cur_amt))
    return cands


def _dedup_superseded_duplicate_pages(
    t_conn: sqlite3.Connection,
    table_name: str,
    report_uid: int,
    target_total: Optional[int],
) -> bool:
    """Suppress an earlier duplicate page (re-submitted corrected sheet) when removing it matches target_total."""
    if target_total is None or target_total <= 0:
        return False
    rows = t_conn.execute(
        f"SELECT id, page_no, row_kind, date_str, amount, confidence_flags FROM {table_name} "
        "WHERE report_uid = ? AND row_kind IN ('detail', 'other_aggregate') ORDER BY page_no, row_index, id",
        (report_uid,),
    ).fetchall()
    if not rows:
        return False
    total_cur = sum(int(r["amount"] or 0) for r in rows)
    if total_cur <= target_total:
        return False

    by_page: Dict[int, List[sqlite3.Row]] = {}
    for r in rows:
        by_page.setdefault(int(r["page_no"]), []).append(r)
    pages = sorted(by_page.keys())
    if len(pages) < 2:
        return False

    def _sig(rlist: List[sqlite3.Row]) -> Tuple[Tuple[str, str, int], ...]:
        return tuple((str(x["row_kind"]), str(x["date_str"] or ""), int(x["amount"] or 0)) for x in rlist)

    superseded_pages: List[int] = []
    removed_sum = 0
    for idx_e, p_early in enumerate(pages):
        r_early = by_page[p_early]
        if len(r_early) < 2:
            continue
        p_sum = sum(int(x["amount"] or 0) for x in r_early)
        if p_sum <= 0:
            continue
        sig_e = _sig(r_early)
        if any(_sig(by_page[p_late]) == sig_e for p_late in pages[idx_e + 1 :]):
            superseded_pages.append(p_early)
            removed_sum += p_sum
            if total_cur - removed_sum == target_total:
                break

    if not superseded_pages or total_cur - removed_sum != target_total:
        return False

    for p_dup in superseded_pages:
        for r in by_page[p_dup]:
            new_flags = _append_flag(r["confidence_flags"], "SUPERSEDED_DUPLICATE_PAGE")
            t_conn.execute(
                f"UPDATE {table_name} SET row_kind = 'total', confidence_flags = ? WHERE id = ?",
                (new_flags, int(r["id"])),
            )
    return True


_DONATION_FLAG_PREFIXES = (
    "DONATION_SUBTOTAL_MISMATCH",
    "DONATION_TOTAL_MISMATCH",
    "DONATION_SPECIFIED_EXCEEDS_IND",
    "CROSS_FORM_DONATION_MISMATCH",
    "CROSS_FORM_DONATION_IND_MISMATCH",
    "CROSS_FORM_DONATION_CORP_MISMATCH",
    "CROSS_FORM_DONATION_POL_MISMATCH",
    "SUMMARY_INCOME_MISMATCH",
    "SUMMARY_CARRYOVER_MISMATCH",
)


def _replace_prefixed_flags(
    flags_json: Optional[str],
    replace_prefixes: Tuple[str, ...],
    new_flags: Sequence[str],
) -> Optional[str]:
    """Replace flags matching replace_prefixes with new_flags while preserving unrelated audit flags."""
    try:
        arr = json.loads(flags_json) if flags_json else []
        if not isinstance(arr, list):
            arr = [str(arr)]
    except Exception:
        arr = []
    kept = [
        f for f in arr
        if not any(str(f).startswith(p) for p in replace_prefixes)
    ]
    for nf in new_flags:
        if nf not in kept:
            kept.append(nf)
    return json.dumps(kept, ensure_ascii=False) if kept else None


def _load_s7_totals_by_category(t_conn: sqlite3.Connection, report_uid: int) -> Dict[str, Dict[str, int]]:
    """Aggregate active form_07_donations amounts (detail / other_aggregate / total) by donor_category."""
    res: Dict[str, Dict[str, int]] = {
        cat: {"detail": 0, "other": 0, "total": 0}
        for cat in _FORM07_VALID_CATS
    }
    rows = t_conn.execute(
        """
        SELECT donor_category, row_kind, COALESCE(SUM(COALESCE(amount, 0)), 0) AS s
        FROM form_07_donations
        WHERE report_uid = ?
          AND row_kind IN ('detail', 'other_aggregate')
          AND donor_category IN ('個人', '法人その他の団体', '政治団体')
        GROUP BY donor_category, row_kind
        """,
        (report_uid,),
    ).fetchall()
    for r in rows:
        cat = r["donor_category"]
        amt = int(r["s"] or 0)
        if r["row_kind"] == "detail":
            res[cat]["detail"] += amt
        else:
            res[cat]["other"] += amt
        res[cat]["total"] = res[cat]["detail"] + res[cat]["other"]
    return res


def evaluate_donation_5checks(f2: Dict[str, Any], s7_by_cat: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    """Evaluate the 5 donation consistency checks across その2 (form_02_summary) and その7 (form_07_donations)."""
    di = _clean_val(f2.get("donation_individual"))
    dc = _clean_val(f2.get("donation_corp"))
    dp = _clean_val(f2.get("donation_political_org"))
    ds = _clean_val(f2.get("donation_subtotal"))
    da = _clean_val(f2.get("donation_anonymous"))
    dt = _clean_val(f2.get("donation_total"))

    di0 = int(di) if di is not None else 0
    dc0 = int(dc) if dc is not None else 0
    dp0 = int(dp) if dp is not None else 0
    ds0 = int(ds) if ds is not None else 0
    da0 = int(da) if da is not None else 0
    dt0 = int(dt) if dt is not None else 0

    s7_ind = int(s7_by_cat.get("個人", {}).get("total", 0))
    s7_corp = int(s7_by_cat.get("法人その他の団体", {}).get("total", 0))
    s7_pol = int(s7_by_cat.get("政治団体", {}).get("total", 0))
    s7_all = s7_ind + s7_corp + s7_pol

    all_c1_none = all(v is None for v in (di, dc, dp, ds))
    all_c2_none = all(v is None for v in (ds, da, dt))

    diff1 = 0 if all_c1_none else (di0 + dc0 + dp0) - ds0
    diff2 = 0 if all_c2_none else (ds0 + da0) - dt0
    diff3 = di0 - s7_ind
    diff4 = dc0 - s7_corp
    diff5 = dp0 - s7_pol

    ok1 = diff1 == 0
    ok2 = diff2 == 0
    ok3 = diff3 == 0
    ok4 = diff4 == 0
    ok5 = diff5 == 0
    all_ok = ok1 and ok2 and ok3 and ok4 and ok5
    max_abs_diff = max(abs(diff1), abs(diff2), abs(diff3), abs(diff4), abs(diff5))

    if all_ok:
        triage_class = "OK"
    elif (s7_all > 0 and (s7_all == ds0 or s7_all == dt0)) or (s7_all == 0 and ds0 == 0 and dt0 == 0):
        triage_class = "T1_s2_only_noise_fixable"
    elif (ds is None or dt is None) and (di0 + dc0 + dp0 == s7_all):
        triage_class = "T2_s2_null_subtotal_or_total"
    elif ok1 and ok2:
        triage_class = "T3_s2_internal_ok_s7_diff"
    else:
        triage_class = "T4_both_s2_and_s7_ng"

    return {
        "ok1": ok1,
        "ok2": ok2,
        "ok3": ok3,
        "ok4": ok4,
        "ok5": ok5,
        "all_ok": all_ok,
        "diff1": diff1,
        "diff2": diff2,
        "diff3": diff3,
        "diff4": diff4,
        "diff5": diff5,
        "max_abs_diff": max_abs_diff,
        "triage_class": triage_class,
        "di0": di0,
        "dc0": dc0,
        "dp0": dp0,
        "ds0": ds0,
        "da0": da0,
        "dt0": dt0,
        "s7_ind": s7_ind,
        "s7_corp": s7_corp,
        "s7_pol": s7_pol,
        "s7_all": s7_all,
    }


def sanitize_form07_impossible_amounts(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Null out physically/legally impossible OCR amounts in form_07_donations and flag for review."""
    rows = t_conn.execute(
        """
        SELECT id, job_id, donor_category, row_kind, amount, confidence_flags
        FROM form_07_donations
        WHERE report_uid = ?
          AND row_kind IN ('detail', 'other_aggregate')
          AND amount IS NOT NULL
          AND (amount >= 1000000000 OR (donor_category = '個人' AND row_kind = 'detail' AND amount > 20000000))
        """,
        (report_uid,),
    ).fetchall()
    actions: List[Dict[str, Any]] = []
    for r in rows:
        old_amt = int(r["amount"])
        reason = _is_form07_impossible_amount(r["donor_category"], r["row_kind"], old_amt) or "impossible_amount"
        new_flags = _append_flag(r["confidence_flags"], f"OUTLIER_IMPOSSIBLE_AMOUNT_CLEARED:{old_amt}")
        t_conn.execute(
            "UPDATE form_07_donations SET amount = NULL, confidence_flags = ? WHERE id = ?",
            (new_flags, int(r["id"])),
        )
        if r["job_id"] is not None:
            t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(r["job_id"]),))
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_07_donations",
            "column_name": "amount(outlier_cleared)",
            "old_value": old_amt,
            "new_value": None,
            "reason": reason,
        })
    return actions


def cleanup_form07_nonstandard_categories(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Normalize or clear non-statutory donor_category values in form_07_donations."""
    rows = t_conn.execute(
        """
        SELECT id, donor_category, confidence_flags
        FROM form_07_donations
        WHERE report_uid = ?
          AND donor_category IS NOT NULL
          AND donor_category NOT IN ('個人', '法人その他の団体', '政治団体')
        """,
        (report_uid,),
    ).fetchall()
    actions: List[Dict[str, Any]] = []
    for r in rows:
        old_cat = str(r["donor_category"])
        norm_cat = _normalize_form07_donor_category(old_cat)
        if norm_cat is not None:
            t_conn.execute(
                "UPDATE form_07_donations SET donor_category = ? WHERE id = ?",
                (norm_cat, int(r["id"])),
            )
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_07_donations",
                "column_name": "donor_category(normalized)",
                "old_value": old_cat,
                "new_value": norm_cat,
                "reason": "nonstandard_category_normalized",
            })
        else:
            new_flags = _append_flag(r["confidence_flags"], f"NONSTANDARD_CATEGORY_CLEARED:{old_cat}")
            t_conn.execute(
                "UPDATE form_07_donations SET donor_category = NULL, confidence_flags = ? WHERE id = ?",
                (new_flags, int(r["id"])),
            )
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_07_donations",
                "column_name": "donor_category(garbage_cleared)",
                "old_value": old_cat,
                "new_value": None,
                "reason": "nonstandard_category_cleared",
            })
    return actions


_SPLIT_AMT_DATE_YMD_RE = re.compile(
    r"((?:\|\s*[\d,\s]{1,12}\s*){1,10})\|\s*(?:R\s*)?([67])\s*\|\s*(1\s*[0-2]|0?\s*[1-9])\s*\|\s*(3\s*[01]|[12]\s*\d|0?\s*[1-9])\s*\|"
)


_SPLIT_AMT_DATE_YM_JOINED_RE = re.compile(
    r"((?:\|\s*[\d,\s]{1,12}\s*){1,10})\|\s*(?:R\s*)?([67])\s*\|\s*(1[0-2]|0?[1-9])\s+(3[01]|[12]\d|0?[1-9])\s*\|"
)


_SPLIT_AMT_DATE_YM_SPACE_RE = re.compile(
    r"((?:\|\s*[\d,\s]{1,12}\s*){1,10})\|\s*(?:R\s*)?([67])\s+(1\s*[0-2]|0?\s*[1-9])\s*\|\s*(3\s*[01]|[12]\s*\d|0?\s*[1-9])\s*\|"
)


_SPLIT_AMT_DATE_DOTTED_RE = re.compile(
    r"((?:\|\s*[\d,\s]{1,12}\s*){1,10})\|\s*(?:R\s*)?([67])\s*\.\s*(1[0-2]|0?[1-9])\s*\.\s*(3[01]|[12]\d|0?[1-9])\s*\|"
)


_SPLIT_NEXT_CELL_DATE_RE = re.compile(
    r"^(?:令和|R\s*[67]|[67]\s*[\./]|202[45]\s*[\./])",
    re.IGNORECASE,
)


_PRE_DATE_TOKEN_RE = re.compile(r"^(?:R\.?|令和|[67]\.|202[45]\.)", re.IGNORECASE)


_LEAKED_ORG_SKIP_KW = ("株式会社", "有限会社", "合同会社", "支部", "後援会", "連盟", "協会", "組合", "法人")


def _extract_western_date_split_from_raw(
    raw_text: Optional[str],
    cur_amt: Optional[int],
    existing_date_str: Optional[str] = None,
) -> Optional[Tuple[int, str, str]]:
    """Separate YYYY/MM/DD dates whose leading '20' concatenated onto the amount column."""
    if not raw_text or cur_amt is None:
        return None
    iv = int(cur_amt)
    if iv < 1_000_000 or not str(iv).endswith("20"):
        return None
    if existing_date_str:
        ds = str(existing_date_str).strip()
        if not re.match(r"^2[3-6][/\.\-]", ds):
            return None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    m_dt = re.search(
        r"(?<!\d)(202[3-6])\s*[/\.\-]\s*(0?[1-9]|1[0-2])\s*[/\.\-]\s*(0?[1-9]|[12]\d|3[01])(?!\d)",
        norm_rt,
    )
    if not m_dt:
        return None
    yr, mo, dy = int(m_dt.group(1)), int(m_dt.group(2)), int(m_dt.group(3))
    stripped_rt = norm_rt[: m_dt.start()] + " | " + norm_rt[m_dt.end() :]
    cells = [c.strip() for c in stripped_rt.split("|") if c.strip()]
    if len(cells) < 2:
        return None
    from ..forms import extract_row_amount_candidates, join_split_amount_cells

    cands: List[int] = []
    j_val = join_split_amount_cells(cells[1:], allow_zero=False)
    if j_val is not None and 1000 <= int(j_val) < iv:
        cands.append(int(j_val))
    for cv in extract_row_amount_candidates(cells[1:], allow_zero=False, include_summary_trims=False):
        if 1000 <= int(cv) < iv and int(cv) not in cands:
            cands.append(int(cv))
    if not cands:
        return None
    expected_tail_drop = iv // 100
    best_amt = expected_tail_drop if expected_tail_drop in cands else cands[0]
    rec_dstr = f"R{yr - 2018}/{mo:02d}/{dy:02d}"
    rec_diso = f"{yr:04d}-{mo:02d}-{dy:02d}"
    return int(best_amt), rec_dstr, rec_diso


def _extract_split_amount_date_from_raw(
    raw_text: Optional[str],
    cur_amt: Optional[int],
    donor_category: Optional[str],
    confidence_flags: Optional[str] = None,
    existing_date_str: Optional[str] = None,
) -> Optional[Tuple[int, str, Optional[str], str]]:
    """Recover true amount and Japanese-era date when split-box OCR concatenated amount digits with era Y/M/D."""
    if not raw_text or _clean_val(existing_date_str):
        return None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    norm_cells = [c.strip() for c in norm_rt.split("|") if c.strip()]

    def _clean_amt_cell(c_str: str) -> Optional[str]:
        s = re.sub(r"^[T四干Fチ\+・\.\s]+", "", c_str)
        if not s or not re.fullmatch(r"[\d,\s\.]+", s):
            return None
        dg = re.sub(r"[^\d]", "", s)
        if dg == "0000":
            dg = "000"
        return dg if dg else None

    def _parse_date_tail(start_idx: int) -> Optional[Tuple[str, str, str, int]]:
        if start_idx >= len(norm_cells):
            return None
        c0 = norm_cells[start_idx]
        c1 = norm_cells[start_idx + 1] if start_idx + 1 < len(norm_cells) else ""
        c2 = norm_cells[start_idx + 2] if start_idx + 2 < len(norm_cells) else ""

        def _not_date_next(nxt_idx: int) -> bool:
            if nxt_idx >= len(norm_cells):
                return True
            nc = norm_cells[nxt_idx]
            return not bool(_SPLIT_NEXT_CELL_DATE_RE.match(nc))

        # Case A: 3 cells [Y, M, D] (including 令和/OCR '令相 7 | 3 | 19', '會社 ク | 3 | 19', '7 | 1 2 | 1 7')
        m_y = re.fullmatch(r"(?:R\.?|令[和相祖]?|會社\s*ク)?\s*([67])?", c0, re.IGNORECASE)
        m_m = re.fullmatch(r"(1\s*[0-2]|0?\s*[1-9])", c1)
        m_d = re.fullmatch(r"(3\s*[01]|[12]\s*\d|0?\s*[1-9])", c2)
        has_y_tok = bool(re.search(r"[67]", c0)) or bool(re.match(r"^(?:令|會社)", c0))
        if has_y_tok and m_y and m_m and m_d and _not_date_next(start_idx + 3):
            return (m_y.group(1) or "7"), re.sub(r"\s+", "", m_m.group(1)), re.sub(r"\s+", "", m_d.group(1)), start_idx + 3

        # Case B: 2 cells [Y, M D] or [Y M, D]
        m_y2 = re.fullmatch(r"(?:R\s*)?([67])", c0, re.IGNORECASE)
        m_md = re.fullmatch(r"(1[0-2]|0?[1-9])\s+(3[01]|[12]\d|0?[1-9])", c1)
        if m_y2 and m_md and _not_date_next(start_idx + 2):
            return m_y2.group(1), m_md.group(1), m_md.group(2), start_idx + 2
        m_ym = re.fullmatch(r"(?:R\s*)?([67])\s+(1\s*[0-2]|0?\s*[1-9])", c0, re.IGNORECASE)
        m_d2 = re.fullmatch(r"(3\s*[01]|[12]\s*\d|0?\s*[1-9])", c1)
        if m_ym and m_d2 and _not_date_next(start_idx + 2):
            return m_ym.group(1), re.sub(r"\s+", "", m_ym.group(2)), re.sub(r"\s+", "", m_d2.group(1)), start_idx + 2

        # Case C: 1 cell before Japanese address cell (e.g. '7.5.9', 'R.7.5.2', '76.2', '74.1A', '7 2 6', '7 11', '779', 'R716')
        has_jp_next = start_idx + 1 < len(norm_cells) and bool(re.search(r"[\u4e00-\u9fff]{2,}", norm_cells[start_idx + 1])) and _not_date_next(start_idx + 1)
        if has_jp_next:
            m_dot = re.fullmatch(r"(?:R\.?)?([67])\.(1[0-2]|0?[1-9])\.(3[01]|[12]\d|0?[1-9])[A-Za-z]?", c0, re.IGNORECASE)
            if m_dot:
                return m_dot.group(1), m_dot.group(2), m_dot.group(3), start_idx + 1
            m_hyb = re.fullmatch(r"(?:R\.?)?([67])([1-9])\.([1-9])[A-Za-z]?", c0, re.IGNORECASE)
            if m_hyb:
                return m_hyb.group(1), m_hyb.group(2), m_hyb.group(3), start_idx + 1
            m_sp3 = re.fullmatch(r"(?:R\.?)?([67])\s+(1[0-2]|0?[1-9])\s+(3[01]|[12]\d|0?[1-9])", c0, re.IGNORECASE)
            if m_sp3:
                return m_sp3.group(1), m_sp3.group(2), m_sp3.group(3), start_idx + 1
            m_sp2 = re.fullmatch(r"(?:R\.?)?([67])\s+(1[0-2]|0?[1-9])", c0, re.IGNORECASE)
            if m_sp2:
                return m_sp2.group(1), m_sp2.group(2), "", start_idx + 1
            m_cmp = re.fullmatch(r"(?:R\.?)?([67])([1-9])([1-9])", c0, re.IGNORECASE)
            if m_cmp:
                return m_cmp.group(1), m_cmp.group(2), m_cmp.group(3), start_idx + 1
        return None

    for end_i in range(2, len(norm_cells) + 1):
        parsed_dt = _parse_date_tail(end_i)
        if parsed_dt is None:
            continue
        yr, mo, dy, _after_idx = parsed_dt
        for start_i in range(max(0, end_i - 10), end_i):
            slice_cells = norm_cells[start_i:end_i]
            cleaned = [_clean_amt_cell(c) for c in slice_cells]
            if not all(cleaned):
                continue
            amt_digits = "".join(cleaned)  # type: ignore[arg-type]
            if not amt_digits or len(amt_digits) > 9:
                continue
            true_amt = int(amt_digits)
            if true_amt < 1000 or true_amt >= 1_000_000_000:
                continue
            if donor_category == "個人" and true_amt > 20_000_000:
                continue

            valid_suffixes = {
                s for s in (
                    yr + mo + dy,
                    mo + dy,
                    yr + mo,
                    yr + mo[-1:] + dy,
                    mo[-1:] + dy,
                ) if len(s) >= 2
            }

            def _matches_concat(cand_str: str) -> bool:
                if not cand_str.startswith(amt_digits):
                    return False
                rem = cand_str[len(amt_digits) :]
                return len(rem) >= 2 and rem in valid_suffixes

            old_lbl: Optional[str] = None
            if cur_amt is not None:
                iv = int(cur_amt)
                if iv > true_amt and _matches_concat(str(iv)):
                    old_lbl = str(iv)
            elif confidence_flags and "OUTLIER_IMPOSSIBLE_AMOUNT_CLEARED:" in str(confidence_flags):
                m_old = re.search(r"OUTLIER_IMPOSSIBLE_AMOUNT_CLEARED:(\d+)", str(confidence_flags))
                if m_old and _matches_concat(m_old.group(1)):
                    old_lbl = m_old.group(1)
            elif cur_amt is None and dy:
                concat_digits = amt_digits + yr + mo + dy
                if len(concat_digits) >= 10 and int(concat_digits) >= 1_000_000_000:
                    old_lbl = concat_digits

            if old_lbl is not None:
                rec_dstr = f"R{yr}/{mo}/{dy}" if dy else f"R{yr}/{mo}"
                rec_diso = _parse_era_to_iso(rec_dstr) if dy else None
                return true_amt, rec_dstr, rec_diso, old_lbl
    return None


def recover_form07_split_amount_date(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Separate split-box OCR amount+date concatenation bugs in form_07_donations."""
    rows = t_conn.execute(
        """
        SELECT id, donor_category, amount, date_str, date_iso, raw_text, confidence_flags
        FROM form_07_donations
        WHERE report_uid = ?
          AND row_kind = 'detail'
          AND raw_text LIKE '%|%'
        """,
        (report_uid,),
    ).fetchall()
    actions: List[Dict[str, Any]] = []
    for r in rows:
        rec = _extract_split_amount_date_from_raw(
            r["raw_text"],
            _clean_val(r["amount"]),
            r["donor_category"],
            r["confidence_flags"],
            existing_date_str=r["date_str"],
        )
        if rec is None:
            rec_w = _extract_western_date_split_from_raw(
                r["raw_text"],
                _clean_val(r["amount"]),
                existing_date_str=r["date_str"],
            )
            if rec_w is not None:
                true_amt, rec_dstr, rec_diso = rec_w
                old_amt_w = int(r["amount"])
                upd_flags = _replace_prefixed_flags(
                    r["confidence_flags"],
                    ("OUTLIER_IMPOSSIBLE_AMOUNT_CLEARED",),
                    [f"RECOVERED_WESTERN_DATE_SPLIT:{old_amt_w}->{true_amt}"],
                )
                t_conn.execute(
                    """
                    UPDATE form_07_donations
                    SET amount = ?,
                        date_str = ?,
                        date_iso = COALESCE(?, date_iso),
                        confidence_flags = ?
                    WHERE id = ?
                    """,
                    (true_amt, rec_dstr, rec_diso, upd_flags, int(r["id"])),
                )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_07_donations",
                    "column_name": "amount(western_date_split)",
                    "old_value": old_amt_w,
                    "new_value": true_amt,
                    "reason": "western_date_leading_20_separated",
                })
            continue
        true_amt, rec_dstr, rec_diso, old_lbl = rec
        upd_flags = _replace_prefixed_flags(
            r["confidence_flags"],
            ("OUTLIER_IMPOSSIBLE_AMOUNT_CLEARED",),
            [f"RECOVERED_SPLIT_AMOUNT_DATE:{old_lbl}->{true_amt}"],
        )
        t_conn.execute(
            """
            UPDATE form_07_donations
            SET amount = ?,
                date_str = COALESCE(date_str, ?),
                date_iso = COALESCE(date_iso, ?),
                confidence_flags = ?
            WHERE id = ?
            """,
            (true_amt, rec_dstr, rec_diso, upd_flags, int(r["id"])),
        )
        actions.append({
            "report_uid": report_uid,
            "table_name": "form_07_donations",
            "column_name": "amount(split_amt_date_recovered)",
            "old_value": int(old_lbl),
            "new_value": true_amt,
            "reason": "W4A_split_box_amount_date_separated",
        })
    return actions


def reclassify_form07_leaked_subtotals(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Reclassify page_subtotal/total footer lines that leaked into form_07_donations as detail."""
    rows = t_conn.execute(
        """
        SELECT id, donor_name_raw, confidence_flags
        FROM form_07_donations
        WHERE report_uid = ?
          AND row_kind = 'detail'
          AND date_str IS NULL
          AND donor_name_raw IS NOT NULL
        """,
        (report_uid,),
    ).fetchall()
    actions: List[Dict[str, Any]] = []
    for r in rows:
        nm = re.sub(r"[\s\|｜\[\]〔〕【】]+", "", unicodedata.normalize("NFKC", str(r["donor_name_raw"])))
        if not nm or any(kw in nm for kw in _LEAKED_ORG_SKIP_KW):
            continue
        if any(k in nm for k in ("この頁", "この貝", "小計", "合計", "ハ計", "ハ詳", "小筆", "小量")):
            new_rk = "total" if "合計" in nm else "page_subtotal"
            new_flags = _append_flag(r["confidence_flags"], "RECLASSIFIED_LEAKED_SUBTOTAL")
            t_conn.execute(
                "UPDATE form_07_donations SET row_kind = ?, confidence_flags = ? WHERE id = ?",
                (new_rk, new_flags, int(r["id"])),
            )
            actions.append({
                "report_uid": report_uid,
                "table_name": "form_07_donations",
                "column_name": "row_kind(leaked_subtotal)",
                "old_value": "detail",
                "new_value": new_rk,
                "reason": "W4B_leaked_subtotal_reclassified",
            })
    return actions


def _dedup_form07_duplicate_pages_by_category(
    t_conn: sqlite3.Connection,
    report_uid: int,
    f2: Dict[str, Any],
    s7_by_cat: Dict[str, Dict[str, int]],
) -> List[Dict[str, Any]]:
    """Suppress superseded duplicate pages per donor_category when C1 & C2 pass and exact target matches."""
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if not (
        d_sub is not None
        and int(d_sub) > 0
        and (di0 + dc0 + dp0) == int(d_sub)
        and d_tot is not None
        and (int(d_sub) + int(d_anon or 0)) == int(d_tot)
    ):
        return []

    actions: List[Dict[str, Any]] = []
    for cat, col in (("個人", "donation_individual"), ("法人その他の団体", "donation_corp"), ("政治団体", "donation_political_org")):
        tgt = _clean_val(f2.get(col))
        if tgt is None or int(tgt) <= 0 or s7_by_cat[cat]["total"] <= int(tgt):
            continue
        target_val = int(tgt)
        rows = t_conn.execute(
            """
            SELECT id, page_no, row_kind, date_str, amount, confidence_flags
            FROM form_07_donations
            WHERE report_uid = ? AND donor_category = ? AND row_kind IN ('detail', 'other_aggregate')
            ORDER BY page_no, row_index, id
            """,
            (report_uid, cat),
        ).fetchall()
        if not rows:
            continue
        by_page: Dict[int, List[sqlite3.Row]] = {}
        for r in rows:
            by_page.setdefault(int(r["page_no"]), []).append(r)
        pages = sorted(by_page.keys())
        if len(pages) < 2:
            continue

        def _sig(rlist: List[sqlite3.Row]) -> Tuple[Tuple[str, str, int], ...]:
            return tuple((str(x["row_kind"]), str(x["date_str"] or ""), int(x["amount"] or 0)) for x in rlist)

        cur_total = sum(int(r["amount"] or 0) for r in rows)
        superseded: List[int] = []
        removed_sum = 0
        for idx_e, p_early in enumerate(pages):
            r_early = by_page[p_early]
            p_sum = sum(int(x["amount"] or 0) for x in r_early)
            if p_sum <= 0:
                continue
            sig_e = _sig(r_early)
            if any(_sig(by_page[p_late]) == sig_e for p_late in pages[idx_e + 1 :]):
                superseded.append(p_early)
                removed_sum += p_sum
                if cur_total - removed_sum == target_val:
                    break
        if superseded and cur_total - removed_sum == target_val:
            for p_dup in superseded:
                for x in by_page[p_dup]:
                    new_f = _append_flag(x["confidence_flags"], "SUPERSEDED_DUPLICATE_PAGE_BY_CAT")
                    t_conn.execute(
                        "UPDATE form_07_donations SET row_kind = 'total', confidence_flags = ? WHERE id = ?",
                        (new_f, int(x["id"])),
                    )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_07_donations",
                    "column_name": f"page_no({cat},dup_page={p_dup})",
                    "old_value": sum(int(x["amount"] or 0) for x in by_page[p_dup]),
                    "new_value": 0,
                    "reason": "W4C_duplicate_page_by_category_superseded",
                })
            # Recompute category totals from remaining active rows
            rem_rows = [r for r in rows if int(r["page_no"]) not in superseded]
            s7_by_cat[cat]["detail"] = sum(int(r["amount"] or 0) for r in rem_rows if r["row_kind"] == "detail")
            s7_by_cat[cat]["other"] = sum(int(r["amount"] or 0) for r in rem_rows if r["row_kind"] == "other_aggregate")
            s7_by_cat[cat]["total"] = s7_by_cat[cat]["detail"] + s7_by_cat[cat]["other"]
    return actions


def _reconcile_form07_category_subset_sum(
    t_conn: sqlite3.Connection,
    report_uid: int,
    f2: Dict[str, Any],
    s7_by_cat: Dict[str, Dict[str, int]],
) -> List[Dict[str, Any]]:
    """Run per-category subset-sum amount reconciliation against その2 when C1 & C2 pass."""
    di0 = int(_clean_val(f2.get("donation_individual")) or 0)
    dc0 = int(_clean_val(f2.get("donation_corp")) or 0)
    dp0 = int(_clean_val(f2.get("donation_political_org")) or 0)
    d_sub = _clean_val(f2.get("donation_subtotal"))
    d_tot = _clean_val(f2.get("donation_total"))
    d_anon = _clean_val(f2.get("donation_anonymous"))
    if not (
        d_sub is not None
        and int(d_sub) > 0
        and (di0 + dc0 + dp0) == int(d_sub)
        and d_tot is not None
        and (int(d_sub) + int(d_anon or 0)) == int(d_tot)
    ):
        return []

    actions: List[Dict[str, Any]] = []
    for cat, col in (("個人", "donation_individual"), ("法人その他の団体", "donation_corp"), ("政治団体", "donation_political_org")):
        tgt = _clean_val(f2.get(col))
        if tgt is None or int(tgt) <= 0 or s7_by_cat[cat]["total"] == int(tgt):
            continue
        target_val = int(tgt)
        rows = t_conn.execute(
            """
            SELECT id, row_kind, date_str, amount, raw_text, confidence_flags
            FROM form_07_donations
            WHERE report_uid = ? AND donor_category = ? AND row_kind IN ('detail', 'other_aggregate')
            ORDER BY page_no, row_index, id
            """,
            (report_uid, cat),
        ).fetchall()
        if not rows:
            continue

        cands_list: List[List[int]] = []
        for r in rows:
            cands = _detail_row_candidates_from_raw(r, max_val=target_val)
            raw_t = r["raw_text"] or ""
            if raw_t and r["row_kind"] == "detail":
                parts = [p.strip() for p in unicodedata.normalize("NFKC", str(raw_t)).split("|") if p.strip()]
                date_idx = None
                for idx_p in range(1, len(parts)):
                    if _DATE_CELL_RE.search(parts[idx_p]) or _PRE_DATE_TOKEN_RE.match(parts[idx_p]):
                        date_idx = idx_p
                        break
                if date_idx is not None and date_idx >= 2:
                    num_cells = parts[1:date_idx]
                    if all(re.fullmatch(r"[\d,\.]+", c) for c in num_cells):
                        joined = re.sub(r"[^\d]", "", "".join(num_cells))
                        if joined and len(joined) <= 10:
                            jv = int(joined)
                            if 0 < jv <= target_val and jv not in cands:
                                cands.append(jv)
            if r["row_kind"] == "other_aggregate" and 0 not in cands:
                cands.append(0)
            cands_list.append(cands)

        chosen, matched = resolve_amounts_subset_sum(cands_list, target_val, max_branch_rows=14, max_states=8192)
        if not matched or len(chosen) != len(rows):
            continue
        if sum(int(x or 0) for x in chosen) != target_val:
            continue

        any_upd = False
        for r, new_amt in zip(rows, chosen):
            if new_amt is not None and new_amt != r["amount"]:
                old_lbl = "NULL" if r["amount"] is None else str(int(r["amount"]))
                new_f = _append_flag(r["confidence_flags"], f"AUTO_REPAIRED_S7_SUBSET_SUM:{old_lbl}->{int(new_amt)}")
                t_conn.execute(
                    "UPDATE form_07_donations SET amount = ?, confidence_flags = ? WHERE id = ?",
                    (int(new_amt), new_f, int(r["id"])),
                )
                actions.append({
                    "report_uid": report_uid,
                    "table_name": "form_07_donations",
                    "column_name": f"amount({cat},subset_sum)",
                    "old_value": r["amount"],
                    "new_value": int(new_amt),
                    "reason": "W4D_category_subset_sum_exact",
                })
                any_upd = True
        if any_upd:
            new_det = sum(int(na or 0) for r, na in zip(rows, chosen) if r["row_kind"] == "detail")
            new_oth = sum(int(na or 0) for r, na in zip(rows, chosen) if r["row_kind"] == "other_aggregate")
            s7_by_cat[cat]["detail"] = new_det
            s7_by_cat[cat]["other"] = new_oth
            s7_by_cat[cat]["total"] = new_det + new_oth
    return actions


def _apply_party_row_guards(
    cat: Optional[str],
    bad_cat: bool,
    payer: Optional[str],
    rk: str,
    amt: Optional[int],
    cflags: Optional[str],
) -> Tuple[Optional[int], Optional[str], Optional[str]]:
    """Apply statutory category, header-leak, and impossible-amount guards to form 11/12."""
    new_amt = amt
    new_flags = cflags
    reason: Optional[str] = None
    if bad_cat and new_amt is not None:
        new_flags = _append_flag(new_flags, f"OUTLIER_NON_STATUTORY_CATEGORY_REJECTED:{int(new_amt)}")
        new_amt = None
        reason = "non_statutory_category"
    if _is_party_header_leaked_name(payer) and new_amt is not None:
        new_flags = _append_flag(new_flags, f"OUTLIER_HEADER_ROW_REJECTED:{int(new_amt)}")
        new_amt = None
        reason = reason or "header_row_leaked"
    outlier_reason = _is_form07_impossible_amount(cat, rk, new_amt)
    if outlier_reason is not None and new_amt is not None:
        new_flags = _append_flag(new_flags, f"OUTLIER_IMPOSSIBLE_AMOUNT_REJECTED:{int(new_amt)}")
        new_amt = None
        reason = reason or outlier_reason
    return new_amt, new_flags, reason


def sanitize_form11_12_rows(
    t_conn: sqlite3.Connection,
    report_uid: int,
) -> List[Dict[str, Any]]:
    """Normalize form_11/12 statutory categories and clear leaked headers / impossible amounts."""
    actions: List[Dict[str, Any]] = []
    for tbl, cat_col, name_col in (
        ("form_11_party_payments", "payer_category", "payer_name_raw"),
        ("form_12_party_mediation", "mediator_category", "mediator_name_raw"),
    ):
        rows = t_conn.execute(
            f"SELECT id, job_id, row_kind, {cat_col} AS cat_val, {name_col} AS name_val, amount, entity_id, confidence_flags "
            f"FROM {tbl} WHERE report_uid = ?",
            (report_uid,),
        ).fetchall()
        for r in rows:
            raw_cat = _clean_val(r["cat_val"])
            rk = str(r["row_kind"] or "detail")
            amt = _clean_val(r["amount"])
            norm_cat, bad_cat = _resolve_statutory_category_from_row((raw_cat,), rk, _clean_val(r["entity_id"]))
            new_amt, new_flags, reason = _apply_party_row_guards(
                norm_cat, bad_cat, _clean_val(r["name_val"]), rk, amt, r["confidence_flags"]
            )
            cat_changed = norm_cat != raw_cat
            amt_changed = new_amt != amt
            if not cat_changed and not amt_changed:
                continue
            t_conn.execute(
                f"UPDATE {tbl} SET {cat_col} = ?, amount = ?, confidence_flags = ? WHERE id = ?",
                (norm_cat, new_amt, new_flags, int(r["id"])),
            )
            if amt_changed and r["job_id"] is not None:
                t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (int(r["job_id"]),))
            actions.append({
                "report_uid": report_uid,
                "table_name": tbl,
                "column_name": f"{cat_col},amount" if amt_changed else cat_col,
                "old_value": {"cat": raw_cat, "amount": amt},
                "new_value": {"cat": norm_cat, "amount": new_amt},
                "reason": reason or "statutory_category_normalized",
            })
    return actions
