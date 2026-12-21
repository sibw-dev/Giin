# -*- coding: utf-8 -*-
"""Unit tests for scripts/digitize_catalog_targets.py."""

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from scripts.build_r7_org_catalog import normalize_org_key
from scripts.digitize_catalog_targets import (
    _check_batch_db_status,
    _collect_target_report_file_ids,
    resolve_target_pdfs,
)


def _make_pdf(path: Path, pages: int = 1) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    for idx in range(pages):
        c.drawString(50, 750, f"page {idx + 1}")
        c.showPage()
    c.save()


class TestDigitizeCatalogTargets(unittest.TestCase):
    def test_resolve_target_pdfs_filters_non_report_base_and_zero_activity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reports_dir = root / "Reports" / "2025"
            reports_dir.mkdir(parents=True)
            base_db = root / "base.db"
            batch_db = root / "batch.db"
            cache_json = root / "cache.json"
            dl_csv = root / "dl.csv"
            cache_json.write_text('{"entries": []}', encoding="utf-8")
            dl_csv.write_text("保存ファイル名,ダウンロードURL,政治団体名/リンク名\n", encoding="utf-8")

            p_target_1 = reports_dir / "2025_東京都_テスト支部A.pdf"
            p_target_2 = reports_dir / "2025_東京都_記載の手引き.pdf"
            p_in_base = reports_dir / "2025_東京都_既取込支部.pdf"
            p_zero = reports_dir / "2025_東京都_ゼロ支部.pdf"
            _make_pdf(p_target_1, pages=2)
            _make_pdf(p_target_2, pages=1)
            _make_pdf(p_in_base, pages=1)
            _make_pdf(p_zero, pages=1)

            cbase = sqlite3.connect(str(base_db))
            cbase.executescript(
                """
                CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT NOT NULL);
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT, org_key TEXT, pref_code TEXT, official_org_name TEXT,
                    org_category TEXT, pdf_count INTEGER, sample_pdf_name TEXT, sample_pdf_url TEXT,
                    status TEXT
                );
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT);
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER, file_path TEXT);
                """
            )
            cbase.execute("INSERT INTO core_prefectures VALUES ('13', '東京都')")
            cbase.execute("INSERT INTO base_reports VALUES (1, 'R7')")
            cbase.execute("INSERT INTO pdf_files VALUES (10, 1, ?)", (str(p_in_base),))
            catalog_rows = [
                ("R7", f"13:U:{normalize_org_key('テスト支部A')}", "13", "テスト支部A", "政党の支部", 1, p_target_1.name, "", "undigitized"),
                ("R7", f"13:U:{normalize_org_key('記載の手引き')}", "13", "記載の手引き", "未判定", 1, p_target_2.name, "", "undigitized"),
                ("R7", f"13:U:{normalize_org_key('既取込支部')}", "13", "既取込支部", "政党の支部", 1, p_in_base.name, "", "undigitized"),
                ("R7", f"13:U:{normalize_org_key('ゼロ支部')}", "13", "ゼロ支部", "政党の支部", 1, p_zero.name, "", "undigitized"),
                ("R7", f"13:U:{normalize_org_key('欠損支部')}", "13", "欠損支部", "政党の支部", 1, "2025_東京都_欠損支部.pdf", "", "undigitized"),
                ("R7", f"13:U:{normalize_org_key('対象外団体')}", "13", "対象外団体", "その他の政治団体", 1, "other.pdf", "", "undigitized"),
            ]
            cbase.executemany("INSERT INTO r7_org_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", catalog_rows)
            cbase.commit()
            cbase.close()

            cbatch = sqlite3.connect(str(batch_db))
            cbatch.executescript(
                """
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT, is_zero_activity INTEGER DEFAULT 0);
                CREATE TABLE page_jobs (job_id INTEGER PRIMARY KEY, file_id INTEGER, page_no INTEGER, status TEXT, detected_form_no INTEGER);
                """
            )
            cbatch.executemany(
                "INSERT INTO pdf_files VALUES (?, ?, ?)",
                [
                    (1, str(p_zero), 1),
                    (2, str(p_target_1), 0),
                ],
            )
            cbatch.executemany(
                "INSERT INTO page_jobs VALUES (?, ?, ?, ?, ?)",
                [
                    (1, 1, 1, "done", 2),
                    (2, 2, 1, "done", 1),
                    (3, 2, 2, "pending", None),
                ],
            )
            cbatch.commit()
            cbatch.close()

            res = resolve_target_pdfs(
                base_db=base_db,
                reports_dir=reports_dir,
                categories=["政党の支部", "未判定"],
                batch_db=batch_db,
                cache_path=cache_json,
                download_list_csv=dl_csv,
            )
            self.assertEqual([os.path.basename(p) for p in res["matched_pdfs"]], [p_target_1.name])
            self.assertEqual(res["total_pages"], 2)
            self.assertEqual(len(res["skipped_non_report"]), 1)
            self.assertEqual(res["skipped_already_in_base"], 1)
            self.assertEqual(res["skipped_already_zero"], 1)
            self.assertEqual(res["missing_sample_fns"], ["2025_東京都_欠損支部.pdf"])

            status = _check_batch_db_status(batch_db, res["matched_pdfs"])
            self.assertEqual(status["already_in_batch"], 1)
            self.assertEqual(status["done"], 1)
            self.assertEqual(status["pending"], 1)

    def test_collect_target_report_file_ids_filters_zero_and_no_form(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            batch_db = Path(td) / "batch.db"
            conn = sqlite3.connect(str(batch_db))
            conn.executescript(
                """
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT, is_zero_activity INTEGER DEFAULT 0);
                CREATE TABLE page_jobs (job_id INTEGER PRIMARY KEY, file_id INTEGER, page_no INTEGER, status TEXT, detected_form_no INTEGER);
                """
            )
            conn.executemany(
                "INSERT INTO pdf_files VALUES (?, ?, ?)",
                [
                    (1, "/x/report_ok.pdf", 0),
                    (2, "/x/report_zero.pdf", 1),
                    (3, "/x/non_report.pdf", 0),
                    (4, "/x/untargeted.pdf", 0),
                ],
            )
            conn.executemany(
                "INSERT INTO page_jobs VALUES (?, ?, ?, ?, ?)",
                [
                    (1, 1, 1, "done", 2),
                    (2, 2, 1, "done", 2),
                    (3, 3, 1, "done", None),
                    (4, 4, 1, "done", 2),
                ],
            )
            conn.commit()
            conn.close()

            fids, stats = _collect_target_report_file_ids(
                batch_db,
                ["/x/report_ok.pdf", "/x/report_zero.pdf", "/x/non_report.pdf"],
            )
            self.assertEqual(fids, [1])
            self.assertEqual(
                stats,
                {"matched_in_batch": 3, "zero_activity": 1, "no_report_form": 1, "selected": 1},
            )

    def test_resolve_target_pdfs_diet_only_filters_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reports_dir = root / "Reports" / "2025"
            reports_dir.mkdir(parents=True)
            base_db = root / "base.db"
            cache_json = root / "cache.json"
            dl_csv = root / "dl.csv"
            cache_json.write_text('{"entries": []}', encoding="utf-8")
            dl_csv.write_text("保存ファイル名,ダウンロードURL,政治団体名/リンク名\n", encoding="utf-8")

            p_diet = reports_dir / "2025_東京都_国会議員関係A.pdf"
            p_non_diet = reports_dir / "2025_東京都_一般団体B.pdf"
            _make_pdf(p_diet, pages=2)
            _make_pdf(p_non_diet, pages=1)

            cbase = sqlite3.connect(str(base_db))
            cbase.executescript(
                """
                CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT NOT NULL);
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT, org_key TEXT, pref_code TEXT, official_org_name TEXT,
                    org_category TEXT, is_diet_member_related_org INTEGER DEFAULT 0,
                    pdf_count INTEGER, sample_pdf_name TEXT, sample_pdf_url TEXT,
                    status TEXT
                );
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT);
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER, file_path TEXT);
                """
            )
            cbase.execute("INSERT INTO core_prefectures VALUES ('13', '東京都')")
            cbase.executemany(
                "INSERT INTO r7_org_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("R7", f"13:U:{normalize_org_key('国会議員関係A')}", "13", "国会議員関係A", "その他の政治団体", 1, 1, p_diet.name, "", "undigitized"),
                    ("R7", f"13:U:{normalize_org_key('一般団体B')}", "13", "一般団体B", "その他の政治団体", 0, 1, p_non_diet.name, "", "undigitized"),
                ],
            )
            cbase.commit()
            cbase.close()

            res = resolve_target_pdfs(
                base_db=base_db,
                reports_dir=reports_dir,
                categories=[],
                cache_path=cache_json,
                download_list_csv=dl_csv,
                diet_only=True,
            )
            self.assertEqual([os.path.basename(p) for p in res["matched_pdfs"]], [p_diet.name])
            self.assertEqual(res["total_pages"], 2)

    def test_resolve_target_pdfs_fund_only_filters_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reports_dir = root / "Reports" / "2025"
            reports_dir.mkdir(parents=True)
            base_db = root / "base.db"
            cache_json = root / "cache.json"
            dl_csv = root / "dl.csv"
            cache_json.write_text('{"entries": []}', encoding="utf-8")
            dl_csv.write_text("保存ファイル名,ダウンロードURL,政治団体名/リンク名\n", encoding="utf-8")

            p_fund = reports_dir / "2025_東京都_資金管理A.pdf"
            p_other = reports_dir / "2025_東京都_一般団体B.pdf"
            _make_pdf(p_fund, pages=3)
            _make_pdf(p_other, pages=1)

            cbase = sqlite3.connect(str(base_db))
            cbase.executescript(
                """
                CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT NOT NULL);
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT, org_key TEXT, pref_code TEXT, official_org_name TEXT,
                    org_category TEXT, is_fund_management_org INTEGER DEFAULT 0,
                    pdf_count INTEGER, sample_pdf_name TEXT, sample_pdf_url TEXT,
                    status TEXT
                );
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT);
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER, file_path TEXT);
                """
            )
            cbase.execute("INSERT INTO core_prefectures VALUES ('13', '東京都')")
            cbase.executemany(
                "INSERT INTO r7_org_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    ("R7", f"13:U:{normalize_org_key('資金管理A')}", "13", "資金管理A", "その他の政治団体", 1, 1, p_fund.name, "", "undigitized"),
                    ("R7", f"13:U:{normalize_org_key('一般団体B')}", "13", "一般団体B", "その他の政治団体", 0, 1, p_other.name, "", "undigitized"),
                ],
            )
            cbase.commit()
            cbase.close()

            res = resolve_target_pdfs(
                base_db=base_db,
                reports_dir=reports_dir,
                categories=[],
                cache_path=cache_json,
                download_list_csv=dl_csv,
                fund_only=True,
            )
            self.assertEqual([os.path.basename(p) for p in res["matched_pdfs"]], [p_fund.name])
            self.assertEqual(res["total_pages"], 3)


if __name__ == "__main__":
    unittest.main()
