# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 204 (CR-P5-03): target selection, strict unique matching, reverse lookup."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts import reocr_p5_unlisted_high_value as d204


class TestDrop204HighValueReocr(unittest.TestCase):
    def test_select_target_entities_filters_a2_and_d_threshold(self) -> None:
        ents = [
            {"uid": "1", "bucket": "A2", "amount": 500_000, "name": "A2 small"},
            {"uid": "2", "bucket": "D", "amount": 999_999, "name": "D below"},
            {"uid": "3", "bucket": "D", "amount": 1_000_000, "name": "D exact"},
            {"uid": "4", "bucket": "B1", "amount": 50_000_000, "name": "B1 skip"},
            {"uid": "5", "bucket": "A2", "amount": 20_000_000, "name": "A2 big"},
        ]
        sel = d204.select_target_entities(ents, min_d_amount=1_000_000, min_a2_amount=1)
        self.assertEqual([x["uid"] for x in sel], ["5", "3", "1"])

    def test_match_unique_catalog_org_rejects_ambiguous(self) -> None:
        exact_map = {
            "自由民主党テスト県参議院選挙区第一支部": {"自由民主党テスト県参議院選挙区第一支部"},
            "あいう会": {"あいう会A", "あいう会B"},
        }
        prefix_cands = [
            ("自由民主党テスト県参議院選挙区第一支部", "13", "自由民主党テスト県参議院選挙区第一支部"),
            ("立憲民主党テスト県第一総支部", "13", "立憲民主党テスト県第一総支部"),
            ("立憲民主党テスト県第二総支部", "13", "立憲民主党テスト県第二総支部"),
        ]
        # Genuine 1-char right-truncation matches unambiguously
        self.assertEqual(
            d204.match_unique_catalog_org("自由民主党テスト県参議院選挙区第一支", exact_map, prefix_cands, pref_code="13"),
            "自由民主党テスト県参議院選挙区第一支部",
        )
        # Drop 208 Part A guard: branch-numberless stem MUST NOT auto-expand
        self.assertIsNone(
            d204.match_unique_catalog_org("自由民主党テスト県参議院選", exact_map, prefix_cands, pref_code="13")
        )
        # Ambiguous prefix or exact homonym MUST return None (no guessing)
        self.assertIsNone(d204.match_unique_catalog_org("立憲民主党テスト県第", exact_map, prefix_cands, pref_code="13"))
        self.assertIsNone(d204.match_unique_catalog_org("あいう会", exact_map, prefix_cands))

    def test_reverse_lookup_source_rows_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
                CREATE TABLE entity_clusters (entity_id TEXT, unique_entity_id TEXT);
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT);
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, pref_code TEXT, org_name_listed TEXT);
                CREATE TABLE form_05_grant_income (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                    row_kind TEXT, grantor_name_raw TEXT, cleaned_name TEXT, amount INTEGER, date_iso TEXT, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_07_donations (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                    row_kind TEXT, donor_name_raw TEXT, cleaned_name TEXT, amount INTEGER, date_iso TEXT, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_11_party_payments (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                    row_kind TEXT, payer_name_raw TEXT, cleaned_name TEXT, amount INTEGER, date_iso TEXT, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                    row_kind TEXT, payee_name_raw TEXT, cleaned_name TEXT, amount INTEGER, date_iso TEXT, date_str TEXT, entity_id TEXT
                );
                CREATE TABLE form_16_grants_detail (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                    row_kind TEXT, recipient_name_raw TEXT, cleaned_name TEXT, amount INTEGER, date_iso TEXT, date_str TEXT, entity_id TEXT
                );
                INSERT INTO entity_clusters VALUES ('E100', 'D100');
                INSERT INTO pdf_files VALUES (10, 'C:/tmp/a.pdf');
                INSERT INTO base_reports VALUES (1, '13', 'テスト団体');
                INSERT INTO form_16_grants_detail VALUES (7, 1, 10, 5, 2, 'detail', '自由民主党テスト', '自由民主党テスト', 15000000, '2025-06-01', 'R7.6.1', 'E100');
                """
            )
            conn.commit()
            rows = d204.reverse_lookup_source_rows(
                conn,
                [{"uid": "D100", "bucket": "A2", "amount": 15_000_000, "name": "自由民主党テスト"}],
            )
            conn.close()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["table"], "form_16_grants_detail")
            self.assertEqual(rows[0]["page_no"], 5)
            self.assertEqual(rows[0]["amount"], 15_000_000)

    def test_federation_ocr_noise_repairs_and_protections(self) -> None:
        from pipeline.cleansing.name import repair_political_org_ocr_misreads

        self.assertEqual(
            repair_political_org_ocr_misreads("国民民主党愛知県総支部連ヘヘ合金"),
            "国民民主党愛知県総支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("国民民主党東京都総支部連 15"),
            "国民民主党東京都総支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("国民民主党千葉県総支部連 AA 口工"),
            "国民民主党千葉県総支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党東京都支部連ロム"),
            "自由民主党東京都支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党和歌山県支部連 LIS"),
            "自由民主党和歌山県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党和歌山県支部連 DIT"),
            "自由民主党和歌山県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党神奈川県支部連"),
            "自由民主党神奈川県支部連合会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党北海道支部連合 △ 五"),
            "自由民主党北海道支部連合会",
        )
        # Protect legitimate suffixes
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党大津市支部連絡協議会"),
            "自由民主党大津市支部連絡協議会",
        )
        self.assertEqual(
            repair_political_org_ocr_misreads("自由民主党兵庫県支部連合会女子局"),
            "自由民主党兵庫県支部連合会女子局",
        )

    def test_audit_p5_does_not_misbucket_clean_sangiin_branch_as_a2(self) -> None:
        from scripts.audit_p5_unlisted_mece import classify_unlisted_p5_name

        self.assertEqual(
            classify_unlisted_p5_name("自由民主党香川県参議院選挙区第二支部", set(), []),
            "B1",
        )
        self.assertEqual(
            classify_unlisted_p5_name("自由民主党福島県参議院選", set(), []),
            "A2",
        )

