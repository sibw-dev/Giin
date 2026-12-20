# -*- coding: utf-8 -*-
"""Unit tests for pdf_coverage export helper in pipeline.exporters."""

import os
import sqlite3
import tempfile
import unittest

from pipeline.exporters import compute_pdf_coverage_rows, populate_public_pdf_coverage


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


if __name__ == "__main__":
    unittest.main()
