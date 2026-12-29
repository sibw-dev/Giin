# -*- coding: utf-8 -*-
"""Drop 218 Part A: Remove Soumu form_15_political_expenses annotation-appendix pages
for u9468 (参政党 file_id=9517 p47-111: 869 rows, incl. p56 phantom 74.60B yen)
and u9404 (れいわ新選組 file_id=9429 p139-148: 161 rows).

Both ranges were visually verified against original PDFs ($0.00):
every page is （別紙） 様式 | 注釈番号 | 見切れ文字列 with zero real expense lines.
Idempotent, 50-row batched commits, deletes strictly zero-reference orphan entities
(respecting entities.status CHECK IN ('active', 'merged')), and asserts zero dangling entity_ids.

Usage:
    python scripts/apply_drop218_f15_annotations.py --dry-run
    python scripts/apply_drop218_f15_annotations.py --execute
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.io_utils import configure_utf8_stdio

FORM_15_ANNOTATION_RANGES: Tuple[Tuple[int, int, int, int, str], ...] = (
    (9468, 9517, 47, 111, "参政党（別紙注釈一覧）"),
    (9404, 9429, 139, 148, "れいわ新選組（別紙注釈一覧）"),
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


def apply_drop218_f15(conn: sqlite3.Connection, *, execute: bool = False) -> Dict[str, Any]:
    """Delete visually verified form_15 annotation-appendix rows and strictly zero-ref orphan entities."""
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_clusters = "entity_clusters" in existing_tables
    has_redirects = "unique_entity_redirects" in existing_tables

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "rows_to_delete": 0,
        "rows_deleted": 0,
        "by_report": {},
        "candidate_entity_ids": 0,
        "deleted_zero_ref_entities": 0,
        "deleted_zero_ref_sample": [],
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    target_ids: List[int] = []
    candidate_eids: Set[str] = set()
    for ruid, fid, p1, p2, _label in FORM_15_ANNOTATION_RANGES:
        rows = conn.execute(
            """
            SELECT id, entity_id FROM form_15_political_expenses
            WHERE report_uid = ? AND file_id = ? AND page_no BETWEEN ? AND ?
            """,
            (ruid, fid, p1, p2),
        ).fetchall()
        stats["by_report"][f"u{ruid}_f{fid}_p{p1}_{p2}"] = len(rows)
        for rid, eid in rows:
            target_ids.append(int(rid))
            if eid:
                candidate_eids.add(str(eid))
    stats["rows_to_delete"] = len(target_ids)
    stats["candidate_entity_ids"] = len(candidate_eids)

    if not execute:
        stats["dangling_after"] = stats["dangling_before"]
        return stats

    # 1. Delete annotation-appendix rows in 50-row commits
    for i in range(0, len(target_ids), 50):
        chunk = target_ids[i : i + 50]
        ph = ",".join("?" for _ in chunk)
        with conn:
            cur = conn.execute(f"DELETE FROM form_15_political_expenses WHERE id IN ({ph})", chunk)
            stats["rows_deleted"] += int(cur.rowcount or 0)

    # 2. Delete strictly zero-reference orphan entities (never touch merged/referenced entities)
    deleted_eids: List[str] = []
    eid_list = sorted(candidate_eids)
    for i in range(0, len(eid_list), 50):
        chunk = eid_list[i : i + 50]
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
                deleted_eids.append(eid)

    stats["deleted_zero_ref_entities"] = len(deleted_eids)
    stats["deleted_zero_ref_sample"] = deleted_eids[:20]

    stats["dangling_after"] = audit_dangling_form_entity_ids(conn)
    if stats["dangling_after"]:
        raise RuntimeError(f"Dangling entity_id references detected after Drop 218 Part A: {stats['dangling_after']}")
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Remove u9468/u9404 form_15 annotation-appendix rows from base.db.")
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
        res = apply_drop218_f15(conn, execute=execute)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
