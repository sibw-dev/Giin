# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 184 shift-left layer refactoring (items ①〜⑥)."""

from __future__ import annotations

import inspect
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pipeline import core_etl, org_matching
from pipeline.base_db import metadata as base_meta, sync as base_sync
from pipeline.base_db.inserters import (
    _parse_compact_reiwa_date,
    extract_form13_exp_grants_from_raw_text,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_glued_date_amount_from_raw_text,
    repair_leading_1_spaced_digits_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)
from pipeline.cleansing import name as name_clean
from pipeline.db import commit_page_result, connect_db, init_schema, register_pdf_files
from pipeline.extractor import _build_structured_data
from pipeline.forms import amount_repairs
from pipeline.forms.details import parse_form_detail_grid
from pipeline.forms.summary import parse_son13_expense_summary_structured, parse_son2_summary_structured


class TestDrop184ShiftLeft(unittest.TestCase):
    def test_01_amount_repairs_ssot_and_l05_details(self) -> None:
        # Backward-compat re-exports point to the exact same functions in pipeline.forms.amount_repairs
        self.assertIs(_parse_compact_reiwa_date, amount_repairs.parse_compact_reiwa_date)
        self.assertIs(
            repair_vertical_rule_amount_from_raw_text,
            amount_repairs.repair_vertical_rule_amount_from_raw_text,
        )
        self.assertIs(
            extract_form13_exp_grants_from_raw_text,
            amount_repairs.extract_form13_exp_grants_from_raw_text,
        )
        self.assertIs(
            repair_comma_extra_zero_amount_from_raw_text,
            amount_repairs.repair_comma_extra_zero_amount_from_raw_text,
        )
        self.assertIs(
            repair_unit_100_prefix_amount_from_raw_text,
            amount_repairs.repair_unit_100_prefix_amount_from_raw_text,
        )
        self.assertIs(
            repair_glued_date_amount_from_raw_text,
            amount_repairs.repair_glued_date_amount_from_raw_text,
        )
        self.assertIs(
            repair_leading_1_spaced_digits_from_raw_text,
            amount_repairs.repair_leading_1_spaced_digits_from_raw_text,
        )

        # Direct L0.5 repair on detail rows + page_total inside parse_form_detail_grid
        grid_vr = [
            [
                ("寄付金", 0.99),
                ("1 1 1", 0.95),
                ("5 0", 0.95),
                ("0 0 0", 0.95),
                ("R7/4/25", 0.99),
                ("テスト政党支部", 0.99),
                ("東京都千代田区1-1", 0.99),
                ("", 1.0),
            ],
            [
                ("この頁の小計", 0.99),
                ("14,037,0000", 0.95),
                ("", 1.0),
                ("", 1.0),
                ("", 1.0),
                ("", 1.0),
                ("", 1.0),
                ("", 1.0),
            ],
        ]
        rows_vr, page_tot_vr = parse_form_detail_grid(15, grid_vr)
        self.assertEqual(len(rows_vr), 1)
        self.assertEqual(rows_vr[0]["amount_candidates"][0], 50_000)
        self.assertEqual(page_tot_vr, 14_037_000)

        # Unit-100 prefix repair in L0.5 detail row
        grid_u100 = [
            [
                ("印刷費", 0.99),
                ("100", 0.90),
                ("199", 0.95),
                ("000", 0.95),
                ("R7/5/10", 0.99),
                ("テスト印刷株式会社", 0.99),
                ("東京都新宿区1-2", 0.99),
                ("", 1.0),
            ]
        ]
        rows_u100, _ = parse_form_detail_grid(15, grid_u100)
        self.assertEqual(rows_u100[0]["amount_candidates"][0], 199_000)

        # Direct comma extra-zero repair in L0.5
        grid_cz = [
            [
                ("会議費", 0.99),
                ("14,037,0000", 0.95),
                ("R7/6/1", 0.99),
                ("ホテルテスト", 0.99),
                ("東京都港区1-1", 0.99),
                ("", 1.0),
            ]
        ]
        rows_cz, _ = parse_form_detail_grid(15, grid_cz)
        self.assertEqual(rows_cz[0]["amount_candidates"][0], 14_037_000)

        # Glued date repair via L0.5 orchestrator ('25|000|7.8.4' -> 25000784 -> 25000)
        fixed_gd, fixed_dt = amount_repairs.apply_l05_raw_text_amount_repairs(
            15, "印刷費 | 25 | 000 | 7.8.4 | 東京都千代田区", 25_000_784, None
        )
        self.assertEqual(fixed_gd, 25_000)
        self.assertEqual(fixed_dt, "R7/8/4")

    def test_02_form13_exp_grants_and_form02_numbered_row_codes(self) -> None:
        # form_13 spaced/pipe-split exp_grants recovery in L0.5
        grid13 = [
            [("政治活動費の合計", 0.99), ("500,000", 0.99)],
            [("(5)寄", 0.95), ("附", 0.95), ("交", 0.95), ("付", 0.95), ("金", 0.95), ("200,000", 0.95)],
        ]
        fb13 = "政治活動費の合計 | 500,000\n(5)寄 | 附 | 交 | 付 | 金 | 200,000"
        s13 = parse_son13_expense_summary_structured(grid13, fallback_text=fb13)
        self.assertEqual(s13["exp_grants"], 200_000)

        # form_02 prefecture numbered row-code with leading section marker & dotted zero
        grid02 = [
            [("1", 0.99), ("収入総額", 0.99), ("1", 0.95), ("9,100", 0.99), ("円", 0.99)],
            [("", 1.0), ("(前年からの繰越額)", 0.99), ("2", 0.95), (". . 0", 0.95), ("円", 0.99)],
            [("", 1.0), ("(本年の収入額)", 0.99), ("3", 0.95), ("9,100", 0.99), ("円", 0.99)],
            [("", 1.0), ("支出総額", 0.99), ("4", 0.95), ("9,100", 0.99), ("円", 0.99)],
            [("ニ", 0.95), ("翌年への繰越額", 0.99), ("5", 0.95), (", 0", 0.95), ("円", 0.99)],
        ]
        s2 = parse_son2_summary_structured(grid02)
        self.assertEqual(s2["total_income"], 9_100)
        self.assertEqual(s2["carry_over_prev"], 0)
        self.assertEqual(s2["income_current_year"], 9_100)
        self.assertEqual(s2["total_expense"], 9_100)
        self.assertEqual(s2["carry_over_next"], 0)

        # Merged `金額 員数 | 1,023,754 円 1,162 人` row before `(2)寄附`
        grid_dues = [
            [("(1) 個人の負担する党費又は会費", 0.99), ("", 1.0)],
            [("金額 員数", 0.99), ("1,023,754 円 1,162 人", 0.99)],
            [("(2)寄附", 0.99), ("", 1.0)],
        ]
        s2_dues = parse_son2_summary_structured(grid_dues)
        self.assertEqual(s2_dues["dues_amount"], 1_023_754)
        self.assertEqual(s2_dues["dues_member_count"], 1_162)

        # Unit-header misread (`1.6 | 山方 | 千 | o`) on dues row -> 0
        grid_dues_zero = [
            [("(1) 個人の負担する党費又は会費", 0.99), ("", 1.0), ("", 1.0), ("", 1.0), ("", 1.0)],
            [("金 額", 0.99), ("1.6", 0.85), ("山方", 0.80), ("千", 0.80), ("o", 0.85)],
        ]
        s2_dues_zero = parse_son2_summary_structured(grid_dues_zero)
        self.assertEqual(s2_dues_zero["dues_amount"], 0)

    def test_03_ditto_and_leak_predicates_shifted_left(self) -> None:
        # core_etl shares exact function objects with pipeline.cleansing.name
        self.assertIs(core_etl._strip_attached_ditto_noise, name_clean.strip_attached_ditto_noise)
        self.assertIs(core_etl._is_ditto_token, name_clean.is_ditto_token)
        self.assertIs(core_etl._is_subtotal_leak_name, name_clean.is_subtotal_leak_name)
        self.assertIs(core_etl._is_non_entity_reference_name, name_clean.is_non_entity_reference_name)

        # Attached ditto stripping + garbled ditto carry-forward + top-of-page unique-address ditto + leak drop
        grid7 = [
            [("〃", 0.95), ("10,000", 0.99), ("R7/4/1", 0.99), ("東京都港区赤坂1-2-3", 0.99), ("会社員", 0.99)],
            [("上同 }小野", 0.95), ("20,000", 0.99), ("R7/4/2", 0.99), ("東京都港区赤坂1-2-3", 0.99), ("会社員", 0.99)],
            [("同上1", 0.90), ("30,000", 0.99), ("R7/4/3", 0.99), ("東京都港区赤坂1-2-3", 0.99), ("会社員", 0.99)],
            [("このいな", 0.80), ("60,000", 0.95), ("", 1.0), ("", 1.0), ("", 1.0)],
            [("その15", 0.80), ("", 1.0), ("", 1.0), ("", 1.0), ("", 1.0)],
        ]
        rows7, page_tot7 = parse_form_detail_grid(7, grid7)
        self.assertEqual(len(rows7), 3)
        self.assertEqual(rows7[0]["payer_or_payee"], "小野")
        self.assertEqual(rows7[1]["payer_or_payee"], "小野")
        self.assertEqual(rows7[2]["payer_or_payee"], "小野")
        self.assertEqual(page_tot7, 60_000)

        # metadata._classify_row_kind also catches legacy leaked subtotal names
        self.assertEqual(base_meta._classify_row_kind({"payer_or_payee": "小言十", "amount": 1000}), "page_subtotal")

    def test_04_build_structured_data_all_fixed_forms_and_pure_db_sync(self) -> None:
        # _build_structured_data supports forms 1, 2, 13, 17, 20
        s17 = _build_structured_data(17, [[("ア", 0.99), ("土地", 0.99), ("有", 0.99)]], "ア 土地 有")
        self.assertIsInstance(s17, dict)
        self.assertIn("rows", s17)
        s20 = _build_structured_data(20, [[("令和7年3月31日", 0.99)], [("会計責任者 山田太郎", 0.99)]], "令和7年3月31日\n会計責任者 山田太郎")
        self.assertIsInstance(s20, dict)
        self.assertEqual(s20.get("treasurer_name_raw"), "山田太郎")

        # Default parameter of sync_batch_db_to_base_db is allow_pdf_fallback=False
        sig = inspect.signature(base_sync.sync_batch_db_to_base_db)
        self.assertIs(sig.parameters["allow_pdf_fallback"].default, False)

        # Sync form_17, form_20, and page_category purely from batch.db with zero PDF re-opening
        with tempfile.TemporaryDirectory() as tmp:
            batch_db = os.path.join(tmp, "batch.db")
            base_db = os.path.join(tmp, "base.db")
            missing_pdf = os.path.join(tmp, "令和7年_テスト団体.pdf")
            conn = connect_db(batch_db)
            init_schema(conn)
            try:
                cur_f = conn.execute(
                    "INSERT INTO pdf_files(file_path, file_hash, total_pages, registered_at) "
                    "VALUES (?, 'deadbeef', 4, '2026-01-01T00:00:00+00:00')",
                    (missing_pdf,),
                )
                fid = int(cur_f.lastrowid)
                jobs = {}
                for pno in (1, 2, 3, 4):
                    cur = conn.execute(
                        "INSERT INTO page_jobs(file_id, page_no, status, retry_count, needs_review, updated_at) VALUES (?, ?, 'pending', 0, 0, '2026-01-01T00:00:00+00:00')",
                        (fid, pno),
                    )
                    jobs[pno] = int(cur.lastrowid)
                commit_page_result(
                    conn, jobs[1], fid, 1,
                    [],
                    0,
                    detected_form_no=1,
                    structured_json=json.dumps({"org_name_raw": "テスト団体", "representative_name_raw": "代表太郎"}, ensure_ascii=False),
                )
                commit_page_result(
                    conn, jobs[2], fid, 2,
                    [{"section_type": "その7(寄附の内訳)", "page_category": "政治団体", "amount": 50000, "date_str": "R7/3/1", "payer_or_payee": "自由民主党テスト支部", "address": "東京都千代田区1-1", "confidence": 0.99}],
                    0,
                    detected_form_no=7,
                )
                commit_page_result(
                    conn, jobs[3], fid, 3,
                    [],
                    0,
                    detected_form_no=17,
                    structured_json=json.dumps({"rows": [{"item_key": "ア", "item_name": "土地", "has_asset": 1, "remarks": "有", "raw_text": "ア 土地 有", "confidence": 0.99}]}, ensure_ascii=False),
                )
                commit_page_result(
                    conn, jobs[4], fid, 4,
                    [],
                    0,
                    detected_form_no=20,
                    structured_json=json.dumps({"oath_date_str": "令和7年3月31日", "treasurer_name_raw": "山田太郎", "attach_receipts": 1, "confidence": 0.99, "raw_text": "宣誓書"}, ensure_ascii=False),
                )
                conn.commit()
            finally:
                conn.close()

            os.path.exists(missing_pdf) and os.remove(missing_pdf)
            with patch(
                "pipeline.base_db.sync.extract_structured_form_page",
                side_effect=AssertionError("sync_batch_db_to_base_db must not re-open PDFs by default"),
            ):
                stats = base_sync.sync_batch_db_to_base_db(batch_db, base_db)
            self.assertEqual(stats["reports"], 1)

            bconn = sqlite3.connect(base_db)
            try:
                f1 = bconn.execute("SELECT representative_name_raw FROM form_01_cover").fetchone()
                f7 = bconn.execute("SELECT donor_category FROM form_07_donations").fetchone()
                f17 = bconn.execute("SELECT asset_code, has_asset FROM form_17_asset_summary").fetchone()
                f20 = bconn.execute("SELECT treasurer_name_raw, attach_receipts FROM form_20_oath").fetchone()
                self.assertEqual(f1[0], "代表太郎")
                self.assertEqual(f7[0], "政治団体")
                self.assertEqual(f17, ("ア", 1))
                self.assertEqual(f20, ("山田太郎", 1))
            finally:
                bconn.close()

    def test_05_party_org_ocr_misreads_ssot_protects_place_names(self) -> None:
        self.assertIs(org_matching.strip_japanese_ocr_spaces, name_clean.strip_japanese_ocr_spaces)
        c1 = name_clean.clean_name("目田氏主党京都付第一選挙又支部")
        self.assertEqual(c1.cleaned_text, "自由民主党京都府第一選挙区支部")
        c2 = name_clean.clean_name("自由民主党大阪府支部連合公")
        self.assertEqual(c2.cleaned_text, "自由民主党大阪府支部連合会")
        c_place = name_clean.clean_name("大分県目田市")
        self.assertEqual(c_place.cleaned_text, "大分県目田市")
        self.assertEqual(
            org_matching.normalize_political_org_ocr_name("目田氏主党京都付第一選挙又支部"),
            "自由民主党京都府第一選挙区支部",
        )
        self.assertEqual(org_matching.normalize_political_org_ocr_name("大分県目田市"), "大分県目田市")

    def test_06_topk_identity_solver_unique_vs_ambiguous(self) -> None:
        # Single unique misread on breakdown field (dues_amount 1000 vs 7000) via Top-K -> auto-repaired!
        grid_unique = [
            [("収入総額", 0.99), ("10,000", 0.99)],
            [("前年からの繰越額", 0.99), ("2,000", 0.99)],
            [("本年の収入額", 0.99), ("8,000", 0.99)],
            [("支出総額", 0.99), ("3,000", 0.99)],
            [("翌年への繰越額", 0.99), ("7,000", 0.99)],
            [("党費又は会費", 0.99), ("1,000", 0.70)],
            [("その他の収入", 0.99), ("1,000", 0.99)],
            [("政治活動費", 0.99), ("3,000", 0.99)],
        ]
        res_u = parse_son2_summary_structured(
            grid_unique,
            cell_topk_map={(5, 1): [("1,000", 0.55), ("7,000", 0.42)]},
        )
        self.assertEqual(res_u["dues_amount"], 7_000)
        self.assertTrue(res_u.get("_identity_solver_repairs"))

        # Ambiguous distance-1 (either dues_amount 1000->7000 OR other_income_total 1000->7000 satisfies all 6 identities) -> refused!
        grid_amb = [
            [("収入総額", 0.99), ("10,000", 0.99)],
            [("前年からの繰越額", 0.99), ("2,000", 0.99)],
            [("本年の収入額", 0.99), ("8,000", 0.99)],
            [("支出総額", 0.99), ("3,000", 0.99)],
            [("翌年への繰越額", 0.99), ("7,000", 0.99)],
            [("党費又は会費", 0.99), ("1,000", 0.70)],
            [("その他の収入", 0.99), ("1,000", 0.70)],
            [("政治活動費", 0.99), ("3,000", 0.99)],
        ]
        res_a = parse_son2_summary_structured(
            grid_amb,
            cell_topk_map={
                (5, 1): [("1,000", 0.50), ("7,000", 0.40)],
                (6, 1): [("1,000", 0.50), ("7,000", 0.40)],
            },
        )
        self.assertIsNone(res_a.get("_identity_solver_repairs"))
        self.assertEqual(res_a["dues_amount"], 1_000)
        self.assertEqual(res_a["other_income_total"], 1_000)


if __name__ == "__main__":
    unittest.main()
