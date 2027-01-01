# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 230 priority-ordered background OCR queue & promotion gate."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from pipeline.base_db.schema import connect_base_db, init_base_db_schema
from pipeline.db import (
    claim_next_pending_job,
    commit_page_result,
    connect_db,
    get_priority_queue_summary,
    get_promotable_file_ids,
    init_schema,
    mark_files_promoted,
    register_pdf_files,
    update_file_priorities,
)
from run_batch import _read_control_state
from scripts.bg_ocr_daemon import select_enqueue_pdfs, write_control_state
from scripts.promote_bg_ocr_wave import promote_wave


def _make_tiny_pdf(path: Path, pages: int = 2) -> None:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(200, 200)
    doc.save(str(path))
    doc.close()


class _FakeAbrResolver:
    def preflight_check(self) -> None:
        pass

    def close(self) -> None:
        pass

    def resolve(self, address: str):
        return None


class _FakeCorpResolver:
    def preflight_check(self) -> None:
        pass

    def close(self) -> None:
        pass

    def resolve(self, name: str, pref_code: str = ""):
        return None


class TestBgOcrQueue(unittest.TestCase):
    def test_priority_preemption_standard_and_son2_first(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            p8 = tdir / "2025_東京都_p8.pdf"
            p7 = tdir / "2025_総務省_p7.pdf"
            p5 = tdir / "2025_大阪府_p5_urgent.pdf"
            _make_tiny_pdf(p8, pages=3)
            _make_tiny_pdf(p7, pages=3)
            _make_tiny_pdf(p5, pages=3)

            conn = connect_db(str(tdir / "q.db"))
            init_schema(conn)
            register_pdf_files(conn, pdf_paths=[str(p8)], priority_rank=8, wave_tag="p8_13")
            register_pdf_files(conn, pdf_paths=[str(p7)], priority_rank=7, wave_tag="p7_soumu")

            # First job must be p7 (page 2 first when prefer_son2_first=True)
            j1 = claim_next_pending_job(conn, prefer_son2_first=True)
            self.assertIsNotNone(j1)
            self.assertEqual(Path(j1["file_path"]).name, p7.name)
            self.assertEqual(int(j1["page_no"]), 2)

            # Inject urgent priority 5 dynamically mid-run
            register_pdf_files(conn, pdf_paths=[str(p5)], priority_rank=5, wave_tag="p5_urgent")

            # Next claim MUST preempt p7 and pick p5!
            j2 = claim_next_pending_job(conn, prefer_son2_first=True)
            self.assertIsNotNone(j2)
            self.assertEqual(Path(j2["file_path"]).name, p5.name)
            self.assertEqual(int(j2["page_no"]), 2)

            # Standard mode also respects priority 5 < 7 < 8
            j3 = claim_next_pending_job(conn, prefer_son2_first=False)
            self.assertIsNotNone(j3)
            self.assertEqual(Path(j3["file_path"]).name, p5.name)

            # Upgrade p8 to priority 1 -> preempts p7!
            updated = update_file_priorities(conn, [str(p8)], priority_rank=1, wave_tag="p1_hotfix")
            self.assertEqual(updated, 1)
            j4 = claim_next_pending_job(conn, prefer_son2_first=False)
            self.assertIsNotNone(j4)
            self.assertEqual(Path(j4["file_path"]).name, p8.name)
            conn.close()

    def test_legacy_schema_migration_compat(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dbp = Path(td) / "legacy.db"
            conn = sqlite3.connect(str(dbp))
            conn.executescript("""
                CREATE TABLE pdf_files (
                    file_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL UNIQUE,
                    file_hash TEXT NOT NULL,
                    total_pages INTEGER NOT NULL,
                    registered_at TEXT NOT NULL
                );
                INSERT INTO pdf_files VALUES (1, 'old.pdf', 'abc', 1, '2026-01-01T00:00:00Z');
            """)
            conn.commit()
            conn.close()

            c2 = connect_db(str(dbp))
            init_schema(c2)
            cols = {r[1] for r in c2.execute("PRAGMA table_info(pdf_files)").fetchall()}
            self.assertTrue({"priority_rank", "sub_priority", "wave_tag", "promoted_at"}.issubset(cols))
            row = c2.execute("SELECT priority_rank, sub_priority, wave_tag, promoted_at FROM pdf_files WHERE file_id=1").fetchone()
            self.assertEqual((row[0], row[1], row[2], row[3]), (8, 0, "", None))
            c2.close()

    def test_enqueue_strictly_excludes_detached_r6_and_non_undigitized(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            rdir = tdir / "Reports" / "2025"
            rdir.mkdir(parents=True)
            names = [
                "2025_総務省_valid_p7.pdf",
                "2025_総務省_detached_r6.pdf",
                "2025_総務省_inactive_r7.pdf",
                "2025_総務省_already_active.pdf",
                "2025_総務省_non_report.pdf",
                "2025_総務省_zero_excl.pdf",
            ]
            for nm in names:
                _make_tiny_pdf(rdir / nm, pages=1)

            base_db = tdir / "base.db"
            bc = connect_base_db(str(base_db))
            init_base_db_schema(bc)
            bc.execute("""
                CREATE TABLE IF NOT EXISTS r7_org_catalog (
                    fiscal_year TEXT, org_key TEXT, pref_code TEXT,
                    official_org_name TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                    status TEXT, sample_pdf_name TEXT
                )
            """)
            cat_rows = [
                ("R7", "k1", "00", "有効P7", "その他の政治団体", 0, 0, "undigitized", names[0]),
                ("R7", "k2", "00", "R6離脱", "その他の政治団体", 0, 0, "undigitized", names[1]),
                ("R7", "k3", "00", "非活性", "その他の政治団体", 0, 0, "undigitized", names[2]),
                ("R7", "k4", "00", "既存R7", "その他の政治団体", 0, 0, "undigitized", names[3]),
                ("R7", "k5", "00", "非対象", "その他の政治団体", 0, 0, "non_report", names[4]),
                ("R7", "k6", "00", "ゼロ除外", "その他の政治団体", 0, 0, "zero_excluded", names[5]),
            ]
            try:
                bc.executemany("INSERT INTO r7_org_catalog VALUES (?,?,?,?,?,?,?,?,?)", cat_rows)
                bc.execute(
                    "INSERT INTO base_reports(report_uid, pref_code, org_name_listed, fiscal_year, report_group_key, is_active, created_at, updated_at) "
                    "VALUES (1, '00', 'R6離脱', 'R6', 'g1', 1, 'now', 'now')"
                )
                bc.execute(
                    "INSERT INTO base_reports(report_uid, pref_code, org_name_listed, fiscal_year, report_group_key, is_active, created_at, updated_at) "
                    "VALUES (2, '00', '非活性', 'R7', 'g2', 0, 'now', 'now')"
                )
                bc.execute(
                    "INSERT INTO base_reports(report_uid, pref_code, org_name_listed, fiscal_year, report_group_key, is_active, created_at, updated_at) "
                    "VALUES (3, '00', '既存R7', 'R7', 'g3', 1, 'now', 'now')"
                )
                bc.execute("INSERT INTO pdf_files(file_id, report_uid, file_path, file_hash, part_no, total_pages, registered_at) VALUES (1, 1, ?, 'h1', 1, 1, 'now')", (str(rdir / names[1]),))
                bc.execute("INSERT INTO pdf_files(file_id, report_uid, file_path, file_hash, part_no, total_pages, registered_at) VALUES (2, 2, ?, 'h2', 1, 1, 'now')", (str(rdir / names[2]),))
                bc.execute("INSERT INTO pdf_files(file_id, report_uid, file_path, file_hash, part_no, total_pages, registered_at) VALUES (3, 3, ?, 'h3', 1, 1, 'now')", (str(rdir / names[3]),))
                bc.commit()
            finally:
                bc.close()

            res = select_enqueue_pdfs(base_db, rdir, soumu_p7_only=True)
            self.assertEqual([Path(p).name for p in res["selected"]], [names[0]])
            self.assertEqual(res["counts"]["candidates"], 4)
            self.assertEqual(res["counts"]["skipped_detached_r6_or_inactive"], 2)
            self.assertEqual(res["counts"]["skipped_already_active_r7"], 1)

            # Also verify pdf_list mode strictly blocks non_report / zero_excluded
            res2 = select_enqueue_pdfs(base_db, rdir, pdf_list=[str(rdir / n) for n in names])
            self.assertEqual([Path(p).name for p in res2["selected"]], [names[0]])
            self.assertEqual(res2["counts"]["skipped_detached_r6_or_inactive"], 2)
            self.assertEqual(res2["counts"]["skipped_already_active_r7"], 1)
            self.assertEqual(res2["counts"]["skipped_blocked_catalog_status"], 2)

    def test_control_file_pause_throttle_stop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cf = Path(td) / "ctl.json"
            self.assertEqual(_read_control_state(str(cf)), ("running", None))
            write_control_state(cf, state="paused", max_active_workers=2)
            self.assertEqual(_read_control_state(str(cf)), ("paused", 2))
            write_control_state(cf, max_active_workers=5)
            self.assertEqual(_read_control_state(str(cf)), ("paused", 5))
            write_control_state(cf, state="running")
            self.assertEqual(_read_control_state(str(cf)), ("running", 5))
            write_control_state(cf, state="stopping")
            self.assertEqual(_read_control_state(str(cf)), ("stopping", 5))

    def test_promote_wave_excludes_incomplete_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            p_done = tdir / "2025_総務省_完了テスト会.pdf"
            p_zero = tdir / "2025_総務省_ゼロテスト会.pdf"
            p_pend = tdir / "2025_総務省_未完テスト会.pdf"
            for p in (p_done, p_zero, p_pend):
                _make_tiny_pdf(p, pages=2)

            qdb = tdir / "q.db"
            qc = connect_db(str(qdb))
            init_schema(qc)
            register_pdf_files(qc, pdf_paths=[str(p_done), str(p_zero), str(p_pend)], preserve_order=True, priority_rank=7, wave_tag="p7_soumu")

            f_done = qc.execute("SELECT file_id FROM pdf_files WHERE file_path=?", (str(p_done.resolve()),)).fetchone()[0]
            f_zero = qc.execute("SELECT file_id FROM pdf_files WHERE file_path=?", (str(p_zero.resolve()),)).fetchone()[0]

            # Complete p_done (form 1 + form 2 with balanced zeros)
            j1 = qc.execute("SELECT job_id FROM page_jobs WHERE file_id=? AND page_no=1", (f_done,)).fetchone()[0]
            j2 = qc.execute("SELECT job_id FROM page_jobs WHERE file_id=? AND page_no=2", (f_done,)).fetchone()[0]
            commit_page_result(qc, j1, f_done, 1, [], 0, detected_form_no=1, structured_json=json.dumps({"org_name_raw": "完了テスト会", "fiscal_year": "R7"}))
            commit_page_result(qc, j2, f_done, 2, [], 0, detected_form_no=2, structured_json=json.dumps({"total_income": 1000, "carry_over_prev": 0, "income_current_year": 1000, "total_expense": 0, "carry_over_next": 1000, "dues_amount": 1000}))

            # Complete p_zero as zero_activity
            jz1 = qc.execute("SELECT job_id FROM page_jobs WHERE file_id=? AND page_no=1", (f_zero,)).fetchone()[0]
            jz2 = qc.execute("SELECT job_id FROM page_jobs WHERE file_id=? AND page_no=2", (f_zero,)).fetchone()[0]
            commit_page_result(qc, jz1, f_zero, 1, [], 0, detected_form_no=1, is_skipped=1)
            commit_page_result(qc, jz2, f_zero, 2, [], 0, detected_form_no=2, structured_json=json.dumps({"total_income": 0, "carry_over_prev": 0, "income_current_year": 0, "total_expense": 0, "carry_over_next": 0}))
            with qc:
                qc.execute("UPDATE pdf_files SET is_zero_activity=1 WHERE file_id=?", (f_zero,))

            # Leave p_pend incomplete
            nz, z = get_promotable_file_ids(qc, wave_tag="p7_soumu")
            self.assertEqual(nz, [f_done])
            self.assertEqual(z, [f_zero])
            summary = get_priority_queue_summary(qc)
            self.assertEqual(summary[0]["promotable_files"], 2)
            self.assertEqual(summary[0]["total_files"], 3)
            qc.close()

            base_db = tdir / "base.db"
            bc = connect_base_db(str(base_db))
            init_base_db_schema(bc)
            bc.execute("""
                CREATE TABLE IF NOT EXISTS r7_org_catalog (
                    fiscal_year TEXT, org_key TEXT, pref_code TEXT,
                    official_org_name TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                    status TEXT, sample_pdf_name TEXT
                )
            """)
            bc.execute("INSERT INTO r7_org_catalog VALUES ('R7','kz','00','ゼロテスト会','その他の政治団体',0,0,'undigitized',?)", (p_zero.name,))
            bc.commit()
            bc.close()

            r1 = promote_wave(
                qdb,
                base_db,
                wave_tag="p7_soumu",
                execute=True,
                out_dir=tdir / "out",
                address_resolver=_FakeAbrResolver(),
                corp_resolver=_FakeCorpResolver(),
            )
            self.assertEqual(r1["promotable_non_zero_files"], 1)
            self.assertEqual(r1["promotable_zero_files"], 1)
            self.assertEqual(r1["zero_catalog_updated"], 1)
            self.assertEqual(r1["marked_promoted"], 2)
            self.assertEqual(r1["audit"]["exact_count"], 1)
            self.assertEqual(r1["audit"]["mismatch_count"], 0)

            # Second run MUST be strictly idempotent (0 promotable)
            r2 = promote_wave(
                qdb,
                base_db,
                wave_tag="p7_soumu",
                execute=True,
                out_dir=tdir / "out",
                address_resolver=_FakeAbrResolver(),
                corp_resolver=_FakeCorpResolver(),
            )
            self.assertEqual(r2["promotable_non_zero_files"], 0)
            self.assertEqual(r2["promotable_zero_files"], 0)


if __name__ == "__main__":
    unittest.main()
