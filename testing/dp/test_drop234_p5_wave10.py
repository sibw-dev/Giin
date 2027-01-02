# -*- coding: utf-8 -*-
"""Unit tests for scripts/apply_drop234_p5_wave10.py (apply + strict idempotency + zero dangling refs)."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.apply_drop234_p5_wave10 import apply_drop234_wave10


class TestDrop234P5Wave10(unittest.TestCase):
    def test_apply_idempotent_and_row_scoped_donor_cat(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            db_path = tdir / "base.db"
            plan_path = tdir / "plan.json"
            conn = sqlite3.connect(str(db_path))
            try:
                conn.executescript(
                    """
                    CREATE TABLE entities(
                        entity_id TEXT PRIMARY KEY,
                        entity_type TEXT,
                        canonical_name TEXT,
                        updated_at TEXT
                    );
                    CREATE TABLE entity_clusters(
                        entity_id TEXT PRIMARY KEY,
                        unique_entity_id TEXT,
                        reason TEXT,
                        updated_at TEXT
                    );
                    CREATE TABLE core_organizations(entity_id TEXT PRIMARY KEY, org_name TEXT);
                    CREATE TABLE form_07_donations(
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        report_uid INTEGER,
                        page_no INTEGER,
                        row_kind TEXT,
                        donor_category TEXT,
                        donor_name_raw TEXT,
                        address_raw TEXT,
                        amount INTEGER,
                        date_str TEXT,
                        entity_id TEXT,
                        cleaned_name TEXT,
                        cleaned_address TEXT
                    );
                    CREATE TABLE form_16_grants_detail(
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        report_uid INTEGER,
                        page_no INTEGER,
                        recipient_name_raw TEXT,
                        office_address_raw TEXT,
                        amount INTEGER,
                        date_str TEXT,
                        entity_id TEXT,
                        cleaned_name TEXT
                    );
                    INSERT INTO entities VALUES
                        ('D_OLD', 'political_org', 'ゴミ支部', '2027-01-01'),
                        ('D_NEW', 'political_org', '正支部', '2027-01-01'),
                        ('D_CORP', 'political_org', '大隅生コン協同組合支部', '2027-01-01'),
                        ('D_CORE', 'political_org', 'コア団体', '2027-01-01');
                    INSERT INTO entity_clusters VALUES
                        ('D_OLD', 'D_OLD', 'initial', '2027-01-01'),
                        ('D_NEW', 'D_NEW', 'initial', '2027-01-01'),
                        ('D_CORP', 'D_CORP', 'initial', '2027-01-01'),
                        ('D_CORE', 'D_CORE', 'initial', '2027-01-01');
                    INSERT INTO core_organizations VALUES ('D_CORE', 'コア団体');
                    INSERT INTO form_07_donations VALUES
                        (1, 100, 1, 'detail', '政治団体', '旧名称', '旧住所', 100, 'R7/1/1', 'D_OLD', '旧', '旧addr'),
                        (2, 100, 1, 'detail', '政治団体', 'ノイズ', '', 999, 'R7/1/2', 'D_OLD', NULL, NULL),
                        (3, 100, 2, 'detail', '政治団体', '大隅生コン', 'addr', 200, 'R7/1/3', 'D_CORP', NULL, NULL),
                        (4, 100, 2, 'detail', '政治団体', '本物の政治団体', 'addr2', 300, 'R7/1/4', 'D_NEW', NULL, NULL),
                        (5, 100, 3, 'detail', '政治団体', '融合個人', 'addr3', 500, 'R7/1/5', 'D_OLD', NULL, NULL);
                    INSERT INTO form_16_grants_detail VALUES
                        (10, 200, 5, '融合支部', '', 300, 'R7/2/1', 'D_OLD', '融合');
                    """
                )
                conn.commit()
            finally:
                conn.close()

            plan = {
                "row_updates": [
                    {
                        "table": "form_07_donations",
                        "id": 1,
                        "report_uid": 100,
                        "name": "新名称",
                        "addr": "新住所",
                        "amount": 1000,
                        "date": "R7/1/10",
                        "row_kind": "other_aggregate",
                        "clear_eid": True,
                    }
                ],
                "row_deletes": [["form_07_donations", 2, 100]],
                "row_splits": [
                    {
                        "table": "form_16_grants_detail",
                        "id": 10,
                        "report_uid": 200,
                        "parts": [
                            {"name": "支部A", "addr": "A", "amount": 100, "date": "R7/2/1", "eid": "D_NEW"},
                            {"name": "支部B", "addr": "B", "amount": 200, "date": "R7/2/2", "eid": None},
                        ],
                    },
                    {
                        "table": "form_07_donations",
                        "id": 5,
                        "report_uid": 100,
                        "parts": [
                            {"name": "個人A", "addr": "A", "amount": 200, "date": "R7/1/5", "donor_category": "個人"},
                            {"name": "個人B", "addr": "B", "amount": 300, "date": "R7/1/6", "donor_category": "個人"},
                        ],
                    },
                ],
                "entity_type_updates": [["D_CORP", "corporation"]],
                "donor_cat_updates": [
                    {"table": "form_07_donations", "report_uid": 100, "id": 3, "new_cat": "法人その他の団体"}
                ],
                "orphan_candidates": ["D_OLD", "D_CORE"],
            }
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

            r1 = apply_drop234_wave10(db_path, plan_json_path=plan_path, execute=True)
            self.assertEqual(r1["row_updates"], 1)
            self.assertEqual(r1["row_deletes"], 1)
            self.assertEqual(r1["row_splits"], 2)
            self.assertEqual(r1["split_inserted_rows"], 4)
            self.assertEqual(r1["entity_type_updates"], 1)
            self.assertEqual(r1["donor_cat_updates"], 1)
            self.assertEqual(r1["deleted_zero_ref_entities"], 1)
            self.assertEqual(r1["dangling_after"], {})

            r2 = apply_drop234_wave10(db_path, plan_json_path=plan_path, execute=False)
            for k in (
                "row_updates",
                "row_deletes",
                "row_splits",
                "split_inserted_rows",
                "entity_type_updates",
                "donor_cat_updates",
                "deleted_zero_ref_entities",
            ):
                self.assertEqual(r2[k], 0, k)
            self.assertEqual(r2["dangling_after"], {})

            conn = sqlite3.connect(str(db_path))
            try:
                self.assertEqual(
                    conn.execute(
                        "SELECT donor_name_raw, amount, row_kind, entity_id, cleaned_name, cleaned_address FROM form_07_donations WHERE id=1"
                    ).fetchone(),
                    ("新名称", 1000, "other_aggregate", None, None, None),
                )
                self.assertEqual(
                    conn.execute("SELECT donor_category FROM form_07_donations WHERE donor_name_raw='個人A'").fetchone()[0],
                    "個人",
                )
                # Row 3 updated, row 4 on same page preserved!
                self.assertEqual(
                    conn.execute("SELECT donor_category FROM form_07_donations WHERE id=3").fetchone()[0],
                    "法人その他の団体",
                )
                self.assertEqual(
                    conn.execute("SELECT donor_category FROM form_07_donations WHERE id=4").fetchone()[0],
                    "政治団体",
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*), SUM(amount) FROM form_16_grants_detail").fetchone(),
                    (2, 300),
                )
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
