# -*- coding: utf-8 -*-
"""Unit tests for Drop 193 quad-lock cross-form f15<->f16 recovery invariants and LDP OCR typos."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.cleansing.name import repair_political_org_ocr_misreads
from scripts.repair_drop193_wave4_visual import find_quad_lock_recoveries


def _init_minimal_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE form_15_political_expenses (
            id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER,
            row_kind TEXT, entity_id TEXT, date_iso TEXT, amount INTEGER, raw_text TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE form_16_grants_detail (
            id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER,
            row_kind TEXT, entity_id TEXT, date_iso TEXT, amount INTEGER, raw_text TEXT
        )
        """
    )


class Drop193QuadLockTest(unittest.TestCase):
    def test_unique_match_recovered(self) -> None:
        conn = sqlite3.connect(":memory:")
        _init_minimal_tables(conn)
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (1, 9532, 100, 88, 'detail', 'D1', '2025-08-29', 14698, '354 | 交付金 | 1 4 | 6 9 8 | 6 9 4 | R7/8/29 | 日本共産党大阪府委員会')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (10, 9532, 100, 55, 'detail', 'D1', '2025-08-29', 14698694, '交付金 | 14,698,694 | R7/8/29 | 日本共産党大阪府委員会')"
        )
        hits = find_quad_lock_recoveries(
            conn, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        self.assertEqual(hits, [(1, 9532, "D1", "2025-08-29", 14698, 14698694)])
        conn.close()

    def test_ambiguous_candidates_rejected(self) -> None:
        conn = sqlite3.connect(":memory:")
        _init_minimal_tables(conn)
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (1, 9532, 100, 10, 'detail', 'D1', '2025-01-31', 1000, '1000100 1000200')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (10, 9532, 100, 20, 'detail', 'D1', '2025-01-31', 1000100, 'x')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (11, 9532, 100, 21, 'detail', 'D1', '2025-01-31', 1000200, 'x')"
        )
        hits = find_quad_lock_recoveries(
            conn, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        self.assertEqual(hits, [])
        conn.close()

    def test_exact_subtotal_page_protected(self) -> None:
        conn = sqlite3.connect(":memory:")
        _init_minimal_tables(conn)
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (1, 9532, 100, 88, 'detail', 'D1', '2025-08-29', 14698, '354 | 交付金 | 1 4 | 6 9 8 | 6 9 4 | R7/8/29')"
        )
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (2, 9532, 100, 88, 'page_subtotal', NULL, NULL, 14698, 'この頁の小計 | 14,698')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (10, 9532, 100, 55, 'detail', 'D1', '2025-08-29', 14698694, 'x')"
        )
        hits = find_quad_lock_recoveries(
            conn, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        self.assertEqual(hits, [])
        conn.close()

    def test_non_substring_rejected(self) -> None:
        conn = sqlite3.connect(":memory:")
        _init_minimal_tables(conn)
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (1, 9532, 100, 88, 'detail', 'D1', '2025-08-29', 99999, '14,698,694')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (10, 9532, 100, 55, 'detail', 'D1', '2025-08-29', 14698694, 'x')"
        )
        hits = find_quad_lock_recoveries(
            conn, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        self.assertEqual(hits, [])
        conn.close()

    def test_row_number_across_pipe_not_fused(self) -> None:
        conn = sqlite3.connect(":memory:")
        _init_minimal_tables(conn)
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (1, 9532, 100, 10, 'detail', 'D1', '2025-08-29', 500000, '1 | 交付金 | 500,000 | R7/8/29')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (10, 9532, 100, 20, 'detail', 'D1', '2025-08-29', 1500000, 'x')"
        )
        conn.execute(
            "INSERT INTO form_15_political_expenses VALUES (3, 9532, 100, 12, 'detail', 'D1', '2025-08-31', 50000, '1 | 交付金 | 50,000 | R7/8/31')"
        )
        conn.execute(
            "INSERT INTO form_16_grants_detail VALUES (12, 9532, 100, 22, 'detail', 'D1', '2025-08-31', 1500000, 'x')"
        )
        hits = find_quad_lock_recoveries(
            conn, target_table="form_15_political_expenses", counterpart_table="form_16_grants_detail"
        )
        self.assertEqual(hits, [])
        conn.close()

    def test_drop193_ldp_ocr_typos_and_place_name_guard(self) -> None:
        self.assertEqual(repair_political_org_ocr_misreads("3由民主党広島県第一選挙区支部", collapse_spaces=True), "自由民主党広島県第一選挙区支部")
        self.assertEqual(repair_political_org_ocr_misreads("ヨ由民主党宮城県第三選挙区支部", collapse_spaces=True), "自由民主党宮城県第三選挙区支部")
        self.assertEqual(repair_political_org_ocr_misreads("自由.民主党広島県第六選挙区支部", collapse_spaces=True), "自由民主党広島県第六選挙区支部")
        self.assertEqual(repair_political_org_ocr_misreads("自由民主光宮城県支部", collapse_spaces=True), "自由民主党宮城県支部")
        self.assertEqual(repair_political_org_ocr_misreads("山山共主党鹿児島県参議院選挙又第一支部", collapse_spaces=True), "自由民主党鹿児島県参議院選挙区第一支部")
        self.assertEqual(repair_political_org_ocr_misreads("自由民主党鹿児島県衆議院比例又第一支部", collapse_spaces=True), "自由民主党鹿児島県衆議院比例区第一支部")
        # Must preserve real place names
        self.assertEqual(repair_political_org_ocr_misreads("大分県目田市", collapse_spaces=True), "大分県目田市")


if __name__ == "__main__":
    unittest.main()
