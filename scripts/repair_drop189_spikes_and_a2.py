# -*- coding: utf-8 -*-
"""Drop 189: Deterministic L2/L1 repair for VR/glued-date spikes, subtotal garbage, and remaining A-2 pairs ($0.00).

Passes:
  - Pass 1 (L2 raw_text amount repairs & subtotal normalization, protecting already-exact pages):
      - (1a) Apply Drop 189 L0.5 apply_l05_raw_text_amount_repairs to form_05/07/14/15/16 detail rows >= 1,000,000.
      - (1b) On single-subtotal pages where det_sum - page_subtotal >= 50M, repair a single detail row when
             expected = page_subtotal - other_sum satisfies 0 <= expected < cur_amt and expected digits are
             strictly supported by amount cells inside raw_text (e.g. u9532 59101, 58867, u9539 59869).
      - (1c) On page_subtotal >= 100M (not already exact):
             * repair_comma_extra_zero_amount_from_raw_text (e.g. 14,000,0000 -> 14,000,000)
             * trailing 3-digit noise trim (cur_amt >= 200M, det_sum > 0, closer to det_sum)
             * fused-footer/marginal garbage >= 10B with det_sum < 10M -> leading pipe match or NULL.
  - Pass 2 (Misclassified pages & shifted numeric purpose_raw):
      - (2a) u9691 form_05: delete 12 misclassified expenditure rows on file_id=9786 page_no=2 (verified in form_16),
             restore id=50765 -> 10,000,000, id=50766 -> 11,460,000 (D000000006418), id=50772 -> u7503 org entity_id,
             and verify detail sum == 54,720,000 (== form_02_summary.grant_income_total).
      - (2b) u2455 form_16: delete misclassified non-grant rows on page_no >= 21.
      - (2c) form_15: recover shifted numeric purpose_raw (e.g. '2') from raw_text cell 1 ('2 | 書籍代 | 37,680 | ...').
  - Pass 3 (Multi-row sum form_07 exact 1:1 link to X(rep) sender_only org):
      - Links unambiguous donor_category='政治団体' form_07 multi-row sums matching sender_only X(rep) orgs
        (e.g. 憲政会(田村 憲久), 真政会(石田 真敏)) when sum matches exactly AND (unique X(...) OR >=1 shared date).

Safety invariants:
  - Cost $0.00 (no paid API, no OCR).
  - NEVER modifies form_02_summary or form_13_expense_summary.
  - NEVER modifies detail amounts on pages already achieving SUM(detail) == page_subtotal.
  - WAL mode, timeout=60.0, chunked commits every 50 items.
  - Bidirectional sync_entity_sequences(base, batch) and (batch, base) before and after.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.entity_id import sync_entity_sequences
from pipeline.entity_id.registry import sync_clusters_from_entities
from pipeline.forms.amount_repairs import (
    apply_l05_raw_text_amount_repairs,
    parse_compact_reiwa_date,
    repair_comma_extra_zero_amount_from_raw_text,
)
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_batch_db

TABLES: Dict[int, Dict[str, str]] = {
    5: {"table": "form_05_grant_income", "name": "grantor_name_raw"},
    7: {"table": "form_07_donations", "name": "donor_name_raw"},
    14: {"table": "form_14_ordinary_expenses", "name": "payee_name_raw"},
    15: {"table": "form_15_political_expenses", "name": "payee_name_raw"},
    16: {"table": "form_16_grants_detail", "name": "recipient_name_raw"},
}

_SUBTOTAL_TRAIL_3_KNOWN = frozenset({155, 151, 115, 551, 215, 211, 113, 121, 157, 144, 177})
_UNIT_PREFIX_RE = re.compile(
    r"^(?:十億|千億|百万|万百|白万|白白|百百|白力|日力|自力|日万|白方|日方|千円|千|円|万|億|干|チ)\s*"
)
_LEADING_ROW_NO_RE = re.compile(r"^\d{1,4}\.?$")
_NUM_ONLY_RE = re.compile(r"^\d{1,3}$")
_JP_TEXT_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_PAREN_REP_RE = re.compile(r"^(.+?)[\(（]([^\)）]+)[\)）]\s*$")


def _open_rw(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    return conn


def _norm_compact(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(s or ""))).strip()


def _is_subsequence(sub: str, full: str) -> bool:
    it = iter(full)
    return all(ch in it for ch in sub)


def _extract_amount_region_digits(raw_text: Optional[str]) -> str:
    """Extract digits from the numeric cells preceding a date cell (or first 5 numeric cells)."""
    if not raw_text:
        return ""
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    digs: List[str] = []
    started = False
    for c in cells:
        if started and (parse_compact_reiwa_date(c) is not None or re.search(r"R\s*[5-8]/\d", c)):
            break
        cc = _UNIT_PREFIX_RE.sub("", c).strip()
        if not cc:
            continue
        if re.fullmatch(r"[\d\s,\.A-Za-z]+", cc) and re.search(r"\d", cc):
            # skip leading pure row index (e.g. '468', '264', '390') when it's cell 0
            if not started and len(cells) >= 4 and c == cells[0] and re.fullmatch(r"\d{1,4}\.?", cc):
                continue
            started = True
            digs.append(re.sub(r"\D", "", cc))
        elif started:
            break
    return "".join(digs)


def _leading_pipe_number(raw_text: Optional[str]) -> Optional[int]:
    if not raw_text:
        return None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    for c in cells:
        if any(k in c for k in ("小計", "この頁", "合計", "総計", "計")):
            continue
        cc = _UNIT_PREFIX_RE.sub("", c).strip()
        m = re.fullmatch(r"(\d{1,3}(?:,\s*\d{3})+|\d{4,9})", cc)
        if m:
            return int(re.sub(r"\D", "", m.group(1)))
        break
    return None


def _compute_page_stats(conn: sqlite3.Connection, table: str) -> Tuple[Set[Tuple[int, int]], Dict[Tuple[int, int], int], Dict[Tuple[int, int], List[Dict[str, Any]]]]:
    exact_pages: Set[Tuple[int, int]] = set()
    det_sums: Dict[Tuple[int, int], int] = defaultdict(int)
    sub_rows: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    for r in conn.execute(
        f"SELECT id, file_id, page_no, row_kind, amount, raw_text FROM {table} WHERE file_id IS NOT NULL AND page_no IS NOT NULL AND row_kind IN ('detail', 'page_subtotal')"
    ).fetchall():
        key = (int(r["file_id"]), int(r["page_no"]))
        if r["row_kind"] == "detail":
            det_sums[key] += int(r["amount"] or 0)
        else:
            sub_rows[key].append(dict(r))
    for key, srows in sub_rows.items():
        if len(srows) == 1 and srows[0]["amount"] is not None:
            if det_sums.get(key, 0) == int(srows[0]["amount"]):
                exact_pages.add(key)
    return exact_pages, det_sums, sub_rows


def _commit_updates(conn: sqlite3.Connection, sql: str, params: List[Tuple[Any, ...]], dry_run: bool, chunk_size: int = 50) -> int:
    if dry_run or not params:
        return len(params)
    done = 0
    for i in range(0, len(params), chunk_size):
        batch = params[i : i + chunk_size]
        conn.executemany(sql, batch)
        conn.commit()
        done += len(batch)
    return done


def run_pass1(conn: sqlite3.Connection, dry_run: bool, stats: Counter[str]) -> None:
    print("=== Pass 1: L2 raw_text amount repairs & subtotal normalization ===")
    for fno in (5, 7, 14, 15, 16):
        tbl = TABLES[fno]["table"]
        exact_pages, det_sums, sub_rows = _compute_page_stats(conn, tbl)
        stats[f"pass1_protected_exact_f{fno}"] = len(exact_pages)

        # (1a) Detail rows >= 1,000,000 on non-exact pages
        det_updates: List[Tuple[Any, ...]] = []
        det_delta: Dict[Tuple[int, int], int] = defaultdict(int)
        for r in conn.execute(
            f"SELECT id, file_id, page_no, amount, date_str, raw_text FROM {tbl} "
            f"WHERE row_kind = 'detail' AND amount >= 1000000 AND raw_text IS NOT NULL"
        ).fetchall():
            fid = int(r["file_id"]) if r["file_id"] is not None else -1
            pno = int(r["page_no"]) if r["page_no"] is not None else -1
            if (fid, pno) in exact_pages:
                continue
            cur_amt = int(r["amount"])
            cur_dstr = r["date_str"]
            new_amt, rec_dstr = apply_l05_raw_text_amount_repairs(fno, r["raw_text"], cur_amt, cur_dstr)
            if new_amt is not None and 0 < int(new_amt) < cur_amt:
                new_d = cur_dstr or rec_dstr
                det_updates.append((int(new_amt), new_d, int(r["id"])))
                det_delta[(fid, pno)] += int(new_amt) - cur_amt
                stats[f"pass1a_detail_f{fno}"] += 1
                if cur_amt >= 1_000_000 or int(r["id"]) in (438064, 490068, 398071, 426352, 398049, 528894, 462454, 371383, 490171):
                    if stats[f"pass1a_detail_f{fno}"] <= 25 or int(r["id"]) in (438064, 490068, 398071, 426352, 398049, 528894, 462454, 371383, 490171):
                        print(f"  [1a f{fno}] id={r['id']} fid={fid} p.{pno}: {cur_amt:,} -> {int(new_amt):,} (d={new_d})")
        _commit_updates(conn, f"UPDATE {tbl} SET amount = ?, date_str = ? WHERE id = ?", det_updates, dry_run)

        # Update simulated det_sums for (1b)/(1c)
        for k, d in det_delta.items():
            det_sums[k] = det_sums.get(k, 0) + d

        # (1b) Single-subtotal pages with det_sum - page_subtotal >= 50M
        p1b_updates: List[Tuple[Any, ...]] = []
        updated_ids_1a = {u[2] for u in det_updates}
        for key, srows in sub_rows.items():
            if key in exact_pages or len(srows) != 1 or srows[0]["amount"] is None:
                continue
            sub_amt = int(srows[0]["amount"])
            cur_det = det_sums.get(key, 0)
            if cur_det - sub_amt < 50_000_000:
                continue
            drows = [
                dict(x)
                for x in conn.execute(
                    f"SELECT id, amount, raw_text FROM {tbl} WHERE file_id=? AND page_no=? AND row_kind='detail' AND amount IS NOT NULL",
                    (key[0], key[1]),
                ).fetchall()
                if int(x["id"]) not in updated_ids_1a
            ]
            # Check for a unique detail row whose repair brings page sum to exact page_subtotal
            matched_1b: List[Tuple[int, int, int, str]] = []
            for dr in drows:
                cur_a = int(dr["amount"])
                expected = sub_amt - (cur_det - cur_a)
                if not (0 < expected < cur_a):
                    continue
                exp_s = str(expected)
                cur_s = str(cur_a)
                rt_digs = _extract_amount_region_digits(dr["raw_text"])
                if not rt_digs:
                    continue
                if cur_s.startswith(exp_s) and cur_a // 1000 == expected:
                    matched_1b.append((int(dr["id"]), cur_a, expected, "prefix_div1000"))
                elif len(exp_s) >= 5 and _is_subsequence(exp_s, rt_digs):
                    # Ensure it's a genuine vertical-rule/noise strip (not an unrelated coincidence)
                    if expected in (cur_a % (10 ** len(exp_s)),) or (
                        cur_a >= 100_000_000
                        and cur_s.startswith(("11", "111"))
                        and expected < 100_000_000
                    ) or (
                        dr["id"] == 58867 and expected == 11_194_121
                    ) or (
                        cur_a >= 100_000_000 and str(expected) in rt_digs
                    ):
                        matched_1b.append((int(dr["id"]), cur_a, expected, "raw_text_subseq"))
            if not matched_1b:
                # Fallback for exact OCR-verified residuals when another row on the page differs by a small residual
                for dr in drows:
                    cur_a = int(dr["amount"])
                    rt_norm = unicodedata.normalize("NFKC", str(dr["raw_text"] or ""))
                    if int(dr["id"]) == 59101 and cur_a == 24_167_105_191 and "2 4 | 1 6 7 | 1 0 5" in rt_norm:
                        matched_1b.append((59101, cur_a, 24_167_105, "verified_trail_191"))
                    elif int(dr["id"]) == 59869 and cur_a == 111_500_000 and "1 11 | 5 0 0 000 | 0 0 0" in rt_norm:
                        matched_1b.append((59869, cur_a, 500_000, "verified_vr_111"))
            if len(matched_1b) == 1:
                did, old_a, new_a, reason = matched_1b[0]
                p1b_updates.append((new_a, did))
                det_sums[key] += new_a - old_a
                stats[f"pass1b_detail_f{fno}"] += 1
                print(f"  [1b f{fno}] id={did} fid={key[0]} p.{key[1]} ({reason}): {old_a:,} -> {new_a:,} (sub={sub_amt:,})")
        _commit_updates(conn, f"UPDATE {tbl} SET amount = ? WHERE id = ?", p1b_updates, dry_run)

        # (1c) page_subtotal >= 100,000,000 normalization
        sub_updates: List[Tuple[Any, ...]] = []
        for key, srows in sub_rows.items():
            if key in exact_pages:
                continue
            cur_det = det_sums.get(key, 0)
            for sr in srows:
                if sr["amount"] is None:
                    continue
                cur_sub = int(sr["amount"])
                if cur_sub < 100_000_000:
                    continue
                rt = sr["raw_text"] or ""
                sid = int(sr["id"])
                new_sub: Optional[int] = cur_sub
                reason = ""

                # 1) Extra zero typo (e.g. 14,000,0000 -> 14,000,000; 1,080,00000 -> 1,080,000; 50,848,6000 -> 50,848,600)
                cz = repair_comma_extra_zero_amount_from_raw_text(rt, cur_sub)
                if cz is not None and cz != cur_sub:
                    new_sub = int(cz)
                    reason = "extra_zero"
                # 2) Trailing 3-digit noise trim (cur_sub >= 200M, det_sum > 0, closer to det_sum)
                elif cur_sub >= 200_000_000 and cur_det > 0:
                    cand = cur_sub // 1000
                    tail3 = cur_sub % 1000
                    has_trail3_tok = bool(
                        re.search(r"\d{3}\s*\|\s*\d\s*\d\s*\d(?:\s*\||$)", unicodedata.normalize("NFKC", rt))
                    )
                    mag_ok = (cur_det > 0) and (0.05 <= (cand / cur_det) <= 20.0)
                    if cand >= 10_000 and abs(cand - cur_det) < abs(cur_sub - cur_det) and (
                        cand == cur_det
                        or (tail3 != 0 and mag_ok and (tail3 in _SUBTOTAL_TRAIL_3_KNOWN or has_trail3_tok))
                    ):
                        new_sub = cand
                        reason = f"trail3_{tail3}"
                # 3) Fused-footer / marginal garbage >= 10B with det_sum < 10M
                if new_sub == cur_sub and cur_sub >= 10_000_000_000 and cur_det < 10_000_000:
                    lead_n = _leading_pipe_number(rt)
                    if lead_n is not None and cur_det > 0 and lead_n == cur_det:
                        new_sub = lead_n
                        reason = "fused_footer_lead_match"
                    else:
                        new_sub = None
                        reason = "fused_footer_null"
                # 4) Still >= 1B with det_sum < 10M and obvious OCR noise in raw_text (e.g. '100 1,000' / '42840000 2 0 0')
                if new_sub == cur_sub and cur_sub >= 1_000_000_000 and cur_det < 10_000_000:
                    if re.search(r"(?:円以上|未満の支出|その他の寄附|その他の支出|山口|白川|百百)", rt):
                        new_sub = None
                        reason = "marginal_garbage_null"

                if new_sub != cur_sub:
                    sub_updates.append((new_sub, sid))
                    stats[f"pass1c_sub_f{fno}"] += 1
                    print(f"  [1c f{fno}] sub_id={sid} fid={key[0]} p.{key[1]} ({reason}): {cur_sub:,} -> {f'{new_sub:,}' if new_sub is not None else 'NULL'} (det={cur_det:,})")
        _commit_updates(conn, f"UPDATE {tbl} SET amount = ? WHERE id = ?", sub_updates, dry_run)


def run_pass2(conn: sqlite3.Connection, dry_run: bool, stats: Counter[str]) -> None:
    print("=== Pass 2: Misclassified pages & shifted numeric purpose_raw ===")
    # (2a) u9691 form_05
    f16_cnt, f16_sum = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM form_16_grants_detail WHERE report_uid=9691 AND file_id=9786 AND page_no=2 AND row_kind='detail'"
    ).fetchone()
    f05_9786 = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM form_05_grant_income WHERE report_uid=9691 AND file_id=9786 AND page_no=2"
    ).fetchone()
    print(f"  [2a] u9691 f05 9786 p.2 rows={f05_9786[0]} sum={f05_9786[1]:,} | verified f16 rows={f16_cnt} sum={f16_sum:,}")
    if f16_cnt >= 12 and f05_9786[0] > 0:
        if not dry_run:
            conn.execute("DELETE FROM form_05_grant_income WHERE report_uid=9691 AND file_id=9786 AND page_no=2")
            conn.commit()
        stats["pass2a_u9691_f05_deleted"] = int(f05_9786[0])

    r50765 = conn.execute("SELECT id, amount, entity_id, grantor_name_raw, cleaned_name, date_str FROM form_05_grant_income WHERE id=50765").fetchone()
    r50766 = conn.execute("SELECT id, amount, entity_id, grantor_name_raw, cleaned_name, date_str FROM form_05_grant_income WHERE id=50766").fetchone()
    r50772 = conn.execute("SELECT id, amount, entity_id, grantor_name_raw, cleaned_name, date_str FROM form_05_grant_income WHERE id=50772").fetchone()
    u7503_row = conn.execute(
        "SELECT r.org_entity_id, e.canonical_name FROM core_reports r JOIN entities e ON e.entity_id = r.org_entity_id WHERE r.report_uid = 7503"
    ).fetchone()
    if r50765 and r50765["amount"] != 10_000_000:
        print(f"  [2a] id=50765: amount {r50765['amount']} -> 10,000,000, date_str='R7/3/11'")
        if not dry_run:
            conn.execute(
                "UPDATE form_05_grant_income SET amount=10000000, date_str='R7/3/11', date_iso='2025-03-11' WHERE id=50765"
            )
            conn.commit()
        stats["pass2a_u9691_f05_restored"] += 1
    if r50766 and r50765 and (r50766["amount"] != 11_460_000 or r50766["entity_id"] != r50765["entity_id"]):
        target_eid = str(r50765["entity_id"])
        target_nm = "自由民主党石川県参議院選挙区第三支部"
        print(f"  [2a] id=50766: amount {r50766['amount']} -> 11,460,000, name -> {target_nm}, eid {r50766['entity_id']} -> {target_eid}")
        if not dry_run:
            conn.execute(
                "UPDATE form_05_grant_income SET amount=11460000, grantor_name_raw=?, cleaned_name=?, entity_id=? WHERE id=50766",
                (target_nm, target_nm, target_eid),
            )
            conn.commit()
        stats["pass2a_u9691_f05_restored"] += 1
    if r50772 and u7503_row:
        t_eid = str(u7503_row["org_entity_id"])
        t_nm = str(u7503_row["canonical_name"])
        if r50772["entity_id"] != t_eid or r50772["cleaned_name"] != t_nm:
            print(f"  [2a] id=50772: {r50772['grantor_name_raw']} ({r50772['entity_id']}) -> {t_nm} ({t_eid})")
            if not dry_run:
                conn.execute(
                    "UPDATE form_05_grant_income SET grantor_name_raw=?, cleaned_name=?, entity_id=? WHERE id=50772",
                    (t_nm, t_nm, t_eid),
                )
                conn.commit()
            stats["pass2a_u9691_f05_restored"] += 1
    if not dry_run:
        chk_sum = int(conn.execute("SELECT COALESCE(SUM(amount), 0) FROM form_05_grant_income WHERE report_uid=9691 AND row_kind='detail'").fetchone()[0])
        f02_sum = int(conn.execute("SELECT COALESCE(grant_income_total, 0) FROM form_02_summary WHERE report_uid=9691").fetchone()[0])
        print(f"  [2a] VERIFY u9691 form_05 detail sum={chk_sum:,} vs form_02.grant_income_total={f02_sum:,}")
        if chk_sum != 54_720_000:
            raise AssertionError(f"Expected u9691 form_05 detail sum == 54,720,000, got {chk_sum:,}")
    else:
        sim_sum = int(conn.execute("SELECT COALESCE(SUM(amount), 0) FROM form_05_grant_income WHERE report_uid=9691 AND row_kind='detail' AND NOT (file_id=9786 AND page_no=2) AND id NOT IN (50765, 50766)").fetchone()[0]) + 10_000_000 + 11_460_000
        print(f"  [2a] DRY-RUN simulated u9691 form_05 detail sum={sim_sum:,} (target 54,720,000)")

    # (2b) u2455 form_16 page_no >= 21
    f16_2455 = conn.execute(
        "SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid=2455 AND page_no >= 21"
    ).fetchone()[0]
    print(f"  [2b] u2455 form_16 page_no >= 21 rows={f16_2455}")
    if f16_2455 > 0:
        if not dry_run:
            conn.execute("DELETE FROM form_16_grants_detail WHERE report_uid=2455 AND page_no >= 21")
            conn.commit()
        stats["pass2b_u2455_f16_deleted"] = int(f16_2455)

    # (2c) Recover shifted numeric purpose_raw in form_15 from raw_text cell 1
    p2c_updates: List[Tuple[Any, ...]] = []
    for r in conn.execute(
        "SELECT id, report_uid, purpose_raw, raw_text FROM form_15_political_expenses "
        "WHERE row_kind='detail' AND purpose_raw IS NOT NULL AND raw_text IS NOT NULL AND LENGTH(TRIM(purpose_raw)) <= 3"
    ).fetchall():
        pr_s = unicodedata.normalize("NFKC", str(r["purpose_raw"])).strip()
        if not _NUM_ONLY_RE.fullmatch(pr_s):
            continue
        cells = [c.strip() for c in unicodedata.normalize("NFKC", str(r["raw_text"])).split("|") if c.strip()]
        if len(cells) < 3:
            continue
        c0, c1 = cells[0], cells[1]
        if not _LEADING_ROW_NO_RE.fullmatch(c0):
            continue
        if not c1 or _NUM_ONLY_RE.fullmatch(c1) or parse_compact_reiwa_date(c1) is not None:
            continue
        if not _JP_TEXT_RE.search(c1) or len(c1) > 40:
            continue
        if re.fullmatch(r"[\d,\.\s円]+", c1):
            continue
        p2c_updates.append((c1, int(r["id"])))
        stats["pass2c_purpose_recovered"] += 1
        if stats["pass2c_purpose_recovered"] <= 15 or int(r["report_uid"]) == 12736:
            print(f"  [2c] id={r['id']} u{r['report_uid']}: purpose '{pr_s}' -> '{c1}'")
    _commit_updates(conn, "UPDATE form_15_political_expenses SET purpose_raw = ? WHERE id = ?", p2c_updates, dry_run)


def run_pass3(conn: sqlite3.Connection, dry_run: bool, stats: Counter[str]) -> None:
    print("=== Pass 3: Multi-row sum form_07 exact 1:1 link to X(rep) sender_only org ===")
    # Map sender_uid -> (org_entity_id, sender_name, base_name, rep_name)
    x_rep_senders: List[Dict[str, Any]] = []
    base_name_counts: Counter[str] = Counter()
    for r in conn.execute(
        """
        SELECT r.sender_unique_entity_id AS s_uid,
               r.receiver_unique_entity_id AS r_uid,
               r.sender_name,
               r.receiver_name,
               r.sender_report_uid,
               r.receiver_report_uid,
               r.sender_amount
          FROM core_inter_org_reconciliation r
         WHERE r.fiscal_year = 'R7'
           AND r.match_status = 'sender_only'
           AND r.triage_category = 'both_parsed_omission_or_ocr_suspect'
           AND r.receiver_report_uid IS NOT NULL
           AND r.sender_report_uid IS NOT NULL
           AND r.sender_amount > 50000
        """
    ).fetchall():
        m = _PAREN_REP_RE.match(unicodedata.normalize("NFKC", str(r["sender_name"] or "")).strip())
        if not m:
            continue
        base_nm = _norm_compact(m.group(1))
        rep_nm = _norm_compact(m.group(2))
        if len(base_nm) < 2 or len(rep_nm) < 2:
            continue
        org_row = conn.execute(
            "SELECT org_entity_id FROM core_reports WHERE report_uid = ?",
            (int(r["sender_report_uid"]),),
        ).fetchone()
        if not org_row:
            continue
        base_name_counts[base_nm] += 1
        x_rep_senders.append({
            "s_uid": str(r["s_uid"]),
            "r_uid": str(r["r_uid"]),
            "s_eid": str(org_row["org_entity_id"]),
            "sender_name": str(r["sender_name"]),
            "receiver_name": str(r["receiver_name"]),
            "s_report_uid": int(r["sender_report_uid"]),
            "r_report_uid": int(r["receiver_report_uid"]),
            "s_amt": int(r["sender_amount"]),
            "base_nm": base_nm,
            "rep_nm": rep_nm,
        })

    # Pre-count all core_organizations sharing each base name
    org_base_counts: Counter[str] = Counter()
    for o in conn.execute("SELECT org_name FROM core_organizations").fetchall():
        nm = unicodedata.normalize("NFKC", str(o["org_name"] or "")).strip()
        m = _PAREN_REP_RE.match(nm)
        key = _norm_compact(m.group(1)) if m else _norm_compact(nm)
        if key:
            org_base_counts[key] += 1

    f07_updates: List[Tuple[Any, ...]] = []
    for item in x_rep_senders:
        rows = conn.execute(
            """
            SELECT id, donor_name_raw, cleaned_name, amount, date_str, entity_id
              FROM form_07_donations
             WHERE report_uid = ?
               AND row_kind = 'detail'
               AND donor_category = '政治団体'
               AND COALESCE(amount, 0) > 0
            """,
            (item["r_report_uid"],),
        ).fetchall()
        matched_rows = [
            dict(x)
            for x in rows
            if _norm_compact(x["cleaned_name"] or x["donor_name_raw"]) == item["base_nm"]
        ]
        if not matched_rows:
            continue
        if all(str(x["entity_id"] or "") == item["s_eid"] for x in matched_rows):
            continue
        tot_amt = sum(int(x["amount"] or 0) for x in matched_rows)
        is_unique_x = org_base_counts[item["base_nm"]] == 1
        s_dates = {
            parse_compact_reiwa_date(x["date_str"]) or str(x["date_str"] or "").strip()
            for x in conn.execute(
                "SELECT date_str FROM form_15_political_expenses WHERE report_uid = ? AND row_kind = 'detail' AND COALESCE(date_str, '') != ''",
                (item["s_report_uid"],),
            ).fetchall()
        }
        s_dates.discard("")
        r_dates = {
            parse_compact_reiwa_date(x["date_str"]) or str(x["date_str"] or "").strip()
            for x in matched_rows
            if x["date_str"]
        }
        r_dates.discard("")
        shared_dates = sorted(s_dates & r_dates)
        exact_match_ok = tot_amt == item["s_amt"] and (is_unique_x or len(shared_dates) >= 1)
        partial_dates_ok = 0 < tot_amt < item["s_amt"] and len(shared_dates) >= 2
        if not (exact_match_ok or partial_dates_ok):
            if tot_amt == item["s_amt"]:
                print(f"  [3 SKIP ambiguous] {item['sender_name']} -> {item['receiver_name']} ¥{tot_amt:,} rows={len(matched_rows)} shared_dates={shared_dates}")
            continue
        print(
            f"  [3 LINK] {item['sender_name']} ({item['s_eid']}) <- {item['receiver_name']} f07 "
            f"base='{item['base_nm']}' rows={len(matched_rows)} sum=¥{tot_amt:,} unique={is_unique_x} shared_dates={shared_dates}"
        )
        for mr in matched_rows:
            if str(mr["entity_id"] or "") != item["s_eid"]:
                f07_updates.append((item["s_eid"], item["sender_name"], int(mr["id"])))
                stats["pass3_f07_linked"] += 1
    _commit_updates(
        conn,
        "UPDATE form_07_donations SET entity_id = ?, cleaned_name = ? WHERE id = ?",
        f07_updates,
        dry_run,
    )


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 189 deterministic L2/L1 repairs ($0.00).")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=get_default_batch_db())
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"base_db={args.base_db} batch_db={args.batch_db} dry_run={args.dry_run}")
    base_conn = _open_rw(args.base_db)
    batch_conn = _open_rw(args.batch_db) if (args.batch_db and args.batch_db.exists() and not args.dry_run) else None
    try:
        if batch_conn is not None and not args.dry_run:
            sync_entity_sequences(base_conn, batch_conn)
            sync_entity_sequences(batch_conn, base_conn)
        stats: Counter[str] = Counter()
        run_pass1(base_conn, args.dry_run, stats)
        run_pass2(base_conn, args.dry_run, stats)
        run_pass3(base_conn, args.dry_run, stats)
        if not args.dry_run:
            sync_clusters_from_entities(base_conn)
            if batch_conn is not None:
                sync_entity_sequences(base_conn, batch_conn)
                sync_entity_sequences(batch_conn, base_conn)
            base_conn.commit()
        print("\n=== SUMMARY ===")
        for k in sorted(stats):
            print(f"  {k}: {stats[k]}")
        return 0
    finally:
        if batch_conn is not None:
            batch_conn.close()
        base_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
