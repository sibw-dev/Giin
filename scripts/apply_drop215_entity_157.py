# -*- coding: utf-8 -*-
"""Drop 215: Register NTA corporate entity 4010001089945 (株式会社アイ・ティ・スカイ)
into base.db:entities, merge U000000003071 -> 4010001089945 with 1-hop cluster/redirect
entries, and audit all 6 form_* detail tables for dangling entity_id references.

Usage:
    python scripts/apply_drop215_entity_157.py --dry-run
    python scripts/apply_drop215_entity_157.py --apply
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import clean_name
from pipeline.domain import PREF_NAME_TO_CODE
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso

TARGET_CORP_NUMBER = "4010001089945"
OLD_UNIDENTIFIED_EID = "U000000003071"
FORM_DETAIL_TABLES: Tuple[str, ...] = (
    "form_05_grant_income",
    "form_07_donations",
    "form_11_party_payments",
    "form_14_ordinary_expenses",
    "form_15_political_expenses",
    "form_16_grants_detail",
)


def lookup_nta_corp(nta_db_path: Path, corporate_number: str) -> Dict[str, Any]:
    """Fail-fast lookup of an active corporation in NTA corporate number index DB."""
    if not nta_db_path.is_file():
        raise FileNotFoundError(f"NTA index DB not found: {nta_db_path}")
    conn = sqlite3.connect(f"file:{nta_db_path.resolve()}?mode=ro", uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            """
            SELECT corporate_number, name, entity_key, kind, prefecture, city, street, post_code, close_date
            FROM nta_corporations
            WHERE corporate_number = ?
            """,
            (corporate_number,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise RuntimeError(f"Corporate number not found in NTA index DB: {corporate_number}")
    rec = dict(row)
    close_date = str(rec.get("close_date") or "").strip()
    if close_date:
        raise RuntimeError(
            f"Corporate number {corporate_number} has close_date={close_date!r} in NTA index DB"
        )
    return rec


def audit_dangling_form_entity_ids(conn: sqlite3.Connection) -> Dict[str, List[Tuple[str, int]]]:
    """Return any non-empty entity_id in the 6 form_* detail tables missing from entities."""
    existing_tables = {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    dangling: Dict[str, List[Tuple[str, int]]] = {}
    for tbl in FORM_DETAIL_TABLES:
        if tbl not in existing_tables:
            continue
        rows = conn.execute(
            f"""
            SELECT f.entity_id, COUNT(*) AS cnt
            FROM {tbl} f
            LEFT JOIN entities e ON e.entity_id = f.entity_id
            WHERE f.entity_id IS NOT NULL AND TRIM(f.entity_id) != '' AND e.entity_id IS NULL
            GROUP BY f.entity_id
            ORDER BY f.entity_id
            """
        ).fetchall()
        if rows:
            dangling[tbl] = [(str(r[0]), int(r[1])) for r in rows]
    return dangling


def apply_entity_157(
    conn: sqlite3.Connection,
    nta_row: Dict[str, Any],
    *,
    apply: bool = False,
    private_address_key: str = "千葉県流山市西初石4-1411-56",
) -> Dict[str, Any]:
    """Register 4010001089945 as active corporation and merge U000000003071 -> 4010001089945."""
    corp_no = str(nta_row["corporate_number"]).strip()
    canon_name = str(nta_row["name"]).strip()
    ekey = (clean_name(canon_name).entity_key or str(nta_row.get("entity_key") or "")).strip()
    pref = str(nta_row.get("prefecture") or "").strip()
    pref_code = str(PREF_NAME_TO_CODE.get(pref, "00")).zfill(2)
    if not corp_no or not canon_name or not ekey or pref_code == "00":
        raise ValueError(
            f"Incomplete NTA metadata for {corp_no}: name={canon_name!r}, ekey={ekey!r}, pref={pref!r}"
        )

    now = utc_now_iso()
    dangling_before = audit_dangling_form_entity_ids(conn)

    old_ent = conn.execute(
        "SELECT entity_id, entity_type, status, merged_into_id FROM entities WHERE entity_id = ?",
        (OLD_UNIDENTIFIED_EID,),
    ).fetchone()
    new_ent = conn.execute(
        "SELECT entity_id, entity_type, status, merged_into_id FROM entities WHERE entity_id = ?",
        (corp_no,),
    ).fetchone()

    stats: Dict[str, Any] = {
        "mode": "apply" if apply else "dry-run",
        "corporate_number": corp_no,
        "canonical_name": canon_name,
        "entity_key": ekey,
        "prefecture": pref,
        "pref_code": pref_code,
        "old_entity_present": old_ent is not None,
        "new_entity_already_present": new_ent is not None,
        "dangling_before": dangling_before,
        "dangling_after": dangling_before,
        "cluster_merged": False,
        "redirect_registered": False,
    }

    if not apply:
        return stats

    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO entities (
                entity_id, entity_type, canonical_name, entity_key,
                prefecture, pref_code, occupation, diet_member_id,
                corporate_number, private_address_key, status, merged_into_id,
                created_at, updated_at
            ) VALUES (?, 'corporation', ?, ?, ?, ?, '', '', ?, ?, 'active', '', ?, ?)
            """,
            (corp_no, canon_name, ekey, pref, pref_code, corp_no, private_address_key, now, now),
        )
        conn.execute(
            """
            UPDATE entities
            SET entity_type = 'corporation',
                canonical_name = ?,
                entity_key = ?,
                prefecture = ?,
                pref_code = ?,
                corporate_number = ?,
                private_address_key = CASE
                    WHEN COALESCE(TRIM(private_address_key), '') = '' THEN ?
                    ELSE private_address_key
                END,
                status = 'active',
                merged_into_id = '',
                updated_at = ?
            WHERE entity_id = ?
            """,
            (canon_name, ekey, pref, pref_code, corp_no, private_address_key, now, corp_no),
        )

        if old_ent is not None:
            conn.execute(
                """
                UPDATE entities
                SET status = 'merged',
                    merged_into_id = ?,
                    updated_at = ?
                WHERE entity_id = ?
                """,
                (corp_no, now, OLD_UNIDENTIFIED_EID),
            )

        conn.execute(
            """
            INSERT OR IGNORE INTO entity_clusters (entity_id, unique_entity_id, reason, updated_at)
            VALUES (?, ?, 'initial', ?)
            """,
            (corp_no, corp_no, now),
        )
        if old_ent is not None:
            conn.execute(
                """
                INSERT OR REPLACE INTO entity_clusters (entity_id, unique_entity_id, reason, updated_at)
                VALUES (?, ?, 'sync_merged', ?)
                """,
                (OLD_UNIDENTIFIED_EID, corp_no, now),
            )
            stats["cluster_merged"] = True
            conn.execute(
                """
                INSERT OR REPLACE INTO unique_entity_redirects (
                    old_unique_entity_id, new_unique_entity_id, reason, merged_at
                ) VALUES (?, ?, 'corporate_number_resolved', ?)
                """,
                (OLD_UNIDENTIFIED_EID, corp_no, now),
            )
            stats["redirect_registered"] = True

    stats["dangling_after"] = audit_dangling_form_entity_ids(conn)
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Drop 215: Register 4010001089945 and merge U000000003071."
    )
    parser.add_argument("--base-db", type=Path, default=pf_paths.get_default_base_db())
    parser.add_argument("--nta-db", type=Path, default=pf_paths.get_default_nta_index_db())
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    nta_row = lookup_nta_corp(args.nta_db, TARGET_CORP_NUMBER)
    conn = sqlite3.connect(str(args.base_db), timeout=60.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
        res = apply_entity_157(conn, nta_row, apply=bool(args.apply))
    finally:
        conn.close()

    print(json.dumps(res, ensure_ascii=False, indent=2))
    if args.apply and res["dangling_after"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
