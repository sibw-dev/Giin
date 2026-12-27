# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 203 (CR-P5-02): L1 single-SSoT cleansing, matching, C1/C2 separation."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    is_local_assembly_group_name,
    is_non_entity_reference_name,
    repair_political_org_ocr_misreads,
)
from pipeline.org_matching import (
    build_political_org_reconcile_key,
    extract_political_org_reconcile_keys,
)
from scripts import reclean_p5_entities_l1 as reclean_mod


class TestDrop203CleansingRules(unittest.TestCase):
    def test_a1_garbage_and_pure_address_and_lead_dates(self) -> None:
        self.assertTrue(is_non_entity_reference_name("tat"))
        self.assertTrue(is_non_entity_reference_name("浜松市中央区広沢2-44-12"))
        self.assertTrue(is_non_entity_reference_name("静岡市葵区呉服町2-2-22"))
        self.assertFalse(is_non_entity_reference_name("自由民主党東京都支部連合会"))
        self.assertEqual(
            repair_political_org_ocr_misreads("R7/8/28 R7/9/26 21世紀政策研究会", collapse_spaces=True),
            "21世紀政策研究会",
        )

    def test_a4_and_a2_symbols_and_place_protection(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("日本共産尚東京都委員会", collapse_spaces=True),
            "日本共産党東京都委員会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日本共産学宮城道委員会", collapse_spaces=True),
            "日本共産党宮城県委員会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("幸福実現覚神奈川県本部", collapse_spaces=True),
            "幸福実現党神奈川県本部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由.民主覚神奈川県第十二選挙区支部", collapse_spaces=True),
            "自由民主党神奈川県第十二選挙区支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自民民主党東京都参議院比例区第五一八支部", collapse_spaces=True),
            "自由民主党東京都参議院比例区第五一八支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党に梨県参議院比例区第二十匹支部", collapse_spaces=True),
            "自由民主党山梨県参議院比例区第二十四支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自民党神奈川県横浜市港北区第五支部", collapse_spaces=True),
            "自由民主党神奈川県横浜市港北区第五支部",
        )
        self.assertEqual(repair_political_org_ocr_misreads("挙政党", collapse_spaces=True), "参政党")
        self.assertEqual(repair_political_org_ocr_misreads("労政党", collapse_spaces=True), "参政党")
        # Protect real place names!
        self.assertEqual(repair_political_org_ocr_misreads("大分県目田市", collapse_spaces=True), "大分県目田市")

    def test_d1_caucus_ishin_and_tail_noise(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("日本維新の会国会議員団ロナルヤハ人由業地主士", collapse_spaces=True),
            "日本維新の会国会議員団",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日本維新の会国会議員団口纸新の允弦防限安速学区符厂士", collapse_spaces=True),
            "日本維新の会国会議員団",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("兵庫維新の会ロートダ北の人血球映し町中竹1111---1", collapse_spaces=True),
            "兵庫維新の会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党鹿児島県支部連口耳", collapse_spaces=True),
            "自由民主党鹿児島県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党神奈川県支部連 AA 口耳", collapse_spaces=True),
            "自由民主党神奈川県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日本共産党中央委員会 198", collapse_spaces=True),
            "日本共産党中央委員会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("日本共産党南部地区額会", collapse_spaces=True),
            "日本共産党南部地区委員会",
        )
        self.assertEqual(clean_name("清和政策研究会ノ").cleaned_text, "清和政策研究会")
        self.assertEqual(repair_political_org_ocr_misreads("豊島税理十政治連盟", collapse_spaces=True), "豊島税理士政治連盟")

    def test_b2_b3_b4_titles_and_office_keys(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党茨城県看護連盟支部代表山本かほる", collapse_spaces=True),
            "自由民主党茨城県看護連盟支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("山東昭子選挙事務所」出納責任者西谷政春", collapse_spaces=True),
            "山東昭子選挙事務所",
        )
        self.assertEqual(
            build_political_org_reconcile_key("衆議院議員野中あつし君を育てる会事務局"),
            build_political_org_reconcile_key("野中あつし君を育てる会"),
        )
        self.assertEqual(
            build_political_org_reconcile_key("参政党本部事務局"),
            build_political_org_reconcile_key("参政党本部"),
        )
        self.assertEqual(
            build_political_org_reconcile_key("自由民主党千葉県茂原市第一支- 部事務局"),
            build_political_org_reconcile_key("自由民主党千葉県茂原市第一支部"),
        )
        fed_keys = extract_political_org_reconcile_keys("自由民主党島根県連合会")
        self.assertIn("自由民主党島根県支部連合会", fed_keys)

    def test_c1_local_assembly_and_c2_non_political(self) -> None:
        # C1: local assembly groups flagged, national diet caucus & party HQ protected
        self.assertTrue(is_local_assembly_group_name("日本共産党岡山県議会議員団"))
        self.assertTrue(is_local_assembly_group_name("日本共産党神戸市会議員団"))
        self.assertTrue(is_local_assembly_group_name("自民党山口県連政策研究議員連盟"))
        self.assertTrue(is_local_assembly_group_name("自由民主党政令指定都市市議会議員連盟"))
        self.assertFalse(is_local_assembly_group_name("日本維新の会国会議員団"))
        self.assertFalse(is_local_assembly_group_name("自由民主党"))
        # C2: neighborhood associations & faculty
        self.assertTrue(is_explicit_non_political_corp_name("立川市自治会連合会高松町支部"))
        self.assertTrue(is_explicit_non_political_corp_name("総務省為政学部"))
        self.assertFalse(is_explicit_non_political_corp_name("日本医師連盟"))
        self.assertFalse(is_explicit_non_political_corp_name("自由民主党東京都支部連合会"))

    def test_reclean_script_uses_unidentified_corp_check_constraint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
                CREATE TABLE entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT NOT NULL CHECK (entity_type IN ('corporation','political_org','unidentified_corp','politician','individual','party')),
                    canonical_name TEXT,
                    entity_key TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    updated_at TEXT
                );
                CREATE TABLE core_organizations (entity_id TEXT PRIMARY KEY);
                INSERT INTO entities VALUES
                    ('D1', 'political_org', '日本共産尚東京都委員会', '日本共産尚東京都委員会', 'active', ''),
                    ('D2', 'political_org', '立川市自治会連合会高松町支部', '立川市自治会連合会高松町支部', 'active', ''),
                    ('D3', 'political_org', '自由民主党東京都支部連合会', '自由民主党東京都支部連合会', 'active', '');
                INSERT INTO core_organizations VALUES ('D3');
                """
            )
            conn.commit()
            conn.close()
            stats = reclean_mod.reclean_entities(db, execute=True)
            self.assertEqual(stats["applied_names"], 1)
            self.assertEqual(stats["applied_c2"], 1)
            conn = sqlite3.connect(str(db))
            rows = dict(conn.execute("SELECT entity_id, (entity_type || '|' || canonical_name) FROM entities").fetchall())
            conn.close()
            self.assertEqual(rows["D1"], "political_org|日本共産党東京都委員会")
            self.assertEqual(rows["D2"], "unidentified_corp|立川市自治会連合会高松町支部")
            self.assertEqual(rows["D3"], "political_org|自由民主党東京都支部連合会")
