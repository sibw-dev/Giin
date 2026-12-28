"""Offline unit tests for scripts/apply_drop211_p5_verified.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.apply_drop211_p5_verified import apply_verified_results


def _valid_nums() -> dict[str, int]:
    return {
        "carried_over_prev": 1000,
        "income_current_year": 5000,
        "income_total": 6000,
        "expenditure_total": 2500,
        "carried_over_next": 3500,
        "dues_amount": 1000,
        "donation_individual": 2000,
        "donation_corp": 0,
        "donation_political_org": 1500,
        "donation_subtotal": 3500,
        "donation_anonymous": 0,
        "donation_total": 3500,
        "business_income_total": 0,
        "loan_income_total": 0,
        "grant_income_total": 0,
        "other_income_total": 500,
        "ordinary_expense_total": 1000,
        "political_expense_total": 1500,
    }


class TestDrop211ApplyVerified(unittest.TestCase):
    def test_valid_verified_record_writes_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "R7_verified.json"
            target.write_text(json.dumps({"existing.pdf": {"report_uid": 1}}), encoding="utf-8")

            rec = {
                "report_uid": 101,
                "source_pdf_name": "2025_東京都_テスト会.pdf",
                "name": "テスト会",
                "verdict": "verified",
                "nums": _valid_nums(),
                "note": "目視確定",
                "source_error": False,
                "source_error_note": "",
            }
            res = apply_verified_results([rec], target, dry_run=False)
            self.assertEqual(res["verified"], 1)
            self.assertEqual(res["source_error"], 0)
            self.assertEqual(res["rejected"], [])
            self.assertEqual(res["new_total_count"], 2)

            saved = json.loads(target.read_text(encoding="utf-8"))
            self.assertIn("existing.pdf", saved)
            self.assertIn("2025_東京都_テスト会.pdf", saved)
            entry = saved["2025_東京都_テスト会.pdf"]
            self.assertEqual(entry["report_uid"], 101)
            self.assertEqual(entry["income_total"], 6000)
            self.assertNotIn("source_error", entry)
            self.assertFalse(target.with_suffix(".json.tmp").exists())

    def test_invalid_identity_rejected_for_verified(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "R7_verified.json"
            bad_nums = _valid_nums()
            bad_nums["income_total"] = 9999  # breaks income identity
            rec = {
                "report_uid": 102,
                "source_pdf_name": "2025_大阪府_不正会.pdf",
                "name": "不正会",
                "verdict": "verified",
                "nums": bad_nums,
                "note": "",
            }
            res = apply_verified_results([rec], target, dry_run=False)
            self.assertEqual(res["verified"], 0)
            self.assertEqual(len(res["rejected"]), 1)
            self.assertIn("identity_fail", res["rejected"][0]["reason"])
            self.assertFalse(target.exists())

    def test_source_error_requires_note_and_writes_both_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "R7_verified.json"
            bad_nums = _valid_nums()
            bad_nums["other_income_total"] = 0  # genuine original mismatch

            missing_note = {
                "report_uid": 103,
                "source_pdf_name": "2025_秋田県_不備会.pdf",
                "name": "不備会",
                "verdict": "source_error",
                "nums": bad_nums,
                "source_error": True,
                "source_error_note": "   ",
            }
            res_bad = apply_verified_results([missing_note], target, dry_run=True)
            self.assertEqual(res_bad["source_error"], 0)
            self.assertEqual(len(res_bad["rejected"]), 1)

            valid_se = dict(missing_note)
            valid_se["source_error_note"] = "原本に500円の不整合あり（原本記載値をそのまま収録）。"
            res_ok = apply_verified_results([valid_se], target, dry_run=False)
            self.assertEqual(res_ok["source_error"], 1)
            self.assertEqual(res_ok["rejected"], [])

            saved = json.loads(target.read_text(encoding="utf-8"))
            entry = saved["2025_秋田県_不備会.pdf"]
            self.assertTrue(entry["source_error"])
            self.assertEqual(entry["source_error_note"], valid_se["source_error_note"])
            self.assertEqual(entry["other_income_total"], 0)


if __name__ == "__main__":
    unittest.main()
