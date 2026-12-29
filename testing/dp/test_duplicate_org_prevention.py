# -*- coding: utf-8 -*-
"""Regression tests for Drop 214: preventing duplicate political orgs in Giin / base.db."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.base_db.metadata import _parse_pdf_metadata, infer_fiscal_year_from_url
from pipeline.core_etl import build_core
from pipeline.core_schema import init_core_schema
from pipeline.entity_id.registry import init_entity_schema, register_or_get_entity
from pipeline.exporters import export_summary_js
from pipeline.mic_registry import _resolve_pref_code
from pipeline.org_matching import infer_org_classification


class TestDuplicateOrgPrevention(unittest.TestCase):
    def test_parse_pdf_metadata_underscore_split_and_url_fy(self) -> None:
        p1 = _parse_pdf_metadata("2025_山口県_自由民主党山口県第三選挙区支部(1_2).pdf")
        p2 = _parse_pdf_metadata("2025_山口県_自由民主党山口県第三選挙区支部(2_2).pdf")
        self.assertEqual(p1["part_no"], 1)
        self.assertEqual(p1["total_parts"], 2)
        self.assertEqual(p2["part_no"], 2)
        self.assertEqual(p2["total_parts"], 2)
        self.assertEqual(p1["report_group_key"], p2["report_group_key"])

        ps = _parse_pdf_metadata("2025_北海道_1016_自由民主党北海道衆議院比例区第三支部（その2） (PDF 1.49MB).pdf")
        self.assertEqual(ps["part_no"], 2)
        self.assertNotIn("その2", ps["org_name_listed"])

        pc = _parse_pdf_metadata("2025_秋田県_みのり川信英後援会（令和８年８月１８日訂正） [1344KB].pdf")
        self.assertEqual(pc["filing_type"], "amendment")

        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.yamanashi.jp/documents/100028/052teiki02.pdf"),
            "R2",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.yamanashi.jp/documents/106365/053teiki03.pdf"),
            "R3",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.yamanashi.jp/documents/106365/010teili03.pdf"),
            "R3",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.yamanashi.jp/documents/127326/58teiki07.pdf"),
            "R7",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.yamanashi.jp/documents/119140/01_20250228r6kaisan.pdf"),
            "R6",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.osaka.lg.jp/documents/141859/08pc0017.pdf"),
            "R8",
        )
        self.assertEqual(
            infer_fiscal_year_from_url("https://www.pref.fukuoka.lg.jp/senkyo/r7-1kai/6-r81127-1r8seitou001.pdf"),
            "R8",
        )
        self.assertIsNone(
            infer_fiscal_year_from_url("https://www.pref.osaka.lg.jp/documents/141837/07pc0017.pdf")
        )

    def test_mic_registry_pref_code_resolution(self) -> None:
        self.assertEqual(_resolve_pref_code("岡山県"), "33")
        self.assertEqual(_resolve_pref_code("東京都"), "13")
        self.assertEqual(_resolve_pref_code("北海道"), "01")
        self.assertEqual(_resolve_pref_code("総務大臣"), "00")
        self.assertEqual(_resolve_pref_code(""), "")

    def test_infer_org_classification_respects_pref_code(self) -> None:
        fake_reg = {
            "parties": frozenset(),
            "political_fund_orgs": frozenset(),
            "party_branches": frozenset(),
            "other_orgs": {},
            "fund_mgmt_orgs": frozenset({"新風会"}),
            "diet_fund_mgmt_orgs": frozenset({"新風会"}),
            "diet_related_orgs": {"新風会": "1号"},
            "fund_mgmt_orgs_by_pref": frozenset({"27|新風会"}),
            "diet_fund_mgmt_orgs_by_pref": frozenset({"27|新風会"}),
            "diet_related_orgs_by_pref": {"27|新風会": "1号"},
        }
        # Osaka (27) matches -> fund mgmt & diet-related
        cat_o, fm_o, dm_o, cl_o = infer_org_classification({}, "新風会", mic_registry=fake_reg, pref_code="27")
        self.assertEqual((cat_o, fm_o, dm_o, cl_o), ("その他の政治団体", 1, 1, "1号"))

        # Kyoto (26) homonym -> must NOT inherit Osaka's flags
        cat_k, fm_k, dm_k, cl_k = infer_org_classification({}, "新風会", mic_registry=fake_reg, pref_code="26")
        self.assertEqual((cat_k, fm_k, dm_k, cl_k), ("その他の政治団体", 0, 0, ""))

    def test_cross_pref_and_distinct_filed_org_guard_in_entity_clusters(self) -> None:
        from pipeline.core_etl import reconcile_political_org_clusters
        from pipeline.entity_id.registry import init_cluster_schema

        conn = sqlite3.connect(":memory:")
        init_entity_schema(conn)
        init_cluster_schema(conn)
        init_core_schema(conn)

        eid_mic = register_or_get_entity(
            conn,
            entity_type="political_org",
            canonical_name="自由民主党兵庫県第八選挙区支部",
            entity_key="自由民主党兵庫県第八選挙区支部#00",
            pref_code="00",
        )
        eid_hyogo = register_or_get_entity(
            conn,
            entity_type="political_org",
            canonical_name="自由民主党兵庫県第八選挙区支部",
            entity_key="自由民主党兵庫県第八選挙区支部#28",
            pref_code="28",
        )
        eid_a = register_or_get_entity(
            conn,
            entity_type="political_org",
            canonical_name="宮城維新の会",
            entity_key="宮城維新の会#04",
            pref_code="04",
        )
        eid_b = register_or_get_entity(
            conn,
            entity_type="political_org",
            canonical_name="自由民主党丸森町支部",
            entity_key="自由民主党丸森町支部#04",
            pref_code="04",
        )

        # Seed bad historical merges into entity_clusters
        conn.executemany(
            "INSERT OR REPLACE INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, ?, '2026-12-18T00:00:00Z')",
            [
                (eid_mic, eid_mic, "sync_initial"),
                (eid_hyogo, eid_mic, "wave1_exact_norm_dedup"),
                (eid_a, eid_a, "sync_initial"),
                (eid_b, eid_a, "clean_org_name_dedup"),
            ],
        )
        conn.executemany(
            "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, '政党の支部', ?)",
            [
                (eid_mic, "自由民主党兵庫県第八選挙区支部", "00"),
                (eid_hyogo, "自由民主党兵庫県第八選挙区支部", "28"),
                (eid_a, "宮城維新の会", "04"),
                (eid_b, "自由民主党丸森町支部", "04"),
            ],
        )
        conn.executemany(
            "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, parse_status, verified_status) VALUES (?, ?, 'R7', '令和7年', 'ok', 'exact')",
            [
                (9668, eid_mic),
                (590, eid_hyogo),
                (4318, eid_a),
                (4358, eid_b),
            ],
        )
        conn.commit()

        stats = reconcile_political_org_clusters(conn)
        self.assertGreaterEqual(stats["distinct_filed_org_split"], 2)

        uid_map = dict(conn.execute("SELECT entity_id, unique_entity_id FROM entity_clusters").fetchall())
        self.assertEqual(uid_map[eid_mic], eid_mic)
        self.assertEqual(uid_map[eid_hyogo], eid_hyogo)
        self.assertEqual(uid_map[eid_a], eid_a)
        self.assertEqual(uid_map[eid_b], eid_b)
        conn.close()


if __name__ == "__main__":
    unittest.main()
