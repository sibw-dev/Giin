# -*- coding: utf-8 -*-
"""
scripts/apply_drop210_verified_fixes.py - Apply Drop 210 Task ① verified fixes to base.db.

Applies:
  1. All 305 clean `tier_a_catalog` rows from `drop210_a124_batch/partb_results.csv`
     (excluding the 3 visually caught Gemini row-shift/misread rows).
  2. All 26 visually verified exact row overrides (20 `tier_b_clean` + 3 `review`/`skip`
     + 3 corrected `tier_a_catalog`), including 2 visually confirmed amount fixes:
       - form_16_grants_detail:48197: NULL -> 2,000,000 (u9691 p48)
       - form_07_donations:923861: 200,600 -> 200,000 (u12360 p6)

All updates are strictly per `row_id` with `entity_id=NULL` (anti-boomerang).
WAL mode, timeout=30.0, 50-row commits. Default is dry-run; pass `--execute` to write.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sqlite3
import sys
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.io_utils import configure_utf8_stdio

DEFAULT_RESULTS_CSV = Path(
    r"D:\local_data\Giin\private\phase1_r7_refresh\drop210_a124_batch\partb_results.csv"
)

# Column mapping (raw_name_col, cleaned_name_col) per form table
TABLE_NAME_COLS: Dict[str, Tuple[str, str]] = {
    "form_05_grant_income": ("grantor_name_raw", "cleaned_name"),
    "form_07_donations": ("donor_name_raw", "cleaned_name"),
    "form_11_party_payments": ("payer_name_raw", "cleaned_name"),
    "form_15_political_expenses": ("payee_name_raw", "cleaned_name"),
    "form_16_grants_detail": ("recipient_name_raw", "cleaned_name"),
}

# Visually verified exact overrides (table, row_id) -> (official_name, optional_amount_override)
VISUAL_OVERRIDES: Dict[Tuple[str, int], Tuple[str, Optional[int]]] = {
    # 20 tier_b_clean rows (100% PNG-verified; caught 7 Gemini misreads + 2 amount fixes)
    ("form_16_grants_detail", 47663): ("自由民主党東京都参議院比例区第九十一支部", None),
    ("form_16_grants_detail", 47664): ("自由民主党東京都参議院比例区第九十一支部", None),
    ("form_15_political_expenses", 387791): ("自由民主党群馬県参議院比例区第八十二支部", None),
    ("form_15_political_expenses", 387812): ("自由民主党東京都参議院比例区第六十七支部", None),
    ("form_15_political_expenses", 388592): ("自由民主党群馬県参議院比例区第三十五支部", None),
    ("form_15_political_expenses", 388593): ("自由民主党東京都参議院比例区第十一支部", None),
    ("form_15_political_expenses", 388595): ("自由民主党東京都参議院比例区第二十二支部", None),
    ("form_15_political_expenses", 388600): ("自由民主党東京都参議院比例区第三十九支部", None),
    ("form_15_political_expenses", 388582): ("自由民主党長崎県参議院選挙区第二支部", None),
    ("form_16_grants_detail", 49461): ("自由民主党島根県参議院選挙区第三支部", None),
    ("form_15_political_expenses", 389520): ("自由民主党京都府参議院選挙区第一支部", None),
    ("form_15_political_expenses", 389052): ("自由民主党愛知県参議院選挙区第四支部", None),
    ("form_16_grants_detail", 48197): ("自由民主党大分県衆議院選挙区第二支部", 2_000_000),
    ("form_15_political_expenses", 386850): ("自由民主党新潟県衆議院選挙区第五支部", None),
    ("form_15_political_expenses", 386852): ("自由民主党大分県衆議院選挙区第二支部", None),
    ("form_16_grants_detail", 47995): ("自由民主党岐阜県参議院選挙区第一支部", None),
    ("form_16_grants_detail", 48519): ("自由民主党北海道参議院比例区第八十三支部", None),
    ("form_07_donations", 923861): ("自由民主党山口県防府市第二支部", 200_000),
    ("form_15_political_expenses", 385900): ("自由民主党長野県参議院選挙区第一支部", None),
    ("form_15_political_expenses", 387138): ("自由民主党長野県参議院選挙区第一支部", None),
    # 3 review/skip rows (PNG-verified + HQ address matched in form_01_cover)
    ("form_05_grant_income", 54614): ("参政党", None),
    ("form_05_grant_income", 66773): ("立憲民主党", None),
    ("form_05_grant_income", 66774): ("立憲民主党", None),
    # 3 tier_a_catalog Gemini row-shift/misread corrections (PNG-verified)
    ("form_15_political_expenses", 388598): ("自由民主党東京都参議院比例区第三十支部", None),
    ("form_16_grants_detail", 46141): ("自由民主党東京都参議院選挙区第三支部", None),
    ("form_16_grants_detail", 47851): ("自由民主党群馬県参議院比例区第三十五支部", None),
}


def load_updates(results_csv: Path) -> List[Tuple[str, int, str, Optional[int], str]]:
    updates: Dict[Tuple[str, int], Tuple[str, Optional[int], str]] = {}
    with open(results_csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and not str(rows[0].get("amount") or "").lstrip("-").isdigit():
        rows = rows[1:]
    for r in rows:
        if r.get("action") != "tier_a_catalog":
            continue
        rk = str(r.get("row_key") or "").split("|")[0].strip()
        if ":" not in rk:
            continue
        tbl, rid_s = rk.split(":", 1)
        rid = int(rid_s)
        name = str(r.get("applied_name") or "").strip()
        if tbl in TABLE_NAME_COLS and name:
            updates[(tbl, rid)] = (name, None, "tier_a_catalog")

    for (tbl, rid), (name, amt) in VISUAL_OVERRIDES.items():
        updates[(tbl, rid)] = (name, amt, "visual_override")

    return [(tbl, rid, name, amt, src) for (tbl, rid), (name, amt, src) in sorted(updates.items())]


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Apply Drop 210 Task 1 verified fixes to base.db.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--results-csv", default=str(DEFAULT_RESULTS_CSV))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    updates = load_updates(Path(args.results_csv))
    n_ta = sum(1 for u in updates if u[4] == "tier_a_catalog")
    n_vis = sum(1 for u in updates if u[4] == "visual_override")
    n_amt = sum(1 for u in updates if u[3] is not None)
    print(f"[DROP210-TASK1] execute={args.execute} total={len(updates)} (tier_a={n_ta}, visual={n_vis}, amt_fixes={n_amt})")

    if not args.execute:
        for u in updates:
            if u[4] == "visual_override":
                print(f"  [visual] {u[0]}:{u[1]} -> {u[2]!r} amt={u[3]}")
        return

    conn = sqlite3.connect(args.base_db, timeout=30.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        col_cache: Dict[str, set[str]] = {}
        applied = 0
        for i in range(0, len(updates), 50):
            chunk = updates[i : i + 50]
            with conn:
                for tbl, rid, name, amt, _src in chunk:
                    if tbl not in col_cache:
                        col_cache[tbl] = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                    tcols = col_cache[tbl]
                    raw_col, clean_col = TABLE_NAME_COLS[tbl]
                    sets = [f"{raw_col} = ?"]
                    params: List[object] = [name]
                    if clean_col in tcols:
                        sets.append(f"{clean_col} = ?")
                        params.append(name)
                    if "entity_id" in tcols:
                        sets.append("entity_id = NULL")
                    if "name_entity_key" in tcols:
                        sets.append("name_entity_key = NULL")
                    if amt is not None and "amount" in tcols:
                        sets.append("amount = ?")
                        params.append(int(amt))
                    params.append(rid)
                    cur = conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ?", params)
                    applied += cur.rowcount
        print(f"[DROP210-TASK1] DONE applied={applied}/{len(updates)}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
