# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.inserters` split from `pipeline/base_db.py` (Drop 99)."""

from __future__ import annotations

import csv
from difflib import SequenceMatcher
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
from ..entity_id.registry import init_entity_schema, register_or_get_entity, sync_entity_sequences
from ..extractor import OcrEngineProtocol, _is_non_form_attachment, _looks_like_usable_text, extract_structured_form_page
from ..forms import (
    _DATE_CELL_RE,
    _match_form_by_title,
    _parse_compact_reiwa_date,
    classify_detail_page_category,
    detect_form_number,
    extract_form13_exp_grants_from_raw_text,
    extract_row_amount_candidates,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_dot_thousands_ymd_concat_from_raw_text,
    repair_glued_date_amount_from_raw_text,
    repair_leading_1_spaced_digits_from_raw_text,
    repair_leaked_reiwa_year_amount_from_raw_text,
    repair_middle_box_vertical_rule_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)
from ..io_utils import safe_replace, utc_now_iso as _utc_now
from ..validator import resolve_amounts_subset_sum

from .metadata import (
    _SUBTOTAL_FOOTER_DETAIL_RE,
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

def _norm_entity_cmp_key(text: Optional[str]) -> str:
    return re.sub(r"[\s\u3000・･'\"`´!！。、,.]+", "", unicodedata.normalize("NFKC", str(text or ""))).lower()


def _is_compatible_entity_row(
    base_row: Tuple[str, str, str, str, str],
    batch_d: Dict[str, Any],
) -> bool:
    """Return True if an existing base.db entity row safely represents the same entity as batch_d."""
    b_type, b_name, b_key, _b_pref, b_corp = base_row
    d_type = str(batch_d.get("entity_type") or "")
    if b_type != d_type:
        return False
    d_corp = str(batch_d.get("corporate_number") or "").strip()
    if b_corp and d_corp and b_corp == d_corp:
        return True
    nb = _norm_entity_cmp_key(b_key or b_name)
    nd = _norm_entity_cmp_key(batch_d.get("entity_key") or batch_d.get("canonical_name"))
    n_b_name = _norm_entity_cmp_key(b_name)
    n_d_name = _norm_entity_cmp_key(batch_d.get("canonical_name"))
    if not nb or not nd:
        return False
    if nb == nd or n_b_name == n_d_name:
        return True
    if n_b_name and n_d_name and (n_b_name in n_d_name or n_d_name in n_b_name):
        return True
    if SequenceMatcher(None, n_b_name or nb, n_d_name or nd).ratio() >= 0.70:
        return True
    return False


def _copy_entities_to_base(batch_conn: sqlite3.Connection, base_conn: sqlite3.Connection) -> Dict[str, str]:
    """Copy batch entities into base.db WITHOUT overwriting existing colliding IDs.

    Returns entity_id_remap mapping any collided batch entity_id -> non-colliding base entity_id.
    """
    existing_tables = {
        r[0] for r in batch_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    # Advance base.db sequences past both DBs before allocating any fresh IDs for collisions
    sync_entity_sequences(batch_conn, base_conn)

    entity_id_remap: Dict[str, str] = {}
    if "entities" in existing_tables:
        base_existing: Dict[str, Tuple[str, str, str, str, str]] = {
            str(r[0]): (
                str(r[1] or ""),
                str(r[2] or ""),
                str(r[3] or ""),
                str(r[4] or "00"),
                str(r[5] or ""),
            )
            for r in base_conn.execute(
                "SELECT entity_id, entity_type, canonical_name, entity_key, pref_code, corporate_number FROM entities"
            ).fetchall()
        }
        for r in batch_conn.execute("SELECT * FROM entities").fetchall():
            d = dict(r)
            eid = str(d.get("entity_id") or "").strip()
            if not eid:
                continue
            if eid not in base_existing:
                base_conn.execute(
                    """
                    INSERT INTO entities(
                        entity_id, entity_type, canonical_name, entity_key,
                        prefecture, pref_code, occupation, diet_member_id,
                        corporate_number, private_address_key, status, merged_into_id,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        eid, d.get("entity_type"), d.get("canonical_name"), d.get("entity_key") or "",
                        d.get("prefecture") or "", d.get("pref_code") or "00", d.get("occupation") or "",
                        d.get("diet_member_id") or "", d.get("corporate_number") or "",
                        d.get("private_address_key") or "", d.get("status", "active"),
                        d.get("merged_into_id") or "", d.get("created_at", _utc_now()), d.get("updated_at", _utc_now()),
                    ),
                )
                base_existing[eid] = (
                    str(d.get("entity_type") or ""),
                    str(d.get("canonical_name") or ""),
                    str(d.get("entity_key") or ""),
                    str(d.get("pref_code") or "00"),
                    str(d.get("corporate_number") or ""),
                )
            elif _is_compatible_entity_row(base_existing[eid], d):
                # Preserve authoritative base.db row; do not overwrite
                continue
            else:
                # Collision detected! Never overwrite base.db's existing entity row.
                new_eid = register_or_get_entity(
                    base_conn,
                    entity_type=str(d.get("entity_type") or "political_org"),
                    canonical_name=str(d.get("canonical_name") or ""),
                    entity_key=str(d.get("entity_key") or d.get("canonical_name") or ""),
                    prefecture=str(d.get("prefecture") or ""),
                    pref_code=str(d.get("pref_code") or "00"),
                    occupation=str(d.get("occupation") or ""),
                    diet_member_id=str(d.get("diet_member_id") or ""),
                    corporate_number=(str(d.get("corporate_number") or "").strip() or None),
                    address_key=str(d.get("private_address_key") or ""),
                    is_private=True,
                )
                entity_id_remap[eid] = new_eid
                if new_eid not in base_existing:
                    base_existing[new_eid] = (
                        str(d.get("entity_type") or ""),
                        str(d.get("canonical_name") or ""),
                        str(d.get("entity_key") or ""),
                        str(d.get("pref_code") or "00"),
                        str(d.get("corporate_number") or ""),
                    )

    if "entity_id_aliases" in existing_tables:
        for r in batch_conn.execute("SELECT old_entity_id, new_entity_id, reason, merged_at FROM entity_id_aliases").fetchall():
            old_id = entity_id_remap.get(str(r[0]), str(r[0]))
            new_id = entity_id_remap.get(str(r[1]), str(r[1]))
            base_conn.execute(
                "INSERT OR IGNORE INTO entity_id_aliases(old_entity_id, new_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
                (old_id, new_id, r[2] or "", r[3]),
            )

    # Keep batch_conn synchronized forward when writable
    sync_entity_sequences(batch_conn, base_conn)
    try:
        sync_entity_sequences(base_conn, batch_conn)
        batch_conn.commit()
    except sqlite3.OperationalError:
        pass
    return entity_id_remap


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
    if data.get("exp_grants") is None and (data.get("political_expense_total") or 0) > 0 and data.get("raw_text"):
        rec_g = extract_form13_exp_grants_from_raw_text(data.get("raw_text"), data.get("political_expense_total"))
        if rec_g is not None:
            data = dict(data)
            data["exp_grants"] = rec_g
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


_EXP_DATE_INLINE_PAYEE_RE = re.compile(
    r"^(?:R\s*|0)?([5-8])[\s/\.\-]+(\d{1,2})[\s/\.\-]+(\d{1,2})[\s/\.]+(.+)$",
    re.IGNORECASE,
)
_EXP_YEAR_PREFIX_RE = re.compile(r"^(?:R\s*|0)?([5-8])$", re.IGNORECASE)
_EXP_AMT_PLUS_YEAR_RE = re.compile(r"^([\d,\.\s]+?)\s+(?:R\s*|0)([5-8])$", re.IGNORECASE)
_EXP_YEAR_MONTH_RE = re.compile(r"^(?:R\s*|0)?([5-8])[\s/\.\-]+(\d{1,2})$", re.IGNORECASE)
_EXP_DAY_INLINE_PAYEE_RE = re.compile(r"^(\d{1,2})[\s/\.]*(.+)$")
_EXP_MONTH_DAY_INLINE_PAYEE_RE = re.compile(r"^(\d{1,2})[\s/\.\-]+(\d{1,2})[\s/\.]*(.+)$")
_EXP_COMMA_EXTRA_ZERO_RE = re.compile(r"^(\d{1,3}(?:,\d{3})*,000)0$")
_EXP_DOT_THOUSANDS_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")
_EXP_UNIT_HDR_TOKENS_RE = re.compile(r"^(?:十億|千億|百万|万百|白万|百百|千円|千|円|万|億|TIB|\}所|日力|自力|日本|BA|D|J|T|△|\s)+$")
_EXP_DITTO_SET = frozenset(('"', "〃", "”", "“", "II", "FF", "ff", "ll", "!!"))
_AMBIG_BAR_DATE_RE = re.compile(r"^([5-8])\s+111\s+(\d{1,2})$")
_EXP_3DITTO_SET = _EXP_DITTO_SET | frozenset(("''", '""', "//", "11", "‘", "’", "″", "′"))


def _is_valid_recovered_payee(candidate: str) -> bool:
    s = (candidate or "").strip(" ,./|")
    if not s or s in _EXP_DITTO_SET:
        return False
    comp = re.sub(r"[\s\u3000]+", "", s)
    if not re.search(r"[\u3040-\u9fffA-Za-z]", s):
        return False
    if re.fullmatch(r"[\d\-－ー丁目番号階F]+", comp):
        return False
    if _parse_compact_reiwa_date(s) is not None or _DATE_CELL_RE.fullmatch(s):
        return False
    if _SUBTOTAL_FOOTER_DETAIL_RE.search(comp):
        return False
    if any(
        hdr in comp
        for hdr in (
            "支出を受けた者の",
            "交付金の供与を受けた",
            "主たる事務所の所在地",
            "支出の目的",
            "支出項目",
            "年月日",
            "行番号",
            "団体コード",
            "解散年月日",
            "告示用コード",
            "その名称",
            "この頁の",
        )
    ):
        return False
    # Reject address-only fragments without org/person clue
    if re.match(r"^(?:東京都|大阪府|京都府|北海道|(?:[\u4e00-\u9fff]{2,3}[県府]))", comp) and not any(
        kw in comp for kw in ("支部", "協会", "連盟", "後援会", "会", "党", "事務所", "株式", "有限", "ホテル", "印刷", "郵便", "交通", "銀行", "商工", "クリニック", "病院", "組合", "社")
    ):
        return False
    return True


def _recover_expense_amount_from_left_cells(
    left_cells: Sequence[str],
    cur_amt: Optional[int],
    leaked_date_ints: Set[int],
) -> Optional[int]:
    """Recover expense amount from cells left of the date column when missing or leaked from date digits."""
    from ..forms import join_split_amount_cells

    if cur_amt is not None and cur_amt not in leaked_date_ints:
        return cur_amt

    # Strip purpose/row_no leading text cells from the left; keep trailing numeric/unit cells
    amt_cells: List[str] = []
    for raw_c in reversed(left_cells):
        c = unicodedata.normalize("NFKC", raw_c).strip()
        if not c:
            continue
        if _EXP_UNIT_HDR_TOKENS_RE.fullmatch(c):
            continue
        # Strip inline unit prefixes like '千 6 0', '円 0 0 0', '百万 5 0 0*'
        c_cl = re.sub(
            r"^(?:十億|千億|百万|万百|白万|百百|白力|日力|自力|日万|白方|日方|十倍|十餘|十歳|\+T|千円|千|円|万|億|チ|干)\s*",
            "",
            c,
        ).strip()
        c_cl = re.sub(r"\*$", "", c_cl).strip()
        c_cl = c_cl.replace("○", "0").replace("〇", "0").replace(";", " ")
        c_cl = re.sub(r"\s+", " ", c_cl).strip()
        if re.fullmatch(r"[\d,\.\s]+", c_cl):
            amt_cells.append(c_cl)
        else:
            break
    amt_cells.reverse()
    if not amt_cells:
        return cur_amt

    # Case 1: Single formatted cell with trailing OCR extra zero: '5,000,0000' -> 5,000,000
    if len(amt_cells) == 1:
        c0 = amt_cells[0].replace(" ", "")
        m_ez = _EXP_COMMA_EXTRA_ZERO_RE.fullmatch(c0)
        if m_ez:
            v = int(m_ez.group(1).replace(",", ""))
            if v > 0:
                return v
        # Dot-separated thousands: '2.500.000' -> 2,500,000
        if _EXP_DOT_THOUSANDS_RE.fullmatch(c0):
            v = int(c0.replace(".", ""))
            if v > 0:
                return v
        # Plain comma formatted: '5,000,000'
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", c0):
            v = int(c0.replace(",", ""))
            if v > 0:
                return v
        if re.fullmatch(r"\d{3,9}", c0):
            v = int(c0)
            if v > 0:
                return v

    # Case 2: Split boxed digits (drop leading vertical border '1' / '1 1 1' when followed by 3-digit zero tail)
    norm_tokens: List[str] = []
    for c in amt_cells:
        c_ns = c.replace(".", "")
        norm_tokens.extend(t for t in c_ns.split() if t.isdigit())
    if len(norm_tokens) >= 4 and all(len(t) == 1 for t in norm_tokens):
        joined = "".join(norm_tokens)
        v = int(joined)
        if v > 0:
            return v
    # e.g. ['1', '810', '0 0 0'] or ['1 1 1', '8.0', '0 0 0'] or ['1', '1 0 0', '0 0 0']
    if len(amt_cells) >= 3 and re.fullmatch(r"(?:1\s*){1,3}", amt_cells[0].strip()):
        tail_cells = amt_cells[1:]
        tail_digs = re.sub(r"\D", "", "".join(tail_cells))
        if tail_digs and 4 <= len(tail_digs) <= 9:
            v = int(tail_digs)
            if v > 0:
                return v
    # e.g. ['5 0 0', '0 0 0'] -> 500000
    all_digs = re.sub(r"\D", "", "".join(amt_cells))
    if len(amt_cells) >= 2 and 4 <= len(all_digs) <= 9 and all(
        re.fullmatch(r"[\d\s\.]+", c) for c in amt_cells
    ):
        last_d = re.sub(r"\D", "", amt_cells[-1])
        if last_d == "000" and len(all_digs) >= 5:
            # Guard against leading border '1' in ['1', '1 0 0', '0 0 0']
            first_d = re.sub(r"\D", "", amt_cells[0])
            if first_d == "1" and len(amt_cells) >= 3:
                v = int(re.sub(r"\D", "", "".join(amt_cells[1:])))
                if v > 0:
                    return v
            return int(all_digs)
    jv = join_split_amount_cells(amt_cells, allow_zero=False)
    if jv is not None and jv > 0:
        return jv
    return cur_amt


def _find_expense_date_and_payee(
    parts: Sequence[str],
) -> Tuple[int, Optional[str], Optional[str], Optional[str], List[str], Set[int]]:
    """Locate date across 1..3 cells and optional inline payee/amount in form_14/form_15 pipe-delimited raw_text.

    Returns (dt_start_idx, recovered_date_str, recovered_payee, recovered_addr, left_cells, leaked_date_ints).
    """
    n = len(parts)
    for i in range(1, n):
        p = parts[i].strip()
        p_next = parts[i + 1].strip() if i + 1 < n else ""
        p_next2 = parts[i + 2].strip() if i + 2 < n else ""

        # Pattern A: fused amount + era year, e.g. '200,000 R7' | '2 28 一般財団法人国民政治協会'
        m_ay = _EXP_AMT_PLUS_YEAR_RE.fullmatch(p)
        if m_ay and i + 1 < n:
            yr = m_ay.group(2)
            m_md = _EXP_MONTH_DAY_INLINE_PAYEE_RE.fullmatch(p_next)
            if m_md:
                mo, dy = int(m_md.group(1)), int(m_md.group(2))
                rem_payee = m_md.group(3).strip()
                if 1 <= mo <= 12 and 1 <= dy <= 31:
                    left = list(parts[:i]) + [m_ay.group(1).strip()]
                    leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                    if _is_valid_recovered_payee(rem_payee):
                        addr = parts[i + 2].strip() if i + 2 < n else None
                        return i, f"R{yr}/{mo}/{dy}", rem_payee, addr, left, leaked
                    if not rem_payee and i + 2 < n and _is_valid_recovered_payee(p_next2):
                        addr = parts[i + 3].strip() if i + 3 < n else None
                        return i, f"R{yr}/{mo}/{dy}", p_next2, addr, left, leaked

        # Pattern B: 3-cell split date: '7' | '4' | '3' | payee (or 'R7' | '1' | '20' | payee)
        m_yp = _EXP_YEAR_PREFIX_RE.fullmatch(p)
        if m_yp and i + 2 < n:
            yr = m_yp.group(1)
            if re.fullmatch(r"\d{1,2}", p_next) and re.fullmatch(r"\d{1,2}", p_next2):
                mo, dy = int(p_next), int(p_next2)
                if 1 <= mo <= 12 and 1 <= dy <= 31 and i + 3 < n:
                    cand_p = parts[i + 3].strip()
                    addr = parts[i + 4].strip() if i + 4 < n else None
                    leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                    if _is_valid_recovered_payee(cand_p) or cand_p in _EXP_DITTO_SET:
                        return i, f"R{yr}/{mo}/{dy}", cand_p, addr, list(parts[:i]), leaked
            # Pattern B2: '7' | '1 8藤村広栄' or '7' | '3 31 一般財団法人国民政治協会'
            m_md = _EXP_MONTH_DAY_INLINE_PAYEE_RE.fullmatch(p_next)
            if m_md:
                mo, dy = int(m_md.group(1)), int(m_md.group(2))
                rem_payee = m_md.group(3).strip()
                if 1 <= mo <= 12 and 1 <= dy <= 31 and _is_valid_recovered_payee(rem_payee):
                    leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                    return i, f"R{yr}/{mo}/{dy}", rem_payee, p_next2 or None, list(parts[:i]), leaked
            # Pattern B3: '7' | '2' | '3近藤邦夫'
            if re.fullmatch(r"\d{1,2}", p_next):
                m_dp = _EXP_DAY_INLINE_PAYEE_RE.fullmatch(p_next2)
                if m_dp and 1 <= int(p_next) <= 12 and 1 <= int(m_dp.group(1)) <= 31:
                    mo, dy = int(p_next), int(m_dp.group(1))
                    rem_payee = m_dp.group(2).strip()
                    if _is_valid_recovered_payee(rem_payee):
                        addr = parts[i + 3].strip() if i + 3 < n else None
                        leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                        return i, f"R{yr}/{mo}/{dy}", rem_payee, addr, list(parts[:i]), leaked

        # Pattern C: 2-cell split date: 'R7 3' | '11' | payee OR '7 10' | '8一般財団法人国民政治協会'
        m_ym = _EXP_YEAR_MONTH_RE.fullmatch(p)
        if m_ym and i + 1 < n:
            yr, mo = m_ym.group(1), int(m_ym.group(2))
            if 1 <= mo <= 12:
                if re.fullmatch(r"\d{1,2}", p_next) and i + 2 < n:
                    dy = int(p_next)
                    if 1 <= dy <= 31:
                        cand_p = p_next2
                        addr = parts[i + 3].strip() if i + 3 < n else None
                        leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                        if _is_valid_recovered_payee(cand_p) or cand_p in _EXP_DITTO_SET:
                            return i, f"R{yr}/{mo}/{dy}", cand_p, addr, list(parts[:i]), leaked
                m_dp = _EXP_DAY_INLINE_PAYEE_RE.fullmatch(p_next)
                if m_dp:
                    dy = int(m_dp.group(1))
                    rem_payee = m_dp.group(2).strip()
                    if 1 <= dy <= 31 and _is_valid_recovered_payee(rem_payee):
                        leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                        return i, f"R{yr}/{mo}/{dy}", rem_payee, p_next2 or None, list(parts[:i]), leaked

        # Pattern D: single-cell date (compact/Reiwa/Western/dotted/ambiguous vertical-rule month)
        rec_d = _parse_compact_reiwa_date(p)
        m_amb_bar = _AMBIG_BAR_DATE_RE.fullmatch(p)
        if rec_d or _DATE_CELL_RE.fullmatch(p.strip()) or m_amb_bar:
            cand_p = p_next
            addr = p_next2 or None
            leaked_set: Set[int] = set()
            if rec_d:
                dg = re.sub(r"\D", "", rec_d)
                if dg.isdigit():
                    leaked_set.add(int(dg))
            if _is_valid_recovered_payee(cand_p) or cand_p in _EXP_DITTO_SET:
                if m_amb_bar and not rec_d:
                    return i, None, cand_p, addr, list(parts[:i]), leaked_set
                return i, rec_d or p, cand_p, addr, list(parts[:i]), leaked_set

        # Pattern E: single-cell fused date + payee, e.g. '7 12 12 宮崎県医師連盟' / 'R7/12/10 自由民主党...'
        m_ip = _EXP_DATE_INLINE_PAYEE_RE.fullmatch(p)
        if m_ip:
            yr, mo, dy = m_ip.group(1), int(m_ip.group(2)), int(m_ip.group(3))
            rem_payee = m_ip.group(4).strip()
            if 1 <= mo <= 12 and 1 <= dy <= 31 and _is_valid_recovered_payee(rem_payee):
                leaked = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}")}
                return i, f"R{yr}/{mo}/{dy}", rem_payee, p_next or None, list(parts[:i]), leaked

        # Pattern F: 3-column Y/M/D date ditto: '| " | 〃 | 〃 | <PayeeName> | <Addr>'
        if i >= 2 and i + 3 < n and p in _EXP_3DITTO_SET and p_next in _EXP_3DITTO_SET and p_next2 in _EXP_3DITTO_SET:
            cand_p = parts[i + 3].strip()
            if _is_valid_recovered_payee(cand_p):
                addr = parts[i + 4].strip() if i + 4 < n else None
                return i, None, cand_p, addr, list(parts[:i]), set()

    return -1, None, None, None, [], set()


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

    if form_no in (5, 7, 14, 15, 16) and amt is not None:
        cz_amt = repair_comma_extra_zero_amount_from_raw_text(norm_rt, amt)
        if cz_amt is not None and cz_amt != amt:
            amt = cz_amt
        dt_amt, dt_dstr = repair_dot_thousands_ymd_concat_from_raw_text(norm_rt, amt)
        if dt_amt is not None and dt_amt != amt:
            amt = dt_amt
        if not dstr and dt_dstr:
            dstr = dt_dstr
        mb_amt = repair_middle_box_vertical_rule_from_raw_text(norm_rt, amt)
        if mb_amt is not None and mb_amt != amt:
            amt = mb_amt
        u100_amt = repair_unit_100_prefix_amount_from_raw_text(norm_rt, amt)
        if u100_amt is not None and u100_amt != amt:
            amt = u100_amt
        yr_amt, yr_dstr = repair_leaked_reiwa_year_amount_from_raw_text(norm_rt, amt)
        if yr_amt is not None and yr_amt != amt:
            amt = yr_amt
        if not dstr and yr_dstr:
            dstr = yr_dstr
        gd_amt, gd_dstr = repair_glued_date_amount_from_raw_text(norm_rt, amt, existing_date_str=dstr)
        if gd_amt is not None and gd_amt != amt:
            amt = gd_amt
        if not dstr and gd_dstr:
            dstr = gd_dstr
        l1_amt = repair_leading_1_spaced_digits_from_raw_text(norm_rt, amt)
        if l1_amt is not None and l1_amt != amt:
            amt = l1_amt

    if form_no == 5:
        dt_idx = -1
        rec_d: Optional[str] = None
        leaked_ints_5: Set[int] = set()
        for i in range(1, len(parts)):
            p = parts[i].strip()
            p_next = parts[i + 1].strip() if i + 1 < len(parts) else ""
            p_next2 = parts[i + 2].strip() if i + 2 < len(parts) else ""
            # 1. 3-cell split date: '7 | 1 | 31' or 'R7 | 1 | 31'
            m_yp = _EXP_YEAR_PREFIX_RE.fullmatch(p)
            if m_yp and i + 2 < len(parts) and re.fullmatch(r"\d{1,2}", p_next) and re.fullmatch(r"\d{1,2}", p_next2):
                yr, mo, dy = int(m_yp.group(1)), int(p_next), int(p_next2)
                if 1 <= mo <= 12 and 1 <= dy <= 31:
                    dt_idx, rec_d = i, f"R{yr}/{mo}/{dy}"
                    leaked_ints_5 = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}"), int(f"{2018+yr}{mo}{dy}"), int(f"{2018+yr}{mo:02d}{dy:02d}")}
                    break
            # 2. 2-cell split date: 'R | 7.1.31', 'R | 7/1/31', '7 1 | 31'
            if p.upper() == "R" and p_next:
                rd = _parse_compact_reiwa_date(f"R{p_next}")
                if rd:
                    m_rd = re.fullmatch(r"R(\d{1,2})/(\d{1,2})/(\d{1,2})", rd)
                    if m_rd:
                        yr, mo, dy = int(m_rd.group(1)), int(m_rd.group(2)), int(m_rd.group(3))
                        dt_idx, rec_d = i, rd
                        leaked_ints_5 = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}"), int(f"{2018+yr}{mo}{dy}"), int(f"{2018+yr}{mo:02d}{dy:02d}")}
                        break
            m_ym = _EXP_YEAR_MONTH_RE.fullmatch(p)
            if m_ym and re.fullmatch(r"\d{1,2}", p_next):
                yr, mo, dy = int(m_ym.group(1)), int(p_next), int(p_next)
                # m_ym captures (year, month) while p_next is day
                mo = int(m_ym.group(2))
                if 1 <= mo <= 12 and 1 <= dy <= 31:
                    dt_idx, rec_d = i, f"R{yr}/{mo}/{dy}"
                    leaked_ints_5 = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}"), int(f"{2018+yr}{mo}{dy}"), int(f"{2018+yr}{mo:02d}{dy:02d}")}
                    break
            # 3. Single-cell date
            rd_one = _parse_compact_reiwa_date(p)
            if rd_one:
                m_rd = re.fullmatch(r"R(\d{1,2})/(\d{1,2})/(\d{1,2})", rd_one)
                if m_rd:
                    yr, mo, dy = int(m_rd.group(1)), int(m_rd.group(2)), int(m_rd.group(3))
                    dt_idx, rec_d = i, rd_one
                    leaked_ints_5 = {int(f"{yr}{mo}{dy}"), int(f"{yr}{mo:02d}{dy:02d}"), int(f"{2018+yr}{mo}{dy}"), int(f"{2018+yr}{mo:02d}{dy:02d}")}
                    break
            if _DATE_CELL_RE.fullmatch(p):
                dt_idx, rec_d = i, p
                dg = re.sub(r"\D", "", p)
                if dg.isdigit():
                    leaked_ints_5.add(int(dg))
                break
        if dt_idx >= 1:
            if not dstr and rec_d:
                dstr = rec_d
            if amt is not None and amt in leaked_ints_5:
                rec_amt = _recover_expense_amount_from_left_cells(parts[1:dt_idx], amt, leaked_ints_5)
                if rec_amt is not None and rec_amt > 0 and rec_amt not in leaked_ints_5:
                    amt = rec_amt
                else:
                    amt = None
        return payer, amt, dstr, addr, occ, item, stale

    if form_no in (14, 15, 16):
        fixed_vr_amt = repair_vertical_rule_amount_from_raw_text(norm_rt, amt)
        if fixed_vr_amt is not None and fixed_vr_amt != amt:
            amt = fixed_vr_amt
        dt_idx, rec_d, rec_payee, rec_addr, left_cells, leaked_ints = _find_expense_date_and_payee(parts)
        if dt_idx >= 1 and rec_payee is not None:
            if rec_payee in _EXP_DITTO_SET:
                if not payer_comp:
                    payer = "〃"
                    if not addr and rec_addr and rec_addr.strip() in _EXP_DITTO_SET:
                        addr = "〃"
                    stale = True
            else:
                rec_payee_comp = re.sub(r"[\s\u3000]+", "", rec_payee)
                if _is_valid_recovered_payee(rec_payee) and (
                    not payer_comp or payer_comp not in rt_comp or (not payer and rec_payee_comp)
                ):
                    payer = rec_payee
                    if rec_addr and (not addr or payer_comp == ""):
                        addr = rec_addr
                    stale = True
            if not dstr and rec_d:
                dstr = rec_d
            rec_amt = _recover_expense_amount_from_left_cells(left_cells, amt, leaked_ints)
            rec_amt = repair_vertical_rule_amount_from_raw_text(norm_rt, rec_amt)
            if form_no == 16 and amt is None and rec_amt is not None and rec_amt >= 10_000_000:
                rec_amt = None
            if rec_amt is not None and rec_amt != amt:
                amt = rec_amt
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
                elif amt is None and 4 <= len(raw_amt_cells) <= 9 and all(re.fullmatch(r"\d", c) for c in raw_amt_cells):
                    v = int("".join(raw_amt_cells))
                    if v > 0:
                        amt = v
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
    entity_id_remap: Optional[Dict[str, str]] = None,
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
    _amt_before_l05 = int(amt) if amt is not None else None
    if form_no in (5, 7, 14, 15, 16) and _classify_row_kind(r, ("detail", "page_subtotal", "other_aggregate", "total")) == "detail":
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
    if eid and entity_id_remap:
        eid = entity_id_remap.get(str(eid), str(eid))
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
            elif (
                _amt_before_l05 is not None
                and amt is not None
                and _amt_before_l05 != int(amt)
                and str(_amt_before_l05).startswith(str(int(amt)))
                and len(str(_amt_before_l05)) - len(str(int(amt))) in (2, 3, 4, 5)
            ):
                cflags7 = _append_flag(cflags7, f"RECOVERED_SPLIT_AMOUNT_DATE:{_amt_before_l05}->{int(amt)}")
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
