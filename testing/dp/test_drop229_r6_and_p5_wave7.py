# -*- coding: utf-8 -*-
"""Unit tests for Drop 229 Shift-Left rules and apply_drop229_r6_and_p5_wave7 idempotency."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.base_db.metadata import resolve_report_page_forms
from pipeline.cleansing.name import (
    is_non_entity_reference_name,
    repair_political_org_ocr_misreads,
)
from scripts.apply_drop229_r6_and_p5_wave7 import (
    FUSION_FIXES,
    R8630_DELETE_IDS,
    apply_drop229,
)


class TestDrop229R6AndP5Wave7(unittest.TestCase):
    def test_shift_left_ocr_repairs_and_fixed_point(self) -> None:
        cases = [
            ("NECグループ連合政治活動委員会員", "NECグループ連合政治活動委員会"),
            ("立憲民主党北海道第I区総支部", "立憲民主党北海道第一区総支部"),
            ("V 立憲民主党福島県第1区総支部", "立憲民主党福島県第1区総支部"),
            ("日本共産党美作東備地区委員会(P1~100)", "日本共産党美作東備地区委員会"),
        ]
        for raw, expected in cases:
            got = repair_political_org_ocr_misreads(raw, collapse_spaces=False)
            self.assertEqual(got, expected, f"Failed for {raw!r}")
            self.assertEqual(repair_political_org_ocr_misreads(got, collapse_spaces=False), got)

    def test_non_entity_footer_garbage_and_protected_orgs(self) -> None:
        garbage = [
            "-O: CONT",
            "O: CONT",
            "CO : CONT",
            "TO : CONT",
            "- : CONT",
            "-O- : -O- CONTENTHENTHENTIONTE",
            "tal 181 13",
            "ach 188 1.3 111",
            "ing",
            "RES",
            "(v)",
            "Mar Jor J",
            "The of",
            "Mat of",
            "Live t",
            "TON COLE",
            "Pric",
            "to o in.13",
            "to.151",
            "Mo. 1 .1",
            "L. ( ) ( ) (1)",
        ]
        for g in garbage:
            self.assertTrue(is_non_entity_reference_name(g), f"Should reject {g!r}")

        protected = [
            "JAM政治連盟",
            "TKC全国政経研究会",
            "E.P.E研究会",
            "KGU会",
            "TMネットワーク",
            "YMF経済研究会",
            "21ICT協議会",
            "株式会社TonTon",
            "BRESTON",
            "KDDI株式会社",
            "SONY",
            "ENEOS",
            "大石あきこと歩む会",
            "政経聴友会",
            "NECグループ連合政治活動委員会",
        ]
        for p in protected:
            self.assertFalse(is_non_entity_reference_name(p), f"Must protect {p!r}")

    def test_fusion_exact_sums(self) -> None:
        s11731 = sum(x[2] for x in FUSION_FIXES if x[1] == 11731)
        s21375 = sum(x[2] for x in FUSION_FIXES if x[1] == 21375)
        s13412 = sum(x[2] for x in FUSION_FIXES if x[1] == 13412)
        self.assertEqual(s11731, 18674000)
        self.assertEqual(s21375, 1992000)
        self.assertEqual(s13412, 1561400)
        self.assertEqual(len(R8630_DELETE_IDS), 21)

    def test_apply_drop229_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "test_base.db"
            conn = sqlite3.connect(str(db))
            conn.executescript("""
                CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT);
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT, is_active INTEGER);
                CREATE TABLE r7_org_catalog (fiscal_year TEXT, org_key TEXT, status TEXT, report_uid INTEGER);
                CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, amount INTEGER, donor_name_raw TEXT, cleaned_name TEXT, entity_id TEXT);
                CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, report_uid INTEGER, amount INTEGER, payee_name_raw TEXT, cleaned_name TEXT, address_raw TEXT, entity_id TEXT);
                CREATE TABLE form_16_grants_detail (id INTEGER PRIMARY KEY, report_uid INTEGER, amount INTEGER, recipient_name_raw TEXT, cleaned_name TEXT, entity_id TEXT);
            """)
            conn.execute("INSERT INTO entities VALUES ('D000000028875', 'political_org', 'O: CONT')")
            conn.execute("INSERT INTO entities VALUES ('D000000046060', 'political_org', 'RES')")
            conn.execute("INSERT INTO entities VALUES ('D000000019778', 'political_org', 'NECグループ連合政治活動委 員会員')")
            conn.execute("INSERT INTO entities VALUES ('D000000042382', 'political_org', 'グランドスラム わいわいクラブ')")
            conn.execute("INSERT INTO base_reports VALUES (13994, 'R7', 1)")
            conn.execute("INSERT INTO base_reports VALUES (14010, 'R7', 1)")
            conn.execute("INSERT INTO base_reports VALUES (22396, 'R7', 1)")
            conn.execute("INSERT INTO r7_org_catalog VALUES ('R7', 'k1', 'digitized', 13994)")
            conn.execute("INSERT INTO form_07_donations VALUES (761376, 8630, 600000, '-O: CONT', 'O: CONT', 'D000000028875')")
            conn.execute("INSERT INTO form_07_donations VALUES (1070422, 21577, 5000000, 'RES', 'RES', 'D000000046060')")
            conn.execute("INSERT INTO form_07_donations VALUES (935481, 13551, 7530000, 'NECグループ連合政治活動委 員会員', 'NECグループ連合政治活動委 員会員', 'D000000019778')")
            conn.execute("INSERT INTO form_15_political_expenses VALUES (556862, 21375, 61800, 'グランドスラム わいわいクラブ', 'グランドスラム わいわいクラブ', 'bad', 'D000000042382')")
            conn.execute("INSERT INTO form_15_political_expenses VALUES (334962, 9125, 2000000, 'V 立憲民主党福島県第1区総支部', 'V 立憲民主党福島県第1区総支部', '', NULL)")
            conn.execute("INSERT INTO form_16_grants_detail VALUES (65188, 22800, 311861, '日本共産党佐賀県西部地区 千日人', '日本共産党佐賀県西部地区 千日人', NULL)")
            conn.execute("INSERT INTO form_16_grants_detail VALUES (45258, 9659, 2500000, '立憲民主党北海道第I区総支部', '立憲民主党北海道第I区総支部', NULL)")
            conn.commit()
            conn.close()

            r1 = apply_drop229(db, execute=True, include_non_r7=True)
            self.assertEqual(r1["dangling_after"], {})
            self.assertEqual(r1["stats"]["part_a_r8630_deleted"], 1)
            self.assertEqual(r1["stats"]["part_b_latin_footer_deleted"], 1)
            self.assertEqual(r1["stats"]["part_c_fusions_fixed"], 1)
            self.assertEqual(r1["stats"]["part_d_hotspots_fixed"], 4)
            self.assertEqual(r1["stats"]["part_f_non_r7_detached"], 3)
            self.assertEqual(r1["stats"]["deleted_zero_ref_entities"], 4)

            r2 = apply_drop229(db, execute=True, include_non_r7=True)
            self.assertEqual(r2["dangling_after"], {})
            for k, v in r2["stats"].items():
                self.assertEqual(v, 0, f"Run 2 not idempotent for {k}={v}")

            # Verify protected entity kept and exact repaired names
            conn = sqlite3.connect(str(db))
            self.assertEqual(
                conn.execute("SELECT donor_name_raw FROM form_07_donations WHERE id=935481").fetchone()[0],
                "NECグループ連合政治活動委員会",
            )
            self.assertEqual(
                conn.execute("SELECT payee_name_raw FROM form_15_political_expenses WHERE id=556862").fetchone()[0],
                "グランドスラム",
            )
            self.assertEqual(
                conn.execute("SELECT fiscal_year, is_active FROM base_reports WHERE report_uid=13994").fetchone(),
                ("R7", 0),
            )
            self.assertEqual(
                conn.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=14010").fetchone()[0],
                "R5",
            )
            self.assertEqual(
                conn.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=22396").fetchone()[0],
                "R8",
            )
            conn.close()

    def test_resolve_report_page_forms_keeps_summary_with_structured_json(self) -> None:
        pages = [
            {
                "part_no": 1,
                "page_no": 1,
                "detected_form_no": 1,
                "row_form_no": None,
                "is_attachment": 0,
                "has_rows": False,
                "has_structured_json": True,
                "raw_text_hint": "政治資金収支報告書",
            },
            {
                "part_no": 1,
                "page_no": 2,
                "detected_form_no": 2,
                "row_form_no": None,
                "is_attachment": 1,
                "has_rows": False,
                "has_structured_json": True,
                "raw_text_hint": "収支の状況",
            },
            {
                "part_no": 1,
                "page_no": 3,
                "detected_form_no": None,
                "row_form_no": None,
                "is_attachment": 1,
                "has_rows": False,
                "has_structured_json": False,
                "raw_text_hint": "領収書コピー添付",
            },
        ]
        resolved = resolve_report_page_forms(pages)
        self.assertEqual(resolved, [1, 2, 0])


if __name__ == "__main__":
    unittest.main()
