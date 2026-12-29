# -*- coding: utf-8 -*-
"""Unit tests for Drop 220 Shift-Left OCR/reconcile rules and idempotent repair script."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.apply_drop220_inter_org_and_p5 import apply_drop220


class TestDrop220InterOrgAndP5(unittest.TestCase):
    def test_shift_left_party_ocr_and_jcp_pref_suffix_keys(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("自主民主党東京都参議院比例区第三十四支部"),
            "自由民主党東京都参議院比例区第三十四支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自田民主党東京都参議院比例区第二十支部"),
            "自由民主党東京都参議院比例区第二十支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民士党京都府参議院選挙区第四支部"),
            "自由民主党京都府参議院選挙区第四支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("立憲民主覚本部"),
            "立憲民主党本部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党宮城県衆議院比例又第一支部"),
            "自由民主党宮城県衆議院比例区第一支部",
        )
        k_with = extract_political_org_reconcile_keys("日本共産党埼玉県北部地区委員会")
        k_without = extract_political_org_reconcile_keys("日本共産党埼玉北部地区委員会")
        self.assertTrue(k_with & k_without)

    def test_apply_drop220_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            vis_dir = td_path / "vis"
            vis_dir.mkdir()
            (vis_dir / "results_grpA.json").write_text(
                json.dumps(
                    [
                        {
                            "tbl": "form_07",
                            "id": 10,
                            "report_uid": 9504,
                            "file_id": 1,
                            "page_no": 5,
                            "amount": 224215544,
                            "printed_name": "自由民主党愛知県衆議院比例区第一支部",
                            "action": "fix_name",
                        },
                        {
                            "tbl": "form_05",
                            "id": 20,
                            "report_uid": 8306,
                            "file_id": 2,
                            "page_no": 5,
                            "amount": 5000000,
                            "action": "delete_noise",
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
                    CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, grantor_name_raw TEXT, amount INTEGER, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, donor_name_raw TEXT, amount INTEGER, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, job_id INTEGER, page_no INTEGER, row_index INTEGER, confidence REAL, raw_text TEXT, extracted_at TEXT, row_kind TEXT, item_category TEXT, sub_category TEXT, purpose_raw TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, payee_name_raw TEXT, address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    INSERT INTO entities VALUES ('E_TARGET', 'active', ''), ('E_ORPHAN', 'active', ''), ('D000000001664', 'active', ''), ('D000000046175', 'active', '');
                    INSERT INTO entity_clusters VALUES ('E_ORPHAN', 'E_ORPHAN', 'sync_initial', '2026-12-12T00:00:00Z'), ('D000000001664', 'D000000001664', 'sync_initial', '2026-12-12T00:00:00Z');
                    INSERT INTO base_reports VALUES (22419, 'E_TARGET', '自由民主党愛知県衆議院比例区第一支部');
                    INSERT INTO form_07_donations VALUES (10, 9504, 1, 5, '森みのり', 224215544, '森みのり', '森みのり', 'E_ORPHAN');
                    INSERT INTO form_05_grant_income VALUES (20, 8306, 2, 5, '+A', 5000000, '+A', '+A', 'D000000001664');
                    INSERT INTO form_15_political_expenses VALUES (560777, 9468, 9516, 1, 80, 2, 0.5, 'raw', 'ts', 'detail', '政治活動費', '宣伝事業費', 'p', 1101001000, '', '', '10.00', '', '10.00', '10.00', NULL);
                    INSERT INTO form_15_political_expenses VALUES (512032, 692, 99, 1, 12, 0, 0.5, 'raw', 'ts', 'detail', '組織活動費', '', 'p', 5221009000, '', '', 'fused', '', 'fused', 'fused', NULL);
                    """
                )
                conn.commit()

                st_dry = apply_drop220(conn, visual_dir=vis_dir, execute=False)
                self.assertEqual(st_dry["updates_planned"], 1)
                self.assertEqual(st_dry["deletes_planned"], 2)
                self.assertEqual(st_dry["splits_planned"], 1)
                self.assertEqual(st_dry["merges_planned"], 1)

                st_exec = apply_drop220(conn, visual_dir=vis_dir, execute=True)
                self.assertEqual(st_exec["updates_applied"], 1)
                self.assertEqual(st_exec["deletes_applied"], 2)
                self.assertEqual(st_exec["splits_applied"], 1)
                self.assertEqual(st_exec["merges_applied"], 1)
                self.assertEqual(st_exec["deleted_zero_ref_entities"], 1)
                self.assertEqual(st_exec["dangling_after"], {})
                # Verify 3 split rows sum to 303,942
                split_sum = conn.execute("SELECT SUM(amount) FROM form_15_political_expenses WHERE report_uid=692").fetchone()[0]
                self.assertEqual(split_sum, 303_942)
                # Verify E_ORPHAN deleted & D000000001664 merged with merged_into_id
                self.assertIsNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='E_ORPHAN'").fetchone())
                merged_row = conn.execute("SELECT status, merged_into_id FROM entities WHERE entity_id='D000000001664'").fetchone()
                self.assertEqual(merged_row, ("merged", "D000000046175"))

                # Verify idempotency
                st_idem = apply_drop220(conn, visual_dir=vis_dir, execute=True)
                self.assertEqual(st_idem["updates_applied"], 0)
                self.assertEqual(st_idem["deletes_applied"], 0)
                self.assertEqual(st_idem["splits_applied"], 0)
                self.assertEqual(st_idem["merges_applied"], 0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
