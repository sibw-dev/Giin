# -*- coding: utf-8 -*-
"""Deterministic L2 sanitizer for Drop 104 L0-inserted rows (zero re-OCR).

Removes corrupted rows inserted during Drop 104 L0 re-OCR (``extracted_at >= since``):
  - Split Reiwa-7 date digits concatenated into amounts (e.g. ``5,000,000,715``)
  - Impossible amounts (>= 100M yen or > report's ``total_expense``)
  - PARSeq repeated-ASCII hallucinations (e.g. ``CORE CORE``, ``and and and``)
  - Audit report boilerplate / form template header leaks / single-char tokens
  - ``form_1015`` rows without positive amounts and ``form_1016`` rows with < 2 JP chars

Commits in 50-report chunks (WAL, timeout=30.0).
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from typing import Dict, List, Optional, Sequence, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.io_utils import configure_utf8_stdio  # noqa: E402
from pipeline.paths import get_default_base_db  # noqa: E402

configure_utf8_stdio()

_JP_CHAR_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_ASCII_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_PURE_INDEX_OR_SYM_RE = re.compile(r"^[\s\u3000\d\-\(\)（）\[\]\|｜/／\.。,、・○◯●◎×※〒#]+$")
_BOILERPLATE_TOKENS: Tuple[str, ...] = (
    "監査の結果",
    "政治資金監査",
    "業務制限",
    "監査報告",
    "監査対象",
    "登録政治資金監査人",
    "(その14)",
    "(その15)",
    "(その16)",
    "その14",
    "その15",
    "その16",
    "支出の目的",
    "行番号",
    "領収書等を徴し難かった",
    "振込明細書に係る支出目的書",
    "政治団体の名称",
    "会計責任者の氏名",
    "(3)備",
    "(2)光",
    "(4)(5)",
    "(本年の収入額)",
    "本年の収入額",
    "その他の支出合計",
    "(1)人件費",
    "(1)組織活動費",
    "(2)選",
    "(3)機関紙誌",
    "(4)調",
    "(5)寄",
    "(6)その他",
    "(6)そ",
    "政治活動計費",
    "政小治活動計費",
)
_EXACT_NOISE_SET = frozenset({"以上", "なし", "無し", "小計", "合計", "計", "○", "◯", "●", "×", "※"})
_SPLIT_R7_DATE_RE = re.compile(r"\|\s*7\s*(?:1|/)\s*\d{1,2}|\|\s*7\s*\|\s*\d{1,2}\s*\|\s*\d{1,2}")


def is_ocr_noise_text(text: Optional[str]) -> bool:
    """Return True when text is empty, pure index/symbols, PARSeq ASCII repetition, or boilerplate."""
    if text is None:
        return True
    s = unicodedata.normalize("NFKC", str(text)).strip()
    if not s:
        return True
    comp = re.sub(r"[\s\u3000\|｜]+", "", s)
    if not comp or len(comp) <= 1:
        return True
    if comp in _EXACT_NOISE_SET:
        return True
    if _PURE_INDEX_OR_SYM_RE.fullmatch(s):
        return True
    if any(tok in comp for tok in _BOILERPLATE_TOKENS):
        return True

    # PARSeq ASCII hallucination: repeated ASCII word >= 2 times, or >= 3 ASCII words with 0 JP chars
    ascii_words = [w.lower() for w in _ASCII_WORD_RE.findall(s)]
    if ascii_words:
        counts = Counter(ascii_words)
        if any(cnt >= 2 and len(w) >= 2 for w, cnt in counts.items()):
            # Allow rare legitimate acronyms only if plenty of JP text exists
            if len(_JP_CHAR_RE.findall(s)) < 4:
                return True
        if len(ascii_words) >= 3 and not _JP_CHAR_RE.search(s):
            return True
    return False


def is_date_concat_amount(amount: Optional[int], raw_text: Optional[str]) -> bool:
    """Return True when amount appears contaminated by concatenated Reiwa-7 date digits."""
    if amount is None or int(amount) < 10_000_000:
        return False
    rt = unicodedata.normalize("NFKC", str(raw_text or ""))
    if _SPLIT_R7_DATE_RE.search(rt):
        return True
    s_amt = str(int(amount))
    if re.search(r"7(?:0[1-9]|1[0-2]|\d{2})$", s_amt) and (
        re.search(r"\|\s*000\s*\|", rt)
        or re.search(r"(?:R|P|今|令)\s*7\s*[./]", rt)
        or "0 0 0" in rt
    ):
        return True
    if "8月" in rt and re.search(r"8\d{2}$", s_amt):
        return True
    if "十億" in rt and ("百万" in rt or "Ex" in rt):
        return True
    return False


def sanitize_drop104_l0_rows(
    conn: sqlite3.Connection,
    *,
    since: str = "2026-12-20T23:54:00Z",
    execute: bool = False,
    chunk_size: int = 50,
) -> Dict[str, Dict[str, int]]:
    """Scan and optionally delete corrupted L0 rows with ``extracted_at >= since``."""
    old_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    results: Dict[str, Dict[str, int]] = {}

    try:
        # Load report total_expense caps (core_reports fallback to form_02_summary / form_13)
        rep_cap: Dict[int, int] = {}
        try:
            for r in conn.execute("SELECT report_uid, COALESCE(total_expense, 0) AS te FROM core_reports").fetchall():
                rep_cap[int(r["report_uid"])] = int(r["te"] or 0)
        except sqlite3.OperationalError:
            pass
        for r in conn.execute("SELECT report_uid, COALESCE(total_expense, 0) AS te FROM form_02_summary").fetchall():
            uid = int(r["report_uid"])
            if rep_cap.get(uid, 0) <= 0:
                rep_cap[uid] = int(r["te"] or 0)

        # Standard expense detail tables (14, 15, 16)
        specs: Sequence[Tuple[str, str, str]] = (
            ("form_14_ordinary_expenses", "purpose_raw", "payee_name_raw"),
            ("form_15_political_expenses", "purpose_raw", "payee_name_raw"),
            ("form_16_grants_detail", "expense_item_raw", "recipient_name_raw"),
        )
        for tbl, item_col, name_col in specs:
            rows = conn.execute(
                f"""
                SELECT id, report_uid, {item_col} AS item_v, {name_col} AS name_v, amount, raw_text
                  FROM {tbl}
                 WHERE extracted_at >= ?
                 ORDER BY report_uid, id
                """,
                (since,),
            ).fetchall()
            del_by_uid: Dict[int, List[int]] = {}
            kept_sum = 0
            kept_max = 0
            kept_cnt = 0
            del_cnt = 0
            reasons: Counter = Counter()

            for r in rows:
                uid = int(r["report_uid"])
                amt = int(r["amount"]) if r["amount"] is not None else None
                item_v = r["item_v"]
                name_v = r["name_v"]
                raw_t = r["raw_text"]
                cap = rep_cap.get(uid, 0)

                reason: Optional[str] = None
                if amt is None or amt <= 0:
                    reason = "null_or_nonpos_amt"
                elif (cap > 0 and amt > cap) or amt >= 100_000_000:
                    reason = "impossible_or_gt100m"
                elif is_date_concat_amount(amt, raw_t):
                    reason = "date_concat_amt"
                elif tbl == "form_16_grants_detail" and amt >= 10_000_000 and not str(name_v or "").strip():
                    reason = "f16_high_no_recipient"
                elif is_ocr_noise_text(raw_t) or (
                    is_ocr_noise_text(item_v) and (not str(name_v or "").strip() or is_ocr_noise_text(name_v))
                ):
                    reason = "ocr_noise_text"

                if reason:
                    del_by_uid.setdefault(uid, []).append(int(r["id"]))
                    reasons[reason] += 1
                    del_cnt += 1
                else:
                    kept_cnt += 1
                    kept_sum += int(amt or 0)
                    if amt and amt > kept_max:
                        kept_max = amt

            if execute and del_by_uid:
                uids = sorted(del_by_uid.keys())
                for start in range(0, len(uids), max(1, chunk_size)):
                    batch_ids = [(rid,) for u in uids[start : start + max(1, chunk_size)] for rid in del_by_uid[u]]
                    conn.executemany(f"DELETE FROM {tbl} WHERE id = ?", batch_ids)
                    conn.commit()

            results[tbl] = {
                "scanned": len(rows),
                "deleted": del_cnt,
                "kept": kept_cnt,
                "kept_sum": kept_sum,
                "kept_max": kept_max,
                "reasons": dict(reasons),
            }

        # form_1015_no_receipt
        rows15 = conn.execute(
            "SELECT id, report_uid, item_category, summary_text, amount FROM form_1015_no_receipt WHERE extracted_at >= ? ORDER BY report_uid, id",
            (since,),
        ).fetchall()
        del15: Dict[int, List[int]] = {}
        k15 = 0
        d15 = 0
        s15 = 0
        m15 = 0
        rs15: Counter = Counter()
        for r in rows15:
            amt = int(r["amount"]) if r["amount"] is not None else None
            if amt is None or amt <= 0 or amt >= 100_000_000:
                del15.setdefault(int(r["report_uid"]), []).append(int(r["id"]))
                rs15["invalid_amt"] += 1
                d15 += 1
            elif is_ocr_noise_text(r["item_category"]):
                del15.setdefault(int(r["report_uid"]), []).append(int(r["id"]))
                rs15["ocr_noise_text"] += 1
                d15 += 1
            else:
                k15 += 1
                s15 += amt
                m15 = max(m15, amt)
        if execute and del15:
            uids = sorted(del15.keys())
            for start in range(0, len(uids), max(1, chunk_size)):
                batch_ids = [(rid,) for u in uids[start : start + max(1, chunk_size)] for rid in del15[u]]
                conn.executemany("DELETE FROM form_1015_no_receipt WHERE id = ?", batch_ids)
                conn.commit()
        results["form_1015_no_receipt"] = {
            "scanned": len(rows15),
            "deleted": d15,
            "kept": k15,
            "kept_sum": s15,
            "kept_max": m15,
            "reasons": dict(rs15),
        }

        # form_1016_transfer_purpose
        rows16 = conn.execute(
            "SELECT id, report_uid, item_category, summary_text, remarks FROM form_1016_transfer_purpose WHERE extracted_at >= ? ORDER BY report_uid, id",
            (since,),
        ).fetchall()
        del16: Dict[int, List[int]] = {}
        k16 = 0
        d16 = 0
        rs16: Counter = Counter()
        for r in rows16:
            comb = " ".join(str(x or "") for x in (r["item_category"], r["summary_text"], r["remarks"])).strip()
            jp_cnt = len(_JP_CHAR_RE.findall(comb))
            if is_ocr_noise_text(comb) or jp_cnt < 2:
                del16.setdefault(int(r["report_uid"]), []).append(int(r["id"]))
                rs16["ocr_noise_or_no_jp"] += 1
                d16 += 1
            else:
                k16 += 1
        if execute and del16:
            uids = sorted(del16.keys())
            for start in range(0, len(uids), max(1, chunk_size)):
                batch_ids = [(rid,) for u in uids[start : start + max(1, chunk_size)] for rid in del16[u]]
                conn.executemany("DELETE FROM form_1016_transfer_purpose WHERE id = ?", batch_ids)
                conn.commit()
        results["form_1016_transfer_purpose"] = {
            "scanned": len(rows16),
            "deleted": d16,
            "kept": k16,
            "kept_sum": 0,
            "kept_max": 0,
            "reasons": dict(rs16),
        }
    finally:
        conn.row_factory = old_rf
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Sanitize Drop 104 L0-inserted corrupted rows")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--since", default="2026-12-20T23:54:00Z")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--chunk-size", type=int, default=50)
    args = parser.parse_args()

    do_execute = bool(args.execute) and not bool(args.dry_run)
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    try:
        if do_execute:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
        res = sanitize_drop104_l0_rows(conn, since=args.since, execute=do_execute, chunk_size=args.chunk_size)
        mode = "EXECUTE" if do_execute else "DRY-RUN"
        for tbl, st in res.items():
            print(f"[SANITIZE:{mode}] {tbl}: {st}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
