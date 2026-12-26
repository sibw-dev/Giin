# -*- coding: utf-8 -*-
"""Unit tests for quality_priority_matrix_history export in pipeline/exporters.py."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from unittest import mock

from pipeline.exporters import (
    _QUALITY_PRIORITY_MATRIX_TABLE_DDL,
    export_public_db,
    populate_public_quality_priority_matrix_history,
)


def _create_sample_matrix_db(conn: sqlite3.Connection, matched_p3: int, adjusting_p3: int) -> None:
    conn.execute(_QUALITY_PRIORITY_MATRIX_TABLE_DDL)
    conn.execute(
        """
        INSERT OR REPLACE INTO quality_priority_matrix (
            fiscal_year, priority_rank, attr_key, attr_label, is_known_only,
            total_orgs, zero_excluded_orgs, undigitized_orgs, digitized_orgs,
            matched_orgs, adjusting_orgs,
            reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
            reconcil_below_50k_pairs, reconcil_amount_mismatch, reconcil_omission_suspect,
            reconcil_counterparty_missing, phase_label
        ) VALUES (
            'R7', 3, 'diet_related', '国会議員関係政治団体', 0,
            100, 10, 0, 90,
            ?, ?,
            50, 10, 20,
            20, 5, 10,
            5, 'データ化済・調整中＆突合残'
        )
        """,
        (matched_p3, adjusting_p3),
    )
    conn.commit()


class TestQualityPriorityMatrixHistory(unittest.TestCase):
    def test_no_duplicate_when_current_matches_latest_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            initial = {
                "version": 1,
                "snapshots": [
                    {
                        "snapshot_id": "2026-12-23_s1",
                        "recorded_at": "2026-12-23",
                        "label": "12/23 (Drop 140)",
                        "fiscal_year": "R7",
                        "rows": [
                            {
                                "priority_rank": 3,
                                "key": "diet_related",
                                "label": "国会議員関係政治団体",
                                "total_orgs": 100,
                                "zero_excluded_orgs": 10,
                                "undigitized_orgs": 0,
                                "coverage_rate": 100.0,
                                "digitized_orgs": 90,
                                "matched_orgs": 80,
                                "adjusting_orgs": 10,
                                "adjusting_rate": 11.1,
                                "reconcil_total_pairs": 50,
                                "reconcil_matched_pairs": 10,
                                "reconcil_actionable_pairs": 20,
                                "reconcil_below_50k_pairs": 20,
                                "reconcil_account_asymmetry_pairs": 0,
                                "reconcil_cross_entity_pairs": 0,
                                "reconcil_amount_mismatch": 5,
                                "reconcil_omission_suspect": 10,
                                "reconcil_undigitized": 0,
                                "reconcil_counterparty_missing": 5,
                            }
                        ],
                    }
                ],
            }
            hpath.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            try:
                _create_sample_matrix_db(conn, matched_p3=80, adjusting_p3=10)
                cnt = populate_public_quality_priority_matrix_history(
                    conn, fiscal_year="R7", history_path=hpath, auto_append=True
                )
                self.assertEqual(cnt, 1)
                saved = json.loads(hpath.read_text(encoding="utf-8"))
                self.assertEqual(len(saved["snapshots"]), 1)
            finally:
                conn.close()

    def test_auto_appends_when_current_matrix_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            initial = {
                "version": 1,
                "snapshots": [
                    {
                        "snapshot_id": "2026-12-23_s1",
                        "recorded_at": "2026-12-23",
                        "label": "12/23 (Drop 140)",
                        "fiscal_year": "R7",
                        "rows": [
                            {
                                "priority_rank": 3,
                                "key": "diet_related",
                                "label": "国会議員関係政治団体",
                                "total_orgs": 100,
                                "zero_excluded_orgs": 10,
                                "undigitized_orgs": 0,
                                "coverage_rate": 100.0,
                                "digitized_orgs": 90,
                                "matched_orgs": 80,
                                "adjusting_orgs": 10,
                                "adjusting_rate": 11.1,
                                "reconcil_total_pairs": 50,
                                "reconcil_matched_pairs": 10,
                                "reconcil_actionable_pairs": 20,
                                "reconcil_below_50k_pairs": 20,
                                "reconcil_account_asymmetry_pairs": 0,
                                "reconcil_cross_entity_pairs": 0,
                                "reconcil_amount_mismatch": 5,
                                "reconcil_omission_suspect": 10,
                                "reconcil_undigitized": 0,
                                "reconcil_counterparty_missing": 5,
                            }
                        ],
                    }
                ],
            }
            hpath.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            try:
                _create_sample_matrix_db(conn, matched_p3=85, adjusting_p3=5)
                cnt = populate_public_quality_priority_matrix_history(
                    conn, fiscal_year="R7", history_path=hpath, auto_append=True
                )
                self.assertEqual(cnt, 2)
                saved = json.loads(hpath.read_text(encoding="utf-8"))
                self.assertEqual(len(saved["snapshots"]), 2)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["matched_orgs"], 85)
                self.assertAlmostEqual(saved["snapshots"][1]["rows"][0]["adjusting_rate"], 5.6)

                db_rows = conn.execute(
                    "SELECT snapshot_order, snapshot_id, matched_orgs, adjusting_rate "
                    "FROM quality_priority_matrix_history ORDER BY snapshot_order"
                ).fetchall()
                self.assertEqual(len(db_rows), 2)
                self.assertEqual(db_rows[0][0], 0)
                self.assertEqual(db_rows[1][0], 1)
                self.assertEqual(db_rows[1][2], 85)
            finally:
                conn.close()

    def test_populates_quality_mece_history_from_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            initial = {
                "version": 1,
                "snapshots": [
                    {
                        "snapshot_id": "2026-12-24_drop143",
                        "recorded_at": "2026-12-24",
                        "label": "12/24 (Drop 143)",
                        "fiscal_year": "R7",
                        "rows": [],
                        "mece_rows": [
                            {
                                "category_order": 3,
                                "key": "party_branch",
                                "label": "政党の支部",
                                "has_reconcil_split": True,
                                "verified_full": 220,
                                "matched_no_unmatch": 979,
                                "matched_has_unmatch": 3430,
                                "adjusting": 3271,
                                "zero_excluded": 245,
                                "undigitized": 0,
                                "total_orgs": 8145,
                            }
                        ],
                    }
                ],
            }
            hpath.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            try:
                populate_public_quality_priority_matrix_history(
                    conn, fiscal_year="R7", history_path=hpath, auto_append=False
                )
                rows = conn.execute(
                    "SELECT category_key, has_reconcil_split, verified_full, matched_no_unmatch, "
                    "matched_has_unmatch, adjusting, zero_excluded, undigitized, total_orgs "
                    "FROM quality_mece_history"
                ).fetchall()
                self.assertEqual(rows, [("party_branch", 1, 220, 979, 3430, 3271, 245, 0, 8145)])
            finally:
                conn.close()

    def test_strips_latest_suffix_from_older_snapshots_and_roundtrips_five_four_buckets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            initial = {
                "version": 1,
                "snapshots": [
                    {
                        "snapshot_id": "2026-12-25_auto",
                        "recorded_at": "2026-12-25",
                        "label": "12/25 (最新)",
                        "fiscal_year": "R7",
                        "rows": [
                            {
                                "priority_rank": 3,
                                "key": "diet_related",
                                "label": "国会議員関係政治団体",
                                "total_orgs": 100,
                                "zero_excluded_orgs": 10,
                                "undigitized_orgs": 0,
                                "coverage_rate": 100.0,
                                "digitized_orgs": 90,
                                "matched_orgs": 80,
                                "adjusting_orgs": 10,
                                "adjusting_rate": 11.1,
                                "reconcil_total_pairs": 50,
                                "reconcil_matched_pairs": 10,
                                "reconcil_actionable_pairs": 20,
                            }
                        ],
                    }
                ],
            }
            hpath.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            try:
                _create_sample_matrix_db(conn, matched_p3=85, adjusting_p3=5)
                cnt = populate_public_quality_priority_matrix_history(
                    conn, fiscal_year="R7", history_path=hpath, auto_append=True
                )
                self.assertEqual(cnt, 2)
                saved = json.loads(hpath.read_text(encoding="utf-8"))
                self.assertEqual(saved["snapshots"][0]["label"], "12/25")
                self.assertTrue(saved["snapshots"][1]["label"].endswith("(最新)"))
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_below_50k_pairs"], 20)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_account_asymmetry_pairs"], 0)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_cross_entity_pairs"], 0)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_amount_mismatch"], 5)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_omission_suspect"], 10)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_undigitized"], 0)
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_counterparty_missing"], 5)

                # Legacy row must keep NULL (no fabricated history), new row has exact integers
                db_rows = conn.execute(
                    "SELECT snapshot_label, reconcil_below_50k_pairs, reconcil_account_asymmetry_pairs, "
                    "reconcil_amount_mismatch, reconcil_undigitized "
                    "FROM quality_priority_matrix_history ORDER BY snapshot_order"
                ).fetchall()
                self.assertEqual(db_rows[0][0], "12/25")
                self.assertIsNone(db_rows[0][1])
                self.assertIsNone(db_rows[0][2])
                self.assertIsNone(db_rows[0][3])
                self.assertIsNone(db_rows[0][4])
                self.assertTrue(db_rows[1][0].endswith("(最新)"))
                self.assertEqual(db_rows[1][1:], (20, 0, 5, 0))
            finally:
                conn.close()

    def test_appends_when_latest_snapshot_lacks_seven_bucket_breakdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "history.json"
            initial = {
                "version": 1,
                "snapshots": [
                    {
                        "snapshot_id": "2026-12-26_drop187",
                        "recorded_at": "2026-12-26",
                        "label": "12/26 (Drop 187)",
                        "fiscal_year": "R7",
                        "rows": [
                            {
                                "priority_rank": 3,
                                "key": "diet_related",
                                "label": "国会議員関係政治団体",
                                "total_orgs": 100,
                                "zero_excluded_orgs": 10,
                                "undigitized_orgs": 0,
                                "coverage_rate": 100.0,
                                "digitized_orgs": 90,
                                "matched_orgs": 80,
                                "adjusting_orgs": 10,
                                "adjusting_rate": 11.1,
                                "reconcil_total_pairs": 50,
                                "reconcil_matched_pairs": 10,
                                "reconcil_actionable_pairs": 20,
                            }
                        ],
                    }
                ],
            }
            hpath.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")
            conn = sqlite3.connect(":memory:")
            try:
                _create_sample_matrix_db(conn, matched_p3=80, adjusting_p3=10)
                cnt = populate_public_quality_priority_matrix_history(
                    conn, fiscal_year="R7", history_path=hpath, auto_append=True
                )
                self.assertEqual(cnt, 2)
                saved = json.loads(hpath.read_text(encoding="utf-8"))
                self.assertEqual(len(saved["snapshots"]), 2)
                self.assertNotIn("reconcil_account_asymmetry_pairs", saved["snapshots"][0]["rows"][0])
                self.assertEqual(saved["snapshots"][1]["rows"][0]["reconcil_account_asymmetry_pairs"], 0)
            finally:
                conn.close()

    def test_export_public_db_does_not_auto_append_for_non_default_out_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            core_db = Path(tmp) / "core.db"
            out_db = Path(tmp) / "temp_public.db"
            core_db.write_bytes(b"")
            with mock.patch("pipeline.exporters.sqlite3.connect") as mock_conn, \
                 mock.patch("pipeline.exporters.populate_public_pdf_coverage", return_value=0), \
                 mock.patch("pipeline.exporters.populate_public_quality_org_coverage", return_value=0), \
                 mock.patch("pipeline.exporters.populate_public_quality_priority_matrix", return_value=0), \
                 mock.patch("pipeline.exporters.populate_public_quality_priority_matrix_history", return_value=0) as mock_hist, \
                 mock.patch("pipeline.dining_venues.populate_public_dining_venues", return_value=0), \
                 mock.patch("pipeline.exporters._safe_replace"), \
                 mock.patch("pipeline.exporters.os.path.getsize", return_value=123):
                dummy_conn = mock.MagicMock()
                dummy_conn.__enter__.return_value = dummy_conn
                dummy_conn.__exit__.return_value = False
                dummy_conn.execute.return_value.fetchall.return_value = []
                dummy_conn.execute.return_value.fetchmany.return_value = []
                mock_conn.return_value = dummy_conn
                export_public_db(str(core_db), str(out_db))
                self.assertEqual(mock_hist.call_count, 1)
                self.assertFalse(mock_hist.call_args.kwargs["auto_append"])


if __name__ == "__main__":
    unittest.main()
