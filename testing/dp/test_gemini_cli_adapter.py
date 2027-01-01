# -*- coding: utf-8 -*-
"""100% offline unit tests for pipeline/gemini_cli_adapter.py and --backend cli integration."""

from __future__ import annotations

import base64
import contextlib
import csv
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

import pypdfium2 as pdfium

from pipeline.base_db import init_base_db_schema
from pipeline.gemini_cli_adapter import (
    CLI_DEFAULT_MODEL_SENTINEL,
    call_gemini_cli_generate_content,
    classify_cli_auth_or_quota_error,
    extract_images_and_build_cli_prompt,
    extract_json_from_cli_stdout,
    resolve_gemini_cli_bin,
    sanitize_cli_env,
)
from pipeline.gemini_summary_verifier import (
    BillingOrAuthStop,
    build_gemini_request_payload,
    compute_usage_cost_usd,
    verify_single_report,
)
from scripts import verify_reports_gemini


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


def _cli_wrapper(
    inner_text: str,
    *,
    prompt: int = 2400,
    candidates: int = 320,
    thoughts: int = 180,
    model_key: str = "gemini-2.5-pro",
    error: object = None,
) -> str:
    obj: dict[str, object] = {
        "session_id": "test-session",
        "response": inner_text,
        "stats": {
            "models": {
                model_key: {
                    "tokens": {
                        "input": prompt,
                        "prompt": prompt,
                        "candidates": candidates,
                        "thoughts": thoughts,
                        "cached": 0,
                        "tool": 0,
                        "total": prompt + candidates + thoughts,
                    }
                }
            }
        },
    }
    if error is not None:
        obj["error"] = error
    return json.dumps(obj, ensure_ascii=False)


def _create_dummy_pdf(path: Path, page_count: int = 3) -> None:
    doc = pdfium.PdfDocument.new()
    try:
        for _ in range(page_count):
            doc.new_page(595, 842)
        doc.save(str(path))
    finally:
        doc.close()


def _create_test_dbs(td: Path) -> tuple[Path, Path, Path]:
    base_db = td / "base.db"
    bconn = sqlite3.connect(str(base_db))
    try:
        init_base_db_schema(bconn)
        now = "2026-12-22T00:00:00Z"
        for uid in (101, 102):
            pdf_path = td / f"test_report_{uid}.pdf"
            _create_dummy_pdf(pdf_path, page_count=4)
            bconn.execute(
                "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
                "VALUES (?, 'R7', '13', 'prefecture', ?, 'regular', 0, 1, ?, ?)",
                (uid, f"G|13|{uid}", now, now),
            )
            bconn.execute(
                "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
                "VALUES (?, ?, 1, 1, ?, ?, 4, ?)",
                (uid, uid, str(pdf_path), f"hash_{uid}", now),
            )
            bconn.execute(
                "INSERT INTO form_02_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at, layout_variant) "
                "VALUES (?, ?, ?, 2, 0, ?, 'prefecture')",
                (uid, uid, uid * 10 + 1, now),
            )
            bconn.execute(
                "INSERT INTO form_13_expense_summary (report_uid, file_id, job_id, page_no, row_index, extracted_at) "
                "VALUES (?, ?, ?, 3, 0, ?)",
                (uid, uid, uid * 10 + 2, now),
            )
        bconn.commit()
    finally:
        bconn.close()

    pub_db = td / "public.db"
    pconn = sqlite3.connect(str(pub_db))
    try:
        pconn.executescript(
            """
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
            INSERT INTO entities VALUES ('E101', 'テスト会A', '東京都'), ('E102', 'テスト会B', '東京都');
            INSERT INTO organizations VALUES ('E101', '資金管理団体', 1, 0), ('E102', '資金管理団体', 1, 0);
            INSERT INTO reports VALUES
                (101, 'E101', '2025_東京都_テスト会A.pdf', 'http://ex/101', 500000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 400000, 150000, 250000),
                (102, 'E102', '2025_東京都_テスト会B.pdf', 'http://ex/102', 500000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 400000, 150000, 250000);
            """
        )
        pconn.commit()
    finally:
        pconn.close()

    verified_json = td / "R7_verified.json"
    verified_json.write_text("{}", encoding="utf-8")
    return base_db, pub_db, verified_json


class TestGeminiCliAdapter(unittest.TestCase):
    def test_sanitize_cli_env(self) -> None:
        base = {
            "PATH": "C:\\Windows",
            "GEMINI_API_KEY": "secret-1",
            "GOOGLE_API_KEY": "secret-2",
            "GOOGLE_GENAI_USE_VERTEXAI": "true",
            "OTHER_VAR": "keep",
        }
        sanitized = sanitize_cli_env(base, allow_api_key=False)
        self.assertNotIn("GEMINI_API_KEY", sanitized)
        self.assertNotIn("GOOGLE_API_KEY", sanitized)
        self.assertNotIn("GOOGLE_GENAI_USE_VERTEXAI", sanitized)
        self.assertEqual(sanitized["OTHER_VAR"], "keep")
        self.assertEqual(sanitized["NO_COLOR"], "1")

        allowed = sanitize_cli_env(base, allow_api_key=True)
        self.assertEqual(allowed["GEMINI_API_KEY"], "secret-1")
        self.assertEqual(allowed["GOOGLE_API_KEY"], "secret-2")
        self.assertEqual(allowed["GOOGLE_GENAI_USE_VERTEXAI"], "true")

    def test_resolve_gemini_cli_bin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "gemini.cmd"
            fake_bin.write_text("@echo off\n", encoding="utf-8")
            self.assertEqual(resolve_gemini_cli_bin(str(fake_bin)), str(fake_bin.resolve()))
            with self.assertRaises(RuntimeError):
                resolve_gemini_cli_bin(str(Path(td) / "missing.cmd"))

        with mock.patch("pipeline.gemini_cli_adapter.shutil.which", side_effect=lambda n: "C:\\fake\\gemini.cmd" if n == "gemini.cmd" else None):
            self.assertEqual(resolve_gemini_cli_bin(""), "C:\\fake\\gemini.cmd")

        with mock.patch("pipeline.gemini_cli_adapter.shutil.which", return_value=None), mock.patch.dict(
            "os.environ", {"APPDATA": "C:\\does_not_exist_appdata"}, clear=False
        ):
            with self.assertRaises(RuntimeError):
                resolve_gemini_cli_bin("")

    def test_extract_images_and_build_cli_prompt(self) -> None:
        jpg_bytes = b"\xff\xd8\xff\xe0dummyjpeg"
        png_bytes = b"\x89PNG\r\n\x1a\ndummypng"
        payload = build_gemini_request_payload(
            [
                (2, "image/jpeg", base64.b64encode(jpg_bytes).decode("ascii")),
                (6, "image/png", base64.b64encode(png_bytes).decode("ascii")),
            ],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
            prefecture_hint="[自治体様式ヒント: 東京都]\n- 都独自様式注記",
            side_mode="inc_only",
        )
        with tempfile.TemporaryDirectory() as td:
            prompt_text, written = extract_images_and_build_cli_prompt(payload, Path(td))
            self.assertEqual(len(written), 2)
            self.assertEqual(written[0].name, "img_001_p002.jpg")
            self.assertEqual(written[1].name, "img_002_p006.png")
            self.assertEqual(written[0].read_bytes(), jpg_bytes)
            self.assertEqual(written[1].read_bytes(), png_bytes)
            self.assertIn("[SYSTEM INSTRUCTION]", prompt_text)
            self.assertIn("@img_001_p002.jpg", prompt_text)
            self.assertIn("@img_002_p006.png", prompt_text)
            self.assertIn("[自治体様式ヒント: 東京都]", prompt_text)
            self.assertIn("片側限定モード: 収入側のみ検証", prompt_text)
            self.assertIn("carried_over_prev", prompt_text)
            self.assertIn("political_expense_total", prompt_text)

    def test_extract_json_from_cli_stdout_variants(self) -> None:
        nums = {**_valid_18(), "form_layout": "national"}
        # 1. Clean JSON response inside CLI wrapper
        out_clean, usage_clean, err_clean = extract_json_from_cli_stdout(
            _cli_wrapper(json.dumps(nums, ensure_ascii=False), prompt=1200, candidates=250, thoughts=50)
        )
        self.assertIsNone(err_clean)
        self.assertEqual(json.loads(out_clean or ""), nums)
        self.assertEqual(
            usage_clean,
            {"promptTokenCount": 1200, "candidatesTokenCount": 250, "thoughtsTokenCount": 50},
        )

        # 2. Markdown code fence + surrounding prose
        fenced = f"読み取り結果は以下の通りです。\n```json\n{json.dumps(nums, ensure_ascii=False)}\n```\n以上。"
        out_fenced, usage_fenced, err_fenced = extract_json_from_cli_stdout(_cli_wrapper(fenced))
        self.assertIsNone(err_fenced)
        self.assertEqual(json.loads(out_fenced or ""), nums)
        self.assertEqual(usage_fenced["promptTokenCount"], 2400)

        # 3. Malformed non-JSON response
        out_bad, _u_bad, err_bad = extract_json_from_cli_stdout(_cli_wrapper("申し訳ありませんが判読できませんでした"))
        self.assertIsNone(out_bad)
        self.assertTrue((err_bad or "").startswith("non_json_response:"))

        # 4. Structured error payload
        out_err, _u_err, err_msg = extract_json_from_cli_stdout(
            _cli_wrapper("", error={"type": "ApiError", "message": "temporary failure"})
        )
        self.assertIsNone(out_err)
        self.assertEqual(err_msg, "temporary failure")

    def test_classify_auth_and_quota_errors(self) -> None:
        self.assertIsNotNone(classify_cli_auth_or_quota_error(41, "", "Please set an Auth method"))
        self.assertIsNotNone(classify_cli_auth_or_quota_error(1, "", "HTTP 429 RESOURCE_EXHAUSTED"))
        self.assertIsNotNone(classify_cli_auth_or_quota_error(1, "", "401 Login required"))
        self.assertIsNotNone(classify_cli_auth_or_quota_error(53, "", "turn limit exceeded"))
        self.assertIsNone(classify_cli_auth_or_quota_error(1, "", "network reset by peer"))
        self.assertIsNone(classify_cli_auth_or_quota_error(0, _cli_wrapper('{"ok": true}'), ""))

    def test_call_gemini_cli_normal_stdin_model_and_cleanup(self) -> None:
        nums = {**_valid_18(), "form_layout": "national"}
        payload = build_gemini_request_payload(
            [(2, "image/jpeg", base64.b64encode(b"abc").decode("ascii"))],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
        )
        captured: list[dict[str, object]] = []

        def _fake_run(cmd, **kwargs):
            captured.append({"cmd": list(cmd), **kwargs})
            self.assertTrue(Path(kwargs["cwd"]).is_dir())
            self.assertTrue((Path(kwargs["cwd"]) / "img_001_p002.jpg").is_file())
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=_cli_wrapper(json.dumps(nums, ensure_ascii=False)),
                stderr="",
            )

        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "gemini.cmd"
            fake_bin.write_text("@echo off\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "should-be-stripped"}, clear=False):
                resp = call_gemini_cli_generate_content(
                    "ignored-key",
                    CLI_DEFAULT_MODEL_SENTINEL,
                    payload,
                    cli_bin=str(fake_bin),
                    run_fn=_fake_run,
                )
                self.assertEqual(resp["_billing_mode"], "cli_oauth")
                self.assertEqual(resp["usageMetadata"]["promptTokenCount"], 2400)
                self.assertNotIn("-m", captured[0]["cmd"])
                self.assertIn("@img_001_p002.jpg", captured[0]["input"])
                self.assertNotIn("GEMINI_API_KEY", captured[0]["env"])
                self.assertFalse(Path(captured[0]["cwd"]).exists())

                call_gemini_cli_generate_content(
                    "ignored-key",
                    "gemini-3.5-pro-preview",
                    payload,
                    cli_bin=str(fake_bin),
                    run_fn=_fake_run,
                )
                self.assertIn("-m", captured[1]["cmd"])
                self.assertIn("gemini-3.5-pro-preview", captured[1]["cmd"])
                self.assertFalse(Path(captured[1]["cwd"]).exists())

    def test_call_gemini_cli_raises_billing_stop_and_cleans_tmp(self) -> None:
        payload = build_gemini_request_payload(
            [(2, "image/jpeg", base64.b64encode(b"abc").decode("ascii"))],
            thinking_level="minimal",
            media_resolution="MEDIA_RESOLUTION_MEDIUM",
        )
        seen_cwd: list[Path] = []

        def _fake_429(cmd, **kwargs):
            seen_cwd.append(Path(kwargs["cwd"]))
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="429 RESOURCE_EXHAUSTED quota exceeded")

        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "gemini.cmd"
            fake_bin.write_text("@echo off\n", encoding="utf-8")
            with self.assertRaises(BillingOrAuthStop):
                call_gemini_cli_generate_content(
                    "",
                    "",
                    payload,
                    cli_bin=str(fake_bin),
                    run_fn=_fake_429,
                )
        self.assertEqual(len(seen_cwd), 1)
        self.assertFalse(seen_cwd[0].exists())

    def test_compute_usage_cost_zero_override(self) -> None:
        with self.assertRaises(ValueError):
            compute_usage_cost_usd(CLI_DEFAULT_MODEL_SENTINEL, {"promptTokenCount": 100})
        res = compute_usage_cost_usd(
            CLI_DEFAULT_MODEL_SENTINEL,
            {"promptTokenCount": 1000, "candidatesTokenCount": 200, "thoughtsTokenCount": 50},
            zero_cost_override=True,
        )
        self.assertEqual(res["cost_usd"], 0.0)
        self.assertEqual(res["prompt_tokens"], 1000)
        self.assertEqual(res["billable_output_tokens"], 250)

    def test_verify_single_report_cli_pass_and_tier2_escalation(self) -> None:
        valid = {**_valid_18(), "form_layout": "national"}
        bad = {**valid, "income_total": 999_999}
        seq = iter([
            _cli_wrapper(json.dumps(bad, ensure_ascii=False)),
            _cli_wrapper(json.dumps(valid, ensure_ascii=False)),
        ])

        def _fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout=next(seq), stderr="")

        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "gemini.cmd"
            fake_bin.write_text("@echo off\n", encoding="utf-8")
            rec = verify_single_report(
                report_meta={
                    "report_uid": 701,
                    "source_pdf_name": "p701.pdf",
                    "canonical_name": "CLI検証会",
                    "db_context": {"income_current_year": 500_000, "total_expense": 400_000},
                },
                images_b64=[(2, base64.b64encode(b"img").decode("ascii"))],
                api_key="",
                tier1_cfg={"model": CLI_DEFAULT_MODEL_SENTINEL, "thinking_level": "minimal", "media_resolution": "MEDIA_RESOLUTION_MEDIUM"},
                tier2_cfg={"model": CLI_DEFAULT_MODEL_SENTINEL, "thinking_level": "medium", "media_resolution": "MEDIA_RESOLUTION_HIGH"},
                call_fn=lambda k, m, p, client=None: call_gemini_cli_generate_content(
                    k, m, p, client=client, cli_bin=str(fake_bin), run_fn=_fake_run
                ),
            )
        self.assertEqual(rec["final_status"], "pass")
        self.assertEqual(rec["final_tier"], "tier2")
        self.assertEqual(rec["total_cost_usd"], 0.0)
        self.assertEqual(len(rec["attempts"]), 2)
        self.assertEqual(rec["attempts"][0]["backend"], "cli")
        self.assertEqual(rec["attempts"][1]["backend"], "cli")

    def test_verify_reports_cli_main_modes(self) -> None:
        valid = {**_valid_18(), "form_layout": "national"}
        with tempfile.TemporaryDirectory() as td_str:
            td = Path(td_str)
            base_db, pub_db, verified_json = _create_test_dbs(td)
            fake_bin = td / "gemini.cmd"
            fake_bin.write_text("@echo off\n", encoding="utf-8")

            # 1. Fail-Fast on --backend cli --batch
            with self.assertRaises(RuntimeError):
                verify_reports_gemini.main([
                    "--backend", "cli", "--batch",
                    "--base-db", str(base_db),
                    "--public-db", str(pub_db),
                    "--verified-json", str(verified_json),
                ])

            # 2. Fail-Fast on --backend cli --pilot-benchmark
            with self.assertRaises(RuntimeError):
                verify_reports_gemini.main([
                    "--backend", "cli", "--pilot-benchmark",
                    "--base-db", str(base_db),
                    "--public-db", str(pub_db),
                    "--verified-json", str(verified_json),
                ])

            # 3. --backend cli --estimate-only without GEMINI_API_KEY
            buf = io.StringIO()
            with mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False), contextlib.redirect_stdout(buf):
                rc = verify_reports_gemini.main([
                    "--backend", "cli", "--estimate-only",
                    "--base-db", str(base_db),
                    "--public-db", str(pub_db),
                    "--verified-json", str(verified_json),
                ])
            self.assertEqual(rc, 0)
            est_out = json.loads(buf.getvalue())
            self.assertEqual(est_out["backend"], "cli")
            self.assertEqual(est_out["estimate"]["est_total_cost_usd"], 0.0)
            self.assertEqual(est_out["estimate"]["target_count"], 2)

            # 4. --backend cli --execute --max-cli-requests 1
            jsonl_1 = td / "run1.jsonl"
            buf_exec = io.StringIO()
            with mock.patch.object(
                verify_reports_gemini,
                "call_gemini_cli_generate_content",
                return_value={
                    "candidates": [{"content": {"parts": [{"text": json.dumps(valid, ensure_ascii=False)}]}}],
                    "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 120, "thoughtsTokenCount": 0},
                    "_latency_sec": 0.1,
                    "_billing_mode": "cli_oauth",
                },
            ), contextlib.redirect_stdout(buf_exec):
                rc1 = verify_reports_gemini.main([
                    "--backend", "cli", "--execute",
                    "--cli-bin", str(fake_bin),
                    "--max-cli-requests", "1",
                    "--cli-interval-sec", "0",
                    "--resume-jsonl", str(jsonl_1),
                    "--base-db", str(base_db),
                    "--public-db", str(pub_db),
                    "--verified-json", str(verified_json),
                ])
            self.assertEqual(rc1, 0)
            res1 = json.loads(buf_exec.getvalue())
            self.assertEqual(res1["backend"], "cli")
            self.assertEqual(res1["processed_count"], 1)
            self.assertEqual(res1["passed_count"], 1)
            self.assertEqual(res1["spent_usd"], 0.0)
            self.assertFalse(res1["cli_stopped"])
            csv_path = jsonl_1.with_suffix(".csv")
            self.assertTrue(csv_path.is_file())
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0][0], "report_uid")
            self.assertEqual(rows[1][0], "論理報告書ID")
            self.assertEqual(len(rows), 3)

            # 5. BillingOrAuthStop preserves completed first row and reports cli_stopped=True
            jsonl_2 = td / "run2.jsonl"
            call_seq = iter([
                {
                    "candidates": [{"content": {"parts": [{"text": json.dumps(valid, ensure_ascii=False)}]}}],
                    "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 120, "thoughtsTokenCount": 0},
                    "_latency_sec": 0.1,
                    "_billing_mode": "cli_oauth",
                },
                BillingOrAuthStop("429 RESOURCE_EXHAUSTED"),
            ])

            def _side_effect(*_args, **_kwargs):
                item = next(call_seq)
                if isinstance(item, Exception):
                    raise item
                return item

            buf_stop = io.StringIO()
            with mock.patch.object(
                verify_reports_gemini,
                "call_gemini_cli_generate_content",
                side_effect=_side_effect,
            ), contextlib.redirect_stdout(buf_stop):
                rc2 = verify_reports_gemini.main([
                    "--backend", "cli", "--execute",
                    "--cli-bin", str(fake_bin),
                    "--max-cli-requests", "5",
                    "--cli-interval-sec", "0",
                    "--resume-jsonl", str(jsonl_2),
                    "--base-db", str(base_db),
                    "--public-db", str(pub_db),
                    "--verified-json", str(verified_json),
                ])
            self.assertEqual(rc2, 0)
            res2 = json.loads(buf_stop.getvalue())
            self.assertTrue(res2["cli_stopped"])
            self.assertIn("429", res2["cli_stop_reason"])
            self.assertEqual(res2["processed_count"], 1)
            self.assertEqual(len(jsonl_2.read_text(encoding="utf-8").splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
