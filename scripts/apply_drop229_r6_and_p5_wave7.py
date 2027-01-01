# -*- coding: utf-8 -*-
"""Drop 229: Surgical idempotent repairs for r8630, Latin garbage, fusions, OCR hotspots, and Shift-Left sweep.

Default mode is --dry-run (read-only counts). Pass --execute to write atomically.
Run twice against any DB to verify Run 2 reports strict 0 across all counters.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import (
    is_non_entity_reference_name,
    repair_political_org_ocr_misreads,
)
from pipeline.io_utils import configure_utf8_stdio

configure_utf8_stdio()

# Part A: r8630 (自由民主党神奈川県横浜市旭区第二支部) 21 visually confirmed leaked footer/subtotal rows
R8630_DELETE_IDS: Tuple[int, ...] = (
    761134, 761179, 761193, 761207, 761292,
    761362, 761376, 761403, 761404, 761418,
    761447, 761461, 761489, 761559, 761573,
    761616, 761617, 761632, 761660, 761689,
    761873,
)

# Part B: 5 visually confirmed Latin footer leak rows on form_07_donations: (id, report_uid)
LATIN_FOOTER_DELETES: Tuple[Tuple[int, int], ...] = (
    (583097, 3345),   # tal 181 13 (¥18,101,101)
    (562404, 2389),   # ach 188 1.3 111 (¥10,011,194)
    (1070422, 21577), # RES (¥5,000,000)
    (584495, 3719),   # ing (¥100,100)
    (925636, 12570),  # ing (¥3,000,001)
)

# Part C: 3 visually confirmed multi-row fusions on form_15_political_expenses
# Tuple: (id, report_uid, expected_amount, target_name, target_address)
FUSION_FIXES: Tuple[Tuple[int, int, int, str, str], ...] = (
    # r11731 p40 (sum = 18,674,000 exact)
    (451336, 11731, 3000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451337, 11731, 2000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451338, 11731, 24000, "一般財団法人国民政治協会", "千代田区平河町2-6-1"),
    (451339, 11731, 800000, "自由民主党神奈川県支部連合会", "横浜市中区日本大通18-4F"),
    (451340, 11731, 600000, "自由民主党本部", "千代田区永田町1-11-23"),
    (451341, 11731, 2000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451342, 11731, 50000, "志公会", "千代田区平河町2-5-5-3F"),
    (451343, 11731, 50000, "志公会", "千代田区平河町2-5-5-3F"),
    (451344, 11731, 2000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451345, 11731, 50000, "志公会", "千代田区平河町2-5-5-3F"),
    (451346, 11731, 5000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451347, 11731, 50000, "志公会", "千代田区平河町2-5-5-3F"),
    (451348, 11731, 3000000, "自由民主党神奈川県第十八選挙区支部", "川崎市高津区溝口2-14-12"),
    (451349, 11731, 50000, "志公会", "千代田区平河町2-5-5-3F"),
    # r21375 p22 (rows 2..15, sum = 1,992,000 exact; +row1 82,200 = 2,074,200)
    (556862, 21375, 61800, "グランドスラム", "青森県八戸市大字堤町11-2"),
    (556863, 21375, 178800, "わいわいクラブ", "岩手県盛岡市紺屋町1-25"),
    (556864, 21375, 109800, "日高倶楽部", "岩手県奥州市水沢西町5-27"),
    (556865, 21375, 156000, "秋田広小路トライ政策研究会", "秋田県秋田市中通二丁目1-11"),
    (556866, 21375, 63000, "能代白神トライ政策研究会", "秋田県能代市字大森山1番6号"),
    (556867, 21375, 432600, "愛と緑と活力ある県政研究会", "仙台市青葉区本町1-7-1"),
    (556868, 21375, 241800, "MSS政策研究会", "仙台市青葉区中央四丁目6-1 SS30 5階"),
    (556869, 21375, 93000, "未来の町を創る会", "仙台市宮城野区港5丁目2-1"),
    (556870, 21375, 73800, "白石から政治と平和を考える会", "白石市半沢屋敷前138-1"),
    (556871, 21375, 66000, "明日の緒絶川を考える会", "大崎市古川中里一丁目4番11号"),
    (556872, 21375, 130200, "テイク・オフ21", "山形県山形市本町2丁目1-9"),
    (556873, 21375, 79200, "酒田TRY21", "山形県酒田市千石町1丁目12番34号"),
    (556874, 21375, 168000, "21世紀の福島を考える会", "福島県福島市置賜町2番35号"),
    (556875, 21375, 138000, "I LOVE こおりやまの会", "福島県郡山市細沼町1-5"),
    # r13412 p32 (rows 23..35, sum = 1,561,400 exact)
    (485124, 13412, 90280, "岐阜県ビルメンテナンス政治連盟", "岐阜市薮田東1-2-2"),
    (485125, 13412, 65860, "三重県ビルメンテナンス政治連盟", "津市丸之内24-16"),
    (485126, 13412, 143560, "京都ビルメンテナンス政治連盟", "京都市伏見区竹田北三ツ杭町45番地"),
    (485127, 13412, 516150, "大阪ビルメンテナンス政治連盟", "大阪市西区江戸堀2-6-33"),
    (485128, 13412, 183520, "兵庫ビルメンテナンス政治連盟", "神戸市中央区三宮町1-9-1-1001"),
    (485129, 13412, 72520, "滋賀ビルメンテナンス政治連盟", "大津市栄町20-11"),
    (485130, 13412, 37000, "奈良県ビルメンテナンス政治連盟", "橿原市醍醐町296-1"),
    (485131, 13412, 25900, "和歌山県ビルメンテナンス政治連盟", "和歌山市十一番丁52番地"),
    (485132, 13412, 54760, "鳥取県ビルメンテナンス政治連盟", "米子市西福原4-10-6"),
    (485133, 13412, 48100, "島根ビルメンテナンス政治連盟", "松江市古志原4-1-1"),
    (485134, 13412, 101380, "岡山ビルメンテナンス政治連盟", "岡山市北区厚生町3-1-15"),
    (485135, 13412, 163170, "広島ビルメンテナンス政治連盟", "広島市西区己斐本町2-19-3"),
    (485136, 13412, 59200, "山口県ビルメンテナンス政治連盟", "山口市小郡大正町11-10"),
)

# Part D: Visual OCR / glued-address hotspot fixes
# Tuple: (table, name_col, addr_col_or_None, row_id, report_uid, target_name, target_addr_or_None)
HOTSPOT_FIXES: Tuple[Tuple[str, str, str | None, int, int, str, str | None], ...] = (
    ("form_07_donations", "donor_name_raw", None, 935481, 13551, "NECグループ連合政治活動委員会", None),
    ("form_15_political_expenses", "payee_name_raw", None, 334962, 9125, "立憲民主党福島県第1区総支部", None),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 485794, 13419, "和田政宗後援会", "仙台市青葉区上杉1丁目5-13-3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 485801, 13419, "和田政宗後援会", "仙台市青葉区上杉1丁目5-13-3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 485809, 13419, "和田政宗後援会", "仙台市青葉区上杉1丁目5-13-3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 485822, 13419, "和田政宗後援会", "仙台市青葉区上杉1丁目5-13-3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 485826, 13419, "和田政宗後援会", "仙台市青葉区上杉1丁目5-13-3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 486108, 13419, "自由民主党宮城県参議院比例区第十七支部", "仙台市青葉区上杉1丁目5-13 3-B"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw", 486112, 13419, "自由民主党宮城県参議院比例区第十七支部", "仙台市青葉区上杉1丁目5-13 3-B"),
    ("form_16_grants_detail", "recipient_name_raw", None, 573817, 22413, "国民民主党島根県総支部連合会", None),
    ("form_16_grants_detail", "recipient_name_raw", None, 45258, 9659, "立憲民主党北海道第1区総支部", None),
    ("form_15_political_expenses", "payee_name_raw", None, 329253, 8847, "立憲民主党秘書会", None),
    ("form_15_political_expenses", "payee_name_raw", None, 329256, 8847, "立憲民主党秘書会", None),
)

# r22800 p35 form_16_grants_detail exact names (rows 19..24 東部地区委員会, rows 25..36 西部地区委員会)
R22800_EAST_IDS: Tuple[int, ...] = (65179, 65180, 65181, 65182, 65183, 65184)
R22800_WEST_IDS: Tuple[int, ...] = (65185, 65186, 65187, 65188, 65189, 65190, 65191, 65192, 65193, 65194, 65195, 65196)

# Explicit non-R7 detachments: (report_uid, action)
NON_R7_DETACH: Tuple[Tuple[int, str], ...] = (
    (13994, "non_report"),
    (14010, "R5"),
    (14019, "R5"),
    (14027, "R5"),
    (22396, "R8"),
)

# Form tables to sweep & check for dangling references
SWEEP_TABLES: Tuple[Tuple[str, str], ...] = (
    ("form_05_grant_income", "payer_name_raw"),
    ("form_07_donations", "donor_name_raw"),
    ("form_11_party_payments", "payer_name_raw"),
    ("form_15_political_expenses", "payee_name_raw"),
    ("form_16_grants_detail", "recipient_name_raw"),
)


def _get_col(conn: sqlite3.Connection, table: str, candidates: Tuple[str, ...]) -> str | None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for c in candidates:
        if c in cols:
            return c
    return None


def _resolve_name_col(conn: sqlite3.Connection, table: str, preferred: str) -> str | None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if preferred in cols:
        return preferred
    for c in sorted(cols):
        if c.endswith("name_raw"):
            return c
    return None


def _all_entity_ref_columns(conn: sqlite3.Connection) -> List[Tuple[str, str]]:
    refs: List[Tuple[str, str]] = []
    for (tbl,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        if tbl in ("entities", "entity_clusters", "entity_sequences"):
            continue
        if tbl.startswith("core_"):
            continue
        for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall():
            if c[1] in ("entity_id", "org_entity_id"):
                refs.append((tbl, c[1]))
    return refs


def apply_drop229(base_db_path: Path, execute: bool = False, include_non_r7: bool = True) -> Dict[str, Any]:
    conn = sqlite3.connect(str(base_db_path), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")

    stats: Dict[str, int] = {
        "part_a_r8630_deleted": 0,
        "part_b_latin_footer_deleted": 0,
        "part_c_fusions_fixed": 0,
        "part_d_hotspots_fixed": 0,
        "part_e_non_entity_cleared": 0,
        "part_e_ocr_repaired": 0,
        "part_f_non_r7_detached": 0,
        "deleted_zero_ref_entities": 0,
    }
    cleared_eids: set[str] = set()

    try:
        # Part A: r8630 21 leaked footer/subtotal rows
        f7_tbl = "form_07_donations"
        existing_tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if f7_tbl in existing_tables:
            for rid in R8630_DELETE_IDS:
                row = conn.execute(
                    f"SELECT entity_id FROM {f7_tbl} WHERE id = ? AND report_uid = 8630", (rid,)
                ).fetchone()
                if row is not None:
                    stats["part_a_r8630_deleted"] += 1
                    if row[0]:
                        cleared_eids.add(str(row[0]))
                    if execute:
                        conn.execute(f"DELETE FROM {f7_tbl} WHERE id = ? AND report_uid = 8630", (rid,))

            # Part B: 5 Latin footer leaks
            for rid, uid in LATIN_FOOTER_DELETES:
                row = conn.execute(
                    f"SELECT entity_id FROM {f7_tbl} WHERE id = ? AND report_uid = ?", (rid, uid)
                ).fetchone()
                if row is not None:
                    stats["part_b_latin_footer_deleted"] += 1
                    if row[0]:
                        cleared_eids.add(str(row[0]))
                    if execute:
                        conn.execute(f"DELETE FROM {f7_tbl} WHERE id = ? AND report_uid = ?", (rid, uid))

        # Part C: 3 multi-row fusions on form_15_political_expenses
        if "form_15_political_expenses" in existing_tables:
            has_cleaned = _get_col(conn, "form_15_political_expenses", ("cleaned_name",)) is not None
            has_addr_raw = _get_col(conn, "form_15_political_expenses", ("address_raw",)) is not None
            for rid, uid, exp_amt, tgt_name, tgt_addr in FUSION_FIXES:
                sel_cols = "amount, payee_name_raw, entity_id" + (", address_raw" if has_addr_raw else ", NULL")
                row = conn.execute(
                    f"SELECT {sel_cols} FROM form_15_political_expenses WHERE id = ? AND report_uid = ?",
                    (rid, uid),
                ).fetchone()
                if row is None or int(row[0] or 0) != exp_amt:
                    continue
                cur_nm = row[1] or ""
                cur_eid = row[2]
                cur_addr = row[3] or ""
                if cur_nm == tgt_name and (not has_addr_raw or cur_addr == tgt_addr) and cur_eid is None:
                    continue
                if cur_nm == tgt_name and (not has_addr_raw or cur_addr == tgt_addr):
                    continue
                stats["part_c_fusions_fixed"] += 1
                if cur_eid:
                    cleared_eids.add(str(cur_eid))
                if execute:
                    sets = ["payee_name_raw = ?", "entity_id = NULL"]
                    params: List[Any] = [tgt_name]
                    if has_cleaned:
                        sets.append("cleaned_name = ?")
                        params.append(tgt_name)
                    if has_addr_raw:
                        sets.append("address_raw = ?")
                        params.append(tgt_addr)
                    params.extend([rid, uid])
                    conn.execute(
                        f"UPDATE form_15_political_expenses SET {', '.join(sets)} WHERE id = ? AND report_uid = ?",
                        tuple(params),
                    )

        # Part D: Visual OCR / glued-address hotspot fixes
        for tbl, pref_nc, addr_col, rid, uid, tgt_name, tgt_addr in HOTSPOT_FIXES:
            if tbl not in existing_tables:
                continue
            nc = _resolve_name_col(conn, tbl, pref_nc)
            if not nc:
                continue
            has_cleaned = _get_col(conn, tbl, ("cleaned_name",)) is not None
            use_addr = addr_col and _get_col(conn, tbl, (addr_col,)) is not None and tgt_addr is not None
            sel = f"{nc}, entity_id" + (f", {addr_col}" if use_addr else ", NULL")
            row = conn.execute(f"SELECT {sel} FROM {tbl} WHERE id = ? AND report_uid = ?", (rid, uid)).fetchone()
            if row is None:
                continue
            cur_nm, cur_eid, cur_addr = (row[0] or ""), row[1], (row[2] or "")
            if cur_nm == tgt_name and (not use_addr or cur_addr == tgt_addr):
                continue
            stats["part_d_hotspots_fixed"] += 1
            if cur_eid:
                cleared_eids.add(str(cur_eid))
            if execute:
                sets = [f"{nc} = ?", "entity_id = NULL"]
                params = [tgt_name]
                if has_cleaned:
                    sets.append("cleaned_name = ?")
                    params.append(tgt_name)
                if use_addr:
                    sets.append(f"{addr_col} = ?")
                    params.append(tgt_addr)
                params.extend([rid, uid])
                conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ? AND report_uid = ?", tuple(params))

        # r22800 p35 form_16_grants_detail exact names
        if "form_16_grants_detail" in existing_tables:
            nc16 = _resolve_name_col(conn, "form_16_grants_detail", "recipient_name_raw")
            if nc16:
                has_cleaned16 = _get_col(conn, "form_16_grants_detail", ("cleaned_name",)) is not None
                for id_list, tgt_nm in ((R22800_EAST_IDS, "日本共産党佐賀県東部地区委員会"), (R22800_WEST_IDS, "日本共産党佐賀県西部地区委員会")):
                    for rid in id_list:
                        row = conn.execute(
                            f"SELECT {nc16}, entity_id FROM form_16_grants_detail WHERE id = ? AND report_uid = 22800",
                            (rid,),
                        ).fetchone()
                        if row is None or (row[0] or "") == tgt_nm:
                            continue
                        stats["part_d_hotspots_fixed"] += 1
                        if row[1]:
                            cleared_eids.add(str(row[1]))
                        if execute:
                            sets = [f"{nc16} = ?", "entity_id = NULL"]
                            params = [tgt_nm]
                            if has_cleaned16:
                                sets.append("cleaned_name = ?")
                                params.append(tgt_nm)
                            params.append(rid)
                            conn.execute(
                                f"UPDATE form_16_grants_detail SET {', '.join(sets)} WHERE id = ? AND report_uid = 22800",
                                tuple(params),
                            )

        # Part E: Shift-Left sweep (clear entity_id on non-entity garbage & repair OCR misreads)
        for tbl, pref_nc in SWEEP_TABLES:
            if tbl not in existing_tables:
                continue
            nc = _resolve_name_col(conn, tbl, pref_nc)
            if not nc:
                continue
            has_cleaned = _get_col(conn, tbl, ("cleaned_name",)) is not None
            sel_cleaned = "cleaned_name" if has_cleaned else nc
            rows = conn.execute(
                f"SELECT id, entity_id, {nc}, {sel_cleaned} FROM {tbl} WHERE entity_id IS NOT NULL AND entity_id != ''"
            ).fetchall()
            for rid, eid, raw_nm, cl_nm in rows:
                eid_s = str(eid)
                if not eid_s.startswith("D"):
                    continue
                check_nm = (cl_nm or raw_nm or "").strip()
                if is_non_entity_reference_name(check_nm):
                    stats["part_e_non_entity_cleared"] += 1
                    cleared_eids.add(eid_s)
                    if execute:
                        conn.execute(f"UPDATE {tbl} SET entity_id = NULL WHERE id = ?", (rid,))
                    continue
                repaired = repair_political_org_ocr_misreads(check_nm, collapse_spaces=False)
                if repaired and repaired != check_nm and not (check_nm.endswith("支部") and not repaired.endswith("支部")):
                    # Apply only safe targeted Drop 229 OCR transforms here
                    if (
                        "委員会員" in check_nm
                        or "第I区" in check_nm
                        or "第Ｉ区" in check_nm
                        or "P1~" in check_nm
                        or check_nm.startswith(("V ", "v ", "✓ ", "✔ "))
                    ):
                        stats["part_e_ocr_repaired"] += 1
                        cleared_eids.add(eid_s)
                        if execute:
                            sets = [f"{nc} = ?", "entity_id = NULL"]
                            params = [repaired]
                            if has_cleaned:
                                sets.append("cleaned_name = ?")
                                params.append(repaired)
                            params.append(rid)
                            conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ?", tuple(params))

        # Part E2: Repair entity canonical_name for matching Drop 229 transforms (protecting 支部 endings)
        if "entities" in existing_tables:
            for eid_s, etype, cname in conn.execute(
                "SELECT entity_id, entity_type, canonical_name FROM entities WHERE entity_type = 'political_org'"
            ).fetchall():
                cn = (cname or "").strip()
                if not cn:
                    continue
                if is_non_entity_reference_name(cn):
                    cleared_eids.add(str(eid_s))
                    continue
                if any(tok in cn for tok in ("委員会員", "第I区", "第Ｉ区")) or cn.startswith(("V ", "v ", "✓ ", "✔ ")) or "(P1~" in cn:
                    rep = repair_political_org_ocr_misreads(cn, collapse_spaces=False)
                    if rep and rep != cn and not (cn.endswith("支部") and not rep.endswith("支部")):
                        stats["part_e_ocr_repaired"] += 1
                        if execute:
                            conn.execute("UPDATE entities SET canonical_name = ? WHERE entity_id = ?", (rep, eid_s))

        # Part F: Non-R7 explicit detachments
        if include_non_r7 and "base_reports" in existing_tables:
            has_cat = "r7_org_catalog" in existing_tables
            for uid, act in NON_R7_DETACH:
                row = conn.execute(
                    "SELECT fiscal_year, COALESCE(is_active,1) FROM base_reports WHERE report_uid = ?", (uid,)
                ).fetchone()
                if row is None:
                    continue
                cur_fy, cur_act = str(row[0] or ""), int(row[1])
                if act == "non_report":
                    if cur_act == 0:
                        continue
                    stats["part_f_non_r7_detached"] += 1
                    if execute:
                        conn.execute("UPDATE base_reports SET is_active = 0 WHERE report_uid = ?", (uid,))
                        if has_cat:
                            conn.execute(
                                "UPDATE r7_org_catalog SET status = 'non_report', report_uid = NULL WHERE fiscal_year = 'R7' AND report_uid = ?",
                                (uid,),
                            )
                else:
                    if cur_fy == act:
                        continue
                    stats["part_f_non_r7_detached"] += 1
                    if execute:
                        conn.execute("UPDATE base_reports SET fiscal_year = ? WHERE report_uid = ?", (act, uid))
                        if has_cat:
                            conn.execute(
                                "UPDATE r7_org_catalog SET status = 'non_report', report_uid = NULL WHERE fiscal_year = 'R7' AND report_uid = ?",
                                (uid,),
                            )

        if execute:
            conn.commit()

        # Delete zero-reference orphan entities from cleared_eids
        ref_cols = _all_entity_ref_columns(conn)
        if cleared_eids and "entities" in existing_tables:
            to_delete: List[str] = []
            for eid_s in sorted(cleared_eids):
                exists = conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (eid_s,)).fetchone()
                if not exists:
                    continue
                in_use = False
                for tbl, col in ref_cols:
                    hit = conn.execute(f"SELECT 1 FROM {tbl} WHERE {col} = ? LIMIT 1", (eid_s,)).fetchone()
                    if hit:
                        in_use = True
                        break
                if not in_use:
                    to_delete.append(eid_s)
            stats["deleted_zero_ref_entities"] = len(to_delete)
            if execute and to_delete:
                for i in range(0, len(to_delete), 50):
                    chunk = to_delete[i : i + 50]
                    conn.executemany("DELETE FROM entities WHERE entity_id = ?", [(e,) for e in chunk])
                conn.commit()

        # Dangling check across form_* entity_id columns
        dangling: Dict[str, int] = {}
        if "entities" in existing_tables:
            for tbl, col in ref_cols:
                if not tbl.startswith("form_"):
                    continue
                cnt = conn.execute(
                    f"SELECT COUNT(*) FROM {tbl} t WHERE t.{col} IS NOT NULL AND t.{col} != '' "
                    f"AND NOT EXISTS (SELECT 1 FROM entities e WHERE e.entity_id = t.{col})"
                ).fetchone()[0]
                if cnt:
                    dangling[f"{tbl}.{col}"] = int(cnt)

        return {"execute": execute, "stats": stats, "dangling_after": dangling}
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Apply Drop 229 surgical repairs idempotently.")
    ap.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--skip-non-r7", action="store_true")
    args = ap.parse_args()
    res = apply_drop229(Path(args.base_db), execute=args.execute, include_non_r7=not args.skip_non_r7)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res["dangling_after"]:
        raise SystemExit(f"Dangling entity_id references detected: {res['dangling_after']}")


if __name__ == "__main__":
    main()
