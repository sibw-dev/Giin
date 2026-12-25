# -*- coding: utf-8 -*-
"""Repair bare-ward Tokyo addresses (港区/中央区/北区) misresolved by ABR to other cities.

Re-runs clean_address() through the live ABR geocoder (with the bare-ward Tokyo
disambiguation guard) on non-Tokyo rows across base.db form_* tables.
Only rows whose resolved prefecture becomes '東京都' and whose cleaned address or
prefecture actually changes are updated, in 50-row batched WAL commits.
"""

import argparse
from collections import Counter
from pathlib import Path
import sqlite3
import sys
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.cleansing import AbrGeocoderResolver, clean_address
from pipeline.cleansing.address import prepare_abr_input
from pipeline.paths import get_default_base_db

_AMBIGUOUS_WARDS = ("港区", "中央区", "北区", "東京都")

# (table_name, raw_col, clean_col, key_col, pref_col)
_TARGET_TABLES: List[Tuple[str, str, str, Optional[str], str]] = [
    ("form_01_cover", "office_address_raw", "cleaned_office_address", None, "office_prefecture"),
    ("form_05_grant_income", "office_address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_07_donations", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_08_donation_mediation", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_11_party_payments", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_12_party_mediation", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_14_ordinary_expenses", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_15_political_expenses", "address_raw", "cleaned_address", "address_entity_key", "prefecture"),
    ("form_16_grants_detail", "office_address_raw", "cleaned_address", "address_entity_key", "prefecture"),
]


def repair_bare_ward_addresses(
    base_db_path: str,
    *,
    execute: bool = False,
    batch_size: int = 50,
) -> Dict[str, int]:
    """Scan and optionally repair bare-ward Tokyo addresses misresolved to non-Tokyo prefs."""
    resolver = AbrGeocoderResolver(mode="rest")
    resolver.preflight_check()

    conn = sqlite3.connect(base_db_path, timeout=30.0)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.row_factory = sqlite3.Row

    existing_tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    stats: Dict[str, int] = {"candidates": 0, "repaired": 0, "skipped_non_tokyo": 0, "unchanged": 0}
    samples: List[Tuple[str, str, str, str, str]] = []
    cache: Dict[str, object] = {}

    try:
        for tbl, raw_col, clean_col, key_col, pref_col in _TARGET_TABLES:
            if tbl not in existing_tables:
                continue
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            pk_col = "id" if "id" in cols else "rowid"
            sel_key = f", {key_col}" if key_col and key_col in cols else ""
            rows = conn.execute(
                f"""
                SELECT {pk_col} AS _pk, {raw_col} AS _raw, {clean_col} AS _clean, {pref_col} AS _pref{sel_key}
                  FROM {tbl}
                 WHERE COALESCE({pref_col}, '') != '東京都'
                   AND ({raw_col} LIKE '%港区%' OR {raw_col} LIKE '%中央区%' OR {raw_col} LIKE '%北区%'
                        OR {raw_col} LIKE '%靑%' OR {raw_col} LIKE '%睛海%' OR {raw_col} LIKE '%東喜喜%')
                """
            ).fetchall()

            tbl_candidates = 0
            tbl_repaired = 0
            prev_pref_counter: Counter[str] = Counter()
            pending_updates: List[Tuple] = []

            for row in rows:
                raw_val = row["_raw"] or ""
                _pre, _postal, _comp, abr_in = prepare_abr_input(raw_val)
                if not abr_in or not abr_in.startswith(_AMBIGUOUS_WARDS):
                    continue
                tbl_candidates += 1
                stats["candidates"] += 1

                if raw_val in cache:
                    cleansed = cache[raw_val]
                else:
                    cleansed = clean_address(raw_val, resolver=resolver)
                    cache[raw_val] = cleansed

                new_pref = cleansed.extra.get("prefecture", "")  # type: ignore[attr-defined]
                new_clean = cleansed.cleaned_text  # type: ignore[attr-defined]
                new_key = cleansed.entity_key  # type: ignore[attr-defined]
                old_pref = row["_pref"] or ""
                old_clean = row["_clean"] or ""

                if new_pref != "東京都":
                    stats["skipped_non_tokyo"] += 1
                    continue
                if new_pref == old_pref and new_clean == old_clean:
                    stats["unchanged"] += 1
                    continue

                tbl_repaired += 1
                stats["repaired"] += 1
                prev_pref_counter[old_pref or "(空)"] += 1
                if len(samples) < 10:
                    samples.append((tbl, raw_val, f"{old_pref}|{old_clean}", f"{new_pref}|{new_clean}", new_key))

                if execute:
                    if key_col and key_col in cols:
                        pending_updates.append((new_clean, new_key, new_pref, row["_pk"]))
                    else:
                        pending_updates.append((new_clean, new_pref, row["_pk"]))
                    if len(pending_updates) >= batch_size:
                        _flush_updates(conn, tbl, pk_col, clean_col, key_col if (key_col and key_col in cols) else None, pref_col, pending_updates)
                        pending_updates.clear()

            if execute and pending_updates:
                _flush_updates(conn, tbl, pk_col, clean_col, key_col if (key_col and key_col in cols) else None, pref_col, pending_updates)
                pending_updates.clear()

            print(
                f"[{tbl}] candidates={tbl_candidates}, repaired={tbl_repaired}, "
                f"prev_prefs={dict(prev_pref_counter.most_common(10))}"
            )

        mode_label = "EXECUTE" if execute else "DRY-RUN"
        print(f"\n=== Summary ({mode_label}) ===")
        print(stats)
        print("\n=== Samples (up to 10) ===")
        for tbl, raw_val, before, after, _key in samples:
            print(f"  [{tbl}] raw={raw_val!r}")
            print(f"    BEFORE: {before}")
            print(f"    AFTER : {after}")
    finally:
        conn.close()
        resolver.close()

    return stats


def _flush_updates(
    conn: sqlite3.Connection,
    tbl: str,
    pk_col: str,
    clean_col: str,
    key_col: Optional[str],
    pref_col: str,
    updates: List[Tuple],
) -> None:
    try:
        if key_col:
            conn.executemany(
                f"UPDATE {tbl} SET {clean_col} = ?, {key_col} = ?, {pref_col} = ? WHERE {pk_col} = ?",
                updates,
            )
        else:
            conn.executemany(
                f"UPDATE {tbl} SET {clean_col} = ?, {pref_col} = ? WHERE {pk_col} = ?",
                updates,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair bare-ward Tokyo addresses misresolved by ABR.")
    parser.add_argument("--base-db", default=str(get_default_base_db()), help="Path to base.db")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Report changes without updating base.db (default)")
    group.add_argument("--execute", action="store_true", help="Apply updates to base.db in batched WAL commits")
    parser.add_argument("--batch-size", type=int, default=50, help="Rows per commit batch (default: 50)")
    args = parser.parse_args()

    repair_bare_ward_addresses(args.base_db, execute=bool(args.execute), batch_size=max(1, args.batch_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
