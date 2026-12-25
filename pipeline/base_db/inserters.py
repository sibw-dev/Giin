# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.inserters` split from `pipeline/base_db.py` (Drop 99)."""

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
    _classify_row_kind,
    _clean_val,
    _parse_era_to_iso,
)
from .reconcile_donations import (
    _append_flag,
    _apply_party_row_guards,
    _extract_split_amount_date_from_raw,
    _is_form07_impossible_amount,
    _normalize_form07_donor_category,
    _resolve_statutory_category_from_row,
)
from .schema import (
    PREF_CODE_TO_NAME,
)

def _copy_entities_to_base(batch_conn: sqlite3.Connection, base_conn: sqlite3.Connection) -> None:
    existing_tables = {
        r[0] for r in batch_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    if "entities" in existing_tables:
        for r in batch_conn.execute("SELECT * FROM entities").fetchall():
            d = dict(r)
            base_conn.execute(
                """
                INSERT OR REPLACE INTO entities(
                    entity_id, entity_type, canonical_name, entity_key,
                    prefecture, pref_code, occupation, diet_member_id,
                    corporate_number, private_address_key, status, merged_into_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d.get("entity_id"), d.get("entity_type"), d.get("canonical_name"), d.get("entity_key") or "",
                    d.get("prefecture") or "", d.get("pref_code") or "00", d.get("occupation") or "",
                    d.get("diet_member_id") or "", d.get("corporate_number") or "",
                    d.get("private_address_key") or "", d.get("status", "active"),
                    d.get("merged_into_id") or "", d.get("created_at", _utc_now()), d.get("updated_at", _utc_now()),
                ),
            )
    if "entity_id_aliases" in existing_tables:
        for r in batch_conn.execute("SELECT old_entity_id, new_entity_id, reason, merged_at FROM entity_id_aliases").fetchall():
            base_conn.execute(
                "INSERT OR REPLACE INTO entity_id_aliases(old_entity_id, new_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
                (r[0], r[1], r[2] or "", r[3]),
            )
    if "entity_sequences" in existing_tables:
        for r in batch_conn.execute("SELECT prefix, next_seq FROM entity_sequences").fetchall():
            base_conn.execute(
                "UPDATE entity_sequences SET next_seq = MAX(next_seq, ?) WHERE prefix = ?",
                (int(r[1]), r[0]),
            )


def _insert_cover_row(
    base_conn: sqlite3.Connection,
    report_uid: int,
    file_id: int,
    job_id: int,
    page_no: int,
    data: Dict[str, Any],
    now: str,
) -> None:
    raw_addr = _clean_val(data.get("office_address_raw"))
    clean_addr = _clean_val(data.get("cleaned_office_address"))
    pref = _clean_val(data.get("office_prefecture"))
    if raw_addr and not pref:
        for pname in PREF_NAME_TO_CODE:
            if pname != "総務省" and str(raw_addr).startswith(pname):
                pref = pname
                break
    if raw_addr and not clean_addr:
        clean_addr = raw_addr

    base_conn.execute(
        """
        INSERT OR REPLACE INTO form_01_cover(
            report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at,
            org_name_raw, org_name_furigana, postal_code, office_address_raw,
            cleaned_office_address, office_prefecture,
            representative_name_raw, treasurer_name_raw, fiscal_year_era, fiscal_year, org_code,
            carry_over_prev_cover, clerk_name_raw, phone_number_raw,
            is_cat_party, is_cat_party_branch, is_cat_fund_org, is_cat_law18_2, is_cat_other, is_cat_other_branch,
            is_area_multi_pref, is_area_single_pref, is_fund_mgmt_org,
            fund_mgmt_public_office, fund_mgmt_office_status, fund_mgmt_notifier_name,
            fund_mgmt_period_start, fund_mgmt_period_end,
            is_diet_clause_1, is_diet_clause_2, is_diet_clause_3, is_diet_deemed,
            diet_candidate_name, diet_public_office, diet_office_status, diet_candidates_json,
            diet_special_period_start, diet_special_period_end, admin_stamps_json, org_entity_id
        ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            report_uid, file_id, job_id, page_no,
            _clean_val(data.get("confidence")), None, _clean_val(data.get("raw_text")), now,
            _clean_val(data.get("org_name_raw")),
            _clean_val(data.get("org_name_furigana")),
            _clean_val(data.get("postal_code")),
            raw_addr,
            clean_addr,
            pref,
            _clean_val(data.get("representative_name_raw")),
            _clean_val(data.get("treasurer_name_raw")),
            _clean_val(data.get("fiscal_year_era")),
            _clean_val(data.get("fiscal_year")),
            _clean_val(data.get("org_code")),
            _clean_val(data.get("carry_over_prev_cover")),
            _clean_val(data.get("clerk_name_raw")),
            _clean_val(data.get("phone_number_raw")),
            _clean_val(data.get("is_cat_party")),
            _clean_val(data.get("is_cat_party_branch")),
            _clean_val(data.get("is_cat_fund_org")),
            _clean_val(data.get("is_cat_law18_2")),
            _clean_val(data.get("is_cat_other")),
            _clean_val(data.get("is_cat_other_branch")),
            _clean_val(data.get("is_area_multi_pref")),
            _clean_val(data.get("is_area_single_pref")),
            _clean_val(data.get("is_fund_mgmt_org")),
            _clean_val(data.get("fund_mgmt_public_office")),
            _clean_val(data.get("fund_mgmt_office_status")),
            _clean_val(data.get("fund_mgmt_notifier_name")),
            _clean_val(data.get("fund_mgmt_period_start")),
            _clean_val(data.get("fund_mgmt_period_end")),
            _clean_val(data.get("is_diet_clause_1")),
            _clean_val(data.get("is_diet_clause_2")),
            _clean_val(data.get("is_diet_clause_3")),
            _clean_val(data.get("is_diet_deemed")),
            _clean_val(data.get("diet_candidate_name")),
            _clean_val(data.get("diet_public_office")),
            _clean_val(data.get("diet_office_status")),
            _clean_val(data.get("diet_candidates_json")),
            _clean_val(data.get("diet_special_period_start")),
            _clean_val(data.get("diet_special_period_end")),
            _clean_val(data.get("admin_stamps_json")),
            _clean_val(data.get("org_entity_id")),
        ),
    )


def validate_form02_consistency(data: Dict[str, Any]) -> List[str]:
    """Verify cross-field accounting identities in form_02_summary and return mismatch flags."""
    flags: List[str] = []
    prev_co = _clean_val(data.get("carry_over_prev"))
    cur_inc = _clean_val(data.get("income_current_year"))
    tot_inc = _clean_val(data.get("total_income"))
    tot_exp = _clean_val(data.get("total_expense"))
    next_co = _clean_val(data.get("carry_over_next"))

    if prev_co is not None and cur_inc is not None and tot_inc is not None:
        if prev_co + cur_inc != tot_inc:
            flags.append(f"SUMMARY_INCOME_MISMATCH:calc={prev_co + cur_inc},total={tot_inc},diff={prev_co + cur_inc - tot_inc}")

    if tot_inc is not None and tot_exp is not None and next_co is not None:
        if tot_inc - tot_exp != next_co:
            flags.append(f"SUMMARY_CARRYOVER_MISMATCH:calc={tot_inc - tot_exp},next={next_co},diff={tot_inc - tot_exp - next_co}")

    d_ind = _clean_val(data.get("donation_individual"))
    d_spec = _clean_val(data.get("donation_specified"))
    d_corp = _clean_val(data.get("donation_corp"))
    d_pol = _clean_val(data.get("donation_political_org"))
    d_sub = _clean_val(data.get("donation_subtotal"))
    d_anon = _clean_val(data.get("donation_anonymous"))
    d_tot = _clean_val(data.get("donation_total"))

    if d_sub is not None and any(v is not None for v in (d_ind, d_corp, d_pol)):
        calc_sub = (d_ind or 0) + (d_corp or 0) + (d_pol or 0)
        if calc_sub != d_sub:
            flags.append(f"DONATION_SUBTOTAL_MISMATCH:calc={calc_sub},sub={d_sub},diff={calc_sub - d_sub}")

    if d_sub is not None and d_tot is not None:
        calc_tot = d_sub + (d_anon or 0)
        if calc_tot != d_tot:
            flags.append(f"DONATION_TOTAL_MISMATCH:calc={calc_tot},total={d_tot},diff={calc_tot - d_tot}")

    if d_spec is not None and d_ind is not None and d_spec > d_ind:
        flags.append(f"DONATION_SPECIFIED_EXCEEDS_IND:spec={d_spec},ind={d_ind}")

    for mz in data.get("_multi_zero_flags") or []:
        if mz not in flags:
            flags.append(mz)

    return flags


def validate_form13_consistency(data: Dict[str, Any]) -> List[str]:
    """Verify cross-field accounting identities in form_13_expense_summary and return mismatch flags."""
    flags: List[str] = []
    ord_tot = _clean_val(data.get("ordinary_expense_total"))
    ord_parts = [_clean_val(data.get(c)) for c in ("exp_personnel", "exp_utility", "exp_supplies", "exp_office")]
    if ord_tot is not None and any(v is not None for v in ord_parts):
        calc_ord = sum(v or 0 for v in ord_parts)
        if calc_ord != ord_tot:
            flags.append(f"ORDINARY_EXPENSE_SUM_MISMATCH:calc={calc_ord},total={ord_tot},diff={calc_ord - ord_tot}")

    pol_tot = _clean_val(data.get("political_expense_total"))
    pol_parts = [
        _clean_val(data.get(c))
        for c in ("exp_org_activity", "exp_election", "exp_business_total", "exp_research", "exp_grants", "exp_other")
    ]
    if pol_tot is not None and any(v is not None for v in pol_parts):
        calc_pol = sum(v or 0 for v in pol_parts)
        if calc_pol != pol_tot:
            flags.append(f"POLITICAL_EXPENSE_SUM_MISMATCH:calc={calc_pol},total={pol_tot},diff={calc_pol - pol_tot}")

    grand_tot = _clean_val(data.get("expense_grand_total"))
    if ord_tot is not None and pol_tot is not None and grand_tot is not None:
        calc_grand = ord_tot + pol_tot
        if calc_grand != grand_tot:
            flags.append(f"EXPENSE_GRAND_TOTAL_MISMATCH:calc={calc_grand},total={grand_tot},diff={calc_grand - grand_tot}")

    for mz in data.get("_multi_zero_flags") or []:
        if mz not in flags:
            flags.append(mz)

    return flags


def _insert_summary2_row(
    base_conn: sqlite3.Connection,
    report_uid: int,
    file_id: int,
    job_id: int,
    page_no: int,
    layout_variant: str,
    data: Dict[str, Any],
    now: str,
) -> List[str]:
    cols = (
        "total_income", "carry_over_prev", "income_current_year", "total_expense", "carry_over_next",
        "dues_amount", "dues_member_count",
        "donation_individual", "donation_specified", "donation_corp", "donation_political_org",
        "donation_subtotal", "donation_mediated", "donation_anonymous", "donation_total", "donation_remarks",
        "business_income_total", "specified_party_income", "party_over200k_income", "party_mediated_income",
        "loan_income_total", "grant_income_total",
        "other_income_total", "other_income_under100k", "other_income_over100k",
        "ordinary_expense_total", "exp_personnel", "exp_utility", "exp_supplies", "exp_office",
        "political_expense_total", "exp_org_activity", "exp_election",
        "exp_business_total", "exp_business_media", "exp_business_pr", "exp_business_party", "exp_business_other",
        "exp_research", "exp_grants", "exp_other", "expense_remarks",
    )
    flags = validate_form02_consistency(data)
    cflags = json.dumps(flags, ensure_ascii=False) if flags else None
    vals = [_clean_val(data.get(c)) for c in cols]
    placeholders = ", ".join(["?"] * (9 + len(cols)))
    col_sql = ", ".join(cols)
    base_conn.execute(
        f"""
        INSERT OR REPLACE INTO form_02_summary(
            report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at,
            layout_variant, {col_sql}
        ) VALUES ({placeholders}, ?)
        """,
        [report_uid, file_id, job_id, page_no, 0, _clean_val(data.get("confidence")), cflags, _clean_val(data.get("raw_text")), now, layout_variant] + vals,
    )
    return flags


def _insert_expense_summary13_row(
    base_conn: sqlite3.Connection,
    report_uid: int,
    file_id: int,
    job_id: int,
    page_no: int,
    data: Dict[str, Any],
    now: str,
) -> List[str]:
    cols = (
        "ordinary_expense_total", "exp_personnel", "exp_utility", "exp_supplies", "exp_office",
        "political_expense_total", "exp_org_activity", "exp_election",
        "exp_business_total", "exp_business_media", "exp_business_pr", "exp_business_party", "exp_business_other",
        "exp_research", "exp_grants", "exp_other", "expense_grand_total", "remarks_json",
    )
    flags = validate_form13_consistency(data)
    cflags = json.dumps(flags, ensure_ascii=False) if flags else None
    vals = [_clean_val(data.get(c)) for c in cols]
    placeholders = ", ".join(["?"] * (9 + len(cols)))
    col_sql = ", ".join(cols)
    base_conn.execute(
        f"""
        INSERT OR REPLACE INTO form_13_expense_summary(
            report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at,
            {col_sql}
        ) VALUES ({placeholders})
        """,
        [report_uid, file_id, job_id, page_no, 0, _clean_val(data.get("confidence")), cflags, _clean_val(data.get("raw_text")), now] + vals,
    )
    return flags


def _parse_compact_reiwa_date(cell: str) -> Optional[str]:
    """Parse compact Reiwa date cell tokens like '7 6 26', '752', '71215', '712 4', '7/10 21', '7 120'."""
    s = unicodedata.normalize("NFKC", cell or "").strip()
    if not s or not re.fullmatch(r"[\d\s/\.]+", s):
        return None
    m_sp = re.fullmatch(r"([5-8])[\s/\.]+(\d{1,2})[\s/\.]+(\d{1,2})", s)
    if m_sp:
        mo, dy = int(m_sp.group(2)), int(m_sp.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_sp.group(1)}/{mo}/{dy}"
    # e.g. '712 4' or '7/10 21' or '7 120'
    m_2 = re.fullmatch(r"([5-8])[\s/\.]?(\d{1,2})[\s/\.]+(\d{1,2})", s)
    if m_2:
        mo, dy = int(m_2.group(2)), int(m_2.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_2.group(1)}/{mo}/{dy}"
    m_2b = re.fullmatch(r"([5-8])[\s/\.]+(\d{3})", s)
    if m_2b:
        digs = m_2b.group(2)
        for split_i in (1, 2):
            mo, dy = int(digs[:split_i]), int(digs[split_i:])
            if 1 <= mo <= 12 and 1 <= dy <= 31:
                return f"R{m_2b.group(1)}/{mo}/{dy}"
    # e.g. '752' or '71215' or '7120' or '71020'
    digs_only = re.sub(r"\D", "", s)
    if len(digs_only) in (3, 4, 5) and digs_only[0] in ("5", "6", "7", "8"):
        yr = digs_only[0]
        rest = digs_only[1:]
        if len(rest) == 2:
            mo, dy = int(rest[0]), int(rest[1])
            if 1 <= mo <= 9 and 1 <= dy <= 9:
                return f"R{yr}/{mo}/{dy}"
        elif len(rest) == 4:
            mo, dy = int(rest[:2]), int(rest[2:])
            if 10 <= mo <= 12 and 1 <= dy <= 31:
                return f"R{yr}/{mo}/{dy}"
        elif len(rest) == 3:
            # prefer 1-digit month when second part is valid day >= 10 unless month is 10..12
            cands_md = []
            m1, d1 = int(rest[:1]), int(rest[1:])
            if 1 <= m1 <= 9 and 10 <= d1 <= 31:
                cands_md.append((m1, d1))
            m2, d2 = int(rest[:2]), int(rest[2:])
            if 10 <= m2 <= 12 and 1 <= d2 <= 9:
                cands_md.append((m2, d2))
            if len(cands_md) == 1:
                return f"R{yr}/{cands_md[0][0]}/{cands_md[0][1]}"
            if cands_md:
                # e.g. '120' -> 1/20 rather than 12/0; '115' -> 11/5 or 1/15 ambiguous, pick 1/15
                return f"R{yr}/{cands_md[0][0]}/{cands_md[0][1]}"
    return None


def _recover_legacy_detail_fields_from_raw(
    form_no: int,
    raw_t: Optional[str],
    payer: Optional[str],
    amt: Optional[int],
    dstr: Optional[str],
    addr: Optional[str],
    occ: Optional[str],
    item: Optional[str],
) -> Tuple[Optional[str], Optional[int], Optional[str], Optional[str], Optional[str], Optional[str], bool]:
    """Deterministically repair shifted/leaked payer or truncated amount/date from pipe-delimited raw_text.

    Returns (payer, amt, dstr, addr, occ, item, entity_fields_stale).
    """
    if not raw_t or "|" not in str(raw_t):
        return payer, amt, dstr, addr, occ, item, False
    from ..forms import join_split_amount_cells

    norm_rt = unicodedata.normalize("NFKC", str(raw_t))
    rt_comp = re.sub(r"[\s\u3000]+", "", norm_rt)
    parts = [p.strip() for p in norm_rt.split("|") if p.strip()]
    if len(parts) < 3:
        return payer, amt, dstr, addr, occ, item, False
    stale = False
    payer_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(payer or "")))

    if form_no == 15:
        # Layout: purpose... | amount... | date | payee_name | address [| remarks]
        dt_idx = -1
        for idx_p, p in enumerate(parts):
            if idx_p >= 1 and (_DATE_CELL_RE.search(p) or _parse_compact_reiwa_date(p)):
                dt_idx = idx_p
                break
        if dt_idx >= 1 and dt_idx + 1 < len(parts):
            raw_payee = parts[dt_idx + 1].strip()
            raw_payee_comp = re.sub(r"[\s\u3000]+", "", raw_payee)
            if (
                raw_payee
                and raw_payee not in ('"', "〃", "”", "“", "II", "FF", "ff", "ll", "!!")
                and re.search(r"[\u3040-\u9fffA-Za-z]", raw_payee)
                and not re.fullmatch(r"[\d\-－ー丁目番号階F]+", raw_payee_comp)
                and (not payer_comp or payer_comp not in rt_comp)
            ):
                payer = raw_payee
                if dt_idx + 2 < len(parts):
                    addr = parts[dt_idx + 2].strip()
                stale = True
            elif not payer_comp and raw_payee in ('"', "〃", "”", "“", "II", "FF", "ff", "ll", "!!"):
                payer = "〃"
                if dt_idx + 2 < len(parts) and not addr and parts[dt_idx + 2].strip() in ('"', "〃", "”", "“", "II", "FF", "ff", "ll", "!!"):
                    addr = "〃"
                stale = True
        return payer, amt, dstr, addr, occ, item, stale

    if form_no == 7:
        # Layout: donor_name | [unit_hdr |] amount_cells... | date | address | rep_or_occ
        col0 = parts[0].strip()
        col0_is_name = (
            bool(col0)
            and col0 not in ('"', "〃", "”", "“", "II", "FF", "ff", "ll")
            and not re.fullmatch(r"\d{1,3}\.?", col0)
            and not any(k in col0 for k in ("小計", "合計", "その他の寄附"))
            and bool(re.search(r"[\u3040-\u9fffA-Za-z]", col0))
        )
        col_last = parts[-1].strip()
        col_last_comp = re.sub(r"[\s\u3000]+", "", col_last)
        # Find date column index
        dt_idx = -1
        for idx_p in range(1, len(parts)):
            p = parts[idx_p]
            if re.search(r"^(?:十億|百万|千円|千|円|万|億|\s)+$", p):
                continue
            if _DATE_CELL_RE.search(p) or _parse_compact_reiwa_date(p):
                if idx_p >= 2:
                    dt_idx = idx_p
                    break
        if dt_idx >= 2 and col0_is_name:
            if (not payer_comp) or (payer_comp not in rt_comp) or (payer_comp == col_last_comp and col0 != col_last):
                payer = col0
                if dt_idx + 1 < len(parts):
                    addr = parts[dt_idx + 1].strip()
                if dt_idx + 2 < len(parts):
                    occ = parts[dt_idx + 2].strip()
                stale = True
            if not dstr:
                rec_d = _parse_compact_reiwa_date(parts[dt_idx])
                if rec_d:
                    dstr = rec_d
            # Re-parse amount cells strictly between col 0 and dt_idx (strip header words like '十億百万', '千円')
            raw_amt_cells = []
            for p in parts[1:dt_idx]:
                pc = re.sub(r"(?:十億|百万|千円|千|円|万|億)", "", p).strip()
                if pc:
                    raw_amt_cells.append(pc)
            if raw_amt_cells:
                # Plain single 4..9 digit integer (e.g. '300000', '500000', '100000', '80000') truncated by x10 in batch.db
                if len(raw_amt_cells) == 1 and re.fullmatch(r"\d{4,9}", raw_amt_cells[0]):
                    plain_v = int(raw_amt_cells[0])
                    if amt is None or (amt > 0 and plain_v == amt * 10):
                        amt = plain_v
                elif len(raw_amt_cells) == 2 and re.fullmatch(r"\d{1,2}", raw_amt_cells[0]) and re.fullmatch(r"\d{6}", raw_amt_cells[1]):
                    # e.g. '2' | '500000' -> 2,500,000
                    mv = int(raw_amt_cells[0] + raw_amt_cells[1])
                    if amt is None or amt < mv:
                        amt = mv
                elif amt is None:
                    jv = join_split_amount_cells(raw_amt_cells, allow_zero=False)
                    if jv is not None and jv > 0:
                        amt = jv
        return payer, amt, dstr, addr, occ, item, stale

    return payer, amt, dstr, addr, occ, item, stale


def _insert_detail_row(
    base_conn: sqlite3.Connection,
    form_no: int,
    report_uid: int,
    file_id: int,
    job_id: int,
    page_no: int,
    row_index: int,
    r: Dict[str, Any],
    now: str,
    page_category: Optional[str] = None,
    hint_prefecture: str = "",
    address_resolver: Optional[Any] = None,
) -> None:
    conf = _clean_val(r.get("confidence"))
    cflags = _clean_val(r.get("confidence_flags"))
    raw_t = _clean_val(r.get("raw_text"))
    amt = _clean_val(r.get("amount"))
    if amt is None and raw_t:
        from ..forms import is_suspicious_multi_zero_cells
        raw_parts = [p.strip() for p in str(raw_t).split("|")]
        if is_suspicious_multi_zero_cells(raw_parts):
            try:
                cur_flags = json.loads(cflags) if cflags else []
                if not isinstance(cur_flags, list):
                    cur_flags = [str(cur_flags)]
            except Exception:
                cur_flags = []
            if "SUSPICIOUS_MULTI_ZERO_AMOUNT" not in cur_flags:
                cur_flags.append("SUSPICIOUS_MULTI_ZERO_AMOUNT")
            cflags = json.dumps(cur_flags, ensure_ascii=False)
    item = _clean_val(r.get("item_name"))
    dstr = _clean_val(r.get("date_str"))
    payer = _clean_val(r.get("payer_or_payee"))
    addr = _clean_val(r.get("address"))
    occ = _clean_val(r.get("occupation"))
    rem = _clean_val(r.get("remarks"))
    cname = _clean_val(r.get("cleaned_payer_or_payee") or r.get("cleaned_name"))
    nkey = _clean_val(r.get("payer_entity_key") or r.get("name_entity_key"))
    caddr = _clean_val(r.get("cleaned_address"))
    akey = _clean_val(r.get("address_entity_key"))
    pcode = _clean_val(r.get("postal_code"))
    pref = _clean_val(r.get("prefecture"))
    cocc = _clean_val(r.get("cleaned_occupation"))
    eid = _clean_val(r.get("entity_id"))
    if form_no in (7, 15) and _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total")) == "detail":
        payer, amt, dstr, addr, occ, item, _stale_ent = _recover_legacy_detail_fields_from_raw(
            form_no, raw_t, payer, int(amt) if amt is not None else None, dstr, addr, occ, item
        )
        if _stale_ent:
            cname = None
            nkey = None
            caddr = None
            akey = None
            pcode = None
            pref = None
            cocc = None
            eid = None
    diso = _parse_era_to_iso(dstr)
    if form_no not in (3, 6) and not pref and (caddr or addr):
        raw_addr_src = str(caddr or addr).strip()
        for pname in PREF_CODE_TO_NAME.values():
            if raw_addr_src.startswith(pname):
                pref = pname
                break
        if not pref:
            resolved_pref = str(
                clean_address(raw_addr_src, resolver=address_resolver, hint_prefecture=hint_prefecture).extra.get("prefecture") or ""
            ).strip()
            if resolved_pref:
                pref = resolved_pref
    cocc = _clean_val(r.get("cleaned_occupation"))
    eid = _clean_val(r.get("entity_id"))
    meta = [report_uid, file_id, job_id, page_no, row_index, conf, cflags, raw_t, now]
    el8 = [cname, nkey, caddr, akey, pcode, pref, cocc, eid]

    if form_no in (3, 4, 6) and amt is None:
        lbl_check = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(item or payer or "")))
        if (
            not lbl_check
            or lbl_check in ("行番号", "種類", "摘要", "金額", "借入先", "事業の種類", "(3)", "(4)", "(6)", "(6)その他の収入")
            or bool(re.fullmatch(r"\(\d+\)[^0-9]*", lbl_check) and len(lbl_check) <= 20)
        ):
            return

    if form_no == 3:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_03_business_income(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,business_type,amount,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item, amt, rem],
        )
    elif form_no == 4:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_04_loans(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,lender_name_raw,amount,remarks,cleaned_name,name_entity_key,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, payer, amt, rem, cname, nkey, eid],
        )
    elif form_no == 5:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_05_grant_income(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,grantor_name_raw,amount,date_str,date_iso,office_address_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, payer, amt, dstr, diso, addr, rem] + el8,
        )
    elif form_no == 6:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total"))
        base_conn.execute(
            "INSERT INTO form_06_other_income(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,summary_text,amount,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item or payer, amt, rem],
        )
    elif form_no == 7:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total"))
        cat7 = (
            _normalize_form07_donor_category(_clean_val(r.get("donor_category")))
            or _normalize_form07_donor_category(item)
            or _normalize_form07_donor_category(_clean_val(page_category))
        )
        if not cat7 and rk == "detail" and eid:
            eid_s = str(eid)
            if eid_s.startswith("D"):
                cat7 = "政治団体"
            elif eid_s.startswith(("P", "M")):
                cat7 = "個人"
            elif eid_s.startswith("U") or eid_s.isdigit():
                cat7 = "法人その他の団体"
        cflags7 = cflags
        if rk == "detail" and raw_t:
            rec_split = _extract_split_amount_date_from_raw(raw_t, amt, cat7, cflags7, existing_date_str=dstr)
            if rec_split is not None:
                true_amt, rec_dstr, rec_diso, old_lbl = rec_split
                amt = true_amt
                if not dstr:
                    dstr = rec_dstr
                if not diso:
                    diso = rec_diso
                cflags7 = _append_flag(cflags7, f"RECOVERED_SPLIT_AMOUNT_DATE:{old_lbl}->{true_amt}")
        outlier_reason = _is_form07_impossible_amount(cat7, rk, amt)
        if outlier_reason is not None:
            cflags7 = _append_flag(cflags7, f"OUTLIER_IMPOSSIBLE_AMOUNT_REJECTED:{int(amt)}")
            amt = None
        meta7 = [report_uid, file_id, job_id, page_no, row_index, conf, cflags7, raw_t, now]
        base_conn.execute(
            "INSERT INTO form_07_donations(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,donor_category,donor_name_raw,amount,date_str,date_iso,address_raw,occupation_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta7 + [rk, cat7, payer, amt, dstr, diso, addr, occ, rem] + el8,
        )
    elif form_no == 8:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total"))
        cat8 = item or _clean_val(page_category)
        base_conn.execute(
            "INSERT INTO form_08_donation_mediation(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,mediator_category,mediator_name_raw,amount,provided_date_str,provided_date_iso,collection_period,address_raw,occupation_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, cat8, payer, amt, dstr, diso, None, addr, occ, rem] + el8,
        )
    elif form_no == 9:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_09_anonymous_donations(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,location_raw,cleaned_address,prefecture,amount,date_str,date_iso,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, addr or payer, caddr, pref, amt, dstr, diso, rem],
        )
    elif form_no == 10:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_10_specified_parties(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,party_name,amount,payer_count,event_date_str,event_date_iso,venue_raw,cleaned_address,prefecture,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item or payer, amt, None, dstr, diso, addr, caddr, pref, rem],
        )
    elif form_no == 11:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        cat11, bad_cat11 = _resolve_statutory_category_from_row(
            (_clean_val(r.get("donor_category")), item, _clean_val(page_category)), rk, eid
        )
        amt11, cflags11, _ = _apply_party_row_guards(cat11, bad_cat11, payer, rk, amt, cflags)
        meta11 = [report_uid, file_id, job_id, page_no, row_index, conf, cflags11, raw_t, now]
        base_conn.execute(
            "INSERT INTO form_11_party_payments(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,party_name,payer_category,payer_name_raw,amount,date_str,date_iso,address_raw,occupation_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta11 + [rk, None, cat11, payer, amt11, dstr, diso, addr, occ, rem] + el8,
        )
    elif form_no == 12:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        cat12, bad_cat12 = _resolve_statutory_category_from_row(
            (_clean_val(r.get("donor_category")), item, _clean_val(page_category)), rk, eid
        )
        amt12, cflags12, _ = _apply_party_row_guards(cat12, bad_cat12, payer, rk, amt, cflags)
        meta12 = [report_uid, file_id, job_id, page_no, row_index, conf, cflags12, raw_t, now]
        base_conn.execute(
            "INSERT INTO form_12_party_mediation(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,party_name,mediator_category,mediator_name_raw,amount,provided_date_str,provided_date_iso,collection_period,address_raw,occupation_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta12 + [rk, None, cat12, payer, amt12, dstr, diso, None, addr, occ, rem] + el8,
        )
    elif form_no == 14:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total"))
        cat14 = _clean_val(r.get("item_category")) or _clean_val(page_category)
        base_conn.execute(
            "INSERT INTO form_14_ordinary_expenses(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,item_category,purpose_raw,amount,date_str,date_iso,payee_name_raw,address_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, cat14, item, amt, dstr, diso, payer, addr, rem] + el8,
        )
    elif form_no == 15:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total"))
        pcat15 = str(_clean_val(page_category) or "")
        if "|" in pcat15:
            cat15, sub15 = pcat15.split("|", 1)
        else:
            cat15 = _clean_val(r.get("item_category")) or (pcat15 or None)
            sub15 = _clean_val(r.get("sub_category")) or (pcat15 or None)
        base_conn.execute(
            "INSERT INTO form_15_political_expenses(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,item_category,sub_category,purpose_raw,amount,date_str,date_iso,payee_name_raw,address_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, cat15, sub15, item, amt, dstr, diso, payer, addr, rem] + el8,
        )
    elif form_no == 16:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_16_grants_detail(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,expense_item_raw,amount,date_str,date_iso,recipient_name_raw,office_address_raw,remarks,cleaned_name,name_entity_key,cleaned_address,address_entity_key,postal_code,prefecture,cleaned_occupation,entity_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item, amt, dstr, diso, payer, addr, rem] + el8,
        )
    elif form_no == 18:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_18_asset_details(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,asset_category,summary_text,amount,date_str,date_iso,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item, payer, amt, dstr, diso, rem],
        )
    elif form_no == 19:
        base_conn.execute(
            "INSERT INTO form_19_asset_usage(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,asset_category,summary_text,usage_purpose,user_relationship,user_purpose,user_area_text,user_consideration_text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [item, payer, rem, None, None, None, None],
        )
    elif form_no == 1015:
        rk = _classify_row_kind(r, ("detail", "page_subtotal", "total"))
        base_conn.execute(
            "INSERT INTO form_1015_no_receipt(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,row_kind,item_category,summary_text,amount,date_str,date_iso,reason_no_receipt,org_name_raw,treasurer_name_raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [rk, item, payer, amt, dstr, diso, rem, None, None],
        )
    elif form_no == 1016:
        base_conn.execute(
            "INSERT INTO form_1016_transfer_purpose(report_uid,file_id,job_id,page_no,row_index,confidence,confidence_flags,raw_text,extracted_at,expense_group,item_category,summary_text,org_name_raw,remarks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            meta + [None, item, payer or raw_t, None, rem],
        )
