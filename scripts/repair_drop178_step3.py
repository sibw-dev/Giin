# -*- coding: utf-8 -*-
"""Drop 178 (Step 3): zero-OCR, zero-API repairs on base.db.

Passes:
  1. Vertical-rule leading '1 <6-8 digits>' inflation repair across
     form_05_grant_income / form_07_donations / form_14_ordinary_expenses /
     form_15_political_expenses / form_16_grants_detail (amount >= 10,000,000),
     guarded by abs(cur_sum - summary) > 1000.
  2. Ordered-amount duplicate page dedup on form_05_grant_income and
     form_07_donations (detail_sum > summary + 50,000, len(p1) == len(p2) >= 5,
     p1_sum == p2_sum, >= 85% exact ordered amount match, and
     abs((detail_sum - p2_sum) - summary) <= max(1000, summary * 0.01)).
     Keeps the page with more distinct non-ditto names and marks the duplicate
     page's rows row_kind='page_subtotal' with DROP178_DUP_PAGE_ORDERED_AMT.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import os
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.base_db.inserters import repair_leading_1_spaced_digits_from_raw_text
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db

configure_utf8_stdio()

DITTO_RE = re.compile(r"^(?:同上|同左|〃|仝上|仝)$")

PASS1_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    # (table, summary_table, summary_col, fallback_summary_col)
    ("form_05_grant_income", "form_02_summary", "grant_income_total", ""),
    ("form_07_donations", "form_02_summary", "donation_total", ""),
    ("form_14_ordinary_expenses", "form_13_expense_summary", "ordinary_expense_total", "form_02_summary.ordinary_expense_total"),
    ("form_15_political_expenses", "form_13_expense_summary", "political_expense_total", "form_02_summary.political_expense_total"),
    ("form_16_grants_detail", "form_13_expense_summary", "exp_grants", ""),
)

PASS2_SPECS: Tuple[Tuple[str, str, str], ...] = (
    # (table, name_col, summary_kind)
    ("form_05_grant_income", "grantor_name_raw", "grant"),
    ("form_07_donations", "donor_name_raw", "donation"),
)


def _append_flag_json(cflags: Optional[str], flag: str) -> str:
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


def _norm_name(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000・･'\"`´]+", "", unicodedata.normalize("NFKC", str(s or "")))


def _load_summary_totals(conn: sqlite3.Connection) -> Tuple[Dict[int, Dict[str, Optional[int]]], Dict[int, Dict[str, Optional[int]]]]:
    f02: Dict[int, Dict[str, Optional[int]]] = {}
    for r in conn.execute(
        """
        SELECT report_uid, grant_income_total, donation_individual, donation_corp,
               donation_political_org, donation_total, ordinary_expense_total, political_expense_total
          FROM form_02_summary
        """
    ).fetchall():
        uid = int(r[0])
        d_sub = sum(int(x) for x in (r[2], r[3], r[4]) if x is not None)
        d_tot = r[5] if r[5] is not None else (d_sub if any(x is not None for x in (r[2], r[3], r[4])) else None)
        f02[uid] = {
            "grant_income_total": int(r[1]) if r[1] is not None else None,
            "donation_total": int(d_tot) if d_tot is not None else None,
            "ordinary_expense_total": int(r[6]) if r[6] is not None else None,
            "political_expense_total": int(r[7]) if r[7] is not None else None,
        }

    f13: Dict[int, Dict[str, Optional[int]]] = {}
    for r in conn.execute(
        """
        SELECT report_uid, ordinary_expense_total, political_expense_total, exp_grants
          FROM form_13_expense_summary
        """
    ).fetchall():
        f13[int(r[0])] = {
            "ordinary_expense_total": int(r[1]) if r[1] is not None else None,
            "political_expense_total": int(r[2]) if r[2] is not None else None,
            "exp_grants": int(r[3]) if r[3] is not None else None,
        }
    return f02, f13


def _get_summary_value(
    uid: int,
    summary_table: str,
    summary_col: str,
    fallback: str,
    f02: Dict[int, Dict[str, Optional[int]]],
    f13: Dict[int, Dict[str, Optional[int]]],
) -> Optional[int]:
    primary_map = f02 if summary_table == "form_02_summary" else f13
    val = primary_map.get(uid, {}).get(summary_col)
    if val is not None:
        return val
    if fallback.startswith("form_02_summary."):
        return f02.get(uid, {}).get(fallback.split(".", 1)[1])
    return None


def run_pass1_leading_1_spaced_digits(
    conn: sqlite3.Connection,
    f02: Dict[int, Dict[str, Optional[int]]],
    f13: Dict[int, Dict[str, Optional[int]]],
    dry_run: bool,
    commit_chunk: int = 50,
) -> Dict[str, Any]:
    stats: Dict[str, Any] = {"by_table": {}, "total_rows": 0, "total_delta": 0, "samples": []}
    for table, summary_table, summary_col, fallback in PASS1_SPECS:
        rows = conn.execute(
            f"""
            SELECT id, report_uid, page_no, amount, raw_text, confidence_flags
              FROM {table}
             WHERE row_kind = 'detail' AND amount >= 10000000 AND raw_text LIKE '%|%'
             ORDER BY report_uid, id
            """
        ).fetchall()

        candidates_by_uid: Dict[int, List[Tuple[int, int, int, int, Optional[str], str]]] = defaultdict(list)
        for rid, uid, pg, amt, rt, cflags in rows:
            new_amt = repair_leading_1_spaced_digits_from_raw_text(rt, int(amt))
            if new_amt is not None and int(new_amt) != int(amt):
                candidates_by_uid[int(uid)].append((int(rid), int(pg or 0), int(amt), int(new_amt), cflags, str(rt or "")))

        tbl_rows = 0
        tbl_delta = 0
        tbl_skipped_guard = 0
        pending_updates: List[Tuple[int, str, int]] = []
        reports_seen = 0

        for uid, items in sorted(candidates_by_uid.items()):
            cur_sum = int(
                conn.execute(
                    f"SELECT COALESCE(SUM(amount), 0) FROM {table} WHERE report_uid = ? AND row_kind = 'detail'",
                    (uid,),
                ).fetchone()[0]
                or 0
            )
            summary_val = _get_summary_value(uid, summary_table, summary_col, fallback, f02, f13)
            if summary_val is None or abs(cur_sum - summary_val) <= 1000:
                tbl_skipped_guard += len(items)
                continue

            # Ensure the repair reduces error vs summary rather than worsening it
            new_sum = cur_sum + sum(new_a - old_a for _rid, _pg, old_a, new_a, _cf, _rt in items)
            if abs(new_sum - summary_val) >= abs(cur_sum - summary_val):
                tbl_skipped_guard += len(items)
                continue

            for rid, pg, old_a, new_a, cflags, rt in items:
                flag = f"DROP178_VR_LEAD1:{old_a}->{new_a}"
                new_flags = _append_flag_json(cflags, flag)
                pending_updates.append((new_a, new_flags, rid))
                tbl_rows += 1
                tbl_delta += new_a - old_a
                if len(stats["samples"]) < 20:
                    stats["samples"].append(
                        {
                            "table": table,
                            "report_uid": uid,
                            "id": rid,
                            "page_no": pg,
                            "old_amount": old_a,
                            "new_amount": new_a,
                            "delta": new_a - old_a,
                            "raw_head": rt[:80],
                        }
                    )
            reports_seen += 1
            if not dry_run and reports_seen % commit_chunk == 0 and pending_updates:
                conn.executemany(
                    f"UPDATE {table} SET amount = ?, confidence_flags = ? WHERE id = ?",
                    pending_updates,
                )
                conn.commit()
                pending_updates.clear()

        if not dry_run and pending_updates:
            conn.executemany(
                f"UPDATE {table} SET amount = ?, confidence_flags = ? WHERE id = ?",
                pending_updates,
            )
            conn.commit()
            pending_updates.clear()

        stats["by_table"][table] = {
            "updated_rows": tbl_rows,
            "delta_yen": tbl_delta,
            "skipped_guard": tbl_skipped_guard,
        }
        stats["total_rows"] += tbl_rows
        stats["total_delta"] += tbl_delta

    return stats


def _distinct_non_ditto_names(rows: List[Tuple[int, int, Optional[str], int, Optional[str]]]) -> int:
    names = set()
    for _rid, _ri, name, _amt, _cf in rows:
        nn = _norm_name(name)
        if nn and not DITTO_RE.match(nn):
            names.add(nn)
    return len(names)


def _dup_page_summary_target(
    uid: int,
    summary_kind: str,
    f02: Dict[int, Dict[str, Optional[int]]],
) -> Optional[int]:
    rec = f02.get(uid)
    if not rec:
        return None
    if summary_kind == "grant":
        return rec.get("grant_income_total")
    return rec.get("donation_total")


def run_pass2_ordered_dup_pages(
    conn: sqlite3.Connection,
    f02: Dict[int, Dict[str, Optional[int]]],
    dry_run: bool,
    commit_chunk: int = 50,
) -> Dict[str, Any]:
    stats: Dict[str, Any] = {"by_table": {}, "total_pages": 0, "total_rows": 0, "total_removed_yen": 0, "details": []}

    for table, name_col, summary_kind in PASS2_SPECS:
        # Only inspect reports that have >= 2 distinct pages of detail rows
        cand_uids = [
            int(r[0])
            for r in conn.execute(
                f"""
                SELECT report_uid
                  FROM {table}
                 WHERE row_kind = 'detail' AND amount IS NOT NULL AND amount > 0
                 GROUP BY report_uid
                HAVING COUNT(DISTINCT page_no) >= 2
                 ORDER BY report_uid
                """
            ).fetchall()
        ]

        tbl_pages = 0
        tbl_rows = 0
        tbl_removed = 0
        pending_updates: List[Tuple[str, int]] = []
        reports_seen = 0

        for uid in cand_uids:
            summary_val = _dup_page_summary_target(uid, summary_kind, f02)
            if summary_val is None or summary_val <= 0:
                continue

            rows = conn.execute(
                f"""
                SELECT id, page_no, row_index, {name_col}, amount, date_iso, confidence_flags
                  FROM {table}
                 WHERE report_uid = ? AND row_kind = 'detail'
                 ORDER BY page_no, row_index, id
                """,
                (uid,),
            ).fetchall()

            detail_sum = sum(int(r[4] or 0) for r in rows)
            if detail_sum <= summary_val + 50_000:
                continue

            by_page: Dict[int, List[Tuple[int, int, Optional[str], int, Optional[str], Optional[str]]]] = defaultdict(list)
            for rid, pg, ri, nm, amt, dt, cf in rows:
                by_page[int(pg or 0)].append((int(rid), int(ri or 0), nm, int(amt or 0), dt, cf))

            pages = sorted(by_page.keys())
            tol = max(1000, int(summary_val * 0.01))
            dropped_pages = set()
            running_sum = detail_sum

            for i in range(len(pages)):
                p1 = pages[i]
                if p1 in dropped_pages:
                    continue
                r1 = by_page[p1]
                if len(r1) < 5:
                    continue
                # Guard against uniform ¥1,000/¥10,000 monthly donation sheets
                if len({x[3] for x in r1}) < 3:
                    continue
                s1 = sum(x[3] for x in r1)
                if s1 <= 0:
                    continue
                for j in range(i + 1, len(pages)):
                    p2 = pages[j]
                    if p2 in dropped_pages:
                        continue
                    r2 = by_page[p2]
                    if len(r2) != len(r1):
                        continue
                    s2 = sum(x[3] for x in r2)
                    if s2 != s1:
                        continue
                    matches = sum(1 for a, b in zip(r1, r2) if a[3] == b[3])
                    ratio = matches / len(r1)
                    if ratio < 0.85:
                        continue
                    date_pairs = sum(1 for a, b in zip(r1, r2) if a[4] and b[4])
                    date_matches = sum(1 for a, b in zip(r1, r2) if a[4] and b[4] and a[4] == b[4])
                    date_ratio = (date_matches / date_pairs) if date_pairs > 0 else 0.0
                    if date_pairs >= 3 and date_ratio < 0.70:
                        continue
                    if abs((running_sum - s2) - summary_val) > tol:
                        continue
                    if abs((running_sum - s2) - summary_val) >= abs(running_sum - summary_val):
                        continue

                    # Keep the page with more distinct non-ditto names; tie-break keep earlier page
                    d1 = _distinct_non_ditto_names([(x[0], x[1], x[2], x[3], x[5]) for x in r1])
                    d2 = _distinct_non_ditto_names([(x[0], x[1], x[2], x[3], x[5]) for x in r2])
                    keep_p, drop_p, drop_rows, keep_d, drop_d = (
                        (p2, p1, r1, d2, d1) if d2 > d1 else (p1, p2, r2, d1, d2)
                    )
                    dropped_pages.add(drop_p)
                    running_sum -= s2
                    tbl_pages += 1
                    tbl_rows += len(drop_rows)
                    tbl_removed += s2
                    for rid, _ri, _nm, _amt, _dt, cf in drop_rows:
                        pending_updates.append((_append_flag_json(cf, "DROP178_DUP_PAGE_ORDERED_AMT"), rid))
                    stats["details"].append(
                        {
                            "table": table,
                            "report_uid": uid,
                            "kept_page": keep_p,
                            "dropped_page": drop_p,
                            "row_count": len(drop_rows),
                            "page_sum": s2,
                            "amt_match_ratio": round(ratio, 3),
                            "date_match_ratio": round(date_ratio, 3),
                            "kept_distinct_names": keep_d,
                            "dropped_distinct_names": drop_d,
                            "summary_val": summary_val,
                            "detail_sum_before": detail_sum,
                            "detail_sum_after": running_sum,
                        }
                    )
                    if drop_p == p1:
                        break

            if dropped_pages:
                reports_seen += 1
                if not dry_run and reports_seen % commit_chunk == 0 and pending_updates:
                    conn.executemany(
                        f"UPDATE {table} SET row_kind = 'page_subtotal', confidence_flags = ? WHERE id = ?",
                        pending_updates,
                    )
                    conn.commit()
                    pending_updates.clear()

        if not dry_run and pending_updates:
            conn.executemany(
                f"UPDATE {table} SET row_kind = 'page_subtotal', confidence_flags = ? WHERE id = ?",
                pending_updates,
            )
            conn.commit()
            pending_updates.clear()

        stats["by_table"][table] = {
            "dropped_pages": tbl_pages,
            "reclassified_rows": tbl_rows,
            "removed_yen": tbl_removed,
        }
        stats["total_pages"] += tbl_pages
        stats["total_rows"] += tbl_rows
        stats["total_removed_yen"] += tbl_removed

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Drop 178 Step 3 zero-OCR base.db repairs")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--commit-chunk", type=int, default=50)
    args = parser.parse_args()

    t0 = time.perf_counter()
    if args.dry_run:
        conn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    else:
        conn = sqlite3.connect(args.base_db, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")

    try:
        f02, f13 = _load_summary_totals(conn)
        p1 = run_pass1_leading_1_spaced_digits(conn, f02, f13, dry_run=args.dry_run, commit_chunk=args.commit_chunk)
        p2 = run_pass2_ordered_dup_pages(conn, f02, dry_run=args.dry_run, commit_chunk=args.commit_chunk)
    finally:
        conn.close()

    elapsed = time.perf_counter() - t0
    out = {
        "mode": "dry-run" if args.dry_run else "live",
        "elapsed_s": round(elapsed, 2),
        "pass1_leading_1_spaced_digits": p1,
        "pass2_ordered_dup_pages": p2,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
