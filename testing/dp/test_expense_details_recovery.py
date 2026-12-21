# -*- coding: utf-8 -*-
"""Unit tests for Drop 104 expense detail recovery (L2 category recovery & L0 attachment helpers)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.base_db.inserters import _insert_detail_row
from pipeline.base_db.schema import init_base_db_schema
from pipeline.forms import parse_style15_no_receipt, parse_style16_purpose
from scripts.recover_expense_details_l2 import match_row_text_category, recover_form_categories
from scripts.sanitize_drop104_l0_rows import is_date_concat_amount, is_ocr_noise_text, sanitize_drop104_l0_rows


class TestExpenseDetailsRecovery(unittest.TestCase):
    def _setup_db(self, db_path: str) -> sqlite3.Connection:
        conn = sqlite3.connect(db_path)
        init_base_db_schema(conn)
        conn.execute(
            "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, is_active, created_at, updated_at) "
            "VALUES (1, 'R7', '13', 'prefecture', 'g1', 'テスト会1', 1, '2026-01-01', '2026-01-01'), "
            "       (2, 'R7', '13', 'prefecture', 'g2', 'テスト会2', 1, '2026-01-01', '2026-01-01'), "
            "       (3, 'R7', '13', 'prefecture', 'g3', 'テスト会3', 1, '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
            "VALUES (1, 1, 1, 1, 'f1.pdf', 'h1', 6, '2026-01-01'), "
            "       (2, 2, 1, 1, 'f2.pdf', 'h2', 4, '2026-01-01'), "
            "       (3, 3, 1, 1, 'f3.pdf', 'h3', 4, '2026-01-01')"
        )
        conn.commit()
        return conn

    def test_row_text_header_matching_and_ambiguity(self) -> None:
        self.assertEqual(match_row_text_category(14, "光熱水費 | 電気代"), "光熱水費")
        self.assertEqual(match_row_text_category(14, "備品・消耗品費 | コピー用紙"), "備品・消耗品費")
        self.assertIsNone(match_row_text_category(14, "光熱水費 事務所費"))
        self.assertEqual(match_row_text_category(15, "宣伝事業費 | チラシ印刷"), "機関紙誌の発行その他の事業費")
        self.assertEqual(match_row_text_category(15, "寄附・交付金 | 支部交付"), "寄附・交付金")
        self.assertIsNone(match_row_text_category(15, "組織活動費 調査研究費"))
        self.assertIsNone(match_row_text_category(15, "会場費 | 10000"))

    def test_recover_form14_all_four_rules_and_boundary_stop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "base.db")
            conn = self._setup_db(db)
            try:
                conn.executemany(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (?, ?, ?, ?, 'done', '2026-01-01')",
                    [
                        (101, 1, 1, 14),
                        (102, 1, 2, 14),
                        (103, 1, 3, 15),  # form boundary!
                        (104, 1, 4, 14),  # must NOT inherit from page 1 across page 3 (form 15)
                        (201, 2, 1, 14),
                        (301, 3, 1, 14),
                    ],
                )
                conn.executemany(
                    "INSERT INTO form_14_ordinary_expenses(report_uid, file_id, job_id, page_no, row_index, row_kind, item_category, purpose_raw, raw_text, amount, extracted_at) "
                    "VALUES (?, ?, ?, ?, ?, 'detail', ?, ?, ?, 1000, '2026-01-01')",
                    [
                        # Rule 1: same_page_unique
                        (1, 1, 101, 1, 0, "事務所費", "家賃", "家賃 | 1000"),
                        (1, 1, 101, 1, 1, None, "共益費", "共益費 | 1000"),
                        # Rule 2: row_text_header
                        (1, 1, 102, 2, 0, None, "電気代", "光熱水費 | 電気代 | 1000"),
                        # Rule 3: prev_page_consecutive (page 2 only has NULL rows; stop at page 3 form 15)
                        (1, 1, 104, 4, 0, None, "不明費用", "不明費用 | 1000"),
                        # Rule 4: single non-zero form_13 (report 2)
                        (2, 2, 201, 1, 0, None, "コピー代", "コピー代 | 1000"),
                        # Ambiguous form_13 (report 3 has 2 positive columns -> stays NULL)
                        (3, 3, 301, 1, 0, None, "コピー代", "コピー代 | 1000"),
                    ],
                )
                # Report 2: only exp_supplies > 0
                conn.execute(
                    "INSERT INTO form_13_expense_summary(report_uid, file_id, job_id, page_no, row_index, exp_utility, exp_supplies, exp_office, extracted_at) "
                    "VALUES (2, 2, 201, 1, 0, 0, 50000, 0, '2026-01-01')"
                )
                # Report 3: two positive columns -> ambiguous
                conn.execute(
                    "INSERT INTO form_13_expense_summary(report_uid, file_id, job_id, page_no, row_index, exp_utility, exp_supplies, exp_office, extracted_at) "
                    "VALUES (3, 3, 301, 1, 0, 10000, 50000, 0, '2026-01-01')"
                )
                conn.commit()

                # Dry run must not mutate DB
                dry = recover_form_categories(conn, 14, execute=False)
                self.assertEqual(dry["resolved_same_page"], 1)
                self.assertEqual(dry["resolved_row_text"], 1)
                self.assertEqual(dry["resolved_form13"], 1)
                self.assertEqual(dry["remaining_null"], 2)
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM form_14_ordinary_expenses WHERE item_category IS NULL").fetchone()[0],
                    5,
                )

                exe = recover_form_categories(conn, 14, execute=True, chunk_size=2)
                self.assertEqual(exe["resolved_total"], 3)
                got = {
                    (r[0], r[1]): r[2]
                    for r in conn.execute("SELECT job_id, row_index, item_category FROM form_14_ordinary_expenses").fetchall()
                }
                self.assertEqual(got[(101, 1)], "事務所費")
                self.assertEqual(got[(102, 0)], "光熱水費")
                self.assertIsNone(got[(104, 0)])  # stopped at form 15 boundary
                self.assertEqual(got[(201, 0)], "備品・消耗品費")
                self.assertIsNone(got[(301, 0)])  # ambiguous form_13
            finally:
                conn.close()

    def test_recover_form15_consecutive_prev_page_and_subcategory(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "base.db")
            conn = self._setup_db(db)
            try:
                conn.executemany(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (?, ?, ?, ?, 'done', '2026-01-01')",
                    [
                        (501, 1, 1, 15),
                        (502, 1, 2, 15),
                    ],
                )
                conn.executemany(
                    "INSERT INTO form_15_political_expenses(report_uid, file_id, job_id, page_no, row_index, row_kind, item_category, sub_category, purpose_raw, raw_text, amount, extracted_at) "
                    "VALUES (1, 1, ?, ?, ?, 'detail', ?, ?, ?, ?, 1000, '2026-01-01')",
                    [
                        (501, 1, 0, "組織活動費", "組織活動費", "会議費", "会議費 | 1000"),
                        (502, 2, 0, None, None, "交通費", "交通費 | 1000"),
                    ],
                )
                conn.commit()
                st = recover_form_categories(conn, 15, execute=True)
                self.assertEqual(st["resolved_prev_page"], 1)
                row = conn.execute(
                    "SELECT item_category, sub_category FROM form_15_political_expenses WHERE job_id = 502"
                ).fetchone()
                self.assertEqual(row, ("組織活動費", "組織活動費"))
            finally:
                conn.close()

    def test_style15_and_style16_parse_and_insert(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "base.db")
            conn = self._setup_db(db)
            try:
                grid15 = [
                    [("支出の目的", 1.0), ("金額", 1.0), ("年月日", 1.0), ("領収書等を徴し難かった事情", 1.0)],
                    [("バス代", 0.95), ("1,200円", 0.95), ("令和7年3月1日", 0.95), ("券売機のため", 0.9)],
                ]
                rows15, _ = parse_style15_no_receipt(grid15)
                self.assertEqual(len(rows15), 1)
                _insert_detail_row(conn, 1015, 1, 1, 901, 1, 0, {**rows15[0], "amount": 1200}, "2026-01-01")

                grid16 = [
                    [("振込明細書に係る支出目的書", 1.0)],
                    [("組織活動費", 0.95), ("会場借上料", 0.95)],
                ]
                rows16, _ = parse_style16_purpose(grid16)
                self.assertEqual(len(rows16), 1)
                _insert_detail_row(conn, 1016, 1, 1, 902, 2, 0, rows16[0], "2026-01-01")
                conn.commit()

                r15 = conn.execute(
                    "SELECT item_category, amount, date_iso, reason_no_receipt FROM form_1015_no_receipt"
                ).fetchone()
                self.assertEqual(r15, ("バス代", 1200, "2025-03-01", "券売機のため"))
                r16 = conn.execute(
                    "SELECT item_category, remarks FROM form_1016_transfer_purpose"
                ).fetchone()
                self.assertEqual(r16, ("組織活動費", "会場借上料"))
            finally:
                conn.close()

    def test_sanitize_noise_and_date_concat_guards(self) -> None:
        self.assertTrue(is_ocr_noise_text("CORE CORE TORE TORESTARES"))
        self.assertTrue(is_ocr_noise_text("CON CON CON CON"))
        self.assertTrue(is_ocr_noise_text("and and and and and"))
        self.assertTrue(is_ocr_noise_text("2監査の結果"))
        self.assertTrue(is_ocr_noise_text("○"))
        self.assertTrue(is_ocr_noise_text("以上"))
        self.assertTrue(is_ocr_noise_text("(その14)"))
        self.assertTrue(is_ocr_noise_text("3"))
        self.assertTrue(is_ocr_noise_text("(4)"))
        self.assertFalse(is_ocr_noise_text("会議費"))
        self.assertFalse(is_ocr_noise_text("組織活動費 会場借上料"))

        self.assertTrue(
            is_date_concat_amount(5_000_000_715, "寄附交付金 | 5 | 000 | 000 | 71 | 5 | 12 | 区支部")
        )
        self.assertTrue(
            is_date_concat_amount(2_000_000_712, "寄附交付金 | 2 | 000 | 000 | 7/12 | 24 | 区支部")
        )
        self.assertFalse(is_date_concat_amount(500_000, "寄附交付金 | 500 | 000 | R7/5/12 | 区支部"))

        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "base.db")
            conn = self._setup_db(db)
            try:
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, total_expense, extracted_at) "
                    "VALUES (1, 1, 1, 1, 0, 5000000, '2026-12-01T00:00:00Z')"
                )
                # Pre-Drop104 row must NOT be touched
                conn.execute(
                    "INSERT INTO form_16_grants_detail(report_uid, file_id, job_id, page_no, row_index, row_kind, expense_item_raw, recipient_name_raw, amount, raw_text, extracted_at) "
                    "VALUES (1, 1, 1, 1, 0, 'detail', '交付金', '支部A', 100000, 'ok', '2026-12-10T00:00:00Z')"
                )
                # New valid row + new corrupted rows
                conn.executemany(
                    "INSERT INTO form_16_grants_detail(report_uid, file_id, job_id, page_no, row_index, row_kind, expense_item_raw, recipient_name_raw, amount, raw_text, extracted_at) "
                    "VALUES (1, 1, 2, 2, ?, 'detail', ?, ?, ?, ?, '2026-12-21T00:00:00Z')",
                    [
                        (0, "寄附交付金", "支部B", 200000, "寄附交付金 | 200,000 | 支部B"),
                        (1, "寄附交付金", None, 5000000715, "寄附交付金 | 5 | 000 | 000 | 71 | 5 | 12 | 区支部"),
                        (2, "寄附交付金", "支部C", None, "寄附交付金 | 支部C"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO form_1015_no_receipt(report_uid, file_id, job_id, page_no, row_index, row_kind, item_category, amount, extracted_at) "
                    "VALUES (1, 1, 3, 3, ?, 'detail', ?, ?, '2026-12-21T00:00:00Z')",
                    [
                        (0, "CORE CORE", None),
                        (1, "バス代", 1200),
                    ],
                )
                conn.executemany(
                    "INSERT INTO form_1016_transfer_purpose(report_uid, file_id, job_id, page_no, row_index, item_category, summary_text, remarks, extracted_at) "
                    "VALUES (1, 1, 4, 4, ?, ?, ?, ?, '2026-12-21T00:00:00Z')",
                    [
                        (0, "CON CON", "CON CON", None),
                        (1, "組織活動費", "会場借上料", "支払"),
                    ],
                )
                conn.commit()
                res = sanitize_drop104_l0_rows(conn, since="2026-12-20T23:54:00Z", execute=True)
                self.assertEqual(res["form_16_grants_detail"]["deleted"], 2)
                self.assertEqual(res["form_16_grants_detail"]["kept"], 1)
                self.assertEqual(res["form_1015_no_receipt"]["deleted"], 1)
                self.assertEqual(res["form_1015_no_receipt"]["kept"], 1)
                self.assertEqual(res["form_1016_transfer_purpose"]["deleted"], 1)
                self.assertEqual(res["form_1016_transfer_purpose"]["kept"], 1)
                # Pre-Drop104 row intact + valid new row kept = 2
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM form_16_grants_detail").fetchone()[0], 2)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
