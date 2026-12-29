# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 213 Shift-Left cleansing predicates & PDF URL fallback."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import (
    clean_name,
    is_non_entity_reference_name,
    is_subtotal_leak_name,
    strip_ocr_edge_symbols,
)


class TestDrop213CleansingPredicates(unittest.TestCase):
    def test_garbled_sonota_kifu_subtotal_leak(self) -> None:
        garbled = [
            "その他の寄のののの",
            "そ他寄の寄他寄",
            "その他の寄の寄は他寄",
            "その他の寄そのの他の附",
            "その他の寄ののの他",
            "その他のの他の寄",
            "そ の 他 の 寄他寄寄寄の寄の",
            "このの計",
            "(本年の収入額)",
            "本年の収入額",
            "支出総額",
            "(前年からの繰越額)",
            "翌年への繰越額",
        ]
        for s in garbled:
            with self.subTest(value=s):
                self.assertTrue(is_subtotal_leak_name(s), f"Expected leak=True for {s!r}")

    def test_real_names_not_flagged_as_subtotal_leak(self) -> None:
        real = [
            "株式会社ニュー・オータニ",
            "GMOインターネット株式会社",
            "イチニ株式会社",
            "株式会社アイ・ティ・スカイ",
            "自由民主党秋田県第三選挙区支部",
            "立憲民主党神奈川県参議院選挙区第4総支部",
            "松本 大",
            "衆議院収入官吏 中村仁",
            "門脇 裕子",
            "その他商事株式会社",
            "寄附支援の会",
        ]
        for s in real:
            with self.subTest(value=s):
                self.assertFalse(is_subtotal_leak_name(s), f"False positive leak=True for {s!r}")

    def test_boilerplate_instructions_flagged_as_non_entity(self) -> None:
        boilerplate = [
            "ては、「その他の支出」欄にまとめて、その合計",
            "円以下の支比は「その他の支出」に一 (他の支出」と「合計」の欄は、右上の項",
            "101 D他の支出」と「合計」の欄は、右上の別区分ごとに別葉にしてください",
            "円以下の支出は「その他の支出」に一の他の支出」と「合計」の欄は、右上の項",
            "議員関係收行回俸は、1万円超(1万1 出は「その他の支出」に一括して記載し",
            "(5)本部又は支部から供与された交付金に係る収入",
            "(5)本部又は支都から供与された交付金に係る収入",
            "○対価の支払をした者の区分 2.法人",
            "のいすれかを○で囲",
            "5万円以下の奇附は一括",
            "(ア)個人からの寄附",
            "(ウ)政治団体からの寄附",
        ]
        for s in boilerplate:
            with self.subTest(value=s):
                self.assertTrue(is_non_entity_reference_name(s), f"Expected non_entity=True for {s!r}")

    def test_real_names_not_flagged_as_non_entity(self) -> None:
        real = [
            "日本看護連盟",
            "日本共産党大阪府委員会",
            "共同ピーアール株式会社",
            "衆議院収入官吏中村仁",
            "都市センターホテル",
            "コーケン住宅販売株式会社",
            "有限会社ハシモト石油",
            "株式会社ベンハウス",
        ]
        for s in real:
            with self.subTest(value=s):
                self.assertFalse(is_non_entity_reference_name(s), f"False positive non_entity=True for {s!r}")

    def test_strip_spaced_trailing_checkmarks(self) -> None:
        self.assertEqual(strip_ocr_edge_symbols("門脇 裕子 !"), "門脇 裕子")
        self.assertEqual(strip_ocr_edge_symbols("株式会社電通沖縄 !"), "株式会社電通沖縄")
        self.assertEqual(strip_ocr_edge_symbols("鈴木和喜 ノ"), "鈴木和喜")
        # Leading digits on legitimate corps are NOT stripped generically
        self.assertEqual(clean_name("77銀行").cleaned_text, "77銀行")
        # Non-spaced katakana ending is preserved
        self.assertEqual(strip_ocr_edge_symbols("ピアノ"), "ピアノ")


class TestDrop213CatalogUrlFallback(unittest.TestCase):
    def test_core_etl_contains_catalog_pdf_url_fallback(self) -> None:
        src = Path(__file__).resolve().parent.parent.parent / "pipeline" / "core_etl.py"
        text = src.read_text(encoding="utf-8")
        self.assertIn("catalog_pdf_url_by_ruid", text)
        self.assertIn("sample_pdf_url LIKE 'http%'", text)

    def test_dissolution_registration_persists_source_pdf_url(self) -> None:
        src = Path(__file__).resolve().parent.parent.parent / "scripts" / "ocr_and_register_dissolution_r7.py"
        text = src.read_text(encoding="utf-8")
        self.assertIn("UPDATE pdf_files SET source_pdf_url = ? WHERE file_id = ?", text)

    def test_apply_script_dry_run_helper(self) -> None:
        # Ensure apply script imports cleanly and exposes garbled detector
        from scripts.apply_drop213_feedback_and_urls import _is_garbled_sonota_kifu

        self.assertTrue(_is_garbled_sonota_kifu("その他の寄の寄は他寄"))
        self.assertTrue(_is_garbled_sonota_kifu("そ 他 寄 の 寄 他 寄"))
        self.assertFalse(_is_garbled_sonota_kifu("自由民主党本部"))
        self.assertFalse(_is_garbled_sonota_kifu("(7) 寄附の内訳 岡本 太郎"))


if __name__ == "__main__":
    unittest.main()
