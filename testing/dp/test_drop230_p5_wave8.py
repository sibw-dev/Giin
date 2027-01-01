# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 230 P5 Wave 8 Shift-Left cleansing rules & idempotent fixer."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.cleansing.name import (
    is_local_assembly_group_name,
    is_non_entity_reference_name,
    repair_political_org_ocr_misreads,
    split_trailing_address_from_name,
)
from scripts.apply_drop230_p5_wave8 import apply_drop230_wave8


class TestDrop230P5Wave8(unittest.TestCase):
    def test_pref_mokuto_to_honbu(self) -> None:
        self.assertEqual(repair_political_org_ocr_misreads("公明党長崎県木都"), "公明党長崎県本部")
        self.assertEqual(repair_political_org_ocr_misreads("自由民主党東京都木都"), "自由民主党東京都本部")
        self.assertEqual(repair_political_org_ocr_misreads("立憲民主党大阪府木都"), "立憲民主党大阪府本部")
        # Protect genuine unrelated names not ending with pref/party + 木都
        self.assertEqual(repair_political_org_ocr_misreads("木都建設株式会社"), "木都建設株式会社")

    def test_local_assembly_group_c1(self) -> None:
        self.assertTrue(is_local_assembly_group_name("自由民主党三市二町議員団"))
        self.assertTrue(is_local_assembly_group_name("兵庫県議会自由民主党議員団"))
        # False-positive guards: national Diet caucus, bare party, international/union leagues
        self.assertFalse(is_local_assembly_group_name("日本維新の会国会議員団"))
        self.assertFalse(is_local_assembly_group_name("自由民主党"))
        self.assertFalse(is_local_assembly_group_name("APPU日本議員団"))
        self.assertFalse(is_local_assembly_group_name("アジア・太平洋国会議員連合日本議員団"))
        self.assertFalse(is_local_assembly_group_name("連合北海道議員団会議"))

    def test_kaikei_sekininsha_and_year_fee_tail(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党宮城県参議院選挙区第二支部会計責任者畠山耕"),
            "自由民主党宮城県参議院選挙区第二支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("全国賃貸住宅経営者政治連盟2025 年令曹"),
            "全国賃貸住宅経営者政治連盟",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("全国賃貸住宅経営者政治連盟2025年会費"),
            "全国賃貸住宅経営者政治連盟",
        )

    def test_garbled_ldp_prefix_and_senkyoku(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("日出氏土兄福島県参議院選半区弟五支部"),
            "自由民主党福島県参議院選挙区第五支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日田氏土兄佐賀県参議院選学区弟二支部"),
            "自由民主党佐賀県参議院選挙区第二支部",
        )
        # Protect real place names containing 日田
        self.assertEqual(repair_political_org_ocr_misreads("大分県日田市"), "大分県日田市")
        self.assertEqual(repair_political_org_ocr_misreads("大分県目田市"), "大分県目田市")

    def test_split_trailing_address_with_roman_i(self) -> None:
        nm, addr = split_trailing_address_from_name("石塚慶地域活性化研究会 山形県鶴岡市新形町II-19")
        self.assertEqual(nm, "石塚慶地域活性化研究会")
        self.assertEqual(addr, "山形県鶴岡市新形町II-19")

    def test_non_entity_exact_garbage_with_false_positive_guards(self) -> None:
        self.assertTrue(is_non_entity_reference_name("rease"))
        self.assertFalse(is_non_entity_reference_name("Google LLC"))
        self.assertFalse(is_non_entity_reference_name("Apple Japan"))
        self.assertFalse(is_non_entity_reference_name("Microsoft"))
        self.assertFalse(is_non_entity_reference_name("Hotel New Otani"))

    def test_fixer_is_strictly_idempotent_on_fixture_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dbp = Path(td) / "base.db"
            conn = sqlite3.connect(str(dbp))
            conn.executescript("""
                CREATE TABLE entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT,
                    canonical_name TEXT,
                    entity_key TEXT,
                    prefecture TEXT,
                    pref_code TEXT,
                    occupation TEXT,
                    diet_member_id TEXT,
                    corporate_number TEXT,
                    private_address_key TEXT,
                    status TEXT,
                    merged_into_id TEXT,
                    created_at TEXT,
                    updated_at TEXT
                );
                CREATE TABLE entity_clusters (
                    entity_id TEXT PRIMARY KEY,
                    unique_entity_id TEXT,
                    reason TEXT,
                    updated_at TEXT
                );
                CREATE TABLE form_05_grant_income (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER,
                    grantor_name_raw TEXT, cleaned_name TEXT, name_entity_key TEXT,
                    office_address_raw TEXT, amount INTEGER, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_07_donations (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER,
                    donor_name_raw TEXT, cleaned_name TEXT, name_entity_key TEXT,
                    address_raw TEXT, amount INTEGER, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER,
                    payee_name_raw TEXT, cleaned_name TEXT, name_entity_key TEXT,
                    address_raw TEXT, amount INTEGER, entity_id TEXT
                );
                INSERT INTO entities VALUES ('D000000014740','political_org','公明党長崎県本部','公明党長崎県本部','長崎県','42','','','','','active','','t','t');
                INSERT INTO entities VALUES ('D000000055316','political_org','公明党長崎県木都','公明党長崎県木都','長崎県','42','','','','','active','','t','t');
                INSERT INTO entity_clusters VALUES ('D000000055316','D000000055316','initial','t');
                INSERT INTO form_15_political_expenses VALUES (589466,10136,12,'公明党長崎県木都','公明党長崎県木都','公明党長崎県木都','長崎市中町5-5',2025000,'D000000055316');

                INSERT INTO entities VALUES ('D000000007088','political_org','あべ俊子政策研究会','あべ俊子政策研究会','東京都','13','','','','','active','','t','t');
                INSERT INTO entities VALUES ('D000000054887','political_org','rease','rease','','00','','','','','active','','t','t');
                INSERT INTO entity_clusters VALUES ('D000000054887','D000000054887','initial','t');
                INSERT INTO form_07_donations VALUES (1089238,2698,4,'rease','rease','rease',NULL,10011000,'R7/10/20','D000000054887');
                INSERT INTO form_07_donations VALUES (1089239,2698,4,'その他の番附{','その他の番附{','その他の番附{',NULL,400000,NULL,NULL);
            """)
            conn.commit()
            conn.close()

            res_dry = apply_drop230_wave8(dbp, execute=False)
            self.assertEqual(res_dry["row_updates"], 2)
            self.assertEqual(res_dry["row_deletes"], 1)

            res1 = apply_drop230_wave8(dbp, execute=True)
            self.assertEqual(res1["row_updates"], 2)
            self.assertEqual(res1["row_deletes"], 1)
            self.assertEqual(res1["deleted_zero_ref_entities"], 2)
            self.assertEqual(res1["dangling_after"], {})

            res2 = apply_drop230_wave8(dbp, execute=False)
            self.assertEqual(res2["row_updates"], 0)
            self.assertEqual(res2["row_deletes"], 0)
            self.assertEqual(res2["entity_renames"], 0)
            self.assertEqual(res2["deleted_zero_ref_entities"], 0)
            self.assertEqual(res2["dangling_after"], {})


if __name__ == "__main__":
    unittest.main()
