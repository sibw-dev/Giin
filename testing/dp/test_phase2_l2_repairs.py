# -*- coding: utf-8 -*-
"""Offline unit tests for Phase 2 (Drop 142) deterministic L2 repair rules (L2-1..L2-7)."""

from __future__ import annotations

import sqlite3
import unittest

from pipeline.base_db import init_base_db_schema, repair_form02_summary_identities
from pipeline.forms import parse_son2_summary_structured
from scripts.run_l2_repairs import compute_effective_diff, run_l2_repairs


def _seed_report(conn: sqlite3.Connection, uid: int, pref: str = "24") -> None:
    now = "2026-12-24T00:00:00Z"
    conn.execute(
        "INSERT INTO base_reports (report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, filing_type, revision_no, is_active, created_at, updated_at) "
        "VALUES (?, 'R7', ?, 'prefecture', ?, 'regular', 0, 1, ?, ?)",
        (uid, pref, f"G|{pref}|{uid:03d}", now, now),
    )
    conn.execute(
        "INSERT INTO pdf_files (file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, registered_at) "
        "VALUES (?, ?, 1, 1, ?, ?, 5, ?)",
        (uid, uid, f"test_{uid}.pdf", f"hash_{uid}", now),
    )


def _seed_f2(conn: sqlite3.Connection, uid: int, **cols) -> None:
    base = {
        "report_uid": uid,
        "file_id": uid,
        "job_id": uid,
        "page_no": 2,
        "row_index": 0,
        "extracted_at": "2026-12-24T00:00:00Z",
        "layout_variant": "prefecture",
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
        "extracted_at": "2026-12-24T00:00:00Z",
    }
    base.update(cols)
    names = ", ".join(base.keys())
    qs = ", ".join("?" for _ in base)
    conn.execute(f"INSERT INTO form_13_expense_summary ({names}) VALUES ({qs})", list(base.values()))


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_base_db_schema(conn)
    return conn


class TestPhase2L2Repairs(unittest.TestCase):
    def test_l2_1_mie_numbered_row_codes_stripped_to_zero(self) -> None:
        raw = "\n".join([
            "収入総額-- | +3) 1 | 十億 | 百万 | 千 | 円 | 0",
            "(前年からの繰越額) - | 2 | 0",
            "(本年の収入額)-- | 3 | 0",
            "支出総額 - | ーーーーー 4 | 0",
            "翌年への繰越額--- | ー4)5 | 0",
        ])
        grid = [[(p.strip(), 0.9) for p in ln.split(" | ") if p.strip()] for ln in raw.splitlines()]
        s2 = parse_son2_summary_structured(grid, fallback_text=raw)
        self.assertEqual(s2["total_income"], 0)
        self.assertEqual(s2["carry_over_prev"], 0)
        self.assertEqual(s2["income_current_year"], 0)
        self.assertEqual(s2["total_expense"], 0)
        self.assertEqual(s2["carry_over_next"], 0)

    def test_l2_2_m2_income_from_g_minus_e(self) -> None:
        conn = _make_conn()
        _seed_report(conn, 1)
        _seed_f2(
            conn, 1,
            carry_over_prev=806_521,
            income_current_year=198_220,
            total_income=1_004_742,
            dues_amount=198_221,
        )
        acts = repair_form02_summary_identities(conn, 1)
        self.assertTrue(any(a["reason"] == "drop142_m2_g_minus_e_equals_inc_bd" for a in acts))
        f2 = conn.execute("SELECT income_current_year FROM form_02_summary WHERE report_uid=1").fetchone()
        self.assertEqual(f2["income_current_year"], 198_221)
        conn.close()

    def test_l2_3_n2_expense_from_g_minus_i(self) -> None:
        conn = _make_conn()
        _seed_report(conn, 2)
        _seed_f2(conn, 2, total_income=500_000, total_expense=30_482, carry_over_next=369_518)
        # Set expense_grand_total mismatching U+V so Pattern N skips and Rule L2-3 (N2) resolves it.
        _seed_f13(conn, 2, ordinary_expense_total=100_000, political_expense_total=30_482, expense_grand_total=30_482)
        acts = repair_form02_summary_identities(conn, 2)
        self.assertTrue(any(a["reason"] == "drop142_n2_g_minus_i_equals_exp_bd" for a in acts))
        f2 = conn.execute("SELECT total_expense FROM form_02_summary WHERE report_uid=2").fetchone()
        self.assertEqual(f2["total_expense"], 130_482)
        conn.close()

    def test_l2_4_p1_single_klm_and_p2_zero_donation_noise(self) -> None:
        conn = _make_conn()
        # P1
        _seed_report(conn, 3)
        _seed_f2(
            conn, 3,
            income_current_year=1_278_400,
            dues_amount=46_200,
            donation_individual=1_226_200,
            donation_subtotal=1_226_000,
            donation_total=1_226_000,
            other_income_total=6_200,
        )
        acts1 = repair_form02_summary_identities(conn, 3)
        self.assertTrue(any(a["reason"] == "drop142_p1_single_klm_matches_donation_subtotal" for a in acts1))
        self.assertEqual(compute_effective_diff(conn, 3)[0], 0)

        # P2
        _seed_report(conn, 4)
        _seed_f2(
            conn, 4,
            income_current_year=50_000,
            dues_amount=50_000,
            donation_individual=100,
            donation_subtotal=0,
            donation_total=0,
        )
        acts2 = repair_form02_summary_identities(conn, 4)
        self.assertTrue(any(a["reason"] == "drop142_p2_zero_donation_stray_noise" for a in acts2))
        self.assertEqual(compute_effective_diff(conn, 4)[0], 0)
        conn.close()

    def test_l2_5_q_stray_f13_counterpart_zeroed(self) -> None:
        conn = _make_conn()
        _seed_report(conn, 5)
        _seed_f2(conn, 5, total_expense=868_894)
        _seed_f13(conn, 5, ordinary_expense_total=156, political_expense_total=868_894)
        acts = repair_form02_summary_identities(conn, 5)
        self.assertTrue(any(a["reason"] == "drop142_q_pol_eq_h_zero_ord_subitems" for a in acts))
        self.assertEqual(compute_effective_diff(conn, 5)[1], 0)

        # Negative guard: if exp_personnel > 0, MUST NOT zero ordinary_expense_total
        _seed_report(conn, 6)
        _seed_f2(conn, 6, total_expense=868_894)
        _seed_f13(conn, 6, ordinary_expense_total=156, exp_personnel=156, political_expense_total=868_894)
        acts_neg = repair_form02_summary_identities(conn, 6)
        self.assertFalse(any(a["reason"] == "drop142_q_pol_eq_h_zero_ord_subitems" for a in acts_neg))
        conn.close()

    def test_l2_6_r1_r2_leading_border_digit_and_l2_7_pow10_noise(self) -> None:
        conn = _make_conn()
        # R1: leading '1' on donation_individual
        _seed_report(conn, 7)
        _seed_f2(
            conn, 7,
            carry_over_prev=100_000,
            income_current_year=825_400,
            total_income=925_400,
            dues_amount=5_400,
            donation_individual=1_820_000,
            donation_subtotal=1_820_000,
            donation_total=1_820_000,
        )
        acts7 = repair_form02_summary_identities(conn, 7)
        self.assertTrue(any(a["reason"] == "drop142_r1_leading_border_digit_income_component" for a in acts7))
        self.assertEqual(compute_effective_diff(conn, 7)[0], 0)

        # R2: leading '1' on political_expense_total
        _seed_report(conn, 8)
        _seed_f2(conn, 8, total_income=200_000, total_expense=86_917, carry_over_next=113_083)
        _seed_f13(conn, 8, ordinary_expense_total=0, political_expense_total=186_917)
        acts8 = repair_form02_summary_identities(conn, 8)
        self.assertTrue(any(a["reason"] == "drop142_r2_leading_border_digit_expense_subtotal" for a in acts8))
        self.assertEqual(compute_effective_diff(conn, 8)[1], 0)

        # S: unbacked power-of-10 empty-box noise (< 100 so R1 skips and S handles it)
        _seed_report(conn, 9)
        _seed_f2(
            conn, 9,
            carry_over_prev=100_000,
            income_current_year=50_000,
            total_income=150_000,
            grant_income_total=50_000,
            other_income_total=10,
        )
        acts9 = repair_form02_summary_identities(conn, 9)
        self.assertTrue(any(a["reason"] == "drop142_s_unbacked_pow10_empty_box_noise" for a in acts9))
        self.assertEqual(compute_effective_diff(conn, 9)[0], 0)
        conn.close()

    def test_runner_non_regressive_savepoint_and_dry_run(self) -> None:
        conn = _make_conn()
        _seed_report(conn, 10)
        _seed_f2(
            conn, 10,
            raw_text="収入総額-- | +3) 1 | 0\n(前年からの繰越額) - | 2 | 0\n(本年の収入額)-- | 3 | 0\n支出総額 - | ーーーーー 4 | 0\n翌年への繰越額--- | ー4)5 | 0",
            income_current_year=30,
            total_expense=40,
        )
        res_dry = run_l2_repairs(conn, [10], execute=False)
        self.assertEqual(res_dry["exact_zero_gained"], 1)
        # Rolled back in dry-run
        self.assertEqual(compute_effective_diff(conn, 10)[2], 70)

        res_exec = run_l2_repairs(conn, [10], execute=True)
        self.assertEqual(res_exec["exact_zero_gained"], 1)
        self.assertEqual(compute_effective_diff(conn, 10)[2], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
