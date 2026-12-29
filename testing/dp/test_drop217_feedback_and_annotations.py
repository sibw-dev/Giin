# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 217 L0.5/L1 guards and base.db remediation script."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.cleansing.name import (
    clean_name,
    is_non_entity_reference_name,
    repair_political_org_ocr_misreads,
)
from pipeline.forms.details import parse_form_detail_grid
from scripts.apply_drop217_feedback_and_annotations import (
    U2759_P25_FIXES,
    U2759_P25_SUBTOTAL,
    U3254_P10_FIX,
    U9539_FORM16_FIXES,
    apply_drop217,
)


class TestDrop217ShiftLeftGuards(unittest.TestCase):
    def test_annotation_appendix_header_returns_empty(self) -> None:
        grid = [
            [("様式", 0.99), ("注釈番号", 0.99), ("見切れ文字列", 0.99)],
            [("その16", 0.99), ("*203", 0.99), ("茨城県牛久市牛久町248", 0.99)],
        ]
        self.assertEqual(parse_form_detail_grid(16, grid), ([], None))
        self.assertEqual(parse_form_detail_grid(15, grid), ([], None))

    def test_annotation_appendix_continuation_returns_empty(self) -> None:
        grid = [
            [("その16", 0.99), ("*539", 0.99), ("神奈川県横浜市金沢区泥亀1-10-16", 0.99)],
            [("その16", 0.99), ("*540", 0.99), ("日本維新の会神奈川県第18選挙区支部", 0.99)],
            [("その16", 0.99), ("*541", 0.99), ("神奈川県川崎市高津区下作延2-5-41", 0.99)],
        ]
        self.assertEqual(parse_form_detail_grid(16, grid), ([], None))

    def test_real_form16_row_not_blocked(self) -> None:
        grid = [
            [("寄附・交付金", 0.99), ("1,500,000", 0.99), ("R7/7/25", 0.99), ("石川維新の会", 0.99), ("*337", 0.99)],
        ]
        rows, _ = parse_form_detail_grid(16, grid)
        self.assertEqual(len(rows), 1)

    def test_ishin_ocr_repairs_and_legitimate_suffix_preservation(self) -> None:
        self.assertEqual(
            repair_political_org_ocr_misreads("日本博新の会衆議院大阪府第2選挙区支部"),
            "日本維新の会衆議院大阪府第2選挙区支部",
        )
        self.assertEqual(
            clean_name("兵庫維新の会 口、必ずの人由学的毎回目旗111,10").cleaned_text,
            "兵庫維新の会",
        )
        self.assertEqual(
            clean_name("石川維新の会 ロナリト云ヘキモ非ナルナリ").cleaned_text,
            "石川維新の会",
        )
        self.assertEqual(
            clean_name("宮城維新の会 コトルズノ入血球胎上町中共同").cleaned_text,
            "宮城維新の会",
        )
        self.assertEqual(
            clean_name("日本維新の会国会議員団 コナ姫ガハ人血猫好毎図白体1郎平六十郎").cleaned_text,
            "日本維新の会国会議員団",
        )
        self.assertEqual(
            clean_name("日本維新の会衆議院愛知県第10選挙区支部 口上船所ハ人会#約11 00").cleaned_text,
            "日本維新の会衆議院愛知県第10選挙区支部",
        )
        self.assertEqual(clean_name("兵庫維新の会青年局").cleaned_text, "兵庫維新の会青年局")
        self.assertEqual(clean_name("日本維新の会兵庫県総支部").cleaned_text, "日本維新の会兵庫県総支部")

    def test_form_reference_tokens_filtered(self) -> None:
        for tok in ("その5", "の.5", "その.5", "その3", "その6", "その15", "その16", "の16", "そのう"):
            self.assertTrue(is_non_entity_reference_name(tok), tok)


class TestDrop217ApplyScript(unittest.TestCase):
    def _build_fixture_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.executescript(
            """
            CREATE TABLE entities (
                entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT,
                entity_key TEXT, status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'merged')),
                merged_into_id TEXT, updated_at TEXT
            );
            CREATE TABLE entity_clusters (
                entity_id TEXT PRIMARY KEY, unique_entity_id TEXT, reason TEXT, updated_at TEXT
            );
            CREATE TABLE unique_entity_redirects (
                old_unique_entity_id TEXT PRIMARY KEY, new_unique_entity_id TEXT, reason TEXT, merged_at TEXT
            );
            CREATE TABLE form_15_political_expenses (
                id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, row_index INTEGER,
                cleaned_name TEXT, name_entity_key TEXT, cleaned_address TEXT, address_entity_key TEXT,
                amount INTEGER, date_str TEXT, entity_id TEXT
            );
            CREATE TABLE form_16_grants_detail (
                id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, page_no INTEGER, row_index INTEGER,
                cleaned_name TEXT, name_entity_key TEXT, amount INTEGER, entity_id TEXT
            );
            """
        )
        # Seed canonical entities
        canon_ids = {U3254_P10_FIX["entity_id"]}
        canon_ids.update(r[4] for r in U9539_FORM16_FIXES)
        canon_ids.update(r[6] for r in U2759_P25_FIXES)
        for cid in sorted(canon_ids):
            conn.execute(
                "INSERT INTO entities VALUES (?, 'political_org', ?, ?, 'active', '', '')",
                (cid, cid, cid),
            )
        # Seed junk/old entities
        for jid in (
            "D000000031695", "D000000013255", "D000000004340", "D000000044089", "D000000044068",
            "D000000044045", "D000000044056", "D000000044053", "D000000044088", "D000000044065",
            "D000000044066", "D000000044067", "U000000035423", "D000000044063", "D000000044091",
            "D000000044076", "D000000044079", "D000000044090",
            "D000000042582", "D000000042583", "D000000042584",
        ):
            conn.execute(
                "INSERT INTO entities VALUES (?, 'political_org', 'junk', 'junk', 'active', '', '')",
                (jid,),
            )
            conn.execute(
                "INSERT INTO entity_clusters VALUES (?, ?, 'sync_initial', '')",
                (jid, jid),
            )
        # Seed a 2-hop cluster & redirect pointing to D000000044068
        conn.execute("INSERT INTO entities VALUES ('D000000099999', 'political_org', 'old_hop', 'old_hop', 'merged', 'D000000044068', '')")
        conn.execute("INSERT INTO entity_clusters VALUES ('D000000099999', 'D000000044068', 'prev_merge', '')")
        conn.execute("INSERT INTO unique_entity_redirects VALUES ('D000000099999', 'D000000044068', 'prev_merge', '')")
        # Seed annotation rows
        conn.execute("INSERT INTO form_16_grants_detail VALUES (43443, 9539, 9620, 168, 32, 'junk', 'junk', 220, 'D000000031695')")
        conn.execute("INSERT INTO form_16_grants_detail VALUES (43222, 9539, 9620, 157, 15, 'の.5', 'の.5', 21, 'D000000013255')")
        conn.execute("INSERT INTO form_16_grants_detail VALUES (90001, 9468, 9517, 114, 0, 'junk', 'junk', 101, 'D000000031695')")
        conn.execute("INSERT INTO form_16_grants_detail VALUES (90002, 9404, 9429, 149, 0, 'junk', 'junk', 18, 'D000000013255')")
        # Seed u3254 p10 (#166)
        conn.execute("INSERT INTO form_15_political_expenses VALUES (260420, 3254, 10, 0, '日本博新', 'k', 'bad', 'a', 10001, 'R7/5/2', 'D000000004340')")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (260421, 3254, 10, 1, '', '', '', '', 100, '', NULL)")
        conn.execute("INSERT INTO form_15_political_expenses VALUES (260422, 3254, 10, 2, '', '', '', '', 100011, '', NULL)")
        # Seed u9539 p125-152 target rows
        for rid, pg, ridx, _cn, _ceid, _vamt in U9539_FORM16_FIXES:
            old_e = "D000000044089" if rid == 60058 else ("D000000044068" if rid == 59925 else ("U000000035423" if rid == 59926 else None))
            conn.execute(
                "INSERT INTO form_16_grants_detail VALUES (?, 9539, 9620, ?, ?, 'old', 'old', 100, ?)",
                (rid, pg, ridx, old_e),
            )
        # Seed u2759 p25 (#169)
        for rid, ridx, _cn, _ca, amt, ds, _ceid in U2759_P25_FIXES:
            old_e = "D000000042582" if ridx < 5 else ("D000000042583" if ridx < 8 else "D000000042584")
            conn.execute(
                "INSERT INTO form_15_political_expenses VALUES (?, 2759, 25, ?, 'concat', 'concat', 'addr', 'addr', ?, ?, ?)",
                (rid, ridx, amt, ds, old_e),
            )
        return conn

    def test_u2759_p25_subtotal_matches_pdf(self) -> None:
        self.assertEqual(len(U2759_P25_FIXES), 14)
        self.assertEqual(sum(r[4] for r in U2759_P25_FIXES), U2759_P25_SUBTOTAL)

    def test_apply_drop217_end_to_end_and_idempotent(self) -> None:
        conn = self._build_fixture_db()
        res_dry = apply_drop217(conn, execute=False)
        self.assertEqual(res_dry["annot_rows_to_delete"], 4)
        self.assertEqual(res_dry["annot_rows_deleted"], 0)

        res = apply_drop217(conn, execute=True)
        self.assertEqual(res["annot_rows_deleted"], 4)
        self.assertEqual(res["u3254_updated"], 1)
        self.assertEqual(res["u3254_junk_deleted"], 2)
        self.assertEqual(res["u9539_fixed"], len(U9539_FORM16_FIXES))
        self.assertEqual(res["u2759_fixed"], 14)
        self.assertEqual(res["dangling_after"], {})

        # Verify #166, #167, #168 amounts & canonical IDs
        r166 = conn.execute("SELECT amount, entity_id FROM form_15_political_expenses WHERE id = 260420").fetchone()
        self.assertEqual(r166, (693000, "D000000052250"))
        r167 = conn.execute("SELECT cleaned_name, amount, entity_id FROM form_16_grants_detail WHERE id = 60058").fetchone()
        self.assertEqual(r167, ("兵庫維新の会", 8000000, "D000000025260"))
        r168 = conn.execute("SELECT cleaned_name, amount, entity_id FROM form_16_grants_detail WHERE id = 59925").fetchone()
        self.assertEqual(r168, ("石川維新の会", 500000, "D000000022806"))
        r59926 = conn.execute("SELECT cleaned_name, amount, entity_id FROM form_16_grants_detail WHERE id = 59926").fetchone()
        self.assertEqual(r59926, ("福井維新の会", 500000, "D000000023161"))
        # Verify merged statuses and 1-hop flattening on D000000044068
        for eid in ("D000000004340", "D000000044089", "D000000044068", "U000000035423"):
            self.assertEqual(conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()[0], "merged")
        self.assertEqual(
            conn.execute("SELECT unique_entity_id FROM entity_clusters WHERE entity_id = 'D000000099999'").fetchone()[0],
            "D000000022806",
        )
        self.assertEqual(
            conn.execute("SELECT new_unique_entity_id FROM unique_entity_redirects WHERE old_unique_entity_id = 'D000000099999'").fetchone()[0],
            "D000000022806",
        )
        self.assertGreaterEqual(res["flattened_cluster_hops"], 1)
        self.assertGreaterEqual(res["flattened_redirect_hops"], 1)
        # Verify strictly zero-ref pure-garbage entities deleted from entities & entity_clusters
        for eid in ("D000000031695", "D000000013255", "D000000042582", "D000000042583", "D000000042584"):
            self.assertIsNone(conn.execute("SELECT entity_id FROM entities WHERE entity_id = ?", (eid,)).fetchone())
            self.assertIsNone(conn.execute("SELECT entity_id FROM entity_clusters WHERE entity_id = ?", (eid,)).fetchone())

        # Idempotent re-run
        res2 = apply_drop217(conn, execute=True)
        self.assertEqual(res2["annot_rows_deleted"], 0)
        self.assertEqual(res2["u3254_junk_deleted"], 0)
        self.assertEqual(res2["deleted_zero_ref_entities"], [])
        self.assertEqual(res2["flattened_cluster_hops"], 0)
        self.assertEqual(res2["flattened_redirect_hops"], 0)
        self.assertEqual(res2["dangling_after"], {})
        conn.close()


if __name__ == "__main__":
    unittest.main()
