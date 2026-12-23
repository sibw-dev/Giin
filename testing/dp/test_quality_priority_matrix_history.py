# -*- coding: utf-8 -*-
"""Unit tests for quality_priority_matrix_history export in pipeline/exporters.py."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.exporters import (
    _QUALITY_PRIORITY_MATRIX_TABLE_DDL,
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


if __name__ == "__main__":
    unittest.main()
