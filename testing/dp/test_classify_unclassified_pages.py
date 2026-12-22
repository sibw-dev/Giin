# -*- coding: utf-8 -*-
"""100% offline unit tests for scripts/classify_unclassified_pages_gemini_decision2.py."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.base_db import init_base_db_schema
from scripts.classify_unclassified_pages_gemini_decision2 import (
    CHOICE_TO_FORM_NO,
    apply_classifications_to_base_db,
    build_decision_payload,
    parse_decision_result,
    select_unclassified_page_targets,
)


class TestClassifyUnclassifiedPages(unittest.TestCase):
    def test_build_decision_payload_structure(self) -> None:
        target = {"local_pdf_path": "D:/Reports/2025_東京都_テスト.pdf", "page_no": 3, "total_pages": 12}
        payload = build_decision_payload(target, "BBBB")
        self.assertEqual(payload["model"], "gemini-decision-2")
        self.assertEqual(payload["input"][1]["resolution"], "medium")
        self.assertEqual(payload["input"][1]["data"], "BBBB")
        self.assertIn("form_class", payload["questions"])
        self.assertIn("is_struck_through", payload["questions"])
        self.assertEqual(len(payload["questions"]["form_class"]["criteria"]), len(CHOICE_TO_FORM_NO))

    def test_parse_decision_result_cost_and_guards(self) -> None:
        target = {"job_id": 10, "report_uid": 1, "file_id": 1, "page_no": 3, "total_pages": 12, "local_pdf_path": "a.pdf"}
        ok_resp = {
            "answers": {
                "form_class": {"choice": "form_05_grants", "confidence": 0.92},
                "is_struck_through": {"noul": 0.05},
            },
            "usage": {"total_input_tokens": 1000},
            "_latency_sec": 0.5,
        }
        r_ok = parse_decision_result(target, ok_resp)
        self.assertEqual(r_ok["mapped_form_no"], 5)
        self.assertTrue(r_ok["eligible_apply"])
        self.assertAlmostEqual(r_ok["est_cost_usd"], 0.0001, places=6)

        # Struck-through page must NOT be eligible
        struck_resp = {
            "answers": {
                "form_class": {"choice": "form_02_summary", "confidence": 0.95},
                "is_struck_through": {"noul": 0.88},
            },
            "usage": {"total_input_tokens": 1000},
        }
        r_struck = parse_decision_result(target, struck_resp)
        self.assertFalse(r_struck["eligible_apply"])

        # Low confidence must NOT be eligible
        low_resp = {
            "answers": {
                "form_class": {"choice": "form_13_expense_summary", "confidence": 0.60},
                "is_struck_through": {"noul": 0.01},
            },
            "usage": {"total_input_tokens": 1000},
        }
        r_low = parse_decision_result(target, low_resp)
        self.assertFalse(r_low["eligible_apply"])

    def test_select_and_apply_never_overwrite_positive_form_no(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_base_db_schema(conn)
        now = "2026-12-23T00:00:00Z"
        conn.execute(
            "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
            "VALUES (1, 'R7', '13', 'prefecture', 'G|13|1', 'regular', 0, 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
            "VALUES (1, 1, 1, 1, 'test.pdf', 'h1', 5, ?)",
            (now,),
        )
        for pno, fno in [(1, 1), (2, None), (3, 0), (4, 13)]:
            conn.execute(
                "INSERT INTO page_jobs (file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, updated_at) "
                "VALUES (1, ?, ?, 'standard', 'done', 0, 0, ?)",
                (pno, fno, now),
            )
        targets = select_unclassified_page_targets(conn, all_unclassified=True, check_file_exists=False)
        self.assertEqual([t["page_no"] for t in targets], [2, 3])
        jid_map = {t["page_no"]: t["job_id"] for t in targets}
        jid_p1 = int(conn.execute("SELECT job_id FROM page_jobs WHERE file_id=1 AND page_no=1").fetchone()[0])

        stats = apply_classifications_to_base_db(
            conn,
            [
                {"job_id": jid_map[2], "mapped_form_no": 2, "confidence": 0.90, "is_struck_prob": 0.02, "error": ""},
                {"job_id": jid_map[3], "mapped_form_no": 5, "confidence": 0.50, "is_struck_prob": 0.02, "error": ""},  # low conf
                {"job_id": jid_p1, "mapped_form_no": 15, "confidence": 0.99, "is_struck_prob": 0.0, "error": ""},  # must NOT overwrite form_no=1
            ],
            min_confidence=0.75,
        )
        self.assertEqual(stats["updated_rows"], 1)
        self.assertEqual(stats["skipped_low_conf"], 1)
        got = dict(conn.execute("SELECT page_no, form_no FROM page_jobs WHERE file_id=1").fetchall())
        self.assertEqual(got[1], 1)
        self.assertEqual(got[2], 2)
        self.assertEqual(got[3], 0)
        self.assertEqual(got[4], 13)
        conn.close()


if __name__ == "__main__":
    unittest.main()
