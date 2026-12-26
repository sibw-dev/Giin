# -*- coding: utf-8 -*-
"""100% offline unit tests for Drop 180 (Priorities 1-6 OCR pipeline improvements)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image

from pipeline.base_db import init_base_db_schema
from pipeline.column_constraints import (
    apply_logit_mask_and_decode_topk,
    get_allowed_chars,
)
from pipeline.detail_page_auditor import (
    audit_detail_page_subtotals,
    export_mismatches_csv,
)
from pipeline.extractor import (
    RapidOcrEngine,
    detect_red_stamp,
    remove_red_stamp_ink,
)
from pipeline.gemini_summary_verifier import (
    ALL_18_KEYS,
    _crop_page_table_region,
    build_gemini_request_payload,
    verify_single_report,
)
from pipeline.identity_solver import (
    parse_candidate_int,
    solve_summary_identities_from_candidates,
)
from pipeline.ocr_goldset import (
    classify_goldset_stratum,
    evaluate_predictions_against_goldset,
)
from pipeline.table_centernet_fallback import cells_to_grid_boxes


def _valid_18() -> dict[str, int]:
    return {
        "carried_over_prev": 100_000,
        "income_current_year": 500_000,
        "income_total": 600_000,
        "expenditure_total": 400_000,
        "carried_over_next": 200_000,
        "dues_amount": 50_000,
        "donation_individual": 200_000,
        "donation_corp": 100_000,
        "donation_political_org": 50_000,
        "donation_subtotal": 350_000,
        "donation_anonymous": 0,
        "donation_total": 350_000,
        "business_income_total": 0,
        "loan_income_total": 0,
        "grant_income_total": 100_000,
        "other_income_total": 0,
        "ordinary_expense_total": 150_000,
        "political_expense_total": 250_000,
    }


class TestDrop180OcrImprovements(unittest.TestCase):
    # --- Priority 1: Gold Set ---
    def test_goldset_classification_and_false_pass_metrics(self) -> None:
        self.assertEqual(
            classify_goldset_stratum({"note": "原本不整合あり"}, {"source_pdf_name": "a.pdf"}),
            "source_error",
        )
        self.assertEqual(
            classify_goldset_stratum({"note": "手書き訂正印"}, {"source_pdf_name": "a.pdf"}),
            "correction_or_handwritten",
        )
        self.assertEqual(
            classify_goldset_stratum({"note": ""}, {"source_pdf_name": "2025_東京都_支部.pdf"}),
            "dual_column_pref",
        )
        self.assertEqual(
            classify_goldset_stratum({"note": ""}, {"source_pdf_name": "a.pdf", "has_multipage_56": True}),
            "multipage_56",
        )
        self.assertEqual(
            classify_goldset_stratum({"note": ""}, {"source_pdf_name": "2025_総務省_団体.pdf"}),
            "national_soumu",
        )
        self.assertEqual(
            classify_goldset_stratum({"note": ""}, {"source_pdf_name": "2025_福岡県_団体.pdf"}),
            "standard_pref",
        )

        truth_ok = _valid_18()
        # False pass: swaps U and V -> 6 identities still pass, but NOT exact_all18!
        pred_uv_swap = dict(truth_ok)
        pred_uv_swap["ordinary_expense_total"], pred_uv_swap["political_expense_total"] = (
            truth_ok["political_expense_total"],
            truth_ok["ordinary_expense_total"],
        )
        # Source-error truth (unbalanced) vs overcorrected identity-passing prediction
        truth_src_err = dict(truth_ok)
        truth_src_err["income_current_year"] = 505_000

        items = [
            {"report_uid": 1, "stratum": "standard_pref", "truth": truth_ok, "truth_identity_errors": []},
            {"report_uid": 2, "stratum": "source_error", "truth": truth_src_err, "truth_identity_errors": ["mismatch"]},
        ]
        preds = {1: pred_uv_swap, 2: truth_ok}
        report = evaluate_predictions_against_goldset(items, preds)
        ov = report["overall"]
        self.assertEqual(ov["total"], 2)
        self.assertEqual(ov["evaluated"], 2)
        self.assertEqual(ov["identity_pass_count"], 2)
        self.assertEqual(ov["false_pass_count"], 2)
        self.assertEqual(ov["uv_swap_count"], 1)
        self.assertEqual(ov["source_error_overcorrection_count"], 1)
        self.assertEqual(ov["report_exact_all18"], 0)

    # --- Priority 2: PARSeq Top-K & Identity Solver ---
    def test_amount_chars_include_minus_and_topk_decode(self) -> None:
        allowed = get_allowed_chars("amount")
        assert allowed is not None
        for sym in ("△", "▲", "-", "ー", "−"):
            self.assertIn(sym, allowed)

        # charlist indices (1-based in logits; 0 is EOS)
        charlist = ["1", "7", "0", "A"]
        # Step 0: '1' slightly beats '7' (ambiguous), Step 1: '0' confident, Step 2: EOS
        logits = np.array(
            [
                [-5.0, 2.0, 1.8, -1.0, 9.0],  # 'A' masked out for amount
                [-5.0, -2.0, -2.0, 6.0, -5.0],
                [6.0, -2.0, -2.0, -2.0, -2.0],
            ],
            dtype=np.float32,
        )
        best_txt, best_conf, cands = apply_logit_mask_and_decode_topk(
            logits, charlist, "amount", top_k=2, low_conf_thresh=0.85
        )
        self.assertEqual(best_txt, "10")
        self.assertLess(best_conf, 0.85)
        cand_texts = [t for t, _ in cands]
        self.assertIn("10", cand_texts)
        self.assertIn("70", cand_texts)
        self.assertFalse(any("A" in t for t in cand_texts))

    def test_identity_solver_unique_and_ambiguous_guards(self) -> None:
        self.assertEqual(parse_candidate_int("123,456円"), 123_456)
        self.assertIsNone(parse_candidate_int("△1,000"))
        self.assertIsNone(parse_candidate_int(""))

        good = _valid_18()
        self.assertEqual(solve_summary_identities_from_candidates(good, {}).status, "already_valid")

        # Misread dues_amount: 50,000 read as 40,000, candidate offers 50,000 -> unique_solved
        bad = dict(good)
        bad["dues_amount"] = 40_000
        res = solve_summary_identities_from_candidates(
            bad,
            {"dues_amount": [(50_000, 0.42), (30_000, 0.12)]},
            max_fields_changed=2,
            min_candidate_prob=0.08,
        )
        self.assertEqual(res.status, "unique_solved")
        self.assertEqual(res.resolved_values["dues_amount"], 50_000)
        self.assertEqual(res.min_edit_distance, 1)

        # Ambiguous: both fixing dues_amount (+10k) OR reducing income_current_year (-10k) can satisfy
        # when both carry_over_next/income_total also allow, so construct direct U/V ambiguity:
        amb_base = dict(good)
        amb_base["ordinary_expense_total"] = 140_000  # 10k short of 150k
        res_amb = solve_summary_identities_from_candidates(
            amb_base,
            {
                "ordinary_expense_total": [(150_000, 0.40)],
                "political_expense_total": [(260_000, 0.35)],
            },
            max_fields_changed=2,
            min_candidate_prob=0.08,
        )
        self.assertEqual(res_amb.status, "ambiguous")
        self.assertIsNone(res_amb.resolved_values)
        self.assertEqual(res_amb.solution_count, 2)

    # --- Priority 3: Gemini Tier-2 High-DPI/Crop & Implicit Cache Prefix ---
    def test_gemini_payload_prefix_order_mime_and_tier2_loader(self) -> None:
        p1 = build_gemini_request_payload(
            [(2, "image/png", "AAAA"), (5, "image/png", "BBBB")],
            thinking_level="medium",
            media_resolution="MEDIA_RESOLUTION_HIGH",
            prefecture_hint="[自治体様式ヒント: 東京都]",
        )
        txt = p1["contents"][0]["parts"][0]["text"]
        self.assertTrue(txt.startswith("以下の政治資金収支報告書ページ画像から 18 項目"))
        self.assertLess(txt.index("東京都"), txt.index("[対象ページ:"))
        self.assertEqual(p1["contents"][0]["parts"][2]["inlineData"]["mimeType"], "image/png")

        # Backwards compatibility with 2-tuple JPEG images
        p2 = build_gemini_request_payload(
            [(2, "CCCC")],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
        )
        self.assertEqual(p2["contents"][0]["parts"][2]["inlineData"]["mimeType"], "image/jpeg")

        # Table crop trims large blank margins
        canvas = np.full((1000, 1000, 3), 255, dtype=np.uint8)
        cv2.rectangle(canvas, (300, 300), (600, 600), (0, 0, 0), 4)
        cropped = _crop_page_table_region(Image.fromarray(canvas))
        self.assertLess(cropped.width, 500)
        self.assertLess(cropped.height, 500)

        # tier2_images_loader is called on escalation
        loader_called = {"n": 0}

        def fake_call(_key, model, payload, client=None):
            if model == "gemini-3.5-flash-lite":
                bad = _valid_18()
                bad["income_total"] = 999_999
                return {
                    "candidates": [{"content": {"parts": [{"text": json.dumps({**bad, "form_layout": "national"})}]}}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50, "thoughtsTokenCount": 0},
                }
            # Verify Tier 2 received PNG from tier2_images_loader
            mime = payload["contents"][0]["parts"][2]["inlineData"]["mimeType"]
            assert mime == "image/png", f"expected image/png, got {mime}"
            return {
                "candidates": [{"content": {"parts": [{"text": json.dumps({**_valid_18(), "form_layout": "national"})}]}}],
                "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 50, "thoughtsTokenCount": 0},
            }

        def fake_t2_loader():
            loader_called["n"] += 1
            return [(2, "image/png", "PNGDATA")]

        rec = verify_single_report(
            report_meta={"report_uid": 77, "source_pdf_name": "x.pdf", "db_context": {"income_current_year": 500_000, "total_expense": 400_000}},
            images_b64=[(2, "JPEGDATA")],
            api_key="dummy",
            tier1_cfg={"model": "gemini-3.5-flash-lite", "thinking_level": "minimal", "media_resolution": "MEDIA_RESOLUTION_MEDIUM"},
            tier2_cfg={"model": "gemini-helium", "thinking_level": "medium", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            tier2_images_loader=fake_t2_loader,
            call_fn=fake_call,
        )
        self.assertEqual(loader_called["n"], 1)
        self.assertEqual(rec["final_status"], "pass")
        self.assertEqual(rec["final_tier"], "tier2")

    # --- Priority 4: HSV Red-Stamp Ink Removal ---
    def test_remove_red_stamp_ink_preserves_black_digits(self) -> None:
        img = np.full((80, 160, 3), 255, dtype=np.uint8)
        # Black vertical stroke (digit '1')
        cv2.rectangle(img, (30, 15), (36, 65), (0, 0, 0), -1)
        # Red stamp circle (BGR: 0, 0, 220)
        cv2.circle(img, (100, 40), 22, (0, 0, 220), 4)
        self.assertTrue(detect_red_stamp(img)[0])

        cleaned = remove_red_stamp_ink(img)
        self.assertFalse(detect_red_stamp(cleaned)[0])
        # Black pixels remain intact
        self.assertLess(int(np.mean(cleaned[20:60, 31:35])), 20)

    # --- Priority 5: Detail-page Subtotal Auditor ---
    def test_detail_page_subtotal_auditor_and_csv(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_base_db_schema(conn)
        now = "2026-12-26T00:00:00Z"
        conn.execute(
            "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
            "VALUES (1, 'R7', '13', 'prefecture', 'G|1', 'regular', 0, 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
            "VALUES (1, 1, 1, 1, 'sample.pdf', 'h1', 5, ?)",
            (now,),
        )
        # Page 3: exact match on detail rows only (other_aggregate 5000 excluded from page_subtotal 10000)
        conn.executemany(
            "INSERT INTO form_07_donations (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, amount) VALUES (1,1,1,3,?,?,?,?)",
            [(0, now, "detail", 10_000), (1, now, "other_aggregate", 5_000), (2, now, "page_subtotal", 10_000)],
        )
        # Page 4: under-extracted (10000 vs 25000 -> diff -15000)
        conn.executemany(
            "INSERT INTO form_07_donations (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, amount) VALUES (1,1,2,4,?,?,?,?)",
            [(0, now, "detail", 10_000), (1, now, "page_subtotal", 25_000)],
        )
        res = audit_detail_page_subtotals(conn, form_nos=[7])
        self.assertEqual(res["total_anchored_pages"], 2)
        self.assertEqual(res["total_exact_pages"], 1)
        self.assertEqual(res["total_mismatch_pages"], 1)
        mm = res["mismatches"][0]
        self.assertEqual(mm["page_no"], 4)
        self.assertEqual(mm["diff_yen"], -15_000)
        self.assertEqual(mm["issue_type"], "under_extracted")

        with tempfile.TemporaryDirectory() as td:
            csv_p = Path(td) / "mm.csv"
            export_mismatches_csv(res["mismatches"], csv_p)
            lines = csv_p.read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(len(lines), 3)
            self.assertTrue(lines[0].startswith("form_no,"))
            self.assertTrue(lines[1].startswith("様式番号,"))

    # --- Priority 6: Modern RapidOCR config & TableCenterNet grid conversion ---
    def test_rapidocr_defaults_and_table_centernet_grid_conversion(self) -> None:
        eng = RapidOcrEngine()
        self.assertEqual(eng.lang, "japan")
        self.assertEqual(eng.ocr_version, "PPOCRV6")
        self.assertEqual(eng.model_type, "small")

        sample_cells = [
            {"row_start": 1, "col_start": 1, "bbox": [200, 100, 350, 140]},
            {"row_start": 0, "col_start": 0, "bbox": [10, 10, 190, 80]},
            {"row_start": 1, "col_start": 0, "polygon": [[10, 100], [190, 100], [190, 140], [10, 140]]},
            {"row_start": 0, "col_start": 1, "bbox": [200, 10, 350, 80]},
        ]
        grid = cells_to_grid_boxes(sample_cells, (500, 400, 3))
        self.assertEqual(len(grid), 2)
        self.assertEqual(len(grid[0]), 2)
        self.assertEqual(grid[0][0], (10, 10, 190, 80))
        self.assertEqual(grid[1][0], (10, 100, 190, 140))

    # --- Drop 181: Subtotal leakage & simplified-kanji other_aggregate fixes ---
    def test_subtotal_leakage_and_fused_footer_fixes(self) -> None:
        from pipeline.forms.details import parse_form_detail_grid

        # 1) form_05 OCR jitter 'こ の の 計' + period-as-comma '4,937.181'
        grid5 = [
            [("日本共産党千葉県印旛地区委員会", 0.99), ("222,296", 0.99), ("2025.1.31", 0.99), ("佐倉市鏑木町487-5", 0.99)],
            [("日本共産党千葉県印旛地区委員会", 0.99), ("230,345", 0.99), ("2025.2.28", 0.99), ("佐倉市鏑木町487-5", 0.99)],
            [("こ の の 計", 0.95), ("4,937.181", 0.95), ("/", 0.99), ("", 1.0)],
        ]
        rows5, pt5 = parse_form_detail_grid(5, grid5)
        self.assertEqual(pt5, 4_937_181)
        self.assertEqual(len(rows5), 2)
        self.assertFalse(any("の 計" in str(r.get("payer_or_payee") or "") for r in rows5))

        # 2) form_14 fused footer 'こ の 計 その他の支出 | 143,900 87,512'
        grid14 = [
            [("1", 0.99), ("火災保険料", 0.99), ("11,900", 0.99), ("R7/12/15", 0.99), ("三井住友海上", 0.99), ("東京都千代田区", 0.99)],
            [("2", 0.99), ("監査報酬", 0.99), ("132,000", 0.99), ("R7/5/16", 0.99), ("塚本義弘", 0.99), ("大阪市中央区", 0.99)],
            [("こ の 計 その他の支出", 0.95), ("143,900 87,512", 0.95), ("", 1.0), ("", 1.0), ("", 1.0), ("", 1.0)],
        ]
        rows14, pt14 = parse_form_detail_grid(14, grid14)
        self.assertEqual(pt14, 143_900)
        det14 = [r for r in rows14 if r.get("row_kind", "detail") == "detail"]
        oth14 = [r for r in rows14 if r.get("row_kind") == "other_aggregate"]
        self.assertEqual(len(det14), 2)
        self.assertEqual(len(oth14), 1)
        self.assertEqual(oth14[0]["amount_candidates"], [87_512])

        # 3) form_07 simplified kanji 'その他の寄付' recognized as other_aggregate
        grid7 = [
            [("鈴木 加奈子", 0.99), ("1,014,800", 0.99), ("2025年12月26日", 0.99), ("度会郡玉城町", 0.99), ("無職", 0.99)],
            [("その他の寄付", 0.99), ("1,197,090", 0.99), ("", 1.0), ("", 1.0), ("", 1.0)],
        ]
        rows7, _pt7 = parse_form_detail_grid(7, grid7)
        oth7 = [r for r in rows7 if r.get("row_kind") == "other_aggregate"]
        self.assertEqual(len(oth7), 1)
        self.assertEqual(oth7[0]["amount_candidates"], [1_197_090])

    # --- Drop 182: Footnote-stripped subtotals, ハ記/ハ言/skip_date_detection, L2 P1-P9 & RapidOcrEngine intra_threads ---
    def test_drop182_details_footnote_stripping_and_date_skip(self) -> None:
        from pipeline.forms.details import parse_form_detail_grid

        # 1) UID=9691 p.57: normal subtotal with right-hand 'その他の支出' instruction note + trailing '1 55' border code
        grid57 = [
            [("この頁の小計", 0.99), ("116", 0.99), ("060", 0.99), ("000", 0.99), ("1 55", 0.9), ("その他の支出は一括して記載", 0.9)],
        ]
        rows57, pt57 = parse_form_detail_grid(15, grid57)
        self.assertEqual(pt57, 116_060_000)
        self.assertEqual(rows57, [])

        # 2) UID=9691 p.16, p.73, p.93, p.98: ハ記/ハ言/ハ計 + skip_date_detection + '1 -'/'11 -'/'21 -' + '・支部選管等へ'
        g16 = [[("この頁のハ記", 0.9), ("5 5", 0.9), ("3 9", 0.9), ("8 2 0", 0.9), ("1 -", 0.9), ("・支部(選管等へ届けまたものこ限る)", 0.9)]]
        g73 = [[("この頁のハ言", 0.9), ("2 9", 0.9), ("2 3 5", 0.9), ("8 9 6", 0.9), ("1 月-", 0.9), ("支部(選管等へ届け出たものに限る)", 0.9)]]
        g93 = [[("この頁のハ記", 0.9), ("2 8", 0.9), ("6 1 5", 0.9), ("6", 0.9), ("21 -", 0.9), ("・支部選管等へ届け出たものに限る)", 0.9)]]
        g98 = [[("この頁のハ計", 0.9), ("3", 0.9), ("6 4 2", 0.9), ("8 2 8", 0.9), ("11 -", 0.9), ("・支部選管等へ届け出たものに限る)", 0.9)]]
        self.assertEqual(parse_form_detail_grid(16, g16), ([], 5_539_820))
        self.assertEqual(parse_form_detail_grid(16, g73), ([], 29_235_896))
        self.assertEqual(parse_form_detail_grid(16, g93), ([], 28_615))  # '6' box without 000 stays 28615
        self.assertEqual(parse_form_detail_grid(16, g98), ([], 3_642_828))

        # 3) Footnote-only 'その他の支ニ | 2 | の支出と合計の欄は...' excluded
        g_fn = [[("その他の支ニ", 0.9), ("2", 0.9), ("の支出と合計の欄は最後の頁に記載", 0.9)]]
        rows_fn, pt_fn = parse_form_detail_grid(15, g_fn)
        self.assertIsNone(pt_fn)
        self.assertEqual(rows_fn, [])

        # 4) Leading '1,00' unit-header noise stripped & leftmost fallback ('このの計 | 824600 | 31 1 |')
        g_lead = [[("この頁の小計", 0.99), ("1,00", 0.9), ("5", 0.99), ("000", 0.99), ("000", 0.99)]]
        self.assertEqual(parse_form_detail_grid(15, g_lead)[1], 5_000_000)
        g_left = [[("このの計", 0.95), ("824,600", 0.95), ("31 1", 0.9)]]
        self.assertEqual(parse_form_detail_grid(15, g_left)[1], 824_600)

    def test_drop182_repair_rules_and_false_positive_guards(self) -> None:
        from scripts.repair_drop182_detail_subtotals import (
            _extract_period_normalized_amount,
            classify_and_plan_page_repair,
        )

        # P1 trailing glued digits
        p1 = classify_and_plan_page_repair(15, 116_060_000, 116_060_000_155, (1, "page_subtotal", None, 116_060_000_155, "この頁の小計 | 116,060,000 | 155", None), [])
        self.assertIsNotNone(p1)
        self.assertEqual(p1["rule"], "P1_SUB_TRAIL_STRIP")
        self.assertEqual(p1["updates"][0][2], 116_060_000)

        # P2 leading unit prefix
        p2 = classify_and_plan_page_repair(15, 500_000, 10_500_000, (1, "page_subtotal", None, 10_500_000, "この頁の小計 | 10 | 500 | 000", None), [])
        self.assertIsNotNone(p2)
        self.assertEqual(p2["rule"], "P2_SUB_LEAD_STRIP")

        # P3 footnote-only misclassified as page_subtotal
        p3 = classify_and_plan_page_repair(15, 100_000, 2, (1, "page_subtotal", None, 2, "その他の支ニ | 2 | の支出と合計の欄は", None), [])
        self.assertIsNotNone(p3)
        self.assertEqual(p3["rule"], "P3_OTHER_NOTE_RECLASS")

        # P4 true fused footer
        p4 = classify_and_plan_page_repair(14, 143_900, 87_512, (1, "page_subtotal", None, 87_512, "この計 その他の支出 | 143,900 87,512", None), [])
        self.assertIsNotNone(p4)
        self.assertEqual(p4["rule"], "P4_FUSED_HEAD_MATCH")

        # P5 verbatim whole-cell match + false-positive guard (dsum=801 inside '89801571' MUST NOT match!)
        p5_fp = classify_and_plan_page_repair(15, 801, 89_801_571, (1, "page_subtotal", None, 89_801_571, "この頁の小計 | 89801571", None), [])
        self.assertIsNone(p5_fp)
        p5_ok = classify_and_plan_page_repair(15, 824_600, 311, (1, "page_subtotal", None, 311, "このの計 | 824,600 | 31 1", None), [])
        self.assertIsNotNone(p5_ok)
        self.assertEqual(p5_ok["rule"], "P5_SUB_VERBATIM_MATCH")

        # P6 detail leak reclass
        p6 = classify_and_plan_page_repair(7, 1_197_090 + 100_000, 100_000, (1, "page_subtotal", None, 100_000, "この頁の小計 | 100,000", None), [(2, "detail", "その他の寄付", 1_197_090, "その他の寄付 | 1,197,090", None)])
        self.assertIsNotNone(p6)
        self.assertEqual(p6["rule"], "P6_DETAIL_LEAK_RECLASS")

        # P7 period thousands + Reiwa dot-date false-positive guard
        self.assertEqual(_extract_period_normalized_amount("この頁の小計 | 4,937.181", 4_937), 4_937_181)
        self.assertIsNone(_extract_period_normalized_amount("R7.10.1 | テスト", 100))
        self.assertIsNone(_extract_period_normalized_amount("7.1.20 | テスト", 100))

        # P8 NULL-amount detail exact-match recovery
        p8 = classify_and_plan_page_repair(
            7, 0, 10_000_000,
            (1, "page_subtotal", None, 10_000_000, "この頁の小計 | 10,000,000", None),
            [(2, "detail", "銀河の会", None, "8 | 銀河の会 | 10, 000, 000 | R7/12/17", None)],
        )
        self.assertIsNotNone(p8)
        self.assertEqual(p8["rule"], "P8_NULL_DETAIL_EXACT")
        self.assertEqual(p8["updates"][0][2], 10_000_000)

        # P9 subtotal rejoin exact match
        p9 = classify_and_plan_page_repair(
            16, 29_235_896, 29_235,
            (1, "page_subtotal", None, 29_235, "この頁のハ言 | 2 9 | 2 3 5 | 8 9 6 | 1 月- | 支部(選管等へ)", None),
            [],
        )
        self.assertIsNotNone(p9)
        self.assertEqual(p9["rule"], "P9_SUBTOTAL_REJOIN_EXACT")
        self.assertEqual(p9["updates"][0][2], 29_235_896)

        # RapidOcrEngine intra_threads parameter accepted
        eng_thr = RapidOcrEngine(intra_threads=2)
        self.assertEqual(eng_thr.intra_threads, 2)

    # --- Drop 183: exact_but_lost_amounts & no_subtotal fixes ---
    def test_drop183_details_ha_and_fused_spaced_footer(self) -> None:
        from pipeline.forms.details import parse_form_detail_grid

        g86 = [[("この頁のハ", 0.9), ("3 6", 0.9), ("4 9 3", 0.9), ("5 6 4", 0.9), ("(注1)同一本", 0.9), ("・支部選管等へ", 0.9)]]
        gf1 = [[("この頁の小計 その他の寄附", 0.9), ("4200 0", 0.9), ("注,「", 0.9), ("その他の寄附」と「合計」の欄は", 0.9)]]
        gf2 = [[("この頁の小計 その他の寄附 合計", 0.9), ("3 0 0 0 0 0", 0.9), ("(注1)同一者から", 0.9)]]
        self.assertEqual(parse_form_detail_grid(16, g86), ([], 36_493_564))
        self.assertEqual(parse_form_detail_grid(7, gf1), ([], 42_000))
        self.assertEqual(parse_form_detail_grid(7, gf2), ([], 300_000))

    def test_drop183_l2_p10_p11_and_reocr_adoption_gate(self) -> None:
        from scripts.repair_drop182_detail_subtotals import classify_and_plan_page_repair
        from scripts.reocr_detail_subtotal_mismatches import _should_adopt

        # P10: 'その他の支出' leaked as detail on form_15 -> other_aggregate; skipped on form_05
        p10_f15 = classify_and_plan_page_repair(
            15, 15_120_064, 589_924,
            (1, "page_subtotal", None, 589_924, "この頁の小計 | 589,924", None),
            [(2, "detail", "その他の支出", 14_530_140, "その他の支出 | 14,530,140", None)],
        )
        self.assertIsNotNone(p10_f15)
        self.assertEqual(p10_f15["rule"], "P10_OTHER_ANY_LEAK")
        self.assertEqual(p10_f15["updates"][0][2], "other_aggregate")
        p10_f05 = classify_and_plan_page_repair(
            5, 100_000, 50_000,
            (1, "page_subtotal", None, 50_000, "この頁の小計 | 50,000", None),
            [(2, "detail", "その他の収入", 50_000, "その他の収入 | 50,000", None)],
        )
        self.assertIsNone(p10_f05)

        # P11: form header leak -> amount_null; 'このへ | ージの計' -> page_subtotal
        p11_hdr = classify_and_plan_page_repair(
            15, 1_192_196, 80_000,
            (1, "page_subtotal", None, 80_000, "この頁の小計 | 80,000", None),
            [(2, "detail", "(3) 政治活動費の", 1_112_196, "(3) 政治活動費の | 事業費 | 11,12,196", None)],
        )
        self.assertIsNotNone(p11_hdr)
        self.assertEqual(p11_hdr["rule"], "P11_HEADER_OR_SUB_LEAK")
        self.assertEqual(p11_hdr["updates"][0][0], "amount_null")
        p11_sub = classify_and_plan_page_repair(
            15, 581_660, 290_830,
            (1, "page_subtotal", None, 290_830, "この頁の小計 | 290,830", None),
            [(2, "detail", "このへ", 290_830, "このへ | ージの計 | 290,830", None)],
        )
        self.assertIsNotNone(p11_sub)
        self.assertEqual(p11_sub["rule"], "P11_HEADER_OR_SUB_LEAK")
        self.assertEqual(p11_sub["updates"][0][2], "page_subtotal")

        # P1 false-positive guard: real 300,000 subtotal must not be stripped to 300
        self.assertIsNone(
            classify_and_plan_page_repair(15, 300, 300_000, (1, "page_subtotal", None, 300_000, "この頁の小計 | 300,000", None), [])
        )

        # _should_adopt Drop 183 refinements
        self.assertEqual(_should_adopt(500_000, 7, 7, 589_924, 6, 6, 589_924, 589_924, 0), (True, "adopted_exact"))
        self.assertEqual(_should_adopt(1_010_198, 1, 1, 0, 0, 0, 0, 0, 0), (True, "adopted_exact"))
        self.assertEqual(_should_adopt(10_030_000, 2, 1, 10_031_000, 0, 0, 0, 0, 0), (False, "false_zero_blocked"))


if __name__ == "__main__":
    unittest.main()
