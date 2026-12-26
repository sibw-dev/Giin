# -*- coding: utf-8 -*-
"""Drop 187 offline unit tests: Option A MECE 4-item matrix, L0 2-line/strikethrough band split, L1 party/branch cleansing."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from pipeline.cleansing.name import clean_name
from pipeline.exporters import populate_public_quality_priority_matrix
from pipeline.extractor import (
    _merge_cell_bands_with_strikethrough,
    _split_horizontal_text_bands,
    compute_band_strikethrough_score,
)


class TestDrop187L1Cleansing(unittest.TestCase):
    def test_ishin_and_ppocrv6_variants_and_noise(self) -> None:
        cases = [
            ("三本維新の会熊本県総支部 コータートリードリートリートルトコート", "日本維新の会熊本県総支部"),
            ("ヨ本維新の会沖縄県総支部 一七%以上の人産業的", "日本維新の会沖縄県総支部"),
            ("自由民主党宮城県第一選举 区支邹", "自由民主党宮城県第一選挙区支部"),
            ("自由.民主党埼玉県第九選挙部支区", "自由民主党埼玉県第九選挙区支部"),
            ("自由,民主党宮城県第一選挙 区支部", "自由民主党宮城県第一選挙区支部"),
            ("区支部主党岡山県第四選挙", "自由民主党岡山県第四選挙区支部"),
            ("立憲民主党参議院比例第2-2総支部", "立憲民主党参議院比例第22総支部"),
            ("参政党栃木県支部連合会1", "参政党栃木県支部連合会"),
            ("参政党静岡県支部連合会(1)", "参政党静岡県支部連合会"),
            ("1おきなわ維新の会", "おきなわ維新の会"),
            ("自由民主党神奈川県支部連合会青年総局", "自由民主党神奈川県支部連合会青年総局"),
            ("自由民主党福井県支部連合公", "自由民主党福井県支部連合会"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                res = clean_name(raw)
                self.assertEqual(res.cleaned_text, expected)
                self.assertTrue(res.extra.get("is_organization"))
                self.assertTrue(res.extra.get("is_political_org_hint"))

    def test_truncated_party_branch_is_org_and_place_name_preserved(self) -> None:
        trunc = clean_name("自由民主党岩手県第二選挙")
        self.assertEqual(trunc.cleaned_text, "自由民主党岩手県第二選挙")
        self.assertTrue(trunc.extra.get("is_organization"))
        self.assertTrue(trunc.extra.get("is_political_org_hint"))

        place = clean_name("大分県目田市")
        self.assertEqual(place.cleaned_text, "大分県目田市")
        self.assertFalse(place.extra.get("is_political_org_hint"))

        branch_num = clean_name("参政党兵庫第2支部")
        self.assertEqual(branch_num.cleaned_text, "参政党兵庫第2支部")
        self.assertTrue(branch_num.extra.get("is_organization"))


class TestDrop187L0BandsAndStrikethrough(unittest.TestCase):
    def test_tight_x_span_strikethrough_score_detects_partial_width_line(self) -> None:
        # 500px wide cell, text/line only across x=[20..300] (56% of cell width)
        band = np.full((32, 500, 3), 255, dtype=np.uint8)
        for x in range(25, 290, 22):
            cv2.rectangle(band, (x, 6), (x + 12, 26), (0, 0, 0), 2)
        score_plain = compute_band_strikethrough_score(band)
        self.assertLess(score_plain, 0.72)

        # Draw horizontal strikethrough line across the text span only (NOT full cell width)
        cv2.line(band, (20, 16), (295, 16), (0, 0, 0), 2)
        score_struck = compute_band_strikethrough_score(band)
        self.assertGreaterEqual(score_struck, 0.85)

    def test_narrow_gap_2line_cell_splits_into_two_bands(self) -> None:
        # Two dense 18px text lines separated by a 2px near-empty valley (total height 40px)
        cell = np.full((56, 420, 3), 255, dtype=np.uint8)
        for x in range(12, 340, 18):
            cv2.rectangle(cell, (x, 6), (x + 11, 22), (0, 0, 0), 1)
        for x in range(12, 160, 18):
            cv2.rectangle(cell, (x, 26), (x + 11, 42), (0, 0, 0), 1)
        # Touch 2 thin pixels in the valley (y=23..25) so blank_run < 4
        cell[23:26, 20:22] = 0
        bands = _split_horizontal_text_bands(cell)
        self.assertEqual(len(bands), 2)

    def test_merge_cell_bands_tags_struck_band_and_preserves_unstruck(self) -> None:
        plain = np.full((28, 360, 3), 255, dtype=np.uint8)
        struck = np.full((28, 360, 3), 255, dtype=np.uint8)
        for x in range(20, 220, 20):
            cv2.rectangle(plain, (x, 5), (x + 10, 23), (0, 0, 0), 2)
            cv2.rectangle(struck, (x, 5), (x + 10, 23), (0, 0, 0), 2)
        cv2.line(struck, (16, 14), (235, 14), (0, 0, 0), 2)
        text, conf = _merge_cell_bands_with_strikethrough(
            [("日本維新の会熊本県総支部", 0.96, plain), ("誤記文字", 0.42, struck)],
            cell_width=360,
        )
        self.assertEqual(text, "日本維新の会熊本県総支部\n⟦STRIKE:誤記文字⟧")
        self.assertAlmostEqual(conf, 0.96)


class TestDrop187MatrixOptionA(unittest.TestCase):
    def test_quality_priority_matrix_splits_undigitized_and_satisfies_mece(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            core_path = Path(td) / "core.db"
            pub_path = Path(td) / "public.db"

            core = sqlite3.connect(str(core_path))
            core.executescript(
                """
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT, pref_code TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                    status TEXT, report_uid INTEGER, official_org_name TEXT
                );
                INSERT INTO r7_org_catalog VALUES
                    ('R7', '00', '政党', 0, 0, 'digitized', 1, 'テスト政党'),
                    ('R7', '00', '政党の支部', 0, 0, 'digitized', 2, 'テスト政党東京支部'),
                    ('R7', '13', 'その他の政治団体', 0, 0, 'undigitized', NULL, '未データ化後援会');

                CREATE TABLE core_inter_org_reconciliation (
                    fiscal_year TEXT, sender_unique_entity_id TEXT, receiver_unique_entity_id TEXT,
                    sender_name TEXT, receiver_name TEXT,
                    sender_report_uid INTEGER, receiver_report_uid INTEGER,
                    match_status TEXT, triage_category TEXT
                );
                INSERT INTO core_inter_org_reconciliation VALUES
                    ('R7', 'D000000000001', 'D000000000002', 'テスト政党', 'テスト政党東京支部', 1, 2, 'matched', 'matched'),
                    ('R7', 'D000000000001', 'D000000000003', 'テスト政党', '少額団体', 1, NULL, 'sender_only', 'below_50k_threshold'),
                    ('R7', 'D000000000001', 'D000000000004', 'テスト政党', '差額団体', 1, 4, 'amount_mismatch', 'both_parsed_amount_mismatch'),
                    ('R7', 'D000000000001', 'D000000000005', 'テスト政党', '片側団体', 1, 5, 'sender_only', 'both_parsed_omission_or_ocr_suspect'),
                    ('R7', 'D000000000001', 'D000000000006', 'テスト政党', '未データ化後援会', 1, NULL, 'sender_only', 'counterparty_report_missing'),
                    ('R7', 'D000000000001', 'D000000000007', 'テスト政党', '未収載団体', 1, NULL, 'sender_only', 'counterparty_report_missing');
                """
            )
            core.commit()
            core.close()

            pub = sqlite3.connect(str(pub_path))
            pub.executescript(
                """
                CREATE TABLE organizations (
                    unique_entity_id TEXT PRIMARY KEY, pref_code TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER
                );
                INSERT INTO organizations VALUES
                    ('D000000000001', '00', '政党', 0, 0),
                    ('D000000000002', '00', '政党の支部', 0, 0);

                CREATE TABLE reports (
                    report_uid INTEGER PRIMARY KEY, org_unique_entity_id TEXT, fiscal_year TEXT,
                    income_current_year INTEGER, total_expense INTEGER,
                    dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                    donation_political_org INTEGER, donation_anonymous INTEGER,
                    business_income_total INTEGER, loan_income_total INTEGER,
                    grant_income_total INTEGER, other_income_total INTEGER,
                    ordinary_expense_total INTEGER, political_expense_total INTEGER,
                    verified_status TEXT
                );
                INSERT INTO reports VALUES
                    (1, 'D000000000001', 'R7', 100, 100, 100, 0,0,0,0,0,0,0,0, 100, 0, 'verified'),
                    (2, 'D000000000002', 'R7', 100, 100, 100, 0,0,0,0,0,0,0,0, 100, 0, 'source_error');
                """
            )
            pub.commit()

            count = populate_public_quality_priority_matrix(pub, str(core_path), fiscal_year="R7")
            self.assertEqual(count, 8)
            row = pub.execute(
                """
                SELECT reconcil_total_pairs, reconcil_matched_pairs, reconcil_below_50k_pairs,
                       reconcil_actionable_pairs, reconcil_amount_mismatch, reconcil_omission_suspect,
                       reconcil_undigitized, reconcil_counterparty_missing
                FROM quality_priority_matrix
                WHERE fiscal_year='R7' AND priority_rank=1
                """
            ).fetchone()
            pub.close()

            self.assertEqual(row, (6, 1, 1, 4, 1, 1, 1, 1))
            self.assertEqual(row[1] + row[2] + row[3], row[0])
            self.assertEqual(row[4] + row[5] + row[6] + row[7], row[3])


if __name__ == "__main__":
    unittest.main()
