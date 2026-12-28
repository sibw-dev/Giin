# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 208 Part A cleansing rules and hardened match_unique_catalog_org guards."""

from __future__ import annotations

from collections import defaultdict
import unittest

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.reocr_p5_unlisted_high_value import match_unique_catalog_org


class TestDrop208PartAGuards(unittest.TestCase):
    def _build_maps(self, names: list[str]):
        exact = defaultdict(set)
        pref = []
        for nm in names:
            for k in extract_political_org_reconcile_keys(nm):
                exact[k].add(nm)
                if len(k) >= 9:
                    pref.append((k, "00", nm))
        return exact, pref

    def test_numeral_prolonged_mark_is_preserved_as_ichi(self):
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党千葉県第十ー選挙区支部", collapse_spaces=True),
            "自由民主党千葉県第十一選挙区支部",
        )
        exact, pref = self._build_maps([
            "自由民主党千葉県第十選挙区支部",
            "自由民主党千葉県第十一選挙区支部",
        ])
        hit = match_unique_catalog_org(
            "自由民主党千葉県第十ー選挙区支 千葉県茂原市木崎284-10",
            exact,
            pref,
        )
        # Must NOT mis-map 第十ー (11th) to 第十選挙区支部
        self.assertNotEqual(hit, "自由民主党千葉県第十選挙区支部")
        self.assertEqual(hit, "自由民主党千葉県第十一選挙区支部")

    def test_rengo_jin_tail_repaired_to_kai(self):
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党香川県支部連合 人", collapse_spaces=True),
            "自由民主党香川県支部連合会",
        )

    def test_complete_org_never_hijacked_to_sub_branch(self):
        exact, pref = self._build_maps([
            "自由民主党東日本ときわ会茨城県支部",
            "いんどう周作後援会中国地方本部",
            "自由民主党鹿児島県衆議院比例区第一支部",
        ])
        self.assertIsNone(match_unique_catalog_org("自由民主党東日本ときわ会", exact, pref))
        self.assertIsNone(match_unique_catalog_org("いんどう周作後援会", exact, pref))
        self.assertIsNone(match_unique_catalog_org("自由民主党鹿児島県衆議院", exact, pref))

    def test_genuine_right_truncation_still_matches(self):
        exact, pref = self._build_maps([
            "自由民主党三重県三重郡第一支部",
            "自由民主党鹿児島県支部連合会",
            "自由民主党栃木県郵政政治連盟支部",
            "千葉から日本を元気にする会",
        ])
        self.assertEqual(
            match_unique_catalog_org("自由民主党三重県三重郡第一支", exact, pref),
            "自由民主党三重県三重郡第一支部",
        )
        self.assertEqual(
            match_unique_catalog_org("自由民主党鹿児島県支部", exact, pref),
            "自由民主党鹿児島県支部連合会",
        )
        self.assertEqual(
            match_unique_catalog_org("自由民主党栃木県郵政政治連盟", exact, pref),
            "自由民主党栃木県郵政政治連盟支部",
        )
        self.assertEqual(
            match_unique_catalog_org("千葉から日本を元気にする", exact, pref),
            "千葉から日本を元気にする会",
        )


if __name__ == "__main__":
    unittest.main()
