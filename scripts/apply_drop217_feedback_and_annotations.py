# -*- coding: utf-8 -*-
"""Drop 217: Remove Soumu form_16 annotation-appendix pages (u9539, u9468, u9404),
fix ocr_feedback #163-#169 plus visually verified Ishin trailing-garbage rows (u9539 p125-152),
u3254 p10 (#166), and Osaka Ishikai u2759 p25 (#169, all 14 rows).

All values come directly from visual inspection of the original PDFs ($0.00).
Idempotent, 50-row batched commits, fail-fast dangling entity_id audit.

Usage:
    python scripts/apply_drop217_feedback_and_annotations.py --dry-run
    python scripts/apply_drop217_feedback_and_annotations.py --execute
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import clean_name
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso

# Annotation appendix pages in form_16_grants_detail (visually confirmed: （別紙） 様式 | 注釈番号 | 見切れ文字列)
FORM_16_ANNOTATION_RANGES: Tuple[Tuple[int, int, int, int, str], ...] = (
    (9539, 9620, 156, 184, "日本維新の会（別紙注釈一覧）"),
    (9468, 9517, 112, 118, "参政党（別紙注釈一覧）"),
    (9404, 9429, 149, 151, "れいわ新選組（別紙注釈一覧）"),
)

# #166: u3254 (日本維新の会大阪市阿倍野区支部) p10 form_15_political_expenses
U3254_P10_FIX: Dict[str, Any] = {
    "id": 260420,
    "report_uid": 3254,
    "page_no": 10,
    "row_index": 0,
    "cleaned_name": "日本維新の会衆議院大阪府第2選挙区支部",
    "cleaned_address": "大阪市阿倍野区昭和町2-1-26新栄プロパティー昭和町6B",
    "amount": 693000,
    "date_str": "R7/5/2",
    "entity_id": "D000000052250",
    "old_entity_id": "D000000004340",
}
U3254_P10_JUNK_IDS: Tuple[int, ...] = (260421, 260422)  # 'ted 10' (100), 'その他の支出' (100011); PDF shows その他の支出=0

# u9539 (日本維新の会) p125-152 form_16_grants_detail visually verified fixes:
# (id, page_no, row_index, canonical_name, canonical_entity_id, verified_amount_or_None)
U9539_FORM16_FIXES: Tuple[Tuple[int, int, int, str, str, Optional[int]], ...] = (
    (59759, 125, 2, "日本維新の会香川県総支部", "D000000012997", 1500000),
    (59765, 125, 8, "日本維新の会国会議員団", "D000000004198", 5000000),
    (59797, 126, 8, "日本維新の会衆議院東京都第11選挙区支部", "D000000022146", 1500000),
    (59798, 126, 9, "日本維新の会衆議院東京都第25選挙区支部", "D000000013243", 1500000),
    (59872, 130, 1, "日本維新の会参議院東京都選挙区第1支部", "D000000052059", 3000000),
    (59873, 130, 2, "日本維新の会参議院神奈川県選挙区第2支部", "D000000052078", 3000000),
    (59880, 130, 9, "日本維新の会参議院奈良県選挙区第1支部", "D000000052044", 3000000),
    (59858, 132, 4, "京都維新の会", "D000000017102", 3800000),
    (59891, 133, 3, "日本維新の会国会議員団", "D000000004198", 5000000),
    (59920, 134, 0, "千葉維新の会", "D000000025963", 800000),
    (59922, 134, 2, "神奈川維新の会", "D000000010716", 1100000),
    (59924, 134, 4, "富山維新の会", "D000000013310", 500000),
    (59925, 134, 5, "石川維新の会", "D000000022806", 500000),  # #168
    (59926, 134, 6, "福井維新の会", "D000000023161", 500000),  # was 以上路式のA曲器形式により
    (59909, 135, 5, "広島維新の会", "D000000007127", 600000),
    (59957, 138, 5, "日本維新の会衆議院富山県第1選挙区支部", "D000000020563", 1500000),
    (59988, 140, 4, "日本維新の会衆議院愛知県第10選挙区支部", "D000000013016", 2000000),
    (60005, 142, 5, "日本維新の会参議院北海道選挙区第1支部", "D000000031972", 500000),
    (60034, 144, 1, "日本維新の会三重県総支部", "D000000012991", 1500000),
    (60035, 144, 2, "北海道維新の会", "D000000029445", 1800000),
    (60036, 144, 3, "宮城維新の会", "D000000020352", 2700000),  # subtotal-verified: 31,750,000
    (60039, 144, 6, "茨城維新の会", "D000000023882", 1800000),
    (60040, 144, 7, "栃木維新の会", "D000000022467", 1800000),
    (60041, 144, 8, "群馬維新の会", "D000000023772", 1500000),  # was 1,500
    (60042, 144, 9, "埼玉維新の会", "D000000017329", 3200000),
    (60045, 144, 12, "神奈川維新の会", "D000000010716", 3200000),
    (60047, 144, 14, "富山維新の会", "D000000013310", 500000),
    (60049, 145, 0, "石川維新の会", "D000000022806", 1500000),  # was 大阪府第16
    (60050, 145, 1, "福井維新の会", "D000000023161", 1500000),  # was 大阪府第17
    (60052, 145, 3, "日本維新の会岐阜県総支部", "D000000012989", 1800000),  # was 大阪府第19
    (60054, 145, 5, "愛知維新の会", "D000000021772", 2400000),  # was 兵庫県第3
    (60056, 145, 7, "京都維新の会", "D000000017102", 5700000),
    (60058, 145, 9, "兵庫維新の会", "D000000025260", 8000000),  # #167; was 8,000
    (60062, 145, 13, "岡山維新の会", "D000000021247", 1500000),
    (60063, 145, 14, "広島維新の会", "D000000007127", 1800000),
    (60072, 147, 7, "日本維新の会衆議院大阪府第7選挙区支部", "D000000051680", 2000000),
    (60075, 147, 10, "日本維新の会衆議院大阪府第10選挙区支部", "D000000051673", 2000000),
    (60077, 147, 12, "日本維新の会衆議院大阪府第12選挙区支部", "D000000051674", 2000000),
)

# #169: u2759 (大阪府医師政治連盟) p25 form_15_political_expenses — all 14 rows (subtotal=3,503,150)
U2759_P25_SUBTOTAL = 3_503_150
U2759_P25_FIXES: Tuple[Tuple[int, int, str, str, int, str, str], ...] = (
    (559350, 0, "大阪府医師政治連盟大淀支部", "大阪市北区本庄東2-4 ローレルハイツ大淀2-539", 157500, "R7/12/25", "D000000003999"),
    (559351, 1, "大阪府医師政治連盟東淀川支部", "大阪市東淀川区豊新2-3-7 東淀川区医師会館内", 456750, "R7/12/25", "D000000003976"),
    (559352, 2, "淀川区医師政治連盟", "大阪市淀川区十三東1-11-26", 297500, "R7/12/25", "D000000003973"),
    (559353, 3, "大阪府医師政治連盟東成区支部", "大阪市東成区大今里西2-7-17", 162800, "R7/12/25", "D000000004002"),
    (559354, 4, "大阪府医師政治連盟生野支部", "大阪市生野区勝山南3-10-2", 228200, "R7/12/25", "D000000027011"),
    (559355, 5, "大阪府医師政治連盟旭区支部", "大阪市旭区大宮5-3-32", 119000, "R7/12/25", "D000000027002"),
    (559356, 6, "大阪府医師政治連盟大阪城東支部", "大阪市城東区今福南1-8-5 城東区医師会内", 269500, "R7/12/25", "D000000004003"),
    (559357, 7, "大阪府医師政治連盟鶴見区支部", "大阪市鶴見区鶴見3-6-37 大阪市鶴見区医師会館内", 152900, "R7/12/25", "D000000027017"),
    (559358, 8, "大阪府医師政治連盟阿倍野支部", "大阪市阿倍野区阿倍野筋5-8-26", 347800, "R7/12/25", "D000000003974"),
    (559359, 9, "大阪府医師政治連盟住吉支部", "大阪市住吉区南住吉3-14-11", 175000, "R7/12/25", "D000000003981"),
    (559360, 10, "大阪府医師政治連盟住之江支部", "大阪市住之江区南加賀屋2-1-24", 124300, "R7/12/25", "D000000004005"),
    (559361, 11, "大阪府医師政治連盟東住吉支部", "大阪市東住吉区西今川4-27-8", 310000, "R7/12/25", "D000000003977"),
    (559362, 12, "大阪府医師政治連盟平野支部", "大阪市平野区平野南1-1-27 大阪市平野区医師会館内", 125500, "R7/12/25", "D000000004028"),
    (559363, 13, "大阪府医師政治連盟西成支部", "大阪市西成区潮路1-1-11", 576400, "R7/12/25", "D000000004021"),
)

# Explicit old->canonical merges (only executed if old entity has zero remaining refs)
EXPLICIT_MERGE_CANDIDATES: Tuple[Tuple[str, str, str], ...] = (
    ("D000000004340", "D000000052250", "drop217_ocr_feedback_166"),
    ("D000000044089", "D000000025260", "drop217_ocr_feedback_167"),
    ("D000000044068", "D000000022806", "drop217_ocr_feedback_168"),
    ("D000000044045", "D000000004198", "drop217_ishin_garb_merge"),
    ("D000000044056", "D000000004198", "drop217_ishin_garb_merge"),
    ("D000000044053", "D000000017102", "drop217_ishin_garb_merge"),
    ("D000000044088", "D000000017102", "drop217_ishin_garb_merge"),
    ("D000000044065", "D000000025963", "drop217_ishin_garb_merge"),
    ("D000000044066", "D000000010716", "drop217_ishin_garb_merge"),
    ("D000000044067", "D000000013310", "drop217_ishin_garb_merge"),
    ("U000000035423", "D000000023161", "drop217_ishin_garb_merge"),
    ("D000000044063", "D000000007127", "drop217_ishin_garb_merge"),
    ("D000000044091", "D000000007127", "drop217_ishin_garb_merge"),
    ("D000000044076", "D000000020352", "drop217_ishin_garb_merge"),
    ("D000000044079", "D000000023772", "drop217_ishin_garb_merge"),
    ("D000000044090", "D000000021247", "drop217_ishin_garb_merge"),
)

# Multi-branch concatenated junk entities from u2759 p25 (#169) and zero-ref annotation entities
# (explicitly listed so idempotent re-run after Step 1 deletion still cleans them up)
ZERO_REF_JUNK_ENTITIES: Tuple[str, ...] = (
    "D000000042582",
    "D000000042583",
    "D000000042584",
    "D000000031695",
    "D000000013255",
    *[f"D0000000{n}" for n in range(31680, 31698)],
    *[f"D0000000{n}" for n in range(13250, 13256)],
)

ALL_REF_TABLES: Tuple[Tuple[str, str], ...] = (
    ("form_01_cover", "org_entity_id"),
    ("form_04_loans", "entity_id"),
    ("form_05_grant_income", "entity_id"),
    ("form_07_donations", "entity_id"),
    ("form_08_donation_mediation", "entity_id"),
    ("form_11_party_payments", "entity_id"),
    ("form_12_party_mediation", "entity_id"),
    ("form_14_ordinary_expenses", "entity_id"),
    ("form_15_political_expenses", "entity_id"),
    ("form_16_grants_detail", "entity_id"),
    ("base_reports", "org_entity_id"),
)


def _addr_key(addr: str) -> str:
    return "".join(addr.split())


def _count_entity_refs(conn: sqlite3.Connection, entity_id: str, existing_tables: Set[str]) -> int:
    total = 0
    for tbl, col in ALL_REF_TABLES:
        if tbl not in existing_tables:
            continue
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {col} = ?", (entity_id,)).fetchone()[0]
        total += int(cnt or 0)
    return total


def audit_dangling_form_entity_ids(conn: sqlite3.Connection) -> Dict[str, List[Tuple[str, int]]]:
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    dangling: Dict[str, List[Tuple[str, int]]] = {}
    for tbl, col in ALL_REF_TABLES:
        if tbl not in existing_tables or tbl == "base_reports":
            continue
        rows = conn.execute(
            f"""
            SELECT f.{col}, COUNT(*) AS cnt
            FROM {tbl} f
            LEFT JOIN entities e ON e.entity_id = f.{col}
            WHERE f.{col} IS NOT NULL AND TRIM(f.{col}) != '' AND e.entity_id IS NULL
            GROUP BY f.{col}
            ORDER BY f.{col}
            """
        ).fetchall()
        if rows:
            dangling[tbl] = [(str(r[0]), int(r[1])) for r in rows]
    return dangling


def apply_drop217(conn: sqlite3.Connection, *, execute: bool = False) -> Dict[str, Any]:
    """Apply all Drop 217 base.db fixes idempotently."""
    # Accounting sanity assertion before touching DB
    p25_sum = sum(row[4] for row in U2759_P25_FIXES)
    if p25_sum != U2759_P25_SUBTOTAL:
        raise AssertionError(f"u2759 p25 sum mismatch: {p25_sum} != {U2759_P25_SUBTOTAL}")

    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    now = utc_now_iso()

    # Validate all canonical target entity_ids exist and are active
    target_eids: Set[str] = {U3254_P10_FIX["entity_id"]}
    target_eids.update(r[4] for r in U9539_FORM16_FIXES)
    target_eids.update(r[6] for r in U2759_P25_FIXES)
    target_eids.update(t[1] for t in EXPLICIT_MERGE_CANDIDATES)
    missing_targets = []
    for eid in sorted(target_eids):
        er = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
        if er is None or str(er[0]) != "active":
            missing_targets.append((eid, er[0] if er else None))
    if missing_targets:
        raise RuntimeError(f"Canonical target entities missing/inactive: {missing_targets}")

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "annot_rows_to_delete": 0,
        "annot_rows_deleted": 0,
        "annot_by_report": {},
        "annot_entity_ids": 0,
        "u3254_updated": 0,
        "u3254_junk_deleted": 0,
        "u9539_fixed": 0,
        "u2759_fixed": 0,
        "merged_entities": [],
        "flattened_cluster_hops": 0,
        "flattened_redirect_hops": 0,
        "deleted_zero_ref_entities": [],
        "skipped_merges_still_referenced": [],
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    # Collect annotation rows
    annot_ids: List[int] = []
    annot_eids: Set[str] = set()
    for ruid, fid, p1, p2, label in FORM_16_ANNOTATION_RANGES:
        rows = conn.execute(
            """
            SELECT id, entity_id FROM form_16_grants_detail
            WHERE report_uid = ? AND file_id = ? AND page_no BETWEEN ? AND ?
            """,
            (ruid, fid, p1, p2),
        ).fetchall()
        stats["annot_by_report"][f"u{ruid}_f{fid}_p{p1}_{p2}"] = len(rows)
        for rid, eid in rows:
            annot_ids.append(int(rid))
            if eid:
                annot_eids.add(str(eid))
    stats["annot_rows_to_delete"] = len(annot_ids)
    stats["annot_entity_ids"] = len(annot_eids)

    if not execute:
        stats["dangling_after"] = stats["dangling_before"]
        return stats

    # 1. Delete annotation-appendix rows in 50-row commits
    for i in range(0, len(annot_ids), 50):
        chunk = annot_ids[i : i + 50]
        ph = ",".join("?" for _ in chunk)
        with conn:
            cur = conn.execute(f"DELETE FROM form_16_grants_detail WHERE id IN ({ph})", chunk)
            stats["annot_rows_deleted"] += int(cur.rowcount or 0)

    # 2. Fix #166 (u3254 p10)
    with conn:
        f = U3254_P10_FIX
        n_key = clean_name(f["cleaned_name"]).entity_key
        a_key = _addr_key(f["cleaned_address"])
        cur = conn.execute(
            """
            UPDATE form_15_political_expenses
            SET cleaned_name = ?, name_entity_key = ?, cleaned_address = ?, address_entity_key = ?,
                amount = ?, date_str = ?, entity_id = ?
            WHERE id = ? AND report_uid = ? AND page_no = ? AND row_index = ?
            """,
            (
                f["cleaned_name"],
                n_key,
                f["cleaned_address"],
                a_key,
                f["amount"],
                f["date_str"],
                f["entity_id"],
                f["id"],
                f["report_uid"],
                f["page_no"],
                f["row_index"],
            ),
        )
        stats["u3254_updated"] = int(cur.rowcount or 0)
        ph_j = ",".join("?" for _ in U3254_P10_JUNK_IDS)
        cur_j = conn.execute(
            f"DELETE FROM form_15_political_expenses WHERE id IN ({ph_j}) AND report_uid = 3254 AND page_no = 10",
            U3254_P10_JUNK_IDS,
        )
        stats["u3254_junk_deleted"] = int(cur_j.rowcount or 0)

    # 3. Fix u9539 p125-152 visually verified form_16 rows (50-row batched commit)
    with conn:
        for rid, pg, ridx, cname, ceid, vamt in U9539_FORM16_FIXES:
            n_key = clean_name(cname).entity_key
            if vamt is not None:
                cur = conn.execute(
                    """
                    UPDATE form_16_grants_detail
                    SET cleaned_name = ?, name_entity_key = ?, amount = ?, entity_id = ?
                    WHERE id = ? AND report_uid = 9539 AND page_no = ? AND row_index = ?
                    """,
                    (cname, n_key, vamt, ceid, rid, pg, ridx),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE form_16_grants_detail
                    SET cleaned_name = ?, name_entity_key = ?, entity_id = ?
                    WHERE id = ? AND report_uid = 9539 AND page_no = ? AND row_index = ?
                    """,
                    (cname, n_key, ceid, rid, pg, ridx),
                )
            stats["u9539_fixed"] += int(cur.rowcount or 0)

    # 4. Fix #169 (u2759 p25 all 14 rows)
    with conn:
        for rid, ridx, cname, caddr, amt, dstr, ceid in U2759_P25_FIXES:
            n_key = clean_name(cname).entity_key
            a_key = _addr_key(caddr)
            cur = conn.execute(
                """
                UPDATE form_15_political_expenses
                SET cleaned_name = ?, name_entity_key = ?, cleaned_address = ?, address_entity_key = ?,
                    amount = ?, date_str = ?, entity_id = ?
                WHERE id = ? AND report_uid = 2759 AND page_no = 25 AND row_index = ?
                """,
                (cname, n_key, caddr, a_key, amt, dstr, ceid, rid, ridx),
            )
            stats["u2759_fixed"] += int(cur.rowcount or 0)

    # 5. Merge replaced old garbage entities if zero remaining refs, and flatten 2-hop cluster/redirect pointers to 1-hop
    has_clusters = "entity_clusters" in existing_tables
    has_redirects = "unique_entity_redirects" in existing_tables
    with conn:
        for old_eid, new_eid, reason in EXPLICIT_MERGE_CANDIDATES:
            old_row = conn.execute(
                "SELECT status FROM entities WHERE entity_id = ?", (old_eid,)
            ).fetchone()
            if old_row is None:
                continue
            rem = _count_entity_refs(conn, old_eid, existing_tables)
            if rem > 0:
                stats["skipped_merges_still_referenced"].append((old_eid, new_eid, rem))
                continue
            conn.execute(
                """
                UPDATE entities
                SET status = 'merged', merged_into_id = ?, updated_at = ?
                WHERE entity_id = ?
                """,
                (new_eid, now, old_eid),
            )
            if has_clusters:
                # Flatten any existing members pointing to old_eid -> new_eid (1-hop invariant)
                cur_fc = conn.execute(
                    """
                    UPDATE entity_clusters
                    SET unique_entity_id = ?, reason = ?, updated_at = ?
                    WHERE unique_entity_id = ? AND entity_id != ?
                    """,
                    (new_eid, reason, now, old_eid, old_eid),
                )
                stats["flattened_cluster_hops"] += int(cur_fc.rowcount or 0)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO entity_clusters (entity_id, unique_entity_id, reason, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (old_eid, new_eid, reason, now),
                )
            if has_redirects:
                # Flatten any existing redirects pointing to old_eid -> new_eid (1-hop invariant)
                cur_fr = conn.execute(
                    """
                    UPDATE unique_entity_redirects
                    SET new_unique_entity_id = ?, reason = ?, merged_at = ?
                    WHERE new_unique_entity_id = ? AND old_unique_entity_id != ?
                    """,
                    (new_eid, reason, now, old_eid, old_eid),
                )
                stats["flattened_redirect_hops"] += int(cur_fr.rowcount or 0)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO unique_entity_redirects (old_unique_entity_id, new_unique_entity_id, reason, merged_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (old_eid, new_eid, reason, now),
                )
            stats["merged_entities"].append((old_eid, new_eid))

    # 6. Delete strictly zero-reference pure-garbage entities (entities.status CHECK only allows 'active'/'merged')
    delete_pool: Set[str] = set(ZERO_REF_JUNK_ENTITIES)
    delete_pool.update(annot_eids - target_eids)
    delete_list = sorted(delete_pool)
    for i in range(0, len(delete_list), 50):
        chunk = delete_list[i : i + 50]
        with conn:
            for eid in chunk:
                row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
                if row is None or str(row[0]) != "active":
                    continue
                if _count_entity_refs(conn, eid, existing_tables) != 0:
                    continue
                if has_clusters:
                    other_members = conn.execute(
                        "SELECT COUNT(*) FROM entity_clusters WHERE unique_entity_id = ? AND entity_id != ?",
                        (eid, eid),
                    ).fetchone()[0]
                    if other_members:
                        continue
                if has_redirects:
                    redir_refs = conn.execute(
                        "SELECT COUNT(*) FROM unique_entity_redirects WHERE old_unique_entity_id = ? OR new_unique_entity_id = ?",
                        (eid, eid),
                    ).fetchone()[0]
                    if redir_refs:
                        continue
                if has_clusters:
                    conn.execute("DELETE FROM entity_clusters WHERE entity_id = ?", (eid,))
                conn.execute("DELETE FROM entities WHERE entity_id = ?", (eid,))
                stats["deleted_zero_ref_entities"].append(eid)

    stats["dangling_after"] = audit_dangling_form_entity_ids(conn)
    if stats["dangling_after"]:
        raise RuntimeError(f"Dangling entity_id references detected after Drop 217: {stats['dangling_after']}")
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Apply Drop 217 feedback #163-#169 and annotation fixes to base.db.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    execute = bool(args.execute) and not bool(args.dry_run)
    db_path = Path(args.base_db)
    if not db_path.is_file():
        raise FileNotFoundError(f"base.db not found: {db_path}")

    mode_uri = f"file:{db_path.resolve()}?mode={'rw' if execute else 'ro'}"
    conn = sqlite3.connect(mode_uri, uri=True, timeout=60.0)
    try:
        if execute:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=60000")
        res = apply_drop217(conn, execute=execute)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
