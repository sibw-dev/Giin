# -*- coding: utf-8 -*-
"""Unit tests for Drop 122 (Plan C Part 2) deterministic L2 parser & reconciler fixes."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.base_db import (
    init_base_db_schema,
    repair_form02_summary_identities,
    repair_income_detail_forms_from_raw,
    validate_income_breakdown_consistency,
)
from pipeline.forms import (
    parse_son13_expense_summary_structured,
    parse_son2_summary_structured,
    reconcile_son13_with_summary2,
)
from pipeline.forms.amount_cells import _extract_digits_from_cell


def _seed_report(conn: sqlite3.Connection, uid: int, pref: str = "00") -> None:
    now = "2026-12-21T00:00:00Z"
    conn.execute(
        "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) VALUES (?, 'R7', ?, 'national', ?, 'regular', 0, 1, ?, ?)",
        (uid, pref, f"G|{pref}|{uid:03d}", now, now),
    )
    conn.execute(
        "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) VALUES (?, ?, 1, 1, ?, ?, 5, ?)",
        (uid, uid, f"test_{uid}.pdf", f"hash_{uid}", now),
    )


def _seed_f2(conn: sqlite3.Connection, uid: int, **cols) -> None:
    base = {
        "report_uid": uid,
        "file_id": uid,
        "job_id": uid,
        "page_no": 2,
        "row_index": 0,
        "extracted_at": "2026-12-21T00:00:00Z",
        "layout_variant": "national",
    }
    base.update(cols)
    names = ", ".join(base.keys())
    qs = ", ".join("?" for _ in base)
    conn.execute(f"INSERT INTO form_02_summary ({names}) VALUES ({qs})", list(base.values()))


def _seed_f13(conn: sqlite3.Connection, uid: int, **cols) -> None:
    base = {
        "report_uid": uid,
        "file_id": uid,
        "job_id": uid + 100000,
        "page_no": 3,
        "row_index": 0,
        "extracted_at": "2026-12-21T00:00:00Z",
    }
    base.update(cols)
    names = ", ".join(base.keys())
    qs = ", ".join("?" for _ in base)
    conn.execute(f"INSERT INTO form_13_expense_summary ({names}) VALUES ({qs})", list(base.values()))


def _lines_to_grid(text: str):
    return [[(p.strip(), 0.9) for p in ln.split(" | ") if p.strip()] for ln in text.splitlines() if ln.strip()]


class TestDrop122L2Repairs(unittest.TestCase):
    def test_f13_uid10193_cell_split_labels_and_garbled_subtotal(self) -> None:
        raw = "\n".join([
            "1 | 経 | 常 | 経 | 費 | 円",
            "(1) | 人 | 件 | 費 | 5,580,239",
            "(2) | 光 | 熱 | 水 | 費 | 282,635",
            "(3) | 備 | 品 | 消 | 耗 | 品 | 費 | 701,849",
            "(4) | 事 | 務 | 所 | 費 | 2,976,959",
            "/よ ヽ | 計 | 9,541,682 | 記入もれ注意",
            "2 | 政 | 治 | 活 | 動 | 費",
            "(1) | 組 | 繊 | 活 | 動 | 費 | 731,333",
            "(2)選 | 挙 | 関 | 係 | 費 | 40,230",
            "(3)機 | 関紙誌 の発 行 そ の他 の事 業費 | 0 | 記入もれ注意 ア十イ+ウ十二",
            "(4)調 | 査 | 研 | 究 | 費 | 0",
            "(5) | 寄 | 附 | 交 | 付 | 金 | 14,238",
            "(6)そ | の | 他 | の | 経 | 費 | 2,550,000",
            "′よヽ | 計 | 3,335,801 | 記入もれ注意",
            "ハ | 計 | 12,877,483 | (注 )当該政治団体の本部又は支部に対して供与した交付金に",
        ])
        s13 = parse_son13_expense_summary_structured(_lines_to_grid(raw), fallback_text=raw)
        self.assertEqual(s13["ordinary_expense_total"], 9541682)
        self.assertEqual(s13["political_expense_total"], 3335801)
        self.assertEqual(s13["expense_grand_total"], 12877483)

    def test_f13_uid10222_dot_grouped_thousands_and_garbled_totals(self) -> None:
        raw = "\n".join([
            "l経 | 常 | 経 | 費",
            "(1)人 | 件 | 費 | 7,181,688 | 0",
            "(2)光 | 熱 | 水 | 費 | 100,333 | 0",
            "(3)備 | 品 | 。 | 消 | 耗 | 品 | 費 | 558,359 | 0",
            "(4)事 | 務 | 所 | 費 | 1,719,126 | 0",
            "/Jヽ | 計 | 9,559.506 | 0",
            "2政 | 治 | 活 | 動 | 費",
            "(1)組 | 織 | 活 | 動 | 費 | 1,981,717 | 0",
            "(2)選 | 挙 | 関 | 係 | 費 | 3,3939890 | 0",
            "(3)機関紙誌の発行その他の事業費 | 1,547,474 | 0",
            "(4)調 | 査 | 研 | 究 | 費 | 32,790 | 0",
            "(5)寄 | 附 | 交 | 付 | 金 | 1,535,155 | 0",
            "(6)そ | の | 他 | の | 経 | 費 | 0 | 0",
            "ア lヽ | 計 | 8,491,026 | 0",
            "△ 口 | 計 | 18.050.532",
        ])
        s13 = parse_son13_expense_summary_structured(_lines_to_grid(raw), fallback_text=raw)
        self.assertEqual(s13["ordinary_expense_total"], 9559506)
        self.assertEqual(s13["political_expense_total"], 8491026)
        self.assertEqual(s13["expense_grand_total"], 18050532)

    def test_f13_uid10368_garbled_labels_and_totals(self) -> None:
        raw = "\n".join([
            "(1) | 人 | 件 | 費 | 5,134,190",
            "(2) | 光 | 熱 | 水 | 費 | 101,084",
            "(3) | 備 | 晶 | 消 | 耗 | 品 | 費 | 323,131",
            "(4) | 事 | 務 | 所 | 費 | 2,213,508",
            "′ Jヽ | 計 | 7,771,913 | 記入もれ注意",
            "2政 | 治 | 活 | 動 | 費",
            "(1)組 | 織 | 活 | 動 | 費 | 2,437,755",
            "(2)選 | 挙 | 関 | 係 | 費",
            "(3) | 機 関紙誌 の発 行 そ の他 の事 業費 | 260,890 | 記入もれ注意 ア+イ +ウ+エ",
            "(6)そ | の | 他 | の | 経 | 費 | 480,000",
            "′ lヽ | 計 | 3,178,645 | 記入もれ注意",
            "△ | 計 | 10,950,558 | (注 )当該政治団体の本部又は支部に対して供与した交付金に",
        ])
        s13 = parse_son13_expense_summary_structured(_lines_to_grid(raw), fallback_text=raw)
        self.assertEqual(s13["ordinary_expense_total"], 7771913)
        self.assertEqual(s13["political_expense_total"], 3178645)
        self.assertEqual(s13["expense_grand_total"], 10950558)

    def test_reconcile_son13_noise_zeroing(self) -> None:
        out = {
            "ordinary_expense_total": 71,
            "political_expense_total": 1334470,
            "expense_grand_total": 1334470,
            "exp_personnel": None,
            "exp_utility": 0,
            "exp_supplies": None,
            "exp_office": None,
            "exp_org_activity": 1334470,
            "exp_election": None,
            "exp_business_total": None,
            "exp_research": None,
            "exp_grants": None,
            "exp_other": None,
        }
        reconcile_son13_with_summary2(out, 1334470, {})
        self.assertEqual(out["ordinary_expense_total"], 0)
        self.assertEqual(out["political_expense_total"], 1334470)

        # Negative: do not zero if an ordinary sub-item is positive
        out_pos = dict(out)
        out_pos.pop("_prim", None)
        out_pos["ordinary_expense_total"] = 71
        out_pos["exp_supplies"] = 71
        reconcile_son13_with_summary2(out_pos, 1334470, {})
        self.assertEqual(out_pos["ordinary_expense_total"], 71)

    def test_pattern_m_income_from_carryover_and_breakdown(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1645)
        # M1: prev + inc_sum - exp == nxt (and prev + cur_inc - exp != nxt), with missing total_income so Pattern M1 specifically fires
        _seed_f2(
            conn, 1645,
            total_income=None, carry_over_prev=3681, income_current_year=11459570,
            total_expense=11463043, carry_over_next=212, dues_amount=0,
            donation_individual=11459574, donation_corp=0, donation_political_org=0,
            donation_anonymous=0, business_income_total=0, loan_income_total=0,
            grant_income_total=0, other_income_total=0,
        )
        acts = repair_form02_summary_identities(conn, 1645)
        row = conn.execute("SELECT income_current_year, total_income FROM form_02_summary WHERE report_uid=1645").fetchone()
        self.assertEqual(row["income_current_year"], 11459574)
        self.assertEqual(row["total_income"], 11463255)
        self.assertTrue(any(a["reason"] == "drop122_carryover_or_total_income_proves_inc_sum" for a in acts))

        # Negative: when carryover does NOT match inc_sum either, do not change
        _seed_report(conn, 9991)
        _seed_f2(
            conn, 9991,
            total_income=1000000, carry_over_prev=100000, income_current_year=900000,
            total_expense=500000, carry_over_next=500000, dues_amount=888888,
        )
        repair_form02_summary_identities(conn, 9991)
        row_neg = conn.execute("SELECT income_current_year FROM form_02_summary WHERE report_uid=9991").fetchone()
        self.assertEqual(row_neg["income_current_year"], 900000)
        conn.close()

    def test_pattern_n_expense_from_carryover_and_f13(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1344)
        _seed_f2(
            conn, 1344,
            total_income=31507000, carry_over_prev=0, income_current_year=31507000,
            total_expense=8673670, carry_over_next=22833833,
        )
        _seed_f13(
            conn, 1344,
            ordinary_expense_total=5000000, political_expense_total=3673167, expense_grand_total=8673167,
        )
        acts = repair_form02_summary_identities(conn, 1344)
        row = conn.execute("SELECT total_expense FROM form_02_summary WHERE report_uid=1344").fetchone()
        self.assertEqual(row["total_expense"], 8673167)
        self.assertTrue(any(a["reason"] == "drop122_carryover_or_total_income_proves_f13_exp_sum" for a in acts))
        conn.close()

    def test_pattern_o_uid4209_column_specific_raw_candidate(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 4209)
        raw = "\n".join([
            "収入総額 | 2 1 | 7 9 1 | 6 0 6",
            "(前年からの繰越額) | 0",
            "(本年の収入額) | 2 1 | 7 9 1 | 6 0 6",
            "支出総額 | 2 1 | 7 9 1 | 6 0 6",
            "翌年への繰越額 | 0",
            "1) 個人の負担する党費又は会費",
            "金額 | 0",
            "(ア)個人からの寄附 | 0",
            "(イ) 法人その他の団体からの寄附 | 0",
            "(ウ)政治団体からの寄附 | 1 1 | 7 9 1 | 6 0 | 6",
            "小計(イ)+(ウ) | 1 1 | 7 9 1 | 6 0 | 6",
            "政党匿名寄附 | 0",
            "合計(ア+イ) | 1 1 | 7 9 1 | 6 0 | 6",
        ])
        _seed_f2(
            conn, 4209,
            total_income=21791606, carry_over_prev=0, income_current_year=21791606,
            total_expense=21791606, carry_over_next=0, dues_amount=0,
            donation_individual=0, donation_corp=0, donation_political_org=791606,
            donation_anonymous=0, donation_subtotal=791606, donation_total=791606,
            grant_income_total=10000000, raw_text=raw,
        )
        validate_income_breakdown_consistency(conn, 4209)
        row = conn.execute(
            "SELECT donation_political_org, donation_subtotal, donation_total FROM form_02_summary WHERE report_uid=4209"
        ).fetchone()
        self.assertEqual(row["donation_political_org"], 11791606)
        self.assertEqual(row["donation_subtotal"], 11791606)
        self.assertEqual(row["donation_total"], 11791606)

        # Negative: candidate present only on a DIFFERENT row (grant/other) must NOT modify dues_amount
        _seed_report(conn, 9992)
        raw_cross = "\n".join([
            "収入総額 | 2,000,000",
            "(前年からの繰越額) | 0",
            "(本年の収入額) | 2,000,000",
            "支出総額 | 1,000,000",
            "翌年への繰越額 | 1,000,000",
            "個人の負担する党費又は会費 | 500,000",
            "その他の収入 | 1,500,000",
        ])
        _seed_f2(
            conn, 9992,
            total_income=2000000, carry_over_prev=0, income_current_year=2000000,
            total_expense=1000000, carry_over_next=1000000, dues_amount=500000,
            other_income_total=0, raw_text=raw_cross,
        )
        validate_income_breakdown_consistency(conn, 9992)
        row_c = conn.execute("SELECT dues_amount FROM form_02_summary WHERE report_uid=9992").fetchone()
        self.assertEqual(row_c["dues_amount"], 500000)
        conn.close()

    def test_pattern_p_small_noise_breakdown_zeroed_only_without_detail(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1319)
        _seed_f2(
            conn, 1319,
            total_income=16500000, carry_over_prev=0, income_current_year=16500000,
            total_expense=16500000, carry_over_next=0, dues_amount=1111,
            dues_member_count=None, donation_individual=16500000,
        )
        validate_income_breakdown_consistency(conn, 1319)
        row = conn.execute("SELECT dues_amount FROM form_02_summary WHERE report_uid=1319").fetchone()
        self.assertEqual(row["dues_amount"], 0)

        # Negative: dues_member_count > 0 prevents zeroing
        _seed_report(conn, 9993)
        _seed_f2(
            conn, 9993,
            total_income=16500000, carry_over_prev=0, income_current_year=16500000,
            total_expense=16500000, carry_over_next=0, dues_amount=1111,
            dues_member_count=5, donation_individual=16500000,
        )
        validate_income_breakdown_consistency(conn, 9993)
        row_n = conn.execute("SELECT dues_amount FROM form_02_summary WHERE report_uid=9993").fetchone()
        self.assertEqual(row_n["dues_amount"], 1111)
        conn.close()

    def test_pattern_b2_zero_expense_when_total_income_equals_next(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 2100)
        _seed_f2(
            conn, 2100,
            total_income=500000, carry_over_prev=200000, income_current_year=300000,
            total_expense=40, carry_over_next=500000,
        )
        acts = repair_form02_summary_identities(conn, 2100)
        row = conn.execute("SELECT total_expense FROM form_02_summary WHERE report_uid=2100").fetchone()
        self.assertEqual(row["total_expense"], 0)
        self.assertTrue(any(a["reason"] == "drop126_zero_expense_total_income_equals_next_no_expense_rows" for a in acts))

        # Negative: do not zero if form_13 has positive expense_grand_total
        _seed_report(conn, 2101)
        _seed_f2(
            conn, 2101,
            total_income=500000, carry_over_prev=200000, income_current_year=300000,
            total_expense=40, carry_over_next=500000,
        )
        _seed_f13(conn, 2101, expense_grand_total=40)
        repair_form02_summary_identities(conn, 2101)
        row_neg = conn.execute("SELECT total_expense FROM form_02_summary WHERE report_uid=2101").fetchone()
        self.assertEqual(row_neg["total_expense"], 40)
        conn.close()

    def test_step2_amount_cells_and_form05_fixes(self) -> None:
        self.assertEqual(_extract_digits_from_cell("2,000,00,00"), "2000000")
        self.assertEqual(_extract_digits_from_cell("(1) 9", strip_units=True), "9")

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 595)
        _seed_f2(conn, 595, income_current_year=18462439)
        now = "2026-12-22T00:00:00Z"
        conn.execute(
            "INSERT INTO form_05_grant_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, grantor_name_raw, amount, raw_text) "
            "VALUES (595, 595, 595, 3, 4, ?, 'detail', '自由民主党本部', 10000000, '5 | 自由民主党本部 | 1,000,0000 | R7/12/10 | 東京都千代田区永田町1-11-23')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_05_grant_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, grantor_name_raw, amount, raw_text) "
            "VALUES (595, 595, 595, 3, 5, ?, 'detail', '', NULL, '6 | 自由民主党本部 | 2,000,000 | R7/12/24 | 東京都千代田区永田町1-11-23')",
            (now,),
        )
        repaired = repair_income_detail_forms_from_raw(conn, 595)
        self.assertGreaterEqual(repaired, 2)
        rows = conn.execute(
            "SELECT row_index, amount FROM form_05_grant_income WHERE report_uid=595 ORDER BY row_index"
        ).fetchall()
        self.assertEqual(rows[0]["amount"], 1000000)
        self.assertEqual(rows[1]["amount"], 2000000)
        conn.close()


if __name__ == "__main__":
    unittest.main()
