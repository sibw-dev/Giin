# -*- coding: utf-8 -*-
"""Offline unit tests for scripts/relocate_non_r7_reports.py."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.relocate_non_r7_reports import (
    execute_relocation,
    rollback_relocation,
)


def _init_mock_dbs(root: Path) -> dict[str, Path]:
    reports = root / "Reports"
    d2025 = reports / "2025"
    d2024 = reports / "2024"
    d2023 = reports / "2023"
    d2025.mkdir(parents=True)
    d2024.mkdir(parents=True)
    d2023.mkdir(parents=True)

    # Bucket 1: already R6 in base.db
    f_b1 = d2025 / "2025_山形県_テストR6.pdf"
    f_b1.write_bytes(b"%PDF-1.4 bucket1")

    # Bucket 2: detached R5 on disk only (in batch.db)
    f_b2 = d2025 / "2025_北海道_切離R5.pdf"
    f_b2.write_bytes(b"%PDF-1.4 bucket2")

    # Bucket 3a: reclassify whole UID (R7 -> R6)
    f_b3r = d2025 / "2025_愛媛県_再分類R6.pdf"
    f_b3r.write_bytes(b"%PDF-1.4 bucket3_reclass")

    # Bucket 3b: mixed-year UID (detach R5 file, keep R7 file)
    f_b3d_r5 = d2025 / "2025_宮城県_混在R5.pdf"
    f_b3d_r5.write_bytes(b"%PDF-1.4 bucket3_detach_r5")
    f_b3d_r7 = d2025 / "2025_宮城県_混在R7.pdf"
    f_b3d_r7.write_bytes(b"%PDF-1.4 bucket3_keep_r7")

    # Collision test A: identical bytes already at destination
    f_dup_src = d2025 / "2025_千葉県_同一重複.pdf"
    f_dup_src.write_bytes(b"%PDF-1.4 identical")
    f_dup_dst = d2024 / "2024_千葉県_同一重複.pdf"
    f_dup_dst.write_bytes(b"%PDF-1.4 identical")

    # Collision test B: different bytes already at destination (must skip)
    f_col_src = d2025 / "2025_埼玉県_内容相違.pdf"
    f_col_src.write_bytes(b"%PDF-1.4 src_version")
    f_col_dst = d2024 / "2024_埼玉県_内容相違.pdf"
    f_col_dst.write_bytes(b"%PDF-1.4 dst_version")

    base_db = root / "base.db"
    bc = sqlite3.connect(str(base_db))
    bc.executescript(
        """
        CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT NOT NULL);
        CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER NOT NULL, file_path TEXT UNIQUE NOT NULL);
        CREATE TABLE form_01_cover (id INTEGER PRIMARY KEY, report_uid INTEGER NOT NULL, file_id INTEGER NOT NULL, fiscal_year TEXT);
        CREATE TABLE form_03_business_income (id INTEGER PRIMARY KEY, report_uid INTEGER NOT NULL, file_id INTEGER NOT NULL, amount INTEGER);
        CREATE TABLE r7_org_catalog (
            fiscal_year TEXT NOT NULL,
            org_key TEXT NOT NULL,
            report_uid INTEGER,
            pdf_count INTEGER NOT NULL,
            sample_pdf_name TEXT NOT NULL,
            PRIMARY KEY (fiscal_year, org_key)
        );
        """
    )
    bc.executemany(
        "INSERT INTO base_reports (report_uid, fiscal_year) VALUES (?, ?)",
        [(1, "R6"), (2, "R7"), (3, "R7"), (4, "R6"), (5, "R6")],
    )
    bc.executemany(
        "INSERT INTO pdf_files (file_id, report_uid, file_path) VALUES (?, ?, ?)",
        [
            (101, 1, str(f_b1)),
            (102, 2, str(f_b3r)),
            (103, 3, str(f_b3d_r5)),
            (104, 3, str(f_b3d_r7)),
            (105, 4, str(f_dup_src)),
            (106, 5, str(f_col_src)),
        ],
    )
    bc.executemany(
        "INSERT INTO form_01_cover (id, report_uid, file_id, fiscal_year) VALUES (?, ?, ?, ?)",
        [(1, 2, 102, "R7"), (2, 3, 103, "R7")],
    )
    bc.executemany(
        "INSERT INTO form_03_business_income (id, report_uid, file_id, amount) VALUES (?, ?, ?, ?)",
        [(1, 3, 103, 1000), (2, 3, 104, 2000)],
    )
    bc.executemany(
        "INSERT INTO r7_org_catalog (fiscal_year, org_key, report_uid, pdf_count, sample_pdf_name) VALUES (?, ?, ?, ?, ?)",
        [
            ("R7", "k1", 1, 1, f_b1.name),
            ("R7", "k2", 2, 1, f_b3r.name),
            ("R7", "k3", 3, 2, f_b3d_r5.name),
        ],
    )
    bc.commit()
    bc.close()

    batch_db = root / "batch.db"
    cc = sqlite3.connect(str(batch_db))
    cc.execute("CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT UNIQUE NOT NULL)")
    cc.executemany(
        "INSERT INTO pdf_files (file_id, file_path) VALUES (?, ?)",
        [(1, str(f_b1)), (2, str(f_b2)), (3, str(f_b3r)), (4, str(f_b3d_r5))],
    )
    cc.commit()
    cc.close()

    detached_json = root / "detached.json"
    detached_json.write_text(
        json.dumps(
            [
                {
                    "report_uid": 999,
                    "file_id": 200,
                    "printed_year": "R5",
                    "decision": "detach_r5",
                    "file_path": str(f_b2),
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    extra_manifest = root / "extra.json"
    extra_manifest.write_text(
        json.dumps(
            [
                {
                    "report_uid": 2,
                    "file_id": 102,
                    "fiscal_year": "R6",
                    "mode": "reclassify",
                    "reason": "visual_r6",
                },
                {
                    "report_uid": 3,
                    "file_id": 103,
                    "fiscal_year": "R5",
                    "mode": "detach_file",
                    "reason": "visual_r5_mixed",
                    "catalog_sample_pdf_name": f_b3d_r7.name,
                    "catalog_pdf_count": 1,
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    return {
        "reports": reports,
        "base_db": base_db,
        "batch_db": batch_db,
        "detached_json": detached_json,
        "extra_manifest": extra_manifest,
        "manifest_dir": root / "manifests",
        "f_b1": f_b1,
        "f_b2": f_b2,
        "f_b3r": f_b3r,
        "f_b3d_r5": f_b3d_r5,
        "f_b3d_r7": f_b3d_r7,
        "f_dup_src": f_dup_src,
        "f_dup_dst": f_dup_dst,
        "f_col_src": f_col_src,
        "f_col_dst": f_col_dst,
    }


class TestRelocateNonR7Reports(unittest.TestCase):
    def test_dry_run_execute_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = _init_mock_dbs(Path(td))

            # 1. Dry-run makes no changes
            dry = execute_relocation(
                reports_root=env["reports"],
                base_db=env["base_db"],
                batch_db=env["batch_db"],
                detached_json=env["detached_json"],
                extra_manifest=env["extra_manifest"],
                rename_prefix=True,
                execute=False,
                manifest_dir=env["manifest_dir"],
            )
            self.assertEqual(dry["total_items"], 6)
            self.assertEqual(dry["collision_stats"]["move"], 4)
            self.assertEqual(dry["collision_stats"]["dedup_delete_src"], 1)
            self.assertEqual(dry["collision_stats"]["skip_disk_collision"], 1)
            self.assertTrue(env["f_b1"].exists())
            self.assertTrue(env["f_dup_src"].exists())
            self.assertIsNone(dry["manifest_path"])

            # 2. Execute moves files, renames prefix, handles collisions, and updates DBs
            res = execute_relocation(
                reports_root=env["reports"],
                base_db=env["base_db"],
                batch_db=env["batch_db"],
                detached_json=env["detached_json"],
                extra_manifest=env["extra_manifest"],
                rename_prefix=True,
                execute=True,
                manifest_dir=env["manifest_dir"],
            )
            self.assertEqual(res["moved_count"], 4)
            self.assertEqual(res["dedup_count"], 1)
            self.assertEqual(res["skipped_count"], 1)
            self.assertEqual(res["detached_files_count"], 1)
            self.assertIsNotNone(res["manifest_path"])

            # Verify disk state
            self.assertFalse(env["f_b1"].exists())
            self.assertTrue((env["reports"] / "2024" / "2024_山形県_テストR6.pdf").exists())
            self.assertTrue((env["reports"] / "2023" / "2023_北海道_切離R5.pdf").exists())
            self.assertTrue((env["reports"] / "2024" / "2024_愛媛県_再分類R6.pdf").exists())
            self.assertTrue((env["reports"] / "2023" / "2023_宮城県_混在R5.pdf").exists())
            self.assertTrue(env["f_b3d_r7"].exists())
            self.assertFalse(env["f_dup_src"].exists())
            self.assertTrue(env["f_dup_dst"].exists())
            # Mismatched collision skipped and untouched
            self.assertTrue(env["f_col_src"].exists())
            self.assertEqual(env["f_col_dst"].read_bytes(), b"%PDF-1.4 dst_version")

            # Verify base.db
            bc = sqlite3.connect(str(env["base_db"]))
            self.assertEqual(
                bc.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=2").fetchone()[0],
                "R6",
            )
            self.assertEqual(
                bc.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=3").fetchone()[0],
                "R7",
            )
            self.assertEqual(
                bc.execute("SELECT fiscal_year FROM form_01_cover WHERE id=1").fetchone()[0],
                "R6",
            )
            self.assertIsNone(
                bc.execute("SELECT 1 FROM form_01_cover WHERE id=2").fetchone()
            )
            self.assertEqual(
                bc.execute("SELECT file_id, amount FROM form_03_business_income WHERE report_uid=3").fetchall(),
                [(104, 2000)],
            )
            self.assertIsNone(
                bc.execute("SELECT 1 FROM pdf_files WHERE file_id=103").fetchone()
            )
            self.assertEqual(
                bc.execute("SELECT file_path FROM pdf_files WHERE file_id=105").fetchone()[0],
                str(env["f_dup_dst"]),
            )
            self.assertEqual(
                bc.execute("SELECT file_path FROM pdf_files WHERE file_id=106").fetchone()[0],
                str(env["f_col_src"]),
            )
            cat = dict(
                bc.execute("SELECT org_key, (sample_pdf_name || '|' || pdf_count) FROM r7_org_catalog").fetchall()
            )
            self.assertEqual(cat["k1"], "2024_山形県_テストR6.pdf|1")
            self.assertEqual(cat["k2"], "2024_愛媛県_再分類R6.pdf|1")
            self.assertEqual(cat["k3"], f"{env['f_b3d_r7'].name}|1")
            bc.close()

            # Verify batch.db
            cc = sqlite3.connect(str(env["batch_db"]))
            self.assertEqual(
                cc.execute("SELECT file_path FROM pdf_files WHERE file_id=2").fetchone()[0],
                str(env["reports"] / "2023" / "2023_北海道_切離R5.pdf"),
            )
            cc.close()

            # 3. Rollback restores everything cleanly
            rb = rollback_relocation(Path(res["manifest_path"]))
            self.assertEqual(rb["files_restored"], 5)
            self.assertTrue(env["f_b1"].exists())
            self.assertTrue(env["f_b2"].exists())
            self.assertTrue(env["f_b3r"].exists())
            self.assertTrue(env["f_b3d_r5"].exists())
            self.assertTrue(env["f_dup_src"].exists())
            self.assertTrue(env["f_dup_dst"].exists())

            bc = sqlite3.connect(str(env["base_db"]))
            self.assertEqual(
                bc.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=2").fetchone()[0],
                "R7",
            )
            self.assertEqual(
                bc.execute("SELECT COUNT(*) FROM form_03_business_income WHERE report_uid=3").fetchone()[0],
                2,
            )
            self.assertEqual(
                bc.execute("SELECT file_path FROM pdf_files WHERE file_id=103").fetchone()[0],
                str(env["f_b3d_r5"]),
            )
            self.assertEqual(
                bc.execute("SELECT sample_pdf_name, pdf_count FROM r7_org_catalog WHERE org_key='k3'").fetchone(),
                (env["f_b3d_r5"].name, 2),
            )
            bc.close()


if __name__ == "__main__":
    unittest.main()
