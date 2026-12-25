# -*- coding: utf-8 -*-
"""100% offline unit tests for pipeline/gemini_summary_verifier.py & scripts/verify_reports_gemini.py."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.base_db import init_base_db_schema
from pipeline.gemini_summary_verifier import (
    ALL_18_KEYS,
    PILOT_CONFIGS,
    apply_passed_to_verified_json,
    build_batch_jsonl_file,
    build_gemini_request_payload,
    build_response_schema,
    can_promote_crosschecked_magnitude,
    compare_record_against_truth,
    compute_usage_cost_usd,
    create_batch_job,
    determine_side_mode,
    download_batch_results,
    estimate_run_cost,
    evaluate_batch_output_rows,
    evaluate_safety_guards,
    extract_guard_types,
    extract_prefecture_from_report,
    format_prefecture_hint_block,
    load_prefecture_format_notes,
    merge_side_specific_fields,
    poll_batch_job,
    select_summary_pages,
    should_skip_tier2_for_guard,
    summarize_pilot_results,
    upload_file_resumable,
    verify_single_report,
)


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


def _mock_resp(payload_obj: dict, *, prompt: int = 2000, cand: int = 300, thought: int = 0) -> dict:
    return {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(payload_obj, ensure_ascii=False)}]}}
        ],
        "usageMetadata": {
            "promptTokenCount": prompt,
            "candidatesTokenCount": cand,
            "thoughtsTokenCount": thought,
        },
        "_latency_sec": 0.42,
    }


def _seed_pdf(conn: sqlite3.Connection, uid: int, total_pages: int = 12) -> None:
    now = "2026-12-22T00:00:00Z"
    conn.execute(
        "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
        "VALUES (?, 'R7', '13', 'prefecture', ?, 'regular', 0, 1, ?, ?)",
        (uid, f"G|13|{uid}", now, now),
    )
    conn.execute(
        "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
        "VALUES (?, ?, 1, 1, ?, ?, ?, ?)",
        (uid, uid, f"test_{uid}.pdf", f"hash_{uid}", total_pages, now),
    )


class TestGeminiSummaryVerifier(unittest.TestCase):
    def test_select_summary_pages_multipage_last_and_fallbacks(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_base_db_schema(conn)
        now = "2026-12-22T00:00:00Z"

        # Case 1: standard with multi-page form_05 (p.3, p.4 -> <=3 includes ALL pages) and form_13 (p.6)
        _seed_pdf(conn, 1, total_pages=10)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (1,1,1,2,0,?,'prefecture')",
            (now,),
        )
        for pno in (3, 4):
            conn.execute(
                "INSERT INTO form_05_grant_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind) VALUES (1,1,?, ?,0,?,'detail')",
                (10 + pno, pno, now),
            )
        conn.execute(
            "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at) VALUES (1,1,20,6,0,?)",
            (now,),
        )
        info1 = select_summary_pages(conn, 1)
        self.assertEqual(info1["page_nos"], [2, 3, 4, 6])
        self.assertFalse(info1["form13_missing"])
        self.assertEqual(info1["omitted_forms"], ["その3", "その4", "その6"])

        # Case 1b: >3 pages form_05 -> include [min, max]
        _seed_pdf(conn, 10, total_pages=15)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (10,10,10,2,0,?,'prefecture')",
            (now,),
        )
        for pno in (3, 4, 5, 6):
            conn.execute(
                "INSERT INTO form_05_grant_income (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind) VALUES (10,10,?, ?,0,?,'detail')",
                (100 + pno, pno, now),
            )
        conn.execute(
            "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at) VALUES (10,10,120,8,0,?)",
            (now,),
        )
        self.assertEqual(select_summary_pages(conn, 10)["page_nos"], [2, 3, 6, 8])

        # Case 2: missing form_13 with form_14 starting at p.7 -> fallback before_form14 [5, 6]
        _seed_pdf(conn, 2, total_pages=12)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (2,2,2,2,0,?,'prefecture')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_14_ordinary_expenses (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind) VALUES (2,2,21,7,0,?,'detail')",
            (now,),
        )
        info2 = select_summary_pages(conn, 2)
        self.assertTrue(info2["form13_missing"])
        self.assertEqual(info2["fallback_used"], "before_form14")
        self.assertEqual(info2["page_nos"], [2, 5, 6])

        # Case 3: missing form_13 & form_14, form_15 starting at p.8 -> before_form15 [6, 7]
        _seed_pdf(conn, 3, total_pages=12)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (3,3,3,2,0,?,'prefecture')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_15_political_expenses (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind) VALUES (3,3,31,8,0,?,'detail')",
            (now,),
        )
        info3 = select_summary_pages(conn, 3)
        self.assertEqual(info3["fallback_used"], "before_form15")
        self.assertEqual(info3["page_nos"], [2, 6, 7])

        # Case 4: missing form_13/14/15, form_07 ends at p.5 -> after_last_income [6, 7, 8]
        _seed_pdf(conn, 4, total_pages=12)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (4,4,4,2,0,?,'prefecture')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_07_donations (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, donor_category) VALUES (4,4,41,5,0,?,'detail','individual')",
            (now,),
        )
        info4 = select_summary_pages(conn, 4)
        self.assertEqual(info4["fallback_used"], "after_last_income")
        self.assertEqual(info4["page_nos"], [2, 6, 7, 8])

        # Case 5: no details at all -> mid_window around round(total_pages * 0.50)
        _seed_pdf(conn, 5, total_pages=14)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (5,5,5,2,0,?,'prefecture')",
            (now,),
        )
        info5 = select_summary_pages(conn, 5)
        self.assertEqual(info5["fallback_used"], "mid_window")
        self.assertEqual(info5["page_nos"], [2, 6, 7, 8, 9])

        # Case 6: max_pages guard
        info6 = select_summary_pages(conn, 5, max_pages=3)
        self.assertTrue(info6["exceeded_max_pages"])

        # Case 7: before_form15 yields empty (form_15 misclassified at p.2) -> chains to mid_window!
        _seed_pdf(conn, 7, total_pages=16)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (7,7,7,2,0,?,'national')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_15_political_expenses (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind) VALUES (7,7,71,2,0,?,'detail')",
            (now,),
        )
        info7 = select_summary_pages(conn, 7)
        self.assertEqual(info7["fallback_used"], "mid_window")
        self.assertGreater(len(info7["page_nos"]), 1)

        # Case 8: multi-part PDF with missing form_13 -> multi_part_pdf=True (skips API billing)
        conn.execute(
            "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
            "VALUES (8, 'R7', '00', 'national', 'G|00|8', 'regular', 0, 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
            "VALUES (8, 8, 1, 4, '2025_総務省_テスト（１／４）.pdf', 'hash_8', 50, ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (8,8,8,2,0,?,'national')",
            (now,),
        )
        info8 = select_summary_pages(conn, 8)
        self.assertTrue(info8["multi_part_pdf"])
        self.assertEqual(info8["fallback_used"], "multi_part_pdf")

        # Case 9: gap-free omitted_forms proof when form_02 (p.2) -> form_07 (p.3)
        _seed_pdf(conn, 9, total_pages=6)
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (9,9,9,2,0,?,'prefecture')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_07_donations (report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, donor_category) VALUES (9,9,91,3,0,?,'detail','individual')",
            (now,),
        )
        self.assertEqual(select_summary_pages(conn, 9)["omitted_forms"], ["その3", "その4", "その5", "その6"])

        # Case 10: zero-row form_03/form_06 present only in page_jobs (UID=9408 pattern)
        _seed_pdf(conn, 11, total_pages=10)
        for pno, fno in [(1, 1), (2, 2), (3, 3), (4, 6), (5, 7), (8, 13)]:
            conn.execute(
                "INSERT INTO page_jobs (file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, updated_at) "
                "VALUES (11, ?, ?, 'standard', 'done', 0, 0, ?)",
                (pno, fno, now),
            )
        info11 = select_summary_pages(conn, 11)
        self.assertEqual(info11["page_nos"], [2, 3, 4, 8])
        self.assertEqual(info11["unclassified_pages"], [])
        self.assertEqual(info11["omitted_forms"], ["その4", "その5"])

        # Case 11: multi-part income-only part-1 filename even when misclassified form_13 exists
        conn.execute(
            "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
            "VALUES (12, 'R7', '00', 'national', 'G|00|12', 'regular', 0, 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
            "VALUES (12, 12, 1, 4, '2025_総務省_テスト（１／４）〔表紙、収支の総括表、収入(1)〕.pdf', 'hash_12', 100, ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at) VALUES (12,12,120,4,0,?)",
            (now,),
        )
        info12 = select_summary_pages(conn, 12)
        self.assertTrue(info12["multi_part_pdf"])
        self.assertEqual(info12["fallback_used"], "multi_part_pdf")

        # Case 12: page_jobs ON CONFLICT sync guard protects positive form_no & p.1=1
        guard_sql = """
            INSERT INTO page_jobs(file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, error_message, updated_at)
            VALUES (?, ?, ?, 'standard', 'done', 0, 0, NULL, ?)
            ON CONFLICT(file_id, page_no) DO UPDATE SET
                form_no=CASE
                    WHEN excluded.form_no IS NOT NULL AND excluded.form_no > 0
                         AND NOT (page_jobs.page_no = 1 AND page_jobs.form_no = 1 AND excluded.form_no = 15)
                    THEN excluded.form_no
                    ELSE COALESCE(NULLIF(page_jobs.form_no, 0), excluded.form_no)
                END
        """
        conn.execute(guard_sql, (11, 1, 15, now))  # p.1=1 must NOT be overwritten by 15
        conn.execute(guard_sql, (11, 3, None, now))  # form_no=3 must NOT be overwritten by NULL
        conn.execute(guard_sql, (11, 4, 0, now))  # form_no=6 must NOT be overwritten by 0
        got = dict(conn.execute("SELECT page_no, form_no FROM page_jobs WHERE file_id = 11").fetchall())
        self.assertEqual(got[1], 1)
        self.assertEqual(got[3], 3)
        self.assertEqual(got[4], 6)
        conn.close()

    def test_prefecture_format_notes_dictionary_and_scoped_hint(self) -> None:
        notes = load_prefecture_format_notes()
        by_pref = notes.get("by_prefecture") or {}
        for req in ("東京都", "神奈川県", "千葉県", "大阪府", "福岡県", "総務省"):
            self.assertIn(req, by_pref)
            self.assertGreaterEqual(len(by_pref[req]), 1)

        self.assertEqual(extract_prefecture_from_report("2025_東京都_テスト.pdf"), "東京都")
        self.assertEqual(extract_prefecture_from_report("2025_総務省_テスト.pdf"), "総務省")

        hint = format_prefecture_hint_block("東京都", notes)
        self.assertIn("[自治体様式ヒント: 東京都]", hint)
        self.assertNotIn("神奈川県様式", hint)
        self.assertNotIn("千葉県様式", hint)

        payload = build_gemini_request_payload(
            [(2, "AAAA")],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
            prefecture_hint=hint,
            omitted_forms=["その3", "その4"],
        )
        user_txt = payload["contents"][0]["parts"][0]["text"]
        self.assertIn("[自治体様式ヒント: 東京都]", user_txt)
        self.assertIn("[省略確認]", user_txt)
        self.assertIn("その3・その4", user_txt)
        self.assertIn("source_error_note", payload["generationConfig"]["responseSchema"]["properties"])
        self.assertEqual(payload["generationConfig"]["maxOutputTokens"], 8192)

    def test_source_error_note_propagates_to_verified_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "R7_verified.json"
            applied = apply_passed_to_verified_json(
                [
                    {
                        "report_uid": 77,
                        "source_pdf_name": "err.pdf",
                        "canonical_name": "誤記会",
                        "final_status": "pass",
                        "final_model": "gemini-helium",
                        "source_error_note": "その13小計誤記のため内訳合計を採用",
                        "parsed_nums": _valid_18(),
                    }
                ],
                vpath,
            )
            self.assertEqual(applied, 1)
            data = json.loads(vpath.read_text(encoding="utf-8"))
            self.assertIn("原本注記: その13小計誤記のため内訳合計を採用", data["err.pdf"]["note"])

    def test_build_payload_omits_temperature_and_sets_thinking_and_resolution(self) -> None:
        payload = build_gemini_request_payload(
            [(2, "AAAA"), (5, "BBBB")],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
        )
        gen = payload["generationConfig"]
        self.assertNotIn("temperature", gen)
        self.assertEqual(gen["thinkingConfig"], {"thinkingLevel": "minimal"})
        self.assertEqual(gen["mediaResolution"], "MEDIA_RESOLUTION_MEDIUM")
        self.assertEqual(gen["responseMimeType"], "application/json")
        self.assertTrue(all(k in gen["responseSchema"]["properties"] for k in ALL_18_KEYS))

        # Explicit opt-in temperature
        payload_t = build_gemini_request_payload(
            [(2, "AAAA")],
            thinking_level="low",
            media_resolution="MEDIA_RESOLUTION_HIGH",
            temperature=0.0,
        )
        self.assertEqual(payload_t["generationConfig"]["temperature"], 0.0)

    def test_compute_usage_cost_bills_thoughts_tokens_at_output_rate(self) -> None:
        c = compute_usage_cost_usd(
            "gemini-helium",
            {"promptTokenCount": 1_000_000, "candidatesTokenCount": 200_000, "thoughtsTokenCount": 800_000},
        )
        self.assertEqual(c["billable_output_tokens"], 1_000_000)
        self.assertAlmostEqual(c["cost_usd"], 1.50 + 7.50, places=6)

        with self.assertRaises(ValueError):
            compute_usage_cost_usd("gemini-2.5-flash", {"promptTokenCount": 100})

    def test_safety_guards_identities_all_zero_and_order_of_magnitude(self) -> None:
        ok_rec = _valid_18()
        ok_rec["form_layout"] = "national"
        self.assertEqual(evaluate_safety_guards(ok_rec, {"income_current_year": 500_000, "total_expense": 400_000})["status"], "pass")

        # 1-yen mismatch -> identity_fail
        bad_id = dict(ok_rec)
        bad_id["political_expense_total"] += 1
        self.assertEqual(evaluate_safety_guards(bad_id)["status"], "identity_fail")

        # All-zero -> guard_reject
        zeros = {k: 0 for k in ALL_18_KEYS}
        zeros["form_layout"] = "other"
        gz = evaluate_safety_guards(zeros, {"income_current_year": 0, "total_expense": 0})
        self.assertEqual(gz["status"], "guard_reject")
        self.assertTrue(any("all_zero_guard" in e for e in gz["guard_errors"]))

        # Extreme 10x+ order-of-magnitude diff >= 1M -> guard_reject
        big = {k: 0 for k in ALL_18_KEYS}
        big.update({
            "income_current_year": 50_000_000,
            "income_total": 50_000_000,
            "dues_amount": 50_000_000,
            "expenditure_total": 400_000,
            "ordinary_expense_total": 400_000,
            "carried_over_next": 49_600_000,
            "form_layout": "national",
        })
        gm = evaluate_safety_guards(big, {"income_current_year": 500_000, "total_expense": 400_000})
        self.assertEqual(gm["status"], "guard_reject")
        self.assertTrue(any("order_of_magnitude_guard" in e for e in gm["guard_errors"]))

        # One-side zero vs positive DB -> guard_reject
        go = dict(ok_rec)
        go["income_current_year"] = 0
        go["dues_amount"] = 0
        go["donation_individual"] = 0
        go["donation_corp"] = 0
        go["donation_political_org"] = 0
        go["donation_subtotal"] = 0
        go["donation_total"] = 0
        go["grant_income_total"] = 0
        go["income_total"] = go["carried_over_prev"]
        go["carried_over_next"] = 0
        go["expenditure_total"] = go["carried_over_prev"]
        go["ordinary_expense_total"] = go["carried_over_prev"]
        go["political_expense_total"] = 0
        g_zero_vs_pos = evaluate_safety_guards(go, {"income_current_year": 500_000, "total_expense": 100_000})
        self.assertEqual(g_zero_vs_pos["status"], "guard_reject")

    def test_verify_single_report_direct_tier2_escalation_without_shortfall_hint(self) -> None:
        calls: list[tuple[str, dict]] = []

        def fake_call_pass_t1(api_key, model, payload, client=None):
            calls.append((model, payload))
            obj = dict(_valid_18(), form_layout="national", org_name_detected="テスト会", confidence_notes="")
            return _mock_resp(obj, prompt=1500, cand=250, thought=0)

        t1 = PILOT_CONFIGS["A"]
        t2 = {"model": "gemini-helium", "thinking_level": "medium", "media_resolution": "MEDIA_RESOLUTION_HIGH"}
        r_pass = verify_single_report(
            report_meta={"report_uid": 10, "source_pdf_name": "a.pdf", "canonical_name": "テスト会"},
            images_b64=[(2, "AAAA")],
            api_key="dummy",
            tier1_cfg=t1,
            tier2_cfg=t2,
            call_fn=fake_call_pass_t1,
        )
        self.assertEqual(r_pass["final_status"], "pass")
        self.assertEqual(r_pass["final_tier"], "tier1")
        self.assertEqual(len(calls), 1)

        # Tier 1 fails identity -> escalates directly to Tier 2 (HIGH) with NO yen shortfall hint
        calls.clear()

        def fake_call_escalate(api_key, model, payload, client=None):
            calls.append((model, payload))
            obj = dict(_valid_18(), form_layout="national", org_name_detected="テスト会", confidence_notes="")
            if len(calls) == 1:
                obj["political_expense_total"] = 999  # force identity_fail (shortfall = 249,001)
                return _mock_resp(obj, prompt=1500, cand=250, thought=0)
            return _mock_resp(obj, prompt=3000, cand=280, thought=700)

        r_esc = verify_single_report(
            report_meta={"report_uid": 11, "source_pdf_name": "b.pdf", "canonical_name": "テスト会"},
            images_b64=[(2, "AAAA")],
            api_key="dummy",
            tier1_cfg=t1,
            tier2_cfg=t2,
            call_fn=fake_call_escalate,
        )
        self.assertEqual(r_esc["final_status"], "pass")
        self.assertEqual(r_esc["final_tier"], "tier2")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "gemini-helium")
        self.assertEqual(calls[1][1]["generationConfig"]["mediaResolution"], "MEDIA_RESOLUTION_HIGH")
        serialized_t2 = json.dumps(calls[1][1], ensure_ascii=False)
        user_t2 = json.dumps(calls[1][1]["contents"], ensure_ascii=False)
        self.assertNotIn("249,001", serialized_t2)
        self.assertNotIn("249001", serialized_t2)
        self.assertNotIn("不一致", user_t2)

    def test_pilot_detects_uv_and_klm_swaps(self) -> None:
        truth = _valid_18()
        swapped = dict(truth)
        swapped["ordinary_expense_total"] = truth["political_expense_total"]
        swapped["political_expense_total"] = truth["ordinary_expense_total"]
        swapped["donation_individual"] = truth["donation_corp"]
        swapped["donation_corp"] = truth["donation_individual"]

        cmp = compare_record_against_truth(swapped, truth)
        self.assertFalse(cmp["exact_all18"])
        self.assertTrue(cmp["uv_swap"])
        self.assertTrue(cmp["klm_swap"])

        sm = summarize_pilot_results(
            "A",
            PILOT_CONFIGS["A"],
            [{"report_uid": 1, "final_status": "pass", "parsed_nums": swapped, "total_cost_usd": 0.002, "attempts": [{"prompt_tokens": 1000, "candidates_tokens": 200, "thoughts_tokens": 50}]}],
            {1: truth},
        )
        self.assertEqual(sm["silent_mismatch_count"], 1)
        self.assertEqual(sm["uv_swap_count"], 1)
        self.assertEqual(sm["klm_swap_count"], 1)
        self.assertEqual(sm["avg_thoughts_tokens"], 50.0)

    def test_apply_passed_atomic_and_preserves_existing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "R7_verified.json"
            vpath.write_text(json.dumps({"existing.pdf": {"report_uid": 1, "name": "既存"}}, ensure_ascii=False), encoding="utf-8")
            applied = apply_passed_to_verified_json(
                [
                    {
                        "report_uid": 42,
                        "source_pdf_name": "new.pdf",
                        "canonical_name": "新規会",
                        "final_status": "pass",
                        "final_model": "gemini-3.5-flash-lite",
                        "parsed_nums": _valid_18(),
                    },
                    {
                        "report_uid": 43,
                        "source_pdf_name": "bad.pdf",
                        "canonical_name": "NG会",
                        "final_status": "identity_fail",
                        "final_model": "gemini-helium",
                        "parsed_nums": _valid_18(),
                    },
                ],
                vpath,
            )
            self.assertEqual(applied, 1)
            data = json.loads(vpath.read_text(encoding="utf-8"))
            self.assertIn("existing.pdf", data)
            self.assertIn("new.pdf", data)
            self.assertNotIn("bad.pdf", data)
            self.assertIn("gemini-3.5-flash-lite", data["new.pdf"]["note"])

    def test_estimate_run_cost_offline(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_base_db_schema(conn)
        _seed_pdf(conn, 1, total_pages=10)
        now = "2026-12-22T00:00:00Z"
        conn.execute(
            "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) VALUES (1,1,1,2,0,?,'national')",
            (now,),
        )
        conn.execute(
            "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at) VALUES (1,1,2,5,0,?)",
            (now,),
        )
        est = estimate_run_cost([{"report_uid": 1}], conn)
        self.assertEqual(est["target_count"], 1)
        self.assertEqual(est["total_pages"], 2)
        self.assertGreater(est["est_total_cost_usd"], 0.0)
        self.assertLess(est["est_total_cost_usd"], 0.05)
        conn.close()

    def test_select_summary_pages_excludes_known_non13_and_side_specific(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_base_db_schema(conn)
        now = "2026-12-23T00:00:00Z"

        # Case A: form_13 missing, page_jobs classifies p.5..p.7 as form_07/17/20, p.8 as form_14, p.4 unclassified
        _seed_pdf(conn, 20, total_pages=10)
        for pno, fno in [(1, 1), (2, 2), (3, 5), (5, 7), (6, 17), (7, 20), (8, 14)]:
            conn.execute(
                "INSERT INTO page_jobs (file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, updated_at) "
                "VALUES (20, ?, ?, 'standard', 'done', 0, 0, ?)",
                (pno, fno, now),
            )
        info_full = select_summary_pages(conn, 20, side_mode="full")
        # p.5 (form_07), p.6 (form_17), p.7 (form_20) must NOT leak into form_13 fallback;
        # unclassified p.4 IS kept as a candidate via mid_window.
        self.assertEqual(info_full["page_nos"], [2, 3, 4])
        self.assertNotIn(6, info_full["page_nos"])
        self.assertNotIn(7, info_full["page_nos"])

        # Once p.4 is also classified as form_07, zero non-13 pages leak into fallback.
        conn.execute(
            "INSERT INTO page_jobs (file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, updated_at) "
            "VALUES (20, 4, 7, 'standard', 'done', 0, 0, ?)",
            (now,),
        )
        info_full2 = select_summary_pages(conn, 20, side_mode="full")
        self.assertEqual(info_full2["page_nos"], [2, 3])
        self.assertEqual(info_full2["fallback_used"], "")

        # Case B: inc_only skips form_13 and form_13 fallback
        _seed_pdf(conn, 21, total_pages=10)
        for pno, fno in [(1, 1), (2, 2), (3, 5), (4, 6), (8, 13)]:
            conn.execute(
                "INSERT INTO page_jobs (file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, updated_at) "
                "VALUES (21, ?, ?, 'standard', 'done', 0, 0, ?)",
                (pno, fno, now),
            )
        info_inc = select_summary_pages(conn, 21, side_mode="inc_only")
        self.assertEqual(info_inc["page_nos"], [2, 3, 4])
        self.assertEqual(info_inc["side_mode"], "inc_only")
        self.assertFalse(info_inc["form13_missing"])

        # Case C: exp_only skips form_03..06 and keeps omitted_forms=[]
        info_exp = select_summary_pages(conn, 21, side_mode="exp_only")
        self.assertEqual(info_exp["page_nos"], [2, 8])
        self.assertEqual(info_exp["omitted_forms"], [])
        self.assertEqual(info_exp["side_mode"], "exp_only")

        # Estimate with batch_mode=True & side_specific=True verifies 50% discount & page savings
        targets = [{
            "report_uid": 21,
            "db_context": {
                "income_current_year": 500_000,
                "total_expense": 400_000,
                "inc_diff": 120_000,
                "exp_diff": 0,
                "ordinary_expense_total": 150_000,
                "political_expense_total": 250_000,
                "business_income_total": 0,
                "loan_income_total": 0,
                "grant_income_total": 100_000,
                "other_income_total": 0,
            },
        }]
        est_std = estimate_run_cost(targets, conn, batch_mode=False, side_specific=False)
        est_bat = estimate_run_cost(targets, conn, batch_mode=True, side_specific=True)
        self.assertEqual(est_std["total_pages"], 4)
        self.assertEqual(est_bat["total_pages"], 3)
        self.assertEqual(est_bat["full_pages_total"], 4)
        self.assertEqual(est_bat["side_mode_counts"]["inc_only"], 1)
        self.assertTrue(est_bat["batch_mode"])
        self.assertLess(est_bat["est_total_cost_usd"], est_std["est_total_cost_usd"] * 0.55)
        conn.close()

    def test_side_specific_merge_and_identity_guards(self) -> None:
        db_ctx = {
            "income_current_year": 500_000,
            "total_expense": 400_000,
            "inc_diff": 150_000,
            "exp_diff": 0,
            "ordinary_expense_total": 150_000,
            "political_expense_total": 250_000,
            "business_income_total": 0,
            "loan_income_total": 0,
            "grant_income_total": 100_000,
            "other_income_total": 0,
        }
        sm, known = determine_side_mode(db_ctx, enable_side_specific=True)
        self.assertEqual(sm, "inc_only")
        self.assertEqual(known, {"ordinary_expense_total": 150_000, "political_expense_total": 250_000})

        # Pass when Gemini H matches DB U + V
        parsed = _valid_18()
        parsed["ordinary_expense_total"] = None
        parsed["political_expense_total"] = None
        parsed["form_layout"] = "national"
        merged = merge_side_specific_fields(parsed, known, side_mode="inc_only")
        self.assertEqual(evaluate_safety_guards(merged, db_ctx)["status"], "pass")

        # Fail when Gemini H differs from DB U + V (zero silent corruption)
        parsed_bad = dict(parsed)
        parsed_bad["expenditure_total"] = 410_000
        parsed_bad["carried_over_next"] = 190_000
        merged_bad = merge_side_specific_fields(parsed_bad, known, side_mode="inc_only")
        self.assertEqual(evaluate_safety_guards(merged_bad, db_ctx)["status"], "identity_fail")

        # Preserve Gemini's directly-read U/V on tokyo_org layout
        parsed_tokyo = _valid_18()
        parsed_tokyo["form_layout"] = "tokyo_org"
        parsed_tokyo["ordinary_expense_total"] = 160_000
        parsed_tokyo["political_expense_total"] = 240_000
        merged_tokyo = merge_side_specific_fields(parsed_tokyo, known, side_mode="inc_only")
        self.assertEqual(merged_tokyo["ordinary_expense_total"], 160_000)
        self.assertEqual(merged_tokyo["political_expense_total"], 240_000)

        # exp_only merge passes when income identity holds, fails otherwise
        db_ctx_exp = dict(db_ctx, inc_diff=0, exp_diff=50_000)
        sm2, known2 = determine_side_mode(db_ctx_exp, enable_side_specific=True)
        self.assertEqual(sm2, "exp_only")
        p_exp = _valid_18()
        p_exp["grant_income_total"] = None
        p_exp["business_income_total"] = None
        p_exp["loan_income_total"] = None
        p_exp["other_income_total"] = None
        self.assertEqual(evaluate_safety_guards(merge_side_specific_fields(p_exp, known2, side_mode="exp_only"), db_ctx_exp)["status"], "pass")
        p_exp_bad = dict(p_exp, dues_amount=60_000)
        self.assertEqual(evaluate_safety_guards(merge_side_specific_fields(p_exp_bad, known2, side_mode="exp_only"), db_ctx_exp)["status"], "identity_fail")

    def test_batch_api_helpers_with_mock_client(self) -> None:
        class _FakeResp:
            def __init__(self, status_code: int, json_data=None, text: str = "", headers=None):
                self.status_code = status_code
                self._json = json_data
                self.text = text
                self.headers = headers or {}

            def json(self):
                return self._json

        class _FakeClient:
            def __init__(self):
                self.posts = []
                self.gets = []
                self.poll_count = 0

            def post(self, url, headers=None, json=None, content=None, timeout=None):
                self.posts.append((url, headers or {}, json, content))
                if "upload/v1beta/files" in url:
                    return _FakeResp(200, {}, headers={"X-Goog-Upload-URL": "https://upload.example/session1"})
                if url == "https://upload.example/session1":
                    return _FakeResp(200, {"file": {"name": "files/in123"}})
                if ":batchGenerateContent" in url:
                    return _FakeResp(200, {"name": "batches/b999", "metadata": {"state": "JOB_STATE_PENDING"}})
                raise AssertionError(f"Unexpected POST {url}")

            def get(self, url, headers=None, timeout=None):
                self.gets.append(url)
                if "/batches/b999" in url:
                    self.poll_count += 1
                    if self.poll_count < 2:
                        return _FakeResp(200, {"name": "batches/b999", "metadata": {"state": "JOB_STATE_RUNNING"}})
                    return _FakeResp(200, {
                        "name": "batches/b999",
                        "metadata": {"state": "JOB_STATE_SUCCEEDED"},
                        "response": {"responsesFile": "files/out456"},
                    })
                if "download/v1beta/files/out456:download" in url:
                    p_ok = _valid_18()
                    p_ok["ordinary_expense_total"] = None
                    p_ok["political_expense_total"] = None
                    p_ok["form_layout"] = "national"
                    line1 = json.dumps({
                        "key": "uid_101",
                        "response": _mock_resp(p_ok, prompt=4000, cand=300, thought=500),
                    }, ensure_ascii=False)
                    line2 = json.dumps({
                        "key": "uid_102",
                        "error": {"code": 3, "message": "bad image"},
                    })
                    return _FakeResp(200, text=line1 + "\n" + line2 + "\n")
                raise AssertionError(f"Unexpected GET {url}")

        with tempfile.TemporaryDirectory() as td:
            in_jsonl = Path(td) / "batch_in.jsonl"
            out_jsonl = Path(td) / "batch_out.jsonl"
            stats = build_batch_jsonl_file(
                [
                    {"key": "uid_101", "request": build_gemini_request_payload([(2, "AA==")], thinking_level="minimal", media_resolution="MEDIA_RESOLUTION_MEDIUM", side_mode="inc_only")},
                    {"key": "uid_102", "request": build_gemini_request_payload([(2, "BB==")], thinking_level="minimal", media_resolution="MEDIA_RESOLUTION_MEDIUM")},
                ],
                in_jsonl,
            )
            self.assertEqual(stats["line_count"], 2)

            fc = _FakeClient()
            fname = upload_file_resumable("k", in_jsonl, display_name="test", client=fc)
            self.assertEqual(fname, "files/in123")
            job = create_batch_job("k", "gemini-helium", fname, display_name="test", client=fc)
            self.assertEqual(job["name"], "batches/b999")
            # Confirm upload headers & batchCreate payload
            self.assertEqual(fc.posts[0][1]["X-Goog-Upload-Command"], "start")
            self.assertEqual(fc.posts[1][1]["X-Goog-Upload-Command"], "upload, finalize")
            self.assertEqual(fc.posts[2][2]["batch"]["inputConfig"]["fileName"], "files/in123")

            final_st = poll_batch_job("k", "batches/b999", client=fc, poll_interval_sec=0.0, sleep_fn=lambda _: None)
            self.assertEqual(fc.poll_count, 2)
            rows = download_batch_results("k", final_st, output_path=out_jsonl, client=fc)
            self.assertEqual(len(rows), 2)
            self.assertTrue(out_jsonl.is_file())

            meta_by_key = {
                "uid_101": {
                    "report_uid": 101,
                    "report_meta": {"report_uid": 101, "org_unique_entity_id": "E1", "source_pdf_name": "a.pdf", "canonical_name": "A会", "db_context": {"income_current_year": 500_000, "total_expense": 400_000}},
                    "side_mode": "inc_only",
                    "db_known_fields": {"ordinary_expense_total": 150_000, "political_expense_total": 250_000},
                    "page_nos": [2, 3],
                },
                "uid_102": {
                    "report_uid": 102,
                    "report_meta": {"report_uid": 102, "org_unique_entity_id": "E2", "source_pdf_name": "b.pdf", "canonical_name": "B会"},
                    "side_mode": "full",
                    "db_known_fields": {},
                    "page_nos": [2],
                },
                "uid_103": {
                    "report_uid": 103,
                    "report_meta": {"report_uid": 103, "org_unique_entity_id": "E3", "source_pdf_name": "c.pdf", "canonical_name": "C会"},
                    "side_mode": "full",
                    "db_known_fields": {},
                    "page_nos": [2],
                },
            }
            evaluated = evaluate_batch_output_rows(
                rows, meta_by_key,
                model="gemini-helium", tier_name="tier1",
                thinking_level="minimal", media_resolution="MEDIA_RESOLUTION_MEDIUM",
            )
            self.assertEqual(evaluated[101]["final_status"], "pass")
            # 50% Batch discount: (4000 * 1.50 + 800 * 7.50) * 0.5 / 1e6 = 0.006
            self.assertAlmostEqual(evaluated[101]["total_cost_usd"], 0.006, places=6)
            self.assertEqual(evaluated[102]["final_status"], "parse_fail")
            self.assertIn("batch_row_error:bad image", evaluated[102]["guard_errors"][0])
            self.assertEqual(evaluated[103]["final_status"], "parse_fail")
            self.assertEqual(evaluated[103]["guard_errors"], ["missing_from_batch_output"])

    def test_option_a_guard_types_tier2_skip_and_crosscheck_promotion(self) -> None:
        # 1. guard_types populated accurately for all 3 guard categories
        zero_obj = {k: 0 for k in ALL_18_KEYS}
        v_zero = evaluate_safety_guards(zero_obj, {"income_current_year": 100_000, "total_expense": 50_000})
        self.assertEqual(v_zero["status"], "guard_reject")
        self.assertEqual(set(v_zero["guard_types"]), {"all_zero", "zero_vs_positive_db"})
        self.assertTrue(should_skip_tier2_for_guard(v_zero["status"], v_zero["guard_errors"], v_zero["guard_types"]))

        # Legacy string inference fallback (backward compatible with Drop 140 JSONL)
        self.assertEqual(extract_guard_types(["order_of_magnitude_guard:income_current_year_zero_vs_db_124384"]), ["zero_vs_positive_db"])
        self.assertEqual(extract_guard_types(["order_of_magnitude_guard:income_current_year_ext_2487600_vs_db_248760_ratio_10.0x"]), ["magnitude_ratio"])
        self.assertFalse(should_skip_tier2_for_guard("guard_reject", ["order_of_magnitude_guard:income_current_year_ext_2487600_vs_db_248760_ratio_10.0x"]))

        # 2. verify_single_report skips Tier 2 on all_zero & zero_vs_positive_db
        call_n = {"n": 0}

        def _fake_zero_call(api_key, model, payload, client=None):
            call_n["n"] += 1
            return _mock_resp({**zero_obj, "form_layout": "national"})

        rec_zero = verify_single_report(
            report_meta={"report_uid": 501, "source_pdf_name": "z.pdf", "canonical_name": "Z会", "db_context": {"income_current_year": 111_111, "total_expense": 0}},
            images_b64=[(2, "AA==")],
            api_key="k",
            tier1_cfg=PILOT_CONFIGS["C"],
            tier2_cfg={"model": "gemini-helium", "thinking_level": "high", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            call_fn=_fake_zero_call,
        )
        self.assertEqual(call_n["n"], 1)
        self.assertEqual(rec_zero["final_status"], "guard_reject")
        self.assertFalse(rec_zero["guard_promoted"])

        # 3. verify_single_report promotes magnitude_ratio when Tier 1 & Tier 2 match on all 18 fields
        mag_nums = _valid_18()
        mag_nums.update({
            "income_current_year": 5_000_000,
            "income_total": 5_100_000,
            "carried_over_next": 4_700_000,
            "donation_individual": 4_700_000,
            "donation_subtotal": 4_850_000,
            "donation_total": 4_850_000,
        })
        mag_db = {"income_current_year": 500_000, "total_expense": 400_000}

        def _fake_mag_match(api_key, model, payload, client=None):
            return _mock_resp({**mag_nums, "form_layout": "national"})

        rec_prom = verify_single_report(
            report_meta={"report_uid": 502, "source_pdf_name": "m.pdf", "canonical_name": "M会", "db_context": mag_db},
            images_b64=[(2, "AA==")],
            api_key="k",
            tier1_cfg=PILOT_CONFIGS["C"],
            tier2_cfg={"model": "gemini-helium", "thinking_level": "high", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            call_fn=_fake_mag_match,
        )
        self.assertEqual(len(rec_prom["attempts"]), 2)
        self.assertEqual(rec_prom["final_status"], "pass")
        self.assertTrue(rec_prom["guard_promoted"])

        # Verify note in R7_verified.json records the promotion
        with tempfile.TemporaryDirectory() as td:
            vp = Path(td) / "R7_verified.json"
            self.assertEqual(apply_passed_to_verified_json([rec_prom], vp), 1)
            self.assertIn("2段階独立一致昇格(magnitude_ratio)", json.loads(vp.read_text(encoding="utf-8"))["m.pdf"]["note"])

        # 4. Reject promotion when even 1 field differs between Tier 1 & Tier 2
        mag_diff = dict(mag_nums, donation_individual=4_699_999, donation_corp=100_001)
        seq = iter([mag_nums, mag_diff])

        def _fake_mag_diff(api_key, model, payload, client=None):
            return _mock_resp({**next(seq), "form_layout": "national"})

        rec_rej = verify_single_report(
            report_meta={"report_uid": 503, "source_pdf_name": "d.pdf", "canonical_name": "D会", "db_context": mag_db},
            images_b64=[(2, "AA==")],
            api_key="k",
            tier1_cfg=PILOT_CONFIGS["C"],
            tier2_cfg={"model": "gemini-helium", "thinking_level": "high", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            call_fn=_fake_mag_diff,
        )
        self.assertEqual(rec_rej["final_status"], "guard_reject")
        self.assertFalse(rec_rej["guard_promoted"])

        # 5. Batch evaluate_batch_output_rows Option-A promotion check
        prior = {
            504: {
                "report_uid": 504,
                "final_status": "guard_reject",
                "parsed_nums": mag_nums,
                "guard_errors": ["order_of_magnitude_guard:income_current_year_ext_5000000_vs_db_500000_ratio_10.0x"],
                "guard_types": ["magnitude_ratio"],
                "total_cost_usd": 0.005,
                "attempts": [{"tier": "tier1", "cost_usd": 0.005}],
            },
            505: {
                "report_uid": 505,
                "final_status": "guard_reject",
                "parsed_nums": zero_obj,
                "guard_errors": ["all_zero_guard:income_total==0_and_expenditure_total==0"],
                "guard_types": ["all_zero"],
                "total_cost_usd": 0.005,
                "attempts": [{"tier": "tier1", "cost_usd": 0.005}],
            },
        }
        meta_by_key = {
            "uid_504": {"report_uid": 504, "report_meta": {"report_uid": 504, "source_pdf_name": "p504.pdf", "canonical_name": "P504", "db_context": mag_db}, "side_mode": "full", "db_known_fields": {}, "page_nos": [2]},
            "uid_505": {"report_uid": 505, "report_meta": {"report_uid": 505, "source_pdf_name": "p505.pdf", "canonical_name": "P505", "db_context": mag_db}, "side_mode": "full", "db_known_fields": {}, "page_nos": [2]},
        }
        batch_eval = evaluate_batch_output_rows(
            [
                {"key": "uid_504", "response": _mock_resp({**mag_nums, "form_layout": "national"})},
                {"key": "uid_505", "response": _mock_resp({**zero_obj, "form_layout": "national"})},
            ],
            meta_by_key,
            model="gemini-helium",
            tier_name="tier2",
            thinking_level="high",
            media_resolution="MEDIA_RESOLUTION_HIGH",
            prior_records_by_uid=prior,
        )
        self.assertEqual(batch_eval[504]["final_status"], "pass")
        self.assertTrue(batch_eval[504]["guard_promoted"])
        self.assertEqual(batch_eval[505]["final_status"], "guard_reject")
        self.assertFalse(batch_eval[505]["guard_promoted"])
        self.assertFalse(can_promote_crosschecked_magnitude(
            zero_obj, zero_obj,
            tier1_status="guard_reject", tier2_status="guard_reject",
            tier1_guard_errors=["all_zero_guard:x"], tier2_guard_errors=["all_zero_guard:x"],
        ))

    def test_sop_v2_output_contract_schema_and_status_guards(self) -> None:
        # 1. Schema preserves ALL_18_KEYS and adds optional status, source_pages, checks without additionalProperties.
        schema = build_response_schema()
        self.assertNotIn("additionalProperties", schema)
        props = schema["properties"]
        for key in ALL_18_KEYS:
            self.assertIn(key, props)
            self.assertIn(key, schema["required"])
        self.assertEqual(
            props["status"]["enum"],
            ["ok", "source_error_corrected", "needs_part2", "unreadable"],
        )
        self.assertTrue(props["status"]["nullable"])
        self.assertEqual(
            set(props["source_pages"]["properties"].keys()),
            {"sono2", "sono3", "sono4", "sono5", "sono6", "sono13"},
        )
        self.assertNotIn("additionalProperties", props["source_pages"])
        self.assertEqual(
            set(props["checks"]["properties"].keys()),
            {"E+F=G", "G-H=I", "K+L+M=N", "N+O=P", "F=J+P+Q+R+S+T", "U+V=H"},
        )
        self.assertNotIn("additionalProperties", props["checks"])

        # 2. evaluate_safety_guards rejects needs_part2 / unreadable even if all 18 pass 6 identities.
        nums = _valid_18()
        db_ctx = {"income_current_year": 500_000, "total_expense": 400_000}

        for ok_status in ("ok", "source_error_corrected", None, ""):
            v = evaluate_safety_guards({**nums, "status": ok_status}, db_ctx)
            self.assertEqual(v["status"], "pass", f"status={ok_status!r} should pass")

        v_p2 = evaluate_safety_guards({**nums, "status": "needs_part2"}, db_ctx)
        self.assertEqual(v_p2["status"], "guard_reject")
        self.assertIn("model_status_guard:needs_part2", v_p2["guard_errors"])
        self.assertIn("model_status_needs_part2", v_p2["guard_types"])

        v_un = evaluate_safety_guards({**nums, "status": "unreadable"}, db_ctx)
        self.assertEqual(v_un["status"], "guard_reject")
        self.assertIn("model_status_guard:unreadable", v_un["guard_errors"])
        self.assertIn("model_status_unreadable", v_un["guard_types"])

        # 3. Legacy string inference and Tier 2 skip policy.
        self.assertEqual(
            extract_guard_types(["model_status_guard:needs_part2"]),
            ["model_status_needs_part2"],
        )
        self.assertEqual(
            extract_guard_types(["model_status_guard:unreadable"]),
            ["model_status_unreadable"],
        )
        self.assertTrue(
            should_skip_tier2_for_guard("guard_reject", ["model_status_guard:needs_part2"])
        )
        self.assertFalse(
            should_skip_tier2_for_guard("guard_reject", ["model_status_guard:unreadable"])
        )

        # 4. verify_single_report skips Tier 2 on needs_part2 and preserves model_status + source_pages.
        calls = []
        src_pages = {"sono2": 2, "sono3": None, "sono4": None, "sono5": 3, "sono6": None, "sono13": None}

        def _fake_p2(api_key, model, payload, client=None):
            calls.append(model)
            return _mock_resp({
                **nums,
                "form_layout": "national",
                "status": "needs_part2",
                "source_pages": src_pages,
            })

        rec_p2 = verify_single_report(
            report_meta={"report_uid": 601, "source_pdf_name": "p601.pdf", "canonical_name": "P601", "db_context": db_ctx},
            images_b64=[(2, "AA==")],
            api_key="k",
            tier1_cfg=PILOT_CONFIGS["A"],
            tier2_cfg={"model": "gemini-helium", "thinking_level": "medium", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            call_fn=_fake_p2,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(rec_p2["final_status"], "guard_reject")
        self.assertEqual(rec_p2["model_status"], "needs_part2")
        self.assertEqual(rec_p2["source_pages"], src_pages)
        self.assertEqual(rec_p2["attempts"][0]["model_status"], "needs_part2")
        self.assertEqual(rec_p2["attempts"][0]["source_pages"], src_pages)

        # 5. verify_single_report escalates to Tier 2 on unreadable.
        un_calls = []
        un_seq = iter([
            {**nums, "form_layout": "national", "status": "unreadable", "source_pages": {"sono2": 2, "sono13": None}},
            {**nums, "form_layout": "national", "status": "ok", "source_pages": {"sono2": 2, "sono13": 5}},
        ])

        def _fake_un(api_key, model, payload, client=None):
            un_calls.append(model)
            return _mock_resp(next(un_seq))

        rec_un = verify_single_report(
            report_meta={"report_uid": 602, "source_pdf_name": "p602.pdf", "canonical_name": "P602", "db_context": db_ctx},
            images_b64=[(2, "AA==")],
            api_key="k",
            tier1_cfg=PILOT_CONFIGS["A"],
            tier2_cfg={"model": "gemini-helium", "thinking_level": "medium", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
            call_fn=_fake_un,
        )
        self.assertEqual(len(un_calls), 2)
        self.assertEqual(rec_un["final_status"], "pass")
        self.assertEqual(rec_un["model_status"], "ok")
        self.assertEqual(rec_un["source_pages"], {"sono2": 2, "sono13": 5})

        # 6. evaluate_batch_output_rows preserves model_status + source_pages.
        batch_out = evaluate_batch_output_rows(
            [{
                "key": "uid_603",
                "response": _mock_resp({
                    **nums,
                    "form_layout": "national",
                    "status": "source_error_corrected",
                    "source_pages": {"sono2": 2, "sono13": 6},
                }),
            }],
            {
                "uid_603": {
                    "report_uid": 603,
                    "report_meta": {"report_uid": 603, "source_pdf_name": "p603.pdf", "canonical_name": "P603", "db_context": db_ctx},
                    "side_mode": "full",
                    "db_known_fields": {},
                    "page_nos": [2, 6],
                },
                "uid_604": {
                    "report_uid": 604,
                    "report_meta": {"report_uid": 604, "source_pdf_name": "p604.pdf", "canonical_name": "P604", "db_context": db_ctx},
                    "side_mode": "full",
                    "db_known_fields": {},
                    "page_nos": [2],
                },
            },
            model="gemini-3.5-flash-lite",
            tier_name="tier1",
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
        )
        self.assertEqual(batch_out[603]["final_status"], "pass")
        self.assertEqual(batch_out[603]["model_status"], "source_error_corrected")
        self.assertEqual(batch_out[603]["source_pages"], {"sono2": 2, "sono13": 6})
        self.assertEqual(batch_out[604]["model_status"], "")
        self.assertIsNone(batch_out[604]["source_pages"])

    def test_prefecture_format_notes_includes_new_description_entries(self) -> None:
        notes = load_prefecture_format_notes()
        self.assertGreaterEqual(int(notes.get("total_entries") or 0), 95)
        by_pref = notes.get("by_prefecture") or {}
        aomori_keys = {e.get("key") for e in by_pref.get("青森県") or []}
        kagoshima_keys = {e.get("key") for e in by_pref.get("鹿児島県") or []}
        toyama_keys = {e.get("key") for e in by_pref.get("富山県") or []}
        osaka_keys = {e.get("key") for e in by_pref.get("大阪府") or []}
        chiba_keys = {e.get("key") for e in by_pref.get("千葉県") or []}
        tokushima_keys = {e.get("key") for e in by_pref.get("徳島県") or []}
        self.assertIn("aomori_format_print", aomori_keys)
        self.assertIn("kagoshima_format_14_print", kagoshima_keys)
        self.assertIn("toyama_print_format", toyama_keys)
        self.assertIn("osaka_online_print_format", osaka_keys)
        self.assertIn("chiba_print_format_nocode", chiba_keys)
        self.assertIn("tokushima_dot_format", tokushima_keys)

    def test_select_targets_filters_by_org_category(self) -> None:
        import argparse
        from scripts.verify_reports_gemini import _select_targets

        conn = sqlite3.connect(":memory:")
        conn.executescript("""
            CREATE TABLE entities (unique_entity_id TEXT PRIMARY KEY, canonical_name TEXT, prefecture TEXT);
            CREATE TABLE organizations (
                unique_entity_id TEXT PRIMARY KEY,
                org_category TEXT,
                is_fund_management_org INTEGER,
                is_diet_member_related_org INTEGER
            );
            CREATE TABLE reports (
                report_uid INTEGER PRIMARY KEY,
                org_unique_entity_id TEXT,
                source_pdf_name TEXT,
                pdf_url TEXT,
                income_current_year INTEGER,
                dues_amount INTEGER,
                donation_individual INTEGER,
                donation_corp INTEGER,
                donation_political_org INTEGER,
                donation_anonymous INTEGER,
                business_income_total INTEGER,
                loan_income_total INTEGER,
                grant_income_total INTEGER,
                other_income_total INTEGER,
                total_expense INTEGER,
                ordinary_expense_total INTEGER,
                political_expense_total INTEGER
            );
            INSERT INTO entities VALUES ('E1', 'Branch 1', '東京都'), ('E2', 'Other 1', '大阪府');
            INSERT INTO organizations VALUES ('E1', '政党の支部', 0, 0), ('E2', 'その他の政治団体', 0, 0);
            INSERT INTO reports VALUES
                (1, 'E1', 'b1.pdf', 'http://ex/1', 1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 500, 0),
                (2, 'E2', 'o1.pdf', 'http://ex/2', 2000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 500, 0);
        """)
        args = argparse.Namespace(
            uids="",
            exclude_verified=False,
            fund_management_only=False,
            diet_related_only=False,
            org_category="政党の支部",
            min_diff=1,
            max_diff=None,
            limit=0,
        )
        with tempfile.TemporaryDirectory() as td:
            res = _select_targets(conn, Path(td) / "missing.json", args)
        self.assertEqual([r["report_uid"] for r in res], [1])
        self.assertEqual(res[0]["canonical_name"], "Branch 1")

    def test_parse_gemini_json_response_handles_huge_integer_value_error(self) -> None:
        from pipeline.gemini_summary_verifier import parse_gemini_json_response

        huge = "9" * 6000
        resp = {
            "candidates": [
                {"content": {"parts": [{"text": '{"income_total": ' + huge + '}'}]}}
            ]
        }
        obj, err = parse_gemini_json_response(resp)
        self.assertIsNone(obj)
        self.assertTrue(err.startswith("json_decode_error:"))
        self.assertIn("4300", err)


if __name__ == "__main__":
    unittest.main()
