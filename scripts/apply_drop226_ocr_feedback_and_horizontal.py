# -*- coding: utf-8 -*-
"""Drop 226 (案A): ocr_feedback #186-#192 fixes + horizontal Families 1-5 cleanup ($0.00).

Operations (idempotent, --dry-run default, chunked commits of 50, WAL):
  Part A: Visually verified (200 DPI, $0.00) fixes across:
    - r22765 (#186/#187): confirmed 令和6年分 (R6) dissolution report -> detach to fiscal_year='R6'
    - r8440 p17 (#189): Msquare MIZUKI Color&Image Office / 多機能型事業所 白い翼
    - r9106 p16 (#191): 不二石橋印刷株式会社 (6380001006374) recovering 4 leaked `No.-*` rows
    - r22447 p10 (#192): 志喜の会 (¥462,590) / 佐々木喜一 (¥55,735)
    - Family 2 verified hotspots (r14504 p5, r9831 p7, r18226 p9, r487 p168, r1564 p44,
      r3859 p37, r1435 p4, r11042 p4, r1647 p3, r1436 p3 [guarded])
    - Family 3a verified hotspots (r3621 p14/p15, r22428 p33, r11699 p15, r22430 p15,
      r11742 p7 [Form その10 misfiled as form_15], r14170 p23, r2569 p22, r13501 p13, r196 p88)
    - Family 5b verified hotspots (r5927 p7, r11792 p47 [split 15 rows], r9749 p148 [split rows 8-16])
  Part B: Family 3b trailing-address split (`split_trailing_address_from_name`)
  Part C: Family 4 (`D -> unidentified_corp/corp`) & Family 5a (`P -> unidentified_corp/corp`)
  Part D: Clear stale `entity_id` links on non-entity reference names (Families 1, 2, 5b)
  Part E: Zero-reference active orphan sweep (single bulk SELECT DISTINCT) + dangling check

Usage:
    python scripts/apply_drop226_ocr_feedback_and_horizontal.py --dry-run
    python scripts/apply_drop226_ocr_feedback_and_horizontal.py --execute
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

from pipeline import domain as pfdb
from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    is_non_entity_reference_name,
    split_trailing_address_from_name,
)
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop220_inter_org_and_p5 import (
    ALL_REF_TABLES,
    audit_dangling_form_entity_ids,
)

SPLIT_TABLES: Tuple[Tuple[str, str, str], ...] = (
    ("form_07_donations", "donor_name_raw", "address_raw"),
    ("form_14_ordinary_expenses", "payee_name_raw", "address_raw"),
    ("form_15_political_expenses", "payee_name_raw", "address_raw"),
    ("form_16_grants_detail", "recipient_name_raw", "office_address_raw"),
)

_FUJI_ISHIBASHI_CORP_NO = "6380001006374"


def _norm_key(text: str, vtrans: Dict[int, str]) -> str:
    s = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", text or ""))
    return s.translate(vtrans) if vtrans else s


def _flush_if_needed(conn: sqlite3.Connection, pending: int, execute: bool, chunk: int = 50) -> int:
    if execute and pending >= chunk:
        conn.commit()
        return 0
    return pending


def _record_old_eid(conn: sqlite3.Connection, tbl: str, rid: int, touched_eids: Set[str]) -> None:
    row = conn.execute(f"SELECT entity_id FROM {tbl} WHERE id = ?", (rid,)).fetchone()
    if row and row[0]:
        touched_eids.add(str(row[0]))


def _update_f15_row(
    conn: sqlite3.Connection,
    rid: int,
    *,
    payee: Optional[str] = None,
    addr: Optional[str] = None,
    purpose: Optional[str] = None,
    date_str: Optional[str] = None,
    amount: Optional[int] = None,
    entity_id: Optional[str] = None,
    vtrans: Dict[int, str],
    touched_eids: Set[str],
    execute: bool,
    stats: Dict[str, Any],
) -> int:
    row = conn.execute(
        "SELECT payee_name_raw, cleaned_name, address_raw, purpose_raw, date_str, amount, entity_id "
        "FROM form_15_political_expenses WHERE id = ?",
        (rid,),
    ).fetchone()
    if row is None:
        return 0
    cur_raw, cur_cl, cur_addr, cur_purp, cur_date, cur_amt, cur_eid = row
    sets: List[str] = []
    vals: List[Any] = []
    if payee is not None and (cur_cl != payee or cur_raw != payee):
        sets.extend(["payee_name_raw = ?", "cleaned_name = ?", "name_entity_key = ?"])
        vals.extend([payee, payee, _norm_key(payee, vtrans)])
    if addr is not None and (cur_addr or "") != addr:
        sets.append("address_raw = ?")
        vals.append(addr)
    if purpose is not None and (cur_purp or "") != purpose:
        sets.append("purpose_raw = ?")
        vals.append(purpose)
    if date_str is not None and (cur_date or "") != date_str:
        sets.append("date_str = ?")
        vals.append(date_str)
    if amount is not None and cur_amt != amount:
        sets.append("amount = ?")
        vals.append(amount)
    target_eid = entity_id if entity_id is not None else None
    if sets or (cur_eid or None) != target_eid:
        if (cur_eid or None) != target_eid:
            sets.append("entity_id = ?")
            vals.append(target_eid)
        elif sets and entity_id is None and cur_eid is not None:
            sets.append("entity_id = NULL")
        if not sets:
            return 0
        if cur_eid:
            touched_eids.add(str(cur_eid))
        stats["part_a_updates"] += 1
        if execute:
            vals.append(rid)
            conn.execute(f"UPDATE form_15_political_expenses SET {', '.join(sets)} WHERE id = ?", vals)
            return 1
    return 0


def _delete_f15_guarded(
    conn: sqlite3.Connection,
    rid: int,
    where_sql: str,
    params: Tuple[Any, ...],
    touched_eids: Set[str],
    execute: bool,
    stats: Dict[str, Any],
) -> int:
    row = conn.execute(
        f"SELECT entity_id FROM form_15_political_expenses WHERE id = ? AND {where_sql}",
        (rid, *params),
    ).fetchone()
    if row is None:
        return 0
    if row[0]:
        touched_eids.add(str(row[0]))
    stats["part_a_deletes"] += 1
    if execute:
        conn.execute(f"DELETE FROM form_15_political_expenses WHERE id = ? AND {where_sql}", (rid, *params))
        return 1
    return 0


def apply_drop226(conn: sqlite3.Connection, *, execute: bool = False) -> Dict[str, Any]:
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_clusters = "entity_clusters" in existing_tables
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))
    dangling_before = audit_dangling_form_entity_ids(conn)
    touched_eids: Set[str] = set()
    pending = 0

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "r22765_detached_r6": 0,
        "part_a_updates": 0,
        "part_a_deletes": 0,
        "part_a_inserts": 0,
        "part_b_addr_splits": 0,
        "part_c_f4_d_reclass": 0,
        "part_c_f5a_p_reclass": 0,
        "part_d_non_entity_cleared": 0,
        "deleted_zero_ref_entities": 0,
        "part_b_samples": [],
        "part_c_f4_samples": [],
        "part_c_f5a_samples": [],
        "part_d_samples": [],
        "dangling_before": dangling_before,
        "dangling_after": {},
    }

    # ------------------------------------------------------------------
    # Part A1. r22765 (立憲民主党静岡県第1区総支部, #186/#187) -> detach R6
    # ------------------------------------------------------------------
    if "base_reports" in existing_tables:
        r22765 = conn.execute(
            "SELECT fiscal_year, org_entity_id FROM base_reports WHERE report_uid = 22765"
        ).fetchone()
        if r22765 is not None and r22765[0] == "R7":
            stats["r22765_detached_r6"] = 1
            if execute:
                conn.execute("UPDATE base_reports SET fiscal_year = 'R6' WHERE report_uid = 22765")
                if "form_01_cover" in existing_tables:
                    conn.execute("UPDATE form_01_cover SET fiscal_year = 'R6' WHERE report_uid = 22765")
                pending += 1
        if "r7_org_catalog" in existing_tables:
            cat_hit = conn.execute(
                "SELECT 1 FROM r7_org_catalog WHERE org_key = ? AND report_uid = 22765",
                ("22:DISS:立憲民主党静岡県第1区総支部",),
            ).fetchone()
            if cat_hit is not None:
                if stats["r22765_detached_r6"] == 0:
                    stats["r22765_detached_r6"] = 1
                if execute:
                    conn.execute(
                        "DELETE FROM r7_org_catalog WHERE org_key = ? AND report_uid = 22765",
                        ("22:DISS:立憲民主党静岡県第1区総支部",),
                    )
                    pending += 1

    # ------------------------------------------------------------------
    # Part A2. Visually verified form_15 fixes (200 DPI, $0.00)
    # ------------------------------------------------------------------
    if "form_15_political_expenses" in existing_tables:
        has_fuji = (
            conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (_FUJI_ISHIBASHI_CORP_NO,)).fetchone()
            is not None
        )
        fuji_eid = _FUJI_ISHIBASHI_CORP_NO if has_fuji else None

        # #189 r8440 p17
        pending += _update_f15_row(
            conn, 321743, payee="多機能型事業所 白い翼", addr="神奈川県藤沢市藤沢1051-5-3F",
            purpose="政治活動に係る補助等包括業務(1月分)", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        for rid in (321744, 321746, 321747):
            pending += _update_f15_row(
                conn, rid, payee="Msquare MIZUKI Color&Image Office",
                addr="横浜市神奈川区栄町5-1横浜クリエーションスクエア14階",
                vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )
        for rid in (321750, 321751, 321754):
            pending += _update_f15_row(
                conn, rid, payee="Msquare MIZUKI Color&Image Office",
                addr="横浜市戸塚区品濃町550-7広進ビル3階",
                vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )

        # #191 r9106 p16 (receipt No.-* leak via ditto)
        for rid in (334464, 334465, 334466, 334467, 334469, 334470, 334471, 334472):
            pending += _update_f15_row(
                conn, rid, payee="不二石橋印刷株式会社", addr="福島県郡山市田村町上行合字西川原9-2",
                purpose="チラシ印刷", entity_id=fuji_eid, vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )

        # #192 r22447 p10
        pending += _delete_f15_guarded(
            conn, 575806, "amount IS NULL AND payee_name_raw LIKE ?", ("%以伯伯%",),
            touched_eids, execute, stats,
        )
        pending += _update_f15_row(
            conn, 575807, payee="志喜の会", addr="京都府京都市左京区下鴨芝本町57番地の14",
            purpose="借入金の返済", date_str="R7/8/12", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 575808, payee="佐々木喜一", addr="京都府京都市左京区下鴨芝本町57番地の14",
            purpose="自己資金の返還", date_str="R7/12/3", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )

        # Family 2 hotspots
        pending += _update_f15_row(
            conn, 400046, payee="株式会社関東建設工業", addr="太田市飯田町1547",
            purpose="令和5年11月28日の寄附に対しての返金", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 400047, payee="株式会社グンエイ", addr="太田市飯田町812",
            purpose="令和5年11月27日の寄附に対しての返金", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _delete_f15_guarded(
            conn, 542741, "amount = 1111911 AND payee_name_raw = ?", ("広報費",),
            touched_eids, execute, stats,
        )
        pending += _update_f15_row(
            conn, 508474, payee="桂 辰治", addr="兵庫県神戸市兵庫区吉田町1-1-3-406",
            purpose="借入金返済", date_str="R7.11.13", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )

        # r1564 p44 (form_16 printed page parsed into form_15)
        for rid in (247481, 247482):
            pending += _delete_f15_guarded(conn, rid, "amount IS NULL", (), touched_eids, execute, stats)
        for rid in (247483, 247484, 247485, 247486):
            pending += _update_f15_row(conn, rid, payee="参政党", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats)
        r1564_map = [
            (247487, "参政党埼玉第3支部", None),
            (247488, "参政党埼玉第16支部", 5000),
            (247489, "参政党埼玉第1支部", 54011),
            (247490, "参政党埼玉第2支部", 36000),
            (247491, "参政党埼玉第3支部", None),
            (247492, "参政党埼玉第4支部", None),
            (247493, "参政党埼玉第5支部", 55000),
            (247494, "参政党埼玉第6支部", None),
            (247495, "参政党埼玉第7支部", None),
            (247496, "参政党埼玉第8支部", None),
            (247497, "参政党埼玉第9支部", None),
        ]
        for rid, nm, amt in r1564_map:
            pending += _update_f15_row(conn, rid, payee=nm, amount=amt, vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats)

        # r3859 p37 (form_16 printed page parsed into form_15)
        r3859_map = [
            (263621, "自由民主党茨木市支部"),
            (263622, "自由民主党茨木市支部"),
            (263623, "自由民主党茨木市支部"),
            (263624, "自由民主党箕面支部"),
            (263625, "自由民主党箕面支部"),
            (263626, "自由民主党豊能町支部"),
            (263627, "自由民主党能勢町支部"),
            (263628, "自由民主党能勢町支部"),
            (263629, "自由民主党大阪府支部連合会"),
            (263630, "自由民主党大阪府支部連合会"),
            (263631, "自由民主党豊能町支部"),
        ]
        for rid, nm in r3859_map:
            pending += _update_f15_row(conn, rid, payee=nm, vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats)

        # Family 3a hotspots
        pending += _update_f15_row(
            conn, 262774, payee="株式会社産経アドス", addr="大阪市浪速区湊町2丁目1番57号 難波サンケイビル9F",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 262777, payee="株式会社電通沖縄", addr="沖縄県那覇市久茂地3丁目21番1号",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 262778, payee="PoliLab合同会社", addr="大阪市中央区南本町4-5-7 東亜ビル507A",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 262779, payee="大毎広告株式会社", addr="大阪市北区梅田3-4-5",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        for rid, amt in ((262781, None), (262785, 110000), (262786, 110000), (262787, None), (262788, None)):
            pending += _update_f15_row(
                conn, rid, payee="株式会社イイダコーポレーション", addr="大阪府大東市中垣内6丁目7番19号",
                amount=amt, vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )
        for rid in (262782, 262783):
            pending += _update_f15_row(
                conn, rid, payee="株式会社電通", addr="東京都港区東新橋1-8-1",
                vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )
        pending += _update_f15_row(
            conn, 262784, payee="株式会社読売連合広告社", addr="大阪市北区野崎町5-9 読売大阪ビル",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _delete_f15_guarded(
            conn, 262789, "amount = 7525322 AND payee_name_raw IS NULL", (), touched_eids, execute, stats,
        )
        for rid in (574873, 574874):
            pending += _update_f15_row(
                conn, rid, payee="佐藤まさひさ事務所", addr="東京都新宿区市谷本村町3-20 新盛堂ビル4階",
                vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )
        pending += _update_f15_row(
            conn, 447351, payee="山野印刷株式会社", addr="東京都中央区日本橋浜町1-2-1 日本橋浜町プレイス9F",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 575069, payee="株式会社ベストプランニング", addr="東京都新宿区新宿6-28-7新宿イーストコートビル9F",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        # r11742 p7: Form その10 income rows misfiled into form_15
        for rid in (521919, 521920):
            pending += _delete_f15_guarded(
                conn, rid, "payee_name_raw LIKE ?", ("%東京プリンスホテル%",), touched_eids, execute, stats,
            )
        pending += _update_f15_row(
            conn, 526389, payee="ANA CROWNE PLAZA KOBE", addr="神戸市中央区北野町1丁目",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 257293, payee="参政党", addr="東京都港区赤坂3丁目4番3号 赤坂マカベビル5階",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 495159, payee="株式会社TCフォーラム", addr="東京都新宿区西新宿7-2-4 新宿喜楓ビル4階",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        pending += _update_f15_row(
            conn, 504435, payee="株式会社大広メディアックス", addr="大阪市北区中之島セントラルタワー12階",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )

        # Family 5b hotspots: r5927 p7
        r5927_rows = [
            (283770, "ニューウェルシティ出雲", "出雲市塩冶有原町2-15-1", "R7.1.9", "会議費", 53100),
            (283771, "ラピタ", "出雲市今市町87", "R7.2.20", "会場費", 93577),
            (283772, "ニューウェルシティ出雲", "出雲市塩冶有原町2-15-1", "R7.7.17", "会議費", 70900),
            (283773, "ニューウェルシティ出雲", "出雲市塩冶有原町2-15-1", "R7.10.20", "会議費", 56200),
            (283774, "ニューウェルシティ出雲", "出雲市塩冶有原町2-15-1", "R7.12.23", "会議費", 70900),
        ]
        for rid, nm, addr, dt, purp, amt in r5927_rows:
            pending += _update_f15_row(
                conn, rid, payee=nm, addr=addr, date_str=dt, purpose=purp, amount=amt,
                vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )

        # Family 5b hotspot: r11792 p47 (split 15 rows from fused row id=459208)
        r11792_check = conn.execute(
            "SELECT report_uid, file_id, job_id, page_no, extracted_at, row_kind, item_category, payee_name_raw, entity_id "
            "FROM form_15_political_expenses WHERE id = 459208"
        ).fetchone()
        if r11792_check is not None and str(r11792_check[7] or "").startswith("R7/5/30"):
            r_uid, f_id, j_id, p_no, ex_at, r_kind, i_cat, _, old_eid = r11792_check
            if old_eid:
                touched_eids.add(str(old_eid))
            r11792_specs = [
                (0, "R7/2/28", 1000000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (1, "R7/3/28", 5500000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (2, "R7/4/28", 1000000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (3, "R7/5/30", 2500000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (4, "R7/6/30", 3000000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (5, "R7/7/31", 3500000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (6, "R7/8/29", 2600000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (7, "R7/9/29", 3000000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (8, "R7/10/30", 2300000, "自由民主党岡山県第三選挙区支部", "岡山県笠岡市中央町31-1", "寄附"),
                (9, "R7/8/5", 50000, "一般財団法人国民政治協会", "東京都千代田区平河町2-6-1", "寄附"),
                (10, "R7/8/5", 75000, "自由民主党本部", "東京都千代田区永田町1-11-23", "寄附"),
                (11, "R7/9/5", 75000, "自由民主党本部", "東京都千代田区永田町1-11-23", "寄附"),
                (12, "R7/10/9", 75000, "自由民主党本部", "東京都千代田区永田町1-11-23", "寄附"),
                (13, "R7/11/10", 75000, "自由民主党本部", "東京都千代田区永田町1-11-23", "寄附"),
                (14, "R7/12/8", 75000, "自由民主党本部", "東京都千代田区永田町1-11-23", "寄附"),
            ]
            s0 = r11792_specs[0]
            stats["part_a_updates"] += 1
            if execute:
                conn.execute(
                    "UPDATE form_15_political_expenses SET row_index=?, date_str=?, amount=?, payee_name_raw=?, "
                    "cleaned_name=?, name_entity_key=?, address_raw=?, purpose_raw=?, entity_id=NULL WHERE id=459208",
                    (s0[0], s0[1], s0[2], s0[3], s0[3], _norm_key(s0[3], vtrans), s0[4], s0[5]),
                )
                pending += 1
            for r_idx, dt, amt, nm, addr, purp in r11792_specs[1:]:
                stats["part_a_inserts"] += 1
                if execute:
                    conn.execute(
                        "INSERT INTO form_15_political_expenses("
                        "report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, "
                        "item_category, purpose_raw, amount, date_str, payee_name_raw, cleaned_name, "
                        "name_entity_key, address_raw, entity_id"
                        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                        (r_uid, f_id, j_id, p_no, r_idx, ex_at, r_kind, i_cat, purp, amt, dt, nm, nm, _norm_key(nm, vtrans), addr),
                    )
                    pending += 1

        # Family 5b hotspot: r9749 p148 (fix rows 2-7, 15 + split rows 8-13, 14, 16)
        for rid in (521723, 521724, 521725, 521726, 521727, 521728):
            pending += _update_f15_row(
                conn, rid, payee="21世紀政策研究会十勝支部", addr="北海道帯広市西6条南16丁目14郷ビル5階",
                purpose="寄附金", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            )
        pending += _update_f15_row(
            conn, 521730, payee="21世紀政策研究会オホーツク支部", addr="北海道北見市本町5-1-15大谷ビル",
            purpose="寄附金", vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        )
        r9749_check = conn.execute(
            "SELECT report_uid, file_id, job_id, page_no, extracted_at, row_kind, item_category, payee_name_raw, entity_id "
            "FROM form_15_political_expenses WHERE id = 521729"
        ).fetchone()
        if r9749_check is not None and str(r9749_check[7] or "").startswith("R7/8/28"):
            r_uid, f_id, j_id, p_no, ex_at, r_kind, i_cat, _, old_eid = r9749_check
            if old_eid:
                touched_eids.add(str(old_eid))
            tokachi_addr = "北海道帯広市西6条南16丁目14郷ビル5階"
            okh_addr = "北海道北見市本町5-1-15大谷ビル"
            stats["part_a_updates"] += 1
            if execute:
                conn.execute(
                    "UPDATE form_15_political_expenses SET date_str=?, amount=?, payee_name_raw=?, "
                    "cleaned_name=?, name_entity_key=?, address_raw=?, purpose_raw=?, entity_id=NULL WHERE id=521729",
                    ("R7/7/29", 2400000, "21世紀政策研究会十勝支部", "21世紀政策研究会十勝支部",
                     _norm_key("21世紀政策研究会十勝支部", vtrans), tokachi_addr, "寄附金"),
                )
                pending += 1
            r9749_inserts = [
                (9, "R7/8/28", 989000, "21世紀政策研究会十勝支部", tokachi_addr),
                (10, "R7/9/26", 800000, "21世紀政策研究会十勝支部", tokachi_addr),
                (11, "R7/10/29", 1000000, "21世紀政策研究会十勝支部", tokachi_addr),
                (12, "R7/11/27", 1000000, "21世紀政策研究会十勝支部", tokachi_addr),
                (13, "R7/12/26", 900000, "21世紀政策研究会十勝支部", tokachi_addr),
                (14, "R7/2/25", 1000000, "21世紀政策研究会オホーツク支部", okh_addr),
                (16, "R7/6/24", 1000000, "21世紀政策研究会オホーツク支部", okh_addr),
            ]
            for r_idx, dt, amt, nm, addr in r9749_inserts:
                stats["part_a_inserts"] += 1
                if execute:
                    conn.execute(
                        "INSERT INTO form_15_political_expenses("
                        "report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, "
                        "item_category, purpose_raw, amount, date_str, payee_name_raw, cleaned_name, "
                        "name_entity_key, address_raw, entity_id"
                        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                        (r_uid, f_id, j_id, p_no, r_idx, ex_at, r_kind, i_cat, "寄附金", amt, dt, nm, nm, _norm_key(nm, vtrans), addr),
                    )
                    pending += 1

    # Part A3. r14504 p5 form_07 (杉尾秀哉)
    if "form_07_donations" in existing_tables:
        for rid in (1018768, 1018769, 1018770, 1018771, 1018772):
            row = conn.execute(
                "SELECT donor_name_raw, cleaned_name, address_raw, entity_id FROM form_07_donations WHERE id = ?",
                (rid,),
            ).fetchone()
            if row and str(row[1] or row[0] or "") != "杉尾 秀哉":
                if row[3]:
                    touched_eids.add(str(row[3]))
                stats["part_a_updates"] += 1
                if execute:
                    conn.execute(
                        "UPDATE form_07_donations SET donor_name_raw='杉尾 秀哉', cleaned_name='杉尾 秀哉', "
                        "name_entity_key=?, address_raw='長野市大字稲葉1812プレジールリエゾン3-A', entity_id=NULL WHERE id=?",
                        (_norm_key("杉尾 秀哉", vtrans), rid),
                    )
                    pending += 1

    # Part A4. form_05 grant-purpose-in-name hotspots (r1435, r11042, r1647, r1436 guarded)
    if "form_05_grant_income" in existing_tables:
        f05_specs = [
            (1435, 4, "%赤坂マカベビル%", "cleaned_name IN ('支部活動費', '選挙供託金')", "参政党"),
            (11042, 4, "%赤坂マカベビル%", "cleaned_name LIKE '本部より%'", "参政党"),
            (1647, 3, "%高砂3-6-16%", "cleaned_name = '交付金'", "立憲民主党埼玉県総支部連合会"),
        ]
        # Only update r1436 p3 if r1435's cover address matches 小松原
        if "form_01_cover" in existing_tables:
            r1435_cov = conn.execute(
                "SELECT office_address_raw FROM form_01_cover WHERE report_uid = 1435"
            ).fetchone()
            if r1435_cov and "小松原" in str(r1435_cov[0] or ""):
                f05_specs.append((1436, 3, "%小松原%", "cleaned_name = '支部活動費'", "参政党和歌山県支部連合会"))

        for ruid, pno, addr_like, cond_sql, target_nm in f05_specs:
            rows = conn.execute(
                f"SELECT id, entity_id FROM form_05_grant_income "
                f"WHERE report_uid = ? AND page_no = ? AND office_address_raw LIKE ? AND {cond_sql}",
                (ruid, pno, addr_like),
            ).fetchall()
            for rid, old_eid in rows:
                if old_eid:
                    touched_eids.add(str(old_eid))
                stats["part_a_updates"] += 1
                if execute:
                    conn.execute(
                        "UPDATE form_05_grant_income SET cleaned_name = ?, name_entity_key = ?, entity_id = NULL WHERE id = ?",
                        (target_nm, _norm_key(target_nm, vtrans), rid),
                    )
                    pending += 1

    pending = _flush_if_needed(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part B. Family 3b trailing-address split
    # ------------------------------------------------------------------
    for tbl, raw_col, addr_col in SPLIT_TABLES:
        if tbl not in existing_tables:
            continue
        tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
        if not {"id", "cleaned_name", "entity_id"} <= tcols:
            continue
        has_addr = addr_col in tcols
        has_ekey = "name_entity_key" in tcols
        sel_addr = f"COALESCE({addr_col}, '')" if has_addr else "''"
        rows = conn.execute(
            f"SELECT id, COALESCE(cleaned_name, ''), COALESCE({raw_col}, ''), {sel_addr}, entity_id "
            f"FROM {tbl} WHERE LENGTH(COALESCE(cleaned_name, {raw_col}, '')) >= 8"
        ).fetchall()
        for rid, cl_nm, raw_nm, cur_addr, cur_eid in rows:
            eff = str(cl_nm or raw_nm or "").strip()
            new_nm, ext_addr = split_trailing_address_from_name(eff)
            if not ext_addr or new_nm == eff:
                continue
            if cur_eid:
                touched_eids.add(str(cur_eid))
            stats["part_b_addr_splits"] += 1
            if len(stats["part_b_samples"]) < 40:
                stats["part_b_samples"].append(
                    {"table": tbl, "id": rid, "old": eff, "name": new_nm, "addr": ext_addr}
                )
            if execute:
                sets = ["cleaned_name = ?", "entity_id = NULL"]
                vals: List[Any] = [new_nm]
                if has_ekey:
                    sets.append("name_entity_key = ?")
                    vals.append(_norm_key(new_nm, vtrans))
                if has_addr and not str(cur_addr or "").strip():
                    sets.append(f"{addr_col} = ?")
                    vals.append(ext_addr)
                vals.append(rid)
                conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ?", vals)
                pending += 1
                pending = _flush_if_needed(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part C. Family 4 (D -> non-pol corp) & Family 5a (P -> corp/pol org)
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
        tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
        if not {"id", col} <= tcols:
            continue
        has_cl = "cleaned_name" in tcols
        raw_col = next((c for c in tcols if c.endswith("_name_raw")), None)
        nm_expr = (
            f"COALESCE(t.cleaned_name, t.{raw_col}, e.canonical_name)"
            if (has_cl and raw_col)
            else ("COALESCE(t.cleaned_name, e.canonical_name)" if has_cl else "e.canonical_name")
        )
        # C1: Family 4 (D entities matching explicit non-political corp/association)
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
            ent_nm_s = str(ent_nm or "").strip()
            if (
                eff
                and is_explicit_non_political_corp_name(clean_name(eff).cleaned_text)
                and not (ent_nm_s and not is_explicit_non_political_corp_name(ent_nm_s) and "目田" in eff)
            ):
                touched_eids.add(eid_s)
                stats["part_c_f4_d_reclass"] += 1
                if len(stats["part_c_f4_samples"]) < 30:
                    stats["part_c_f4_samples"].append({"table": tbl, "id": rid, "old_eid": eid_s, "name": eff})
                if execute:
                    conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                    pending += 1
                    pending = _flush_if_needed(conn, pending, execute)

        # C2: Family 5a (P entities matching corporate/legal prefix or org type)
        p_rows = conn.execute(
            f"""
            SELECT t.id, t.{col}, {nm_expr}, e.canonical_name
            FROM {tbl} t
            JOIN entities e ON t.{col} = e.entity_id
            WHERE e.status = 'active' AND e.entity_type = 'individual'
            """
        ).fetchall()
        for rid, eid_val, row_nm, ent_nm in p_rows:
            eid_s = str(eid_val)
            eff = str(row_nm or ent_nm or "").strip()
            if not eff:
                continue
            rec_type = pfdb.infer_recipient_type(eff, is_other_aggregate=False, matched_org_id=None)
            if rec_type in ("法人その他の団体", "政治団体"):
                touched_eids.add(eid_s)
                stats["part_c_f5a_p_reclass"] += 1
                if len(stats["part_c_f5a_samples"]) < 30:
                    stats["part_c_f5a_samples"].append(
                        {"table": tbl, "id": rid, "old_eid": eid_s, "name": eff, "new_type": rec_type}
                    )
                if execute:
                    conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                    pending += 1
                    pending = _flush_if_needed(conn, pending, execute)

        # Part D: Non-entity reference names (Families 1, 2, 5b) still carrying an entity_id
        if has_cl:
            ne_rows = conn.execute(
                f"SELECT id, {col}, COALESCE(cleaned_name, '') FROM {tbl} "
                f"WHERE {col} IS NOT NULL AND {col} != '' AND COALESCE(cleaned_name, '') != ''"
            ).fetchall()
            for rid, eid_val, cl_nm in ne_rows:
                if is_non_entity_reference_name(str(cl_nm)):
                    touched_eids.add(str(eid_val))
                    stats["part_d_non_entity_cleared"] += 1
                    if len(stats["part_d_samples"]) < 30:
                        stats["part_d_samples"].append({"table": tbl, "id": rid, "old_eid": str(eid_val), "name": str(cl_nm)})
                    if execute:
                        conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                        pending += 1
                        pending = _flush_if_needed(conn, pending, execute)

    if execute and pending > 0:
        conn.commit()
        pending = 0

    # ------------------------------------------------------------------
    # Part E. Strict zero-reference active orphan sweep (single bulk scan)
    # ------------------------------------------------------------------
    if execute and touched_eids:
        referenced_eids: Set[str] = set()
        for tbl, col in ALL_REF_TABLES:
            if tbl not in existing_tables:
                continue
            for (ref_eid,) in conn.execute(
                f"SELECT DISTINCT {col} FROM {tbl} WHERE {col} IS NOT NULL AND {col} != ''"
            ).fetchall():
                referenced_eids.add(str(ref_eid))
        candidates = sorted(touched_eids - referenced_eids)
        for eid in candidates:
            ent_row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
            if ent_row is None or ent_row[0] != "active":
                continue
            if has_clusters:
                conn.execute(
                    "DELETE FROM entity_clusters WHERE entity_id = ? OR unique_entity_id = ?",
                    (eid, eid),
                )
            conn.execute("DELETE FROM entities WHERE entity_id = ?", (eid,))
            stats["deleted_zero_ref_entities"] += 1
            pending += 1
            pending = _flush_if_needed(conn, pending, execute)
        if pending > 0:
            conn.commit()

    dangling_after = audit_dangling_form_entity_ids(conn)
    stats["dangling_after"] = dangling_after
    if dangling_after:
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 226: {dangling_after}")
    return stats


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 226: ocr_feedback #186-#192 + horizontal cleanup.")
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
        stats = apply_drop226(conn, execute=execute)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
