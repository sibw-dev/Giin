# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 185: 5 Muse Description sheet rules integrated into L0 / L0.5."""

from __future__ import annotations

import unittest

import cv2
import numpy as np

from pipeline.base_db import metadata as base_meta
from pipeline.cleansing.name import is_subtotal_leak_name
from pipeline.extractor import _maybe_orient_90deg_page
from pipeline.forms.classifier import _match_form_by_title, parse_sono_number_from_text
from pipeline.forms.details import parse_form_detail_grid
from pipeline.forms.summary import parse_son13_expense_summary_structured, parse_son2_summary_structured


class _OrientationAwareMockOcr:
    """Returns form header text ONLY when the cropped image is landscape-upright (width > height * 1.3)."""

    def __init__(self, expected_label: str = "その15 政治活動費の内訳") -> None:
        self.expected_label = expected_label
        self.calls = 0

    def recognize_region(self, img_bgr: np.ndarray):
        self.calls += 1
        h, w = img_bgr.shape[:2]
        # detect_form_number crops top-left (h*0.14 x w*0.36) and banner (h*0.22 x w).
        # Trigger only when banner sits horizontally on a landscape canvas AND ink exists near the top strip.
        if w > h * 1.5:
            gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
            if int(np.sum(gray < 180)) >= 200:
                return self.expected_label, 0.99
        return "", 0.1

    def recognize_cell(self, img_bgr: np.ndarray):
        return self.recognize_region(img_bgr)


def _make_synthetic_landscape_table() -> np.ndarray:
    """Create a crisp 900x600 landscape form image with dense horizontal rows and a dark header block."""
    img = np.full((600, 900, 3), 255, dtype=np.uint8)
    # Dark header band near top-left (represents form title text)
    cv2.rectangle(img, (30, 20), (340, 62), (0, 0, 0), -1)
    # Horizontal table rules spanning full width
    for y in range(100, 560, 45):
        cv2.line(img, (40, y), (860, y), (0, 0, 0), 2)
    # Vertical table rules (fewer total pixels than horizontal rules)
    for x in (40, 240, 520, 860):
        cv2.line(img, (x, 100), (x, 550), (0, 0, 0), 2)
    return img


class TestDrop185MuseDescriptionRules(unittest.TestCase):
    def test_01_fukuoka_honpeiji_jouki_subtotal(self) -> None:
        grid = [
            [("印刷費", 0.99), ("200,000", 0.99), ("R7/4/10", 0.99), ("テスト印刷", 0.99), ("福岡県福岡市", 0.99), ("", 1.0)],
            [("会議費", 0.99), ("150,000", 0.99), ("R7/4/12", 0.99), ("テスト会場", 0.99), ("福岡県福岡市", 0.99), ("", 1.0)],
            [("本頁上記の小計", 0.99), ("350,000", 0.99), ("", 1.0), ("", 1.0), ("", 1.0), ("", 1.0)],
        ]
        rows, page_tot = parse_form_detail_grid(15, grid)
        self.assertEqual(len(rows), 2)
        self.assertEqual(page_tot, 350_000)
        self.assertTrue(is_subtotal_leak_name("本頁上記の小計"))
        self.assertTrue(is_subtotal_leak_name("上記の小計"))
        self.assertEqual(
            base_meta._classify_row_kind({"payer_or_payee": "本頁上記の小計", "amount": 350_000}),
            "page_subtotal",
        )

    def test_02_ishikawa_osaka_kanagawa_miyagi_miyazaki_rec_codes_and_circled_symbols(self) -> None:
        # Ishikawa 3-digit REC NO. (010..050, 800, 801, 900)
        grid_ishikawa_13 = [
            [("人件費", 0.99), ("010", 0.99), ("10,000", 0.99)],
            [("光熱水費", 0.99), ("020", 0.99), ("0", 0.99)],
            [("事務所費", 0.99), ("040", 0.99), ("20,000", 0.99)],
            [("小計", 0.99), ("800", 0.99), ("30,000", 0.99)],
            [("組織活動費", 0.99), ("060", 0.99), ("50,000", 0.99)],
            [("小計", 0.99), ("801", 0.99), ("50,000", 0.99)],
            [("合計", 0.99), ("900", 0.99), ("80,000", 0.99)],
        ]
        s13_i = parse_son13_expense_summary_structured(grid_ishikawa_13)
        self.assertEqual(s13_i["ordinary_expense_total"], 30_000)
        self.assertEqual(s13_i["political_expense_total"], 50_000)
        self.assertEqual(s13_i["expense_grand_total"], 80_000)

        # Osaka single-cell 4-digit REC No. (8000 / 8010 / 9000)
        grid_osaka_13 = [
            [("人件費", 0.99), ("0100", 0.99), ("100,000", 0.99)],
            [("小計", 0.99), ("8000", 0.99), ("100,000", 0.99)],
            [("組織活動費", 0.99), ("0600", 0.99), ("200,000", 0.99)],
            [("小計", 0.99), ("8010", 0.99), ("200,000", 0.99)],
            [("合計", 0.99), ("9000", 0.99), ("300,000", 0.99)],
        ]
        s13_o = parse_son13_expense_summary_structured(grid_osaka_13)
        self.assertEqual(s13_o["ordinary_expense_total"], 100_000)
        self.assertEqual(s13_o["political_expense_total"], 200_000)
        self.assertEqual(s13_o["expense_grand_total"], 300_000)

        # Kanagawa form_13 (only 2 zero-padded codes legible + 16/17)
        grid_kanagawa_13 = [
            [("人件費", 0.99), ("01", 0.99), ("40,000", 0.99)],
            [("小計", 0.99), ("05", 0.99), ("40,000", 0.99)],
            [("その他の経費", 0.99), ("10", 0.99), ("60,000", 0.99)],
            [("小計", 0.99), ("16", 0.99), ("60,000", 0.99)],
            [("合計", 0.99), ("17", 0.99), ("100,000", 0.99)],
        ]
        s13_k = parse_son13_expense_summary_structured(grid_kanagawa_13)
        self.assertEqual(s13_k["ordinary_expense_total"], 40_000)
        self.assertEqual(s13_k["political_expense_total"], 60_000)
        self.assertEqual(s13_k["expense_grand_total"], 100_000)

        # Miyagi / Miyazaki circled formula symbols (⑤, ⑫, ⑬, ⑯) must NOT decompose via NFKC into digits!
        grid_miyagi_13 = [
            [("人件費", 0.99), ("①", 0.99), ("120,000", 0.99)],
            [("小計", 0.99), ("⑤", 0.99), ("120,000", 0.99)],
            [("組織活動費", 0.99), ("⑥", 0.99), ("340,000", 0.99)],
            [("小計", 0.99), ("⑯", 0.99), ("340,000", 0.99)],
            [("合計", 0.99), ("⑤+⑯", 0.99), ("460,000", 0.99)],
        ]
        s13_m = parse_son13_expense_summary_structured(grid_miyagi_13)
        self.assertEqual(s13_m["ordinary_expense_total"], 120_000)
        self.assertEqual(s13_m["political_expense_total"], 340_000)
        self.assertEqual(s13_m["expense_grand_total"], 460_000)

        # Also test circled markers directly in fallback_text
        fb_miyazaki = "経常経費 | ① | 50,000\n小計⑤ | 50,000\n政治活動費 | ⑥ | 70,000\n小計⑫ | 70,000\n合計⑬ | 120,000"
        s13_mz = parse_son13_expense_summary_structured([], fallback_text=fb_miyazaki)
        self.assertEqual(s13_mz["ordinary_expense_total"], 50_000)
        self.assertEqual(s13_mz["political_expense_total"], 70_000)
        self.assertEqual(s13_mz["expense_grand_total"], 120_000)

    def test_03_l0_90deg_rotated_page_auto_orientation(self) -> None:
        upright = _make_synthetic_landscape_table()
        # Simulate 90° CCW & 90° CW rotated scans inside portrait canvas
        for rot in (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE):
            rotated = cv2.rotate(upright, rot)
            self.assertGreater(rotated.shape[0], rotated.shape[1])
            ocr = _OrientationAwareMockOcr("その15 政治活動費の内訳")
            out_img, out_fn = _maybe_orient_90deg_page(5, rotated, ocr)
            self.assertEqual(out_fn, 15)
            self.assertGreater(out_img.shape[1], out_img.shape[0])

        # Already upright landscape canvas must NOT trigger rotation
        ocr_skip = _OrientationAwareMockOcr("その15 政治活動費の内訳")
        out_img_u, out_fn_u = _maybe_orient_90deg_page(5, upright, ocr_skip)
        self.assertIsNone(out_fn_u)
        self.assertEqual(ocr_skip.calls, 0)
        self.assertEqual(out_img_u.shape, upright.shape)

    def test_04_tochigi_blank_income_current_year_and_oita_donation_subtotal(self) -> None:
        # Tochigi: blank label row for 本年の収入額 right after 前年からの繰越額, followed by 支出総額 = 0
        grid_tochigi = [
            [("収入総額", 0.99), ("1,500,000", 0.99)],
            [("(前年からの繰越額)", 0.99), ("300,000", 0.99)],
            [("", 1.0), ("1,200,000", 0.99)],
            [("支出総額", 0.99), ("0", 0.99)],
            [("翌年への繰越額", 0.99), ("1,500,000", 0.99)],
        ]
        s2_t = parse_son2_summary_structured(grid_tochigi)
        self.assertEqual(s2_t["total_income"], 1_500_000)
        self.assertEqual(s2_t["carry_over_prev"], 300_000)
        self.assertEqual(s2_t["income_current_year"], 1_200_000)
        self.assertEqual(s2_t["total_expense"], 0)
        self.assertEqual(s2_t["carry_over_next"], 1_500_000)

        # Oita: blank donation_subtotal (N) when individual donation == total -> populate N while keeping blank corp/pol NULL
        grid_oita = [
            [("収入総額", 0.99), ("50,000", 0.99)],
            [("(前年からの繰越額)", 0.99), ("0", 0.99)],
            [("(本年の収入額)", 0.99), ("50,000", 0.99)],
            [("(ア)個人からの寄附", 0.99), ("50,000", 0.99)],
            [("(イ)法人その他の団体からの寄附", 0.99), ("", 1.0)],
            [("(ウ)政治団体からの寄附", 0.99), ("", 1.0)],
            [("小計(ア)+(イ)+(ウ)", 0.99), ("", 1.0)],
            [("合計(ア+イ)", 0.99), ("50,000", 0.99)],
        ]
        s2_o = parse_son2_summary_structured(grid_oita)
        self.assertEqual(s2_o["donation_individual"], 50_000)
        self.assertEqual(s2_o["donation_subtotal"], 50_000)
        self.assertEqual(s2_o["donation_total"], 50_000)
        self.assertIsNone(s2_o["donation_corp"])
        self.assertIsNone(s2_o["donation_political_org"])

    def test_05_kagoshima_son17_title_and_akita_yamagata_subnumbers(self) -> None:
        # Akita circled sub-numbers must NOT collapse into その71 / その72 via NFKC
        self.assertEqual(parse_sono_number_from_text("（その7①）"), 7)
        self.assertEqual(parse_sono_number_from_text("（その7②）"), 7)
        # Yamagata その○の△ and Chiba その13-1
        self.assertEqual(parse_sono_number_from_text("その15の2"), 15)
        self.assertEqual(parse_sono_number_from_text("（その13-1）"), 13)
        # Kagoshima その17 title without 「等」
        self.assertEqual(_match_form_by_title("資産の状況"), 17)
        self.assertEqual(_match_form_by_title("資産等の状況"), 17)
        # Form 18 must still win over form 17
        self.assertEqual(_match_form_by_title("資産の項目別内訳"), 18)


if __name__ == "__main__":
    unittest.main()
