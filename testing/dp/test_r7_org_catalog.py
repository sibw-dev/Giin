# -*- coding: utf-8 -*-
"""Unit tests for scripts/build_r7_org_catalog.py and clean org_name helpers."""

from pathlib import Path
import tempfile
import unittest

from scripts.build_r7_org_catalog import (
    classify_from_html_context,
    clean_official_org_name,
    normalize_org_key,
    parse_akita_local_html,
)


class TestBuildR7OrgCatalog(unittest.TestCase):
    def test_clean_official_org_name_strips_part_and_pdf_noise(self) -> None:
        self.assertEqual(
            clean_official_org_name("公明党（１／４）〔表紙、収支の総括表、収入〕（PDF：1,234KB）"),
            "公明党",
        )
        self.assertEqual(
            clean_official_org_name("自由民主党大阪府第二選挙区支部 (PDF 456KB)"),
            "自由民主党大阪府第二選挙区支部",
        )
        self.assertEqual(clean_official_org_name("000010_029501"), "")
        self.assertEqual(clean_official_org_name("PDF"), "")

    def test_osaka_subpage_urls_override_mixed_source_category(self) -> None:
        cat, fund, diet, _ = classify_from_html_context(
            source_name="大阪府",
            page_url="https://www.pref.osaka.lg.jp/o190010/senkan/syuushikouhyou/r7teiki/r7sonota.html",
            page_title="その他の政治団体",
            section_heading="あ行",
            parent_text="その他の政治団体",
            source_category="政党の支部入口（政党別9ページへ分岐）",
            org_name="21世紀の中央区と大阪を考える会",
        )
        self.assertEqual((cat, fund, diet), ("その他の政治団体", 0, 0))

        cat2, fund2, diet2, _ = classify_from_html_context(
            source_name="大阪府",
            page_url="https://www.pref.osaka.lg.jp/o190010/senkan/syuushikouhyou/r7teiki/r7shikin.html",
            page_title="資金管理団体",
            section_heading="",
            parent_text="",
            source_category="政党の支部入口（政党別9ページへ分岐）",
            org_name="テスト後援会",
        )
        self.assertEqual((cat2, fund2, diet2), ("その他の政治団体", 1, 0))

        cat3, fund3, diet3, _ = classify_from_html_context(
            source_name="大阪府",
            page_url="https://www.pref.osaka.lg.jp/o190010/senkan/syuushikouhyou/r7teiki/r7kokkai.html",
            page_title="国会議員関係政治団体",
            section_heading="",
            parent_text="",
            source_category="政党の支部入口（政党別9ページへ分岐）",
            org_name="自由民主党大阪府第二選挙区支部",
        )
        self.assertEqual(diet3, 1)
        self.assertEqual(cat3, "政党の支部")

    def test_soumu_segments(self) -> None:
        self.assertEqual(
            classify_from_html_context("総務省", "https://www.soumu.go.jp/.../SS20261127/SF/sf.html", "", "", "", "政党", "自由民主党")[0],
            "政党",
        )
        self.assertEqual(
            classify_from_html_context("総務省", "https://www.soumu.go.jp/.../SS20261127/SS/ss.html", "", "", "", "政党・政治資金団体", "一般財団法人国民政治協会")[0],
            "政治資金団体",
        )

    def test_normalize_org_key_groups_variants(self) -> None:
        self.assertEqual(normalize_org_key("自由民主党 大阪府第一支部"), normalize_org_key("自由民主党大阪府第一支部"))

    def test_nfkc_parens_shizuoka_and_kanagawa(self) -> None:
        cat, fund, diet, _ = classify_from_html_context(
            source_name="静岡県",
            page_url="https://www.pref.shizuoka.jp/page.html",
            page_title="その他の政治団体（国会議員関係政治団体を除く。）【し】",
            section_heading="その他の政治団体（国会議員関係政治団体を除く。）【し】",
            parent_text="",
            source_category="政党・資金管理・その他入口",
            org_name="テスト政治団体",
        )
        self.assertEqual((cat, fund, diet), ("その他の政治団体", 0, 0))

        cat2, fund2, diet2, _ = classify_from_html_context(
            source_name="静岡県",
            page_url="https://www.pref.shizuoka.jp/page2.html",
            page_title="国会議員関係政治団体（その他の政治団体）",
            section_heading="",
            parent_text="",
            source_category="入口",
            org_name="テスト後援会",
        )
        self.assertEqual((cat2, fund2, diet2), ("その他の政治団体", 0, 1))

        cat3, fund3, diet3, _ = classify_from_html_context(
            source_name="神奈川県",
            page_url="https://www.pref.kanagawa.jp/index.html",
            page_title="政治資金収支報告書",
            section_heading="資金管理団体（国会議員関係政治団体を除く。） お",
            parent_text="お",
            source_category="入口",
            org_name="テスト資金管理団体",
        )
        self.assertEqual((cat3, fund3, diet3), ("その他の政治団体", 1, 0))

    def test_wakayama_non_fund_title(self) -> None:
        cat, fund, diet, _ = classify_from_html_context(
            source_name="和歌山県",
            page_url="https://www.pref.wakayama.lg.jp/d00223316.html",
            page_title="ワから始まる資金管理団体以外（令和7年分）政治団体の収支報告書の公表について | 和歌山県",
            section_heading="政治団体の収支報告書の公表について 令和8年11月30日公表（定期公表）",
            parent_text="ワから始まる団体",
            source_category="入口",
            org_name="わかくさ会",
        )
        self.assertEqual((cat, fund, diet), ("その他の政治団体", 0, 0))

    def test_akita_diet_heading_fallback_and_local_html(self) -> None:
        cat, fund, diet, _ = classify_from_html_context(
            source_name="秋田県",
            page_url="https://www.pref.akita.lg.jp/pages/archive/100192",
            page_title="令和７年分政治資金収支報告書について（定期公表）",
            section_heading="国会議員関係政治団体",
            parent_text="",
            source_category="国会議員関係政治団体",
            org_name="秋田テスト後援会",
        )
        self.assertEqual((cat, fund, diet), ("その他の政治団体", 0, 1))

        with tempfile.TemporaryDirectory() as tmp:
            akita_html = Path(tmp) / "akita_r7.html"
            akita_html.write_text(
                """
                <html><head><title>令和７年分政治資金収支報告書について（定期公表）</title></head>
                <body>
                  <h2>国会議員関係政治団体</h2>
                  <ul>
                    <li><a href="https://www.pref.akita.lg.jp/uploads/public/r7kokkaigiin/r7_ok_org.pdf">秋田テスト後援会（PDF：123KB）</a></li>
                    <li><a href="https://www.pref.akita.lg.jp/r7syusi/old_skip.pdf">旧除外団体（PDF：100KB）</a></li>
                  </ul>
                </body></html>
                """,
                encoding="utf-8",
            )
            entries = parse_akita_local_html(akita_html)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["pdf_url"], "https://www.pref.akita.lg.jp/uploads/public/r7kokkaigiin/r7_ok_org.pdf")
            self.assertEqual(entries[0]["section_heading"], "国会議員関係政治団体")
            self.assertTrue(all("/r7syusi/" not in e["pdf_url"].lower() for e in entries))

    def test_diet_member_related_page_title_and_non_branch_heading(self) -> None:
        cat_hk, fund_hk, diet_hk, _ = classify_from_html_context(
            source_name="北海道",
            page_url="https://www.oshima.pref.hokkaido.lg.jp/ts/tss/senkan/274035.html",
            page_title="R8.11.27公表_政治資金収支報告書のインターネット公表（渡島支所_国会議員関係政治団体）",
            section_heading="あ行",
            parent_text="渡島支所 / 国会議員関係",
            source_category="14支所入口（札幌市以外）",
            org_name="おおさか誠二連合後援会",
        )
        self.assertEqual((cat_hk, fund_hk, diet_hk), ("その他の政治団体", 0, 1))

        cat_kn, fund_kn, diet_kn, _ = classify_from_html_context(
            source_name="神奈川県",
            page_url="https://www.pref.kanagawa.jp/osirase/9400/r81126/0101ku.html",
            page_title="政治資金収支報告書 令和8年11月26日公表（令和7年分 定期公表） : 神奈川県",
            section_heading="国会議員関係政治団体（政党の支部を除く。） あ",
            parent_text="あ",
            source_category="入口",
            org_name="あさお慶一郎君を応援する会",
        )
        self.assertEqual((cat_kn, fund_kn, diet_kn), ("その他の政治団体", 0, 1))

    def test_load_batch_cover_categories_extracts_mece_and_flags(self) -> None:
        import json
        import sqlite3
        from scripts.build_r7_org_catalog import _load_batch_cover_categories

        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, file_path TEXT)")
            conn.execute(
                "CREATE TABLE page_jobs (job_id INTEGER PRIMARY KEY, file_id INTEGER, detected_form_no INTEGER, structured_json TEXT)"
            )
            conn.executemany(
                "INSERT INTO pdf_files VALUES (?, ?)",
                [
                    (1, r"D:\Reports\2025\2025_北海道_テスト支部.pdf"),
                    (2, r"D:\Reports\2025\2025_秋田県_テスト後援会.pdf"),
                    (3, r"D:\Reports\2025\2025_東京都_テスト政党.pdf"),
                ],
            )
            conn.executemany(
                "INSERT INTO page_jobs VALUES (?, ?, ?, ?)",
                [
                    (1, 1, 1, json.dumps({"is_cat_party_branch": 1, "is_fund_mgmt_org": 0, "is_diet_member_related_org": 1})),
                    (2, 2, 1, json.dumps({"is_cat_other": 1, "is_fund_mgmt_org": 1, "is_diet_clause_1": 1})),
                    (3, 3, 1, json.dumps({"is_cat_party": 1})),
                ],
            )
            got = _load_batch_cover_categories(conn)
            self.assertEqual(got["2025_北海道_テスト支部.pdf"], ("政党の支部", 0, 1))
            self.assertEqual(got["2025_秋田県_テスト後援会.pdf"], ("その他の政治団体", 1, 1))
            self.assertEqual(got["2025_東京都_テスト政党.pdf"], ("政党", 0, 0))
        finally:
            conn.close()

    def test_mixed_source_category_does_not_inflate_diet_flag(self) -> None:
        # Gifu 525460.html normal heading -> is_diet=0
        cat_g1, fund_g1, diet_g1, _ = classify_from_html_context(
            source_name="岐阜県",
            page_url="https://www.pref.gifu.lg.jp/page/525460.html",
            page_title="令和8年度公表収支報告書／その他団体／国議・ア行からタ行 - 岐阜県公式ホームページ",
            section_heading="その他 の政治団体（ア）",
            parent_text="",
            source_category="その他の政治団体（国会議員関係・ア〜タ行）",
            org_name="あつむを育てる会",
        )
        self.assertEqual((cat_g1, fund_g1, diet_g1), ("その他の政治団体", 0, 0))

        # Gifu 525460.html explicit diet heading -> is_diet=1
        cat_g2, fund_g2, diet_g2, _ = classify_from_html_context(
            source_name="岐阜県",
            page_url="https://www.pref.gifu.lg.jp/page/525460.html",
            page_title="令和8年度公表収支報告書／その他団体／国議・ア行からタ行 - 岐阜県公式ホームページ",
            section_heading="その他 の政治団体（国会議員関係政治団体）",
            parent_text="",
            source_category="その他の政治団体（国会議員関係・ア〜タ行）",
            org_name="テスト国会議員後援会",
        )
        self.assertEqual((cat_g2, fund_g2, diet_g2), ("その他の政治団体", 0, 1))

        # Nagasaki mixed label with 資金管理団体（再掲） -> is_fund=1, is_diet=0
        cat_n, fund_n, diet_n, _ = classify_from_html_context(
            source_name="長崎県",
            page_url="https://www.pref.nagasaki.jp/bunrui/kenseijoho/senkyo/shushi/r7/",
            page_title="令和7年分定期公表",
            section_heading="資金管理団体（再掲）※令和7年12月31日現在の状況",
            parent_text="",
            source_category="国会議員関係政治団体・資金管理団体",
            org_name="テスト資金管理団体",
        )
        self.assertEqual((cat_n, fund_n, diet_n), ("その他の政治団体", 1, 0))

    def test_load_non_r7_pdf_filenames_skips_prior_years(self) -> None:
        import sqlite3
        from scripts.build_r7_org_catalog import _load_non_r7_pdf_filenames

        conn = sqlite3.connect(":memory:")
        try:
            conn.execute("CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT)")
            conn.execute("CREATE TABLE pdf_files (file_id INTEGER PRIMARY KEY, report_uid INTEGER, file_path TEXT)")
            conn.executemany(
                "INSERT INTO base_reports VALUES (?, ?)",
                [(1, "R5"), (2, "R6"), (3, "R7")],
            )
            conn.executemany(
                "INSERT INTO pdf_files VALUES (?, ?, ?)",
                [
                    (1, 1, r"D:\dev\Giin\Reports\2025\2025_宮城県_公明党石巻総支部_R5.pdf"),
                    (2, 2, r"D:\dev\Giin\Reports\2025\2025_宮城県_公明党石巻総支部_R6.pdf"),
                    (3, 3, r"D:\dev\Giin\Reports\2025\2025_宮城県_公明党石巻総支部.pdf"),
                ],
            )
            skipped = _load_non_r7_pdf_filenames(conn)
            self.assertEqual(
                skipped,
                {
                    "2025_宮城県_公明党石巻総支部_R5.pdf",
                    "2025_宮城県_公明党石巻総支部_R6.pdf",
                },
            )
            self.assertNotIn("2025_宮城県_公明党石巻総支部.pdf", skipped)
        finally:
            conn.close()

    def test_load_priority5_reconcile_keys_filters_p1_4_undigitized_counterparties(self) -> None:
        import sqlite3
        from scripts.digitize_catalog_targets import _load_priority5_reconcile_keys

        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(
                """
                CREATE TABLE v_public_organizations (
                    unique_entity_id TEXT PRIMARY KEY,
                    org_category TEXT,
                    is_diet_member_related_org INTEGER
                );
                CREATE TABLE core_inter_org_reconciliation (
                    fiscal_year TEXT,
                    sender_unique_entity_id TEXT,
                    receiver_unique_entity_id TEXT,
                    sender_name TEXT,
                    receiver_name TEXT
                );
                INSERT INTO v_public_organizations VALUES
                    ('D_PARTY', '政党', 0),
                    ('D_BRANCH', '政党の支部', 0),
                    ('D_OTHER_DIG', 'その他の政治団体', 0);
                INSERT INTO core_inter_org_reconciliation VALUES
                    ('R7', 'D_PARTY', 'U_MISSING_A', '自由民主党', 'テスト後援会'),
                    ('R7', 'U_MISSING_B', 'D_BRANCH', 'サンプル政治連盟', '公明党東京支部'),
                    ('R7', 'D_PARTY', 'D_OTHER_DIG', '自由民主党', '既データ化団体'),
                    ('R7', 'D_OTHER_DIG', 'U_ONLY_OTHER', '既データ化団体', '無関係団体'),
                    ('R6', 'D_PARTY', 'U_OLD_FY', '自由民主党', '過年度団体');
                """
            )
            keys = _load_priority5_reconcile_keys(conn, "R7")
            self.assertIn("テスト後援会", keys)
            self.assertIn("サンプル政治連盟", keys)
            self.assertNotIn("既データ化団体", keys)
            self.assertNotIn("無関係団体", keys)
            self.assertNotIn("過年度団体", keys)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
