# -*- coding: utf-8 -*-
"""Unit tests for Drop 221 Shift-Left rules and idempotent repair script."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import is_subtotal_leak_name, repair_political_org_ocr_misreads
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.apply_drop221_outliers_and_p5 import apply_drop221


class TestDrop221OutliersAndP5(unittest.TestCase):
    def test_shift_left_rules(self) -> None:
        self.assertTrue(is_subtotal_leak_name("(計) (計)"))
        self.assertTrue(is_subtotal_leak_name("〃 (計)"))
        self.assertTrue(is_subtotal_leak_name("（計）（計）"))
        self.assertFalse(is_subtotal_leak_name("会計事務所"))
        self.assertEqual(
            repair_political_org_ocr_misreads("氏王社会主義にもとづく未来をつくる会"),
            "民主社会主義にもとづく未来をつくる会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日本維新の会議院沖縄県第2選挙区支部"),
            "日本維新の会衆議院沖縄県第2選挙区支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("参政党束京第6支部"),
            "参政党東京第6支部",
        )
        k_okinawa_hq = extract_political_org_reconcile_keys("日本維新の会沖縄県総支部")
        k_okinawa_alias = extract_political_org_reconcile_keys("おきなわ維新の会")
        self.assertTrue(k_okinawa_hq & k_okinawa_alias)

    def test_apply_drop221_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            vis_dir = td_path / "vis"
            vis_dir.mkdir()
            (vis_dir / "results_s1.json").write_text(
                json.dumps(
                    [
                        {
                            "tbl": "form_15",
                            "id": 100,
                            "action": "fix_both",
                            "printed_name": "株式会社東海共同印刷",
                            "printed_amount": 379500,
                            "printed_date": "R7/9/4",
                        },
                        {
                            "tbl": "form_05",
                            "id": 200,
                            "action": "reclassify_subtotal",
                            "printed_amount": 104973083,
                        },
                        {
                            "tbl": "form_15",
                            "id": 300,
                            "action": "delete_noise",
                        },
                        {
                            "tbl": "form_07",
                            "id": 400,
                            "action": "split",
                            "split_rows": [
                                {"payee_name_raw": "株式会社安部工務店", "amount": 20000, "date_str": "R6/10/2", "address_raw": "北九州市"},
                                {"payee_name_raw": "株式会社安部工務店", "amount": 20000, "date_str": "R6/11/1", "address_raw": "北九州市"},
                            ],
                        },
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            db_path = td_path / "base.db"
            conn = sqlite3.connect(str(db_path))
            try:
                conn.executescript(
                    """
                    CREATE TABLE entities (entity_id TEXT PRIMARY KEY, status TEXT CHECK (status IN ('active', 'merged')), merged_into_id TEXT);
                    CREATE TABLE entity_clusters (entity_id TEXT PRIMARY KEY, unique_entity_id TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
                    CREATE TABLE unique_entity_redirects (old_unique_entity_id TEXT PRIMARY KEY, new_unique_entity_id TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', merged_at TEXT NOT NULL);
                    CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, org_entity_id TEXT, org_name_listed TEXT);
                    CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_kind TEXT, grantor_name_raw TEXT, amount INTEGER, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, job_id INTEGER, page_no INTEGER, row_index INTEGER, confidence REAL, raw_text TEXT, extracted_at TEXT, row_kind TEXT, donor_category TEXT, donor_name_raw TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, job_id INTEGER, page_no INTEGER, row_index INTEGER, confidence REAL, raw_text TEXT, extracted_at TEXT, row_kind TEXT, item_category TEXT, sub_category TEXT, purpose_raw TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, payee_name_raw TEXT, address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    INSERT INTO entities VALUES ('E_PHANTOM', 'active', '');
                    INSERT INTO entity_clusters VALUES ('E_PHANTOM', 'E_PHANTOM', 'init', '2026-12-12T00:00:00Z');
                    INSERT INTO form_15_political_expenses VALUES (100, 1, 1, 1, 1, 0, 0.5, 'r', 'ts', 'detail', '政治活動費', '', 'p', 379500794, '', '', NULL, '', '', '', NULL);
                    INSERT INTO form_05_grant_income VALUES (200, 2, 2, 1, 'detail', NULL, 104973083, '', '', NULL);
                    INSERT INTO form_15_political_expenses VALUES (300, 3, 3, 1, 1, 0, 0.5, 'r', 'ts', 'detail', '組織活動費', '', 'p', 100101010, '', '', 'garbage', '', 'garbage', 'garbage', 'E_PHANTOM');
                    INSERT INTO form_07_donations VALUES (400, 4, 4, 1, 70, 0, 0.5, 'r', 'ts', 'detail', '法人', '株式会社', 200002000, '', '', '', '株式会社', '株式会社', NULL);
                    """
                )
                conn.commit()

                st_dry = apply_drop221(conn, visual_dir=vis_dir, execute=False)
                self.assertEqual(st_dry["updates_planned"], 1)
                self.assertEqual(st_dry["reclassifies_planned"], 1)
                self.assertEqual(st_dry["deletes_planned"], 1)
                self.assertEqual(st_dry["splits_planned"], 1)

                st_exec = apply_drop221(conn, visual_dir=vis_dir, execute=True)
                self.assertEqual(st_exec["updates_applied"], 1)
                self.assertEqual(st_exec["reclassifies_applied"], 1)
                self.assertEqual(st_exec["deletes_applied"], 1)
                self.assertEqual(st_exec["splits_applied"], 1)
                self.assertEqual(st_exec["deleted_zero_ref_entities"], 1)
                self.assertEqual(st_exec["dangling_after"], {})
                self.assertEqual(conn.execute("SELECT amount, date_iso FROM form_15_political_expenses WHERE id=100").fetchone(), (379500, "2025-09-04"))
                self.assertEqual(conn.execute("SELECT row_kind FROM form_05_grant_income WHERE id=200").fetchone()[0], "page_subtotal")
                self.assertEqual(conn.execute("SELECT SUM(amount) FROM form_07_donations WHERE report_uid=4").fetchone()[0], 40000)
                self.assertIsNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='E_PHANTOM'").fetchone())

                st_idem = apply_drop221(conn, visual_dir=vis_dir, execute=True)
                self.assertEqual(st_idem["updates_applied"], 0)
                self.assertEqual(st_idem["reclassifies_applied"], 0)
                self.assertEqual(st_idem["deletes_applied"], 0)
                self.assertEqual(st_idem["splits_applied"], 0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
