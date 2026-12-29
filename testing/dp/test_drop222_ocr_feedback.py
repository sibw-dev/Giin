# -*- coding: utf-8 -*-
"""Unit tests for Drop 222 Shift-Left OCR/subtotal rules and idempotent feedback repair script."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import is_subtotal_leak_name, repair_political_org_ocr_misreads
from scripts.apply_drop222_ocr_feedback import apply_drop222


class TestDrop222OcrFeedback(unittest.TestCase):
    def test_shift_left_rules(self) -> None:
        self.assertTrue(is_subtotal_leak_name("小の貝の小 4"))
        self.assertTrue(is_subtotal_leak_name("その他の奇 MI"))
        self.assertFalse(is_subtotal_leak_name("日本精神科病院政治連盟"))
        self.assertEqual(
            repair_political_org_ocr_misreads("VINTENEIIEESEEEIEITENEIIRESTE 野口みつあき後援会"),
            "野口みつあき後援会",
        )
        self.assertEqual(repair_political_org_ocr_misreads("阿部けいし後援会!"), "阿部けいし後援会")
        self.assertEqual(repair_political_org_ocr_misreads("ティク`レフォーラム"), "ティグレフォーラム")
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党大分野、支部連合会"),
            "自由民主党大分県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("南国民主党滋賀県第二選挙区支部"),
            "自由民主党滋賀県第二選挙区支部",
        )
        self.assertEqual(repair_political_org_ocr_misreads("自日党茨城"), "自民党茨城")
        self.assertEqual(repair_political_org_ocr_misreads("日本総新の会本部"), "日本維新の会本部")
        self.assertEqual(repair_political_org_ocr_misreads("日小維新の会本部"), "日本維新の会本部")

    def test_apply_drop222_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            res_json = td_path / "results.json"
            res_json.write_text(
                json.dumps(
                    [
                        {"tbl": "form_05", "id": 1, "action": "delete_noise"},
                        {
                            "tbl": "form_07",
                            "id": 2,
                            "action": "fix_both",
                            "printed_name": "からかみ会",
                            "printed_amount": 60000,
                            "printed_date": "R7/2/10",
                        },
                        {"tbl": "form_07", "id": 3, "action": "reclassify_subtotal", "printed_amount": 1760000},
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
                    CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_kind TEXT, grantor_name_raw TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, office_address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_kind TEXT, donor_name_raw TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                    INSERT INTO entities VALUES ('E_BAD', 'active', '');
                    INSERT INTO entity_clusters VALUES ('E_BAD', 'E_BAD', 'init', '2026-12-12T00:00:00Z');
                    INSERT INTO form_05_grant_income VALUES (1, 10, 1, 3, 'detail', 'J. 11 1', 100181, '', '', '', 'J. 11 1', 'J. 11 1', 'E_BAD');
                    INSERT INTO form_07_donations VALUES (2, 20, 2, 10, 'detail', 'からかみ会60,000', 1660, '', '', '', 'からかみ会60,000', 'からかみ会60,000', NULL);
                    INSERT INTO form_07_donations VALUES (3, 30, 3, 4, 'detail', '小の貝の小 4', 1000, '', '', '', '小の貝の小 4', '小の貝の小 4', NULL);
                    """
                )
                conn.commit()

                st_dry = apply_drop222(conn, results_json=res_json, execute=False)
                self.assertEqual(st_dry["updates_planned"], 1)
                self.assertEqual(st_dry["reclassifies_planned"], 1)
                self.assertEqual(st_dry["deletes_planned"], 1)

                st_exec = apply_drop222(conn, results_json=res_json, execute=True)
                self.assertEqual(st_exec["updates_applied"], 1)
                self.assertEqual(st_exec["reclassifies_applied"], 1)
                self.assertEqual(st_exec["deletes_applied"], 1)
                self.assertEqual(st_exec["deleted_zero_ref_entities"], 1)
                self.assertEqual(st_exec["dangling_after"], {})
                self.assertEqual(
                    conn.execute("SELECT donor_name_raw, amount, date_iso FROM form_07_donations WHERE id=2").fetchone(),
                    ("からかみ会", 60000, "2025-02-10"),
                )
                self.assertEqual(
                    conn.execute("SELECT row_kind, amount FROM form_07_donations WHERE id=3").fetchone(),
                    ("page_subtotal", 1760000),
                )
                self.assertIsNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='E_BAD'").fetchone())

                st_idem = apply_drop222(conn, results_json=res_json, execute=True)
                self.assertEqual(st_idem["updates_applied"], 0)
                self.assertEqual(st_idem["reclassifies_applied"], 0)
                self.assertEqual(st_idem["deletes_applied"], 0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
