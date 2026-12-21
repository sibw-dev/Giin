# -*- coding: utf-8 -*-
"""Unit tests for pdf_coverage export helper in pipeline.exporters."""

import os
import sqlite3
import tempfile
import unittest

from pipeline.exporters import (
    compute_pdf_coverage_rows,
    populate_public_pdf_coverage,
    populate_public_quality_org_coverage,
)


class TestPdfCoverageExport(unittest.TestCase):
    def _create_base_fixture(self, base_db_path: str) -> None:
        conn = sqlite3.connect(base_db_path)
        conn.executescript(
            """
            CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT NOT NULL, region TEXT);
            CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT NOT NULL, pref_code TEXT NOT NULL);
            CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER NOT NULL);
            """
        )
        conn.executemany(
            "INSERT INTO core_prefectures VALUES (?, ?, ?)",
            [
                ("00", "総務省", "全国"),
                ("01", "北海道", "北海道"),
                ("13", "東京都", "関東"),
            ],
        )
        conn.executemany(
            "INSERT INTO base_reports VALUES (?, ?, ?)",
            [
                (1, "R7", "00"),
                (2, "R7", "01"),
                (3, "R6", "13"),
            ],
        )
        conn.executemany(
            "INSERT INTO pdf_files VALUES (?, ?)",
            [
                (10, 1),
                (11, 1),
                (12, 2),
                (13, 3),  # R6 must not be counted for R7
            ],
        )
        conn.commit()
        conn.close()

    def test_compute_and_populate_pdf_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_db = os.path.join(tmp, "base.db")
            pub_db = os.path.join(tmp, "public.db")
            reports_dir = os.path.join(tmp, "Reports", "2025")
            os.makedirs(reports_dir)

            self._create_base_fixture(base_db)
            for fn in (
                "2025_総務省_団体A.pdf",
                "2025_総務省_団体B.pdf",
                "2025_総務省_団体C.pdf",
                "2025_北海道_団体D.pdf",
                "2025_北海道_団体E.pdf",
                "2025_東京都_団体F.pdf",
                "2025_東京都_notes.txt",
            ):
                open(os.path.join(reports_dir, fn), "wb").close()

            rows = compute_pdf_coverage_rows(base_db, reports_root=reports_dir, fiscal_year="R7")
            self.assertEqual(
                rows,
                [
                    ("R7", "00", 3, 2),
                    ("R7", "01", 2, 1),
                    ("R7", "13", 1, 0),
                ],
            )

            dst = sqlite3.connect(pub_db)
            try:
                inserted = populate_public_pdf_coverage(dst, base_db, reports_root=reports_dir, fiscal_year="R7")
                self.assertEqual(inserted, 3)
                got = dst.execute("SELECT fiscal_year, pref_code, total_pdf_count, digitized_pdf_count FROM pdf_coverage ORDER BY pref_code").fetchall()
                self.assertEqual(got, rows)
            finally:
                dst.close()

    def test_fallback_when_reports_root_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_db = os.path.join(tmp, "base.db")
            self._create_base_fixture(base_db)
            missing_dir = os.path.join(tmp, "does_not_exist")
            rows = compute_pdf_coverage_rows(base_db, reports_root=missing_dir, fiscal_year="R7")
            self.assertEqual(
                rows,
                [
                    ("R7", "00", 2, 2),
                    ("R7", "01", 1, 1),
                    ("R7", "13", 0, 0),
                ],
            )

    def test_populate_public_quality_org_coverage_dedups_canonical_org(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_db = os.path.join(tmp, "base.db")
            pub_db = os.path.join(tmp, "public.db")

            bconn = sqlite3.connect(base_db)
            bconn.executescript(
                """
                CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT NOT NULL);
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT NOT NULL,
                    org_key TEXT NOT NULL,
                    pref_code TEXT NOT NULL,
                    org_category TEXT NOT NULL,
                    is_fund_management_org INTEGER NOT NULL DEFAULT 0,
                    is_diet_member_related_org INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    report_uid INTEGER
                );
                """
            )
            bconn.executemany(
                "INSERT INTO core_prefectures VALUES (?, ?)",
                [("00", "総務省"), ("13", "東京都")],
            )
            # Two catalog rows pointing to reports that map to the SAME canonical org_unique_entity_id
            bconn.executemany(
                "INSERT INTO r7_org_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("R7", "00:D:old1", "00", "政党", 0, 0, "digitized", 101),
                    ("R7", "13:D:old2", "13", "政党の支部", 0, 1, "digitized", 102),
                    ("R7", "13:U:zero1", "13", "その他の政治団体", 1, 0, "zero_excluded", None),
                    ("R7", "13:U:undig1", "13", "その他の政治団体", 0, 0, "undigitized", None),
                    ("R7", "13:U:nonrep1", "13", "その他の政治団体", 1, 1, "non_report", None),
                    ("R7", "13:U:nonrep2", "13", "未判定", 0, 0, "non_report", None),
                ],
            )
            bconn.commit()
            bconn.close()

            dst = sqlite3.connect(pub_db)
            dst.executescript(
                """
                CREATE TABLE organizations (
                    unique_entity_id TEXT PRIMARY KEY,
                    pref_code TEXT,
                    org_category TEXT,
                    is_fund_management_org INTEGER,
                    is_diet_member_related_org INTEGER
                );
                CREATE TABLE reports (
                    report_uid INTEGER PRIMARY KEY,
                    org_unique_entity_id TEXT,
                    fiscal_year TEXT,
                    income_current_year INTEGER,
                    total_expense INTEGER,
                    dues_amount INTEGER,
                    donation_individual INTEGER,
                    donation_corp INTEGER,
                    donation_political_org INTEGER,
                    donation_anonymous INTEGER,
                    business_income_total INTEGER,
                    loan_income_total INTEGER,
                    grant_income_total INTEGER,
                    other_income_total INTEGER,
                    ordinary_expense_total INTEGER,
                    political_expense_total INTEGER
                );
                INSERT INTO organizations VALUES ('D_CANON_1', '00', '政党', 0, 0);
                INSERT INTO reports VALUES (101, 'D_CANON_1', 'R7', 100, 50, 100, 0, 0, 0, 0, 0, 0, 0, 0, 50, 0);
                INSERT INTO reports VALUES (102, 'D_CANON_1', 'R7', 200, 50, 100, 0, 0, 0, 0, 0, 0, 0, 0, 50, 0);
                """
            )
            try:
                populate_public_quality_org_coverage(dst, base_db, fiscal_year="R7")
                cat_rows = dst.execute(
                    "SELECT dim_key, total_orgs, matched_orgs, adjusting_orgs, zero_excluded_orgs, undigitized_orgs "
                    "FROM quality_org_coverage WHERE dimension='category' ORDER BY sort_order"
                ).fetchall()
                self.assertEqual(
                    cat_rows,
                    [
                        ("政党", 1, 0, 1, 0, 0),
                        ("政治資金団体", 0, 0, 0, 0, 0),
                        ("政党の支部", 0, 0, 0, 0, 0),
                        ("その他の政治団体", 2, 0, 0, 1, 1),
                    ],
                )
                attr_rows = dst.execute(
                    "SELECT dim_key, total_orgs, matched_orgs, adjusting_orgs, zero_excluded_orgs, undigitized_orgs "
                    "FROM quality_org_coverage WHERE dimension='attribute' ORDER BY sort_order"
                ).fetchall()
                self.assertEqual(
                    attr_rows,
                    [
                        ("資金管理団体", 1, 0, 0, 1, 0),
                        ("国会議員関係政治団体", 0, 0, 0, 0, 0),
                    ],
                )
            finally:
                dst.close()


if __name__ == "__main__":
    unittest.main()
