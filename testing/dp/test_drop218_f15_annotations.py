# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 218 Part A (u9468/u9404 form_15 annotation-appendix cleanup)."""

from __future__ import annotations

import sqlite3
import unittest

from scripts.apply_drop218_f15_annotations import apply_drop218_f15


class TestDrop218F15Annotations(unittest.TestCase):
    def _build_fixture(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            """
            CREATE TABLE entities (
                entity_id TEXT PRIMARY KEY,
                entity_type TEXT,
                canonical_name TEXT,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'merged'))
            );
            CREATE TABLE entity_clusters (
                entity_id TEXT PRIMARY KEY,
                unique_entity_id TEXT
            );
            CREATE TABLE unique_entity_redirects (
                old_unique_entity_id TEXT PRIMARY KEY,
                new_unique_entity_id TEXT
            );
            CREATE TABLE form_15_political_expenses (
                id INTEGER PRIMARY KEY,
                report_uid INTEGER,
                file_id INTEGER,
                page_no INTEGER,
                amount INTEGER,
                entity_id TEXT
            );
            CREATE TABLE form_16_grants_detail (
                id INTEGER PRIMARY KEY,
                report_uid INTEGER,
                file_id INTEGER,
                page_no INTEGER,
                amount INTEGER,
                entity_id TEXT
            );
            """
        )
        # Orphan entity (should be deleted)
        conn.execute("INSERT INTO entities VALUES ('D_ORPHAN', 'political_org', 'その15', 'active')")
        conn.execute("INSERT INTO entity_clusters VALUES ('D_ORPHAN', 'D_ORPHAN')")
        # Shared entity still referenced by a real row (must be kept)
        conn.execute("INSERT INTO entities VALUES ('D_SHARED', 'political_org', '参政党', 'active')")
        conn.execute("INSERT INTO entity_clusters VALUES ('D_SHARED', 'D_SHARED')")
        # Entity with redirect target (must be kept)
        conn.execute("INSERT INTO entities VALUES ('D_REDIR', 'political_org', 'その5', 'active')")
        conn.execute("INSERT INTO entity_clusters VALUES ('D_REDIR', 'D_REDIR')")
        conn.execute("INSERT INTO unique_entity_redirects VALUES ('D_OLD', 'D_REDIR')")

        # Target annotation rows
        conn.execute("INSERT INTO form_15_political_expenses VALUES (1, 9468, 9517, 47, 1385, 'D_ORPHAN')")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (2, 9468, 9517, 56, 66112121200, 'D_SHARED')")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (3, 9404, 9429, 139, 9, 'D_REDIR')")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (4, 9404, 9429, 148, 17, NULL)")

        # Non-target real rows (must be untouched)
        conn.execute("INSERT INTO form_15_political_expenses VALUES (10, 9468, 9517, 37, 11652500, 'D_SHARED')")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (11, 9404, 9429, 130, 500000, 'D_SHARED')")
        return conn

    def test_dry_run_execute_and_idempotency(self) -> None:
        conn = self._build_fixture()
        dry = apply_drop218_f15(conn, execute=False)
        self.assertEqual(dry["rows_to_delete"], 4)
        self.assertEqual(dry["rows_deleted"], 0)
        self.assertEqual(dry["by_report"]["u9468_f9517_p47_111"], 2)
        self.assertEqual(dry["by_report"]["u9404_f9429_p139_148"], 2)

        res = apply_drop218_f15(conn, execute=True)
        self.assertEqual(res["rows_deleted"], 4)
        self.assertEqual(res["deleted_zero_ref_entities"], 1)
        self.assertEqual(res["dangling_after"], {})

        # Non-target real rows preserved
        rem = conn.execute("SELECT id FROM form_15_political_expenses ORDER BY id").fetchall()
        self.assertEqual(rem, [(10,), (11,)])
        # Orphan deleted, shared & redirect-referenced preserved
        self.assertIsNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='D_ORPHAN'").fetchone())
        self.assertIsNone(conn.execute("SELECT 1 FROM entity_clusters WHERE entity_id='D_ORPHAN'").fetchone())
        self.assertIsNotNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='D_SHARED'").fetchone())
        self.assertIsNotNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='D_REDIR'").fetchone())

        # Idempotent re-run
        res2 = apply_drop218_f15(conn, execute=True)
        self.assertEqual(res2["rows_deleted"], 0)
        self.assertEqual(res2["deleted_zero_ref_entities"], 0)
        self.assertEqual(res2["dangling_after"], {})
        conn.close()


if __name__ == "__main__":
    unittest.main()
