# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 231 r7_org_catalog hygiene script (strict idempotency)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.apply_drop231_catalog_hygiene import apply_catalog_hygiene


def _create_fixture_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE base_reports (
            report_uid INTEGER PRIMARY KEY,
            fiscal_year TEXT,
            pref_code TEXT,
            report_group_key TEXT UNIQUE,
            org_name_listed TEXT,
            is_active INTEGER
        );
        CREATE TABLE pdf_files (
            file_id INTEGER PRIMARY KEY,
            report_uid INTEGER,
            part_no INTEGER,
            file_path TEXT
        );
        CREATE TABLE r7_org_catalog (
            fiscal_year TEXT,
            org_key TEXT PRIMARY KEY,
            pref_code TEXT,
            official_org_name TEXT,
            status TEXT,
            report_uid INTEGER,
            sample_pdf_name TEXT
        );
        """
    )
    # 1-A: already digitized active R7 report whose catalog row is still undigitized
    conn.execute("INSERT INTO base_reports VALUES (22817,'R7','04','R7|04|全日本不動産|regular|0','全日本不動産政治連盟宮城県本部',1)")
    conn.execute("INSERT INTO pdf_files VALUES (1,22817,1,'D:/Reports/2025_宮城県_全日本不動産政治連盟宮城県本部.pdf')")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','04:U:全日本不動産政治連盟宮城県本部','04','全日本不動産政治連盟宮城県本部','undigitized',NULL,'2025_宮城県_全日本不動産政治連盟宮城県本部.pdf')")

    # 1-B: Okinawa standalone audit report (digitized + undigitized)
    conn.execute("INSERT INTO base_reports VALUES (7855,'R7','47','R7|47|42監査報告書|regular|0','42監査報告書',1)")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','47:D:D000000022546','47','42監査報告書','digitized',7855,'2025_沖縄県_42監査報告書.pdf')")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','47:U:101監査報告書','47','101監査報告書','undigitized',NULL,'2025_沖縄県_101監査報告書.pdf')")

    # 1-C: Cover-verified R6 dissolution report in active R7 (one clean rename, one collision)
    conn.execute("INSERT INTO base_reports VALUES (22758,'R7','14','R7|14|解散_麻生4|regular|0','自由民主党神奈川県川崎市麻生区第四支部',1)")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','14:DISS:麻生4','14','自由民主党神奈川県川崎市麻生区第四支部','digitized',22758,'k.pdf')")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','14:DISS:自由民主党川崎市支部連合会青年局','14','自由民主党川崎市支部連合会青年局','zero_excluded',NULL,'k2.pdf')")
    # Collision case for 22304
    conn.execute("INSERT INTO base_reports VALUES (99999,'R6','13','R6|13|解散_東京15|regular|0','自由民主党東京都第十五選挙区支部',1)")
    conn.execute("INSERT INTO base_reports VALUES (22304,'R7','13','R7|13|解散_東京15|regular|0','自由民主党東京都第十五選挙区支部',1)")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','13:DISS:東京15','13','自由民主党東京都第十五選挙区支部','digitized',22304,'t.pdf')")

    # 1-D: R6-only leftover -> delete Ishin; keep replacement target (01:D:D000000033015)
    conn.execute("INSERT INTO base_reports VALUES (22750,'R6','14','R6|14|解散_維新3|regular|0','日本維新の会衆議院神奈川県第3選挙区支部',1)")
    conn.execute("INSERT INTO pdf_files VALUES (2,22750,1,'D:/Reports/2025_dissolution/2025_神奈川県_解散_日本維新の会衆議院神奈川県第3選挙区支部.pdf')")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','14:DISS:日本維新の会衆議院神奈川県第3選挙区支部','14','日本維新の会衆議院神奈川県第3選挙区支部','undigitized',NULL,'2025_神奈川県_解散_日本維新の会衆議院神奈川県第3選挙区支部.pdf')")

    conn.execute("INSERT INTO base_reports VALUES (15096,'R6','01','R6|01|新室蘭|regular|0','新・室蘭政経同交会',1)")
    conn.execute("INSERT INTO pdf_files VALUES (3,15096,1,'D:/Reports/2025/2025_北海道_3028_新・室蘭政経同交会.pdf')")
    conn.execute("INSERT INTO r7_org_catalog VALUES ('R7','01:D:D000000033015','01','新・室蘭政経同交会','undigitized',NULL,'2025_北海道_3028_新・室蘭政経同交会.pdf')")

    conn.commit()
    conn.close()


class TestDrop231CatalogHygiene(unittest.TestCase):
    def test_apply_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            _create_fixture_db(db)

            dry = apply_catalog_hygiene(db, apply=False)
            self.assertEqual(dry["sync_1a_count"], 1)
            self.assertEqual(dry["okinawa_deactivate_count"], 1)
            self.assertEqual(dry["okinawa_del_count"], 2)
            self.assertEqual(dry["r6_leak_update_count"], 2)
            self.assertEqual(dry["r6_leak_del_count"], 3)
            self.assertEqual(dry["del_1d_count"], 1)

            res1 = apply_catalog_hygiene(db, apply=True)
            self.assertEqual(res1["sync_1a_count"], 1)
            self.assertEqual(res1["del_1d_count"], 1)

            conn = sqlite3.connect(str(db))
            try:
                # 1-A updated
                st, uid = conn.execute(
                    "SELECT status, report_uid FROM r7_org_catalog WHERE org_key='04:U:全日本不動産政治連盟宮城県本部'"
                ).fetchone()
                self.assertEqual((st, uid), ("digitized", 22817))
                # 1-B deactivated & removed
                self.assertEqual(conn.execute("SELECT is_active FROM base_reports WHERE report_uid=7855").fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM r7_org_catalog WHERE pref_code='47'").fetchone()[0], 0)
                # 1-C moved to R6 or deactivated on collision
                fy22758, gk22758 = conn.execute("SELECT fiscal_year, report_group_key FROM base_reports WHERE report_uid=22758").fetchone()
                self.assertEqual(fy22758, "R6")
                self.assertTrue(gk22758.startswith("R6|"))
                self.assertEqual(conn.execute("SELECT is_active FROM base_reports WHERE report_uid=22304").fetchone()[0], 0)
                # 1-D deleted Ishin, kept replacement target
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM r7_org_catalog WHERE org_key='14:DISS:日本維新の会衆議院神奈川県第3選挙区支部'").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM r7_org_catalog WHERE org_key='01:D:D000000033015'").fetchone()[0],
                    1,
                )
            finally:
                conn.close()

            # Re-run must be strictly no-op
            res2 = apply_catalog_hygiene(db, apply=True)
            self.assertEqual(res2["sync_1a_count"], 0)
            self.assertEqual(res2["okinawa_deactivate_count"], 0)
            self.assertEqual(res2["okinawa_del_count"], 0)
            self.assertEqual(res2["r6_leak_update_count"], 0)
            self.assertEqual(res2["r6_leak_del_count"], 0)
            self.assertEqual(res2["del_1d_count"], 0)


if __name__ == "__main__":
    unittest.main()
