# -*- coding: utf-8 -*-
"""Drop 190: Visually verified Wave 1 A-2 fixes, top-3 subtotal spike replacements, and L1 branch OCR re-cleanse ($0.00).

All row edits in this script were visually verified on high-DPI rendered PDF pages under
scratch/visual_audit/. Zero number tampering; every amount matches printed PDF & page subtotals.

Safety invariants:
  - Cost $0.00 (no paid API, no OCR).
  - Default --dry-run; pass --apply to commit.
  - WAL mode, timeout=60.0, chunked commits every 50 rows.
  - Bidirectional sync_entity_sequences(base, batch) and (batch, base).
  - resolver=None when looking up/registering political_org entities.
  - NEVER modifies form_02_summary or form_13_expense_summary.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from pipeline.entity_id import register_or_get_entity, sync_entity_sequences
from pipeline.entity_id.registry import sync_clusters_from_entities
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso
from pipeline.org_matching import build_political_org_reconcile_key, normalize_compact_text
from pipeline.paths import get_default_base_db, get_default_batch_db

configure_utf8_stdio()

_U9659_P53_ROWS: List[Tuple[str, int, str, str, str, str]] = [
    ("日経テレコン利用料", 82725, "R7/6/25", "2025-06-25", "(株)日本経済社", "東京都港区元赤坂1-2-7"),
    ("印刷・発送代", 599320, "R7/6/25", "2025-06-25", "(株)藤印刷", "東京都千代田区飯田橋2-13-1"),
    ("資料代", 199100, "R7/7/25", "2025-07-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("資料代", 82500, "R7/7/25", "2025-07-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("資料代", 396000, "R7/7/25", "2025-07-25", "(株)時事通信社", "東京都中央区銀座5-15-8"),
    ("日経テレコン利用料", 74426, "R7/7/25", "2025-07-25", "(株)日本経済社", "東京都港区元赤坂1-2-7"),
    ("DVD-ROM", 99000, "R7/7/28", "2025-07-28", "(株)朝日新聞社", "東京都中央区築地5-3-2"),
    ("資料代", 82500, "R7/8/25", "2025-08-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("資料代", 199100, "R7/8/25", "2025-08-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("日経テレコン利用料", 375100, "R7/9/10", "2025-09-10", "(株)日本経済社", "東京都港区元赤坂1-2-7"),
    ("資料代", 82500, "R7/9/25", "2025-09-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("資料代", 199100, "R7/9/25", "2025-09-25", "(一社)共同通信社", "東京都港区東新橋1-7-1"),
    ("書籍代", 227240, "R7/9/25", "2025-09-25", "(株)国政情報センター", "東京都渋谷区円山町5-4"),
    ("日経テレコン利用料", 81537, "R7/9/25", "2025-09-25", "(株)日本経済社", "東京都港区元赤坂1-2-7"),
    ("日経テレコン利用料", 82049, "R7/9/25", "2025-09-25", "(株)日本経済社", "東京都港区元赤坂1-2-7"),
]

_U3298_P3_ROWS: List[Tuple[str, int, str, str, str, str]] = [
    ("日本維新の会", 2000000, "2025/1/24", "2025-01-24", "大阪府大阪市中央区島之内1-17-16 三栄長堀ビル", "助成金"),
    ("日本維新の会", 2000000, "2025/4/25", "2025-04-25", "大阪府大阪市中央区島之内1-17-16 三栄長堀ビル", "助成金"),
    ("日本維新の会", 2000000, "2025/7/25", "2025-07-25", "大阪府大阪市中央区島之内1-17-16 三栄長堀ビル", "助成金"),
    ("日本維新の会", 2000000, "2025/10/24", "2025-10-24", "大阪府大阪市中央区島之内1-17-16 三栄長堀ビル", "助成金"),
]

_U9468_P31_REMARKS = ["*412", "*413", "*414", "*415", "*416", "*417", "*418"] + [""] * 8


def _open_rw(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    return conn


def _verify_sums() -> None:
    assert sum(r[1] for r in _U9659_P53_ROWS) == 2_862_197
    assert sum(r[1] for r in _U3298_P3_ROWS) == 8_000_000
    assert len(_U9468_P31_REMARKS) == 15


def _build_canonical_org_lookup(conn: sqlite3.Connection) -> Dict[str, List[Tuple[str, str, str]]]:
    """Map reconcile key -> [(entity_id, org_name, pref_code)] for active R7 political_org reports."""
    out: Dict[str, List[Tuple[str, str, str]]] = {}
    for eid, nm, pc in conn.execute(
        """
        SELECT DISTINCT o.entity_id, o.org_name, COALESCE(NULLIF(o.pref_code, ''), '00')
          FROM core_organizations o
          JOIN core_reports r ON r.org_entity_id = o.entity_id
         WHERE r.fiscal_year = 'R7'
        """
    ).fetchall():
        k = build_political_org_reconcile_key(str(nm or ""))
        if k:
            out.setdefault(k, []).append((str(eid), str(nm), str(pc).zfill(2)))
    return out


def _apply_targeted_visual_fixes(conn: sqlite3.Connection, apply: bool, stats: Dict[str, int]) -> None:
    now = utc_now_iso()

    def run_sql(sql: str, params: Tuple[Any, ...] = ()) -> int:
        if not apply:
            return 0
        return conn.execute(sql, params).rowcount or 0

    # 1. u7697 p.25: OCR misread '党費' as '覚覚' (NO amount change -> auto 科目差)
    c = conn.execute(
        "SELECT COUNT(*) FROM form_15_political_expenses WHERE id IN (311457, 311468) AND report_uid = 7697"
    ).fetchone()[0]
    stats["u7697_dues_rows"] = c
    run_sql(
        """
        UPDATE form_15_political_expenses
           SET purpose_raw = '党費', confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
         WHERE id IN (311457, 311468) AND report_uid = 7697
        """
    )

    # 2. u470 form_16 fid=470 p.9: id=56033 70,020 -> 700 (exact raw_text & printed PNG)
    r = conn.execute(
        "SELECT amount FROM form_16_grants_detail WHERE id = 56033 AND report_uid = 470"
    ).fetchone()
    if r and int(r[0] or 0) != 700:
        stats["u470_fix"] = 1
        run_sql(
            """
            UPDATE form_16_grants_detail
               SET amount = 700, office_address_raw = '東京都港区赤坂3-4-3 赤坂マカベビル5階',
                   confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id = 56033 AND report_uid = 470
            """
        )

    # 3. u5060 form_16 fid=5082 p.10: 2-line payee 自由民主党山形県第二選挙区支部 + delete orphan 32525
    r5060 = conn.execute(
        "SELECT id FROM form_16_grants_detail WHERE id = 32524 AND report_uid = 5060"
    ).fetchone()
    if r5060:
        stats["u5060_fix"] = 1
        run_sql(
            """
            UPDATE form_16_grants_detail
               SET recipient_name_raw = '自由民主党山形県第二選挙区支部',
                   cleaned_name = '自由民主党山形県第二選挙区支部',
                   name_entity_key = '自由民主党山形県第二選挙区支部',
                   office_address_raw = '米沢市金池2-1-11',
                   date_str = 'R6.4.12',
                   entity_id = 'D000000005930',
                   confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id = 32524 AND report_uid = 5060
            """
        )
        run_sql("DELETE FROM form_16_grants_detail WHERE id = 32525 AND report_uid = 5060")

    # 4. u10278 form_15 fid=10373 p.6: 2-line payee 自由民主党長崎県支部連合会
    r10278 = conn.execute(
        "SELECT id FROM form_15_political_expenses WHERE id = 404755 AND report_uid = 10278"
    ).fetchone()
    if r10278:
        stats["u10278_fix"] = 1
        run_sql(
            """
            UPDATE form_15_political_expenses
               SET payee_name_raw = '自由民主党長崎県支部連合会',
                   cleaned_name = '自由民主党長崎県支部連合会',
                   name_entity_key = '自由民主党長崎県支部連合会',
                   entity_id = 'D000000013758',
                   confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id = 404755 AND report_uid = 10278
            """
        )

    # 5. u11680 form_15 fid=13834 p.27: vertical-rule 15 -> 75,000 (exact subtotal 395,000)
    r11680 = conn.execute(
        "SELECT amount FROM form_15_political_expenses WHERE id = 446202 AND report_uid = 11680"
    ).fetchone()
    if r11680 and int(r11680[0] or 0) != 75000:
        stats["u11680_fix"] = 1
        run_sql(
            """
            UPDATE form_15_political_expenses
               SET amount = 75000, confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id = 446202 AND report_uid = 11680
            """
        )

    # 6. u9691 form_07 fid=9781: visually verified p.77, p.87, p.102, p.107, p.108, p.111
    # 6a. p.77 卓然会 (add missing row 1 R7/8/8, fix 841375..841378)
    has_takunen_r1 = conn.execute(
        "SELECT 1 FROM form_07_donations WHERE file_id = 9781 AND page_no = 77 AND date_iso = '2025-08-08' AND amount = 75000"
    ).fetchone()
    if not has_takunen_r1:
        stats["u9691_p77_insert"] = 1
        run_sql(
            """
            INSERT INTO form_07_donations (
                report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                raw_text, extracted_at, row_kind, donor_category, donor_name_raw, amount,
                date_str, date_iso, address_raw, occupation_raw, cleaned_name, name_entity_key,
                cleaned_address, prefecture, cleaned_occupation, entity_id
            ) VALUES (
                9691, 9781, 0, 77, 0, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                '卓然会 | 75,000 | R7/8/8 | 香川県高松市古新町4-3 | 平井 卓也', ?,
                'detail', '政治団体', '卓然会', 75000, 'R7/8/8', '2025-08-08',
                '香川県高松市古新町4-3', '平井 卓也', '卓然会', '卓然会',
                '香川県高松市古新町4-3', '香川県', '平井 卓也', 'D000000024836'
            )
            """,
            (now,),
        )
    takunen_dates = [
        (841375, "R7/9/2", "2025-09-02"),
        (841376, "R7/10/3", "2025-10-03"),
        (841377, "R7/11/7", "2025-11-07"),
        (841378, "R7/12/8", "2025-12-08"),
    ]
    for rid, ds, di in takunen_dates:
        if conn.execute("SELECT 1 FROM form_07_donations WHERE id = ? AND report_uid = 9691", (rid,)).fetchone():
            stats["u9691_p77_fix"] = stats.get("u9691_p77_fix", 0) + 1
            run_sql(
                """
                UPDATE form_07_donations
                   SET donor_name_raw = '卓然会', cleaned_name = '卓然会', name_entity_key = '卓然会',
                       date_str = ?, date_iso = ?, occupation_raw = '平井 卓也',
                       cleaned_occupation = '平井 卓也', entity_id = 'D000000024836',
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 9691
                """,
                (ds, di, rid),
            )

    # 6b. p.87 日本のヴィジョンを考える会 (split merged row 841454 into exact 4 rows = 300,000)
    if conn.execute("SELECT 1 FROM form_07_donations WHERE id = 841454 AND report_uid = 9691").fetchone():
        stats["u9691_p87_split"] = 4
        run_sql("DELETE FROM form_07_donations WHERE id = 841454 AND report_uid = 9691")
        for ridx, (ds, di) in enumerate(
            [("R7/9/4", "2025-09-04"), ("R7/10/7", "2025-10-07"), ("R7/11/6", "2025-11-06"), ("R7/12/3", "2025-12-03")],
            start=1,
        ):
            run_sql(
                """
                INSERT INTO form_07_donations (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, donor_category, donor_name_raw, amount,
                    date_str, date_iso, address_raw, occupation_raw, cleaned_name, name_entity_key,
                    cleaned_address, prefecture, cleaned_occupation, entity_id
                ) VALUES (
                    9691, 9781, 0, 87, ?, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                    '日本のヴィジョンを考える会 | 75,000 | ' || ? || ' | 神奈川県鎌倉市大船1-23-11 松岡ビル5F | 浅尾 慶一郎', ?,
                    'detail', '政治団体', '日本のヴィジョンを考える会', 75000, ?, ?,
                    '神奈川県鎌倉市大船1-23-11 松岡ビル5F', '浅尾 慶一郎',
                    '日本のヴィジョンを考える会', '日本のヴィジョンを考える会',
                    '神奈川県鎌倉市大船1-23-11 松岡ビル5F', '神奈川県', '浅尾 慶一郎', 'D000000010845'
                )
                """,
                (ridx, ds, now, ds, di),
            )

    # 6c. p.102 野村哲郎後援会「彩燿会」 (841562..841566 -> D000000024614)
    c102 = conn.execute(
        "SELECT COUNT(*) FROM form_07_donations WHERE id IN (841562, 841563, 841564, 841565, 841566) AND report_uid = 9691"
    ).fetchone()[0]
    stats["u9691_p102_fix"] = c102
    run_sql(
        """
        UPDATE form_07_donations
           SET donor_name_raw = '野村哲郎後援会「彩燿会」',
               cleaned_name = '野村哲郎後援会「彩燿会」',
               name_entity_key = '野村哲郎後援会「彩燿会」',
               entity_id = 'D000000024614',
               confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
         WHERE id IN (841562, 841563, 841564, 841565, 841566) AND report_uid = 9691
        """
    )

    # 6d. p.107 太翔会 (841607), p.108 秀明会 (841625), p.111 駒込会 (841667)
    for rid, nm, ds, di, eid in (
        (841607, "太翔会", "R7/4/14", "2025-04-14", "D000000024821"),
        (841625, "秀明会", "R7/5/2", "2025-05-02", "D000000023213"),
        (841667, "駒込会", "R7/10/24", "2025-10-24", "D000000024729"),
    ):
        if conn.execute("SELECT 1 FROM form_07_donations WHERE id = ? AND report_uid = 9691", (rid,)).fetchone():
            stats[f"u9691_fix_{rid}"] = 1
            run_sql(
                """
                UPDATE form_07_donations
                   SET donor_name_raw = ?, cleaned_name = ?, name_entity_key = ?,
                       date_str = ?, date_iso = ?, entity_id = ?,
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 9691
                """,
                (nm, nm, nm, ds, di, eid, rid),
            )

    # 7. u2564 fid=2585 p.11: move misclassified (その16) row 257130 to form_16_grants_detail & drop dup 257130..257144
    r2564 = conn.execute(
        "SELECT 1 FROM form_15_political_expenses WHERE id = 257130 AND report_uid = 2564 AND page_no = 11"
    ).fetchone()
    if r2564:
        stats["u2564_move_f16"] = 1
        has_f16 = conn.execute(
            "SELECT 1 FROM form_16_grants_detail WHERE report_uid = 2564 AND file_id = 2585 AND page_no = 11 AND amount = 340720"
        ).fetchone()
        if not has_f16:
            run_sql(
                """
                INSERT INTO form_16_grants_detail (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, expense_item_raw, amount, date_str, date_iso,
                    recipient_name_raw, office_address_raw, remarks, cleaned_name, name_entity_key,
                    cleaned_address, prefecture, entity_id
                ) VALUES (
                    2564, 2585, 0, 11, 1, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                    '1 | 寄附・交付金 | 340,720 | R7/1/6 | 参政党 | 東京都港区赤坂三丁目4-3 赤坂マカベビル5階', ?,
                    'detail', '寄附・交付金', 340720, 'R7/1/6', '2025-01-06',
                    '参政党', '東京都港区赤坂三丁目4-3 赤坂マカベビル5階', '',
                    '参政党', '参政党', '東京都港区赤坂三丁目4-3 赤坂マカベビル5階', '東京都', 'D000000028465'
                )
                """,
                (now,),
            )
        run_sql(
            "DELETE FROM form_15_political_expenses WHERE report_uid = 2564 AND file_id = 2585 AND page_no = 11"
        )

    # 8. u6037 fid=6059 p.28,29: id=33885 45,262,111 -> 1,452,621 + delete header leak id=33874
    r6037 = conn.execute(
        "SELECT amount FROM form_16_grants_detail WHERE id = 33885 AND report_uid = 6037"
    ).fetchone()
    if r6037 and int(r6037[0] or 0) != 1452621:
        stats["u6037_fix"] = 1
        run_sql(
            """
            UPDATE form_16_grants_detail
               SET amount = 1452621, recipient_name_raw = '参政党本部', cleaned_name = '参政党本部',
                   name_entity_key = '参政党本部', entity_id = 'D000000028465',
                   confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id = 33885 AND report_uid = 6037
            """
        )
    if conn.execute("SELECT 1 FROM form_16_grants_detail WHERE id = 33874 AND report_uid = 6037").fetchone():
        stats["u6037_del_header"] = 1
        run_sql("DELETE FROM form_16_grants_detail WHERE id = 33874 AND report_uid = 6037")

    # 9. u13770 fid=14285 p.16: 500589/500590 -> 19,850,000 日本医師連盟 (exact match to u13481)
    for rid, ds, di in ((500589, "R7/6/30", "2025-06-30"), (500590, "R7/11/27", "2025-11-27")):
        if conn.execute("SELECT 1 FROM form_16_grants_detail WHERE id = ? AND report_uid = 13770", (rid,)).fetchone():
            stats["u13770_fix"] = stats.get("u13770_fix", 0) + 1
            run_sql(
                """
                UPDATE form_16_grants_detail
                   SET amount = 19850000, date_str = ?, date_iso = ?,
                       recipient_name_raw = '日本医師連盟', cleaned_name = '日本医師連盟',
                       name_entity_key = '日本医師連盟', entity_id = 'D000000016814',
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 13770
                """,
                (ds, di, rid),
            )

    # 10. u13481 fid=13920 form_07 p.4..11: merge splits, fix 宮城/石川/佐賀, reclassify 8 '小言十'
    for keep_id, drop_id, nm, amt, ds, di, addr, eid, pref in (
        (934564, 934565, "秋田県医師連盟", 4390000, "R7/10/20", "2025-10-20", "秋田市千秋久保田町6-6 秋田県総合保険センター4階", "D000000012271", "秋田県"),
        (934566, 934567, "秋田県医師連盟", 4390000, "R7/12/29", "2025-12-29", "秋田市千秋久保田町6-6 秋田県総合保険センター4階", "D000000012271", "秋田県"),
        (934584, 934585, "神奈川県医師連盟", 50000000, "R7/11/28", "2025-11-28", "横浜市中区富士見町3-1 (神奈川県総合医療会館内)", "D000000010530", "神奈川県"),
    ):
        if conn.execute("SELECT 1 FROM form_07_donations WHERE id = ? AND report_uid = 13481", (keep_id,)).fetchone():
            stats["u13481_merges"] = stats.get("u13481_merges", 0) + 1
            run_sql(
                """
                UPDATE form_07_donations
                   SET donor_category = '政治団体', donor_name_raw = ?, cleaned_name = ?,
                       name_entity_key = ?, amount = ?, date_str = ?, date_iso = ?,
                       address_raw = ?, cleaned_address = ?, prefecture = ?, entity_id = ?,
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 13481
                """,
                (nm, nm, nm, amt, ds, di, addr, addr, pref, eid, keep_id),
            )
            run_sql("DELETE FROM form_07_donations WHERE id = ? AND report_uid = 13481", (drop_id,))

    for rids, nm, eid in (
        ((934562, 934563), "宮城県医師連盟", "D000000028063"),
        ((934591, 934592), "石川県医師連盟", "D000000028219"),
    ):
        c_cat = conn.execute(
            f"SELECT COUNT(*) FROM form_07_donations WHERE id IN ({','.join('?' for _ in rids)}) AND report_uid = 13481",
            rids,
        ).fetchone()[0]
        stats["u13481_pol_cat_fix"] = stats.get("u13481_pol_cat_fix", 0) + c_cat
        run_sql(
            f"""
            UPDATE form_07_donations
               SET donor_category = '政治団体', donor_name_raw = ?, cleaned_name = ?,
                   name_entity_key = ?, entity_id = ?,
                   confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
             WHERE id IN ({','.join('?' for _ in rids)}) AND report_uid = 13481
            """,
            (nm, nm, nm, eid) + rids,
        )

    for rid, ds, di in ((934640, "R7/6/20", "2025-06-20"), (934641, "R7/11/20", "2025-11-20")):
        if conn.execute("SELECT 1 FROM form_07_donations WHERE id = ? AND report_uid = 13481", (rid,)).fetchone():
            stats["u13481_saga_fix"] = stats.get("u13481_saga_fix", 0) + 1
            run_sql(
                """
                UPDATE form_07_donations
                   SET donor_category = '政治団体', donor_name_raw = '佐賀県医師連盟',
                       cleaned_name = '佐賀県医師連盟', name_entity_key = '佐賀県医師連盟',
                       amount = 3930000, date_str = ?, date_iso = ?,
                       address_raw = '佐賀市水ケ江1-12-10 佐賀メディカルセンター4階',
                       cleaned_address = '佐賀市水ケ江1-12-10 佐賀メディカルセンター4階',
                       occupation_raw = '志田正典', cleaned_occupation = '志田正典',
                       prefecture = '佐賀県', entity_id = 'D000000000521',
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 13481
                """,
                (ds, di, rid),
            )

    kokei_ids = (934576, 934581, 934586, 934594, 934609, 934611, 934614, 934624)
    c_kk = conn.execute(
        f"SELECT COUNT(*) FROM form_07_donations WHERE id IN ({','.join('?' for _ in kokei_ids)}) AND report_uid = 13481 AND row_kind = 'page_subtotal'",
        kokei_ids,
    ).fetchone()[0]
    stats["u13481_kokei_reclass"] = c_kk
    run_sql(
        f"""
        UPDATE form_07_donations
           SET row_kind = 'other_aggregate', donor_name_raw = '小計',
               confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
         WHERE id IN ({','.join('?' for _ in kokei_ids)}) AND report_uid = 13481
        """,
        kokei_ids,
    )

    # 11. u12094 fid=12428 p.14: recover dropped payee/date/addr (includes 日本医師連盟 ¥41,062,000!)
    for rid, amt, ds, di, nm, addr, pref, eid in (
        (466849, 100000, "R7.10.20", "2025-10-20", "彩の国政経懇話会", "ふじみ野市上福岡一丁目11番2号", "埼玉県", "D000000002886"),
        (466850, 41062000, "R7.11.28", "2025-11-28", "日本医師連盟", "東京都文京区本駒込三丁目40-13 ヴィラ東邦601", "東京都", "D000000016814"),
        (466852, 500000, "R7.12.18", "2025-12-18", "彩の国自由フォーラム", "東京都千代田区永田町2-1-1 参議院議員会館718号室", "東京都", "D000000024732"),
    ):
        if conn.execute("SELECT 1 FROM form_15_political_expenses WHERE id = ? AND report_uid = 12094", (rid,)).fetchone():
            stats["u12094_p14_fix"] = stats.get("u12094_p14_fix", 0) + 1
            run_sql(
                """
                UPDATE form_15_political_expenses
                   SET purpose_raw = '寄附', amount = ?, date_str = ?, date_iso = ?,
                       payee_name_raw = ?, cleaned_name = ?, name_entity_key = ?,
                       address_raw = ?, cleaned_address = ?, prefecture = ?, entity_id = ?,
                       confidence_flags = '["VISUAL_VERIFIED_DROP190"]'
                 WHERE id = ? AND report_uid = 12094
                """,
                (amt, ds, di, nm, nm, nm, addr, addr, pref, eid, rid),
            )

    # 12a. Top spike 1: u9659 fid=9742 p.53 (15 rows = 2,862,197)
    if conn.execute("SELECT 1 FROM form_15_political_expenses WHERE id = 561705 AND file_id = 9742 AND page_no = 53").fetchone():
        stats["u9659_p53_replace"] = len(_U9659_P53_ROWS)
        run_sql("DELETE FROM form_15_political_expenses WHERE id IN (561705, 561706, 561707) AND file_id = 9742 AND page_no = 53")
        for ridx, (purp, amt, ds, di, payee, addr) in enumerate(_U9659_P53_ROWS, start=31):
            run_sql(
                """
                INSERT INTO form_15_political_expenses (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, item_category, sub_category, purpose_raw,
                    amount, date_str, date_iso, payee_name_raw, address_raw, remarks,
                    cleaned_name, name_entity_key, cleaned_address, prefecture, entity_id
                ) VALUES (
                    9659, 9742, 0, 53, ?, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                    ? || ' | ' || ? || ' | ' || ? || ' | ' || ? || ' | ' || ?, ?,
                    'detail', '調査研究費', '資料費', ?, ?, ?, ?, ?, ?, '', ?, ?, ?, '東京都', ''
                )
                """,
                (ridx, purp, amt, ds, payee, addr, now, purp, amt, ds, di, payee, addr, payee, payee, addr),
            )

    # 12b. Top spike 2: u3298 fid=3319 p.3 (form_05: 4 rows 日本維新の会 2,000,000x4 + page_subtotal 8,000,000)
    if conn.execute("SELECT 1 FROM form_05_grant_income WHERE id = 65304 AND file_id = 3319 AND page_no = 3").fetchone():
        stats["u3298_p3_replace"] = len(_U3298_P3_ROWS)
        run_sql("DELETE FROM form_05_grant_income WHERE file_id = 3319 AND page_no = 3")
        for ridx, (nm, amt, ds, di, addr, rem) in enumerate(_U3298_P3_ROWS, start=1):
            run_sql(
                """
                INSERT INTO form_05_grant_income (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, grantor_name_raw, amount, date_str, date_iso,
                    office_address_raw, remarks, cleaned_name, name_entity_key,
                    cleaned_address, prefecture, entity_id
                ) VALUES (
                    3298, 3319, 0, 3, ?, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                    ? || ' | ' || ? || ' | ' || ? || ' | ' || ? || ' | ' || ?, ?,
                    'detail', ?, ?, ?, ?, ?, ?, ?, ?, ?, '大阪府', 'D000000028462'
                )
                """,
                (ridx, nm, amt, ds, addr, rem, now, nm, amt, ds, di, addr, rem, nm, nm, addr),
            )
        run_sql(
            """
            INSERT INTO form_05_grant_income (
                report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                raw_text, extracted_at, row_kind, grantor_name_raw, amount, date_str, date_iso,
                office_address_raw, remarks
            ) VALUES (
                3298, 3319, 0, 3, 16, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                'この頁の小計 | 8,000,000', ?, 'page_subtotal', 'この頁の小計', 8000000,
                NULL, NULL, NULL, ''
            )
            """,
            (now,),
        )

    # 12c. Top spike 3: u9468 fid=9516 p.31 (15 rows 広告宣伝費 100,000x15 グーグル合同会社 = 1,500,000)
    if conn.execute("SELECT 1 FROM form_15_political_expenses WHERE id = 560617 AND file_id = 9516 AND page_no = 31").fetchone():
        stats["u9468_p31_replace"] = len(_U9468_P31_REMARKS)
        run_sql("DELETE FROM form_15_political_expenses WHERE id IN (560617, 560618, 560619) AND file_id = 9516 AND page_no = 31")
        for idx_offset, rem in enumerate(_U9468_P31_REMARKS):
            ridx = 451 + idx_offset
            run_sql(
                """
                INSERT INTO form_15_political_expenses (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, item_category, sub_category, purpose_raw,
                    amount, date_str, date_iso, payee_name_raw, address_raw, remarks,
                    cleaned_name, name_entity_key, cleaned_address, prefecture, entity_id
                ) VALUES (
                    9468, 9516, 0, 31, ?, 1.0, '["VISUAL_VERIFIED_DROP190"]',
                    '広告宣伝費 | 100,000 | R7/7/3 | グーグル合同会社 | 東京都渋谷区渋谷3丁目21番3号渋谷ストリーム', ?,
                    'detail', '機関紙誌の発行その他の事業費', '宣伝事業費', '広告宣伝費',
                    100000, 'R7/7/3', '2025-07-03', 'グーグル合同会社',
                    '東京都渋谷区渋谷3丁目21番3号渋谷ストリーム', ?,
                    'グーグル合同会社', 'グーグル合同会社',
                    '東京都渋谷区渋谷3丁目21番3号渋谷ストリーム', '東京都', ''
                )
                """,
                (ridx, now, rem),
            )


_POL_KEYWORDS = ("党", "維新", "新選組", "政治協会", "支部", "連合会", "地区委員会", "都道府県委員会", "後援会", "政治連盟")


def _recleanse_branch_ocr_rows(conn: sqlite3.Connection, apply: bool, stats: Dict[str, int]) -> None:
    """Safely re-apply Drop 190 repair_political_org_ocr_misreads ONLY to political-org rows without regressing corp names."""
    canon_lookup = _build_canonical_org_lookup(conn)
    cluster_by_eid: Dict[str, str] = {
        str(e): str(u) for e, u in conn.execute("SELECT entity_id, unique_entity_id FROM entity_clusters").fetchall()
    }
    table_specs = (
        ("form_05_grant_income", "grantor_name_raw", ""),
        ("form_07_donations", "donor_name_raw", "AND donor_category = '政治団体'"),
        ("form_15_political_expenses", "payee_name_raw", ""),
        ("form_16_grants_detail", "recipient_name_raw", ""),
    )
    pending_updates: List[Tuple[str, Tuple[Any, ...]]] = []
    for tbl, name_col, extra_where in table_specs:
        rows = conn.execute(
            f"""
            SELECT id, {name_col}, cleaned_name, entity_id
              FROM {tbl}
             WHERE row_kind = 'detail'
               AND {name_col} IS NOT NULL
               AND {name_col} != ''
               {extra_where}
            """
        ).fetchall()
        changed = 0
        linked = 0
        for row_id, raw_nm, cur_clean, cur_eid in rows:
            src = str(raw_nm or "")
            if not any(k in src for k in _POL_KEYWORDS):
                continue
            repaired = repair_political_org_ocr_misreads(src, collapse_spaces=True)
            if not repaired:
                continue
            # Only act when Drop 190 OCR repair actually changes the raw name
            # OR when cur_eid is missing / unresolved placeholder (U/P/corp_num) and reconciles uniquely
            cur_eid_s = str(cur_eid or "")
            cur_clean_s = str(cur_clean or "")
            ocr_changed_raw = repaired != src.replace(" ", "").replace("\u3000", "")
            needs_link = (not cur_eid_s) or cur_eid_s[0] in ("U", "P") or cur_eid_s.isdigit()
            if not ocr_changed_raw and not needs_link:
                continue
            # Never regress already-expanded 株式会社/有限会社 back to (株)/(有)
            if ("株式会社" in cur_clean_s or "有限会社" in cur_clean_s) and ("(株)" in repaired or "(有)" in repaired):
                continue
            rk = build_political_org_reconcile_key(repaired)
            cands = canon_lookup.get(rk) or []
            if len(cands) == 1:
                new_eid = cands[0][0]
                same_cluster = bool(cur_eid_s and cluster_by_eid.get(cur_eid_s) == cluster_by_eid.get(new_eid))
                if same_cluster:
                    continue
                if needs_link or ocr_changed_raw:
                    # Only replace existing D... eid if ocr_changed_raw changed its reconcile key
                    if cur_eid_s.startswith("D") and not (
                        ocr_changed_raw and build_political_org_reconcile_key(src) != rk
                    ):
                        continue
                    pending_updates.append((
                        f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ?, entity_id = ? WHERE id = ?",
                        (repaired, normalize_compact_text(repaired), new_eid, int(row_id)),
                    ))
                    changed += 1
                    linked += 1
            elif ocr_changed_raw and repaired != cur_clean_s and len(repaired) >= 4:
                # Only update cleaned_name if it was actually an OCR typo (avoid stripping trailing spaces or adding city suffixes)
                if cur_clean_s and build_political_org_reconcile_key(cur_clean_s) == rk:
                    continue
                pending_updates.append((
                    f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ? WHERE id = ?",
                    (repaired, normalize_compact_text(repaired), int(row_id)),
                ))
                changed += 1
        stats[f"recleanse_{tbl}_changed"] = changed
        stats[f"recleanse_{tbl}_linked"] = linked

    if apply and pending_updates:
        for i in range(0, len(pending_updates), 50):
            for sql, params in pending_updates[i : i + 50]:
                conn.execute(sql, params)
            conn.commit()


def main() -> int:
    _verify_sums()
    parser = argparse.ArgumentParser(description="Drop 190 visual A-2 and branch OCR repair.")
    parser.add_argument("--apply", action="store_true", help="Commit changes to base.db (default: dry-run).")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=get_default_batch_db())
    args = parser.parse_args()

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"[Drop 190] Mode={mode} base_db={args.base_db}")

    base = _open_rw(args.base_db)
    batch: Optional[sqlite3.Connection] = None
    if args.batch_db.is_file():
        batch = _open_rw(args.batch_db)

    stats: Dict[str, int] = {}
    try:
        if args.apply and batch is not None:
            sync_entity_sequences(base, batch)
            sync_entity_sequences(batch, base)
        _apply_targeted_visual_fixes(base, apply=args.apply, stats=stats)
        if args.apply:
            base.commit()
        _recleanse_branch_ocr_rows(base, apply=args.apply, stats=stats)
        if args.apply:
            sync_clusters_from_entities(base)
            if batch is not None:
                sync_entity_sequences(base, batch)
                sync_entity_sequences(batch, base)
            base.commit()
            if batch is not None:
                batch.commit()
    finally:
        base.close()
        if batch is not None:
            batch.close()

    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
