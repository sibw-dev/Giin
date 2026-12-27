# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 202: catalog non-destructive updates & Soumu SD/SK dissolution guards."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import build_r7_org_catalog as cat_mod
from scripts import collect_r7_dissolution_reports as diss_mod


class TestDrop202DissolutionGuards(unittest.TestCase):
    def test_filter_excludes_sk202_and_non_r7_soumu(self) -> None:
        entries = [
            {
                "pref": "総務省",
                "pref_code": "00",
                "title": "自由民主党東京都参議院比例区第十九支部",
                "pdf_url": "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SD20261113/04.pdf",
                "page_title": "令和8年11月13日公表（解散分）",
            },
            {
                "pref": "総務省",
                "pref_code": "00",
                "title": "自由民主党東京都参議院比例区第十九支部",
                "pdf_url": "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SK20261113/04.pdf",
                "page_title": "政党交付金使途等報告書（解散分）",
            },
            {
                "pref": "総務省",
                "pref_code": "00",
                "title": "日本維新の会参議院比例区第17支部",
                "pdf_url": "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/KSS-20260731/01.pdf",
                "page_title": "令和8年7月31日公表",
            },
            {
                "pref": "総務省",
                "pref_code": "00",
                "title": "テスト支部",
                "pdf_url": "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SD20261127/01.pdf",
                "page_title": "令和8年11月27日公表",
            },
            {
                "pref": "総務省",
                "pref_code": "00",
                "title": "過年度支部",
                "pdf_url": "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SD20250530/01.pdf",
                "page_title": "令和7年5月30日公表",
            },
        ]
        filtered = diss_mod._filter_valid_dissolution_entries(entries)
        self.assertEqual(len(filtered), 1)
        self.assertIn("SD20261113/04.pdf", filtered[0]["pdf_url"])

    def test_is_party_branch_entry(self) -> None:
        self.assertTrue(diss_mod.is_party_branch_entry("自由民主党福井県参議院選挙区第一支部"))
        self.assertTrue(diss_mod.is_party_branch_entry("立憲民主党佐賀県第1区総支部"))
        self.assertTrue(diss_mod.is_party_branch_entry("日本共産党中部地区委員会"))
        self.assertTrue(diss_mod.is_party_branch_entry("国民民主党参議院比例区第10総支部"))
        self.assertFalse(diss_mod.is_party_branch_entry("山田太郎後援会"))
        self.assertFalse(diss_mod.is_party_branch_entry("日本医師連盟"))

    def test_discover_follows_portal_breadcrumb_and_skips_sk202(self) -> None:
        from bs4 import BeautifulSoup

        pages = {
            "https://example.pref.jp/r7/teiki.html": (
                "<html><title>定期公表</title><body>"
                "<a href='/portal/index.html'>政治資金収支報告書</a>"
                "</body></html>"
            ),
            "https://example.pref.jp/portal/index.html": (
                "<html><title>政治資金収支報告書ポータル</title><body>"
                "<a href='/r7/kaisan.html'>令和7年分 解散分</a>"
                "</body></html>"
            ),
            "https://example.pref.jp/r7/kaisan.html": (
                "<html><title>令和7年分 解散分公表</title><body>"
                "<a href='/r7/pdf/branch_a.pdf'>自由民主党テスト県第一支部</a>"
                "</body></html>"
            ),
        }

        def fake_fetch(_session, _limiter, url, referer=None):
            html = pages.get(url)
            return BeautifulSoup(html, "html.parser") if html else None

        with patch.object(diss_mod, "fetch_soup", side_effect=fake_fetch):
            res = diss_mod._discover_for_pref(
                "テスト県",
                ["https://example.pref.jp/r7/teiki.html"],
                diss_mod.HostRateLimiter(delay=0.35),
                set(),
                max_subpages=20,
                max_depth=3,
            )
        self.assertFalse(res["blocked"])
        self.assertEqual(len(res["pdfs"]), 1)
        self.assertEqual(res["pdfs"][0]["pdf_url"], "https://example.pref.jp/r7/pdf/branch_a.pdf")

    def test_discover_soumu_excludes_sk202_before_manifest(self) -> None:
        from bs4 import BeautifulSoup

        pages = {
            "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/index.html": (
                "<html><title>政治資金収支報告書</title><body>"
                "<a href='/senkyo/seiji_s/seijishikin/contents/SD20260731/index.html'>令和8年7月31日公表（解散分）</a>"
                "<a href='/senkyo/seiji_s/seijishikin/contents/SK20260731/index.html'>政党交付金使途等報告書（解散分）</a>"
                "</body></html>"
            ),
            "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SD20260731/index.html": (
                "<html><title>令和8年7月31日公表（解散分）</title><body>"
                "<a href='/senkyo/seiji_s/seijishikin/contents/SD20260731/22.pdf'>自由民主党東京都参議院比例区第六十二支部</a>"
                "<a href='/senkyo/seiji_s/seijishikin/contents/SK20260731/22.pdf'>自由民主党東京都参議院比例区第六十二支部</a>"
                "</body></html>"
            ),
        }

        def fake_fetch(_session, _limiter, url, referer=None):
            html = pages.get(url)
            return BeautifulSoup(html, "html.parser") if html else None

        with patch.object(diss_mod, "fetch_soup", side_effect=fake_fetch):
            res = diss_mod._discover_for_pref(
                "総務省",
                ["https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/index.html"],
                diss_mod.HostRateLimiter(delay=0.35),
                set(),
                max_subpages=20,
                max_depth=3,
            )
        urls = [p["pdf_url"] for p in res["pdfs"]]
        self.assertEqual(urls, ["https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/contents/SD20260731/22.pdf"])


class TestDrop202CatalogPreservation(unittest.TestCase):
    def test_incremental_build_preserves_dissolution_and_other_prefs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            base_db = td_path / "base.db"
            batch_db = td_path / "batch.db"
            reports_dir = td_path / "reports"
            reports_dir.mkdir()
            # Create one fake Fukui PDF on disk
            (reports_dir / "2025_福井県_自由民主党福井県テスト支部.pdf").write_bytes(b"%PDF-1.4\n" + b"0" * 1200)

            cache_path = td_path / "cache.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "entry_count": 1,
                        "error_count": 0,
                        "errors": [],
                        "source_stats": {"福井県": 1},
                        "entries": [
                            {
                                "source": "福井県",
                                "source_category": "政党の支部",
                                "parent_text": "",
                                "page_url": "https://www.pref.fukui.lg.jp/doc/senkan/r7shuushi/jiyuuminshutou-aks.html",
                                "page_title": "自由民主党（あ〜さ行）",
                                "section_heading": "政党の支部",
                                "title": "自由民主党福井県テスト支部",
                                "pdf_url": "https://www.pref.fukui.lg.jp/doc/senkan/r7shuushi/test.pdf",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            conn = sqlite3.connect(str(base_db))
            conn.executescript(
                """
                CREATE TABLE core_prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT);
                INSERT INTO core_prefectures VALUES ('18', '福井県'), ('41', '佐賀県'), ('13', '東京都');
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT, pref_code TEXT, org_name_listed TEXT, org_entity_id TEXT);
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER, file_path TEXT, source_pdf_url TEXT);
                CREATE TABLE core_reports (
                    report_uid INTEGER PRIMARY KEY, org_entity_id TEXT,
                    income_current_year INTEGER, total_expense INTEGER,
                    dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                    donation_political_org INTEGER, donation_anonymous INTEGER,
                    business_income_total INTEGER, loan_income_total INTEGER,
                    grant_income_total INTEGER, other_income_total INTEGER,
                    ordinary_expense_total INTEGER, political_expense_total INTEGER
                );
                CREATE TABLE core_organizations (
                    entity_id TEXT PRIMARY KEY, pref_code TEXT, org_name TEXT,
                    org_category TEXT, is_fund_management_org INTEGER, is_diet_member_related_org INTEGER
                );
                """
            )
            conn.execute(cat_mod.R7_ORG_CATALOG_DDL)
            # Pre-existing rows: 1 Tokyo regular + 1 Fukui dissolution_r7
            conn.execute(
                "INSERT INTO r7_org_catalog VALUES ('R7','13:U:tokyo','13','東京既存団体','その他の政治団体',0,0,'html','undigitized',NULL,1,'a.pdf','','')"
            )
            conn.execute(
                "INSERT INTO r7_org_catalog VALUES ('R7','18:DISS:old','18','福井解散支部','政党の支部',0,0,'dissolution_r7','digitized',999,1,'diss.pdf','','')"
            )
            conn.commit()
            conn.close()

            # Empty batch_db
            bconn = sqlite3.connect(str(batch_db))
            bconn.executescript(
                """
                CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT, is_zero_activity INTEGER);
                CREATE TABLE page_jobs (job_id INTEGER PRIMARY KEY, file_id INTEGER, detected_form_no INTEGER, status TEXT, structured_json TEXT);
                """
            )
            bconn.close()

            with patch.object(cat_mod, "DEFAULT_DOWNLOAD_LIST_CSV", td_path / "missing.csv"), patch.object(
                cat_mod, "DEFAULT_LIST_PDF_DIR", td_path / "missing_lists"
            ):
                cat_mod.build_and_save_catalog(
                    cache_path=cache_path,
                    apply_org_names=False,
                    prefs={"福井県"},
                    base_db_path=base_db,
                    reports_dir=reports_dir,
                    batch_db_path=batch_db,
                )

            conn = sqlite3.connect(str(base_db))
            rows = conn.execute(
                "SELECT org_key, pref_code, category_source, status FROM r7_org_catalog ORDER BY org_key"
            ).fetchall()
            conn.close()
            keys = {r[0] for r in rows}
            self.assertIn("13:U:tokyo", keys)
            self.assertIn("18:DISS:old", keys)
            self.assertTrue(any(k.startswith("18:U:") for k in keys))


if __name__ == "__main__":
    unittest.main()
