# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 208 Part B Batch API counterparty verifier & adoption guards."""

from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts import verify_p5_counterparties_batch as partb


class TestDrop208PartBBatch(unittest.TestCase):
    def _build_maps(self, names: list[str]):
        exact = defaultdict(set)
        pref = []
        cat_keys = set()
        for nm in names:
            for k in extract_political_org_reconcile_keys(nm):
                exact[k].add(nm)
                cat_keys.add(k)
                if len(k) >= 9:
                    pref.append((k, "00", nm))
        return exact, pref, cat_keys

    def test_build_request_and_chunking(self):
        pages = [
            {
                "page_key": f"doc_{i}.pdf::p1",
                "file_path": f"doc_{i}.pdf",
                "page_no": 1,
                "report_uid": i,
                "form_no": 15,
                "pref_code": "13",
                "rows": [
                    {
                        "table": "form_15_political_expenses",
                        "row_id": i,
                        "row_index": 0,
                        "amount": 500000,
                        "date_str": "R7/4/1",
                        "name_raw": "テスト支部",
                        "address_raw": "東京都",
                    }
                ],
            }
            for i in range(605)
        ]
        chunks = partb.chunk_pages(pages, max_per_chunk=300)
        self.assertEqual([len(c) for c in chunks], [300, 300, 5])
        req = partb.build_page_request_payload(pages[0], (1, "image/jpeg", "AAA"))
        self.assertEqual(req["generationConfig"]["thinkingConfig"]["thinkingLevel"], "minimal")
        self.assertEqual(req["generationConfig"]["mediaResolution"], "MEDIA_RESOLUTION_HIGH")
        self.assertIn("form_15_political_expenses:0", req["contents"][0]["parts"][0]["text"])

    def test_tier_adoption_guards_and_review_routing(self):
        exact, pref, cat_keys = self._build_maps([
            "自由民主党東京都参議院比例区第五十八支部",
            "日本医療法人連盟",
        ])
        base_row = {
            "table": "form_15_political_expenses",
            "row_id": 1,
            "bucket": "D",
            "name_raw": "自由民主党東京 AXW",
            "cleaned_name": "自由民主党東京 AXW",
            "pref_code": "00",
        }
        # Tier A: exact/unique catalog match
        act, nm = partb.classify_row_adoption(
            base_row,
            {"row_type": "political_org", "official_name": "自由民主党東京都参議院比例区第五十八支部", "confidence": "high"},
            page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual((act, nm), ("tier_a_catalog", "自由民主党東京都参議院比例区第五十八支部"))

        # Tier B: visibly corrupted source name repaired cleanly even if unlisted
        act, nm = partb.classify_row_adoption(
            base_row,
            {"row_type": "political_org", "official_name": "広島東部政経同友会", "confidence": "high"},
            page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual((act, nm), ("tier_b_clean", "広島東部政経同友会"))

        # Tier C: non_political_corp allowed on form_15, blocked on form_05/form_16
        corp_pred = {"row_type": "non_political_corp", "official_name": "株式会社テスト商事", "confidence": "high"}
        act, nm = partb.classify_row_adoption(
            base_row, corp_pred, page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual((act, nm), ("tier_c_corp", "株式会社テスト商事"))
        for blocked_tbl in ("form_05_grant_income", "form_16_grants_detail"):
            r_blk = {**base_row, "table": blocked_tbl}
            act, _ = partb.classify_row_adoption(
                r_blk, corp_pred, page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
            )
            self.assertEqual(act, "review")

        # Catalog-protected org MUST NOT be reclassified as non_political_corp
        act, _ = partb.classify_row_adoption(
            base_row,
            {"row_type": "non_political_corp", "official_name": "日本医療法人連盟", "confidence": "high"},
            page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual(act, "review")

        # Subtotal / deleted / individual / unreadable / medium confidence MUST route to review
        for bad_pred, pdel in [
            ({"row_type": "subtotal_or_header", "official_name": "(計)", "confidence": "high"}, False),
            ({"row_type": "deleted_page", "official_name": "自由民主党東京都参議院比例区第五十八支部", "confidence": "high"}, False),
            ({"row_type": "political_org", "official_name": "自由民主党東京都参議院比例区第五十八支部", "confidence": "high"}, True),
            ({"row_type": "individual", "official_name": "山田太郎", "confidence": "high"}, False),
            ({"row_type": "unreadable", "official_name": "", "confidence": "low"}, False),
            ({"row_type": "political_org", "official_name": "自由民主党東京都参議院比例区第五十八支部", "confidence": "medium"}, False),
        ]:
            act, _ = partb.classify_row_adoption(
                base_row, bad_pred, page_deleted=pdel, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
            )
            self.assertEqual(act, "review")

    def test_apply_results_clears_entity_id_for_anti_boomerang(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            work = Path(td) / "work"
            work.mkdir()
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
                CREATE TABLE r7_org_catalog (fiscal_year TEXT, pref_code TEXT, official_org_name TEXT, status TEXT);
                CREATE TABLE core_organizations (pref_code TEXT, org_name TEXT);
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT
                );
                INSERT INTO r7_org_catalog VALUES ('R7', '13', '自由民主党東京都第十一選挙区支部', 'digitized');
                INSERT INTO form_15_political_expenses VALUES (10, '自由民主党東京11選', '自由民主党東京11選', 'D000000099999');
                """
            )
            conn.commit()
            conn.close()
            cache_row = {
                "page_key": "a.pdf::p2",
                "ok": True,
                "parsed": {
                    "page_deleted": False,
                    "rows": [
                        {
                            "row_key": "form_15_political_expenses:10",
                            "row_type": "political_org",
                            "official_name": "自由民主党東京都第十一選挙区支部",
                            "confidence": "high",
                            "note": "clear",
                        }
                    ],
                },
            }
            (work / "results_by_page.jsonl").write_text(json.dumps(cache_row, ensure_ascii=False) + "\n", encoding="utf-8")
            pages = [
                {
                    "page_key": "a.pdf::p2",
                    "file_path": "a.pdf",
                    "page_no": 2,
                    "report_uid": 1,
                    "form_no": 15,
                    "pref_code": "13",
                    "rows": [
                        {
                            "table": "form_15_political_expenses",
                            "row_id": 10,
                            "report_uid": 1,
                            "form_no": 15,
                            "page_no": 2,
                            "bucket": "A2",
                            "entity_id": "D000000099999",
                            "amount": 500000,
                            "date_str": "R7/5/1",
                            "name_raw": "自由民主党東京11選",
                            "cleaned_name": "自由民主党東京11選",
                            "pref_code": "13",
                        }
                    ],
                }
            ]
            res = partb.apply_results(db, pages, work, execute=True)
            self.assertEqual(res["applied"], 1)
            conn = sqlite3.connect(str(db))
            row = conn.execute("SELECT cleaned_name, name_entity_key, entity_id FROM form_15_political_expenses WHERE id=10").fetchone()
            conn.close()
            self.assertEqual(row, ("自由民主党東京都第十一選挙区支部", "自由民主党東京都第十一選挙区支部", None))
            self.assertTrue((work / "partb_results.csv").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_pipe_row_key_hq_alias_and_tier_b_bad_marker(self):
        exact, pref, cat_keys = self._build_maps(["立憲民主党"])
        base_row = {
            "table": "form_05_grant_income",
            "row_id": 10,
            "bucket": "D",
            "name_raw": "立憲民主覚ユヾ部",
            "cleaned_name": "立憲民主覚ユヾ部",
            "pref_code": "00",
        }
        # HQ alias resolves 立憲民主党本部 -> 立憲民主党 (tier_a_catalog)
        act, nm = partb.classify_row_adoption(
            base_row,
            {"row_type": "political_org", "official_name": "立憲民主党本部", "confidence": "high"},
            page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual((act, nm), ("tier_a_catalog", "立憲民主党"))

        # Tier B blocks leaked markers such as 政党助成金 / 自由民主党支部
        act, _ = partb.classify_row_adoption(
            {**base_row, "name_raw": "自民党(中)政党助助協助"},
            {"row_type": "political_org", "official_name": "自由民主党本部政党助成金自由民主党支部", "confidence": "high"},
            page_deleted=False, exact_map=exact, prefix_cands=pref, catalog_keys=cat_keys,
        )
        self.assertEqual(act, "review")

        # Pipe-suffixed row_key parsed cleanly in apply_results
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            work = Path(td) / "work"
            work.mkdir()
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
                CREATE TABLE r7_org_catalog (fiscal_year TEXT, pref_code TEXT, official_org_name TEXT, status TEXT);
                CREATE TABLE core_organizations (pref_code TEXT, org_name TEXT);
                CREATE TABLE form_05_grant_income (
                    id INTEGER PRIMARY KEY, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT
                );
                INSERT INTO core_organizations VALUES ('00', '立憲民主党');
                INSERT INTO form_05_grant_income VALUES (10, '立憲民主覚ユヾ部', '立憲民主覚ユヾ部', 'D000000088888');
                """
            )
            conn.commit()
            conn.close()
            cache_row = {
                "page_key": "b.pdf::p3",
                "ok": True,
                "parsed": {
                    "page_deleted": False,
                    "rows": [
                        {
                            "row_key": "form_05_grant_income:10 | r1 | 金額=10,000,000円",
                            "row_type": "political_org",
                            "official_name": "立憲民主党本部",
                            "confidence": "high",
                            "note": "pipe echo",
                        }
                    ],
                },
            }
            (work / "results_by_page.jsonl").write_text(json.dumps(cache_row, ensure_ascii=False) + "\n", encoding="utf-8")
            pages = [
                {
                    "page_key": "b.pdf::p3",
                    "file_path": "b.pdf",
                    "page_no": 3,
                    "report_uid": 2,
                    "form_no": 5,
                    "pref_code": "00",
                    "rows": [
                        {
                            **base_row,
                            "report_uid": 2,
                            "form_no": 5,
                            "page_no": 3,
                            "entity_id": "D000000088888",
                            "amount": 10000000,
                            "date_str": "R7/4/1",
                        }
                    ],
                }
            ]
            res = partb.apply_results(db, pages, work, execute=True)
            self.assertEqual(res["applied"], 1)
            conn = sqlite3.connect(str(db))
            row = conn.execute("SELECT cleaned_name, entity_id FROM form_05_grant_income WHERE id=10").fetchone()
            conn.close()
            self.assertEqual(row, ("立憲民主党", None))


if __name__ == "__main__":
    unittest.main()
