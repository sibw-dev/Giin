# -*- coding: utf-8 -*-
"""Drop 177 (Step 2 / Pillar 2): zero-OCR, zero-API cross-form invariant repairs.

Passes:
  1. form_13_expense_summary.exp_grants backfill from existing raw_text (NULL only; never modifies totals)
  2. Glued-date amount inflation repair across form_05/07/14/15/16 (amount >= 1,000,000)
  3. Misclassified summary/subtotal/carryover row reclassification (form_05, form_07)
  4. Summary-guarded duplicate identical page dedup (form_05, form_07)
  5. Cross-form summary-capped NULL-amount clean-box recovery (form_05/07/15/16)
  6. Zero-OCR batch.db -> base.db form_07 recovery sync for under-extracted political-org donations
  7. PNG-verified surgical fixes for u=9459 (公明党) and u=1784 (自由民主党日高支部)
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
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.base_db.inserters import (
    _parse_era_to_iso,
    _recover_legacy_detail_fields_from_raw,
    extract_form13_exp_grants_from_raw_text,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_dot_thousands_ymd_concat_from_raw_text,
    repair_glued_date_amount_from_raw_text,
    repair_leaked_reiwa_year_amount_from_raw_text,
    repair_middle_box_vertical_rule_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
)
from pipeline.base_db.metadata import _classify_row_kind
from pipeline.base_db.reconcile_donations import _normalize_form07_donor_category
from pipeline.cleansing.name import clean_name
from pipeline.core_etl import _extract_strict_clean_box_amount
from pipeline.io_utils import utc_now_iso
from pipeline.paths import get_default_base_db, get_default_batch_db

SUBTOTAL_LEAK_RE = re.compile(
    r"^(?:この(?:頁|ページ)の)?(?:小計|合計|総計|累計|前頁(?:から)?の?繰越|次頁(?:へ)?の?繰越|繰越額|計)$"
    r"|^(?:この(?:頁|ページ)の小計|前頁からの繰越|次頁への繰越|その他の寄附|その他の寄付)"
)
SUMMARY_LEAK_RAW_RE = re.compile(
    r"(?:経常経費|人件費|光熱水費|前年からの繰越|年への繰越|収入総額|支出総額|寄附.*金|\(5\)附金|^金額$)"
)
POL_ORG_KW_RE = re.compile(
    r"(?:党|支部|後援会|連盟|研究会|協議会|政治|基金|協会|連合会|委員会|国民政治|懇話会|クラブ|同志会|新政会)"
)

# Pass 7: PNG-verified ground truth (2026-12-26)
U9459_PNG_FIXES: Tuple[Tuple[int, int, int, str], ...] = (
    # (id, page_no, verified_amount, memo)
    (48734, 6, 5_000_000, "p6 東京都本部 2025/11/26 50020->5000000"),
    (48748, 7, 30_000, "p7 富山県本部 2025/02/14 30020->30000"),
    (48770, 9, 3_000_000, "p9 静岡県本部 2025/12/19 30020->3000000"),
    (48782, 10, 57_000_000, "p10 大阪府本部 2025/10/31 5700->57000000"),
    (48790, 10, 18_640_000, "p10 兵庫県本部 2025/12/25 186400000->18640000"),
    (48800, 11, 1_000_000, "p11 広島県本部 2025/06/30 10020->1000000"),
    (48812, 12, 6_210_000, "p12 高知県本部 2025/12/19 62100000->6210000"),
    (48819, 13, 24_000_000, "p13 福岡県本部 2025/12/25 2400->24000000"),
    (48828, 13, 2_000_000, "p13 沖縄県本部 2025/12/19 20020->2000000"),
)

U1784_ROW1_FIX = {
    "id": 32986,
    "grantor_name_raw": "自由民主党埼玉県支部連合会",
    "amount": 460_800,
    "date_str": "R7/4/18",
    "date_iso": "2025-04-18",
    "office_address_raw": "さいたま市浦和区高砂3-9-4",
}
U1784_ROW2_INSERT = {
    "report_uid": 1784,
    "page_no": 4,
    "row_index": 1,
    "grantor_name_raw": "自由民主党埼玉県支部連合会",
    "amount": 300_000,
    "date_str": "R7/5/13",
    "date_iso": "2025-05-13",
    "office_address_raw": "さいたま市浦和区高砂3-9-4",
}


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


def _norm_comp(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(s or "")))


def _commit_chunked(conn: sqlite3.Connection, dry_run: bool) -> None:
    if not dry_run:
        conn.commit()


def run_pass1_form13_exp_grants(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    rows = conn.execute(
        """
        SELECT report_uid, political_expense_total, raw_text
          FROM form_13_expense_summary
         WHERE exp_grants IS NULL
           AND COALESCE(political_expense_total, 0) > 0
           AND raw_text IS NOT NULL
           AND (raw_text LIKE '%寄%' OR raw_text LIKE '%附%')
        """
    ).fetchall()
    updates: List[Tuple[int, int]] = []
    samples: List[Tuple[int, int, int]] = []
    nz_count = 0
    zero_count = 0
    for uid, pol_tot, rt in rows:
        val = extract_form13_exp_grants_from_raw_text(rt, int(pol_tot))
        if val is None:
            continue
        updates.append((int(val), int(uid)))
        if val == 0:
            zero_count += 1
        else:
            nz_count += 1
            if len(samples) < 12 or uid in (9691, 9659, 9539, 9532, 9489, 9410, 13481):
                samples.append((int(uid), int(pol_tot), int(val)))
    if not dry_run and updates:
        for i in range(0, len(updates), 50):
            conn.executemany(
                "UPDATE form_13_expense_summary SET exp_grants = ? WHERE report_uid = ? AND exp_grants IS NULL",
                updates[i : i + 50],
            )
            conn.commit()
    return {
        "candidates": len(rows),
        "updated": len(updates),
        "nonzero": nz_count,
        "zero": zero_count,
        "samples": samples[:20],
    }


DITTO_NAMES = frozenset(("同", "〃", "″", "′", '"', "”", "“", "''", '""', "11", "II", "ll", "//"))


def run_pass2_glued_date(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    tables = [
        ("form_05_grant_income", "grantor_name_raw", "grant_income_total"),
        ("form_07_donations", "donor_name_raw", "donation_total"),
        ("form_14_ordinary_expenses", "payee_name_raw", "ordinary_expense_total"),
        ("form_15_political_expenses", "payee_name_raw", "political_expense_total"),
        ("form_16_grants_detail", "recipient_name_raw", "exp_grants"),
    ]
    sum2_map: Dict[int, Dict[str, int]] = {}
    for r in conn.execute(
        """
        SELECT report_uid, grant_income_total, donation_total,
               ordinary_expense_total, political_expense_total, exp_grants
          FROM form_02_summary
        """
    ).fetchall():
        sum2_map[int(r[0])] = {
            "grant_income_total": int(r[1] or 0),
            "donation_total": int(r[2] or 0),
            "ordinary_expense_total": int(r[3] or 0),
            "political_expense_total": int(r[4] or 0),
            "exp_grants": int(r[5] or 0),
        }

    out: Dict[str, Any] = {}
    for tbl, name_col, sum_col in tables:
        cur_sums = {
            int(r[0]): int(r[1] or 0)
            for r in conn.execute(
                f"SELECT report_uid, SUM(COALESCE(amount, 0)) FROM {tbl} WHERE row_kind='detail' GROUP BY report_uid"
            ).fetchall()
        }
        rows = conn.execute(
            f"""
            SELECT id, report_uid, amount, date_str, date_iso, {name_col}, raw_text, confidence_flags
              FROM {tbl}
             WHERE row_kind = 'detail'
               AND amount >= 1000000
               AND raw_text LIKE '%|%'
            """
        ).fetchall()
        updates_by_uid: Dict[int, List[Tuple[int, Optional[str], Optional[str], str, int]]] = defaultdict(list)
        delta_sum = 0
        skipped_exact_summary = 0
        samples: List[Tuple[int, int, str, int, int, Optional[str]]] = []
        for rid, uid, amt, dstr, diso, nm, rt, cflags in rows:
            u = int(uid)
            s_val = sum2_map.get(u, {}).get(sum_col, 0)
            # Never touch a report whose detail sum already matches its summary within ¥1,000
            if s_val > 0 and abs(cur_sums.get(u, 0) - s_val) <= 1_000:
                skipped_exact_summary += 1
                continue
            new_amt, rec_d = repair_glued_date_amount_from_raw_text(rt, int(amt), existing_date_str=dstr)
            if new_amt is not None and new_amt != int(amt):
                new_dstr = dstr or rec_d
                new_diso = diso or (_parse_era_to_iso(new_dstr) if new_dstr else None)
                new_cf = _append_flag_json(cflags, f"DROP177_GLUED_DATE_REPAIR:{int(amt)}->{int(new_amt)}")
                updates_by_uid[u].append((int(new_amt), new_dstr, new_diso, new_cf, int(rid)))
                delta_sum += int(new_amt) - int(amt)
                if len(samples) < 8:
                    samples.append((u, int(rid), str(nm or ""), int(amt), int(new_amt), new_dstr))
        total_rows = sum(len(v) for v in updates_by_uid.values())
        if not dry_run and updates_by_uid:
            uids = sorted(updates_by_uid.keys())
            for i in range(0, len(uids), 50):
                batch = []
                for u in uids[i : i + 50]:
                    batch.extend(updates_by_uid[u])
                conn.executemany(
                    f"UPDATE {tbl} SET amount = ?, date_str = ?, date_iso = ?, confidence_flags = ? WHERE id = ?",
                    batch,
                )
                conn.commit()
        out[tbl] = {
            "rows": total_rows,
            "reports": len(updates_by_uid),
            "delta": delta_sum,
            "skipped_exact_summary": skipped_exact_summary,
            "samples": samples,
        }
    return out


def run_pass3_subtotal_leaks(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for tbl, name_col, sum_col in (
        ("form_05_grant_income", "grantor_name_raw", "grant_income_total"),
        ("form_07_donations", "donor_name_raw", "donation_total"),
    ):
        rows = conn.execute(
            f"""
            SELECT f.id, f.report_uid, f.{name_col}, f.amount, f.date_str, f.confidence_flags,
                   COALESCE(s.{sum_col}, 0) AS summary_amt, f.raw_text
              FROM {tbl} f
              LEFT JOIN form_02_summary s ON s.report_uid = f.report_uid
             WHERE f.row_kind = 'detail'
               AND f.amount > 0
            """
        ).fetchall()
        updates_by_uid: Dict[int, List[Tuple[str, int]]] = defaultdict(list)
        amt_sum = 0
        samples: List[Tuple[int, int, str, int]] = []
        for rid, uid, nm, amt, dstr, _cf, _sum_amt, rt in rows:
            nm_c = _norm_comp(nm)
            matched_label = nm_c
            is_sub = False
            is_summary_leak = False
            if nm_c:
                is_sub = bool(SUBTOTAL_LEAK_RE.search(nm_c))
            elif not dstr and rt:
                first_cell = _norm_comp(str(rt).split("|", 1)[0])
                if first_cell:
                    is_sub = bool(SUBTOTAL_LEAK_RE.search(first_cell))
                    if not is_sub:
                        is_summary_leak = bool(SUMMARY_LEAK_RAW_RE.search(first_cell))
                    matched_label = first_cell
            if not is_sub and not is_summary_leak:
                continue
            explicit_non_detail = is_summary_leak or any(
                k in matched_label for k in ("この頁の小計", "このページの小計", "前頁から", "次頁へ", "繰越", "その他の寄附", "その他の寄付")
            )
            if not explicit_non_detail and dstr:
                continue
            new_cf = _append_flag_json(_cf, "DROP177_SUBTOTAL_LEAK_RECLASSIFIED")
            updates_by_uid[int(uid)].append((new_cf, int(rid)))
            amt_sum += int(amt)
            if len(samples) < 10:
                samples.append((int(uid), int(rid), matched_label, int(amt)))
        total_rows = sum(len(v) for v in updates_by_uid.values())
        if not dry_run and updates_by_uid:
            uids = sorted(updates_by_uid.keys())
            for i in range(0, len(uids), 50):
                batch = []
                for u in uids[i : i + 50]:
                    batch.extend(updates_by_uid[u])
                conn.executemany(
                    f"UPDATE {tbl} SET row_kind = 'page_subtotal', confidence_flags = ? WHERE id = ?",
                    batch,
                )
                conn.commit()
        out[tbl] = {"rows": total_rows, "reports": len(updates_by_uid), "amount_removed": amt_sum, "samples": samples}
    return out


def run_pass4_duplicate_pages(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for tbl, name_col, sum_col in (
        ("form_05_grant_income", "grantor_name_raw", "grant_income_total"),
        ("form_07_donations", "donor_name_raw", "donation_total"),
    ):
        summaries = {
            int(r[0]): int(r[1])
            for r in conn.execute(
                f"SELECT report_uid, {sum_col} FROM form_02_summary WHERE COALESCE({sum_col}, 0) > 0"
            ).fetchall()
        }
        rows = conn.execute(
            f"""
            SELECT id, report_uid, page_no, {name_col}, amount, date_str, confidence_flags
              FROM {tbl}
             WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0
             ORDER BY report_uid, page_no, id
            """
        ).fetchall()
        by_uid_page: Dict[int, Dict[int, List[Tuple[int, str, int, str, Optional[str]]]]] = defaultdict(lambda: defaultdict(list))
        uid_total: Dict[int, int] = defaultdict(int)
        for rid, uid, pno, nm, amt, dstr, cf in rows:
            u = int(uid)
            if u not in summaries:
                continue
            by_uid_page[u][int(pno)].append((int(rid), _norm_comp(nm), int(amt), _norm_comp(dstr), cf))
            uid_total[u] += int(amt)

        updates: List[Tuple[str, int]] = []
        dup_pages: List[Tuple[int, int, int, int, int]] = []
        amt_removed = 0
        reports_hit: Set[int] = set()
        for uid, pages in sorted(by_uid_page.items()):
            summary_val = summaries[uid]
            cur_sum = uid_total[uid]
            if cur_sum <= summary_val + 50_000:
                continue
            if len(pages) < 2:
                continue
            pnos = sorted(pages.keys())
            removed_pnos: Set[int] = set()
            for i in range(len(pnos)):
                p1 = pnos[i]
                if p1 in removed_pnos:
                    continue
                nonditto1 = [r for r in pages[p1] if r[1] and r[1] not in DITTO_NAMES]
                if not nonditto1:
                    continue
                names1 = {r[1] for r in nonditto1}
                sig1 = {(r[1], r[2], r[3]) for r in nonditto1 if r[3]}
                if len(sig1) < 2:
                    continue
                for j in range(i + 1, len(pnos)):
                    p2 = pnos[j]
                    if p2 in removed_pnos:
                        continue
                    nonditto2 = [r for r in pages[p2] if r[1] and r[1] not in DITTO_NAMES]
                    if not nonditto2 or nonditto2[0][1] not in names1:
                        continue
                    sig2 = {(r[1], r[2], r[3]) for r in nonditto2 if r[3]}
                    if len(sig2) < 2:
                        continue
                    overlap = len(sig1 & sig2)
                    min_len = min(len(sig1), len(sig2))
                    if overlap < 2 or (overlap / max(1, min_len)) < 0.60:
                        continue
                    # Also guard against matching only 2 rows on a 12-row page of recurring ditto donors
                    if overlap < max(2, int(min(len(pages[p1]), len(pages[p2])) * 0.50)) and len(nonditto2) < int(len(pages[p2]) * 0.60):
                        continue
                    p2_sum = sum(r[2] for r in pages[p2])
                    new_sum = cur_sum - p2_sum
                    if new_sum < summary_val * 0.90:
                        continue
                    if abs(new_sum - summary_val) >= abs(cur_sum - summary_val):
                        continue
                    removed_pnos.add(p2)
                    cur_sum = new_sum
                    amt_removed += p2_sum
                    reports_hit.add(uid)
                    dup_pages.append((uid, p1, p2, len(pages[p2]), p2_sum))
                    for r in pages[p2]:
                        new_cf = _append_flag_json(r[4], f"DROP177_DUP_PAGE_OF_P{p1}")
                        updates.append((new_cf, r[0]))
        if not dry_run and updates:
            for i in range(0, len(updates), 50):
                conn.executemany(
                    f"UPDATE {tbl} SET row_kind = 'page_subtotal', confidence_flags = ? WHERE id = ?",
                    updates[i : i + 50],
                )
                conn.commit()
        out[tbl] = {
            "pages_deduped": len(dup_pages),
            "rows_marked": len(updates),
            "reports": len(reports_hit),
            "amount_removed": amt_removed,
            "details": dup_pages[:40],
        }
    return out


def run_pass5_null_clean_box_recovery(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    sum2_rows = conn.execute(
        """
        SELECT report_uid, grant_income_total, donation_individual, donation_corp,
               donation_political_org, donation_total, political_expense_total, exp_grants
          FROM form_02_summary
        """
    ).fetchall()
    sum2: Dict[int, Dict[str, int]] = {}
    for r in sum2_rows:
        sum2[int(r[0])] = {
            "grant": int(r[1] or 0),
            "d_ind": int(r[2] or 0),
            "d_corp": int(r[3] or 0),
            "d_pol": int(r[4] or 0),
            "d_tot": int(r[5] or 0),
            "pol_exp": int(r[6] or 0),
            "exp_grants": int(r[7] or 0),
        }
    sum13_rows = conn.execute(
        "SELECT report_uid, political_expense_total, exp_grants FROM form_13_expense_summary"
    ).fetchall()
    for uid, pol_e, eg in sum13_rows:
        u = int(uid)
        d = sum2.setdefault(u, {"grant": 0, "d_ind": 0, "d_corp": 0, "d_pol": 0, "d_tot": 0, "pol_exp": 0, "exp_grants": 0})
        if d["pol_exp"] <= 0 and pol_e:
            d["pol_exp"] = int(pol_e)
        if d["exp_grants"] <= 0 and eg:
            d["exp_grants"] = int(eg)

    out: Dict[str, Any] = {}
    specs = [
        ("form_05_grant_income", "grantor_name_raw", "grant", None),
        ("form_07_donations", "donor_name_raw", "d_tot", "donor_category"),
        ("form_15_political_expenses", "payee_name_raw", "pol_exp", None),
        ("form_16_grants_detail", "recipient_name_raw", "exp_grants", None),
    ]
    for tbl, name_col, cap_key, cat_col in specs:
        cur_sums: Dict[int, int] = defaultdict(int)
        cur_cat_sums: Dict[Tuple[int, str], int] = defaultdict(int)
        if cat_col:
            for uid, cat, s in conn.execute(
                f"SELECT report_uid, {cat_col}, SUM(COALESCE(amount, 0)) FROM {tbl} WHERE row_kind='detail' GROUP BY report_uid, {cat_col}"
            ).fetchall():
                u = int(uid)
                val = int(s or 0)
                cur_sums[u] += val
                if cat:
                    cur_cat_sums[(u, str(cat))] += val
        else:
            for uid, s in conn.execute(
                f"SELECT report_uid, SUM(COALESCE(amount, 0)) FROM {tbl} WHERE row_kind='detail' GROUP BY report_uid"
            ).fetchall():
                cur_sums[int(uid)] = int(s or 0)

        sel_cat = f", {cat_col}" if cat_col else ", NULL"
        null_rows = conn.execute(
            f"""
            SELECT id, report_uid, {name_col}, raw_text, confidence_flags {sel_cat}
              FROM {tbl}
             WHERE row_kind = 'detail'
               AND amount IS NULL
               AND raw_text LIKE '%|%'
             ORDER BY report_uid, id
            """
        ).fetchall()

        updates_by_uid: Dict[int, List[Tuple[int, str, int]]] = defaultdict(list)
        amt_added = 0
        samples: List[Tuple[int, int, str, int]] = []
        skipped_over_cap = 0
        for rid, uid, nm, rt, cf, cat in null_rows:
            u = int(uid)
            s_info = sum2.get(u)
            if not s_info:
                continue
            val = _extract_strict_clean_box_amount(rt)
            if val is None or val <= 0:
                continue
            # Require summary > 0 and <= summary * 1.01
            tot_cap = s_info.get(cap_key, 0)
            if tot_cap <= 0 or cur_sums[u] + val > tot_cap * 1.01:
                skipped_over_cap += 1
                continue
            if cat_col and cat in ("個人", "法人その他の団体", "政治団体"):
                cat_key = {"個人": "d_ind", "法人その他の団体": "d_corp", "政治団体": "d_pol"}[str(cat)]
                cat_cap = s_info.get(cat_key, 0)
                if cat_cap > 0 and cur_cat_sums[(u, str(cat))] + val > cat_cap * 1.01:
                    skipped_over_cap += 1
                    continue
                cur_cat_sums[(u, str(cat))] += val
            cur_sums[u] += val
            new_cf = _append_flag_json(cf, f"DROP177_CLEAN_BOX_RECOVERED:{val}")
            updates_by_uid[u].append((int(val), new_cf, int(rid)))
            amt_added += int(val)
            if len(samples) < 12 or int(rid) == 385547:
                samples.append((u, int(rid), str(nm or ""), int(val)))

        total_rows = sum(len(v) for v in updates_by_uid.values())
        if not dry_run and updates_by_uid:
            uids = sorted(updates_by_uid.keys())
            for i in range(0, len(uids), 50):
                batch = []
                for u in uids[i : i + 50]:
                    batch.extend(updates_by_uid[u])
                conn.executemany(
                    f"UPDATE {tbl} SET amount = ?, confidence_flags = ? WHERE id = ? AND amount IS NULL",
                    batch,
                )
                conn.commit()
        out[tbl] = {
            "recovered_rows": total_rows,
            "reports": len(updates_by_uid),
            "amount_added": amt_added,
            "skipped_over_cap": skipped_over_cap,
            "samples": samples[:15],
        }
    return out


def _repair_batch_row_amount_and_date(
    raw_text: Optional[str],
    amt: Optional[int],
    dstr: Optional[str],
    payer: Optional[str],
    addr: Optional[str],
    occ: Optional[str],
    item: Optional[str],
) -> Tuple[Optional[int], Optional[str], Optional[str], Optional[str], Optional[str]]:
    if raw_text and "|" in raw_text:
        payer, amt, dstr, addr, occ, item, _ = _recover_legacy_detail_fields_from_raw(
            7, raw_text, payer, int(amt) if amt is not None else None, dstr, addr, occ, item
        )
    if amt is not None and amt > 0:
        a = int(amt)
        a = repair_comma_extra_zero_amount_from_raw_text(raw_text, a) or a
        a2, dt2 = repair_dot_thousands_ymd_concat_from_raw_text(raw_text, a)
        if a2 is not None and a2 != a:
            a = a2
            dstr = dstr or dt2
        a = repair_middle_box_vertical_rule_from_raw_text(raw_text, a) or a
        a = repair_unit_100_prefix_amount_from_raw_text(raw_text, a) or a
        a3, dt3 = repair_leaked_reiwa_year_amount_from_raw_text(raw_text, a)
        if a3 is not None and a3 != a:
            a = a3
            dstr = dstr or dt3
        a4, dt4 = repair_glued_date_amount_from_raw_text(raw_text, a, existing_date_str=dstr)
        if a4 is not None and a4 != a:
            a = a4
            dstr = dstr or dt4
        amt = a
    elif raw_text and "|" in raw_text:
        cb = _extract_strict_clean_box_amount(raw_text)
        if cb is not None and cb > 0:
            amt = cb
    return amt, dstr, payer, addr, occ


def run_pass6_batch_form07_recovery(
    base_conn: sqlite3.Connection,
    batch_db_path: str,
    dry_run: bool,
) -> Dict[str, Any]:
    if not os.path.exists(batch_db_path):
        return {"skipped": f"batch_db missing: {batch_db_path}"}

    # Find under-extracted political-org donation reports (join pdf_files directly, NOT form_01_cover)
    target_rows = base_conn.execute(
        """
        SELECT s.report_uid,
               COALESCE(s.donation_political_org, 0) AS d_pol,
               COALESCE(s.donation_total, 0) AS d_tot,
               COALESCE(f7.pol_sum, 0) AS cur_pol_sum,
               COALESCE(f7.tot_sum, 0) AS cur_tot_sum,
               p.file_path,
               p.file_id
          FROM form_02_summary s
          JOIN pdf_files p ON p.report_uid = s.report_uid
          LEFT JOIN (
              SELECT report_uid,
                     SUM(CASE WHEN donor_category = '政治団体' THEN COALESCE(amount, 0) ELSE 0 END) AS pol_sum,
                     SUM(COALESCE(amount, 0)) AS tot_sum
                FROM form_07_donations
               WHERE row_kind = 'detail'
               GROUP BY report_uid
          ) f7 ON f7.report_uid = s.report_uid
         WHERE COALESCE(s.donation_political_org, 0) >= 1000000
           AND COALESCE(f7.pol_sum, 0) < COALESCE(s.donation_political_org, 0) * 0.50
         ORDER BY s.donation_political_org DESC, s.report_uid, p.file_id
        """
    ).fetchall()

    if not target_rows:
        return {"target_reports": 0, "inserted_rows": 0, "reports_updated": 0, "amount_added": 0}

    # Map existing base.db form_07 detail (file_id, page_no) so multi-part PDFs never collide across parts
    target_uids = sorted({int(r[0]) for r in target_rows})
    existing_pages: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
    for i in range(0, len(target_uids), 500):
        chunk = target_uids[i : i + 500]
        ph = ",".join("?" * len(chunk))
        for uid, fid, pno in base_conn.execute(
            f"SELECT DISTINCT report_uid, file_id, page_no FROM form_07_donations WHERE row_kind='detail' AND report_uid IN ({ph})",
            chunk,
        ).fetchall():
            existing_pages[(int(uid), int(fid))].add(int(pno))

    bconn = sqlite3.connect(f"file:{batch_db_path}?mode=ro", uri=True, timeout=30.0)
    bconn.row_factory = sqlite3.Row
    try:
        batch_fp_to_fid: Dict[str, int] = {
            os.path.normcase(os.path.normpath(str(r[1]))): int(r[0])
            for r in bconn.execute("SELECT file_id, file_path FROM pdf_files").fetchall()
        }
        # Track running sums per report_uid across multi-part PDFs
        uid_sums: Dict[int, List[int]] = {}
        fid_to_meta: Dict[int, Tuple[int, int, int, int]] = {}
        for uid, d_pol, d_tot, cur_pol_sum, cur_tot_sum, fpath, base_fid in target_rows:
            u = int(uid)
            uid_sums.setdefault(u, [int(d_pol), int(d_tot), int(cur_pol_sum), int(cur_tot_sum)])
            norm_fp = os.path.normcase(os.path.normpath(str(fpath)))
            bfid = batch_fp_to_fid.get(norm_fp)
            if bfid is not None:
                fid_to_meta[bfid] = (u, int(d_pol), int(d_tot), int(base_fid))

        now = utc_now_iso()
        bfids = sorted(fid_to_meta.keys())
        inserts_by_uid: Dict[int, List[Tuple[Any, ...]]] = defaultdict(list)
        amt_added = 0
        samples: List[Tuple[int, int, int, int]] = []

        for i in range(0, len(bfids), 50):
            chunk_fids = bfids[i : i + 50]
            ph = ",".join("?" * len(chunk_fids))
            form7_pages: Dict[Tuple[int, int], int] = {}
            for jid, fid, pno, dform in bconn.execute(
                f"SELECT job_id, file_id, page_no, detected_form_no FROM page_jobs WHERE file_id IN ({ph}) AND detected_form_no = 7",
                chunk_fids,
            ).fetchall():
                form7_pages[(int(fid), int(pno))] = int(jid)

            er_rows = bconn.execute(
                f"""
                SELECT row_id, job_id, file_id, page_no, section_type, item_name, amount, date_str,
                       payer_or_payee, address, occupation, remarks, raw_text, confidence, page_category,
                       cleaned_payer_or_payee, payer_entity_key, cleaned_address, address_entity_key,
                       postal_code, cleaned_occupation, entity_id, confidence_flags
                  FROM extracted_rows
                 WHERE file_id IN ({ph})
                 ORDER BY file_id, page_no, row_id
                """,
                chunk_fids,
            ).fetchall()

            by_fp: Dict[Tuple[int, int], List[sqlite3.Row]] = defaultdict(list)
            for er in er_rows:
                by_fp[(int(er["file_id"]), int(er["page_no"]))].append(er)

            for (bfid, pno), p_rows in sorted(by_fp.items()):
                uid, d_pol, d_tot, base_fid = fid_to_meta[bfid]
                if pno in existing_pages[(uid, base_fid)]:
                    continue
                is_f7_page = (bfid, pno) in form7_pages or any(
                    ("7" in str(r["section_type"] or "") or "寄附" in str(r["section_type"] or ""))
                    for r in p_rows
                )
                if not is_f7_page:
                    continue
                # Build candidate detail rows for this page
                cands: List[Dict[str, Any]] = []
                for idx_r, r in enumerate(p_rows):
                    rd = dict(r)
                    rk = _classify_row_kind(rd, ("detail", "page_subtotal", "other_aggregate", "total"))
                    if rk != "detail":
                        continue
                    cat = (
                        _normalize_form07_donor_category(rd.get("item_name"))
                        or _normalize_form07_donor_category(rd.get("page_category"))
                    )
                    if cat in ("個人", "法人その他の団体"):
                        continue
                    amt, dstr, payer, addr, occ = _repair_batch_row_amount_and_date(
                        rd.get("raw_text"),
                        int(rd["amount"]) if rd["amount"] is not None else None,
                        rd.get("date_str"),
                        rd.get("payer_or_payee"),
                        rd.get("address"),
                        rd.get("occupation"),
                        rd.get("item_name"),
                    )
                    if amt is None or amt <= 0:
                        continue
                    if payer and SUBTOTAL_LEAK_RE.search(_norm_comp(payer)):
                        continue
                    if cat is None:
                        cands.append({
                            "rd": rd, "row_index": idx_r, "amt": int(amt), "dstr": dstr,
                            "payer": payer, "addr": addr, "occ": occ, "inferred_cat": None,
                        })
                    elif cat == "政治団体":
                        cands.append({
                            "rd": rd, "row_index": idx_r, "amt": int(amt), "dstr": dstr,
                            "payer": payer, "addr": addr, "occ": occ, "inferred_cat": "政治団体",
                        })
                if not cands:
                    continue
                # Decide whether NULL-category page is political_org donations
                page_sum = sum(c["amt"] for c in cands)
                named = [str(c["payer"] or "") for c in cands if c["payer"]]
                pol_name_hits = sum(1 for nm in named if POL_ORG_KW_RE.search(nm))
                is_pol_match = (
                    (d_pol > 0 and abs(page_sum - d_pol) <= max(1000, d_pol * 0.02))
                    or (len(named) > 0 and (pol_name_hits / len(named)) >= 0.50)
                )
                valid_cands = [
                    c for c in cands if c["inferred_cat"] == "政治団体" or is_pol_match
                ]
                if not valid_cands:
                    continue
                add_sum = sum(c["amt"] for c in valid_cands)
                u_state = uid_sums[uid]
                if u_state[2] + add_sum > d_pol * 1.02:
                    continue
                if d_tot > 0 and u_state[3] + add_sum > d_tot * 1.02:
                    continue
                # Accept page!
                u_state[2] += add_sum
                u_state[3] += add_sum
                existing_pages[(uid, base_fid)].add(pno)
                amt_added += add_sum
                if len(samples) < 15 or uid in (9504, 11836, 9511):
                    samples.append((uid, pno, len(valid_cands), add_sum))
                for c in valid_cands:
                    rd = c["rd"]
                    payer = c["payer"]
                    cname = rd.get("cleaned_payer_or_payee")
                    nkey = rd.get("payer_entity_key")
                    if payer and not cname:
                        cl = clean_name(str(payer))
                        cname = cl.cleaned_text
                        nkey = cl.entity_key
                    diso = _parse_era_to_iso(c["dstr"]) if c["dstr"] else None
                    cf = _append_flag_json(rd.get("confidence_flags"), "DROP177_BATCH_F07_RECOVERY")
                    inserts_by_uid[uid].append((
                        uid, base_fid, int(rd["job_id"]), pno, c["row_index"],
                        rd.get("confidence"), cf, rd.get("raw_text"), now,
                        "detail", "政治団体", payer, c["amt"], c["dstr"], diso,
                        c["addr"], c["occ"], rd.get("remarks"),
                        cname, nkey, rd.get("cleaned_address"), rd.get("address_entity_key"),
                        rd.get("postal_code"), None, rd.get("cleaned_occupation"), rd.get("entity_id"),
                    ))

        total_inserted = sum(len(v) for v in inserts_by_uid.values())
        if not dry_run and inserts_by_uid:
            uids = sorted(inserts_by_uid.keys())
            for i in range(0, len(uids), 50):
                batch = []
                for u in uids[i : i + 50]:
                    batch.extend(inserts_by_uid[u])
                base_conn.executemany(
                    """
                    INSERT INTO form_07_donations(
                        report_uid, file_id, job_id, page_no, row_index,
                        confidence, confidence_flags, raw_text, extracted_at,
                        row_kind, donor_category, donor_name_raw, amount, date_str, date_iso,
                        address_raw, occupation_raw, remarks,
                        cleaned_name, name_entity_key, cleaned_address, address_entity_key,
                        postal_code, prefecture, cleaned_occupation, entity_id
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    batch,
                )
                base_conn.commit()
        return {
            "target_reports": len(target_uids),
            "target_file_parts": len(target_rows),
            "reports_with_batch_fid": len(fid_to_meta),
            "reports_updated": len(inserts_by_uid),
            "inserted_rows": total_inserted,
            "amount_added": amt_added,
            "samples": samples[:20],
        }
    finally:
        bconn.close()


def run_pass7_png_verified_fixes(conn: sqlite3.Connection, dry_run: bool) -> Dict[str, Any]:
    u9459_updated = 0
    u9459_details: List[str] = []
    for rid, pno, new_amt, memo in U9459_PNG_FIXES:
        row = conn.execute(
            "SELECT report_uid, page_no, amount, confidence_flags FROM form_05_grant_income WHERE id = ?",
            (rid,),
        ).fetchone()
        if not row or int(row[0]) != 9459 or int(row[1]) != pno:
            raise RuntimeError(f"u9459 row mismatch for id={rid}: {row}")
        if int(row[2] or 0) != new_amt:
            new_cf = _append_flag_json(row[3], f"DROP177_PNG_VERIFIED:{row[2]}->{new_amt}")
            if not dry_run:
                conn.execute(
                    "UPDATE form_05_grant_income SET amount = ?, confidence_flags = ? WHERE id = ?",
                    (new_amt, new_cf, rid),
                )
            u9459_updated += 1
            u9459_details.append(memo)

    # u=1784 自由民主党日高支部 p.4
    u1784_changes: List[str] = []
    r1 = conn.execute(
        "SELECT report_uid, file_id, job_id, page_no, amount, grantor_name_raw, confidence_flags FROM form_05_grant_income WHERE id = ?",
        (U1784_ROW1_FIX["id"],),
    ).fetchone()
    if not r1 or int(r1[0]) != 1784:
        raise RuntimeError(f"u1784 row1 mismatch: {r1}")
    file_id, job_id = int(r1[1]), int(r1[2])
    cl_name = clean_name(U1784_ROW1_FIX["grantor_name_raw"])
    if int(r1[4] or 0) != U1784_ROW1_FIX["amount"] or str(r1[5] or "") != U1784_ROW1_FIX["grantor_name_raw"]:
        new_cf1 = _append_flag_json(r1[6], "DROP177_PNG_VERIFIED:1537460800->460800")
        if not dry_run:
            conn.execute(
                """
                UPDATE form_05_grant_income
                   SET grantor_name_raw = ?, amount = ?, date_str = ?, date_iso = ?,
                       office_address_raw = ?, cleaned_name = ?, name_entity_key = ?,
                       entity_id = NULL, confidence_flags = ?
                 WHERE id = ?
                """,
                (
                    U1784_ROW1_FIX["grantor_name_raw"], U1784_ROW1_FIX["amount"],
                    U1784_ROW1_FIX["date_str"], U1784_ROW1_FIX["date_iso"],
                    U1784_ROW1_FIX["office_address_raw"], cl_name.cleaned_text, cl_name.entity_key,
                    new_cf1, U1784_ROW1_FIX["id"],
                ),
            )
        u1784_changes.append("update id=32986 1537460800->460800 自由民主党埼玉県支部連合会")

    exists_r2 = conn.execute(
        "SELECT id FROM form_05_grant_income WHERE report_uid=1784 AND page_no=4 AND row_index=1",
    ).fetchone()
    if not exists_r2:
        now = utc_now_iso()
        new_cf2 = _append_flag_json(None, "DROP177_PNG_VERIFIED_INSERT:300000")
        if not dry_run:
            conn.execute(
                """
                INSERT INTO form_05_grant_income(
                    report_uid, file_id, job_id, page_no, row_index,
                    confidence, confidence_flags, raw_text, extracted_at,
                    row_kind, grantor_name_raw, amount, date_str, date_iso,
                    office_address_raw, remarks, cleaned_name, name_entity_key,
                    cleaned_address, address_entity_key, postal_code, prefecture,
                    cleaned_occupation, entity_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    1784, file_id, job_id, 4, 1,
                    1.0, new_cf2,
                    "〃 | ¥300,000 | 7.5.13 | 〃 (PNG-verified u1784 p4)",
                    now, "detail",
                    U1784_ROW2_INSERT["grantor_name_raw"], U1784_ROW2_INSERT["amount"],
                    U1784_ROW2_INSERT["date_str"], U1784_ROW2_INSERT["date_iso"],
                    U1784_ROW2_INSERT["office_address_raw"], None,
                    cl_name.cleaned_text, cl_name.entity_key,
                    U1784_ROW2_INSERT["office_address_raw"], None, None, "埼玉県",
                    None, None,
                ),
            )
        u1784_changes.append("insert p4 row_index=1 300000 R7/5/13 自由民主党埼玉県支部連合会")

    if not dry_run:
        conn.commit()
    return {
        "u9459_updated": u9459_updated,
        "u9459_details": u9459_details,
        "u1784_changes": u1784_changes,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-db", default=str(get_default_base_db()))
    ap.add_argument("--batch-db", default=str(get_default_batch_db()))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    if args.dry_run:
        conn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    else:
        conn = sqlite3.connect(args.base_db, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")

    try:
        report = {
            "dry_run": args.dry_run,
            "pass1_form13_exp_grants": run_pass1_form13_exp_grants(conn, args.dry_run),
            "pass2_glued_date": run_pass2_glued_date(conn, args.dry_run),
            "pass3_subtotal_leaks": run_pass3_subtotal_leaks(conn, args.dry_run),
            "pass4_duplicate_pages": run_pass4_duplicate_pages(conn, args.dry_run),
            "pass5_null_clean_box": run_pass5_null_clean_box_recovery(conn, args.dry_run),
            "pass6_batch_form07": run_pass6_batch_form07_recovery(conn, args.batch_db, args.dry_run),
            "pass7_png_verified": run_pass7_png_verified_fixes(conn, args.dry_run),
            "elapsed_sec": round(time.time() - t0, 2),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
