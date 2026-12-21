# -*- coding: utf-8 -*-
"""Unit tests for pipeline/dining_venues.py."""

import json
import os
import sqlite3
import tempfile
import unittest

from pipeline.dining_venues import (
    _clean_venue_display_name,
    is_pure_restaurant_venue,
    normalize_venue_group_key,
    populate_public_dining_venues,
)


class TestDiningVenues(unittest.TestCase):
    def test_is_pure_restaurant_venue_filters_hotels_and_individuals(self) -> None:
        self.assertTrue(is_pure_restaurant_venue("株式会社新橋亭", "corporation"))
        self.assertTrue(is_pure_restaurant_venue("ざくろTBS店", "individual"))
        self.assertTrue(is_pure_restaurant_venue("赤坂維新號", "individual"))
        self.assertTrue(is_pure_restaurant_venue("うなぎ秋本", "unidentified_corp"))
        self.assertTrue(is_pure_restaurant_venue("個室会席北大路赤坂茶寮", "unidentified_corp"))

        self.assertFalse(is_pure_restaurant_venue("株式会社ホテルオークラ東京", "corporation"))
        self.assertFalse(is_pure_restaurant_venue("ザ・キャピトルホテル東急", "unidentified_corp"))
        self.assertFalse(is_pure_restaurant_venue("株式会社ニュー・オータニ", "corporation"))
        self.assertFalse(is_pure_restaurant_venue("株式会社ラムラ", "corporation"))
        self.assertFalse(is_pure_restaurant_venue("株式会社レパスト", "corporation"))
        self.assertFalse(is_pure_restaurant_venue("山田 太郎", "individual"))
        self.assertFalse(is_pure_restaurant_venue("株式会社ジェイアール東海ツアーズ", "corporation"))
        self.assertFalse(is_pure_restaurant_venue("政治資金団体テスト", "political_org"))

    def test_clean_venue_display_name_strips_corp_designations(self) -> None:
        self.assertEqual(_clean_venue_display_name("株式会社新橋亭"), "新橋亭")
        self.assertEqual(_clean_venue_display_name("有限会社山の茶屋"), "山の茶屋")
        self.assertEqual(_clean_venue_display_name("（株）赤坂維新號"), "赤坂維新號")
        self.assertEqual(_clean_venue_display_name("ラベットラダオチアイ 有限会社"), "ラベットラダオチアイ")
        self.assertEqual(_clean_venue_display_name("㈱テスト亭"), "テスト亭")
        self.assertEqual(_clean_venue_display_name("㈲テスト庵"), "テスト庵")
        self.assertEqual(_clean_venue_display_name("合同会社テスト軒"), "テスト軒")
        self.assertNotIn("株式会社", _clean_venue_display_name("株式会社松原屋"))
        self.assertNotIn("有限会社", _clean_venue_display_name("有限会社ラベットラダオチアイ"))

    def test_normalize_venue_group_key_merges_corp_suffix(self) -> None:
        self.assertEqual(
            normalize_venue_group_key("株式会社新橋亭", "東京都"),
            normalize_venue_group_key("新橋亭", "東京都"),
        )

    def test_populate_public_dining_venues(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_db = os.path.join(tmp, "base.db")
            pub_db = os.path.join(tmp, "public.db")

            bc = sqlite3.connect(base_db)
            bc.executescript(
                """
                CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT);
                CREATE TABLE core_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT);
                CREATE TABLE core_expense_lines (
                    report_uid INTEGER, payee_entity_id TEXT, payee_name TEXT,
                    payee_prefecture TEXT, payee_address TEXT, office_address TEXT,
                    amount INTEGER, purpose TEXT, sub_category TEXT, is_other_aggregate INTEGER
                );
                INSERT INTO entities VALUES ('U1', 'corporation'), ('U2', 'corporation'), ('P1', 'individual'), ('P2', 'individual');
                INSERT INTO core_reports VALUES (1, 'R7'), (2, 'R7');
                INSERT INTO core_expense_lines VALUES
                    (1, 'U1', '株式会社新橋亭', '東京都', '東京都港区新橋2-4-2', '', 120000, '会合費', '組織活動費', 0),
                    (2, 'U1', '新橋亭', '東京都', '東京都港区新橋2-4-2', '', 80000, '懇親会費', '組織活動費', 0),
                    (1, 'U2', 'ホテルオークラ東京', '東京都', '東京都港区虎ノ門2-10-4', '', 500000, '会合費', '組織活動費', 0),
                    (1, 'P1', 'ざくろTBS店', '東京都', '東京都港区赤坂5-3-1', '', 90000, '食事代', '組織活動費', 0),
                    (2, 'P1', 'ざくろTBS店', '東京都', '東京都港区赤坂5-3-1', '', 110000, '会食代', '組織活動費', 0),
                    (1, 'P2', '佐藤 健', '東京都', '東京都渋谷区1-1', '', 30000, '飲食代', '組織活動費', 0),
                    (1, 'U1', '株式会社新橋亭', '東京都', '東京都港区新橋2-4-2', '', 200000, '会合費', '政治資金パーティー開催事業費', 0);
                """
            )
            bc.commit()
            bc.close()

            dc = sqlite3.connect(pub_db)
            dc.executescript(
                """
                CREATE TABLE parties (unique_entity_id TEXT PRIMARY KEY, party_name TEXT);
                CREATE TABLE organizations (unique_entity_id TEXT PRIMARY KEY, org_name TEXT);
                CREATE TABLE org_party_links (org_unique_entity_id TEXT, party_unique_entity_id TEXT);
                CREATE TABLE reports (report_uid INTEGER PRIMARY KEY, org_unique_entity_id TEXT, fiscal_year TEXT, pdf_url TEXT);
                INSERT INTO parties VALUES ('PA', '自民'), ('PB', '立憲');
                INSERT INTO organizations VALUES ('OA', '団体A'), ('OB', '団体B');
                INSERT INTO org_party_links VALUES ('OA', 'PA'), ('OB', 'PB');
                INSERT INTO reports VALUES (1, 'OA', 'R7', 'https://example.com/a.pdf'), (2, 'OB', 'R7', 'https://example.com/b.pdf');
                """
            )
            try:
                cnt = populate_public_dining_venues(dc, base_db, fiscal_year="R7", enable_gsi=False)
                self.assertEqual(cnt, 2)
                rows = dc.execute(
                    "SELECT venue_name, org_count, tx_count, total_amount, avg_amount, top_parties_json "
                    "FROM dining_venues ORDER BY org_count DESC, total_amount DESC"
                ).fetchall()
                self.assertEqual(rows[0][0], "新橋亭")
                self.assertEqual(rows[0][1:5], (2, 2, 200000, 100000))
                self.assertEqual(len(json.loads(rows[0][5])), 2)
                self.assertEqual(rows[1][0], "ざくろTBS店")
                self.assertEqual(rows[1][1:4], (2, 2, 200000))
            finally:
                dc.close()


if __name__ == "__main__":
    unittest.main()
