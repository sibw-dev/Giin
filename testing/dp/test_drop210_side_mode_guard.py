# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 210 side_mode='inc_only' needs_part2 guard fix."""

import unittest

from pipeline.gemini_summary_verifier import ALL_18_KEYS, evaluate_safety_guards


def _balanced_sample() -> dict:
    return {
        "carried_over_prev": 1000,
        "income_current_year": 5000,
        "income_total": 6000,
        "expenditure_total": 4000,
        "carried_over_next": 2000,
        "dues_amount": 1000,
        "donation_individual": 2000,
        "donation_corp": 0,
        "donation_political_org": 1000,
        "donation_subtotal": 3000,
        "donation_anonymous": 0,
        "donation_total": 3000,
        "business_income_total": 0,
        "loan_income_total": 0,
        "grant_income_total": 1000,
        "other_income_total": 0,
        "ordinary_expense_total": 1500,
        "political_expense_total": 2500,
        "status": "needs_part2",
    }


class TestDrop210SideModeGuard(unittest.TestCase):
    def test_inc_only_ignores_needs_part2_when_all_identities_hold(self) -> None:
        obj = _balanced_sample()
        res = evaluate_safety_guards(
            obj,
            db_context={"income_current_year": 5000, "total_expense": 4000},
            side_mode="inc_only",
        )
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["guard_types"], [])
        self.assertEqual(len(res["parsed_nums"]), len(ALL_18_KEYS))

    def test_full_mode_still_rejects_needs_part2(self) -> None:
        obj = _balanced_sample()
        res = evaluate_safety_guards(
            obj,
            db_context={"income_current_year": 5000, "total_expense": 4000},
            side_mode="full",
        )
        self.assertEqual(res["status"], "guard_reject")
        self.assertIn("model_status_needs_part2", res["guard_types"])

    def test_inc_only_still_rejects_unreadable(self) -> None:
        obj = _balanced_sample()
        obj["status"] = "unreadable"
        res = evaluate_safety_guards(
            obj,
            db_context={"income_current_year": 5000, "total_expense": 4000},
            side_mode="inc_only",
        )
        self.assertEqual(res["status"], "guard_reject")
        self.assertIn("model_status_unreadable", res["guard_types"])


if __name__ == "__main__":
    unittest.main()
