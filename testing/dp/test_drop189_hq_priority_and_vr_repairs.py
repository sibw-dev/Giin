# -*- coding: utf-8 -*-
"""Unit tests for Drop 189: L0.5 vertical-rule / glued-date fixes, HQ priority matching, and (4b) pname cross-entity."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.core_etl import build_inter_org_reconciliation
from pipeline.core_schema import init_core_schema
from pipeline.forms.amount_cells import join_split_amount_cells
from pipeline.forms.amount_repairs import (
    apply_l05_raw_text_amount_repairs,
    repair_glued_date_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)


class Drop189AmountAndCellFixesTest(unittest.TestCase):
    def test_empty_million_header_strips_hakuhaku(self) -> None:
        self.assertEqual(join_split_amount_cells(["白白 1 0", "千 0 0 0", "円 0 0 0"]), 10_000_000)

    def test_glued_date_ignores_address_street_hyphens(self) -> None:
        amt, dstr = repair_glued_date_amount_from_raw_text(
            "支部交付金 | 2 5 0 | 0 0 0 | 7.8.4 | 自由民主党大阪支部 | 大阪市西淀川区姫島5-1-1",
            250000784,
            None,
        )
        self.assertEqual(amt, 250_000)
        self.assertEqual(dstr, "R7/8/4")

        amt2, dstr2 = repair_glued_date_amount_from_raw_text(
            "支部交付金 | 3 1 0 | 0 0 0 | 7.9.10 | 自由民主党熊本支部 | 熊本市中央区水前寺6-41-24",
            3100007910,
            None,
        )
        self.assertEqual(amt2, 310_000)
        self.assertEqual(dstr2, "R7/9/10")

    def test_three_cell_split_date_partial_concat(self) -> None:
        amt, dstr = repair_glued_date_amount_from_raw_text(
            '〃 | " 20 | 000 | 7 | 12 | 2 | 政経創造研究会 | 徳島県板野郡松茂町笹木野字八北開拓24 7-1',
            20000712,
            "R7/12/2",
        )
        self.assertEqual(amt, 20_000)
        self.assertIsNone(dstr)

        amt_full, dstr_full = repair_glued_date_amount_from_raw_text(
            "〃 | 20 | 000 | 7 | 12 | 2 | 政経創造研究会",
            200007122,
            None,
        )
        self.assertEqual(amt_full, 20_000)
        self.assertEqual(dstr_full, "R7/12/2")

    def test_vertical_rule_empty_upper_box_and_inside_box_rules(self) -> None:
        # (a) empty upper box(es) + 2-digit 千 box
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "16 | 会費 | 1 十億 | 百万 1 1 | 千 2 0 | 円 0 0 0 | R7/4/8 | 彩の国自由フォーラム",
                11_120_000,
            ),
            20_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "91 | 会食代 | 十億 | 15 | 2 8 | 円 0 0 0 | R7/11/20 | まぐろ奉行とかに代官",
                1_528_000,
            ),
            28_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "67 | 会費 | 1 1 | 2 0 | 0 0 0 | R7/6/30 | 21世紀政策研究会",
                1_120_000,
            ),
            20_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "1 | 会費 | 10 | 15 | + 2 0 | F 0 0 0 | R7/2/15 | 自由民主党長崎県参議院選挙区第三支部",
                1_015_000,
            ),
            20_000,
        )
        # (b) spaced '1 1 | 1 d 0 | 0 0 0' preserves full 3-digit 千 box (120,000 / 150,000 / 100,000)
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "72 | 会費 | 1 1 | 1 2 0 | 0 0 0 | R7/10/31 | 一般社団法人日本の未来研究所",
                11_120_000,
            ),
            120_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "24 | 会費 | 1 1 | 1 5 0 | 0 0 0 | R7/11/28 | 自由民主党栃木県国会議員秘書会",
                11_150_000,
            ),
            150_000,
        )
        # (c) inside-box vertical rule
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "3 | 会費 | 1 12 0 1 | 0 0 0 | R7/2/20 | 藤川政人政経懇話会",
                11_201_000,
            ),
            20_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "8 | 陣中見舞金 | 1 5 010 | 0 0 0 | R7/7/11 | -粒会",
                15_010_000,
            ),
            500_000,
        )
        # Negative guard: legitimate 3-digit 千 box amounts must NEVER be shrunk
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "1 | 年会費 | 1, 152, 000 | R7/8/7 | 自由民主党政令指定都市議会議員連盟",
                1_152_000,
            ),
            1_152_000,
        )
        self.assertEqual(
            apply_l05_raw_text_amount_repairs(
                15,
                "5 | 年会費 | 1 | 3 4 4 | 0 0 0 | R7/6/1 | テスト会",
                1_344_000,
                "R7/6/1",
            )[0],
            1_344_000,
        )


class Drop189ReconciliationRulesTest(unittest.TestCase):
    def test_pname_cross_entity_and_non_transfer_exclusions(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_core_schema(conn)
        now = "2026-12-26T00:00:00Z"
        entities = [
            ("D000000000001", "political_org", "自由民主党", "自由民主党", now, now),
            ("D000000000002", "political_org", "俊風会", "俊風会", now, now),
            ("D000000000003", "political_org", "あべ俊子政策研究会", "あべ俊子政策研究会", now, now),
            ("D000000000004", "political_org", "書籍購入テスト会", "書籍購入テスト会", now, now),
            ("M000000000018", "politician", "あべ 俊子", "あべ俊子", now, now),
        ]
        conn.executemany(
            "INSERT INTO entities(entity_id, entity_type, canonical_name, entity_key, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            entities,
        )
        conn.executemany(
            "INSERT INTO entity_clusters(entity_id, unique_entity_id, updated_at) VALUES (?,?,?)",
            [(e[0], e[0], now) for e in entities],
        )
        conn.executemany(
            "INSERT INTO core_organizations(entity_id, org_name, org_category, is_fund_management_org, is_diet_member_related_org, representative_name, pref_code) VALUES (?,?,?,?,?,?,?)",
            [
                ("D000000000001", "自由民主党", "政党", 0, 0, "", "00"),
                ("D000000000002", "俊風会", "国会議員関係政治団体", 1, 1, "あべ 俊子", "00"),
                ("D000000000003", "あべ俊子政策研究会", "国会議員関係政治団体", 0, 0, "", "00"),
                ("D000000000004", "書籍購入テスト会", "国会議員関係政治団体", 0, 1, "山田 太郎", "00"),
            ],
        )
        conn.execute(
            "INSERT INTO core_org_politician_links(org_entity_id, politician_entity_id, fiscal_year, is_primary, source_candidate_name) VALUES ('D000000000002', 'M000000000018', 'R7', 1, '阿部 俊子')"
        )
        conn.executemany(
            "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, pdf_url, parse_status) VALUES (?,?, 'R7', '令和7年', 'https://example.org/r.pdf', 'parsed')",
            [
                (1, "D000000000001"),
                (2, "D000000000002"),
                (4, "D000000000004"),
            ],
        )
        # 俊風会 -> 自由民主党 ¥525,000 (sender_only) vs あべ俊子政策研究会 -> 自由民主党 ¥525,000 (receiver_only, report_missing)
        conn.execute(
            "INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, purpose, payee_entity_id, recipient_org_entity_id, recipient_type, payee_name, amount, is_other_aggregate) VALUES ('e1', 2, 15, '政治活動費', '寄附・交付金', '寄附金', 'D000000000001', 'D000000000001', 'political_org', '自由民主党', 525000, 0)"
        )
        conn.execute(
            "INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, is_other_aggregate) VALUES ('i1', 1, 7, 'D000000000003', '政治団体', '寄附', 'あべ俊子政策研究会', 525000, 0)"
        )
        # Non-transfer expense exclusions: 書籍代 / パーティお土產代
        conn.executemany(
            "INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, purpose, payee_entity_id, recipient_org_entity_id, recipient_type, payee_name, amount, is_other_aggregate) VALUES (?,?,15,'政治活動費',?,?,'D000000000001','D000000000001','political_org','自由民主党',?,0)",
            [
                ("e2", 4, "機関紙誌の発行その他の事業費", "書籍代", 75360),
                ("e3", 4, "政治資金パーティー開催事業費", "パーティお土產代", 75000),
            ],
        )
        conn.commit()
        build_inter_org_reconciliation(conn, fiscal_year="R7")
        rows = {
            (r["sender_unique_entity_id"], r["receiver_unique_entity_id"]): dict(r)
            for r in conn.execute("SELECT * FROM core_inter_org_reconciliation").fetchall()
        }
        self.assertEqual(rows[("D000000000002", "D000000000001")]["triage_category"], "cross_entity_attribution")
        self.assertEqual(rows[("D000000000003", "D000000000001")]["triage_category"], "cross_entity_attribution")
        self.assertNotIn(("D000000000004", "D000000000001"), rows)
        conn.close()


if __name__ == "__main__":
    unittest.main()
