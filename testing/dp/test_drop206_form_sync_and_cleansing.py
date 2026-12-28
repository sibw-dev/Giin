# -*- coding: utf-8 -*-
"""Drop 206 offline unit tests: SSoT OCR repairs, non-political org reclassification, and form_* sync (anti-boomerang)."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    repair_political_org_ocr_misreads,
)
from pipeline.donor_normalizer import normalize_org_or_corp_name
from scripts.reclean_p5_entities_l1 import sync_form_rows_for_entity_update


class TestDrop206SsoTAndFormSync(unittest.TestCase):
    def test_party_punctuation_kanji_and_tail_repairs(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("自由. 民主党新潟県参議院選挙区第二支部", collapse_spaces=True),
            "自由民主党新潟県参議院選挙区第二支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("立森民主党北海道参議院選挙区第2総支部", collapse_spaces=True),
            "立憲民主党北海道参議院選挙区第2総支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("立国民主党京都府第3区総支部", collapse_spaces=True),
            "立憲民主党京都府第3区総支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("総政党大阪第19支部", collapse_spaces=True),
            "参政党大阪第19支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("田民主党島根県連合会", collapse_spaces=True),
            "自由民主党島根県連合会",
        )

    def test_kouenkai_dash_terabe_ascii_and_repetition_repairs(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("神田潤―後援会", collapse_spaces=True),
            "神田潤一後援会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("ふかざわ陽―後援会", collapse_spaces=True),
            "ふかざわ陽一後援会",
        )
        # Protect katakana long vowel
        self.assertEqual(
            repair_political_org_ocr_misreads("スーパー後援会", collapse_spaces=True),
            "スーパー後援会",
        )
        # Protect real place name 大分県目田市
        self.assertIn("大分県目田市", repair_political_org_ocr_misreads("大分県目田市", collapse_spaces=True))
        self.assertEqual(
            repair_political_org_ocr_misreads("21世紀政策研究会オホーツク寺部", collapse_spaces=True),
            "21世紀政策研究会オホーツク支部",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("二宮ひろし後援会 State at in t 100", collapse_spaces=False),
            "二宮ひろし後援会",
        )
        repeated = "しツワーク尾辻かな子とレインボーネット尾辻かな子とレインボーネット尾辻かな子とレインボーネット尾辻かな子とレインボーネット"
        self.assertEqual(
            repair_political_org_ocr_misreads(repeated, collapse_spaces=True),
            "尾辻かな子とレインボーネット",
        )

    def test_donor_normalizer_triggers_ssot_repair(self) -> None:
        self.assertEqual(
            normalize_org_or_corp_name("神田潤―後援会", donor_type="法人その他の団体"),
            "神田潤一後援会",
        )
        self.assertEqual(
            normalize_org_or_corp_name("自由. 民主党新潟県参議院選挙区第二支部", donor_type="法人その他の団体"),
            "自由民主党新潟県参議院選挙区第二支部",
        )

    def test_non_political_corp_reclassification_and_protections(self) -> None:
        for nm in (
            "東京商工会議所",
            "〇〇町商工会",
            "〇〇労働組合",
            "〇〇農業協同組合",
            "〇〇青年会議所",
            "〇〇県医師会",
            "〇〇市薬剤師会",
            "〇〇PTA",
            "〇〇まつり実行委員会",
            "〇〇神社",
        ):
            self.assertTrue(is_explicit_non_political_corp_name(nm), f"Expected non-political: {nm}")
        for protected in (
            "全国商工政治連盟",
            "日本医師連盟",
            "日本薬剤師政治連盟",
            "自由民主党〇〇支部",
            "日本共産党〇〇地区委員会",
            "〇〇後援会",
            "一般財団法人国民政治協会",
            "〇〇医師会政治連盟",
            "〇〇商工会政治連盟",
            "〇〇労働組合政治団体",
            "三菱自工労組政治活動委員会",
            "九州電力労働組合政治活動委員会",
            "日本医療法人連盟",
            "川重グループ労働組合連合会政策実現推進委員会",
        ):
            self.assertFalse(is_explicit_non_political_corp_name(protected), f"Must stay protected: {protected}")

    def test_sync_form_rows_prevents_boomerang_and_clears_c2_eid(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(
                """
                CREATE TABLE form_07_donations (
                    id INTEGER PRIMARY KEY,
                    entity_id TEXT,
                    cleaned_name TEXT,
                    name_entity_key TEXT
                );
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY,
                    entity_id TEXT,
                    cleaned_name TEXT,
                    name_entity_key TEXT
                );
                INSERT INTO form_07_donations VALUES (1, 'D000000018305', '全国産一業的調査', '全国産一業的調査');
                INSERT INTO form_15_political_expenses VALUES (1, 'D000000017172', '北押主相撲部会', '北押主相撲部会');
                INSERT INTO form_15_political_expenses VALUES (2, 'D000000099999', '東京商工会議所', '東京商工会議所');
                """
            )
            cl = clean_name("全国商工政治連盟")
            n1 = sync_form_rows_for_entity_update(
                conn, "D000000018305", cl.cleaned_text, cl.entity_key, reclass_to_corp=False
            )
            self.assertEqual(n1, 1)
            row1 = conn.execute("SELECT entity_id, cleaned_name, name_entity_key FROM form_07_donations WHERE id=1").fetchone()
            self.assertEqual(row1, ("D000000018305", cl.cleaned_text, cl.entity_key))

            cl2 = clean_name("東京商工会議所")
            n2 = sync_form_rows_for_entity_update(
                conn, "D000000099999", cl2.cleaned_text, cl2.entity_key, reclass_to_corp=True
            )
            self.assertEqual(n2, 1)
            row2 = conn.execute("SELECT entity_id, cleaned_name FROM form_15_political_expenses WHERE id=2").fetchone()
            self.assertEqual(row2, (None, cl2.cleaned_text))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
