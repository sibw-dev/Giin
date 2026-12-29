# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 215 entity #157 registration and dangling audit."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.apply_drop215_entity_157 import (
    OLD_UNIDENTIFIED_EID,
    TARGET_CORP_NUMBER,
    apply_entity_157,
    audit_dangling_form_entity_ids,
    lookup_nta_corp,
)


def _init_base_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE entities (
            entity_id TEXT PRIMARY KEY,
            entity_type TEXT NOT NULL CHECK (
                entity_type IN ('corporation', 'political_org', 'unidentified_corp', 'politician', 'individual', 'party')
            ),
            canonical_name TEXT NOT NULL,
            entity_key TEXT NOT NULL DEFAULT '',
            prefecture TEXT NOT NULL DEFAULT '',
            pref_code TEXT NOT NULL DEFAULT '00',
            occupation TEXT NOT NULL DEFAULT '',
            diet_member_id TEXT DEFAULT '',
            corporate_number TEXT DEFAULT '',
            private_address_key TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'merged')),
            merged_into_id TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE entity_clusters (
            entity_id TEXT PRIMARY KEY,
            unique_entity_id TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE unique_entity_redirects (
            old_unique_entity_id TEXT PRIMARY KEY,
            new_unique_entity_id TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            merged_at TEXT NOT NULL
        );
        CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE form_11_party_payments (id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE form_14_ordinary_expenses (id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE form_16_grants_detail (id INTEGER PRIMARY KEY, entity_id TEXT);
        """
    )
    conn.execute(
        """
        INSERT INTO entities VALUES (
            ?, 'unidentified_corp', '株式会社アイ ティ スカイ', '株式会社アイティスカイ',
            '千葉県', '12', '', '', '', '千葉県流山市西初石4-1411-56', 'active', '',
            '2026-12-09T00:00:00Z', '2026-12-09T00:00:00Z'
        )
        """,
        (OLD_UNIDENTIFIED_EID,),
    )
    conn.execute(
        "INSERT INTO entity_clusters VALUES (?, ?, 'sync_initial', '2026-12-09T00:00:00Z')",
        (OLD_UNIDENTIFIED_EID, OLD_UNIDENTIFIED_EID),
    )
    for i in range(12):
        conn.execute("INSERT INTO form_07_donations (id, entity_id) VALUES (?, ?)", (i + 1, TARGET_CORP_NUMBER))
    conn.commit()


def _init_nta_db(path: Path, *, close_date: str = "") -> None:
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE nta_corporations (
            corporate_number TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            entity_key TEXT NOT NULL,
            kind TEXT,
            prefecture TEXT,
            city TEXT,
            street TEXT,
            post_code TEXT,
            close_date TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO nta_corporations VALUES (?, ?, ?, '301', '千葉県', '流山市', '西初石４丁目１４１１番地の５', '2700121', ?)",
        (TARGET_CORP_NUMBER, "株式会社アイ・ティ・スカイ", "株式会社アイ・ティ・スカイ", close_date),
    )
    conn.commit()
    conn.close()


class TestDrop215Entity157(unittest.TestCase):
    def test_lookup_fail_fast_on_missing_or_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            nta_path = Path(td) / "nta.db"
            _init_nta_db(nta_path, close_date="")
            row = lookup_nta_corp(nta_path, TARGET_CORP_NUMBER)
            self.assertEqual(row["corporate_number"], TARGET_CORP_NUMBER)
            self.assertEqual(row["prefecture"], "千葉県")

            with self.assertRaises(RuntimeError):
                lookup_nta_corp(nta_path, "9999999999999")

            closed_path = Path(td) / "nta_closed.db"
            _init_nta_db(closed_path, close_date="2025-01-01")
            with self.assertRaises(RuntimeError):
                lookup_nta_corp(closed_path, TARGET_CORP_NUMBER)

    def test_apply_idempotent_merge_and_clears_dangling(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            nta_path = Path(td) / "nta.db"
            _init_nta_db(nta_path)
            nta_row = lookup_nta_corp(nta_path, TARGET_CORP_NUMBER)

            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            try:
                _init_base_schema(conn)
                self.assertEqual(
                    audit_dangling_form_entity_ids(conn),
                    {"form_07_donations": [(TARGET_CORP_NUMBER, 12)]},
                )

                dry = apply_entity_157(conn, nta_row, apply=False)
                self.assertEqual(dry["dangling_before"], {"form_07_donations": [(TARGET_CORP_NUMBER, 12)]})
                self.assertIsNone(
                    conn.execute("SELECT entity_id FROM entities WHERE entity_id=?", (TARGET_CORP_NUMBER,)).fetchone()
                )

                res1 = apply_entity_157(conn, nta_row, apply=True)
                self.assertEqual(res1["dangling_after"], {})
                self.assertTrue(res1["cluster_merged"])
                self.assertTrue(res1["redirect_registered"])

                # Second run must be idempotent
                res2 = apply_entity_157(conn, nta_row, apply=True)
                self.assertEqual(res2["dangling_before"], {})
                self.assertEqual(res2["dangling_after"], {})
                self.assertTrue(res2["new_entity_already_present"])

                new_ent = conn.execute("SELECT * FROM entities WHERE entity_id=?", (TARGET_CORP_NUMBER,)).fetchone()
                old_ent = conn.execute("SELECT * FROM entities WHERE entity_id=?", (OLD_UNIDENTIFIED_EID,)).fetchone()
                self.assertEqual(new_ent["entity_type"], "corporation")
                self.assertEqual(new_ent["status"], "active")
                self.assertEqual(new_ent["pref_code"], "12")
                self.assertEqual(new_ent["canonical_name"], "株式会社アイ・ティ・スカイ")
                self.assertEqual(old_ent["status"], "merged")
                self.assertEqual(old_ent["merged_into_id"], TARGET_CORP_NUMBER)

                cl_new = conn.execute("SELECT unique_entity_id FROM entity_clusters WHERE entity_id=?", (TARGET_CORP_NUMBER,)).fetchone()
                cl_old = conn.execute("SELECT unique_entity_id, reason FROM entity_clusters WHERE entity_id=?", (OLD_UNIDENTIFIED_EID,)).fetchone()
                self.assertEqual(cl_new["unique_entity_id"], TARGET_CORP_NUMBER)
                self.assertEqual(cl_old["unique_entity_id"], TARGET_CORP_NUMBER)
                self.assertEqual(cl_old["reason"], "sync_merged")

                redir = conn.execute("SELECT new_unique_entity_id, reason FROM unique_entity_redirects WHERE old_unique_entity_id=?", (OLD_UNIDENTIFIED_EID,)).fetchone()
                self.assertEqual(redir["new_unique_entity_id"], TARGET_CORP_NUMBER)
                self.assertEqual(redir["reason"], "corporate_number_resolved")
            finally:
                conn.close()

    def test_dangling_detector_catches_other_form_tables(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            _init_base_schema(conn)
            conn.execute("INSERT INTO form_15_political_expenses (id, entity_id) VALUES (1, '9999999999999')")
            dangling = audit_dangling_form_entity_ids(conn)
            self.assertIn("form_07_donations", dangling)
            self.assertEqual(dangling["form_15_political_expenses"], [("9999999999999", 1)])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
