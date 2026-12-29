# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 224 Shift-Left rules, HQ aliases, cross-year separation, and idempotency."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import clean_name
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.apply_drop224_cross_year_and_p5 import apply_drop224


def _build_fixture_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE entities (
            entity_id TEXT PRIMARY KEY,
            entity_type TEXT,
            canonical_name TEXT,
            entity_key TEXT,
            status TEXT,
            merged_into_id TEXT
        );
        CREATE TABLE entity_clusters (
            entity_id TEXT PRIMARY KEY,
            unique_entity_id TEXT,
            reason TEXT,
            updated_at TEXT
        );
        CREATE TABLE base_reports (
            report_uid INTEGER PRIMARY KEY,
            org_entity_id TEXT,
            org_name_listed TEXT
        );
        CREATE TABLE pdf_files (
            file_id INTEGER PRIMARY KEY,
            report_uid INTEGER,
            file_path TEXT,
            file_hash TEXT,
            total_pages INTEGER
        );
        CREATE TABLE form_01_cover (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_uid INTEGER,
            file_id INTEGER,
            org_entity_id TEXT
        );
        CREATE TABLE form_16_grants_detail (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_uid INTEGER,
            file_id INTEGER,
            page_no INTEGER,
            row_index INTEGER,
            recipient_name_raw TEXT,
            cleaned_name TEXT,
            name_entity_key TEXT,
            amount INTEGER,
            date_str TEXT,
            date_iso TEXT,
            office_address_raw TEXT,
            raw_text TEXT,
            entity_id TEXT
        );
        """
    )
    conn.execute("INSERT INTO base_reports VALUES (4330, 'D000000005172', '日本共産党宮城県委員会')")
    conn.execute("INSERT INTO base_reports VALUES (4444, 'D000000005200', '自由民主党石巻市支部')")
    conn.execute("INSERT INTO pdf_files VALUES (14551, 4330, 'r7.pdf', 'h1', 42)")
    conn.execute("INSERT INTO pdf_files VALUES (14552, 4330, 'r5.pdf', 'h2', 43)")
    conn.execute("INSERT INTO pdf_files VALUES (4465, 4444, 'r5_only.pdf', 'h3', 9)")
    conn.execute("INSERT INTO entities VALUES ('D000000053928','political_org','日本共産党ト山方面以進委員会','x','active','')")
    conn.execute("INSERT INTO entities VALUES ('D000000005172','political_org','日本共産党宮城県委員会','y','active','')")
    conn.execute("INSERT INTO entities VALUES ('D000000088888','political_org','保持済マージ','z','merged','D000000005172')")
    conn.execute("INSERT INTO entity_clusters VALUES ('D000000053928','D000000053928','initial','2026-01-01T00:00:00Z')")
    conn.execute("INSERT INTO form_01_cover (report_uid,file_id) VALUES (4330,14551),(4330,14552)")
    conn.execute(
        """INSERT INTO form_16_grants_detail
           (id,report_uid,file_id,page_no,row_index,recipient_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,office_address_raw,raw_text,entity_id)
           VALUES (1,4330,14551,33,0,'日本共産党仙台東地区委員会','日本共産党仙台東地区委員会','日本共産党仙台東地区委員会',1000,'R7/1/25','2025-01-25','仙台市','','D000000005172'),
                  (2,4330,14552,33,0,'日本共産党ト山方面以進委員会','日本共産党ト山方面以進委員会','日本共産党ト山方面以進委員会',12343216,'R5/1/25','2023-01-25','仙台市','','D000000053928'),
                  (33039,5489,5511,7,0,'円生川材','円生川材','円生川材',200,'R7/4/1','2025-04-01','','','D000000088888'),
                  (33040,5489,5511,7,1,'1 満国支部','1満国支部','1満国支部',944741,'R7/4/1','2025-04-01','','',NULL)"""
    )
    conn.commit()


class TestDrop224CrossYearAndP5(unittest.TestCase):
    def test_shift_left_rules_and_aliases(self) -> None:
        self.assertEqual(clean_name("戸本共産党尾張東部地区委員会").cleaned_text, "日本共産党尾張東部地区委員会")
        self.assertEqual(clean_name("本共産党名古屋熱田・中村・中川区委員会").cleaned_text, "日本共産党名古屋熱田・中村・中川区委員会")
        self.assertEqual(clean_name("山山民主党埼玉県支部連合会").cleaned_text, "自由民主党埼玉県支部連合会")
        self.assertEqual(clean_name("自由民主党福岡県衆議院支円").cleaned_text, "自由民主党福岡県衆議院支部")
        # Verified negatives: TCK is genuine; 国民主党 can be LDP
        self.assertEqual(clean_name("TCK東北政経研究会").cleaned_text, "TCK東北政経研究会")
        self.assertIn("日本維新の会", extract_political_org_reconcile_keys("維新の会本部"))
        self.assertIn("社会民主党", extract_political_org_reconcile_keys("社会民主党全国連合"))
        self.assertIn("参政党佐賀県支部連合会", extract_political_org_reconcile_keys("参政党佐賀県連"))

    def test_apply_drop224_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vdir = Path(td)
            covers = [
                {
                    "report_uid": 4330,
                    "files": [
                        {"file_id": 14551, "decision": "keep_r7", "printed_year": "R7"},
                        {"file_id": 14552, "decision": "detach_r5", "printed_year": "R5"},
                    ],
                },
                {
                    "report_uid": 4444,
                    "files": [{"file_id": 4465, "decision": "detach_r5", "printed_year": "R5"}],
                },
            ]
            w1 = [
                {
                    "table": "form_16_grants_detail",
                    "row_id": 33040,
                    "report_uid": 5489,
                    "page_no": 7,
                    "action": "split_rows",
                    "splits": [
                        {"name": "自由民主党丹生川村支部", "amount": 68200, "date_str": "R7/4/1", "address_raw": "高山市丹生川町坊方1475"},
                        {"name": "自由民主党清見支部", "amount": 37944, "date_str": "R7/4/1", "address_raw": "高山市清見町大原625"},
                    ],
                }
            ]
            (vdir / "cover_verdicts_c1.json").write_text(json.dumps(covers, ensure_ascii=False), encoding="utf-8")
            (vdir / "p5_verdicts_w1.json").write_text(json.dumps(w1, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            _build_fixture_db(conn)
            r1 = apply_drop224(conn, visual_dir=vdir, execute=True)
            self.assertEqual(r1["detached_files_applied"], 1)
            self.assertEqual(r1["skipped_no_r7_reports"], [4444])
            self.assertEqual(r1["splits_applied"], 1)
            self.assertEqual(r1["deleted_zero_ref_entities"], 1)  # D000000053928
            self.assertEqual(r1["dangling_after"], {})
            # R7 row preserved; R5 row removed; r4444 preserved; merged entity preserved
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid=4330 AND file_id=14551").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid=4330 AND file_id=14552").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pdf_files WHERE report_uid=4444").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM form_16_grants_detail WHERE report_uid=5489 AND page_no=7").fetchone()[0], 2)
            self.assertIsNotNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='D000000088888'").fetchone())
            # Strict idempotency on 2nd run
            r2 = apply_drop224(conn, visual_dir=vdir, execute=True)
            self.assertEqual(r2["detached_files_applied"], 0)
            self.assertEqual(r2["updates_applied"], 0)
            self.assertEqual(r2["splits_applied"], 0)
            self.assertEqual(r2["deleted_zero_ref_entities"], 0)
            conn.close()


if __name__ == "__main__":
    unittest.main()
