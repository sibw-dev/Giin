# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 209 P5 catalog-unlisted split and SSoT parity."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.exporters import (
    populate_public_quality_priority_matrix,
    populate_public_quality_priority_matrix_history,
)
from scripts.audit_p5_unlisted_mece import audit_p5_unlisted


def _build_synthetic_base_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(
            """
            CREATE TABLE r7_org_catalog (
                fiscal_year TEXT NOT NULL,
                org_key TEXT NOT NULL,
                pref_code TEXT NOT NULL,
                official_org_name TEXT NOT NULL,
                org_category TEXT NOT NULL,
                is_fund_management_org INTEGER NOT NULL DEFAULT 0,
                is_diet_member_related_org INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                report_uid INTEGER
            );
            CREATE TABLE v_public_organizations (
                unique_entity_id TEXT PRIMARY KEY,
                org_category TEXT NOT NULL,
                is_diet_member_related_org INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE entities (
                entity_id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                canonical_name TEXT NOT NULL,
                pref_code TEXT
            );
            CREATE TABLE entity_clusters (
                entity_id TEXT PRIMARY KEY,
                unique_entity_id TEXT NOT NULL
            );
            CREATE TABLE core_inter_org_reconciliation (
                fiscal_year TEXT NOT NULL,
                sender_unique_entity_id TEXT,
                receiver_unique_entity_id TEXT,
                sender_name TEXT,
                receiver_name TEXT,
                sender_report_uid INTEGER,
                receiver_report_uid INTEGER,
                sender_amount INTEGER,
                receiver_amount INTEGER,
                match_status TEXT,
                triage_category TEXT
            );

            INSERT INTO r7_org_catalog VALUES
                ('R7', '00:D:party1', '00', 'テスト党', '政党', 0, 0, 'digitized', 1),
                ('R7', '13:D:p5dig', '13', 'カタログ済会', 'その他の政治団体', 0, 0, 'digitized', 2);

            INSERT INTO v_public_organizations VALUES
                ('U_PARTY', '政党', 0),
                ('U_P5_DIG', 'その他の政治団体', 0);

            -- Mixed cluster for U_UNL_ACT: canonical entity is political_org, non-canonical sibling is unidentified_corp
            -- Put sibling with smaller entity_id to prove ORDER BY canonical-first works!
            INSERT INTO entities VALUES
                ('A_SIBLING_CORP', 'unidentified_corp', '混在別名', '13'),
                ('U_UNL_ACT', 'political_org', '要対応未収載会', '13'),
                ('U_UNL_50K', 'political_org', '少額未収載会', '13'),
                ('U_UNL_XENT', 'political_org', '名義差未収載会', '13'),
                ('U_PARTY', 'political_org', 'テスト党', '00'),
                ('U_P5_DIG', 'political_org', 'カタログ済会', '13');

            INSERT INTO entity_clusters VALUES
                ('A_SIBLING_CORP', 'U_UNL_ACT'),
                ('U_UNL_ACT', 'U_UNL_ACT'),
                ('U_UNL_50K', 'U_UNL_50K'),
                ('U_UNL_XENT', 'U_UNL_XENT'),
                ('U_PARTY', 'U_PARTY'),
                ('U_P5_DIG', 'U_P5_DIG');

            INSERT INTO core_inter_org_reconciliation VALUES
                ('R7', 'U_PARTY', 'U_P5_DIG', 'テスト党', 'カタログ済会', 1, 2, 100000, 100000, 'matched', 'matched'),
                ('R7', 'U_PARTY', 'U_UNL_ACT', 'テスト党', '混在別名', 1, NULL, 200000, 0, 'unmatched', 'counterparty_report_missing'),
                ('R7', 'U_PARTY', 'U_UNL_50K', 'テスト党', '少額未収載会', 1, NULL, 30000, 0, 'unmatched', 'below_50k_threshold'),
                ('R7', 'U_PARTY', 'U_UNL_XENT', 'テスト党', '名義差未収載会', 1, NULL, 80000, 0, 'unmatched', 'cross_entity_attribution');
            """
        )
        conn.commit()
    finally:
        conn.close()


def _build_synthetic_public_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE organizations (
            unique_entity_id TEXT PRIMARY KEY,
            pref_code TEXT,
            org_category TEXT,
            is_fund_management_org INTEGER DEFAULT 0,
            is_diet_member_related_org INTEGER DEFAULT 0
        );
        INSERT INTO organizations VALUES
            ('U_PARTY', '00', '政党', 0, 0),
            ('U_P5_DIG', '13', 'その他の政治団体', 0, 0);
        """
    )
    conn.commit()


class TestP5UnlistedSplit(unittest.TestCase):
    def test_exporter_and_audit_match_on_actionable_and_non_actionable_split(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base_db = Path(td) / "base.db"
            _build_synthetic_base_db(base_db)

            pub = sqlite3.connect(":memory:")
            try:
                _build_synthetic_public_db(pub)
                cnt = populate_public_quality_priority_matrix(pub, str(base_db), fiscal_year="R7")
                self.assertEqual(cnt, 8)

                p1 = pub.execute(
                    "SELECT unlisted_actionable_orgs, unlisted_non_actionable_orgs "
                    "FROM quality_priority_matrix WHERE fiscal_year='R7' AND priority_rank=1"
                ).fetchone()
                self.assertEqual(p1, (None, None))

                p5 = pub.execute(
                    "SELECT unlisted_actionable_orgs, unlisted_non_actionable_orgs, phase_label "
                    "FROM quality_priority_matrix WHERE fiscal_year='R7' AND priority_rank=5"
                ).fetchone()
                self.assertEqual(p5[0], 1)
                self.assertEqual(p5[1], 2)
                self.assertIn("未収載: 要対応 1 / 5万円以下等 2", p5[2])

                # History table round-trips new columns on latest snapshot and keeps legacy NULL
                hpath = Path(td) / "history.json"
                hpath.write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "snapshots": [
                                {
                                    "snapshot_id": "2026-12-27_legacy",
                                    "recorded_at": "2026-12-27",
                                    "label": "12/27 (最新)",
                                    "fiscal_year": "R7",
                                    "rows": [
                                        {
                                            "priority_rank": 5,
                                            "key": "transacting_with_p1_4",
                                            "label": "上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)",
                                            "total_orgs": 1,
                                            "zero_excluded_orgs": 0,
                                            "undigitized_orgs": 0,
                                            "coverage_rate": 100.0,
                                            "digitized_orgs": 1,
                                            "matched_orgs": 1,
                                            "adjusting_orgs": 0,
                                            "adjusting_rate": 0.0,
                                            "reconcil_total_pairs": 4,
                                            "reconcil_matched_pairs": 1,
                                            "reconcil_actionable_pairs": 1,
                                        }
                                    ],
                                }
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                hist_cnt = populate_public_quality_priority_matrix_history(
                    pub, fiscal_year="R7", history_path=hpath, auto_append=True
                )
                # 1 legacy row (rank 5) + 8 current matrix rows = 9 total inserted rows
                self.assertEqual(hist_cnt, 9)
                hrows = pub.execute(
                    "SELECT snapshot_order, priority_rank, unlisted_actionable_orgs, unlisted_non_actionable_orgs "
                    "FROM quality_priority_matrix_history WHERE priority_rank=5 ORDER BY snapshot_order"
                ).fetchall()
                self.assertEqual(hrows[0], (0, 5, None, None))
                self.assertEqual(hrows[1], (1, 5, 1, 2))
            finally:
                pub.close()

            # audit_p5_unlisted must NOT drop the mixed cluster and must match exporters.py 100%
            audit = audit_p5_unlisted(base_db, fiscal_year="R7")
            self.assertEqual(audit["totals"]["orgs"], 3)
            self.assertEqual(audit["totals"]["act_pos_orgs"], 1)
            self.assertEqual(audit["totals"]["act_zero_orgs"], 2)
            self.assertEqual(audit["totals"]["act_pos_amount"], 200000)
            self.assertEqual(audit["totals"]["act_zero_amount"], 110000)
            mixed_entry = next(e for e in audit["entities"] if e["uid"] == "U_UNL_ACT")
            self.assertEqual(mixed_entry["name"], "要対応未収載会")


if __name__ == "__main__":
    unittest.main()
