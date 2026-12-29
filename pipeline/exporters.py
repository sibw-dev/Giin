# -*- coding: utf-8 -*-
"""Exporters and security/integrity auditors from SSoT base.db -> political_funds_public.db & seijishikin_summary.js."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import keys
from .core_schema import PUBLIC_DB_INDEXES_DDL, PUBLIC_DB_TABLES_DDL, STD_7_ORG_CATEGORIES
from .diet_members_db import build_member_name_db_dict_from_db, load_diet_members_from_db
from .org_matching import (
    build_political_org_reconcile_key,
    extract_political_org_reconcile_keys,
    find_unique_prefix_match,
)
from .domain import (
    DEFAULT_BASE_DB_PATH,
    DEFAULT_DATA_JS,
    DEFAULT_MEMBER_NAME_DB_JSON,
    DEFAULT_PARTY_COLORS_JSON,
    MECE_4_ORG_CATEGORIES,
    load_party_colors,
)
from .entity_id.validator import is_valid_entity_id
from .io_utils import atomic_write_text as _atomic_write_text
from .io_utils import safe_replace as _safe_replace

_SENSITIVE_COLUMNS = frozenset({"full_address", "payer_address", "payee_address", "private_address_key", "entity_id"})

_EXPORT_TABLE_MAP: Tuple[Tuple[str, str], ...] = (
    ("v_public_prefectures", "prefectures"),
    ("v_public_source_urls", "source_urls"),
    ("v_public_unique_entity_redirects", "unique_entity_redirects"),
    ("v_public_entities", "entities"),
    ("v_public_parties", "parties"),
    ("v_public_politicians", "politicians"),
    ("v_public_organizations", "organizations"),
    ("v_public_org_politician_links", "org_politician_links"),
    ("v_public_org_party_links", "org_party_links"),
    ("v_public_reports", "reports"),
    ("v_public_income_lines", "income_lines"),
    ("v_public_expense_lines", "expense_lines"),
)


# _safe_replace imported from .io_utils


_PDF_COVERAGE_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS pdf_coverage (
    fiscal_year TEXT NOT NULL,
    pref_code TEXT NOT NULL,
    total_pdf_count INTEGER NOT NULL DEFAULT 0,
    digitized_pdf_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (fiscal_year, pref_code)
);
"""


def _fiscal_year_to_western(fy: str) -> Optional[int]:
    """Map Japanese fiscal year code (e.g. R7 -> 2025, R6 -> 2024) to western year."""
    m = re.fullmatch(r"R(\d+)", str(fy or "").strip().upper())
    if not m:
        return None
    return 2018 + int(m.group(1))


def compute_pdf_coverage_rows(
    core_db_path: str,
    reports_root: Optional[str] = None,
    fiscal_year: str = "R7",
) -> List[Tuple[str, str, int, int]]:
    """Compute (fiscal_year, pref_code, total_pdf_count, digitized_pdf_count) for all 48 jurisdictions."""
    fy = keys.fiscal_year_code(fiscal_year)
    western_year = _fiscal_year_to_western(fy)
    if reports_root is None and western_year is not None:
        repo_root = Path(__file__).resolve().parent.parent
        candidate = repo_root / "Reports" / str(western_year)
        if candidate.is_dir():
            reports_root = str(candidate)

    conn = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    try:
        pref_rows = conn.execute("SELECT pref_code, pref_name FROM core_prefectures ORDER BY pref_code").fetchall()
        pref_codes = [str(r[0]) for r in pref_rows]
        name_to_code = {str(r[1]): str(r[0]) for r in pref_rows}

        digitized_by_pref: Dict[str, int] = {}
        table_names = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "pdf_files" in table_names and "base_reports" in table_names:
            for pcode, cnt in conn.execute(
                """
                SELECT br.pref_code, COUNT(DISTINCT pf.file_id)
                FROM pdf_files pf
                JOIN base_reports br ON br.report_uid = pf.report_uid
                WHERE br.fiscal_year = ?
                GROUP BY br.pref_code
                """,
                (fy,),
            ).fetchall():
                digitized_by_pref[str(pcode)] = int(cnt or 0)
    finally:
        conn.close()

    total_by_pref: Dict[str, int] = {}
    if reports_root and os.path.isdir(reports_root):
        prefix_re = re.compile(rf"^{western_year}_([^_]+)_") if western_year is not None else re.compile(r"^\d{4}_([^_]+)_")
        for _dp, _dns, fns in os.walk(reports_root):
            for fn in fns:
                if not fn.lower().endswith(".pdf"):
                    continue
                m = prefix_re.match(fn)
                if not m:
                    continue
                raw_name = m.group(1)
                pcode = name_to_code.get(raw_name)
                if pcode is None and raw_name == "総務省":
                    pcode = "00"
                if pcode is not None:
                    total_by_pref[pcode] = total_by_pref.get(pcode, 0) + 1

    has_disk_totals = bool(reports_root and os.path.isdir(reports_root))
    rows: List[Tuple[str, str, int, int]] = []
    for pcode in pref_codes:
        dig = digitized_by_pref.get(pcode, 0)
        tot = total_by_pref.get(pcode, 0) if has_disk_totals else dig
        rows.append((fy, pcode, tot, dig))
    return rows


def populate_public_pdf_coverage(
    dst_conn: sqlite3.Connection,
    core_db_path: str,
    reports_root: Optional[str] = None,
    fiscal_year: str = "R7",
) -> int:
    """Create and populate pdf_coverage table inside political_funds_public.db."""
    rows = compute_pdf_coverage_rows(core_db_path, reports_root=reports_root, fiscal_year=fiscal_year)
    with dst_conn:
        dst_conn.execute(_PDF_COVERAGE_TABLE_DDL)
        dst_conn.execute("DELETE FROM pdf_coverage WHERE fiscal_year = ?", (keys.fiscal_year_code(fiscal_year),))
        dst_conn.executemany(
            """
            INSERT OR REPLACE INTO pdf_coverage (fiscal_year, pref_code, total_pdf_count, digitized_pdf_count)
            VALUES (?, ?, ?, ?)
            """,
            rows,
        )
    return len(rows)


_QUALITY_ORG_COVERAGE_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS quality_org_coverage (
    fiscal_year TEXT NOT NULL,
    dimension TEXT NOT NULL,      -- 'category' | 'attribute' | 'prefecture'
    dim_key TEXT NOT NULL,
    dim_label TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    total_orgs INTEGER NOT NULL DEFAULT 0,
    matched_orgs INTEGER NOT NULL DEFAULT 0,
    source_error_orgs INTEGER NOT NULL DEFAULT 0,
    adjusting_orgs INTEGER NOT NULL DEFAULT 0,
    zero_excluded_orgs INTEGER NOT NULL DEFAULT 0,
    undigitized_orgs INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (fiscal_year, dimension, dim_key)
);
"""


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, col_def: str) -> None:
    cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if cols and col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def populate_public_quality_org_coverage(
    dst_conn: sqlite3.Connection,
    core_db_path: str,
    fiscal_year: str = "R7",
) -> int:
    """Export org-level 3-state coverage + balance quality summary from base.db into public.db."""
    fy = keys.fiscal_year_code(fiscal_year)
    with dst_conn:
        dst_conn.execute(_QUALITY_ORG_COVERAGE_TABLE_DDL)
        _ensure_column(dst_conn, "quality_org_coverage", "source_error_orgs", "INTEGER NOT NULL DEFAULT 0")
        dst_conn.execute("DELETE FROM quality_org_coverage WHERE fiscal_year = ?", (fy,))

    src = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    src.row_factory = sqlite3.Row
    try:
        tables = {str(r[0]) for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "r7_org_catalog" not in tables:
            return 0

        # Compute per-org adjusting / source_error status from dst_conn's reports (same rule as FundMesh DetailPopup)
        org_adjusting: Dict[str, bool] = {}
        org_source_error: Dict[str, bool] = {}
        report_to_org: Dict[int, str] = {}
        dst_tables = {str(r[0]) for r in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "reports" in dst_tables:
            rep_cols = {str(r[1]) for r in dst_conn.execute("PRAGMA table_info(reports)").fetchall()}
            vs_expr = "verified_status" if "verified_status" in rep_cols else "''"
            for r in dst_conn.execute(
                f"""
                SELECT report_uid, org_unique_entity_id,
                       income_current_year, total_expense,
                       dues_amount, donation_individual, donation_corp,
                       donation_political_org, donation_anonymous,
                       business_income_total, loan_income_total,
                       grant_income_total, other_income_total,
                       ordinary_expense_total, political_expense_total,
                       {vs_expr} AS verified_status
                FROM reports WHERE fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                uid = int(r[0])
                oid = str(r[1])
                report_to_org[uid] = oid
                inc_sum = sum(int(r[i] or 0) for i in range(4, 13))
                exp_sum = int(r[13] or 0) + int(r[14] or 0)
                has_diff = abs(int(r[2] or 0) - inc_sum) > 0 or abs(int(r[3] or 0) - exp_sum) > 0
                if has_diff:
                    if str(r[15] or "") == "source_error":
                        org_source_error[oid] = True
                    else:
                        org_adjusting[oid] = True

        org_meta: Dict[str, Tuple[str, str, bool, bool]] = {}
        if "organizations" in dst_tables:
            for r in dst_conn.execute(
                """
                SELECT unique_entity_id, pref_code, org_category,
                       is_fund_management_org, is_diet_member_related_org
                FROM organizations
                """
            ).fetchall():
                org_meta[str(r[0])] = (
                    str(r[1] or "00").zfill(2),
                    str(r[2] or "未判定"),
                    int(r[3] or 0) == 1,
                    int(r[4] or 0) == 1,
                )

        pref_rows = src.execute("SELECT pref_code, pref_name FROM core_prefectures ORDER BY pref_code").fetchall()
        pref_names = {str(r["pref_code"]): str(r["pref_name"]) for r in pref_rows}

        cat_order = ("政党", "政治資金団体", "政党の支部", "その他の政治団体", "未判定")
        attr_order = ("資金管理団体", "国会議員関係政治団体")

        def _empty() -> List[int]:
            # [total, matched, source_error, adjusting, zero_excluded, undigitized]
            return [0, 0, 0, 0, 0, 0]

        cat_buckets: Dict[str, List[int]] = {k: _empty() for k in cat_order}
        attr_buckets: Dict[str, List[int]] = {k: _empty() for k in attr_order}
        pref_buckets: Dict[str, List[int]] = {str(r["pref_code"]): _empty() for r in pref_rows}
        seen_digitized_oids: set[str] = set()

        for r in src.execute(
            """
            SELECT pref_code, org_category, is_fund_management_org, is_diet_member_related_org, status, report_uid
            FROM r7_org_catalog WHERE fiscal_year = ?
            """,
            (fy,),
        ).fetchall():
            pcode = str(r["pref_code"] or "00").zfill(2)
            cat = str(r["org_category"] or "未判定")
            is_fund = int(r["is_fund_management_org"] or 0) == 1
            is_diet = int(r["is_diet_member_related_org"] or 0) == 1
            st = str(r["status"] or "undigitized")
            if st == "non_report":
                continue
            uid = int(r["report_uid"]) if r["report_uid"] is not None else None

            if st == "digitized":
                oid = report_to_org.get(uid, "") if uid is not None else ""
                if oid:
                    if oid in seen_digitized_oids:
                        continue
                    seen_digitized_oids.add(oid)
                    if oid in org_meta:
                        pcode, cat, is_fund, is_diet = org_meta[oid]
                if org_adjusting.get(oid, False):
                    idx = 3
                elif org_source_error.get(oid, False):
                    idx = 2
                else:
                    idx = 1
            elif st == "zero_excluded":
                idx = 4
            else:
                idx = 5

            if cat not in cat_buckets:
                cat = "未判定"

            cat_buckets[cat][0] += 1
            cat_buckets[cat][idx] += 1
            if pcode in pref_buckets:
                pref_buckets[pcode][0] += 1
                pref_buckets[pcode][idx] += 1
            if is_fund:
                attr_buckets["資金管理団体"][0] += 1
                attr_buckets["資金管理団体"][idx] += 1
            if is_diet:
                attr_buckets["国会議員関係政治団体"][0] += 1
                attr_buckets["国会議員関係政治団体"][idx] += 1

        insert_rows: List[Tuple[Any, ...]] = []
        for sidx, cat in enumerate(cat_order):
            vals = cat_buckets[cat]
            if cat == "未判定" and vals[0] == 0:
                continue
            insert_rows.append((fy, "category", cat, cat, sidx, *vals))
        for sidx, ak in enumerate(attr_order):
            vals = attr_buckets[ak]
            insert_rows.append((fy, "attribute", ak, ak, sidx, *vals))
        for sidx, pr in enumerate(pref_rows):
            pc = str(pr["pref_code"])
            vals = pref_buckets[pc]
            insert_rows.append((fy, "prefecture", pc, pref_names[pc], sidx, *vals))

        with dst_conn:
            dst_conn.executemany(
                """
                INSERT OR REPLACE INTO quality_org_coverage (
                    fiscal_year, dimension, dim_key, dim_label, sort_order,
                    total_orgs, matched_orgs, source_error_orgs, adjusting_orgs, zero_excluded_orgs, undigitized_orgs
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                insert_rows,
            )
        return len(insert_rows)
    finally:
        src.close()


_QUALITY_PRIORITY_MATRIX_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS quality_priority_matrix (
    fiscal_year TEXT NOT NULL,
    priority_rank INTEGER NOT NULL,
    attr_key TEXT NOT NULL,
    attr_label TEXT NOT NULL,
    is_known_only INTEGER NOT NULL DEFAULT 0,
    total_orgs INTEGER NOT NULL DEFAULT 0,
    zero_excluded_orgs INTEGER,
    undigitized_orgs INTEGER NOT NULL DEFAULT 0,
    digitized_orgs INTEGER NOT NULL DEFAULT 0,
    matched_orgs INTEGER NOT NULL DEFAULT 0,
    source_error_orgs INTEGER NOT NULL DEFAULT 0,
    adjusting_orgs INTEGER NOT NULL DEFAULT 0,
    reconcil_total_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_matched_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_actionable_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_below_50k_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_account_asymmetry_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_cross_entity_pairs INTEGER NOT NULL DEFAULT 0,
    reconcil_amount_mismatch INTEGER NOT NULL DEFAULT 0,
    reconcil_omission_suspect INTEGER NOT NULL DEFAULT 0,
    reconcil_undigitized INTEGER NOT NULL DEFAULT 0,
    reconcil_counterparty_missing INTEGER NOT NULL DEFAULT 0,
    unlisted_actionable_orgs INTEGER,
    unlisted_non_actionable_orgs INTEGER,
    phase_label TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fiscal_year, priority_rank)
);
"""


def populate_public_quality_priority_matrix(
    dst_conn: sqlite3.Connection,
    core_db_path: str,
    fiscal_year: str = "R7",
) -> int:
    """Export 8-attribute non-MECE priority matrix (coverage + balance + inter-org reconciliation)."""
    fy = keys.fiscal_year_code(fiscal_year)
    with dst_conn:
        dst_conn.execute(_QUALITY_PRIORITY_MATRIX_TABLE_DDL)
        _ensure_column(dst_conn, "quality_priority_matrix", "source_error_orgs", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(dst_conn, "quality_priority_matrix", "reconcil_account_asymmetry_pairs", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(dst_conn, "quality_priority_matrix", "reconcil_cross_entity_pairs", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(dst_conn, "quality_priority_matrix", "reconcil_undigitized", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(dst_conn, "quality_priority_matrix", "unlisted_actionable_orgs", "INTEGER")
        _ensure_column(dst_conn, "quality_priority_matrix", "unlisted_non_actionable_orgs", "INTEGER")
        dst_conn.execute("DELETE FROM quality_priority_matrix WHERE fiscal_year = ?", (fy,))

    src = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    try:
        src_tables = {str(r[0]) for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "r7_org_catalog" not in src_tables:
            return 0

        dst_tables = {str(r[0]) for r in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        org_adjusting: Dict[str, bool] = {}
        org_source_error: Dict[str, bool] = {}
        report_to_org: Dict[int, str] = {}
        if "reports" in dst_tables:
            rep_cols = {str(r[1]) for r in dst_conn.execute("PRAGMA table_info(reports)").fetchall()}
            vs_expr = "verified_status" if "verified_status" in rep_cols else "''"
            for r in dst_conn.execute(
                f"""
                SELECT report_uid, org_unique_entity_id,
                       income_current_year, total_expense,
                       dues_amount, donation_individual, donation_corp,
                       donation_political_org, donation_anonymous,
                       business_income_total, loan_income_total,
                       grant_income_total, other_income_total,
                       ordinary_expense_total, political_expense_total,
                       {vs_expr} AS verified_status
                FROM reports WHERE fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                uid = int(r[0])
                oid = str(r[1])
                report_to_org[uid] = oid
                inc_sum = sum(int(r[i] or 0) for i in range(4, 13))
                exp_sum = int(r[13] or 0) + int(r[14] or 0)
                has_diff = abs(int(r[2] or 0) - inc_sum) > 0 or abs(int(r[3] or 0) - exp_sum) > 0
                if has_diff:
                    if str(r[15] or "") == "source_error":
                        org_source_error[oid] = True
                    else:
                        org_adjusting[oid] = True

        pub_orgs: Dict[str, Tuple[str, str, int, int, bool, bool]] = {}
        if "organizations" in dst_tables:
            for r in dst_conn.execute(
                """
                SELECT unique_entity_id, pref_code, org_category,
                       COALESCE(is_fund_management_org, 0), COALESCE(is_diet_member_related_org, 0)
                FROM organizations
                """
            ).fetchall():
                oid = str(r[0])
                is_adj = org_adjusting.get(oid, False)
                is_se = (not is_adj) and org_source_error.get(oid, False)
                pub_orgs[oid] = (
                    str(r[1] or "00").zfill(2),
                    str(r[2] or "未判定"),
                    int(r[3] or 0),
                    int(r[4] or 0),
                    is_adj,
                    is_se,
                )

        p1_4_uids = {
            oid for oid, (_pc, cat, _fm, dm, _adj, _se) in pub_orgs.items()
            if cat in ("政党", "政治資金団体", "政党の支部") or dm == 1
        }

        reconcil_rows: List[Tuple[str, str, str, str, str, str, Optional[int], Optional[int]]] = []
        if "core_inter_org_reconciliation" in src_tables:
            reconcil_rows = [
                (
                    str(s or ""),
                    str(r or ""),
                    str(ms or ""),
                    str(tc or ""),
                    str(sn or ""),
                    str(rn or ""),
                    int(s_ruid) if s_ruid is not None else None,
                    int(r_ruid) if r_ruid is not None else None,
                )
                for s, r, ms, tc, sn, rn, s_ruid, r_ruid in src.execute(
                    """
                    SELECT sender_unique_entity_id, receiver_unique_entity_id, match_status, triage_category,
                           sender_name, receiver_name, sender_report_uid, receiver_report_uid
                    FROM core_inter_org_reconciliation
                    WHERE fiscal_year = ?
                    """,
                    (fy,),
                ).fetchall()
            ]

        p5_excl_all: set[str] = set()
        p5_excl_dig: set[str] = set()
        for s_uid, r_uid, _ms, _tc, _sn, _rn, _sr, _rr in reconcil_rows:
            if s_uid in p1_4_uids and r_uid and r_uid not in p1_4_uids:
                p5_excl_all.add(r_uid)
                if r_uid in pub_orgs:
                    p5_excl_dig.add(r_uid)
            if r_uid in p1_4_uids and s_uid and s_uid not in p1_4_uids:
                p5_excl_all.add(s_uid)
                if s_uid in pub_orgs:
                    p5_excl_dig.add(s_uid)

        cat_cols = {str(r[1]) for r in src.execute("PRAGMA table_info(r7_org_catalog)").fetchall()}
        oname_expr = "official_org_name" if "official_org_name" in cat_cols else "'' AS official_org_name"
        okey_expr = "org_key" if "org_key" in cat_cols else "'' AS org_key"
        cat_rows = src.execute(
            f"""
            SELECT pref_code, org_category, COALESCE(is_fund_management_org, 0),
                   COALESCE(is_diet_member_related_org, 0), status, report_uid, {oname_expr}, {okey_expr}
            FROM r7_org_catalog
            WHERE fiscal_year = ? AND status != 'non_report'
            """,
            (fy,),
        ).fetchall()

        # Load entity (canonical_name, pref_code) by unique_entity_id for pref-aware catalog matching
        ent_info_by_uid: Dict[str, Tuple[str, str]] = {}
        if "entities" in src_tables and "entity_clusters" in src_tables:
            for u_raw, nm_raw, pc_raw in src.execute(
                """
                SELECT ec.unique_entity_id, COALESCE(e.canonical_name, ''), COALESCE(e.pref_code, '00')
                FROM entity_clusters ec
                JOIN entities e ON e.entity_id = ec.entity_id
                ORDER BY CASE WHEN e.entity_id = ec.unique_entity_id THEN 0 ELSE 1 END, e.entity_id ASC
                """
            ).fetchall():
                us = str(u_raw or "").strip()
                if us and us not in ent_info_by_uid:
                    ent_info_by_uid[us] = (str(nm_raw or ""), str(pc_raw or "00").zfill(2))

        _cat_status_rank = {"undigitized": 1, "zero_excluded": 2, "digitized": 3}
        cat_by_key: Dict[str, List[Tuple[str, str, str]]] = {}
        cat_prefix_cands: List[Tuple[str, str, str]] = []
        cat_status_by_okey: Dict[str, str] = {}
        for _idx_c, (pc_c, _cat_c, _fm_c, _dm_c, st_raw, _ruid_c, oname_raw, okey_raw) in enumerate(cat_rows):
            pc_s = str(pc_c or "00").zfill(2)
            st_s = str(st_raw or "undigitized")
            ok_s = str(okey_raw or "").strip() or f"{pc_s}:IDX{_idx_c}:{oname_raw}"
            cat_status_by_okey[ok_s] = st_s
            for ak in extract_political_org_reconcile_keys(str(oname_raw or "")):
                cat_by_key.setdefault(ak, []).append((ok_s, pc_s, st_s))
            pk_c = build_political_org_reconcile_key(str(oname_raw or ""))
            if pk_c:
                cat_prefix_cands.append((pk_c, pc_s, ok_s))

        def _match_catalog_org(raw_name: str, entity_pref_code: str = "") -> Optional[Tuple[str, str]]:
            """Pref-aware catalog match returning (org_key, status) or None (blocks cross-pref homonym collisions)."""
            epc = str(entity_pref_code or "").strip().zfill(2) if entity_pref_code else ""
            primary_rk = build_political_org_reconcile_key(raw_name)
            all_keys = [primary_rk] if primary_rk else []
            for ak in sorted(extract_political_org_reconcile_keys(raw_name)):
                if ak not in all_keys:
                    all_keys.append(ak)
            for k in all_keys:
                hits = cat_by_key.get(k)
                if not hits:
                    continue
                if epc and epc != "00":
                    filtered = [h for h in hits if h[1] == epc]
                    if not filtered:
                        # Do NOT match a different non-'00' prefecture's homonym (e.g. Aomori 新風会 vs Kyoto 新風会)
                        if any(h[1] != "00" for h in hits):
                            continue
                        filtered = hits
                else:
                    filtered = hits
                best = max(filtered, key=lambda h: _cat_status_rank.get(h[2], 0))
                return (best[0], best[2])
            if primary_rk and len(primary_rk) >= 9:
                hit_ok = find_unique_prefix_match(primary_rk, cat_prefix_cands, pref_code=epc, min_len=9)
                if hit_ok and hit_ok in cat_status_by_okey:
                    return (hit_ok, cat_status_by_okey[hit_ok])
            return None

        def _calc_reconcil_rows(rows_subset: Sequence[Tuple[str, str, str, str, str, str, Optional[int], Optional[int]]]) -> Tuple[int, int, int, int, int, int, int, int, int, int]:
            total_pairs = matched = actionable = below_50k = acct_asym = cross_ent = amt_mm = omis = undig_pairs = cp_miss = 0
            for s_uid, r_uid, ms, tc, s_nm, r_nm, s_ruid, r_ruid in rows_subset:
                total_pairs += 1
                if ms == "matched":
                    matched += 1
                elif tc == "below_50k_threshold":
                    below_50k += 1
                elif tc == "account_asymmetry":
                    acct_asym += 1
                elif tc == "cross_entity_attribution":
                    cross_ent += 1
                else:
                    actionable += 1
                    if tc == "both_parsed_amount_mismatch":
                        amt_mm += 1
                    elif tc == "both_parsed_omission_or_ocr_suspect":
                        omis += 1
                    elif tc == "counterparty_report_missing":
                        miss_uid = r_uid if r_ruid is None else s_uid
                        miss_nm = r_nm if r_ruid is None else s_nm
                        miss_pc = ent_info_by_uid.get(miss_uid, ("", ""))[1]
                        cat_hit = _match_catalog_org(miss_nm, miss_pc)
                        if cat_hit is not None and cat_hit[1] == "undigitized":
                            undig_pairs += 1
                        else:
                            cp_miss += 1
            return total_pairs, matched, actionable, below_50k, acct_asym, cross_ent, amt_mm, omis, undig_pairs, cp_miss

        def _calc_reconcil(target_uids: set[str]) -> Tuple[int, int, int, int, int, int, int, int, int, int]:
            return _calc_reconcil_rows(
                [row for row in reconcil_rows if row[0] in target_uids or row[1] in target_uids]
            )

        def _calc_catalog(filter_fn) -> Tuple[int, int, int, int, int, int, set[str]]:
            total = matched = source_err = adjusting = zero_ex = undig = 0
            seen_dig: set[str] = set()
            dig_uids: set[str] = set()
            for pref_raw, cat_raw, fm_raw, dm_raw, st_raw, ruid_raw, _oname, _okey in cat_rows:
                pcode = str(pref_raw or "00").zfill(2)
                cat = str(cat_raw or "未判定")
                is_fm = int(fm_raw or 0)
                is_dm = int(dm_raw or 0)
                st = str(st_raw or "undigitized")
                oid = report_to_org.get(int(ruid_raw), "") if ruid_raw is not None else ""
                if st == "digitized" and oid and oid in pub_orgs:
                    if oid in seen_dig:
                        continue
                    seen_dig.add(oid)
                    pcode, cat, is_fm, is_dm, is_adj, is_se = pub_orgs[oid]
                    if not filter_fn(cat, is_fm, is_dm, pcode):
                        continue
                    total += 1
                    dig_uids.add(oid)
                    if is_adj:
                        adjusting += 1
                    elif is_se:
                        source_err += 1
                    else:
                        matched += 1
                else:
                    if not filter_fn(cat, is_fm, is_dm, pcode):
                        continue
                    total += 1
                    if st == "zero_excluded":
                        zero_ex += 1
                    elif st == "undigitized":
                        undig += 1
                    elif st == "digitized":
                        matched += 1
            return total, matched, source_err, adjusting, zero_ex, undig, dig_uids

        def _phase_for_catalog(
            undig: int,
            adj: int,
            attr_key: str,
            source_err: int = 0,
            reconcil_undig: int = 0,
        ) -> str:
            if undig == 0 and adj == 0:
                if attr_key == "political_fund_org" and reconcil_undig == 0:
                    return "総括表一致済・相手先未データ化 0"
                if source_err > 0:
                    return f"総括表一致済（原本ミス {source_err:,}）・団体間突合残"
                return "総括表一致済・団体間突合残"
            if undig == 0:
                return "データ化済・総括表不一致＆突合残"
            if adj == 0:
                return "既データ化分 0.0%・Phase 5 対象"
            if attr_key == "fund_management":
                return f"Phase E-1 実行中（{undig:,} 団体）"
            return "Phase 5 段階拡充・総括表不一致解消対象"

        defs = [
            (1, "party", "政党", lambda c, fm, dm, p: c == "政党"),
            (2, "political_fund_org", "政治資金団体", lambda c, fm, dm, p: c == "政治資金団体"),
            (3, "diet_member_related", "国会議員関係政治団体", lambda c, fm, dm, p: dm == 1),
            (4, "party_branch", "政党の支部", lambda c, fm, dm, p: c == "政党の支部"),
            (6, "fund_management", "資金管理団体", lambda c, fm, dm, p: fm == 1),
            (7, "other_soumu", "その他の政治団体（総務省（全国））", lambda c, fm, dm, p: c == "その他の政治団体" and p == "00"),
            (8, "other_pref", "その他の政治団体（各都道府県）", lambda c, fm, dm, p: c == "その他の政治団体" and p != "00"),
        ]

        insert_rows: List[Tuple[Any, ...]] = []
        for rank, akey, label, fn in defs:
            total, matched, source_err, adjusting, zero_ex, undig, dig_uids = _calc_catalog(fn)
            dig = matched + source_err + adjusting
            rec = _calc_reconcil(dig_uids)
            insert_rows.append((
                fy, rank, akey, label, 0,
                total, zero_ex, undig, dig, matched, source_err, adjusting,
                *rec, None, None, _phase_for_catalog(undig, adjusting, akey, source_err, rec[8]),
            ))

        # Priority 5: political orgs transacting directly with Priority 1-4 (excluding 1-4 themselves)
        # Catalog-grounded denominator (Q1=Option B) + direct P1-P4 <-> P5 pair scope (Q2=Option 2)
        p5_dig = len(p5_excl_dig)
        p5_adj = sum(1 for oid in p5_excl_dig if pub_orgs[oid][4])
        p5_se = sum(1 for oid in p5_excl_dig if pub_orgs[oid][5])
        p5_mat = p5_dig - p5_adj - p5_se
        p5_direct_rows = [
            row
            for row in reconcil_rows
            if (row[0] in p1_4_uids and row[1] in p5_excl_all)
            or (row[1] in p1_4_uids and row[0] in p5_excl_all)
        ]
        _non_actionable_tc = ("below_50k_threshold", "account_asymmetry", "cross_entity_attribution")
        p5_actionable_uids: Set[str] = set()
        for s_uid, r_uid, ms, tc, _sn, _rn, _sr, _rr in p5_direct_rows:
            if ms != "matched" and tc not in _non_actionable_tc:
                p5_side = r_uid if s_uid in p1_4_uids else s_uid
                if p5_side:
                    p5_actionable_uids.add(p5_side)
        p5_zero_okeys: Set[str] = set()
        p5_undig_okeys: Set[str] = set()
        p5_unlisted_act = 0
        p5_unlisted_non_act = 0
        for oid in p5_excl_all - p5_excl_dig:
            ent_nm, ent_pc = ent_info_by_uid.get(oid, ("", ""))
            hit = _match_catalog_org(ent_nm, ent_pc)
            if hit is None:
                if oid in p5_actionable_uids:
                    p5_unlisted_act += 1
                else:
                    p5_unlisted_non_act += 1
            elif hit[1] == "zero_excluded":
                p5_zero_okeys.add(hit[0])
            elif hit[1] == "undigitized":
                p5_undig_okeys.add(hit[0])
        p5_zero_ex = len(p5_zero_okeys)
        p5_undig = len(p5_undig_okeys - p5_zero_okeys)
        p5_total = p5_dig + p5_zero_ex + p5_undig
        p5_rec = _calc_reconcil_rows(p5_direct_rows)
        unlisted_suffix = f"（未収載: 要対応 {p5_unlisted_act:,} / 5万円以下等 {p5_unlisted_non_act:,}）"
        if p5_undig == 0 and p5_adj == 0:
            p5_phase = f"公開カタログ分 100% 完了{unlisted_suffix}"
        elif p5_undig == 0:
            p5_phase = f"公開カタログ分 100% データ化済・総括表不一致 {p5_adj:,}{unlisted_suffix}"
        else:
            p5_phase = f"公開カタログ残 {p5_undig:,}・総括表不一致 {p5_adj:,}{unlisted_suffix}"
        insert_rows.append((
            fy, 5, "transacting_with_p1_4", "上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)", 0,
            p5_total, p5_zero_ex, p5_undig, p5_dig, p5_mat, p5_se, p5_adj,
            *p5_rec, p5_unlisted_act, p5_unlisted_non_act, p5_phase,
        ))

        insert_rows.sort(key=lambda x: x[1])
        with dst_conn:
            dst_conn.executemany(
                """
                INSERT OR REPLACE INTO quality_priority_matrix (
                    fiscal_year, priority_rank, attr_key, attr_label, is_known_only,
                    total_orgs, zero_excluded_orgs, undigitized_orgs, digitized_orgs,
                    matched_orgs, source_error_orgs, adjusting_orgs,
                    reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
                    reconcil_below_50k_pairs, reconcil_account_asymmetry_pairs, reconcil_cross_entity_pairs,
                    reconcil_amount_mismatch, reconcil_omission_suspect,
                    reconcil_undigitized, reconcil_counterparty_missing,
                    unlisted_actionable_orgs, unlisted_non_actionable_orgs, phase_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                insert_rows,
            )
        return len(insert_rows)
    finally:
        src.close()


_QUALITY_PRIORITY_MATRIX_HISTORY_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS quality_priority_matrix_history (
    fiscal_year TEXT NOT NULL,
    snapshot_order INTEGER NOT NULL,
    snapshot_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    snapshot_label TEXT NOT NULL,
    priority_rank INTEGER NOT NULL,
    attr_key TEXT NOT NULL,
    attr_label TEXT NOT NULL,
    total_orgs INTEGER NOT NULL,
    zero_excluded_orgs INTEGER,
    undigitized_orgs INTEGER NOT NULL,
    coverage_rate REAL NOT NULL,
    digitized_orgs INTEGER NOT NULL,
    matched_orgs INTEGER NOT NULL,
    source_error_orgs INTEGER NOT NULL DEFAULT 0,
    adjusting_orgs INTEGER NOT NULL,
    adjusting_rate REAL NOT NULL,
    reconcil_total_pairs INTEGER NOT NULL,
    reconcil_matched_pairs INTEGER NOT NULL,
    reconcil_actionable_pairs INTEGER NOT NULL,
    reconcil_below_50k_pairs INTEGER,
    reconcil_account_asymmetry_pairs INTEGER,
    reconcil_cross_entity_pairs INTEGER,
    reconcil_amount_mismatch INTEGER,
    reconcil_omission_suspect INTEGER,
    reconcil_undigitized INTEGER,
    reconcil_counterparty_missing INTEGER,
    unlisted_actionable_orgs INTEGER,
    unlisted_non_actionable_orgs INTEGER,
    PRIMARY KEY (fiscal_year, snapshot_id, priority_rank)
);
"""

_QUALITY_MECE_HISTORY_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS quality_mece_history (
    fiscal_year TEXT NOT NULL,
    snapshot_order INTEGER NOT NULL,
    snapshot_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    snapshot_label TEXT NOT NULL,
    category_order INTEGER NOT NULL,
    category_key TEXT NOT NULL,
    category_label TEXT NOT NULL,
    has_reconcil_split INTEGER NOT NULL DEFAULT 0,
    verified_full INTEGER NOT NULL DEFAULT 0,
    matched_no_unmatch INTEGER NOT NULL DEFAULT 0,
    matched_has_unmatch INTEGER NOT NULL DEFAULT 0,
    source_error INTEGER NOT NULL DEFAULT 0,
    adjusting INTEGER NOT NULL DEFAULT 0,
    zero_excluded INTEGER NOT NULL DEFAULT 0,
    undigitized INTEGER NOT NULL DEFAULT 0,
    total_orgs INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (fiscal_year, snapshot_id, category_order)
);
"""

_MECE_CATEGORY_META: Tuple[Tuple[int, str, str], ...] = (
    (1, "party", "政党"),
    (2, "political_fund_org", "政治資金団体"),
    (3, "party_branch", "政党の支部"),
    (4, "other_org", "その他の政治団体"),
)


def _compute_live_mece_rows(
    dst_conn: sqlite3.Connection,
    core_db_path: str,
    fy: str,
) -> List[Dict[str, Any]]:
    """Compute mutually exclusive 4-category x 6-tier quality breakdown from base.db + public.db."""
    if not core_db_path or not os.path.exists(core_db_path):
        return []
    src = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    try:
        src_tables = {str(r[0]) for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "r7_org_catalog" not in src_tables:
            return []
        dst_tables = {str(r[0]) for r in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        org_adj: Dict[str, bool] = {}
        org_se: Dict[str, bool] = {}
        report_to_org: Dict[int, str] = {}
        if "reports" in dst_tables:
            rep_cols = {str(r[1]) for r in dst_conn.execute("PRAGMA table_info(reports)").fetchall()}
            vs_expr = "verified_status" if "verified_status" in rep_cols else "''"
            for r in dst_conn.execute(
                f"""
                SELECT report_uid, org_unique_entity_id,
                       income_current_year, total_expense,
                       dues_amount, donation_individual, donation_corp,
                       donation_political_org, donation_anonymous,
                       business_income_total, loan_income_total,
                       grant_income_total, other_income_total,
                       ordinary_expense_total, political_expense_total,
                       {vs_expr} AS verified_status
                FROM reports WHERE fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                uid, oid = int(r[0]), str(r[1])
                report_to_org[uid] = oid
                inc_sum = sum(int(r[i] or 0) for i in range(4, 13))
                exp_sum = int(r[13] or 0) + int(r[14] or 0)
                has_diff = abs(int(r[2] or 0) - inc_sum) > 0 or abs(int(r[3] or 0) - exp_sum) > 0
                if has_diff:
                    if str(r[15] or "") == "source_error":
                        org_se[oid] = True
                    else:
                        org_adj[oid] = True

        org_cat: Dict[str, str] = {}
        if "organizations" in dst_tables:
            for oid, cat in dst_conn.execute("SELECT unique_entity_id, org_category FROM organizations").fetchall():
                org_cat[str(oid)] = str(cat or "その他の政治団体")

        has_matched_pair: set[str] = set()
        has_actionable: set[str] = set()
        has_reconcil = "core_inter_org_reconciliation" in src_tables
        if has_reconcil:
            for s_uid, r_uid, ms, tc in src.execute(
                """
                SELECT sender_unique_entity_id, receiver_unique_entity_id, match_status, triage_category
                FROM core_inter_org_reconciliation WHERE fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                for oid in (str(s_uid or ""), str(r_uid or "")):
                    if not oid:
                        continue
                    if ms == "matched":
                        has_matched_pair.add(oid)
                    elif tc not in ("below_50k_threshold", "account_asymmetry", "cross_entity_attribution"):
                        has_actionable.add(oid)

        buckets: Dict[str, Dict[str, int]] = {
            lbl: {
                "verified_full": 0,
                "matched_no_unmatch": 0,
                "matched_has_unmatch": 0,
                "source_error": 0,
                "adjusting": 0,
                "zero_excluded": 0,
                "undigitized": 0,
            }
            for _ord, _key, lbl in _MECE_CATEGORY_META
        }
        seen_dig: set[str] = set()
        for cat_raw, st_raw, ruid_raw in src.execute(
            """
            SELECT org_category, status, report_uid
            FROM r7_org_catalog
            WHERE fiscal_year = ? AND status != 'non_report'
            """,
            (fy,),
        ).fetchall():
            st = str(st_raw or "undigitized")
            if st == "digitized" and ruid_raw is not None:
                oid = report_to_org.get(int(ruid_raw))
                if not oid or oid in seen_dig:
                    continue
                seen_dig.add(oid)
                cat = org_cat.get(oid, str(cat_raw or "その他の政治団体"))
                if cat not in buckets:
                    cat = "その他の政治団体"
                if org_adj.get(oid, False):
                    buckets[cat]["adjusting"] += 1
                elif org_se.get(oid, False):
                    buckets[cat]["source_error"] += 1
                elif not has_reconcil:
                    buckets[cat]["matched_has_unmatch"] += 1
                else:
                    no_unmatch = oid not in has_actionable
                    pair_matched = oid in has_matched_pair
                    if no_unmatch and pair_matched:
                        buckets[cat]["verified_full"] += 1
                    elif no_unmatch:
                        buckets[cat]["matched_no_unmatch"] += 1
                    else:
                        buckets[cat]["matched_has_unmatch"] += 1
            else:
                cat = str(cat_raw or "その他の政治団体")
                if cat not in buckets:
                    cat = "その他の政治団体"
                if st == "zero_excluded":
                    buckets[cat]["zero_excluded"] += 1
                else:
                    buckets[cat]["undigitized"] += 1

        out: List[Dict[str, Any]] = []
        for ord_, key, lbl in _MECE_CATEGORY_META:
            b = buckets[lbl]
            tot = sum(b.values())
            out.append(
                {
                    "category_order": ord_,
                    "key": key,
                    "label": lbl,
                    "has_reconcil_split": has_reconcil,
                    **b,
                    "total_orgs": tot,
                }
            )
        return out
    finally:
        src.close()


_DEFAULT_MATRIX_HISTORY_PATH = Path(__file__).resolve().parents[1] / "data" / "quality_priority_matrix_history.json"

_MATRIX_HISTORY_OPTIONAL_INT_COLS: Tuple[str, ...] = (
    "reconcil_below_50k_pairs",
    "reconcil_account_asymmetry_pairs",
    "reconcil_cross_entity_pairs",
    "reconcil_amount_mismatch",
    "reconcil_omission_suspect",
    "reconcil_undigitized",
    "reconcil_counterparty_missing",
    "unlisted_actionable_orgs",
    "unlisted_non_actionable_orgs",
)


def _opt_int(val: Any) -> Optional[int]:
    return int(val) if val is not None else None


def _strip_latest_suffix(label: str) -> str:
    return re.sub(r"\s*[\(（]最新[\)）]\s*$", "", str(label or "")).strip()


def _matrix_rows_fingerprint(rows: Sequence[Dict[str, Any]]) -> Tuple[Tuple[Any, ...], ...]:
    return tuple(
        sorted(
            (
                int(r["priority_rank"]),
                int(r["total_orgs"]),
                int(r["digitized_orgs"]),
                int(r["matched_orgs"]),
                int(r.get("source_error_orgs") or 0),
                int(r["adjusting_orgs"]),
                int(r.get("reconcil_total_pairs") or 0),
                int(r.get("reconcil_matched_pairs") or 0),
                int(r["reconcil_actionable_pairs"]),
                _opt_int(r.get("reconcil_below_50k_pairs")),
                _opt_int(r.get("reconcil_account_asymmetry_pairs")),
                _opt_int(r.get("reconcil_cross_entity_pairs")),
                _opt_int(r.get("reconcil_amount_mismatch")),
                _opt_int(r.get("reconcil_omission_suspect")),
                _opt_int(r.get("reconcil_undigitized")),
                _opt_int(r.get("reconcil_counterparty_missing")),
                _opt_int(r.get("unlisted_actionable_orgs")),
                _opt_int(r.get("unlisted_non_actionable_orgs")),
            )
            for r in rows
        )
    )


def _round_rate_pct(num: int, den: int) -> float:
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


def populate_public_quality_priority_matrix_history(
    dst_conn: sqlite3.Connection,
    fiscal_year: str = "R7",
    *,
    core_db_path: Optional[str] = None,
    history_path: Optional[Path] = None,
    auto_append: bool = True,
) -> int:
    """Populate quality_priority_matrix_history and quality_mece_history in public.db from SSoT JSON."""
    fy = keys.fiscal_year_code(fiscal_year)
    with dst_conn:
        dst_conn.execute(_QUALITY_PRIORITY_MATRIX_HISTORY_TABLE_DDL)
        _ensure_column(dst_conn, "quality_priority_matrix_history", "source_error_orgs", "INTEGER NOT NULL DEFAULT 0")
        for col in _MATRIX_HISTORY_OPTIONAL_INT_COLS:
            _ensure_column(dst_conn, "quality_priority_matrix_history", col, "INTEGER")
        dst_conn.execute("DELETE FROM quality_priority_matrix_history WHERE fiscal_year = ?", (fy,))
        dst_conn.execute(_QUALITY_MECE_HISTORY_TABLE_DDL)
        _ensure_column(dst_conn, "quality_mece_history", "source_error", "INTEGER NOT NULL DEFAULT 0")
        dst_conn.execute("DELETE FROM quality_mece_history WHERE fiscal_year = ?", (fy,))

    hpath = Path(history_path) if history_path is not None else _DEFAULT_MATRIX_HISTORY_PATH
    data: Dict[str, Any] = {"version": 1, "snapshots": []}
    if hpath.is_file():
        loaded = json.loads(hpath.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("snapshots"), list):
            data = loaded

    snapshots: List[Dict[str, Any]] = list(data.get("snapshots", []))
    fy_snaps = [s for s in snapshots if str(s.get("fiscal_year") or "R7") == fy]

    # Read current quality_priority_matrix rows from dst_conn
    has_pm = bool(
        dst_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quality_priority_matrix'"
        ).fetchone()
    )
    current_rows: List[Dict[str, Any]] = []
    if has_pm:
        pm_cols = {str(r[1]) for r in dst_conn.execute("PRAGMA table_info(quality_priority_matrix)").fetchall()}
        se_sel = "source_error_orgs" if "source_error_orgs" in pm_cols else "0"
        opt_sels = [col if col in pm_cols else f"NULL AS {col}" for col in _MATRIX_HISTORY_OPTIONAL_INT_COLS]
        pm_raw = dst_conn.execute(
            f"""
            SELECT priority_rank, attr_key, attr_label,
                   total_orgs, zero_excluded_orgs, undigitized_orgs, digitized_orgs,
                   matched_orgs, {se_sel}, adjusting_orgs,
                   reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
                   {', '.join(opt_sels)}
            FROM quality_priority_matrix
            WHERE fiscal_year = ?
            ORDER BY priority_rank
            """,
            (fy,),
        ).fetchall()
        for r in pm_raw:
            tot = int(r[3] or 0)
            zero_ex = int(r[4]) if r[4] is not None else None
            undig = int(r[5] or 0)
            dig = int(r[6] or 0)
            mat = int(r[7] or 0)
            se = int(r[8] or 0)
            adj = int(r[9] or 0)
            cov_num = dig + (zero_ex if zero_ex is not None else 0)
            row_dict: Dict[str, Any] = {
                "priority_rank": int(r[0]),
                "key": str(r[1]),
                "label": str(r[2]),
                "total_orgs": tot,
                "zero_excluded_orgs": zero_ex,
                "undigitized_orgs": undig,
                "coverage_rate": _round_rate_pct(cov_num, tot),
                "digitized_orgs": dig,
                "matched_orgs": mat,
                "source_error_orgs": se,
                "adjusting_orgs": adj,
                "adjusting_rate": _round_rate_pct(adj, dig),
                "reconcil_total_pairs": int(r[10] or 0),
                "reconcil_matched_pairs": int(r[11] or 0),
                "reconcil_actionable_pairs": int(r[12] or 0),
            }
            for idx_opt, col in enumerate(_MATRIX_HISTORY_OPTIONAL_INT_COLS):
                row_dict[col] = _opt_int(r[13 + idx_opt])
            current_rows.append(row_dict)

    live_mece_rows: List[Dict[str, Any]] = []
    if core_db_path:
        live_mece_rows = _compute_live_mece_rows(dst_conn, core_db_path, fy)

    def _normalize_fy_latest_labels() -> None:
        fy_indices = [idx for idx, s in enumerate(snapshots) if str(s.get("fiscal_year") or "R7") == fy]
        for idx in fy_indices[:-1]:
            lbl = str(snapshots[idx].get("label") or "")
            cleaned = _strip_latest_suffix(lbl)
            if cleaned != lbl:
                snapshots[idx]["label"] = cleaned

    if auto_append and current_rows:
        cur_fp = _matrix_rows_fingerprint(current_rows)
        latest_fp = _matrix_rows_fingerprint(fy_snaps[-1].get("rows", [])) if fy_snaps else None
        if cur_fp != latest_fp:
            now_jst = datetime.now(timezone(timedelta(hours=9)))
            today_iso = now_jst.strftime("%Y-%m-%d")
            snap_id = f"{today_iso}_auto"
            snap_label = f"{now_jst.month}/{now_jst.day} (最新)"
            new_snap: Dict[str, Any] = {
                "snapshot_id": snap_id,
                "recorded_at": today_iso,
                "label": snap_label,
                "fiscal_year": fy,
                "rows": current_rows,
            }
            if live_mece_rows:
                new_snap["mece_rows"] = live_mece_rows
            replaced = False
            for idx, existing in enumerate(snapshots):
                if str(existing.get("snapshot_id")) == snap_id and str(existing.get("fiscal_year") or "R7") == fy:
                    snapshots[idx] = new_snap
                    replaced = True
                    break
            if not replaced:
                snapshots.append(new_snap)
            _normalize_fy_latest_labels()
            data["snapshots"] = snapshots
            _atomic_write_text(str(hpath), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            fy_snaps = [s for s in snapshots if str(s.get("fiscal_year") or "R7") == fy]
        elif live_mece_rows and fy_snaps and not fy_snaps[-1].get("mece_rows"):
            fy_snaps[-1]["mece_rows"] = live_mece_rows
            _normalize_fy_latest_labels()
            data["snapshots"] = snapshots
            _atomic_write_text(str(hpath), json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    insert_rows: List[Tuple[Any, ...]] = []
    mece_insert_rows: List[Tuple[Any, ...]] = []
    last_order_idx = len(fy_snaps) - 1
    for order_idx, snap in enumerate(fy_snaps):
        snap_id = str(snap.get("snapshot_id") or f"snap_{order_idx}")
        rec_at = str(snap.get("recorded_at") or "")
        snap_label = str(snap.get("label") or rec_at or snap_id)
        if order_idx < last_order_idx:
            snap_label = _strip_latest_suffix(snap_label)
        for row in snap.get("rows", []):
            insert_rows.append(
                (
                    fy,
                    order_idx,
                    snap_id,
                    rec_at,
                    snap_label,
                    int(row["priority_rank"]),
                    str(row.get("key") or ""),
                    str(row.get("label") or ""),
                    int(row.get("total_orgs") or 0),
                    int(row["zero_excluded_orgs"]) if row.get("zero_excluded_orgs") is not None else None,
                    int(row.get("undigitized_orgs") or 0),
                    float(row.get("coverage_rate") or 0.0),
                    int(row.get("digitized_orgs") or 0),
                    int(row.get("matched_orgs") or 0),
                    int(row.get("source_error_orgs") or 0),
                    int(row.get("adjusting_orgs") or 0),
                    float(row.get("adjusting_rate") or 0.0),
                    int(row.get("reconcil_total_pairs") or 0),
                    int(row.get("reconcil_matched_pairs") or 0),
                    int(row.get("reconcil_actionable_pairs") or 0),
                    *(_opt_int(row.get(col)) for col in _MATRIX_HISTORY_OPTIONAL_INT_COLS),
                )
            )
        for mr in snap.get("mece_rows", []):
            mece_insert_rows.append(
                (
                    fy,
                    order_idx,
                    snap_id,
                    rec_at,
                    snap_label,
                    int(mr["category_order"]),
                    str(mr.get("key") or ""),
                    str(mr.get("label") or ""),
                    1 if mr.get("has_reconcil_split") else 0,
                    int(mr.get("verified_full") or 0),
                    int(mr.get("matched_no_unmatch") or 0),
                    int(mr.get("matched_has_unmatch") or 0),
                    int(mr.get("source_error") or 0),
                    int(mr.get("adjusting") or 0),
                    int(mr.get("zero_excluded") or 0),
                    int(mr.get("undigitized") or 0),
                    int(mr.get("total_orgs") or 0),
                )
            )

    if insert_rows:
        with dst_conn:
            dst_conn.executemany(
                """
                INSERT OR REPLACE INTO quality_priority_matrix_history (
                    fiscal_year, snapshot_order, snapshot_id, recorded_at, snapshot_label,
                    priority_rank, attr_key, attr_label,
                    total_orgs, zero_excluded_orgs, undigitized_orgs, coverage_rate,
                    digitized_orgs, matched_orgs, source_error_orgs, adjusting_orgs, adjusting_rate,
                    reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
                    reconcil_below_50k_pairs, reconcil_account_asymmetry_pairs,
                    reconcil_cross_entity_pairs, reconcil_amount_mismatch,
                    reconcil_omission_suspect, reconcil_undigitized,
                    reconcil_counterparty_missing,
                    unlisted_actionable_orgs, unlisted_non_actionable_orgs
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                insert_rows,
            )
    if mece_insert_rows:
        with dst_conn:
            dst_conn.executemany(
                """
                INSERT OR REPLACE INTO quality_mece_history (
                    fiscal_year, snapshot_order, snapshot_id, recorded_at, snapshot_label,
                    category_order, category_key, category_label, has_reconcil_split,
                    verified_full, matched_no_unmatch, matched_has_unmatch,
                    source_error, adjusting, zero_excluded, undigitized, total_orgs
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                mece_insert_rows,
            )
    return len(insert_rows)


def export_public_db(
    core_db_path: str,
    out_db_path: str,
    *,
    auto_append_history: Optional[bool] = None,
) -> Dict[str, Any]:
    """Export anonymized v_public_* views from SSoT base.db into a standalone public SQLite DB atomically."""
    if not os.path.exists(core_db_path):
        raise FileNotFoundError(f"SSoT core DB not found: {core_db_path}")

    if auto_append_history is None:
        from . import paths as _paths

        default_pub = os.path.abspath(str(_paths.get_default_public_db()))
        effective_auto_append = os.path.abspath(out_db_path) == default_pub
    else:
        effective_auto_append = bool(auto_append_history)

    tmp_path = f"{out_db_path}.tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)

    src = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    dst = sqlite3.connect(tmp_path, timeout=60.0)
    counts: Dict[str, int] = {}
    try:
        dst.execute("PRAGMA journal_mode = OFF;")
        dst.execute("PRAGMA synchronous = OFF;")
        dst.execute("PRAGMA cache_size = -131072;")
        dst.execute("PRAGMA temp_store = MEMORY;")
        dst.executescript(PUBLIC_DB_TABLES_DDL)

        with dst:
            for view_name, table_name in _EXPORT_TABLE_MAP:
                cols = [str(r[1]) for r in dst.execute(f"PRAGMA table_info({table_name})").fetchall()]
                col_list = ", ".join(cols)
                placeholders = ", ".join("?" for _ in cols)
                insert_sql = f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders})"

                cur = src.execute(f"SELECT {col_list} FROM {view_name}")
                total = 0
                while True:
                    batch = cur.fetchmany(10000)
                    if not batch:
                        break
                    dst.executemany(insert_sql, batch)
                    total += len(batch)
                counts[table_name] = total

        counts["pdf_coverage"] = populate_public_pdf_coverage(dst, core_db_path)
        counts["quality_org_coverage"] = populate_public_quality_org_coverage(dst, core_db_path)
        counts["quality_priority_matrix"] = populate_public_quality_priority_matrix(dst, core_db_path)
        counts["quality_priority_matrix_history"] = populate_public_quality_priority_matrix_history(
            dst,
            fiscal_year="R7",
            core_db_path=core_db_path,
            auto_append=effective_auto_append,
        )
        from .dining_venues import populate_public_dining_venues
        counts["dining_venues"] = populate_public_dining_venues(dst, core_db_path)
        dst.executescript(PUBLIC_DB_INDEXES_DDL)
    finally:
        dst.close()
        src.close()

    _safe_replace(tmp_path, out_db_path)
    return {
        "out_db_path": out_db_path,
        "bytes": os.path.getsize(out_db_path),
        "counts": counts,
    }


def _fiscal_year_sort_key(fy_code: str) -> Tuple[int, str]:
    m = re.search(r"(\d+)", str(fy_code or ""))
    return (int(m.group(1)) if m else 0, str(fy_code or ""))


def export_summary_js(
    core_db_path: str,
    out_js_path: str,
    fiscal_years: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Export window.SEIJISHIKIN_DATA JS directly from SSoT base.db v_public_* views (national + 47 prefectures, excluding party HQ)."""
    if not os.path.exists(core_db_path):
        raise FileNotFoundError(f"SSoT core DB not found: {core_db_path}")

    target_fys: Optional[Set[str]] = None
    if fiscal_years is not None:
        target_fys = {keys.fiscal_year_code(fy) for fy in fiscal_years if str(fy or "").strip()}

    conn = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    conn.row_factory = sqlite3.Row
    try:
        existing_tables = {
            str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        use_pub_tables = {
            "reports",
            "organizations",
            "org_politician_links",
            "politicians",
            "org_party_links",
        }.issubset(existing_tables)
        t_rep = "reports" if use_pub_tables else "v_public_reports"
        t_org = "organizations" if use_pub_tables else "v_public_organizations"
        t_opl = "org_politician_links" if use_pub_tables else "v_public_org_politician_links"
        t_pol = "politicians" if use_pub_tables else "v_public_politicians"
        t_pl = "org_party_links" if use_pub_tables else "v_public_org_party_links"
        rows = conn.execute(
            f"""
            SELECT
                r.report_uid,
                r.fiscal_year,
                r.fiscal_year_label,
                r.income_current_year,
                r.total_expense,
                r.verified_status,
                r.source_pdf_name,
                r.pdf_url,
                o.unique_entity_id AS org_uid,
                o.org_name,
                o.org_category,
                o.pref_code,
                p.diet_member_id
            FROM {t_rep} r
            JOIN {t_org} o ON o.unique_entity_id = r.org_unique_entity_id
            JOIN {t_opl} opl
              ON opl.org_unique_entity_id = o.unique_entity_id
             AND (opl.fiscal_year = r.fiscal_year OR opl.fiscal_year = '')
            JOIN {t_pol} p ON p.unique_entity_id = opl.politician_unique_entity_id
            WHERE COALESCE(p.diet_member_id, '') != ''
              AND COALESCE(NULLIF(p.incumbency_status, ''), 'incumbent') = 'incumbent'
              AND o.org_category != '政党'
              AND NOT EXISTS (
                  SELECT 1
                  FROM {t_pl} pl
                  WHERE pl.org_unique_entity_id = o.unique_entity_id
                    AND pl.is_headquarters = 1
              )
            ORDER BY r.fiscal_year DESC, p.diet_member_id ASC, o.pref_code ASC, o.org_name ASC, r.report_uid ASC
            """
        ).fetchall()
    finally:
        conn.close()

    by_fy_member_rows: Dict[str, Dict[str, List[Tuple[str, Dict[str, Any]]]]] = {}
    seen_keys: Set[Tuple[str, str, str, int]] = set()
    fy_labels: Dict[str, str] = {}

    for r in rows:
        fy_code = keys.fiscal_year_code(str(r["fiscal_year"] or ""))
        if target_fys is not None and fy_code not in target_fys:
            continue
        mid = str(r["diet_member_id"] or "").strip()
        org_uid = str(r["org_uid"] or "").strip()
        rep_uid = int(r["report_uid"])
        dedup_key = (fy_code, mid, org_uid, rep_uid)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        fy_labels[fy_code] = str(r["fiscal_year_label"] or "").strip() or keys.fiscal_year_label(fy_code)
        raw_url = str(r["pdf_url"] or "").strip()
        safe_url = raw_url if raw_url.startswith(("http://", "https://")) else ""
        org_entry = {
            "org_name": str(r["org_name"] or ""),
            "pref_code": str(r["pref_code"] or "00"),
            "org_category": str(r["org_category"] or ""),
            "income": int(r["income_current_year"] or 0),
            "expenditure": int(r["total_expense"] or 0),
            "verified": str(r["verified_status"] or ""),
            "pdf_filename": str(r["source_pdf_name"] or ""),
            "source_url": safe_url,
        }
        by_fy_member_rows.setdefault(fy_code, {}).setdefault(mid, []).append((org_uid, org_entry))

    if not by_fy_member_rows:
        fallback_fy = sorted(target_fys, key=_fiscal_year_sort_key, reverse=True)[0] if target_fys else "R7"
        by_fy_member_rows[fallback_fy] = {}
        fy_labels[fallback_fy] = keys.fiscal_year_label(fallback_fy)

    jst = timezone(timedelta(hours=9))
    now_iso = datetime.now(jst).isoformat(timespec="seconds")
    ordered_fys = sorted(by_fy_member_rows.keys(), key=_fiscal_year_sort_key, reverse=True)

    years_map: Dict[str, Dict[str, Any]] = {}
    available_years: List[str] = []
    for fy_code in ordered_fys:
        fy_label = fy_labels[fy_code]
        available_years.append(fy_label)
        member_rows = by_fy_member_rows[fy_code]
        by_member_id: Dict[str, Dict[str, Any]] = {}
        distinct_orgs: Set[str] = set()
        for mid in sorted(member_rows.keys()):
            items = member_rows[mid]
            orgs_out: List[Dict[str, Any]] = []
            tot_inc = 0
            tot_exp = 0
            for org_uid, org_entry in items:
                distinct_orgs.add(org_uid)
                orgs_out.append(org_entry)
                tot_inc += int(org_entry["income"])
                tot_exp += int(org_entry["expenditure"])
            by_member_id[mid] = {
                "total_income": tot_inc,
                "total_expenditure": tot_exp,
                "org_count": len(orgs_out),
                "orgs": orgs_out,
            }

        years_map[fy_label] = {
            "fiscal_year": fy_label,
            "short_label": fy_code,
            "release_id": "",
            "source": f"総務省および都道府県選挙管理委員会公表 政治資金収支報告書（{fy_label}分・基本DB正本出力）",
            "source_url": "",
            "note": "総務省および都道府県選挙管理委員会公表の政治資金収支報告書（政党本部を除く関係政治団体）に基づく集計です。",
            "last_updated": now_iso,
            "matched_member_count": len(by_member_id),
            "matched_org_count": len(distinct_orgs),
            "by_member_id": by_member_id,
        }

    default_label = available_years[0]
    default_block = years_map[default_label]
    payload: Dict[str, Any] = {
        "default_year": default_label,
        "available_years": available_years,
        "fiscal_year": default_block["fiscal_year"],
        "short_label": default_block["short_label"],
        "release_id": default_block["release_id"],
        "source": default_block["source"],
        "source_url": default_block["source_url"],
        "note": default_block["note"],
        "last_updated": now_iso,
        "matched_member_count": default_block["matched_member_count"],
        "matched_org_count": default_block["matched_org_count"],
        "by_member_id": default_block["by_member_id"],
        "years": years_map,
    }

    js_body = "window.SEIJISHIKIN_DATA = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"
    _atomic_write_text(out_js_path, js_body, encoding="utf-8", newline="\n")

    return {
        "available_years": available_years,
        "default_year": default_label,
        "matched_member_count": default_block["matched_member_count"],
        "matched_org_count": default_block["matched_org_count"],
        "out_js_path": out_js_path,
        "bytes": os.path.getsize(out_js_path),
    }


def audit_ssot_and_public_db(
    core_db_path: str,
    public_db_path: str,
    pre_entity_ids: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Run all Stage 2 privacy, key-integrity, R7-only, non-reallocation, and HQ audits."""
    core = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    pub = sqlite3.connect(f"file:{os.path.abspath(public_db_path)}?mode=ro", uri=True, timeout=60.0)
    try:
        # 1. Public DB must omit sensitive columns and raw internal entity_id columns
        pub_tables = [r[0] for r in pub.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for tbl in pub_tables:
            cols = {c[1] for c in pub.execute(f"PRAGMA table_info({tbl})").fetchall()}
            leaked = cols & _SENSITIVE_COLUMNS
            if leaked:
                raise AssertionError(f"[AUDIT-FAIL] Forbidden sensitive/raw column(s) in public.db {tbl}: {sorted(leaked)}")

        # 2. Individual rows must not leak office_address
        indiv_inc_addr = int(
            pub.execute(
                "SELECT COUNT(*) FROM income_lines WHERE donor_type='個人' AND TRIM(COALESCE(office_address,''))!=''"
            ).fetchone()[0]
        )
        indiv_exp_addr = int(
            pub.execute(
                "SELECT COUNT(*) FROM expense_lines WHERE recipient_type='個人' AND TRIM(COALESCE(office_address,''))!=''"
            ).fetchone()[0]
        )
        if indiv_inc_addr > 0 or indiv_exp_addr > 0:
            raise AssertionError(
                f"[AUDIT-FAIL] Non-empty office_address on individuals in public.db: inc={indiv_inc_addr}, exp={indiv_exp_addr}"
            )

        # 3. MECE 4 org_category check in core & public (Track [DP-FM-MECE-Org-Category])
        ph_cat = ",".join("?" for _ in MECE_4_ORG_CATEGORIES)
        non_std_core = int(
            core.execute(
                f"SELECT COUNT(*) FROM core_organizations WHERE org_category NOT IN ({ph_cat})",
                tuple(MECE_4_ORG_CATEGORIES),
            ).fetchone()[0]
        )
        non_std_pub = int(
            pub.execute(
                f"SELECT COUNT(*) FROM organizations WHERE org_category NOT IN ({ph_cat})",
                tuple(MECE_4_ORG_CATEGORIES),
            ).fetchone()[0]
        )
        if non_std_core > 0 or non_std_pub > 0:
            raise AssertionError(f"[AUDIT-FAIL] Non-MECE org_category: core={non_std_core}, pub={non_std_pub}")

        # 4. pdf_url integrity (never leak local paths)
        for label, c_chk, tbl in (("core", core, "core_reports"), ("public", pub, "reports")):
            leaked_url = int(
                c_chk.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE COALESCE(pdf_url,'') <> '' AND pdf_url NOT LIKE 'http%'"
                ).fetchone()[0]
            )
            if leaked_url > 0:
                raise AssertionError(f"[AUDIT-FAIL] Local path leaked into {label}.{tbl}.pdf_url: {leaked_url}")

        # 5. R6 discarded: public.db reports must contain only R7
        non_r7_rep = int(pub.execute("SELECT COUNT(*) FROM reports WHERE fiscal_year != 'R7'").fetchone()[0])
        if non_r7_rep > 0:
            raise AssertionError(f"[AUDIT-FAIL] Unexpected non-R7 rows in public.db reports: {non_r7_rep}")

        # 6. Zero empty/invalid counterparty entity_id on non-aggregate lines in core & public
        for tbl, col in (("core_income_lines", "donor_entity_id"), ("core_expense_lines", "payee_entity_id")):
            bad = 0
            for (eid,) in core.execute(f"SELECT DISTINCT {col} FROM {tbl} WHERE is_other_aggregate = 0").fetchall():
                if not eid or not is_valid_entity_id(str(eid)):
                    bad += 1
            if bad > 0:
                raise AssertionError(f"[AUDIT-FAIL] {tbl}.{col} has {bad} empty/invalid entity_id value(s) (non-aggregate)")

        for tbl, col in (("income_lines", "donor_unique_entity_id"), ("expense_lines", "payee_unique_entity_id")):
            bad_pub = int(
                pub.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE is_other_aggregate = 0 AND TRIM(COALESCE({col},'')) = ''"
                ).fetchone()[0]
            )
            if bad_pub > 0:
                raise AssertionError(f"[AUDIT-FAIL] public.{tbl}.{col} has {bad_pub} empty unique_entity_id rows")

        # 7. All entities clustered 1-hop & no existing entity_id lost/reallocated
        unclustered = int(
            core.execute(
                "SELECT COUNT(*) FROM entities e LEFT JOIN entity_clusters c ON c.entity_id = e.entity_id WHERE c.entity_id IS NULL"
            ).fetchone()[0]
        )
        if unclustered > 0:
            raise AssertionError(f"[AUDIT-FAIL] {unclustered} entities missing from entity_clusters")

        chained_clusters = int(
            core.execute(
                """
                SELECT COUNT(*) FROM entity_clusters c
                WHERE c.unique_entity_id IN (SELECT old_unique_entity_id FROM unique_entity_redirects)
                """
            ).fetchone()[0]
        )
        if chained_clusters > 0:
            raise AssertionError(f"[AUDIT-FAIL] {chained_clusters} entity_clusters rows still point to redirected IDs")

        if pre_entity_ids:
            post_ids = {r[0] for r in core.execute("SELECT entity_id FROM entities").fetchall()}
            lost = pre_entity_ids - post_ids
            if lost:
                raise AssertionError(f"[AUDIT-FAIL] {len(lost)} pre-existing entity_ids were lost/reallocated!")

        # 8. Multi-filed-org cluster invariant: no two distinct org_entity_ids with reports in the same FY
        #    may share the same unique_entity_id (excluding party HQ / 国民政治協会).
        multi_filed_violations = core.execute(
            """
            SELECT ec.unique_entity_id, r.fiscal_year,
                   COUNT(DISTINCT r.org_entity_id) AS eid_cnt,
                   GROUP_CONCAT(DISTINCT o.org_name) AS org_names
              FROM core_reports r
              JOIN entity_clusters ec ON ec.entity_id = r.org_entity_id
              JOIN core_organizations o ON o.entity_id = r.org_entity_id
             WHERE o.org_category != '政党'
               AND o.org_name != '一般財団法人国民政治協会'
               AND NOT EXISTS (
                   SELECT 1 FROM core_org_party_links pl
                    WHERE pl.org_entity_id = o.entity_id AND pl.is_headquarters = 1
               )
             GROUP BY ec.unique_entity_id, r.fiscal_year
            HAVING eid_cnt > 1
            """
        ).fetchall()
        if multi_filed_violations:
            sample = "; ".join(f"{r[0]}({r[1]}):{r[3]}" for r in multi_filed_violations[:5])
            raise AssertionError(
                f"[AUDIT-FAIL] {len(multi_filed_violations)} unique_entity_id cluster(s) merge distinct filed orgs in same FY: {sample}"
            )

        dup_org_rep_rows = pub.execute(
            """
            SELECT r.org_unique_entity_id, r.fiscal_year, COUNT(*) AS cnt, o.org_name
              FROM reports r
              JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
             GROUP BY r.org_unique_entity_id, r.fiscal_year
            HAVING cnt > 1
            """
        ).fetchall()

        # 9. Party HQ diagnostics
        hq_rows = core.execute(
            """
            SELECT p.party_name, o.org_name, o.org_category, r.report_uid,
                   r.total_income, r.total_expense, l.is_headquarters
              FROM core_org_party_links l
              JOIN core_parties p ON p.entity_id = l.party_entity_id
              JOIN core_organizations o ON o.entity_id = l.org_entity_id
              LEFT JOIN core_reports r ON r.org_entity_id = o.entity_id
             WHERE l.is_headquarters = 1
             ORDER BY p.party_name
            """
        ).fetchall()

        inc_tot = core.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM core_income_lines").fetchone()
        exp_tot = core.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM core_expense_lines").fetchone()
        rep_cnt = int(core.execute("SELECT COUNT(*) FROM core_reports").fetchone()[0])
        summary_discrepancy = compute_summary_discrepancy_metrics(pub)

        return {
            "core_db_size_mb": round(os.path.getsize(core_db_path) / (1024 * 1024), 2),
            "public_db_size_mb": round(os.path.getsize(public_db_path) / (1024 * 1024), 2),
            "core_reports": rep_cnt,
            "core_income_lines": int(inc_tot[0]),
            "core_income_sum": int(inc_tot[1]),
            "core_expense_lines": int(exp_tot[0]),
            "core_expense_sum": int(exp_tot[1]),
            "public_reports": int(pub.execute("SELECT COUNT(*) FROM reports").fetchone()[0]),
            "public_entities": int(pub.execute("SELECT COUNT(*) FROM entities").fetchone()[0]),
            "public_income_lines": int(pub.execute("SELECT COUNT(*) FROM income_lines").fetchone()[0]),
            "public_expense_lines": int(pub.execute("SELECT COUNT(*) FROM expense_lines").fetchone()[0]),
            "summary_discrepancy": summary_discrepancy,
            "multi_filed_org_cluster_violations": 0,
            "duplicate_org_reports_in_fy": len(dup_org_rep_rows),
            "hq_links_count": len(hq_rows),
            "hq_summary": [
                {
                    "party": r[0],
                    "org_name": r[1],
                    "org_category": r[2],
                    "report_uid": r[3],
                    "total_income": r[4],
                    "total_expense": r[5],
                }
                for r in hq_rows
            ],
        }
    finally:
        pub.close()
        core.close()


AMOUNT_DISCREPANCY_BUCKETS: Tuple[str, ...] = (
    "100億円以上",
    "10億～100億円未満",
    "1億～10億円未満",
    "1,000万～1億円未満",
    "100万～1,000万円未満",
    "10万～100万円未満",
    "10万円未満",
    "0円完全一致",
)

RATIO_DISCREPANCY_BUCKETS: Tuple[str, ...] = (
    "1000倍～以上",
    "100倍～1000倍未満",
    "10倍～100倍未満",
    "100%～10倍未満",
    "10%～100%未満",
    "1%～10%未満",
    "1%未満",
    "0%完全一致",
)

_INCOME_BREAKDOWN_COLS: Tuple[str, ...] = (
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


def _classify_amount_bucket(diff: int) -> str:
    if diff == 0:
        return "0円完全一致"
    if diff >= 10_000_000_000:
        return "100億円以上"
    if diff >= 1_000_000_000:
        return "10億～100億円未満"
    if diff >= 100_000_000:
        return "1億～10億円未満"
    if diff >= 10_000_000:
        return "1,000万～1億円未満"
    if diff >= 1_000_000:
        return "100万～1,000万円未満"
    if diff >= 100_000:
        return "10万～100万円未満"
    return "10万円未満"


def _classify_ratio_bucket(rate: float) -> str:
    if rate == 0.0:
        return "0%完全一致"
    if rate >= 1000.0:
        return "1000倍～以上"
    if rate >= 100.0:
        return "100倍～1000倍未満"
    if rate >= 10.0:
        return "10倍～100倍未満"
    if rate >= 1.0:
        return "100%～10倍未満"
    if rate >= 0.10:
        return "10%～100%未満"
    if rate >= 0.01:
        return "1%～10%未満"
    return "1%未満"


def _calc_discrepancy_ratio(total_val: int, breakdown_sum: int) -> float:
    diff = abs(total_val - breakdown_sum)
    if diff == 0:
        return 0.0
    if total_val <= 0:
        return math.inf
    return diff / float(total_val)


def compute_summary_discrepancy_metrics(pub_conn: sqlite3.Connection) -> Dict[str, Any]:
    """Compute summary vs breakdown discrepancy amount & ratio range distributions from reports table."""
    cols = {str(r[1]) for r in pub_conn.execute("PRAGMA table_info(reports)").fetchall()}
    avail_inc = [c for c in _INCOME_BREAKDOWN_COLS if c in cols]
    has_ord = "ordinary_expense_total" in cols
    has_pol = "political_expense_total" in cols

    sel_cols = ["income_current_year", "total_expense"] + avail_inc
    if has_ord:
        sel_cols.append("ordinary_expense_total")
    if has_pol:
        sel_cols.append("political_expense_total")

    rows = pub_conn.execute(f"SELECT {', '.join(sel_cols)} FROM reports").fetchall()

    amt_counts = {axis: {k: 0 for k in AMOUNT_DISCREPANCY_BUCKETS} for axis in ("max", "inc", "exp")}
    ratio_counts = {axis: {k: 0 for k in RATIO_DISCREPANCY_BUCKETS} for axis in ("max", "inc", "exp")}
    inf_counts = {"max": 0, "inc": 0, "exp": 0}
    eq_100pct_counts = {"max": 0, "inc": 0, "exp": 0}
    exact_zero = 0
    inc_mismatch = 0
    exp_mismatch = 0
    max_diff_yen = 0

    for row in rows:
        ic = int(row[0] or 0)
        et = int(row[1] or 0)
        offset = 2
        ib = sum(int(row[offset + i] or 0) for i in range(len(avail_inc)))
        offset += len(avail_inc)
        eb_ord = int(row[offset] or 0) if has_ord else 0
        if has_ord:
            offset += 1
        eb_pol = int(row[offset] or 0) if has_pol else 0
        eb = eb_ord + eb_pol

        inc_diff = abs(ic - ib)
        exp_diff = abs(et - eb)
        max_diff = max(inc_diff, exp_diff)
        if max_diff > max_diff_yen:
            max_diff_yen = max_diff
        if inc_diff > 0:
            inc_mismatch += 1
        if exp_diff > 0:
            exp_mismatch += 1
        if max_diff == 0:
            exact_zero += 1

        ir = _calc_discrepancy_ratio(ic, ib)
        er = _calc_discrepancy_ratio(et, eb)
        mr = max(ir, er)

        for axis, d_val, r_val in (("max", max_diff, mr), ("inc", inc_diff, ir), ("exp", exp_diff, er)):
            amt_counts[axis][_classify_amount_bucket(d_val)] += 1
            ratio_counts[axis][_classify_ratio_bucket(r_val)] += 1
            if math.isinf(r_val):
                inf_counts[axis] += 1
            elif r_val == 1.0:
                eq_100pct_counts[axis] += 1

    total_reports = len(rows)
    return {
        "total_reports": total_reports,
        "exact_zero": exact_zero,
        "either_mismatch": total_reports - exact_zero,
        "inc_mismatch": inc_mismatch,
        "exp_mismatch": exp_mismatch,
        "max_diff_yen": max_diff_yen,
        "amount_ranges": amt_counts,
        "ratio_ranges": {
            **ratio_counts,
            "inf_count": inf_counts,
            "eq_100pct_count": eq_100pct_counts,
        },
    }


def export_party_colors_js(
    out_js_path: str,
    palette_path: Optional[str] = None,
) -> Dict[str, Any]:
    """[DP] 政党別カラー定義 JSON SSoT から [GI] 向け party_colors.js をアトミック生成する。"""
    source_path = palette_path or DEFAULT_PARTY_COLORS_JSON
    color_map = load_party_colors(source_path)
    header = (
        "// 政党別カラーパレット（Data Platform 管理 SSoT から自動生成 / Giin 向け出力）\n"
        "// Python (json.loads) および ブラウザ (<script> / file://) の双方から参照するため、\n"
        "// 右辺は厳密な JSON オブジェクト形式を維持すること。\n"
    )
    js_body = f"{header}window.PARTY_COLOR_MAP = {json.dumps(color_map, ensure_ascii=False, indent=4)};\n"
    _atomic_write_text(out_js_path, js_body)
    return {
        "source_json": str(source_path),
        "out_js_path": str(out_js_path),
        "party_key_count": len(color_map),
        "bytes": os.path.getsize(out_js_path),
    }


def export_data_js(
    base_db_path: str,
    out_js_path: str,
) -> Dict[str, Any]:
    """[DP] Export window.DIET_DATA (data.js) atomically from base.db (base_diet_members + base_diet_meta)."""
    if not base_db_path or not os.path.exists(base_db_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required base.db not found: {base_db_path}")
    conn = sqlite3.connect(base_db_path, timeout=60.0)
    try:
        payload = load_diet_members_from_db(conn)
    finally:
        conn.close()
    members = payload.get("members") or []
    if not members:
        raise RuntimeError(f"[FAIL-FAST] base_diet_members is empty in base.db: {base_db_path}")
    js_body = f"window.DIET_DATA = {json.dumps(payload, ensure_ascii=False, indent=2)};\n"
    _atomic_write_text(out_js_path, js_body)
    return {
        "out_js_path": str(out_js_path),
        "member_count": len(members),
        "bytes": os.path.getsize(out_js_path),
    }


def export_member_name_db_json(
    base_db_path: str,
    out_json_path: str,
) -> Dict[str, Any]:
    """[DP] Export member_name_db.json atomically from base.db (base_diet_members + base_diet_member_aliases)."""
    if not base_db_path or not os.path.exists(base_db_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required base.db not found: {base_db_path}")
    conn = sqlite3.connect(base_db_path, timeout=60.0)
    try:
        db_obj = build_member_name_db_dict_from_db(conn)
    finally:
        conn.close()
    _atomic_write_text(out_json_path, json.dumps(db_obj, ensure_ascii=False, indent=2) + "\n")
    return {
        "out_json_path": str(out_json_path),
        "total_members": int(db_obj.get("total_members", 0)),
        "lookup_key_count": len(db_obj.get("lookup_index") or {}),
        "bytes": os.path.getsize(out_json_path),
    }


def _main(argv: Optional[Sequence[str]] = None) -> int:
    from .io_utils import configure_utf8_stdio
    configure_utf8_stdio()

    parser = argparse.ArgumentParser(description="Export SSoT outputs from base.db v_public_* views")
    parser.add_argument(
        "--base-db",
        default=DEFAULT_BASE_DB_PATH,
        help="Path to SSoT base.db",
    )
    parser.add_argument("--summary-js", default="", help="Output path for seijishikin_summary.js")
    parser.add_argument("--party-colors-js", default="", help="Output path for party_colors.js")
    parser.add_argument("--data-js", default="", help="Output path for data.js (window.DIET_DATA)")
    parser.add_argument("--member-name-db", default="", help="Output path for data/giin/member_name_db.json")
    parser.add_argument("--public-db", default="", help="Output path for political_funds_public.db")
    parser.add_argument(
        "--audit-discrepancy",
        action="store_true",
        help="Compute summary discrepancy amount and ratio range metrics from --public-db (or exported DB)",
    )
    parser.add_argument(
        "--fiscal-year",
        action="append",
        dest="fiscal_years",
        default=None,
        help="Optional fiscal year filter (e.g. R7). Omit for summary_js to export all years in base.db.",
    )
    args = parser.parse_args(argv)

    if not any((args.summary_js, args.party_colors_js, args.data_js, args.member_name_db, args.public_db, args.audit_discrepancy)):
        parser.error(
            "Specify at least one output or action: --summary-js, --party-colors-js, --data-js, --member-name-db, --public-db, or --audit-discrepancy"
        )

    results: Dict[str, Any] = {}
    export_only_public = args.public_db and (
        not args.audit_discrepancy
        or not os.path.exists(args.public_db)
        or any((args.summary_js, args.party_colors_js, args.data_js, args.member_name_db))
    )
    if export_only_public:
        results["public_db"] = export_public_db(args.base_db, args.public_db)
    js_db_source = args.public_db if (export_only_public and os.path.exists(args.public_db)) else args.base_db
    if args.summary_js:
        results["summary_js"] = export_summary_js(js_db_source, args.summary_js, fiscal_years=args.fiscal_years)
    if args.party_colors_js:
        results["party_colors_js"] = export_party_colors_js(args.party_colors_js)
    if args.data_js:
        results["data_js"] = export_data_js(args.base_db, args.data_js)
    if args.member_name_db:
        results["member_name_db"] = export_member_name_db_json(args.base_db, args.member_name_db)
    if args.audit_discrepancy:
        target_pub = args.public_db or str(pfdb.DEFAULT_PUBLIC_DB_PATH)
        if not os.path.exists(target_pub):
            raise FileNotFoundError(f"[FAIL-FAST] Required public DB not found for --audit-discrepancy: {target_pub}")
        pub_conn = sqlite3.connect(target_pub, timeout=30.0)
        try:
            results["summary_discrepancy"] = compute_summary_discrepancy_metrics(pub_conn)
        finally:
            pub_conn.close()

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
