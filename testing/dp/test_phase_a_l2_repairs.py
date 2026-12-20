# -*- coding: utf-8 -*-
"""Unit tests for Phase A (CR-BA-04) deterministic L2 parser & reconciliation fixes."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.base_db import (
    init_base_db_schema,
    repair_form02_summary_identities,
    repair_income_detail_forms_from_raw,
    rescue_misrouted_form13_from_income_tables,
)
from pipeline.forms import (
    _extract_digits_from_cell,
    extract_row_amount_candidates,
    join_split_amount_cells,
    parse_form_detail_grid,
    parse_son13_expense_summary_structured,
    parse_son2_summary_structured,
    reconcile_son13_with_summary2,
)


def _seed_report(conn: sqlite3.Connection, uid: int, pref: str = "42") -> None:
    now = "2026-12-20T00:00:00Z"
    conn.execute(
        "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) VALUES (?, 'R7', ?, 'prefecture', ?, 'regular', 0, 1, ?, ?)",
        (uid, pref, f"G|{pref}|{uid:03d}", now, now),
    )
    conn.execute(
        "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) VALUES (?, ?, 1, 1, ?, ?, 5, ?)",
        (uid, uid, f"test_{uid}.pdf", f"hash_{uid}", now),
    )


def _lines_to_grid(text: str):
    return [[(p.strip(), 0.9) for p in ln.split(" | ") if p.strip()] for ln in text.splitlines() if ln.strip()]


class TestPhaseAL2Repairs(unittest.TestCase):
    def test_unit_header_ocr_variants_preserve_millions_digit(self) -> None:
        self.assertEqual(_extract_digits_from_cell("自力 2"), "2")
        self.assertEqual(_extract_digits_from_cell("白力 6"), "6")
        self.assertEqual(_extract_digits_from_cell("Bor 2"), "2")
        self.assertEqual(_extract_digits_from_cell("白万 3"), "3")
        self.assertEqual(join_split_amount_cells(["十二", "自力 2", "8 7 8", "0 0 5"], allow_zero=True), 2878005)
        self.assertEqual(join_split_amount_cells(["自力 3", "千 3 7 2", "円 6 6 9"], allow_zero=True), 3372669)
        self.assertEqual(join_split_amount_cells(["白力 6", "5 0 0", "0 0 0"], allow_zero=True), 6500000)

    def test_uid6238_form13_subtotal_prefers_split_digits_over_trailing_remark(self) -> None:
        cells = ["4", "5", "9", "7", "7", "6", "2", "9", "33,189,504"]
        self.assertEqual(join_split_amount_cells(cells, allow_zero=True), 45977629)
        cands = extract_row_amount_candidates(cells, allow_zero=True)
        self.assertEqual(cands[0], 45977629)
        self.assertIn(33189504, cands)

    def test_uid90_three_digit_box_missing_zero_padding(self) -> None:
        self.assertEqual(join_split_amount_cells(["20", "000", "0 0"], allow_zero=False), 20000000)
        self.assertEqual(join_split_amount_cells(["5", "000", "000"], allow_zero=False), 5000000)

    def test_uid900_garbled_donation_labels_and_2of3_solver(self) -> None:
        raw = "\n".join([
            "収入総額 | 35,000,000",
            "(前年からの繰越額) | 1,055,085",
            "(本年の収入額) | 33,944,915",
            "支出総額 | 10,000,000",
            "翌年への繰越額 | 25,000,000",
            "(1) 個人の負担する党費または会費",
            "金額 | 十二 | 自力 2 | 8 7 8 | 0 0 5",
            "2) 寄 附",
            "ア 寄附(イを除く。)の区分 | 金 | 額 | 備 | 考",
            "(ア) 人 か 寄 附 | 十七 | 百万 1 6 | 千 1 8 4 | 円 2 8 4",
            "(う 時 ) | 0",
            "(イ) 法人その他の主体からの寄附 | 0",
            "(ウ) 政治団仁からの寄附 | 0",
            "小 計 ((ア) + (ウ)) | 1 6 | 1 8 4 | 2 8 4",
            "合 (ア イ) | 1 6 | 1 8 4 | 2 8 4",
        ])
        s2 = parse_son2_summary_structured(_lines_to_grid(raw), fallback_text=raw)
        self.assertEqual(s2["dues_amount"], 2878005)
        self.assertEqual(s2["donation_corp"], 0)
        self.assertEqual(s2["donation_political_org"], 0)
        self.assertEqual(s2["donation_individual"], 16184284)
        self.assertEqual(s2["donation_total"], 16184284)

    def test_uid2817_osaka_dues_header_and_form06_row_code(self) -> None:
        raw = "\n".join([
            "収 入 総 額 | 0 | 1 | 0 | 0 | 126, 054, 3333 | 、",
            "(前年からの繰越額) | 0 | 2 | 0 | 0 | 114, 053, 866",
            "(本年の収入額) | 0 | 3 | 0 | 0 | 12,000, 467",
            "支 出 総 額 | 0 | 4 | 0 | 0 | 8,176,971",
            "翌 年 額 | 0 | 5 | 0 | 0 | 117, 877, 362",
            "(1) 個人の負担する党費又は会費 | 1",
            "金 額 | 0 | 6 | 0 | 0 | 9,905, 613",
            "員 数 | 0 | 7 | 0 | 0 | 999",
            "ア 寄附 (イを除く。) の区分 | 金額 | 備 考",
            "(ア)個人からの寄附 | 0 | 8 | 0 | 0 | 0",
            "(イ) 法人その他の団体からの寄附 | 1 | 0 | 0 | 0 | 0",
            "(ウ) 政治団体からの寄附 | 1 | 1 | 0 | 0 | 2,077,000",
            "小 計(ア) + (ウ) | 1 | 2 | 0 | 0 | 2,077,0000",
            "合 (ア+イ) | 1 | 5 | 0 | 0 | 2,077,0000",
        ])
        s2 = parse_son2_summary_structured(_lines_to_grid(raw), fallback_text=raw)
        self.assertEqual(s2["dues_amount"], 9905613)
        self.assertEqual(s2["dues_member_count"], 999)

        rows6, _ = parse_form_detail_grid(6, [[("8", 0.9), ("1", 0.9), ("0", 0.9), ("0", 0.9), ("1件10万円未満のもの", 0.9), ("17,854", 0.9)]])
        self.assertEqual(len(rows6), 1)
        self.assertEqual(rows6[0]["row_kind"], "other_aggregate")
        self.assertEqual(rows6[0]["amount_candidates"], [17854])

    def test_uid13633_member_count_does_not_override_dues_and_rescue_form13(self) -> None:
        raw2 = "\n".join([
            "収 | 入 | 総 | 額 | 15,514,054 | 円",
            "(前年からの繰越額 ) | 12,977,745 | 円",
            "(本 年 の 収 入 額 ) | 2,536,309 | 円",
            "支 | 出 | 総 | 額 | 2,467,877 | 円",
            "翌 年 へ の 繰 越 額 | 13,046,177 | 円",
            "(1)個人の負担する党費又は会費",
            "金 | 額 | 2,519,679 | 円",
            "員 | 数 (党費又は会費を納入した人の数 ) | 238",
        ])
        s2 = parse_son2_summary_structured(_lines_to_grid(raw2), fallback_text=raw2)
        self.assertEqual(s2["dues_amount"], 2519679)

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1, "42")
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, dues_amount, other_income_total, income_current_year, total_expense) VALUES (1, 1, 1, 2, 0, '2026-12-20T00:00:00Z', 2519679, 4104194, 2536309, 2467877)"
        )
        conn.execute(
            "INSERT INTO form_06_other_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, summary_text, amount, raw_text) VALUES (1, 1, 2, 3, 0, '2026-12-20T00:00:00Z', 'other_aggregate', 'その他の収入', 16630, '1件10万円未満のもの | 16,630 | 円')"
        )
        misrouted_rows = [
            "(2)謎 | 挙 | 関 | 係 | 費 | 350,318ィ | 円",
            "(3)機 関紙誌の発行その他の事業費 | 40,700 | 円",
            "(5)寄 | 附 | 交 | 付 | 金 | 1,228,669 | 円",
            "ノ Jヽ | 計 | 2,467,877 | 円",
        ]
        for idx, rt in enumerate(misrouted_rows):
            conn.execute(
                "INSERT INTO form_06_other_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, amount, raw_text) VALUES (1, 1, 3, 4, ?, '2026-12-20T00:00:00Z', 'detail', 100, ?)",
                (idx, rt),
            )
        rescued = rescue_misrouted_form13_from_income_tables(conn, 1)
        self.assertEqual(rescued, 1)
        rem_p4 = conn.execute("SELECT COUNT(*) FROM form_06_other_income WHERE report_uid=1 AND page_no=4").fetchone()[0]
        self.assertEqual(rem_p4, 0)
        f13 = conn.execute("SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid=1").fetchone()
        self.assertIsNotNone(f13)
        self.assertEqual(f13["expense_grand_total"], 2467877)
        conn.close()

    def test_uid1602_underextracted_detail_row_reparsed(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1, "00")
        conn.execute("INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, income_current_year) VALUES (1, 1, 1, 2, 0, '2026-12-20T00:00:00Z', 28308345)")
        conn.execute(
            "INSERT INTO form_03_business_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, business_type, amount, raw_text) VALUES (1, 1, 2, 3, 0, '2026-12-20T00:00:00Z', 'detail', 'しんどう義孝東京フォーラム', 820000, '1 | しんどう義孝東京フォーラム | 18, 820,0000 | 2026/6/2東京都港区')"
        )
        repaired = repair_income_detail_forms_from_raw(conn, 1)
        self.assertGreaterEqual(repaired, 1)
        amt = conn.execute("SELECT amount FROM form_03_business_income WHERE report_uid=1").fetchone()[0]
        self.assertEqual(amt, 18820000)
        conn.close()

    def test_pattern_l1_and_l2_identity_solvers(self) -> None:
        # L1: Bucket A5 (total_income - carry_over_prev == inc_bd)
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 1, "01")
        conn.execute(
            """
            INSERT INTO form_02_summary (
                report_uid, file_id, job_id, page_no, row_index, extracted_at,
                total_income, carry_over_prev, income_current_year,
                total_expense, carry_over_next, dues_amount, donation_total
            ) VALUES (1, 1, 1, 2, 0, '2026-12-20T00:00:00Z', 1500000, 500000, 100000, 200000, 1300000, 1000000, 0)
            """
        )
        acts1 = repair_form02_summary_identities(conn, 1)
        self.assertTrue(any(a["column_name"] == "income_current_year" and a["new_value"] == 1000000 for a in acts1))
        ic = conn.execute("SELECT income_current_year FROM form_02_summary WHERE report_uid=1").fetchone()[0]
        self.assertEqual(ic, 1000000)

        # L2: form_13 10-subitem exact sum matches total_expense
        _seed_report(conn, 2, "01")
        conn.execute("INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, total_expense) VALUES (2, 2, 1, 2, 0, '2026-12-20T00:00:00Z', 123456)")
        conn.execute(
            """
            INSERT INTO form_13_expense_summary (
                report_uid, file_id, job_id, page_no, row_index, extracted_at,
                ordinary_expense_total, political_expense_total, expense_grand_total,
                exp_personnel, exp_office, exp_org_activity
            ) VALUES (2, 2, 2, 3, 0, '2026-12-20T00:00:00Z', 0, 0, 0, 20000, 3456, 100000)
            """
        )
        acts2 = repair_form02_summary_identities(conn, 2)
        self.assertTrue(any(a["table_name"] == "form_13_expense_summary" for a in acts2))
        f13 = conn.execute("SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid=2").fetchone()
        self.assertEqual((f13[0], f13[1], f13[2]), (23456, 100000, 123456))
        conn.close()

    def test_reconcile_son13_10_subitems(self) -> None:
        s13 = {
            "ordinary_expense_total": 0,
            "political_expense_total": 0,
            "expense_grand_total": 0,
            "exp_personnel": 100000,
            "exp_utility": None,
            "exp_supplies": 50000,
            "exp_office": None,
            "exp_org_activity": 200000,
            "exp_election": None,
            "exp_business_total": None,
            "exp_research": None,
            "exp_grants": None,
            "exp_other": None,
        }
        reconcile_son13_with_summary2(s13, 350000, {})
        self.assertEqual(s13["ordinary_expense_total"], 150000)
        self.assertEqual(s13["political_expense_total"], 200000)
        self.assertEqual(s13["expense_grand_total"], 350000)

    def test_reparse_respects_5col_override_and_no_score_regression(self) -> None:
        import scripts.oneoff.reparse_summary_from_raw as rp

        conn = sqlite3.connect(":memory:", isolation_level=None)
        conn.row_factory = sqlite3.Row
        init_base_db_schema(conn)
        _seed_report(conn, 9583, "00")
        raw2 = "\n".join([
            "収入総額 | 504,504,911",
            "前年からの繰越額 | 327,036,406",
            "本年の収入額 | 177,468,505",
            "支出総額 | 934,257",
            "翌年への繰越額 | 350,570,654",
        ])
        raw13 = "\n".join([
            "1経常経費 (1) 費 | 十億 | 百万 8 0 | 千 2 9 6 | 円 6 2 5",
            "(3) 備 品 費 | 8 | 5 1 2 | 6 9 7",
            "(4)事務所費 | 6 | 3 9 3 | 5 9 1",
            "小 計 | 9 5 | 2 0 2 | 9 1 3",
            "2 政 費 (1)組織活動費 | 2 5 | 2 6 9 | 1 3 6",
            "小 計算 | 5 8 | 7 3 1 | 3 4 4",
            "合計 | 1 5 3 | 9 3 4 | 2 5 7",
        ])
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, total_expense, raw_text) VALUES (9583, 9583, 1, 2, 0, '2026-12-20T00:00:00Z', 153934257, ?)",
            (raw2,),
        )
        conn.execute(
            "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, ordinary_expense_total, political_expense_total, expense_grand_total, raw_text) VALUES (9583, 9583, 2, 3, 0, '2026-12-20T00:00:00Z', 202913, 731344, 153934257, ?)",
            (raw13,),
        )
        ov_map = {
            ("R7", "uid:9583"): {
                "carry_over_prev": 327036406,
                "income_current_year": 177468505,
                "total_income": 504504911,
                "total_expense": 153934257,
                "carry_over_next": 350570654,
            }
        }
        conn.execute("BEGIN")
        upd = rp.reparse_report_summary(conn, 9583, overrides_map=ov_map)
        conn.execute("COMMIT")
        self.assertTrue(upd)
        f13 = conn.execute(
            "SELECT ordinary_expense_total, political_expense_total, expense_grand_total FROM form_13_expense_summary WHERE report_uid=9583"
        ).fetchone()
        self.assertEqual((f13[0], f13[1], f13[2]), (95202913, 58731344, 153934257))
        conn.close()


if __name__ == "__main__":
    unittest.main()
