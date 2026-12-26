# -*- coding: utf-8 -*-
"""Drop 193 (Wave 4): Quad-lock cross-form f15<->f16 recovery + PNG-verified A-2 fixes ($0.00).

Includes:
  1. u13770 form_15 (id=500589, 500590 -> 19,850,000 x2 日本医師連盟 D000000016814)
  2. u9459 (id=349208 f15, id=40544 f16 -> 50,000,000; U000000004714 -> D000000003663 公明党大阪府本部)
  3. u1172 (公明党千葉県本部 fid=1188):
     - p.100 f15 exact subtotal 11,378,065 (千葉総支部 9,241,860->2,241,860, 説明公->公明党, 北総 typo, 野田 D000000001934)
     - p.101 f15 exact subtotal 14,190,981 (佐倉 6,300->63,000, 柏 1,120,740->120,740, 常明公->公明党 2025-12-24)
     - p.104 (11,378,065) & p.105 (14,280,981) moved form_15 -> form_16_grants_detail
  4. u1435 (参政党和歌山 p.4, 8,542,000), u1436 (参政党和歌山1 p.3, 1,028,790),
     u24 (日本共産党北勢 p.3, 13,481,257), u7887 (自民名護市 p.3, 2,000,000):
     filer put purpose in grantor column; resolve via printed HQ/prefectural address (preserve grantor_name_raw -> remarks)
  5. u13 (参政党三重 p.4): replace 9 multi-row merged rows with 11 visually verified rows (10,125,882 exact)
  6. u3199 (日本共産党大阪府委員会 p.398..413): delete 6 blank f15 stubs + replace garbled f16 with 229 verified rows (380,126,131 exact, u9532=67,803,776)
  7. u8111 (日本共産党熊本県委員会 p.64..68): replace garbled f16 with 72 verified rows (42,420,756 exact, u9532=8,015,843)
  8. Guarded recleanse for newly added pipeline/cleansing/name.py LDP OCR typo rules
  9. Strict quad-lock cross-form f15 <-> f16 truncated-amount recovery (hardened digit-boundary spans)

Safety invariants:
  - Cost $0.00 (no paid API, no OCR).
  - Default --dry-run; pass --apply to commit.
  - WAL mode, timeout=60.0, chunked commits every 50 rows.
  - Bidirectional sync_entity_sequences(base, batch) and (batch, base).
  - NEVER modifies form_02_summary or form_13_expense_summary.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from pipeline.entity_id import sync_entity_sequences
from pipeline.entity_id.registry import sync_clusters_from_entities
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_batch_db
from scripts._drop193_verified_pages import (
    U3199_F16_GRAND_TOTAL,
    U3199_F16_PAGES,
    U8111_F16_GRAND_TOTAL,
    U8111_F16_PAGES,
)

configure_utf8_stdio()

_STRIP_NUM_SEP_RE = re.compile(r"[\s,\.\|]+")
_DROP193_TYPO_RE = re.compile(r"(?:[3３ヨ]由民主党|自由民主光|山山共主党|選挙又|比例又|自由\.民主党)")

# u13 参政党三重県支部連合会 fid=13 p.4 (printed total 10,125,882)
_U13_F05_ROWS: List[Tuple[int, str, str, str, str, str, str]] = [
    # (amount, date_str, date_iso, grantor, address, remarks, entity_id)
    (226_000, "R7/1/31", "2025-01-31", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "寄付・交付金", "D000000028465"),
    (1_500_000, "R7/3/31", "2025-03-31", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "候補者寄付金", "D000000028465"),
    (227_000, "R7/4/30", "2025-04-30", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "寄付・交付金", "D000000028465"),
    (13_000, "R7/4/30", "2025-04-30", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "支部活動費", "D000000028465"),
    (869_382, "R7/5/21", "2025-05-21", "参政党三重第1支部", "三重県松阪市松名瀬町1095-2", "寄付・交付金", "D000000017079"),
    (2_500_000, "R7/6/13", "2025-06-13", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "候補者寄付金", "D000000028465"),
    (3_000_000, "R7/6/20", "2025-06-20", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "候補者供託金", "D000000028465"),
    (284_500, "R7/7/31", "2025-07-31", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "寄付・交付金", "D000000028465"),
    (386_000, "R7/10/31", "2025-10-31", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "寄付・交付金", "D000000028465"),
    (1_000_000, "R7/11/28", "2025-11-28", "参政党本部", "東京都港区赤坂3-4-3赤坂マカベビル5階", "候補者寄付金", "D000000028465"),
    (120_000, "R7/12/9", "2025-12-09", "参政党三重第4支部", "三重県伊勢市岡本町1丁目5-14", "寄付・交付金", "D000000012714"),
]

# u1436 参政党和歌山第1支部 fid=1454 p.3 (printed total 1,028,790)
_U1436_F05_ROWS: List[Tuple[int, str, str, str, str, str, str]] = [
    (136_500, "R7/2/3", "2025-02-03", "支部活動費", "和歌山市小松原5丁目1-16", "参政党和歌山県支部連合会", "D000000002525"),
    (118_610, "R7/5/6", "2025-05-06", "支部活動費", "和歌山市小松原5丁目1-16", "参政党和歌山県支部連合会", "D000000002525"),
    (126_720, "R7/7/31", "2025-07-31", "支部活動費", "和歌山市小松原5丁目1-16", "参政党和歌山県支部連合会", "D000000002525"),
    (146_960, "R7/11/4", "2025-11-04", "支部活動費", "和歌山市小松原5丁目1-16", "参政党和歌山県支部連合会", "D000000002525"),
    (500_000, "R7/12/18", "2025-12-18", "支部活動費", "和歌山市小松原5丁目1-16", "参政党和歌山県支部連合会", "D000000002525"),
]


def _extract_compact_num_spans(raw_text: str) -> Set[str]:
    norm = unicodedata.normalize("NFKC", str(raw_text or ""))
    spans: Set[str] = set()
    for seg in norm.split("|"):
        seg_s = seg.strip()
        if not seg_s:
            continue
        for m in re.finditer(r"(?<!\d)\d+(?:[\s,\.]+\d{1,3})*(?!\d)", seg_s):
            c = _STRIP_NUM_SEP_RE.sub("", m.group(0))
            if c:
                spans.add(c)
    pipe_cells = [c.strip() for c in norm.split("|")]
    run: List[str] = []
    for c in pipe_cells:
        if re.fullmatch(r"\d(?:[\s,\.]*\d){0,2}", c):
            run.append(_STRIP_NUM_SEP_RE.sub("", c))
        else:
            if len(run) >= 2:
                for s_i in range(len(run)):
                    for e_i in range(s_i + 2, len(run) + 1):
                        spans.add("".join(run[s_i:e_i]))
            run = []
    if len(run) >= 2:
        for s_i in range(len(run)):
            for e_i in range(s_i + 2, len(run) + 1):
                spans.add("".join(run[s_i:e_i]))
    return spans


def _open_rw(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    return conn


def _exact_pages_for_table(conn: sqlite3.Connection, table_name: str) -> Set[Tuple[int, int]]:
    by_page_det: Dict[Tuple[int, int], int] = defaultdict(int)
    by_page_subs: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for fid, pno, rk, amt in conn.execute(
        f"SELECT file_id, page_no, row_kind, COALESCE(amount, 0) FROM {table_name} WHERE file_id IS NOT NULL AND page_no IS NOT NULL"
    ).fetchall():
        key = (int(fid), int(pno))
        if rk == "detail":
            by_page_det[key] += int(amt)
        elif rk == "page_subtotal" and int(amt) > 0:
            by_page_subs[key].append(int(amt))
    return {k for k, subs in by_page_subs.items() if len(subs) == 1 and by_page_det.get(k, 0) == subs[0]}


def find_quad_lock_recoveries(
    conn: sqlite3.Connection,
    *,
    target_table: str,
    counterpart_table: str,
    min_clean_amount: int = 500_000,
    max_trunc_amount: int = 500_000,
) -> List[Tuple[int, int, str, str, int, int]]:
    """Find unique quad-lock truncated-amount recoveries in target_table supported by counterpart_table."""
    exact_pages = _exact_pages_for_table(conn, target_table)
    cp_by_key: Dict[Tuple[int, str, str], Set[int]] = defaultdict(set)
    for ruid, eid, diso, amt in conn.execute(
        f"""
        SELECT report_uid, entity_id, date_iso, COALESCE(amount, 0)
          FROM {counterpart_table}
         WHERE row_kind = 'detail'
           AND COALESCE(entity_id, '') != ''
           AND COALESCE(date_iso, '') != ''
           AND COALESCE(amount, 0) >= ?
        """,
        (min_clean_amount,),
    ).fetchall():
        cp_by_key[(int(ruid), str(eid), str(diso))].add(int(amt))

    recoveries: List[Tuple[int, int, str, str, int, int]] = []
    for rid, ruid, fid, pno, eid, diso, amt, rt in conn.execute(
        f"""
        SELECT id, report_uid, file_id, page_no, entity_id, date_iso, COALESCE(amount, 0), raw_text
          FROM {target_table}
         WHERE row_kind = 'detail'
           AND COALESCE(entity_id, '') != ''
           AND COALESCE(date_iso, '') != ''
           AND COALESCE(amount, 0) < ?
           AND raw_text IS NOT NULL
        """,
        (max_trunc_amount,),
    ).fetchall():
        if fid is not None and pno is not None and (int(fid), int(pno)) in exact_pages:
            continue
        cands = cp_by_key.get((int(ruid), str(eid), str(diso)))
        if not cands:
            continue
        old_amt = int(amt or 0)
        old_s = str(old_amt)
        num_spans = _extract_compact_num_spans(str(rt or ""))
        matched: Set[int] = set()
        for ca in cands:
            if ca <= old_amt:
                continue
            ca_s = str(ca)
            if (old_amt == 0 or old_s in ca_s) and ca_s in num_spans:
                matched.add(ca)
        if len(matched) == 1:
            recoveries.append((int(rid), int(ruid), str(eid), str(diso), old_amt, next(iter(matched))))
    return recoveries


def _date_iso_to_r7(date_iso: str) -> str:
    _y, m, d = date_iso.split("-")
    return f"R7/{int(m)}/{int(d)}"


def _replace_jcp_f16_pages(
    conn: sqlite3.Connection,
    *,
    report_uid: int,
    file_id: int,
    pages: Dict[int, Tuple[int, List[Tuple[int, str, str, str, str]]]],
    expected_grand: int,
    apply: bool,
) -> Dict[str, int]:
    grand = 0
    total_rows = 0
    for pno, (sub, rows) in sorted(pages.items()):
        s = sum(r[0] for r in rows)
        assert s == sub, f"u{report_uid} p.{pno}: {s} != {sub}"
        grand += s
        total_rows += len(rows)
    assert grand == expected_grand, f"u{report_uid}: {grand} != {expected_grand}"

    pnos = sorted(pages.keys())
    ph = ",".join("?" for _ in pnos)
    old_cnt = conn.execute(
        f"SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid = ? AND file_id = ? AND page_no IN ({ph})",
        (report_uid, file_id, *pnos),
    ).fetchone()[0]
    page_job_ids = {
        int(r[0]): int(r[1])
        for r in conn.execute(
            f"SELECT page_no, MIN(job_id) FROM form_16_grants_detail WHERE report_uid = ? AND file_id = ? AND page_no IN ({ph}) GROUP BY page_no",
            (report_uid, file_id, *pnos),
        ).fetchall()
    }
    fallback_job_id_row = conn.execute(
        "SELECT COALESCE(MIN(job_id), 0) FROM form_16_grants_detail WHERE report_uid = ? AND file_id = ?",
        (report_uid, file_id),
    ).fetchone()
    fallback_job_id = int(fallback_job_id_row[0] if fallback_job_id_row else 0)
    if apply:
        conn.execute(
            f"DELETE FROM form_16_grants_detail WHERE report_uid = ? AND file_id = ? AND page_no IN ({ph})",
            (report_uid, file_id, *pnos),
        )
        inserts: List[Tuple[Any, ...]] = []
        now_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for pno, (sub, rows) in sorted(pages.items()):
            jid = page_job_ids.get(pno, fallback_job_id)
            for idx, (amt, dt_iso, nm, addr, eid) in enumerate(rows, 1):
                dt_r = _date_iso_to_r7(dt_iso)
                inserts.append((
                    report_uid, file_id, jid, pno, idx, 1.0, '["VISUAL_VERIFIED_DROP193"]',
                    f"寄附・交付金 | {amt:,} | {dt_r} | {nm} | {addr}", now_ts,
                    "detail", "寄附・交付金", amt, dt_r, dt_iso, nm, addr,
                    nm, nm, addr, eid,
                ))
            inserts.append((
                report_uid, file_id, jid, pno, len(rows) + 1, 1.0, '["VISUAL_VERIFIED_DROP193"]',
                f"この頁の小計 | {sub:,}", now_ts,
                "page_subtotal", None, sub, None, None, None, None,
                None, None, None, None,
            ))
        for i in range(0, len(inserts), 50):
            conn.executemany(
                """
                INSERT INTO form_16_grants_detail (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, expense_item_raw, amount, date_str, date_iso,
                    recipient_name_raw, office_address_raw,
                    cleaned_name, name_entity_key, cleaned_address, entity_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                inserts[i : i + 50],
            )
            conn.commit()
    return {"old_rows": old_cnt, "new_detail_rows": total_rows, "new_subtotal_rows": len(pages), "grand_yen": grand}


def _recleanse_drop193_ldp_typos(conn: sqlite3.Connection, *, apply: bool) -> Dict[str, int]:
    specs = [
        ("form_05_grant_income", "grantor_name_raw"),
        ("form_07_donations", "donor_name_raw"),
        ("form_15_political_expenses", "payee_name_raw"),
        ("form_16_grants_detail", "recipient_name_raw"),
    ]
    out: Dict[str, int] = {}
    updates: List[Tuple[str, Tuple[Any, ...]]] = []
    for tbl, ncol in specs:
        cnt = 0
        for rid, raw_nm, cur_cl in conn.execute(
            f"""
            SELECT id, {ncol}, cleaned_name FROM {tbl}
             WHERE row_kind = 'detail'
               AND ({ncol} LIKE '%由民主党%' OR {ncol} LIKE '%自由民主光%' OR {ncol} LIKE '%山山共主党%'
                    OR {ncol} LIKE '%選挙又%' OR {ncol} LIKE '%比例又%' OR {ncol} LIKE '%自由.民主党%'
                    OR cleaned_name LIKE '%由民主党%' OR cleaned_name LIKE '%自由民主光%' OR cleaned_name LIKE '%山山共主党%'
                    OR cleaned_name LIKE '%選挙又%' OR cleaned_name LIKE '%比例又%' OR cleaned_name LIKE '%自由.民主党%')
            """
        ).fetchall():
            src = str(raw_nm or cur_cl or "")
            if not _DROP193_TYPO_RE.search(src) and not _DROP193_TYPO_RE.search(str(cur_cl or "")):
                continue
            new_cl = repair_political_org_ocr_misreads(src, collapse_spaces=True)
            if not new_cl or new_cl == (cur_cl or ""):
                continue
            if "大分県目田市" in src and "大分県目田市" not in new_cl:
                continue
            cnt += 1
            updates.append((
                f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ? WHERE id = ?",
                (new_cl, new_cl, int(rid)),
            ))
        out[tbl] = cnt
    if apply and updates:
        for i in range(0, len(updates), 50):
            for sql, params in updates[i : i + 50]:
                conn.execute(sql, params)
            conn.commit()
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Drop 193 Wave 4 quad-lock & visual fixes.")
    parser.add_argument("--apply", action="store_true", help="Commit changes to base.db (default: dry-run).")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=get_default_batch_db())
    args = parser.parse_args()

    print(f"[Drop 193] Mode={'APPLY' if args.apply else 'DRY-RUN'} base_db={args.base_db}")
    assert sum(r[0] for r in _U13_F05_ROWS) == 10_125_882
    assert sum(r[0] for r in _U1436_F05_ROWS) == 1_028_790

    base = _open_rw(args.base_db)
    batch: Optional[sqlite3.Connection] = _open_rw(args.batch_db) if args.batch_db.is_file() else None
    stats: Dict[str, Any] = {}

    try:
        if args.apply and batch is not None:
            sync_entity_sequences(base, batch)
            sync_entity_sequences(batch, base)

        # 1. u13770 -> u13481 (form_15 id=500589, 500590 -> 19,850,000 x2 日本医師連盟)
        stats["u13770_f15_rows"] = base.execute(
            "SELECT COUNT(*) FROM form_15_political_expenses WHERE id IN (500589, 500590) AND report_uid = 13770"
        ).fetchone()[0]
        if args.apply:
            for rid, ds, di in ((500589, "R7/6/30", "2025-06-30"), (500590, "R7/11/27", "2025-11-27")):
                base.execute(
                    """
                    UPDATE form_15_political_expenses
                       SET amount = 19850000, date_str = ?, date_iso = ?,
                           payee_name_raw = '日本医師連盟', cleaned_name = '日本医師連盟',
                           name_entity_key = '日本医師連盟', entity_id = 'D000000016814',
                           confidence_flags = '["VISUAL_VERIFIED_DROP193"]'
                     WHERE id = ? AND report_uid = 13770
                    """,
                    (ds, di, rid),
                )

        # 2. u9459 -> u2460 (50M + Osaka HQ link)
        stats["u9459_f15_50m"] = base.execute(
            "SELECT COUNT(*) FROM form_15_political_expenses WHERE id = 349208 AND report_uid = 9459 AND amount = 5000"
        ).fetchone()[0]
        stats["u9459_f16_50m"] = base.execute(
            "SELECT COUNT(*) FROM form_16_grants_detail WHERE id = 40544 AND report_uid = 9459 AND amount = 5000"
        ).fetchone()[0]
        stats["u9459_f15_osaka_link"] = base.execute(
            "SELECT COUNT(*) FROM form_15_political_expenses WHERE report_uid = 9459 AND row_kind = 'detail' AND entity_id = 'U000000004714'"
        ).fetchone()[0]
        stats["u9459_f16_osaka_link"] = base.execute(
            "SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid = 9459 AND row_kind = 'detail' AND entity_id = 'U000000004714'"
        ).fetchone()[0]
        if args.apply:
            base.execute("UPDATE form_15_political_expenses SET amount = 50000000, confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 349208 AND report_uid = 9459")
            base.execute("UPDATE form_16_grants_detail SET amount = 50000000, confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 40544 AND report_uid = 9459")
            base.execute("UPDATE form_15_political_expenses SET cleaned_name = '公明党大阪府本部', name_entity_key = '公明党大阪府本部', entity_id = 'D000000003663', confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE report_uid = 9459 AND row_kind = 'detail' AND entity_id = 'U000000004714'")
            base.execute("UPDATE form_16_grants_detail SET cleaned_name = '公明党大阪府本部', name_entity_key = '公明党大阪府本部', entity_id = 'D000000003663', confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE report_uid = 9459 AND row_kind = 'detail' AND entity_id = 'U000000004714'")

        # 3. u1172 (公明党千葉県本部 fid=1188): p.100/p.101 fixes + move p.104/p.105 f15 -> f16
        stats["u1172_p104_p105_f15_to_move"] = base.execute(
            "SELECT COUNT(*) FROM form_15_political_expenses WHERE report_uid = 1172 AND file_id = 1188 AND page_no IN (104, 105)"
        ).fetchone()[0]
        if args.apply:
            base.execute("UPDATE form_15_political_expenses SET amount = 2241860, confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 241204 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET payee_name_raw = '公明党北総総支部', cleaned_name = '公明党北総総支部', name_entity_key = '公明党北総総支部' WHERE id = 241212 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET entity_id = 'D000000001934' WHERE id = 241201 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET payee_name_raw = '公明党', cleaned_name = '公明党', name_entity_key = '公明党', entity_id = 'D000000028464', confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 241215 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET amount = 63000, confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 241217 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET amount = 120740, confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 241220 AND report_uid = 1172")
            base.execute("UPDATE form_15_political_expenses SET payee_name_raw = '公明党', cleaned_name = '公明党', name_entity_key = '公明党', date_str = '2025/12/24', date_iso = '2025-12-24', entity_id = 'D000000028464', confidence_flags = '[\"VISUAL_VERIFIED_DROP193\"]' WHERE id = 241227 AND report_uid = 1172")

            s100 = base.execute("SELECT SUM(amount) FROM form_15_political_expenses WHERE report_uid = 1172 AND page_no = 100 AND row_kind = 'detail'").fetchone()[0]
            s101 = base.execute("SELECT SUM(amount) FROM form_15_political_expenses WHERE report_uid = 1172 AND page_no = 101 AND row_kind = 'detail'").fetchone()[0]
            assert s100 == 11_378_065, f"u1172 p.100 sum={s100} != 11378065"
            assert s101 == 14_190_981, f"u1172 p.101 sum={s101} != 14190981"

            # Move p.104 & p.105 from form_15 -> form_16 (idempotent: delete any existing u1172 f16 on p.104/105 first)
            rows_104_105 = base.execute(
                """
                SELECT file_id, job_id, page_no, row_index, confidence, raw_text, extracted_at, row_kind,
                       amount, date_str, date_iso, payee_name_raw, address_raw, remarks,
                       cleaned_name, name_entity_key, cleaned_address, address_entity_key,
                       postal_code, prefecture, entity_id
                  FROM form_15_political_expenses
                 WHERE report_uid = 1172 AND file_id = 1188 AND page_no IN (104, 105)
                 ORDER BY page_no, id
                """
            ).fetchall()
            if rows_104_105:
                base.execute("DELETE FROM form_16_grants_detail WHERE report_uid = 1172 AND file_id = 1188 AND page_no IN (104, 105)")
                p105_jid = next((int(r["job_id"]) for r in rows_104_105 if int(r["page_no"]) == 105), 0)
                now_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
                for r in rows_104_105:
                    nm = r["payee_name_raw"]
                    cl = r["cleaned_name"]
                    eid = r["entity_id"]
                    if nm == "公明党" or eid == "8011105001478":
                        eid = "D000000028464"
                    elif eid == "D000000029723":
                        eid = "D000000001934"
                    base.execute(
                        """
                        INSERT INTO form_16_grants_detail (
                            report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                            raw_text, extracted_at, row_kind, expense_item_raw, amount, date_str, date_iso,
                            recipient_name_raw, office_address_raw, remarks,
                            cleaned_name, name_entity_key, cleaned_address, address_entity_key,
                            postal_code, prefecture, entity_id
                        ) VALUES (?, ?, ?, ?, ?, ?, '["VISUAL_VERIFIED_DROP193_MOVED_F15_TO_F16"]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            1172, r["file_id"], r["job_id"], r["page_no"], r["row_index"], r["confidence"],
                            r["raw_text"], r["extracted_at"] or now_ts, r["row_kind"],
                            "寄附・交付金" if r["row_kind"] == "detail" else None,
                            r["amount"], r["date_str"], r["date_iso"], nm, r["address_raw"], r["remarks"],
                            cl, r["name_entity_key"], r["cleaned_address"], r["address_entity_key"],
                            r["postal_code"], r["prefecture"], eid,
                        ),
                    )
                # Insert printed page_subtotal for p.105
                base.execute(
                    """
                    INSERT INTO form_16_grants_detail (
                        report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                        raw_text, extracted_at, row_kind, amount
                    ) VALUES (1172, 1188, ?, 105, 15, 1.0, '["VISUAL_VERIFIED_DROP193"]', 'この頁の小計 | 14,280,981', ?, 'page_subtotal', 14280981)
                    """,
                    (p105_jid, now_ts),
                )
                base.execute("DELETE FROM form_15_political_expenses WHERE report_uid = 1172 AND file_id = 1188 AND page_no IN (104, 105)")
                s104 = base.execute("SELECT SUM(amount) FROM form_16_grants_detail WHERE report_uid = 1172 AND page_no = 104 AND row_kind = 'detail'").fetchone()[0]
                s105 = base.execute("SELECT SUM(amount) FROM form_16_grants_detail WHERE report_uid = 1172 AND page_no = 105 AND row_kind = 'detail'").fetchone()[0]
                assert s104 == 11_378_065, f"u1172 f16 p.104 sum={s104} != 11378065"
                assert s105 == 14_280_981, f"u1172 f16 p.105 sum={s105} != 14280981"
            base.commit()

        # 4. Address-verified filer purpose-in-grantor fixes (u1435, u24, u7887) + u1436/u13 exact replacements
        for label, ruid, addr_like, target_name, target_eid in (
            ("u1435_sansei_wakayama", 1435, "%赤坂マカベビル%", "参政党", "D000000028465"),
            ("u24_jcp_hokusei", 24, "%津市船頭町津興3391%", "日本共産党三重県委員会", "D000000017083"),
            ("u7887_ldp_nago", 7887, "%久茂地3-11-13%", "自由民主党沖縄県支部連合会", "D000000022541"),
        ):
            cnt = base.execute(
                "SELECT COUNT(*) FROM form_05_grant_income WHERE report_uid = ? AND row_kind = 'detail' AND office_address_raw LIKE ?",
                (ruid, addr_like),
            ).fetchone()[0]
            stats[label] = cnt
            if args.apply and cnt:
                base.execute(
                    """
                    UPDATE form_05_grant_income
                       SET remarks = COALESCE(NULLIF(TRIM(remarks), ''), grantor_name_raw),
                           cleaned_name = ?, name_entity_key = ?, entity_id = ?,
                           confidence_flags = '["VISUAL_VERIFIED_DROP193_ADDR_LINK"]'
                     WHERE report_uid = ? AND row_kind = 'detail' AND office_address_raw LIKE ?
                    """,
                    (target_name, target_name, target_eid, ruid, addr_like),
                )
                base.commit()

        # u1436 (参政党和歌山第1支部 p.3 exact 5 rows = 1,028,790)
        now_ts_f05 = datetime.now(timezone.utc).isoformat(timespec="seconds")
        stats["u1436_old_rows"] = base.execute("SELECT COUNT(*) FROM form_05_grant_income WHERE report_uid = 1436 AND file_id = 1454 AND page_no = 3").fetchone()[0]
        if args.apply:
            u1436_jid = int(base.execute("SELECT COALESCE(MIN(job_id), 0) FROM form_05_grant_income WHERE report_uid = 1436 AND file_id = 1454 AND page_no = 3").fetchone()[0])
            base.execute("DELETE FROM form_05_grant_income WHERE report_uid = 1436 AND file_id = 1454 AND page_no = 3")
            for idx, (amt, ds, di, g_raw, addr, target_nm, eid) in enumerate(_U1436_F05_ROWS, 1):
                base.execute(
                    """
                    INSERT INTO form_05_grant_income (
                        report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                        raw_text, extracted_at, row_kind, grantor_name_raw, amount, date_str, date_iso,
                        office_address_raw, remarks, cleaned_name, name_entity_key, cleaned_address, entity_id
                    ) VALUES (1436, 1454, ?, 3, ?, 1.0, '["VISUAL_VERIFIED_DROP193_ADDR_LINK"]', ?, ?, 'detail', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (u1436_jid, idx, f"{g_raw} | {amt:,} | {ds} | {addr}", now_ts_f05, g_raw, amt, ds, di, addr, g_raw, target_nm, target_nm, addr, eid),
                )
            base.execute(
                """
                INSERT INTO form_05_grant_income (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, amount
                ) VALUES (1436, 1454, ?, 3, 6, 1.0, '["VISUAL_VERIFIED_DROP193"]', 'この頁の小計 | 1,028,790', ?, 'page_subtotal', 1028790)
                """,
                (u1436_jid, now_ts_f05),
            )
            base.commit()

        # u13 (参政党三重県支部連合会 p.4 exact 11 rows = 10,125,882)
        stats["u13_old_rows"] = base.execute("SELECT COUNT(*) FROM form_05_grant_income WHERE report_uid = 13 AND file_id = 13 AND page_no = 4").fetchone()[0]
        if args.apply:
            u13_jid = int(base.execute("SELECT COALESCE(MIN(job_id), 0) FROM form_05_grant_income WHERE report_uid = 13 AND file_id = 13 AND page_no = 4").fetchone()[0])
            base.execute("DELETE FROM form_05_grant_income WHERE report_uid = 13 AND file_id = 13 AND page_no = 4")
            for idx, (amt, ds, di, nm, addr, rem, eid) in enumerate(_U13_F05_ROWS, 1):
                base.execute(
                    """
                    INSERT INTO form_05_grant_income (
                        report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                        raw_text, extracted_at, row_kind, grantor_name_raw, amount, date_str, date_iso,
                        office_address_raw, remarks, cleaned_name, name_entity_key, cleaned_address, entity_id
                    ) VALUES (13, 13, ?, 4, ?, 1.0, '["VISUAL_VERIFIED_DROP193"]', ?, ?, 'detail', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (u13_jid, idx, f"{nm} | {amt:,} | {ds} | {addr} | {rem}", now_ts_f05, nm, amt, ds, di, addr, rem, nm, nm, addr, eid),
                )
            base.execute(
                """
                INSERT INTO form_05_grant_income (
                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                    raw_text, extracted_at, row_kind, amount
                ) VALUES (13, 13, ?, 4, 12, 1.0, '["VISUAL_VERIFIED_DROP193"]', '合計 | 10,125,882', ?, 'page_subtotal', 10125882)
                """,
                (u13_jid, now_ts_f05),
            )
            base.commit()

        # 5. u3199 (p.398..413) & u8111 (p.64..68) exact visually verified JCP form_16 pages
        stats["u3199_f15_stubs_deleted"] = base.execute(
            "SELECT COUNT(*) FROM form_15_political_expenses WHERE report_uid = 3199 AND file_id = 3220 AND page_no IN (398, 399, 400) AND amount IS NULL"
        ).fetchone()[0]
        if args.apply:
            base.execute(
                "DELETE FROM form_15_political_expenses WHERE report_uid = 3199 AND file_id = 3220 AND page_no IN (398, 399, 400) AND amount IS NULL"
            )
            base.commit()
        stats["u3199_f16"] = _replace_jcp_f16_pages(
            base, report_uid=3199, file_id=3220, pages=U3199_F16_PAGES, expected_grand=U3199_F16_GRAND_TOTAL, apply=args.apply
        )
        stats["u8111_f16"] = _replace_jcp_f16_pages(
            base, report_uid=8111, file_id=8133, pages=U8111_F16_PAGES, expected_grand=U8111_F16_GRAND_TOTAL, apply=args.apply
        )

        # 6. Guarded recleanse for newly added LDP OCR typo rules
        stats["recleanse_ldp_typos"] = _recleanse_drop193_ldp_typos(base, apply=args.apply)

        # 7. Quad-lock cross-form f15 <-> f16 truncated-amount recovery
        rec_15 = find_quad_lock_recoveries(
            base, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        rec_16 = find_quad_lock_recoveries(
            base, target_table="form_16_grants_detail", counterpart_table="form_15_political_expenses"
        )
        stats["quad_lock_f15_from_f16_count"] = len(rec_15)
        stats["quad_lock_f15_from_f16_delta_yen"] = sum(r[5] - r[4] for r in rec_15)
        stats["quad_lock_f16_from_f15_count"] = len(rec_16)
        stats["quad_lock_f16_from_f15_delta_yen"] = sum(r[5] - r[4] for r in rec_16)
        if not args.apply:
            print("  [sample quad_lock f15<-f16]:", rec_15[:10])
            print("  [sample quad_lock f16<-f15]:", rec_16[:10])

        if args.apply:
            pending: List[Tuple[str, Tuple[Any, ...]]] = []
            for rid, _ruid, _eid, _diso, _old, new_amt in rec_15:
                pending.append((
                    "UPDATE form_15_political_expenses SET amount = ?, confidence_flags = '[\"QUAD_LOCK_DROP193\"]' WHERE id = ?",
                    (new_amt, rid),
                ))
            for rid, _ruid, _eid, _diso, _old, new_amt in rec_16:
                pending.append((
                    "UPDATE form_16_grants_detail SET amount = ?, confidence_flags = '[\"QUAD_LOCK_DROP193\"]' WHERE id = ?",
                    (new_amt, rid),
                ))
            for i in range(0, len(pending), 50):
                for sql, params in pending[i : i + 50]:
                    base.execute(sql, params)
                base.commit()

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
        print(f"  {k}: {v:,}" if isinstance(v, int) else f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
