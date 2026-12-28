# -*- coding: utf-8 -*-
"""Drop 207 offline unit tests: ±7-day lag reconciliation & unique normalized office-address anchor."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.core_etl import reconcile_inter_org_transfers_by_date_amount


def _make_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE entities (
            entity_id TEXT PRIMARY KEY,
            entity_type TEXT,
            canonical_name TEXT
        );
        CREATE TABLE entity_clusters (
            entity_id TEXT PRIMARY KEY,
            unique_entity_id TEXT,
            reason TEXT,
            updated_at TEXT
        );
        CREATE TABLE unique_entity_redirects (
            old_unique_entity_id TEXT PRIMARY KEY,
            new_unique_entity_id TEXT,
            reason TEXT,
            merged_at TEXT
        );
        CREATE TABLE core_organizations (
            entity_id TEXT PRIMARY KEY,
            org_name TEXT,
            pref_code TEXT,
            representative_name TEXT,
            treasurer_name TEXT
        );
        CREATE TABLE core_politicians (entity_id TEXT PRIMARY KEY);
        CREATE TABLE core_parties (entity_id TEXT PRIMARY KEY);
        CREATE TABLE core_reports (
            report_uid INTEGER PRIMARY KEY,
            org_entity_id TEXT,
            fiscal_year TEXT
        );
        CREATE TABLE form_01_cover (
            report_uid INTEGER PRIMARY KEY,
            cleaned_office_address TEXT,
            office_address_raw TEXT
        );
        CREATE TABLE core_income_lines (
            line_uid TEXT PRIMARY KEY,
            report_uid INTEGER,
            form_no INTEGER,
            donor_entity_id TEXT,
            donor_type TEXT,
            payer_name TEXT,
            office_address TEXT,
            payer_address TEXT,
            amount INTEGER,
            transaction_date TEXT,
            is_other_aggregate INTEGER DEFAULT 0
        );
        CREATE TABLE core_expense_lines (
            line_uid TEXT PRIMARY KEY,
            report_uid INTEGER,
            form_no INTEGER,
            category TEXT,
            recipient_org_entity_id TEXT,
            payee_entity_id TEXT,
            recipient_type TEXT,
            payee_name TEXT,
            office_address TEXT,
            payee_address TEXT,
            amount INTEGER,
            transaction_date TEXT,
            is_other_aggregate INTEGER DEFAULT 0
        );
        """
    )


class TestDrop207MultifactorReconcile(unittest.TestCase):
    def test_lag_7d_unique_match_and_guards(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            _make_schema(conn)
            conn.executemany(
                "INSERT INTO core_organizations VALUES (?, ?, ?, ?, ?)",
                [
                    ("D000000000001", "自由民主党本部", "00", "石破茂", "森山裕"),
                    ("D000000000002", "自由民主党千葉県第三選挙区支部", "12", "松野博一", "山田太郎"),
                    ("D000000000003", "自由民主党埼玉県第一選挙区支部", "11", "村井英樹", "鈴木花子"),
                    ("D000000000004", "自由民主党埼玉県第二選挙区支部", "11", "新藤義孝", "佐藤一郎"),
                ],
            )
            conn.executemany(
                "INSERT INTO core_reports VALUES (?, ?, 'R7')",
                [(1, "D000000000001"), (2, "D000000000002"), (3, "D000000000003"), (4, "D000000000004")],
            )
            # Case 1: 3-day bank transfer lag (unique candidate) -> SHOULD MATCH
            conn.execute(
                "INSERT INTO core_income_lines VALUES ('i1', 2, 5, 'D000000000001', '政治団体', '自由民主党本部', '', '', 1000000, '2025-04-04', 0)"
            )
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('e1', 1, 15, '寄附・交付金', 'D000000090001', 'D000000090001', '政治団体', '自由民主党千葉県第三選', '', '', 1000000, '2025-04-01', 0)"
            )
            # Case 2: 8-day lag -> MUST REJECT
            conn.execute(
                "INSERT INTO core_income_lines VALUES ('i2', 2, 5, 'D000000000001', '政治団体', '自由民主党本部', '', '', 2000000, '2025-04-09', 0)"
            )
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('e2', 1, 15, '寄附・交付金', 'D000000090002', 'D000000090002', '政治団体', '自由民主党千葉県第三選', '', '', 2000000, '2025-04-01', 0)"
            )
            # Case 3: Ambiguous 2 candidates within ±7d -> MUST REJECT
            conn.execute(
                "INSERT INTO core_income_lines VALUES ('i3', 3, 5, 'D000000000001', '政治団体', '自由民主党本部', '', '', 3000000, '2025-05-03', 0)"
            )
            conn.execute(
                "INSERT INTO core_income_lines VALUES ('i4', 4, 5, 'D000000000001', '政治団体', '自由民主党本部', '', '', 3000000, '2025-05-04', 0)"
            )
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('e3', 1, 15, '寄附・交付金', 'D000000090003', 'D000000090003', '政治団体', '自由民主党埼玉県選', '', '', 3000000, '2025-05-01', 0)"
            )
            # Case 4: Ordinal conflict within ±7d -> MUST REJECT
            conn.execute(
                "INSERT INTO core_income_lines VALUES ('i5', 3, 5, 'D000000000001', '政治団体', '自由民主党本部', '', '', 4000000, '2025-06-03', 0)"
            )
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('e4', 1, 15, '寄附・交付金', 'D000000090004', 'D000000090004', '政治団体', '自由民主党埼玉県第2選挙区支部', '', '', 4000000, '2025-06-01', 0)"
            )
            st = reconcile_inter_org_transfers_by_date_amount(conn, fiscal_year="R7", muni_full=set())
            self.assertEqual(st["layer2a_lag_lines_fixed"], 1)
            self.assertEqual(
                conn.execute("SELECT recipient_org_entity_id, payee_name FROM core_expense_lines WHERE line_uid='e1'").fetchone(),
                ("D000000000002", "自由民主党千葉県第三選挙区支部"),
            )
            for unchanged in ("e2", "e3", "e4"):
                eid = conn.execute("SELECT recipient_org_entity_id FROM core_expense_lines WHERE line_uid=?", (unchanged,)).fetchone()[0]
                self.assertTrue(eid.startswith("D000000090"), f"{unchanged} must stay unchanged, got {eid}")
            # Verify redirect reason
            rsn = conn.execute("SELECT reason FROM unique_entity_redirects WHERE old_unique_entity_id='D000000090001'").fetchone()[0]
            self.assertEqual(rsn, "inter_org_date_lag_reconcile")
        finally:
            conn.close()

    def test_unique_address_anchor_and_shared_building_exclusion(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            _make_schema(conn)
            conn.executemany(
                "INSERT INTO core_organizations VALUES (?, ?, ?, ?, ?)",
                [
                    ("D000000000010", "自由民主党本部", "00", "石破茂", "森山裕"),
                    ("D000000000011", "自由民主党香川県参議院選挙区第二支部", "37", "磯崎仁彦", "久保純子"),
                    ("D000000000012", "自由民主党東京都第一支部", "13", "甲野", "乙野"),
                    ("D000000000013", "自由民主党東京都第二支部", "13", "丙野", "丁野"),
                ],
            )
            conn.executemany(
                "INSERT INTO core_reports VALUES (?, ?, 'R7')",
                [(10, "D000000000010"), (11, "D000000000011"), (12, "D000000000012"), (13, "D000000000013")],
            )
            conn.executemany(
                "INSERT INTO form_01_cover VALUES (?, ?, ?)",
                [
                    (11, "香川県高松市藤塚町1-11-22", ""),
                    (12, "東京都千代田区永田町1-11-23", ""),
                    (13, "東京都千代田区永田町1-11-23", ""),  # Shared building!
                ],
            )
            # Case 1: Unique address + OCR-truncated branch name (missing date!) -> SHOULD MATCH
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('ea1', 10, 15, '寄附・交付金', 'D000000091001', 'D000000091001', '政治団体', '自由民主党香川県参議院選挙区第二', '香川県高松市藤塚町1丁目11番22号', '', 500000, '', 0)"
            )
            # Case 2: Shared building address (org 12 & 13) -> MUST SKIP
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('ea2', 10, 15, '寄附・交付金', 'D000000091002', 'D000000091002', '政治団体', '自由民主党東京都第1支', '東京都千代田区永田町1-11-23', '', 500000, '', 0)"
            )
            # Case 3: City-only address without digits -> MUST SKIP
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('ea3', 10, 15, '寄附・交付金', 'D000000091003', 'D000000091003', '政治団体', '自由民主党香川県参議院選挙区第二', '香川県高松市藤塚町', '', 500000, '', 0)"
            )
            # Case 4: Unique address but party conflict -> MUST REJECT
            conn.execute(
                "INSERT INTO core_expense_lines VALUES ('ea4', 10, 15, '寄附・交付金', 'D000000091004', 'D000000091004', '政治団体', '立憲民主党香川県参議院選挙区第二', '香川県高松市藤塚町1-11-22', '', 500000, '', 0)"
            )
            st = reconcile_inter_org_transfers_by_date_amount(conn, fiscal_year="R7", muni_full=set())
            self.assertEqual(st["layer2c_addr_lines_fixed"], 1)
            self.assertEqual(
                conn.execute("SELECT recipient_org_entity_id, payee_name FROM core_expense_lines WHERE line_uid='ea1'").fetchone(),
                ("D000000000011", "自由民主党香川県参議院選挙区第二支部"),
            )
            for unchanged in ("ea2", "ea3", "ea4"):
                eid = conn.execute("SELECT recipient_org_entity_id FROM core_expense_lines WHERE line_uid=?", (unchanged,)).fetchone()[0]
                self.assertTrue(eid.startswith("D000000091"), f"{unchanged} must stay unchanged, got {eid}")
            rsn = conn.execute("SELECT reason FROM unique_entity_redirects WHERE old_unique_entity_id='D000000091001'").fetchone()[0]
            self.assertEqual(rsn, "inter_org_address_anchor_reconcile")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
