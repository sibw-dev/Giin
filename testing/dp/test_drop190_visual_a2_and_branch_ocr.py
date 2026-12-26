# -*- coding: utf-8 -*-
"""Unit tests for Drop 190: branch OCR rules, Yamaguchi typos, and 彩耀/彩燿 reconcile normalization."""

from __future__ import annotations

import unittest

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from pipeline.org_matching import build_political_org_reconcile_key, normalize_political_org_ocr_name


class Drop190BranchOcrAndReconcileTest(unittest.TestCase):
    def test_yamaguchi_and_branch_ocr_repairs(self) -> None:
        cases = [
            ("巨庄民主党山口県周南市第一支部", "自由民主党山口県周南市第一支部"),
            ("自在民主党山口県下関市第九支部", "自由民主党山口県下関市第九支部"),
            ("自庄民主党山口県防府市第一支部", "自由民主党山口県防府市第一支部"),
            ("自由民主党山口県周西市第二支部", "自由民主党山口県周南市第二支部"),
            ("巨由民主党山口県周南市第一支部", "自由民主党山口県周南市第一支部"),
            ("自臼民主党山口県山陽ハ野田行第一支部", "自由民主党山口県山陽小野田市第一支部"),
            ("巨民主党山口県周區市第二支部", "自由民主党山口県周南市第二支部"),
            ("自主民主党山口県岩玉市第匹支部", "自由民主党山口県岩国市第四支部"),
            ("自由民主党山口県岩国市第匹支部", "自由民主党山口県岩国市第四支部"),
            ("自民主党山口県岩目市第四支部", "自由民主党山口県岩国市第四支部"),
            ("由民主党広島県第一選挙区支部", "自由民主党広島県第一選挙区支部"),
            ("自由民主党熊本県第工選挙区支部", "自由民主党熊本県第一選挙区支部"),
            ("自由民主党熊木県第二選挙区支部", "自由民主党熊本県第二選挙区支部"),
            ("自由民主党烏取県第一選挙区支部", "自由民主党鳥取県第一選挙区支部"),
        ]
        for raw, expected in cases:
            self.assertEqual(repair_political_org_ocr_misreads(raw, collapse_spaces=True), expected, raw)

    def test_place_name_protection_preserved(self) -> None:
        # Ensure bare 目田/白山 real place names stay intact
        self.assertEqual(repair_political_org_ocr_misreads("大分県目田市後援会", collapse_spaces=True), "大分県目田市後援会")

    def test_kokumin_seiji_kyokai_unification_preserved(self) -> None:
        self.assertEqual(normalize_political_org_ocr_name("国民政治協会福岡県支部"), "一般財団法人国民政治協会")
        self.assertEqual(normalize_political_org_ocr_name("一般財団法人国民政治協会兵庫"), "一般財団法人国民政治協会")

    def test_saiyokai_kanji_and_bracket_normalization(self) -> None:
        from pipeline.org_matching import clean_listed_org_name
        k1 = build_political_org_reconcile_key("野村哲郎後援会「彩燿会」")
        k2 = build_political_org_reconcile_key("野村哲郎後援会「彩耀会")
        self.assertEqual(k1, k2)
        self.assertEqual(clean_listed_org_name("1おきなわ維新の会"), "おきなわ維新の会")
        self.assertEqual(clean_listed_org_name("12大阪維新の会"), "大阪維新の会")


if __name__ == "__main__":
    unittest.main()
