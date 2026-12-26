# -*- coding: utf-8 -*-
"""Drop 182 Step 1: Deterministic L2 repairs for detail-page subtotal mismatches (OCR-zero, $0).

Applies ONLY provable, raw_text-grounded repairs across forms 5, 7, 14, 15, 16:
  P1. page_subtotal trailing glued footnote/noise digits (e.g. 116060000155 -> 116060000)
  P2. page_subtotal leading glued unit/vertical-rule prefix (e.g. 10|500|000 -> 500000)
  P3. Footnote-only 'その他の支ニ | 2 | の支出と合計の欄は...' misclassified as page_subtotal -> other_aggregate (NULL)
  P4. True fused footer where the first valid amount in footnote-stripped head == SUM(detail)
  P5. Exact SUM(detail) verbatim inside footnote-stripped subtotal head (wrong fallback cell picked)
  P6. Drop 181 detail-row leakage ('このの計'/'この頁の小計'/'合計'/'その他の寄付') -> page_subtotal/other_aggregate
  P7. Period-as-thousands separator ('4,937.181' -> '4,937,181') ONLY when re-parsed amount reduces abs_diff
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.detail_page_auditor import audit_detail_page_subtotals
from pipeline.forms.amount_cells import join_split_amount_cells
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_public_db

configure_utf8_stdio()

TABLES: Dict[int, Tuple[str, str]] = {
    5: ("form_05_grant_income", "grantor_name_raw"),
    7: ("form_07_donations", "donor_name_raw"),
    14: ("form_14_ordinary_expenses", "payee_name_raw"),
    15: ("form_15_political_expenses", "payee_name_raw"),
    16: ("form_16_grants_detail", "recipient_name_raw"),
}

FOOTNOTE_CUT_RE = re.compile(
    r"(?:\(?注\s*\d*\)?|円以上の|の支出は|の支土|の支上|未満の支出|一括して|個別に記載|最後の頁|項目別区分|名寄せして|同一の?者|・?支部\s*[\(（]|への支[出土上])"
)
BORDER_NOISE_TAIL_RE = re.compile(r"^1\s*月?\s*[-ー―]+$")
DATE_OR_ADDR_STOP_RE = re.compile(r"(?:[RrHhSs令和平成]\s*\d|\b[567]\s+\d{1,3}\s+\d{1,2}\b|[都道府県市区町村])")


def _rejoin_subtotal_from_raw(raw_text: Optional[str]) -> Optional[int]:
    if not raw_text:
        return None
    sub_head = _strip_footnote(raw_text)
    sub_cells = [c.strip() for c in re.split(r"[\|｜]+", sub_head)[1:] if c.strip()]
    while sub_cells and BORDER_NOISE_TAIL_RE.fullmatch(sub_cells[-1]):
        sub_cells.pop()
    if not sub_cells:
        return None
    sub_cells = [re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", c) for c in sub_cells]
    if len(sub_cells) >= 3 and re.fullmatch(r"1,00", re.sub(r"\s+", "", sub_cells[0])):
        sub_cells = sub_cells[1:]
    return join_split_amount_cells(sub_cells, allow_zero=True)


def _recover_detail_amount_from_raw(raw_text: Optional[str]) -> Optional[int]:
    if not raw_text:
        return None
    rt = _strip_footnote(raw_text)
    m_cs = re.findall(r"\b\d{1,3}(?:,\s*\d{3})+\b", rt)
    if m_cs:
        v = int(re.sub(r"[,\s]", "", m_cs[0]))
        return v if v > 0 else None
    parts = [p.strip() for p in re.split(r"[\|｜]+", rt)]
    amt_cells: List[str] = []
    for p in parts[1:]:
        if DATE_OR_ADDR_STOP_RE.search(p):
            break
        if re.search(r"\d", p):
            amt_cells.append(re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", p))
        elif amt_cells:
            break
    if amt_cells:
        v = join_split_amount_cells(amt_cells, allow_zero=False)
        return v if v and v > 0 else None
    return None
TRUE_FUSED_HEAD_RE = re.compile(
    r"(?:こ\s*の\s*(?:頁|ページ)?\s*の?\s*(?:小\s*)?計|このの計|小計).{0,20}(?:そ\s*の?\s*他\s*の?\s*(?:支\s*出|寄\s*[附付]|出)|合\s*計)"
)
OTHER_SUB_MISCLASS_RE = re.compile(r"^\s*そ\s*の?\s*他\s*の?\s*(?:支|寄)")
SUBTOTAL_LEAK_RE = re.compile(
    r"^(?:こ\s*の\s*(?:頁|ページ)?\s*の?\s*(?:小\s*)?計|このの計|この.{0,2}の小?計|合計|総計|累計|頁の小計|この頁の計)$"
)
OTHER_KIFU_RE = re.compile(r"そ\s*の?\s*他\s*の?\s*寄\s*[附付]")
OTHER_ANY_LEAK_RE = re.compile(
    r"^(?:そ\s*の?\s*他\s*の?\s*(?:支\s*[出土上]?|寄\s*[附付]|収\s*入)|そ\s*他\s*(?:支\s*出|出|寄\s*[附付]))"
)
HEADER_LEAK_RE = re.compile(
    r"^\s*[\(（]?\s*[123456]\s*[\)）]?\s*(?:政治活動費|経常経費|寄附|交付金|事業費|組織活動費).*?(?:の\s*(?:内訳|P)?|事業費|事業事)"
)
SUB_LEAK2_RE = re.compile(
    r"^(?:こ\s*の\s*へ\s*\|?\s*ー?\s*ジ\s*の\s*計|こ\s*の\s*(?:頁|ページ|貝)?\s*の?\s*(?:[小ハ八][計言記叶]?|[計言記叶])|合\s*計|総\s*計)"
)
ADDR_PREF_MUNI_RE = re.compile(r"[都道府県市区町村]")
PERIOD_THOUSANDS_RE = re.compile(r"\b(\d{1,3}(?:[,\.]\d{3})+)\b")


def _append_flag(cflags: Optional[str], flag: str) -> str:
    arr: List[str] = []
    if cflags:
        try:
            parsed = json.loads(cflags)
            arr = parsed if isinstance(parsed, list) else [str(parsed)]
        except Exception:
            arr = [str(cflags)]
    if flag not in arr:
        arr.append(flag)
    return json.dumps(arr, ensure_ascii=False)


def _strip_footnote(raw_text: Optional[str]) -> str:
    return FOOTNOTE_CUT_RE.split(unicodedata.normalize("NFKC", str(raw_text or "")))[0]


def _extract_period_normalized_amount(raw_text: Optional[str], cur_amt: Optional[int]) -> Optional[int]:
    """Return period-normalized thousands integer if unambiguously present and distinct from cur_amt.

    Strict guard: requires genuine thousands separator form (e.g. '4,937.181' or '15.000' NOT preceded/followed
    by another dot/digit, so Reiwa dates like 'R7.10.1' or '7.1.20' and phone numbers are never matched).
    """
    if not raw_text:
        return None
    norm = unicodedata.normalize("NFKC", str(raw_text))
    if "." not in norm:
        return None
    head = _strip_footnote(norm)
    cands: List[int] = []
    for m in re.finditer(r"(?<![\d\.\-RrHhSs])(\d{1,3}(?:,\d{3})*\.\d{3}(?:,\d{3})*)(?![\d\.])", head):
        tok = m.group(1)
        val_s = re.sub(r"[,\.]", "", tok)
        if val_s.isdigit():
            v = int(val_s)
            if v >= 1000 and v != (cur_amt if cur_amt is not None else -1):
                cands.append(v)
    if len(cands) == 1:
        return cands[0]
    return None


def classify_and_plan_page_repair(
    form_no: int,
    dsum: int,
    sub_amt: int,
    sub_row: Tuple[Any, ...],
    det_rows: List[Tuple[Any, ...]],
) -> Optional[Dict[str, Any]]:
    """Deterministically plan a single-page L2 repair, or return None if ambiguous/not provable.

    sub_row/det_rows tuple shape: (id, row_kind, name_raw, amount, raw_text, confidence_flags)
    """
    sub_id, _rk, _nm, _amt, sub_rt, sub_cf = sub_row
    sub_rt_norm = unicodedata.normalize("NFKC", str(sub_rt or ""))
    sub_head = _strip_footnote(sub_rt_norm)
    old_abs = abs(dsum - sub_amt)
    sub_s = str(sub_amt)
    dsum_s = str(dsum)

    # P1: Trailing glued footnote/noise digits on page_subtotal (e.g. 116060000155 -> 116060000)
    # Guard: require dsum >= 1000 so real subtotals like 300,000 / 134,420 are never stripped to 300 / 134
    if dsum >= 1000 and sub_s.startswith(dsum_s) and len(sub_s) > len(dsum_s):
        sfx = sub_s[len(dsum_s):]
        # Confirm suffix digits actually appear at the tail of subtotal raw_text (or short <= 4-digit note code)
        if len(sfx) <= 6 and (sfx in re.sub(r"[\s,]", "", sub_rt_norm) or len(sfx) <= 3):
            return {
                "rule": "P1_SUB_TRAIL_STRIP",
                "updates": [("amount", sub_id, dsum, _append_flag(sub_cf, f"DROP182_SUB_TRAIL_STRIP:{sub_amt}->{dsum}"))],
            }

    # P2: Leading glued unit/vertical-rule prefix on page_subtotal (e.g. 10500000 -> 500000)
    if dsum >= 100 and sub_s.endswith(dsum_s) and len(sub_s) > len(dsum_s):
        pfx = sub_s[:-len(dsum_s)]
        if pfx in ("1", "10", "11", "100", "101", "110", "111", "1000") or (len(pfx) <= 4 and pfx in re.sub(r"[\s,]", "", sub_head)):
            return {
                "rule": "P2_SUB_LEAD_STRIP",
                "updates": [("amount", sub_id, dsum, _append_flag(sub_cf, f"DROP182_SUB_LEAD_STRIP:{sub_amt}->{dsum}"))],
            }

    # P3: Footnote-only 'その他の支ニ | 2 | の支出と合計の欄は...' misclassified as page_subtotal
    if OTHER_SUB_MISCLASS_RE.match(sub_rt_norm) and sub_amt <= 1000:
        return {
            "rule": "P3_OTHER_NOTE_RECLASS",
            "updates": [("row_kind_null", sub_id, "other_aggregate", _append_flag(sub_cf, "DROP182_OTHER_NOTE_RECLASS"))],
        }

    # P4: True fused footer where first valid number in footnote-stripped head == dsum
    if TRUE_FUSED_HEAD_RE.search(sub_head) and dsum >= 1000:
        norm_hd = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", sub_head)
        nums = [int(re.sub(r"[^\d]", "", mm.group(0))) for mm in re.finditer(r"\d{1,3}(?:,\s*\d{3})+|\d{3,}", norm_hd)]
        if nums and nums[0] == dsum:
            return {
                "rule": "P4_FUSED_HEAD_MATCH",
                "updates": [("amount", sub_id, dsum, _append_flag(sub_cf, f"DROP182_FUSED_HEAD_MATCH:{sub_amt}->{dsum}"))],
            }

    # P5: Exact dsum as a WHOLE pipe-cell token inside footnote-stripped subtotal head (no substring matches!)
    if dsum >= 1000:
        head_cells = [re.sub(r"[\s,\.]", "", c) for c in re.split(r"[\|｜]+", sub_head)]
        if any(c == dsum_s for c in head_cells):
            return {
                "rule": "P5_SUB_VERBATIM_MATCH",
                "updates": [("amount", sub_id, dsum, _append_flag(sub_cf, f"DROP182_SUB_VERBATIM_MATCH:{sub_amt}->{dsum}"))],
            }

    # P6: Drop 181 detail-row leakage ('このの計'/'この頁の小計'/'合計'/'その他の寄付')
    leak_updates: List[Tuple[str, int, Any, str]] = []
    removed_sum = 0
    for rid, _drk, dnm, damt, drt, dcf in det_rows:
        dn_norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(dnm or "")))
        dr_norm = unicodedata.normalize("NFKC", str(drt or ""))
        if form_no in (7, 14, 15) and (OTHER_KIFU_RE.search(dr_norm) or OTHER_KIFU_RE.search(dn_norm)):
            leak_updates.append(("row_kind", rid, "other_aggregate", _append_flag(dcf, "DROP182_OTHER_KIFU_RECLASS")))
            removed_sum += int(damt or 0)
        elif SUBTOTAL_LEAK_RE.match(dn_norm):
            leak_updates.append(("row_kind", rid, "page_subtotal", _append_flag(dcf, "DROP182_SUBTOTAL_LEAK_RECLASS")))
            removed_sum += int(damt or 0)
    if leak_updates:
        new_abs = abs((dsum - removed_sum) - sub_amt)
        if new_abs < old_abs:
            return {"rule": "P6_DETAIL_LEAK_RECLASS", "updates": leak_updates}

    # P7: Period-as-thousands normalization ('4,937.181' -> 4,937,181) ONLY when abs_diff strictly decreases
    sub_p7 = _extract_period_normalized_amount(sub_rt, sub_amt)
    if sub_p7 is not None and abs(dsum - sub_p7) < old_abs:
        return {
            "rule": "P7_PERIOD_THOUSANDS_SUB",
            "updates": [("amount", sub_id, sub_p7, _append_flag(sub_cf, f"DROP182_P7_SUB:{sub_amt}->{sub_p7}"))],
        }
    p7_det_updates: List[Tuple[str, int, Any, str]] = []
    delta = 0
    for rid, _drk, _dnm, damt, drt, dcf in det_rows:
        cand = _extract_period_normalized_amount(drt, int(damt) if damt is not None else None)
        if cand is not None:
            old_v = int(damt or 0)
            if abs((dsum + delta + (cand - old_v)) - sub_amt) < abs((dsum + delta) - sub_amt):
                p7_det_updates.append(("amount", rid, cand, _append_flag(dcf, f"DROP182_P7_DET:{damt}->{cand}")))
                delta += cand - old_v
    if p7_det_updates and abs((dsum + delta) - sub_amt) < old_abs:
        return {"rule": "P7_PERIOD_THOUSANDS_DET", "updates": p7_det_updates}

    # P8: Exact-match recovery of NULL-amount detail rows (+ optional rejoined subtotal)
    null_dets = [r for r in det_rows if r[3] is None]
    sub_rejoin = _rejoin_subtotal_from_raw(sub_rt)
    if null_dets:
        rec_updates: List[Tuple[str, int, Any, str]] = []
        rec_sum = dsum
        for rid, _drk, _dnm, _damt, drt, dcf in null_dets:
            rv = _recover_detail_amount_from_raw(drt)
            if rv is not None and rv > 0:
                rec_updates.append(("amount", rid, rv, _append_flag(dcf, f"DROP182_P8_NULL_REC:{rv}")))
                rec_sum += rv
        if rec_updates:
            if rec_sum == sub_amt and sub_amt >= 100:
                return {"rule": "P8_NULL_DETAIL_EXACT", "updates": rec_updates}
            if sub_rejoin is not None and sub_rejoin >= 100 and rec_sum == sub_rejoin:
                updates = list(rec_updates)
                if sub_rejoin != sub_amt:
                    updates.append(("amount", sub_id, sub_rejoin, _append_flag(sub_cf, f"DROP182_P9_SUB_REJOIN:{sub_amt}->{sub_rejoin}")))
                return {"rule": "P8_NULL_DETAIL_EXACT", "updates": updates}

    # P9: Footnote/border-stripped subtotal cell rejoin exact-match to existing SUM(detail)
    if sub_rejoin is not None and sub_rejoin >= 100 and sub_rejoin != sub_amt and sub_rejoin == dsum:
        return {
            "rule": "P9_SUBTOTAL_REJOIN_EXACT",
            "updates": [("amount", sub_id, sub_rejoin, _append_flag(sub_cf, f"DROP182_P9_SUB_REJOIN:{sub_amt}->{sub_rejoin}"))],
        }

    # P10: Drop 183 'その他の支出' / 'その他の収入' / 'そ他出' leaked as detail row
    # (restricted to forms 7/14/15; form_05/16 CHECK constraint excludes 'other_aggregate')
    if form_no in (7, 14, 15):
        p10_updates: List[Tuple[str, int, Any, str]] = []
        p10_removed = 0
        for rid, _drk, dnm, damt, drt, dcf in det_rows:
            dr_norm = unicodedata.normalize("NFKC", str(drt or "")).strip()
            first_cell = re.sub(r"\s+", "", dr_norm.split("|")[0])
            if OTHER_ANY_LEAK_RE.match(dr_norm) or OTHER_ANY_LEAK_RE.match(first_cell):
                p10_updates.append(("row_kind", rid, "other_aggregate", _append_flag(dcf, "DROP183_P10_OTHER_ANY_RECLASS")))
                p10_removed += int(damt or 0)
        if p10_updates and abs((dsum - p10_removed) - sub_amt) < old_abs:
            return {"rule": "P10_OTHER_ANY_LEAK", "updates": p10_updates}

    # P11: Drop 183 form header lines or 'このへ | ージの計' / 'この頁のハ' leaked as detail row
    p11_updates: List[Tuple[str, int, Any, str]] = []
    p11_removed = 0
    for rid, _drk, _dnm, damt, drt, dcf in det_rows:
        dr_norm = unicodedata.normalize("NFKC", str(drt or "")).strip()
        first_cell = re.sub(r"\s+", "", dr_norm.split("|")[0])
        if HEADER_LEAK_RE.match(dr_norm) and not ADDR_PREF_MUNI_RE.search(dr_norm):
            p11_updates.append(("amount_null", rid, None, _append_flag(dcf, "DROP183_P11_HEADER_LEAK_NULL")))
            p11_removed += int(damt or 0)
        elif SUB_LEAK2_RE.match(dr_norm) or SUB_LEAK2_RE.match(first_cell):
            p11_updates.append(("row_kind", rid, "page_subtotal", _append_flag(dcf, "DROP183_P11_SUB_LEAK_RECLASS")))
            p11_removed += int(damt or 0)
    if p11_updates and abs((dsum - p11_removed) - sub_amt) < old_abs:
        return {"rule": "P11_HEADER_OR_SUB_LEAK", "updates": p11_updates}

    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Drop 182 Step 1 deterministic L2 subtotal repairs.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--commit-chunk", type=int, default=50)
    args = parser.parse_args()

    t0 = time.perf_counter()
    if args.dry_run:
        bconn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    else:
        bconn = sqlite3.connect(args.base_db, timeout=30.0)
        bconn.execute("PRAGMA journal_mode=WAL")
        bconn.execute("PRAGMA busy_timeout=30000")
    pconn = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0) if Path(args.public_db).is_file() else None

    try:
        before = audit_detail_page_subtotals(bconn, public_conn=pconn, min_diff=1)
        mismatches = before.pop("mismatches")
        by_rule: Counter = Counter()
        by_form_rule: Counter = Counter()
        samples: Dict[str, List[Dict[str, Any]]] = {}
        pages_repaired = 0
        rows_updated = 0
        reports_seen = set()

        for m in mismatches:
            fn = int(m["form_no"])
            tbl, ncol = TABLES[fn]
            uid = int(m["report_uid"])
            fid = int(m["file_id"])
            pg = int(m["page_no"])
            dsum = int(m["detail_sum"])
            sub_amt = int(m["subtotal_amount"])

            rows = bconn.execute(
                f"SELECT id, row_kind, {ncol}, amount, raw_text, confidence_flags FROM {tbl} "
                f"WHERE report_uid=? AND file_id=? AND page_no=? ORDER BY row_index, id",
                (uid, fid, pg),
            ).fetchall()
            sub_rows = [r for r in rows if r[1] == "page_subtotal"]
            if len(sub_rows) != 1:
                continue
            det_rows = [r for r in rows if r[1] == "detail"]
            plan = classify_and_plan_page_repair(fn, dsum, sub_amt, sub_rows[0], det_rows)
            if plan is None:
                continue

            rule = plan["rule"]
            by_rule[rule] += 1
            by_form_rule[f"f{fn:02d}:{rule}"] += 1
            pages_repaired += 1
            s_list = samples.setdefault(rule, [])
            if len(s_list) < 5:
                s_list.append({"form_no": fn, "uid": uid, "page_no": pg, "dsum": dsum, "sub": sub_amt, "updates": len(plan["updates"])})

            if not args.dry_run:
                for kind, rid, val, new_cf in plan["updates"]:
                    if kind == "amount":
                        bconn.execute(f"UPDATE {tbl} SET amount = ?, confidence_flags = ? WHERE id = ?", (val, new_cf, rid))
                    elif kind == "row_kind":
                        bconn.execute(f"UPDATE {tbl} SET row_kind = ?, confidence_flags = ? WHERE id = ?", (val, new_cf, rid))
                    elif kind == "row_kind_null":
                        bconn.execute(f"UPDATE {tbl} SET row_kind = ?, amount = NULL, confidence_flags = ? WHERE id = ?", (val, new_cf, rid))
                    elif kind == "amount_null":
                        bconn.execute(f"UPDATE {tbl} SET amount = NULL, confidence_flags = ? WHERE id = ?", (new_cf, rid))
                    rows_updated += 1
                reports_seen.add(uid)
                if len(reports_seen) % args.commit_chunk == 0:
                    bconn.commit()
            else:
                rows_updated += len(plan["updates"])

        if not args.dry_run:
            bconn.commit()
            after = audit_detail_page_subtotals(bconn, public_conn=pconn, min_diff=1)
            after.pop("mismatches")
        else:
            after = None
    finally:
        bconn.close()
        if pconn is not None:
            pconn.close()

    out = {
        "mode": "dry-run" if args.dry_run else "live",
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "pages_repaired": pages_repaired,
        "rows_updated": rows_updated,
        "by_rule": dict(by_rule.most_common()),
        "by_form_rule": dict(by_form_rule.most_common()),
        "samples": samples,
        "before": before,
        "after": after,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
