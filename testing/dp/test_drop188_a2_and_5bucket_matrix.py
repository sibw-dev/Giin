# -*- coding: utf-8 -*-
"""Unit tests for Drop 188: L0.5/L1 Shift-Left fixes and 5-bucket MECE inter-org reconciliation."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.cleansing.name import clean_name
from pipeline.core_etl import build_inter_org_reconciliation
from pipeline.core_schema import init_core_schema
from pipeline.exporters import populate_public_quality_priority_matrix
from pipeline.forms.amount_repairs import apply_l05_raw_text_amount_repairs, parse_compact_reiwa_date
from pipeline.forms.details import classify_detail_page_category


class Drop188AmountAndFormFixesTest(unittest.TestCase):
    def test_parse_compact_reiwa_date_with_fused_vertical_rule(self) -> None:
        self.assertEqual(parse_compact_reiwa_date("7 111 10"), "R7/11/10")
        self.assertEqual(parse_compact_reiwa_date("7 101 31"), "R7/10/31")
        self.assertEqual(parse_compact_reiwa_date("7 111 28"), "R7/11/28")
        self.assertEqual(parse_compact_reiwa_date("7 11 115"), "R7/11/15")
        self.assertEqual(parse_compact_reiwa_date("7 5 112"), "R7/5/12")

    def test_glued_date_amount_repair_for_u9691_spikes(self) -> None:
        amt, dstr = apply_l05_raw_text_amount_repairs(
            15,
            "支部交付金 | 5 2 0 | 6 6 0 | 7 111 10 | 自由民主党鳥取県支部連合 | 鳥取県鳥取市西町1丁目126番",
            520660711110,
            None,
        )
        self.assertEqual(amt, 520_660)
        self.assertEqual(dstr, "R7/11/10")

        amt2, dstr2 = apply_l05_raw_text_amount_repairs(
            16,
            "寄附交付金 | 1 | 2 0 3 | 0 0 0 | 7 111 28 | 自由民主党福岡県支部連合 | 福岡県福岡市",
            203000711128,
            None,
        )
        self.assertEqual(amt2, 203_000)
        self.assertEqual(dstr2, "R7/11/28")

        amt3, dstr3 = apply_l05_raw_text_amount_repairs(
            16,
            "寄附交付金 | 9 5 7 | 0 0 0 | 7 111 28 | 自由民主党大分県支部連合 | 大分県大分市",
            957000711128,
            None,
        )
        self.assertEqual(amt3, 957_000)
        self.assertEqual(dstr3, "R7/11/28")

    def test_classify_detail_page_category_ignores_parenthetical_kojin(self) -> None:
        hdr = "寄附者の区分 政治団体 （個人にあつては、職業、団体にあつては、代表者の氏名）"
        self.assertEqual(classify_detail_page_category(7, hdr), "政治団体")
        self.assertEqual(classify_detail_page_category(7, "政治国体"), "政治団体")

    def test_clean_name_ishin_e_prefix_misread(self) -> None:
        res = clean_name("E 本維新の会大阪府総支部")
        self.assertEqual(res.cleaned_text, "日本維新の会大阪府総支部")
        res2 = clean_name("Ｅ本維新の会大阪府総支部")
        self.assertEqual(res2.cleaned_text, "日本維新の会大阪府総支部")


class Drop188FiveBucketMeceReconciliationTest(unittest.TestCase):
    def _build_fixture(self, *, old_check_constraint: bool = False) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_core_schema(conn)
        if old_check_constraint:
            conn.execute("DROP TABLE core_inter_org_reconciliation")
            conn.execute(
                """
                CREATE TABLE core_inter_org_reconciliation (
                    fiscal_year TEXT NOT NULL,
                    sender_unique_entity_id TEXT NOT NULL,
                    receiver_unique_entity_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL DEFAULT '',
                    receiver_name TEXT NOT NULL DEFAULT '',
                    sender_report_uid INTEGER DEFAULT NULL,
                    receiver_report_uid INTEGER DEFAULT NULL,
                    sender_pdf_url TEXT DEFAULT NULL,
                    receiver_pdf_url TEXT DEFAULT NULL,
                    sender_parse_status TEXT DEFAULT NULL,
                    receiver_parse_status TEXT DEFAULT NULL,
                    sender_tx_count INTEGER NOT NULL DEFAULT 0,
                    sender_amount INTEGER NOT NULL DEFAULT 0,
                    receiver_tx_count INTEGER NOT NULL DEFAULT 0,
                    receiver_amount INTEGER NOT NULL DEFAULT 0,
                    diff_amount INTEGER NOT NULL DEFAULT 0,
                    match_status TEXT NOT NULL CHECK (match_status IN ('matched', 'amount_mismatch', 'sender_only', 'receiver_only')),
                    triage_category TEXT NOT NULL CHECK (triage_category IN (
                        'matched',
                        'below_50k_threshold',
                        'counterparty_report_missing',
                        'both_parsed_omission_or_ocr_suspect',
                        'both_parsed_amount_mismatch'
                    )),
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (fiscal_year, sender_unique_entity_id, receiver_unique_entity_id)
                )
                """
            )

        now = "2026-12-26T00:00:00Z"
        entities = [
            ("D000000000001", "political_org", "テスト政党本部", "てすと政党本部", now, now),
            ("D000000000002", "political_org", "テスト県連", "てすと県連", now, now),
            ("D000000000003", "political_org", "議員A資金管理会", "議員a資金管理会", now, now),
            ("D000000000004", "political_org", "議員B資金管理会", "議員b資金管理会", now, now),
            ("D000000000005", "political_org", "議員C政策研究会", "議員c政策研究会", now, now),
            ("D000000000006", "political_org", "議員C後援会", "議員c後援会", now, now),
            ("M000000000001", "politician", "田村太郎", "田村太郎", now, now),
            ("M000000000002", "politician", "西村次郎", "西村次郎", now, now),
            ("M000000000003", "politician", "阿部三郎", "阿部三郎", now, now),
            ("P000000000001", "individual", "一般個人", "一般個人", now, now),
        ]
        conn.executemany(
            "INSERT INTO entities(entity_id, entity_type, canonical_name, entity_key, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            entities,
        )
        for eid, *_ in entities:
            conn.execute(
                "INSERT INTO entity_clusters(entity_id, unique_entity_id, updated_at) VALUES (?,?,?)",
                (eid, eid, now),
            )

        orgs = [
            (1, "D000000000001", "テスト政党本部", "政党", 0, 0),
            (2, "D000000000002", "テスト県連", "政党の支部", 0, 0),
            (3, "D000000000003", "議員A資金管理会", "その他の政治団体", 1, 1),
            (4, "D000000000004", "議員B資金管理会", "その他の政治団体", 1, 1),
            (5, "D000000000005", "議員C政策研究会", "その他の政治団体", 1, 1),
            (6, "D000000000006", "議員C後援会", "その他の政治団体", 0, 1),
        ]
        for uid, eid, nm, cat, fm, dm in orgs:
            conn.execute(
                """
                INSERT INTO core_organizations(entity_id, org_name, org_category, is_fund_management_org, is_diet_member_related_org)
                VALUES (?,?,?,?,?)
                """,
                (eid, nm, cat, fm, dm),
            )
            conn.execute(
                """
                INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, pdf_url, parse_status)
                VALUES (?, ?, 'R7', '令和7年', 'https://example.org/r.pdf', 'parsed')
                """,
                (uid, eid),
            )

        conn.executemany(
            """
            INSERT INTO core_org_politician_links(org_entity_id, politician_entity_id, fiscal_year, source_candidate_name)
            VALUES (?,?, 'R7', ?)
            """,
            [
                ("D000000000003", "M000000000001", "田村太郎"),
                ("D000000000004", "M000000000002", "西村次郎"),
                ("D000000000005", "M000000000003", "阿部三郎"),
                ("D000000000006", "M000000000003", "阿部三郎"),
            ],
        )

        # Expenses to party HQ (report_uid=1):
        # 1) D2 -> D1: 月刊公明 200,000 (excluded non-transfer)
        # 2) D2 -> D1: 党費 5,500,000 (account_asymmetry)
        # 3) D3 -> D1: 寄附金 600,000 (exact match to 議員A太郎 individual donation 600,000 -> cross_entity_attribution)
        # 4) D4 -> D1: 寄附金 600,000 (diff vs 議員B次郎 individual donation 300,000 -> MUST stay omission_suspect)
        # 5) D5 -> D1: 寄附金 525,000 (exact match to sibling D6 receiver_only 525,000 -> both cross_entity_attribution)
        conn.executemany(
            """
            INSERT INTO core_expense_lines(
                line_uid, report_uid, form_no, expense_group, category, purpose, payee_name,
                recipient_type, recipient_org_entity_id, payee_entity_id, is_other_aggregate, amount
            ) VALUES (?, ?, 15, '政治活動費', ?, ?, 'テスト政党本部', 'political_org', 'D000000000001', 'D000000000001', 0, ?)
            """,
            [
                ("e_biz", 2, "組織活動費", "月刊公明", 200_000),
                ("e_dues", 2, "その他の経費", "党費(県連所属議員分)", 5_500_000),
                ("e_a", 3, "寄附・交付金", "寄附金", 600_000),
                ("e_b", 4, "寄附・交付金", "寄附金", 600_000),
                ("e_c", 5, "寄附・交付金", "寄附金", 525_000),
            ],
        )

        # Income at party HQ (report_uid=1):
        conn.executemany(
            """
            INSERT INTO core_income_lines(
                line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, is_other_aggregate
            ) VALUES (?, 1, 7, ?, ?, '寄附', ?, ?, 0)
            """,
            [
                ("i_a", "P000000000001", "個人", "田村太郎", 600_000),
                ("i_b", "P000000000001", "個人", "西村次郎", 300_000),
                ("i_c_sib", "D000000000006", "政治団体", "議員C後援会", 525_000),
                # Political org misclassified as donor_type='個人' -> MUST still be matched against D4? No let's use D2 -> D1 extra 123,456?
            ],
        )
        return conn

    def test_auto_migrates_old_check_constraint_and_classifies_5_buckets(self) -> None:
        conn = self._build_fixture(old_check_constraint=True)
        counts = build_inter_org_reconciliation(conn, fiscal_year="R7")
        self.assertEqual(counts["total_pairs"], 5)  # D2->D1, D3->D1, D4->D1, D5->D1, D6->D1
        self.assertEqual(counts["account_asymmetry"], 1)
        self.assertEqual(counts["cross_entity_attribution"], 3)  # D3->D1 + D5->D1 + D6->D1
        self.assertEqual(counts["both_parsed_omission_or_ocr_suspect"], 1)  # D4->D1 kept (600k != 300k)

        rows = {
            (r["sender_unique_entity_id"], r["receiver_unique_entity_id"]): r["triage_category"]
            for r in conn.execute("SELECT * FROM core_inter_org_reconciliation").fetchall()
        }
        self.assertEqual(rows[("D000000000002", "D000000000001")], "account_asymmetry")
        self.assertEqual(rows[("D000000000003", "D000000000001")], "cross_entity_attribution")
        self.assertEqual(rows[("D000000000004", "D000000000001")], "both_parsed_omission_or_ocr_suspect")
        self.assertEqual(rows[("D000000000005", "D000000000001")], "cross_entity_attribution")
        self.assertEqual(rows[("D000000000006", "D000000000001")], "cross_entity_attribution")

    def test_priority_matrix_double_mece_5_buckets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            core_path = Path(td) / "base.db"
            pub_path = Path(td) / "public.db"
            core = self._build_fixture(old_check_constraint=False)
            core.execute(
                """
                CREATE TABLE r7_org_catalog (
                    fiscal_year TEXT, pref_code TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                    status TEXT, report_uid INTEGER, official_org_name TEXT
                )
                """
            )
            core.execute(
                "INSERT INTO r7_org_catalog VALUES ('R7','00','政党',0,0,'digitized',1,'テスト政党本部')"
            )
            build_inter_org_reconciliation(core, fiscal_year="R7")
            core.commit()
            disk_core = sqlite3.connect(str(core_path))
            core.backup(disk_core)
            disk_core.close()
            core.close()

            pub = sqlite3.connect(str(pub_path))
            pub.executescript(
                """
                CREATE TABLE organizations (
                    unique_entity_id TEXT PRIMARY KEY, pref_code TEXT, org_category TEXT,
                    is_fund_management_org INTEGER, is_diet_member_related_org INTEGER
                );
                INSERT INTO organizations VALUES ('D000000000001','00','政党',0,0);
                CREATE TABLE reports (
                    report_uid INTEGER PRIMARY KEY, org_unique_entity_id TEXT, fiscal_year TEXT,
                    income_current_year INTEGER, total_expense INTEGER,
                    dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                    donation_political_org INTEGER, donation_anonymous INTEGER,
                    business_income_total INTEGER, loan_income_total INTEGER,
                    grant_income_total INTEGER, other_income_total INTEGER,
                    ordinary_expense_total INTEGER, political_expense_total INTEGER,
                    verified_status TEXT
                );
                INSERT INTO reports VALUES (1,'D000000000001','R7',100,100,100,0,0,0,0,0,0,0,0,100,0,'verified');
                """
            )
            populate_public_quality_priority_matrix(pub, str(core_path), fiscal_year="R7")
            row = pub.execute(
                """
                SELECT reconcil_total_pairs, reconcil_matched_pairs, reconcil_below_50k_pairs,
                       reconcil_account_asymmetry_pairs, reconcil_cross_entity_pairs, reconcil_actionable_pairs,
                       reconcil_amount_mismatch, reconcil_omission_suspect,
                       reconcil_undigitized, reconcil_counterparty_missing
                  FROM quality_priority_matrix WHERE fiscal_year='R7' AND priority_rank=1
                """
            ).fetchone()
            pub.close()

            self.assertEqual(row, (5, 0, 0, 1, 3, 1, 0, 1, 0, 0))
            self.assertEqual(row[1] + row[2] + row[3] + row[4] + row[5], row[0])
            self.assertEqual(row[6] + row[7] + row[8] + row[9], row[5])


if __name__ == "__main__":
    unittest.main()
