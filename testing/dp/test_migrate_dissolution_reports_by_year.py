# -*- coding: utf-8 -*-
"""Unit tests for scripts/migrate_dissolution_reports_by_year.py."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.io_utils import sha256_file
from scripts.migrate_dissolution_reports_by_year import (
    apply_migration_plan,
    build_migration_plan,
    detect_doc_kind,
    parse_reiwa_from_cover_text,
    parse_reiwa_from_fy_code,
    rename_with_year,
)


def _init_mock_base_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY);
        CREATE TABLE pdf_files (
            file_id INTEGER PRIMARY KEY,
            report_uid INTEGER NOT NULL,
            file_path TEXT NOT NULL UNIQUE,
            file_hash TEXT,
            source_pdf_url TEXT,
            FOREIGN KEY (report_uid) REFERENCES base_reports(report_uid) ON DELETE CASCADE
        );
        CREATE TABLE page_jobs (
            job_id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            status TEXT,
            FOREIGN KEY (file_id) REFERENCES pdf_files(file_id) ON DELETE CASCADE
        );
        CREATE TABLE form_01_cover (
            id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            fiscal_year TEXT,
            raw_text TEXT
        );
        CREATE TABLE core_reports (
            report_uid INTEGER PRIMARY KEY,
            local_pdf_path TEXT,
            source_pdf_name TEXT,
            parse_status TEXT,
            verified_status TEXT
        );
        CREATE TABLE r7_org_catalog (
            org_key TEXT PRIMARY KEY,
            report_uid INTEGER,
            sample_pdf_name TEXT
        );
        """
    )
    return conn


def _init_mock_batch_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE pdf_files (
            file_id INTEGER PRIMARY KEY,
            file_path TEXT NOT NULL UNIQUE,
            file_hash TEXT,
            is_zero_activity INTEGER DEFAULT 0,
            is_enriched INTEGER DEFAULT 0
        );
        CREATE TABLE page_jobs (
            job_id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            page_no INTEGER,
            status TEXT,
            structured_json TEXT,
            FOREIGN KEY (file_id) REFERENCES pdf_files(file_id) ON DELETE CASCADE
        );
        CREATE TABLE extracted_rows (
            row_id INTEGER PRIMARY KEY,
            file_id INTEGER NOT NULL,
            FOREIGN KEY (file_id) REFERENCES pdf_files(file_id) ON DELETE CASCADE
        );
        """
    )
    return conn


class TestMigrateDissolutionReportsByYear(unittest.TestCase):
    def test_parse_reiwa_and_noise_rejection(self):
        self.assertEqual(parse_reiwa_from_cover_text("令和7年分 政治資金収支報告書"), 7)
        self.assertEqual(parse_reiwa_from_cover_text("令 和 ６ 年 分"), 6)
        self.assertEqual(parse_reiwa_from_cover_text("令和八年分 収支報告書"), 8)
        self.assertEqual(parse_reiwa_from_cover_text("令和7年3月31日解散分"), 7)
        # Garbled OCR false positives must NOT match
        self.assertIsNone(parse_reiwa_from_cover_text("その R 1. 穀 H 四"))
        self.assertIsNone(parse_reiwa_from_cover_text("第17条の規定による"))
        self.assertEqual(parse_reiwa_from_fy_code("R7"), 7)
        self.assertEqual(parse_reiwa_from_fy_code("令和6年"), 6)
        self.assertIsNone(parse_reiwa_from_fy_code("R17"))

    def test_detect_doc_kind_and_rename(self):
        self.assertEqual(
            detect_doc_kind("", "政党交付金使途等報告書", "https://www.soumu.go.jp/SK20260327/a.pdf"),
            "shito",
        )
        self.assertEqual(detect_doc_kind("第8号様式 使途等報告書", "", ""), "shito")
        self.assertEqual(detect_doc_kind("その1 政治資金収支報告書", "", ""), "shushi")
        self.assertEqual(rename_with_year("2025_静岡県_解散_A.pdf", 2024), "2024_静岡県_解散_A.pdf")
        self.assertEqual(rename_with_year("2025_総務省_解散_B.pdf", 2025), "2025_総務省_解散_B.pdf")

    def test_dry_run_and_apply_moves_dedups_and_remaps_dbs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Reports"
            d_diss = root / "2025_dissolution"
            d_drop = root / "2025_dissolution_drop202"
            d_b1 = root / "2025_drop228_b1"
            d_2025 = root / "2025"
            for d in (d_diss, d_drop, d_b1, d_2025):
                d.mkdir(parents=True)
            phase1 = Path(tmp) / "phase1"
            phase1.mkdir()

            # 1. R6 shushi file -> Reports/2024/2024_静岡県_解散_テストA.pdf
            p_r6 = d_diss / "2025_静岡県_解散_テストA.pdf"
            p_r6.write_bytes(b"pdf-r6-shushi")

            # 2. R7 shushi file with internal duplicate in drop202 -> single survivor in Reports/2025/
            p_r7_surv = d_diss / "2025_総務省_解散_テストB.pdf"
            p_r7_dup = d_drop / "2025_総務省_解散_SD20260731_01_テストB.pdf"
            p_r7_surv.write_bytes(b"pdf-r7-dup-shared")
            p_r7_dup.write_bytes(b"pdf-r7-dup-shared")

            # 3. R8 shito file -> Reports/shito/2026/2026_総務省_解散_テストC.pdf
            p_r8_shito = d_diss / "2025_総務省_解散_テストC.pdf"
            p_r8_shito.write_bytes(b"pdf-r8-shito")

            # 4. External duplicate matching existing Reports/2025/
            p_ext = d_2025 / "2025_香川県_既存.pdf"
            p_ext_dup = d_b1 / "2025_香川県_重複.pdf"
            p_ext.write_bytes(b"pdf-ext-same")
            p_ext_dup.write_bytes(b"pdf-ext-same")

            base_db = phase1 / "base.db"
            batch_db = phase1 / "batch.db"
            bconn = _init_mock_base_db(base_db)
            bconn.executemany("INSERT INTO base_reports VALUES (?)", [(1,), (2,), (3,), (4,)])
            bconn.executemany(
                "INSERT INTO pdf_files VALUES (?, ?, ?, ?, ?)",
                [
                    (1, 1, str(p_r6), sha256_file(p_r6), ""),
                    (2, 2, str(p_r7_surv), sha256_file(p_r7_surv), ""),
                    (3, 3, str(p_ext), sha256_file(p_ext), ""),
                    (4, 4, str(p_ext_dup), sha256_file(p_ext_dup), ""),
                ],
            )
            bconn.executemany(
                "INSERT INTO form_01_cover VALUES (?, ?, ?, ?)",
                [
                    (1, 1, "R6", "令和6年分 政治資金収支報告書"),
                    (2, 2, "R7", "令和7年分 政治資金収支報告書"),
                ],
            )
            bconn.executemany(
                "INSERT INTO core_reports VALUES (?, ?, ?, ?, ?)",
                [
                    (1, str(p_r6), p_r6.name, "parsed", "verified"),
                    (2, str(p_r7_surv), p_r7_surv.name, "parsed", "verified"),
                    (3, str(p_ext), p_ext.name, "parsed", "verified"),
                    (4, str(p_ext_dup), p_ext_dup.name, "pending", None),
                ],
            )
            bconn.execute("INSERT INTO r7_org_catalog VALUES ('org1', 1, ?)", (p_r6.name,))
            bconn.commit()
            bconn.close()

            btconn = _init_mock_batch_db(batch_db)
            btconn.executemany(
                "INSERT INTO pdf_files VALUES (?, ?, ?, ?, ?)",
                [
                    (1, str(p_r7_dup), sha256_file(p_r7_dup), 0, 1),
                    (2, str(p_r8_shito), sha256_file(p_r8_shito), 0, 0),
                ],
            )
            btconn.execute(
                "INSERT INTO page_jobs VALUES (1, 2, 1, 'done', ?)",
                ('{"raw_text": "令和8年分 第8号様式 政党交付金使途等報告書"}',),
            )
            btconn.commit()
            btconn.close()

            # Dry-run must be non-destructive
            plan, summary = build_migration_plan(
                reports_root=root,
                source_dir_names=("2025_dissolution", "2025_dissolution_drop202", "2025_drop228_b1"),
                base_db=base_db,
                batch_dbs=[batch_db],
                phase1_dir=phase1,
                ocr_missing=False,
            )
            self.assertEqual(summary["needs_review_count"], 0)
            self.assertEqual(summary["move_count"], 3)
            self.assertEqual(summary["delete_dup_count"], 2)
            self.assertTrue(p_r6.exists())
            self.assertTrue(d_diss.exists())

            # Apply
            res = apply_migration_plan(
                plan_records=plan,
                reports_root=root,
                source_dir_names=("2025_dissolution", "2025_dissolution_drop202", "2025_drop228_b1"),
                base_db=base_db,
                batch_dbs=[batch_db],
            )
            self.assertEqual(res["moved_files"], 3)
            self.assertEqual(res["deleted_dups"], 2)
            self.assertEqual(sorted(res["removed_dirs"]), ["2025_dissolution", "2025_dissolution_drop202", "2025_drop228_b1"])
            self.assertFalse(d_diss.exists())
            self.assertFalse(d_drop.exists())
            self.assertFalse(d_b1.exists())
            self.assertTrue((root / "2024" / "2024_静岡県_解散_テストA.pdf").is_file())
            self.assertTrue((root / "2025" / "2025_総務省_解散_テストB.pdf").is_file())
            self.assertTrue((root / "shito" / "2026" / "2026_総務省_解散_テストC.pdf").is_file())
            self.assertTrue(p_ext.is_file())

            # Verify base.db remap & duplicate report merge
            bchk = sqlite3.connect(str(base_db))
            try:
                old_cnt = bchk.execute(
                    "SELECT COUNT(*) FROM pdf_files WHERE file_path LIKE '%2025_dissolution%' OR file_path LIKE '%2025_drop228_b1%'"
                ).fetchone()[0]
                self.assertEqual(old_cnt, 0)
                r1 = bchk.execute("SELECT local_pdf_path, source_pdf_name FROM core_reports WHERE report_uid = 1").fetchone()
                self.assertTrue(r1[0].endswith("2024_静岡県_解散_テストA.pdf"))
                self.assertEqual(r1[1], "2024_静岡県_解散_テストA.pdf")
                cat1 = bchk.execute("SELECT sample_pdf_name FROM r7_org_catalog WHERE org_key = 'org1'").fetchone()[0]
                self.assertEqual(cat1, "2024_静岡県_解散_テストA.pdf")
                self.assertEqual(bchk.execute("SELECT COUNT(*) FROM core_reports").fetchone()[0], 3)
            finally:
                bchk.close()

            # Verify batch.db remap
            btchk = sqlite3.connect(str(batch_db))
            try:
                bt_paths = sorted(Path(r[0]).name for r in btchk.execute("SELECT file_path FROM pdf_files").fetchall())
                self.assertEqual(bt_paths, ["2025_総務省_解散_テストB.pdf", "2026_総務省_解散_テストC.pdf"])
            finally:
                btchk.close()

    def test_collision_with_different_hash_fails_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Reports"
            d_diss = root / "2025_dissolution"
            d_2025 = root / "2025"
            d_diss.mkdir(parents=True)
            d_2025.mkdir(parents=True)
            phase1 = Path(tmp) / "phase1"
            phase1.mkdir()

            p_src = d_diss / "2025_総務省_衝突.pdf"
            p_dst = d_2025 / "2025_総務省_衝突.pdf"
            p_src.write_bytes(b"content-A")
            p_dst.write_bytes(b"content-B")

            base_db = phase1 / "base.db"
            bconn = _init_mock_base_db(base_db)
            bconn.execute("INSERT INTO base_reports VALUES (1)")
            bconn.execute("INSERT INTO pdf_files VALUES (1, 1, ?, ?, '')", (str(p_src), sha256_file(p_src)))
            bconn.execute("INSERT INTO form_01_cover VALUES (1, 1, 'R7', '令和7年分 収支報告書')")
            bconn.commit()
            bconn.close()

            with self.assertRaises(RuntimeError) as ctx:
                build_migration_plan(
                    reports_root=root,
                    source_dir_names=("2025_dissolution",),
                    base_db=base_db,
                    batch_dbs=[],
                    phase1_dir=phase1,
                    ocr_missing=False,
                )
            self.assertIn("EXTERNAL_COLLISION", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
