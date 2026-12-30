# -*- coding: utf-8 -*-
"""Drop 227 (案A): A3 national links + Pillar 5 OCR visual repairs + non-pol/C1/選挙事務所! cleanup ($0.00).

Operations (idempotent, --dry-run default, chunked commits of 50, WAL):
  Part B: A3 visually confirmed pref_code='00' links (真政会/清流会/みどり会; 新風会 left untouched).
  Part C: Pillar 5 visually confirmed OCR repairs across form_15 / form_07 / form_05 / form_16.
  Part D: Clear stale `entity_id` links on active non-core_organizations `political_org` entities
          matching updated `is_explicit_non_political_corp_name()` or `is_local_assembly_group_name()`,
          and strip trailing `[!！]+` on `選挙事務所[!！]+`.
  Part E: Strict zero-reference active orphan sweep + fail-fast dangling audit.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    is_local_assembly_group_name,
)
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop226_ocr_feedback_and_horizontal import ALL_REF_TABLES, audit_dangling_form_entity_ids

CHUNK_SIZE = 50


def _norm_key(text: str, vtrans: Dict[int, int]) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).translate(vtrans)
    return re.sub(r"[\s\u3000・･\-ー()（）「」『』]", "", s)


def _flush(conn: sqlite3.Connection, pending: int, execute: bool) -> int:
    if execute and pending >= CHUNK_SIZE:
        conn.commit()
        return 0
    return pending


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _table_cols(conn: sqlite3.Connection, name: str) -> Set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({name})").fetchall()}


def _update_row(
    conn: sqlite3.Connection,
    tbl: str,
    rid: int,
    *,
    name_col: str,
    raw_col: Optional[str] = None,
    new_name: Optional[str] = None,
    new_amount: Optional[int] = None,
    new_entity_id: Optional[str] = "__KEEP__",
    new_donor_type: Optional[str] = None,
    vtrans: Dict[int, int],
    touched_eids: Set[str],
    execute: bool,
    stats: Dict[str, Any],
    stat_key: str,
    sample_label: str = "",
) -> int:
    if not _table_exists(conn, tbl):
        return 0
    cols = _table_cols(conn, tbl)
    sel_cols = [name_col, "entity_id"]
    if "amount" in cols:
        sel_cols.append("amount")
    if "donor_type" in cols:
        sel_cols.append("donor_type")
    row = conn.execute(f"SELECT {', '.join(sel_cols)} FROM {tbl} WHERE id=?", (rid,)).fetchone()
    if row is None:
        return 0
    cur_nm = row[0]
    cur_eid = row[1]
    cur_amt = row[2] if "amount" in cols else None
    cur_dt = row[3] if ("donor_type" in cols and "amount" in cols) else (row[2] if "donor_type" in cols else None)

    sets: List[str] = []
    vals: List[Any] = []
    if new_name is not None and str(cur_nm or "") != new_name:
        sets.append(f"{name_col} = ?")
        vals.append(new_name)
        if raw_col and raw_col in cols:
            sets.append(f"{raw_col} = ?")
            vals.append(new_name)
        if "name_entity_key" in cols:
            sets.append("name_entity_key = ?")
            vals.append(_norm_key(new_name, vtrans))
    if new_amount is not None and cur_amt != new_amount:
        sets.append("amount = ?")
        vals.append(new_amount)
    if new_donor_type is not None and "donor_type" in cols and str(cur_dt or "") != new_donor_type:
        sets.append("donor_type = ?")
        vals.append(new_donor_type)
    if new_entity_id != "__KEEP__":
        target_eid = new_entity_id
        if target_eid is not None:
            # Verify entity exists in entities table before linking
            if conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (target_eid,)).fetchone() is None:
                target_eid = None
        if (cur_eid or None) != target_eid:
            sets.append("entity_id = ?")
            vals.append(target_eid)
    elif sets:
        # Name changed and entity_id not explicitly supplied -> clear stale link
        if cur_eid:
            sets.append("entity_id = NULL")

    if not sets:
        return 0
    if cur_eid:
        touched_eids.add(str(cur_eid))
    stats[stat_key] += 1
    if len(stats["samples"]) < 60:
        stats["samples"].append(
            {"part": stat_key, "table": tbl, "id": rid, "old_name": cur_nm, "new_name": new_name, "old_amt": cur_amt, "new_amt": new_amount, "old_eid": cur_eid, "new_eid": None if new_entity_id == "__KEEP__" else new_entity_id, "label": sample_label}
        )
    if execute:
        vals.append(rid)
        conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id=?", vals)
        return 1
    return 0


def apply_drop227(conn: sqlite3.Connection, *, execute: bool = False) -> Dict[str, Any]:
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))

    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_clusters = "entity_clusters" in existing_tables
    touched_eids: Set[str] = set()
    pending = 0
    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "part_a_r4444_replaced": 0,
        "part_b_a3_links": 0,
        "part_c_ocr_updates": 0,
        "part_d_non_pol_or_c1_cleared": 0,
        "part_d_election_office_stripped": 0,
        "part_f_a3_ocr_fixes": 0,
        "deleted_zero_ref_entities": 0,
        "samples": [],
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    # ------------------------------------------------------------------
    # Part A: r4444 (自由民主党石巻市支部, Miyagi) attach R7 PDF & visually verified rows
    # ------------------------------------------------------------------
    r4444_pdf = Path(r"D:\dev\Giin\Reports\2025\2025_宮城県_自由民主党石巻市支部_070093_R7.pdf")
    r4444_sha = "68a91b724eb6ae7d8d00c2b7f1fe17b941c8b042738be517ccabaa6275f0c7d8"
    r4444_url = "https://www.pref.miyagi.jp/documents/66906/070093.pdf"
    if (
        r4444_pdf.is_file()
        and {"pdf_files", "base_reports", "form_01_cover", "form_02_summary", "form_04_loans", "form_05_grant_income", "form_13_expense_summary", "form_15_political_expenses", "form_20_oath"} <= existing_tables
    ):
        already = conn.execute(
            "SELECT file_id FROM pdf_files WHERE report_uid = 4444 AND file_hash = ?",
            (r4444_sha,),
        ).fetchone()
        if already is None:
            stats["part_a_r4444_replaced"] = 1
            if execute:
                now_iso = "2026-12-30T07:00:00Z"
                # Remove stale R5/R6 form_* rows on r4444 and stale pdf_files rows
                for tbl in (
                    "form_01_cover", "form_02_summary", "form_03_business_income", "form_04_loans",
                    "form_05_grant_income", "form_06_other_income", "form_07_donations",
                    "form_08_donation_mediation", "form_09_anonymous_donations", "form_10_specified_parties",
                    "form_11_party_payments", "form_12_party_mediation", "form_13_expense_summary",
                    "form_14_ordinary_expenses", "form_15_political_expenses", "form_16_grants_detail",
                    "form_17_asset_summary", "form_18_asset_details", "form_19_asset_usage", "form_20_oath",
                ):
                    if tbl in existing_tables:
                        cols = _table_cols(conn, tbl)
                        if "entity_id" in cols:
                            for (oeid,) in conn.execute(f"SELECT DISTINCT entity_id FROM {tbl} WHERE report_uid=4444 AND entity_id IS NOT NULL AND entity_id != ''").fetchall():
                                touched_eids.add(str(oeid))
                        conn.execute(f"DELETE FROM {tbl} WHERE report_uid = 4444")
                conn.execute("DELETE FROM pdf_files WHERE report_uid = 4444")
                cur = conn.execute(
                    "INSERT INTO pdf_files(report_uid, part_no, total_parts, part_label, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (4444, 1, 1, NULL, ?, ?, 11, ?, ?)",
                    (str(r4444_pdf), r4444_sha, r4444_url, now_iso),
                )
                new_fid = int(cur.lastrowid)
                org_eid_row = (
                    conn.execute("SELECT org_entity_id FROM core_reports WHERE report_uid=4444").fetchone()
                    if "core_reports" in existing_tables
                    else None
                )
                if org_eid_row is None:
                    org_eid_row = conn.execute("SELECT org_entity_id FROM base_reports WHERE report_uid=4444").fetchone()
                org_eid = org_eid_row[0] if org_eid_row else None
                miyagi_ldp_eid = conn.execute(
                    "SELECT entity_id FROM core_organizations WHERE org_name='自由民主党宮城県支部連合会' LIMIT 1"
                ).fetchone()
                miyagi_ldp_eid_v = str(miyagi_ldp_eid[0]) if miyagi_ldp_eid else None

                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "org_name_raw, org_name_furigana, office_address_raw, cleaned_office_address, office_prefecture, representative_name_raw, treasurer_name_raw, "
                    "fiscal_year_era, fiscal_year, clerk_name_raw, phone_number_raw, is_cat_party_branch, is_area_single_pref, is_fund_mgmt_org, org_entity_id) "
                    "VALUES (4444, ?, 0, 1, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, '自由民主党石巻市支部', 'じゅうみんしゅとういしのまきししぶ', "
                    "'石巻市中央三丁目1番37号 第2SSビル1F', '宮城県石巻市中央三丁目1番37号 第2SSビル1F', '宮城県', '齋藤 修', '木村 忠平', "
                    "'令和7年', 'R7', '小島志磨', '0225-96-8122', 1, 1, 0, ?)",
                    (new_fid, now_iso, org_eid),
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "total_income, carry_over_prev, income_current_year, total_expense, carry_over_next, dues_amount, dues_member_count, "
                    "donation_individual, donation_corp, donation_political_org, donation_subtotal, donation_anonymous, donation_total, "
                    "business_income_total, loan_income_total, grant_income_total, other_income_total, ordinary_expense_total, political_expense_total) "
                    "VALUES (4444, ?, 0, 2, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, 194488, 0, 194488, 194488, 0, 50400, 24, 0, 0, 0, 0, 0, 0, 0, 44088, 100000, 0, 0, 194488)",
                    (new_fid, now_iso),
                )
                conn.execute(
                    "INSERT INTO form_04_loans(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "row_kind, lender_name_raw, amount, cleaned_name, name_entity_key) "
                    "VALUES (4444, ?, 0, 3, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, 'detail', '齋藤修', 44088, '齋藤修', ?)",
                    (new_fid, now_iso, _norm_key("齋藤修", vtrans)),
                )
                conn.execute(
                    "INSERT INTO form_05_grant_income(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "row_kind, grantor_name_raw, amount, date_str, date_iso, office_address_raw, cleaned_name, name_entity_key, cleaned_address, prefecture, entity_id) "
                    "VALUES (4444, ?, 0, 4, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, 'detail', '自由民主党宮城県支部連合会', 100000, 'R7/9/26', '2025-09-26', "
                    "'宮城県仙台市青葉区上杉1-10-10', '自由民主党宮城県支部連合会', ?, '宮城県仙台市青葉区上杉1-10-10', '宮城県', ?)",
                    (new_fid, now_iso, _norm_key("自由民主党宮城県支部連合会", vtrans), miyagi_ldp_eid_v),
                )
                conn.execute(
                    "INSERT INTO form_13_expense_summary(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "ordinary_expense_total, exp_personnel, exp_utility, exp_supplies, exp_office, political_expense_total, exp_org_activity, exp_election, "
                    "exp_business_total, exp_business_media, exp_business_pr, exp_business_party, exp_business_other, exp_research, exp_grants, exp_other, expense_grand_total) "
                    "VALUES (4444, ?, 0, 5, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, 0, 0, 0, 0, 0, 194488, 139488, 0, 55000, 0, 55000, 0, 0, 0, 0, 0, 194488)",
                    (new_fid, now_iso),
                )
                for pg, cat, sub, amt in (
                    (6, "組織活動費", "新聞図書費", 46800),
                    (7, "組織活動費", "通信費", 47688),
                    (8, "組織活動費", "活動費", 45000),
                    (9, "宣伝事業費", "広告料", 55000),
                ):
                    conn.execute(
                        "INSERT INTO form_15_political_expenses(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                        "row_kind, item_category, sub_category, purpose_raw, amount) "
                        "VALUES (4444, ?, 0, ?, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, 'other_aggregate', ?, ?, 'その他の支出', ?)",
                        (new_fid, pg, now_iso, cat, sub, amt),
                    )
                conn.execute(
                    "INSERT INTO form_20_oath(report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at, "
                    "oath_date_str, oath_date_iso, org_name_raw, treasurer_name_raw, has_treasurer_seal) "
                    "VALUES (4444, ?, 0, 11, 0, 1.0, '[]', 'Drop227 200DPI目視確定', ?, '令和8年3月24日', '2026-03-24', '自由民主党石巻市支部', '木村 忠平', 1)",
                    (new_fid, now_iso),
                )
                if "r7_org_catalog" in existing_tables:
                    conn.execute(
                        "UPDATE r7_org_catalog SET pdf_count=1, sample_pdf_name=?, sample_pdf_url=? WHERE report_uid=4444",
                        (r4444_pdf.name, r4444_url),
                    )
                conn.execute("UPDATE base_reports SET updated_at=? WHERE report_uid=4444", (now_iso,))
                conn.commit()

    # ------------------------------------------------------------------
    # Part B: A3 visually confirmed national (pref_code='00') links
    #   - r1454 / r9672 真政会 (衆議院第二議員会館313号室) -> D000000023624 真政会(石田 真敏)
    #   - r9000 清流会 (参議院議員会館1124号) -> D000000023603 清流会(松山 政司)
    #   - r7525 みどり会 (衆議院第一議員会館709号室) -> D000000023427 みどり会(松島 みどり)
    # ------------------------------------------------------------------
    if "form_07_donations" in existing_tables:
        a3_specs = [
            ((1454, 9672), "真政会", "%第二議員会館313%", "D000000023624", "真政会(石田 真敏)"),
            ((9000,), "清流会", "%永田町2-1124%", "D000000023603", "清流会(松山 政司)"),
            ((7525,), "みどり会", "%第一議員会館709%", "D000000023427", "みどり会(松島 みどり)"),
        ]
        for ruids, nm, addr_like, target_eid, lbl in a3_specs:
            if conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (target_eid,)).fetchone() is None:
                continue
            ph = ",".join("?" * len(ruids))
            rows = conn.execute(
                f"SELECT id, entity_id FROM form_07_donations "
                f"WHERE report_uid IN ({ph}) AND cleaned_name = ? AND address_raw LIKE ? AND COALESCE(entity_id, '') != ?",
                (*ruids, nm, addr_like, target_eid),
            ).fetchall()
            for rid, old_eid in rows:
                if old_eid:
                    touched_eids.add(str(old_eid))
                stats["part_b_a3_links"] += 1
                if len(stats["samples"]) < 60:
                    stats["samples"].append({"part": "part_b_a3_links", "table": "form_07_donations", "id": rid, "old_eid": old_eid, "new_eid": target_eid, "label": lbl})
                if execute:
                    conn.execute("UPDATE form_07_donations SET entity_id = ? WHERE id = ?", (target_eid, rid))
                    pending += 1
                    pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part C: Pillar 5 visually verified exact OCR repairs
    # ------------------------------------------------------------------
    # form_15_political_expenses
    f15_specs = [
        # r11637 p12: ¥19.85M -> ¥50k, ¥10.02M -> ¥20k
        (438049, "工藤彰三政経セミナー", 50000, None, "r11637 p12 row3"),
        (438050, "三原じゅん子政経セミナー", 20000, None, "r11637 p12 row5"),
        # r1820 p29: ¥10.02M -> ¥20k
        (251775, "衆議院議員野中あつし君を育てる会事務局", 20000, None, "r1820 p29 row31"),
        # r7773 p28: 五十嵐清後援会総連合会 & 自由民主党鹿沼支部
        (312737, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row1"),
        (312738, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row2"),
        (312739, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row3"),
        (312740, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row4"),
        (312741, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row5"),
        (312747, "五十嵐清後援会総連合会", None, "D000000001585", "r7773 p28 row11"),
        (312743, "自由民主党鹿沼支部", None, "D000000009502", "r7773 p28 row7"),
        # r11935 p14: 北海主解連盟会 -> 北神圭朗後援会
        (465338, "北神圭朗後援会", None, "D000000025088", "r11935 p14"),
        # r22496 p31/p33: 自由民主党会計課 -> 自由民主党本部
        (576690, "自由民主党本部", None, "D000000028460", "r22496 p31"),
        (576699, "自由民主党本部", None, "D000000028460", "r22496 p33"),
    ]
    for rid, nm, amt, eid, lbl in f15_specs:
        pending += _update_row(
            conn, "form_15_political_expenses", rid,
            name_col="cleaned_name", raw_col=None,
            new_name=nm, new_amount=amt, new_entity_id=eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_ocr_updates", sample_label=lbl,
        )
        pending = _flush(conn, pending, execute)

    # r22458 p16: clear stale D000000052349 (日本共産党佐賀県員会) so it re-links cleanly
    if "form_15_political_expenses" in existing_tables:
        for (rid, old_eid) in conn.execute(
            "SELECT id, entity_id FROM form_15_political_expenses WHERE entity_id='D000000052349'"
        ).fetchall():
            touched_eids.add(str(old_eid))
            stats["part_c_ocr_updates"] += 1
            if execute:
                conn.execute("UPDATE form_15_political_expenses SET entity_id = NULL WHERE id = ?", (rid,))
                pending += 1
                pending = _flush(conn, pending, execute)

    # form_07_donations
    f07_specs = [
        (555355, "越谷市医師連盟", None, "__KEEP__", None, "r1820 p22 row3"),
        (760036, "全国旅館政治連盟神奈川県支部", 50000, None, None, "r8609 p71 row10"),
        (949112, "京都府看護連盟", None, None, None, "r293 p4"),
        (1066161, "日本医師連盟", None, None, None, "r9571 p5 row1"),
        (1066162, "日本医師連盟", None, None, None, "r9571 p5 row2"),
        (531071, "自由民主党和歌山県支部連合会", None, "D000000002544", None, "r1482 p58 row2"),
        (872468, "南薩砂利株式会社", 10000, None, "法人その他の団体", "r11388 p6 row1"),
        (1038933, "山中 竹春", None, None, "個人", "r18947 p3 row1"),
    ]
    for rid, nm, amt, eid, dtype, lbl in f07_specs:
        pending += _update_row(
            conn, "form_07_donations", rid,
            name_col="cleaned_name", raw_col=None,
            new_name=nm, new_amount=amt, new_entity_id=eid, new_donor_type=dtype,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_ocr_updates", sample_label=lbl,
        )
        pending = _flush(conn, pending, execute)

    # form_05_grant_income
    f05_specs = [
        (43469, "自由民主党東京都葛飾区第二十六支部", None, None, "r7569 p3 row3"),
        (43471, "自由民主党東京都江戸川区第二十八支部", None, None, "r7569 p3 row5"),
        (43472, "自由民主党東京都参議院選挙区第五支部", 100000, None, "r7569 p3 row4 (1M11->100k)"),
        (43473, "自由民主党東京都足立区第八支部", None, None, "r7569 p3 row6"),
        (43474, "自由民主党東京都第十七選挙区支部", None, None, "r7569 p3 row8"),
        (66695, "中道改革連合", None, None, "r22706 p3"),
        (37243, "自由民主党山梨県第一選挙区支部", 100000, "D000000021006", "r5262 p3 Mand Core 188"),
        (43934, "自由民主党栃木県支部連合会", 300000, "D000000009398", "r7699 p3 TORESTION CONTERES"),
        (51188, "社会民主党群馬県連合", None, "D000000014254", "r9776 p3 CONTENTIONTENT"),
        (66874, "自由民主党宮城県第三選挙区支部", None, "D000000005259", "r4451 p3 GHESTRINGENTE"),
    ]
    for rid, nm, amt, eid, lbl in f05_specs:
        pending += _update_row(
            conn, "form_05_grant_income", rid,
            name_col="cleaned_name", raw_col=None,
            new_name=nm, new_amount=amt, new_entity_id=eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_ocr_updates", sample_label=lbl,
        )
        pending = _flush(conn, pending, execute)

    # r4328 p4 (Miyagi JCP 12 rows -> D000000005172)
    if "form_05_grant_income" in existing_tables:
        for (rid, cur_nm, cur_eid) in conn.execute(
            "SELECT id, cleaned_name, entity_id FROM form_05_grant_income WHERE report_uid = 4328 AND page_no = 4"
        ).fetchall():
            if cur_nm != "日本共産党宮城県委員会" or cur_eid != "D000000005172":
                pending += _update_row(
                    conn, "form_05_grant_income", rid,
                    name_col="cleaned_name", new_name="日本共産党宮城県委員会", new_entity_id="D000000005172",
                    vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
                    stat_key="part_c_ocr_updates", sample_label="r4328 p4 Miyagi JCP",
                )
                pending = _flush(conn, pending, execute)

    # form_16_grants_detail (right-truncated 2-line LDP branches)
    f16_specs = [
        (32674, "自由民主党山梨県甲府市第二支部", "D000000020990", "r5246 p59 row66"),
        (32676, "自由民主党山梨県南巨摩郡第二支部", None, "r5246 p59 row68"),
        (32679, "自由民主党山梨県甲斐市第二支部", None, "r5246 p59 row71"),
        (32680, "自由民主党山梨県甲府市第五支部", "D000000020993", "r5246 p59 row72"),
        (50496, "自由民主党群馬県邑楽郡第二支部", "D000000014355", "r9851 p44 row73"),
        (50497, "自由民主党群馬県みどり市第三支部", "D000000023782", "r9851 p45 row76"),
        (55286, "自由民主党三重県桑名市第五支部", "D000000025031", "r67 p58 row21"),
        (55287, "自由民主党三重県桑名市第四支部", "D000000000073", "r67 p58 row22"),
    ]
    for rid, nm, eid, lbl in f16_specs:
        pending += _update_row(
            conn, "form_16_grants_detail", rid,
            name_col="cleaned_name", new_name=nm, new_entity_id=eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_ocr_updates", sample_label=lbl,
        )
        pending = _flush(conn, pending, execute)

    # B4 exact stripped matches (佐藤茂後援会事務所 -> 佐藤茂後援会, フォーラムK事務局 -> フォーラムK)
    b4_specs = [
        ("D000000016984", "D000000052015", "佐藤茂後援会事務所->佐藤茂後援会"),
        ("D000000015982", "D000000024925", "フォーラムK事務局->フォーラムK"),
    ]
    for old_eid, new_eid, lbl in b4_specs:
        if conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (new_eid,)).fetchone() is None:
            continue
        for tbl, col in ALL_REF_TABLES:
            if not tbl.startswith("form_") or tbl == "form_01_cover" or tbl not in existing_tables:
                continue
            for (rid,) in conn.execute(f"SELECT id FROM {tbl} WHERE {col}=?", (old_eid,)).fetchall():
                touched_eids.add(old_eid)
                stats["part_c_ocr_updates"] += 1
                if len(stats["samples"]) < 60:
                    stats["samples"].append({"part": "part_c_ocr_updates", "table": tbl, "id": rid, "old_eid": old_eid, "new_eid": new_eid, "label": lbl})
                if execute:
                    conn.execute(f"UPDATE {tbl} SET {col}=? WHERE id=?", (new_eid, rid))
                    pending += 1
                    pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part D: Non-political / C1 local assembly groups + 選挙事務所! trailing ! strip
    # ------------------------------------------------------------------
    report_org_eids: Set[str] = set()
    if "core_organizations" in existing_tables:
        for (oeid,) in conn.execute(
            "SELECT DISTINCT entity_id FROM core_organizations WHERE entity_id IS NOT NULL AND entity_id != ''"
        ).fetchall():
            report_org_eids.add(str(oeid))
    elif "base_reports" in existing_tables:
        for (oeid,) in conn.execute(
            "SELECT DISTINCT org_entity_id FROM base_reports WHERE org_entity_id IS NOT NULL AND org_entity_id != ''"
        ).fetchall():
            report_org_eids.add(str(oeid))

    for tbl, col in ALL_REF_TABLES:
        if not tbl.startswith("form_") or tbl == "form_01_cover" or tbl not in existing_tables:
            continue
        tcols = _table_cols(conn, tbl)
        if not {"id", col} <= tcols:
            continue
        has_cl = "cleaned_name" in tcols
        raw_col = next((c for c in tcols if c.endswith("_name_raw")), None)
        nm_expr = (
            f"COALESCE(t.cleaned_name, t.{raw_col}, e.canonical_name)"
            if (has_cl and raw_col)
            else ("COALESCE(t.cleaned_name, e.canonical_name)" if has_cl else "e.canonical_name")
        )
        d_rows = conn.execute(
            f"""
            SELECT t.id, t.{col}, {nm_expr}, e.canonical_name
            FROM {tbl} t
            JOIN entities e ON t.{col} = e.entity_id
            WHERE e.status = 'active' AND e.entity_type = 'political_org'
            """
        ).fetchall()
        for rid, eid_val, row_nm, ent_nm in d_rows:
            eid_s = str(eid_val)
            if eid_s in report_org_eids:
                continue
            eff = str(row_nm or ent_nm or "").strip()
            cl_eff = clean_name(eff).cleaned_text
            if is_explicit_non_political_corp_name(cl_eff) or is_local_assembly_group_name(cl_eff):
                touched_eids.add(eid_s)
                stats["part_d_non_pol_or_c1_cleared"] += 1
                if len(stats["samples"]) < 60:
                    stats["samples"].append({"part": "part_d_non_pol_or_c1_cleared", "table": tbl, "id": rid, "old_eid": eid_s, "name": eff})
                if execute:
                    conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                    pending += 1
                    pending = _flush(conn, pending, execute)

        # Strip trailing [!！]+ on 選挙事務所!
        if has_cl:
            eo_rows = conn.execute(
                f"SELECT id, cleaned_name, {col} FROM {tbl} "
                f"WHERE cleaned_name LIKE '%選挙事務所!%' OR cleaned_name LIKE '%選挙事務所！%'"
            ).fetchall()
            for rid, cl_nm, eid_val in eo_rows:
                s_new = re.sub(r"[!！]+$", "", str(cl_nm or "").strip())
                if s_new != str(cl_nm or "") and s_new.endswith("選挙事務所"):
                    if eid_val:
                        touched_eids.add(str(eid_val))
                    stats["part_d_election_office_stripped"] += 1
                    if execute:
                        sets = ["cleaned_name = ?", f"{col} = NULL"]
                        vals: List[Any] = [s_new]
                        if "name_entity_key" in tcols:
                            sets.append("name_entity_key = ?")
                            vals.append(_norm_key(s_new, vtrans))
                        vals.append(rid)
                        conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ?", vals)
                        pending += 1
                        pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part F: A3 newly exposed 200 DPI visually verified OCR repairs
    #   - r9395 p29 (みどり会(松島 みどり)): id=337847 ¥73 -> ¥3,000,000 (exact match to form_13 & r7525)
    #   - r9617 p22 (真政会(石田 真敏)): replace 4 fused rows (371467..371470) with 15 clean rows
    #     summing to exact printed subtotal ¥11,160,000 (r1454 ¥6M + r9672 ¥5M + r1496 ¥160k)
    # ------------------------------------------------------------------
    if "form_15_political_expenses" in existing_tables:
        pending += _update_row(
            conn, "form_15_political_expenses", 337847,
            name_col="cleaned_name", raw_col=None,
            new_name="自由民主党東京都第十四選挙区支部",
            new_amount=3_000_000,
            new_entity_id="D000000008593",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_f_a3_ocr_fixes", sample_label="r9395 p29 row1 (¥73->¥3M)",
        )
        pending = _flush(conn, pending, execute)

        f15_cols = _table_cols(conn, "form_15_political_expenses")
        r9617_p22_rows = conn.execute(
            "SELECT id, amount, entity_id, " + ("row_kind" if "row_kind" in f15_cols else "'detail'") + " "
            "FROM form_15_political_expenses WHERE report_uid = 9617 AND page_no = 22"
        ).fetchall()
        already_clean_9617 = (
            len(r9617_p22_rows) == 15
            and sum(int(r[1] or 0) for r in r9617_p22_rows) == 11_160_000
            and all(str(r[3] or "") == "detail" for r in r9617_p22_rows)
        )
        if r9617_p22_rows and not already_clean_9617:
            r9617_spec = [
                # (row_idx, purpose, amount, date_str, date_iso, payee_raw, cleaned_name, addr_raw, addr_cl, pref, eid)
                (0, "寄附金", 1_000_000, "R7/1/29", "2025-01-29", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (1, "寄附金", 1_000_000, "R7/3/31", "2025-03-31", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (2, "寄附金", 1_000_000, "R7/5/30", "2025-05-30", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (3, "寄附金", 1_000_000, "R7/7/9", "2025-07-09", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (4, "寄附金", 1_000_000, "R7/9/30", "2025-09-30", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (5, "寄附金", 1_000_000, "R7/12/4", "2025-12-04", "石田真敏後援会", "石田真敏後援会", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000026059"),
                (6, "寄附金", 3_000_000, "R7/3/7", "2025-03-07", "自由民主党和歌山県衆議院比例区第一支部", "自由民主党和歌山県衆議院比例区第一支部", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000023677"),
                (7, "寄附金", 2_000_000, "R7/3/31", "2025-03-31", "自由民主党和歌山県衆議院比例区第一支部", "自由民主党和歌山県衆議院比例区第一支部", "和歌山県岩出市宮83", "和歌山県岩出市宮83", "和歌山県", "D000000023677"),
                (8, "寄附金(5月・6月分)", 40_000, "R7/6/3", "2025-06-03", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (9, "寄附金(7月分)", 20_000, "R7/7/23", "2025-07-23", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (10, "寄附金(8月分)", 20_000, "R7/7/23", "2025-07-23", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (11, "寄附金(9月分)", 20_000, "R7/9/5", "2025-09-05", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (12, "寄附金(10月分)", 20_000, "R7/10/9", "2025-10-09", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (13, "寄附金(11月分)", 20_000, "R7/11/6", "2025-11-06", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
                (14, "寄附金(12月分)", 20_000, "R7/12/2", "2025-12-02", "自由民主党和歌山県支部連合会 会長 石田真敏", "自由民主党和歌山県支部連合会", "和歌山市広道20 第三田中ビル302", "和歌山県和歌山市広道20 第三田中ビル302", "和歌山県", "D000000002544"),
            ]
            for r in r9617_p22_rows:
                if r[2]:
                    touched_eids.add(str(r[2]))
            stats["part_f_a3_ocr_fixes"] += len(r9617_spec)
            if len(stats["samples"]) < 60:
                stats["samples"].append({"part": "part_f_a3_ocr_fixes", "table": "form_15_political_expenses", "report_uid": 9617, "page_no": 22, "old_rows": len(r9617_p22_rows), "new_rows": len(r9617_spec), "sum": 11_160_000})
            if execute:
                meta = conn.execute(
                    "SELECT file_id, job_id FROM form_15_political_expenses WHERE report_uid = 9617 AND page_no = 22 LIMIT 1"
                ).fetchone() if {"file_id", "job_id"} <= f15_cols else (0, 0)
                file_id_val, job_id_val = int(meta[0] or 0), int(meta[1] or 0)
                conn.execute("DELETE FROM form_15_political_expenses WHERE report_uid = 9617 AND page_no = 22")
                now_iso = "2026-12-30T07:15:00Z"
                for row_idx, purp, amt, d_str, d_iso, payee_raw, cl_nm, addr_raw, addr_cl, pref, eid in r9617_spec:
                    eff_eid = eid if conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (eid,)).fetchone() else None
                    rec: Dict[str, Any] = {
                        "report_uid": 9617,
                        "file_id": file_id_val,
                        "job_id": job_id_val,
                        "page_no": 22,
                        "row_index": row_idx,
                        "confidence": 1.0,
                        "confidence_flags": "[]",
                        "raw_text": f"Drop227 200DPI目視確定 | {purp} | {amt} | {d_str} | {payee_raw} | {addr_raw}",
                        "extracted_at": now_iso,
                        "row_kind": "detail",
                        "item_category": "寄附・交付金",
                        "sub_category": "寄附・交付金",
                        "purpose_raw": purp,
                        "amount": amt,
                        "date_str": d_str,
                        "date_iso": d_iso,
                        "payee_name_raw": payee_raw,
                        "address_raw": addr_raw,
                        "cleaned_name": cl_nm,
                        "name_entity_key": _norm_key(cl_nm, vtrans),
                        "cleaned_address": addr_cl,
                        "address_entity_key": _norm_key(addr_cl, vtrans),
                        "prefecture": pref,
                        "entity_id": eff_eid,
                    }
                    use_cols = [c for c in rec.keys() if c in f15_cols]
                    ph = ",".join("?" * len(use_cols))
                    conn.execute(
                        f"INSERT INTO form_15_political_expenses ({', '.join(use_cols)}) VALUES ({ph})",
                        [rec[c] for c in use_cols],
                    )
                    pending += 1
                    pending = _flush(conn, pending, execute)
                conn.commit()
                pending = 0

    # ------------------------------------------------------------------
    # Part F2: r22798 (越谷市医師連盟, newly digitized in Drop 227) 200 DPI verified fixes
    #   - form_13 (id=28413): exp_office=271414, ordinary_expense_total=1037754,
    #     exp_grants=1000000, expense_grand_total=7830734 (exact match to form_02 total_expense)
    #   - form_15 p12: delete misclassified form_16 duplicate of p07 (¥5,075,000)
    #   - form_15 id=579491 (r22798 p09): link 黄川田仁志と新しい政治を実践する会 -> D000000018379 (r1820)
    #   - form_07 id=555355 (r1820 p22): link 越谷市医師連盟 -> D000000017360 (r22798)
    # ------------------------------------------------------------------
    if "form_13_expense_summary" in existing_tables:
        r_f13 = conn.execute(
            "SELECT exp_office, ordinary_expense_total, exp_grants, expense_grand_total "
            "FROM form_13_expense_summary WHERE id = 28413"
        ).fetchone()
        if r_f13 is not None and tuple(r_f13) != (271414, 1037754, 1000000, 7830734):
            stats["part_f_a3_ocr_fixes"] += 1
            if execute:
                conn.execute(
                    "UPDATE form_13_expense_summary SET exp_office=271414, ordinary_expense_total=1037754, "
                    "exp_grants=1000000, expense_grand_total=7830734 WHERE id=28413"
                )
                pending += 1
                pending = _flush(conn, pending, execute)

    if "form_15_political_expenses" in existing_tables:
        p12_rows = conn.execute(
            "SELECT id, entity_id FROM form_15_political_expenses WHERE report_uid=22798 AND page_no=12"
        ).fetchall()
        if p12_rows:
            for _, oeid in p12_rows:
                if oeid:
                    touched_eids.add(str(oeid))
            stats["part_f_a3_ocr_fixes"] += len(p12_rows)
            if execute:
                conn.execute("DELETE FROM form_15_political_expenses WHERE report_uid=22798 AND page_no=12")
                pending += 1
                pending = _flush(conn, pending, execute)

        pending += _update_row(
            conn, "form_15_political_expenses", 579491,
            name_col="cleaned_name", new_name="黄川田仁志と新しい政治を実践する会",
            new_entity_id="D000000018379",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_f_a3_ocr_fixes", sample_label="r22798 p09 -> r1820 黄川田",
        )
        pending = _flush(conn, pending, execute)

    if "form_07_donations" in existing_tables:
        pending += _update_row(
            conn, "form_07_donations", 555355,
            name_col="cleaned_name", new_name="越谷市医師連盟",
            new_entity_id="D000000017360",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_f_a3_ocr_fixes", sample_label="r1820 p22 -> r22798 越谷市医師連盟",
        )
        pending = _flush(conn, pending, execute)

    if execute and pending > 0:
        conn.commit()
        pending = 0

    # ------------------------------------------------------------------
    # Part E: Strict zero-reference active orphan sweep
    # ------------------------------------------------------------------
    if execute and touched_eids:
        referenced: Set[str] = set()
        for tbl, col in ALL_REF_TABLES:
            if tbl not in existing_tables:
                continue
            for (ref_eid,) in conn.execute(
                f"SELECT DISTINCT {col} FROM {tbl} WHERE {col} IS NOT NULL AND {col} != ''"
            ).fetchall():
                referenced.add(str(ref_eid))
        for eid in sorted(touched_eids - referenced):
            ent_row = conn.execute("SELECT status FROM entities WHERE entity_id=?", (eid,)).fetchone()
            if ent_row is None or ent_row[0] != "active":
                continue
            if has_clusters:
                conn.execute("DELETE FROM entity_clusters WHERE entity_id=? OR unique_entity_id=?", (eid, eid))
            conn.execute("DELETE FROM entities WHERE entity_id=?", (eid,))
            stats["deleted_zero_ref_entities"] += 1
            pending += 1
            pending = _flush(conn, pending, execute)
        if pending > 0:
            conn.commit()

    dangling_after = audit_dangling_form_entity_ids(conn)
    stats["dangling_after"] = dangling_after
    if dangling_after:
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 227: {dangling_after}")
    return stats


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 227: A3 links + Pillar 5 OCR + non-pol/C1/選挙事務所! cleanup.")
    parser.add_argument("--base-db", type=Path, default=pf_paths.get_phase1_refresh_dir() / "base.db")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True)
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    execute = bool(args.execute)
    db_path = args.base_db
    if not db_path.is_file():
        raise FileNotFoundError(f"base.db not found: {db_path}")

    uri_mode = "" if execute else "?mode=ro"
    conn = sqlite3.connect(f"file:{db_path.as_posix()}{uri_mode}", uri=True, timeout=30.0)
    try:
        if execute:
            conn.execute("PRAGMA journal_mode=WAL")
        stats = apply_drop227(conn, execute=execute)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
