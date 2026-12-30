# -*- coding: utf-8 -*-
"""Unit tests for Drop 227: R7 party-ticket <=200k asymmetry, C1/non-pol guards, and idempotency."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline import core_etl
from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    is_local_assembly_group_name,
)
from scripts.apply_drop227_r4444_and_p5_wave5 import apply_drop227


class TestDrop227R4444AndP5Wave5(unittest.TestCase):
    def test_c1_local_assembly_group_and_protected(self) -> None:
        for c1 in ("日本共産党福島県議団", "自由民主党岡山市議団", "日本共産党札幌市議団"):
            self.assertTrue(is_local_assembly_group_name(c1), c1)
        for ok in ("自由民主党世田谷区議団世王谷区政研究会", "日本共産党国会議員団", "自由民主党"):
            self.assertFalse(is_local_assembly_group_name(ok), ok)

    def test_non_pol_youth_and_industry_and_protected(self) -> None:
        for non_pol in (
            "日本民主青年同盟北海道委員会",
            "日本民主靑年同盟東京都委員会",
            "身本民主青年同盟愛知県委員会",
            "日本将棋連盟北海道支部連合会",
            "渡部会計事務所",
            "北國新聞政経懇話会事務局",
            "新潟日報政経懇話会事務局",
            "広島県測量設計業協会",
            "熊本県法面保護協会熊本市支部",
            "地方職員共済組合本部支部宿泊経経",
        ):
            self.assertTrue(is_explicit_non_political_corp_name(non_pol), non_pol)
        for pol in (
            "神奈川県トラック協会政策研究会",
            "社会民主主義フォーラム",
            "自由民主党東京都支部連合会",
            "西田昌司東京政経セミナー事務局",
        ):
            self.assertFalse(is_explicit_non_political_corp_name(pol), pol)

    def test_checkbox_kou_chudo_kaikaku(self) -> None:
        self.assertEqual(clean_name("中道改革連合口").cleaned_text, "中道改革連合")

    def test_r7_party_ticket_200k_account_asymmetry(self) -> None:
        def _run_for_fy(fy: str):
            conn = sqlite3.connect(":memory:")
            try:
                conn.executescript(
                    """
                    CREATE TABLE entities (
                        entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT, status TEXT DEFAULT 'active',
                        created_at TEXT DEFAULT ''
                    );
                    CREATE TABLE entity_clusters (
                        entity_id TEXT PRIMARY KEY, unique_entity_id TEXT
                    );
                    CREATE TABLE core_organizations (
                        entity_id TEXT PRIMARY KEY, org_name TEXT, pref_code TEXT,
                        representative_name TEXT DEFAULT '', is_fund_management_org INTEGER DEFAULT 0,
                        is_diet_member_related_org INTEGER DEFAULT 0, org_category TEXT DEFAULT 'その他の政治団体'
                    );
                    CREATE TABLE core_reports (
                        report_uid INTEGER PRIMARY KEY, org_entity_id TEXT, fiscal_year TEXT,
                        pdf_url TEXT DEFAULT '', parse_status TEXT DEFAULT 'parsed', source_pdf_name TEXT DEFAULT ''
                    );
                    CREATE TABLE core_expense_lines (
                        line_uid TEXT PRIMARY KEY, report_uid INTEGER, form_no INTEGER,
                        category TEXT, purpose TEXT, payee_name TEXT,
                        recipient_org_entity_id TEXT DEFAULT '', payee_entity_id TEXT,
                        recipient_type TEXT DEFAULT '政治団体', is_other_aggregate INTEGER DEFAULT 0,
                        amount INTEGER, transaction_date TEXT DEFAULT ''
                    );
                    CREATE TABLE core_income_lines (
                        line_uid TEXT PRIMARY KEY, report_uid INTEGER, form_no INTEGER,
                        donor_type TEXT, payer_name TEXT, donor_entity_id TEXT,
                        is_other_aggregate INTEGER DEFAULT 0, amount INTEGER, transaction_date TEXT DEFAULT ''
                    );
                    CREATE TABLE core_inter_org_reconciliation (
                        fiscal_year TEXT, sender_unique_entity_id TEXT, receiver_unique_entity_id TEXT,
                        sender_name TEXT, receiver_name TEXT, sender_report_uid INTEGER, receiver_report_uid INTEGER,
                        sender_pdf_url TEXT, receiver_pdf_url TEXT, sender_parse_status TEXT, receiver_parse_status TEXT,
                        sender_tx_count INTEGER, sender_amount INTEGER, receiver_tx_count INTEGER, receiver_amount INTEGER,
                        diff_amount INTEGER, match_status TEXT, triage_category TEXT, created_at TEXT
                    );
                    """
                )
                conn.executemany(
                    "INSERT INTO entities VALUES (?, 'political_org', ?, 'active', '')",
                    [
                        ("D_SENDER", "甲政治団体"),
                        ("D_TICKET_200", "乙政経セミナー事務局"),
                        ("D_TICKET_250", "丙政経セミナー事務局"),
                        ("D_DONATE_150", "丁政経セミナー事務局"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO entity_clusters VALUES (?, ?)",
                    [
                        ("D_SENDER", "D_SENDER"),
                        ("D_TICKET_200", "D_TICKET_200"),
                        ("D_TICKET_250", "D_TICKET_250"),
                        ("D_DONATE_150", "D_DONATE_150"),
                    ],
                )
                conn.execute("INSERT INTO core_organizations (entity_id, org_name, pref_code) VALUES ('D_SENDER', '甲政治団体', '13')")
                conn.execute("INSERT INTO core_reports (report_uid, org_entity_id, fiscal_year) VALUES (1, 'D_SENDER', ?)", (fy,))
                conn.executemany(
                    "INSERT INTO core_expense_lines (line_uid, report_uid, form_no, category, purpose, payee_name, payee_entity_id, amount) VALUES (?, 1, 15, ?, ?, ?, ?, ?)",
                    [
                        ("1", "組織活動費", "会費", "乙政経セミナー事務局", "D_TICKET_200", 200000),
                        ("2", "組織活動費", "パーティー券購入", "丙政経セミナー事務局", "D_TICKET_250", 250000),
                        ("3", "寄附・交付金", "寄附金", "丁政経セミナー事務局", "D_DONATE_150", 150000),
                    ],
                )
                core_etl.build_inter_org_reconciliation(conn, fiscal_year=fy)
                return {
                    r[0]: r[1]
                    for r in conn.execute(
                        "SELECT receiver_unique_entity_id, triage_category FROM core_inter_org_reconciliation"
                    ).fetchall()
                }
            finally:
                conn.close()

        r7 = _run_for_fy("R7")
        self.assertEqual(r7["D_TICKET_200"], "account_asymmetry")
        self.assertEqual(r7["D_TICKET_250"], "counterparty_report_missing")
        self.assertEqual(r7["D_DONATE_150"], "counterparty_report_missing")

        r8 = _run_for_fy("R8")
        self.assertEqual(r8["D_TICKET_200"], "counterparty_report_missing")

    def test_apply_drop227_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT, status TEXT DEFAULT 'active');
                CREATE TABLE entity_clusters (entity_id TEXT, unique_entity_id TEXT);
                CREATE TABLE core_organizations (entity_id TEXT PRIMARY KEY, org_name TEXT, pref_code TEXT);
                CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, cleaned_name TEXT, name_entity_key TEXT, amount INTEGER, entity_id TEXT);
                CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, cleaned_name TEXT, name_entity_key TEXT, address_raw TEXT, amount INTEGER, donor_type TEXT, entity_id TEXT);
                CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, row_kind TEXT DEFAULT 'detail', cleaned_name TEXT, name_entity_key TEXT, amount INTEGER, entity_id TEXT);

                INSERT INTO entities VALUES ('D000000023624', 'political_org', '真政会(石田 真敏)', 'active');
                INSERT INTO entities VALUES ('D000000002540', 'political_org', '真政会', 'active');
                INSERT INTO entities VALUES ('D000000040084', 'political_org', '日本民主青年同盟北海道委員会', 'active');
                INSERT INTO entities VALUES ('D000000044680', 'political_org', '日本共産党福島県議団', 'active');
                INSERT INTO entities VALUES ('D000000099999', 'political_org', '熊田司選挙事務所!', 'active');
                INSERT INTO entities VALUES ('D000000005172', 'political_org', '日本共産党宮城県委員会', 'active');
                INSERT INTO entities VALUES ('D000000008593', 'political_org', '自由民主党東京都第十四選挙区支部', 'active');
                INSERT INTO entities VALUES ('D000000026059', 'political_org', '石田真敏後援会', 'active');
                INSERT INTO entities VALUES ('D000000023677', 'political_org', '自由民主党和歌山県衆議院比例区第一支部', 'active');
                INSERT INTO entities VALUES ('D000000002544', 'political_org', '自由民主党和歌山県支部連合会', 'active');
                INSERT INTO entities VALUES ('D000000013357', 'political_org', '石田真敏後援会old', 'active');

                INSERT INTO core_organizations VALUES ('D000000023624', '真政会(石田 真敏)', '00');
                INSERT INTO core_organizations VALUES ('D000000005172', '日本共産党宮城県委員会', '04');

                INSERT INTO form_07_donations VALUES (1, 1454, '真政会', '真政会', '東京都千代田区永田町2-1-2衆議院第二議員会館313号室', 1000000, '政治団体', 'D000000002540');
                INSERT INTO form_15_political_expenses VALUES (438049, 11637, 12, 'detail', '工藤彰三政経セミナー', 'k', 19850000, NULL);
                INSERT INTO form_15_political_expenses VALUES (337847, 9395, 29, 'detail', '自由民主党東京都第十四選挙区支部', 'k', 73, 'D000000008593');
                INSERT INTO form_15_political_expenses VALUES (371467, 9617, 22, 'detail', 'R7/3/31 石田真敏後援会', 'k', 1000, 'D000000013357');
                INSERT INTO form_15_political_expenses VALUES (371468, 9617, 22, 'detail', 'R7/3/7', 'k', 111, NULL);
                INSERT INTO form_15_political_expenses VALUES (2, 100, 1, 'detail', '日本民主青年同盟北海道委員会', 'k', 2024000, 'D000000040084');
                INSERT INTO form_15_political_expenses VALUES (3, 100, 1, 'detail', '日本共産党福島県議団', 'k', 2102833, 'D000000044680');
                INSERT INTO form_15_political_expenses VALUES (4, 100, 1, 'detail', '熊田司選挙事務所!', 'k', 100000, 'D000000099999');
                INSERT INTO form_15_political_expenses VALUES (580000, 99999, 1, 'detail', 'anchor', 'a', 0, NULL);
                INSERT INTO form_05_grant_income VALUES (66835, 4328, 4, '日本共同党 城県委員会', 'k', 824443, 'D000000002540');
                """
            )
            conn.commit()
            try:
                r1 = apply_drop227(conn, execute=True)
                self.assertEqual(r1["part_b_a3_links"], 1)
                self.assertEqual(r1["part_c_ocr_updates"], 2)
                self.assertEqual(r1["part_d_non_pol_or_c1_cleared"], 2)
                self.assertEqual(r1["part_d_election_office_stripped"], 1)
                self.assertEqual(r1["part_f_a3_ocr_fixes"], 16)
                self.assertEqual(r1["deleted_zero_ref_entities"], 5)
                self.assertEqual(r1["dangling_after"], {})
                self.assertEqual(conn.execute("SELECT amount FROM form_15_political_expenses WHERE id=438049").fetchone()[0], 50000)
                self.assertEqual(conn.execute("SELECT amount FROM form_15_political_expenses WHERE id=337847").fetchone()[0], 3000000)
                self.assertEqual(conn.execute("SELECT COUNT(*), SUM(amount) FROM form_15_political_expenses WHERE report_uid=9617 AND page_no=22").fetchone(), (15, 11160000))
                self.assertEqual(conn.execute("SELECT entity_id FROM form_07_donations WHERE id=1").fetchone()[0], "D000000023624")
                self.assertEqual(conn.execute("SELECT cleaned_name, entity_id FROM form_15_political_expenses WHERE id=4").fetchone(), ("熊田司選挙事務所", None))

                r2 = apply_drop227(conn, execute=True)
                for k in (
                    "part_b_a3_links", "part_c_ocr_updates", "part_d_non_pol_or_c1_cleared",
                    "part_d_election_office_stripped", "part_f_a3_ocr_fixes", "deleted_zero_ref_entities",
                ):
                    self.assertEqual(r2[k], 0, f"Run 2 not idempotent for {k}: {r2[k]}")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
