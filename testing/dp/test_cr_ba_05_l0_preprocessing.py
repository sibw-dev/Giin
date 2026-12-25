# -*- coding: utf-8 -*-
"""Unit tests for Phase 3 (CR-BA-05) L0 preprocessing, column profiles, and re-OCR target filtering."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.column_constraints import (  # noqa: E402
    apply_logit_mask_and_decode,
    build_allowed_indices,
    get_allowed_chars,
)
from pipeline.extractor import (  # noqa: E402
    _infer_summary_column_profiles,
    detect_table_cells,
    extract_structured_form_page,
    remove_dashed_vertical_lines,
)
from scripts.reocr_100m_targets import (  # noqa: E402
    load_target_uids,
    load_verified_report_uids,
    parse_workers_spec,
)


class TestCrBa05L0Preprocessing(unittest.TestCase):
    def test_single_digit_profile_and_logit_mask(self):
        allowed = get_allowed_chars("single_digit")
        self.assertIsNotNone(allowed)
        assert allowed is not None
        for d in "0123456789０１２３４５６７８９ ":
            self.assertIn(d, allowed)
        for bad in (",", "円", "万", "億", "人", "A"):
            self.assertNotIn(bad, allowed)

        charlist = ["4", "円", "０", "A", ","]
        idxs = build_allowed_indices(charlist, "single_digit")
        self.assertEqual(idxs, [0, 1, 3])

        # Step 0 favors '円' (idx=2), step 1 favors '4' (idx=1), step 2 favors EOS (idx=0)
        logits = np.array(
            [
                [-5.0, 1.0, 5.0, 0.5, -1.0, -1.0],
                [-5.0, 4.0, 0.0, 0.2, -1.0, -1.0],
                [5.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            ],
            dtype=np.float32,
        )
        txt_sd, conf_sd = apply_logit_mask_and_decode(logits, charlist, "single_digit")
        self.assertEqual(txt_sd, "44")
        self.assertGreater(conf_sd, 0.5)

    def test_remove_dashed_vertical_lines_3_segments_preserves_solid_1(self):
        # Height 100px cell:
        # - x=40: solid digit '1' (height 68px, single segment, high vertical ink ratio)
        # - x=100: 3-segment short dashed vertical line (~62px span, 3 segments with gaps)
        img = np.full((100, 160, 3), 255, dtype=np.uint8)
        # Solid vertical stroke for '1' (y=16..84) + tiny serif
        cv2.line(img, (40, 16), (40, 84), (0, 0, 0), 3)
        cv2.line(img, (34, 22), (40, 16), (0, 0, 0), 2)
        # 3-segment short dashed vertical divider at x=100 (total span 62px = 62% of h)
        for y1, y2 in ((18, 28), (44, 54), (70, 80)):
            cv2.line(img, (100, y1), (100, y2), (0, 0, 0), 2)

        cleaned = remove_dashed_vertical_lines(img)
        gray = cv2.cvtColor(cleaned, cv2.COLOR_BGR2GRAY)

        # 3-segment dashed divider at x=100 must be erased
        self.assertEqual(int(np.sum(gray[:, 98:103] < 200)), 0)
        # Solid digit '1' at x=40 must remain intact
        self.assertGreater(int(np.sum(gray[16:85, 35:45] < 200)), 150)

    def test_detect_table_cells_splits_120px_merged_band_with_dashed_rule(self):
        # Create a 4-column table where body band is 120px tall (was below old tall_gap=180)
        # with a dashed horizontal divider halfway down at y=160.
        img = np.full((400, 1000, 3), 255, dtype=np.uint8)
        xs = [50, 300, 520, 760, 950]
        ys = [60, 100, 220]  # 120px tall band between y=100 and y=220
        for x in xs:
            cv2.line(img, (x, ys[0]), (x, ys[-1]), (0, 0, 0), 2)
        for y in ys:
            cv2.line(img, (xs[0], y), (xs[-1], y), (0, 0, 0), 2)
        # Faint/dashed horizontal divider inside the 120px band at y=160
        for x in range(xs[0] + 6, xs[-1] - 6, 16):
            cv2.line(img, (x, 160), (min(xs[-1] - 6, x + 9), 160), (0, 0, 0), 2)

        grid = detect_table_cells(img)
        # Expect header row + 2 split body rows = 3 rows total
        self.assertEqual(len(grid), 3)
        self.assertEqual(len(grid[0]), 4)

    def test_infer_summary_column_profiles(self):
        # img_w=2000 -> narrow_thresh=max(72, 84)=84
        # col0: 項目, col1: 金額 (wide=200 -> amount), col2: 百万 (narrow=50 -> single_digit), col3: 備考 (skip)
        cells_grid = [
            [(0, 0, 300, 40), (300, 0, 500, 40), (500, 0, 550, 40), (550, 0, 800, 40)],
            [(0, 40, 300, 80), (300, 40, 500, 80), (500, 40, 550, 80), (550, 40, 800, 80)],
        ]
        header_rows = [
            [("項目", 1.0), ("金額", 1.0), ("百万", 1.0), ("備考", 1.0)],
        ]
        profiles = _infer_summary_column_profiles(header_rows, cells_grid, img_w=2000)
        self.assertEqual(profiles, {1: "amount", 2: "single_digit"})

    def test_extract_structured_form_page_routes_summary_profiles(self):
        # Build synthetic 6-row x 4-col grid on a 2000px-wide image
        # Row 0: header ("項目", "金額", "万", "備考")
        # Row 1: normal row -> (free, amount, single_digit, free)
        # Row 2: 党費・会費 row -> (free, free, single_digit, free)
        # Row 3: mid-table header row ("区分", "金額", "万", "備考") -> (free, free, free, free)
        # Row 4: wide cell in col 2 (width 120 > 84) -> downgraded to "amount"
        img_bgr = np.full((300, 2000, 3), 255, dtype=np.uint8)
        cells_grid = [
            [(0, 0, 300, 40), (300, 0, 500, 40), (500, 0, 550, 40), (550, 0, 800, 40)],
            [(0, 40, 300, 80), (300, 40, 500, 80), (500, 40, 550, 80), (550, 40, 800, 80)],
            [(0, 80, 300, 120), (300, 80, 500, 120), (500, 80, 550, 120), (550, 80, 800, 120)],
            [(0, 120, 300, 160), (300, 120, 500, 160), (500, 120, 550, 160), (550, 120, 800, 160)],
            [(0, 160, 300, 200), (300, 160, 500, 200), (500, 160, 620, 200), (620, 160, 800, 200)],
        ]
        #Wait: header_rows_limit is min(3, len(cells_grid))=3, so put data rows starting at r_idx=3!
        cells_grid = [
            [(0, 0, 300, 30), (300, 0, 500, 30), (500, 0, 550, 30), (550, 0, 800, 30)],
            [(0, 30, 300, 60), (300, 30, 500, 60), (500, 30, 550, 60), (550, 30, 800, 60)],
            [(0, 60, 300, 90), (300, 60, 500, 90), (500, 60, 550, 90), (550, 60, 800, 90)],
            [(0, 90, 300, 120), (300, 90, 500, 120), (500, 90, 550, 120), (550, 90, 800, 120)],
            [(0, 120, 300, 150), (300, 120, 500, 150), (500, 120, 550, 150), (550, 120, 800, 150)],
            [(0, 150, 300, 180), (300, 150, 500, 180), (500, 150, 550, 180), (550, 150, 800, 180)],
            [(0, 180, 300, 210), (300, 180, 500, 210), (500, 180, 620, 210), (620, 180, 800, 210)],
        ]
        # Make each cell contain black ink so trim_cell_border doesn't skip it
        for row in cells_grid:
            for x1, y1, x2, y2 in row:
                img_bgr[y1 + 8 : y2 - 8, x1 + 8 : x2 - 8] = 0

        texts = [
            ["項目", "金額", "万", "備考"],
            ["", "", "", ""],
            ["", "", "", ""],
            ["寄附", "10000", "1", "メモ"],
            ["党費又は会費", "10人", "2", ""],
            ["区分", "金額", "万", "備考"],
            ["その他", "5000", "5", ""],
        ]
        recorded_profiles = []
        idx = {"r": 0, "c": 0}

        class FakeOcr:
            def recognize_cell(self, crop, column_profile="free"):
                r, c = idx["r"], idx["c"]
                recorded_profiles.append((r, c, column_profile))
                txt = texts[r][c]
                c += 1
                if c >= 4:
                    c = 0
                    r += 1
                idx["r"], idx["c"] = r, c
                return txt, 0.99

            def recognize_region(self, crop):
                return "", 0.99

        class FakeBmp:
            def to_pil(self):
                from PIL import Image
                return Image.fromarray(img_bgr[:, :, ::-1])

        class FakePage:
            def render(self, scale=1.0):
                return FakeBmp()

        class FakePdf:
            def __len__(self):
                return 1

            def __getitem__(self, i):
                return FakePage()

            def close(self):
                pass

        class FakePlumberPage:
            def extract_text(self):
                return ""

            def extract_tables(self):
                return []

        class FakePlumberDoc:
            pages = [FakePlumberPage()]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with (
            patch("pipeline.extractor.pdfplumber.open", return_value=FakePlumberDoc()),
            patch("pipeline.extractor.pdfium.PdfDocument", return_value=FakePdf()),
            patch("pipeline.extractor.detect_table_cells", return_value=cells_grid),
        ):
            extract_structured_form_page(
                "dummy.pdf", 1, form_no=2, ocr_engine=FakeOcr(), dpi=72, trim_cell_border=False
            )

        prof_map = {(r, c): p for r, c, p in recorded_profiles}
        # Header rows (0..2) all free
        for r in (0, 1, 2):
            for c in range(4):
                self.assertEqual(prof_map[(r, c)], "free")
        # Row 3 (寄附): normal data row
        self.assertEqual(
            [prof_map[(3, c)] for c in range(4)],
            ["free", "amount", "single_digit", "free"],
        )
        # Row 4 (党費又は会費): col1 downgraded to free for member count, col2 stays single_digit
        self.assertEqual(
            [prof_map[(4, c)] for c in range(4)],
            ["free", "free", "single_digit", "free"],
        )
        # Row 5 (区分 mid-table header): all free
        self.assertEqual(
            [prof_map[(5, c)] for c in range(4)],
            ["free", "free", "free", "free"],
        )
        # Row 6 (その他, wide col2=120 > 84): col2 downgraded from single_digit to amount
        self.assertEqual(
            [prof_map[(6, c)] for c in range(4)],
            ["free", "amount", "amount", "free"],
        )

    def test_parse_workers_spec(self):
        self.assertEqual(parse_workers_spec("npu:1,gpu:1,cpu:4"), ["npu", "gpu", "cpu", "cpu", "cpu", "cpu"])
        self.assertEqual(parse_workers_spec("npu:1, cpu:2"), ["npu", "cpu", "cpu"])
        self.assertEqual(parse_workers_spec(""), [])
        with self.assertRaises(ValueError):
            parse_workers_spec("tpu:1")

    def test_load_target_uids_filters_and_verified_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            pub_db = os.path.join(tmp, "public.db")
            base_db = os.path.join(tmp, "base.db")
            ver_json = os.path.join(tmp, "R7_verified.json")

            pconn = sqlite3.connect(pub_db)
            pconn.executescript(
                """
                CREATE TABLE organizations (
                    unique_entity_id TEXT PRIMARY KEY,
                    pref_code TEXT,
                    is_diet_member_related_org INTEGER,
                    is_fund_management_org INTEGER
                );
                CREATE TABLE reports (
                    report_uid INTEGER PRIMARY KEY,
                    org_unique_entity_id TEXT,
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
                INSERT INTO organizations VALUES ('o1', '42', 1, 0);
                INSERT INTO organizations VALUES ('o2', '34', 0, 1);
                INSERT INTO organizations VALUES ('o3', '42', 0, 0);
                INSERT INTO organizations VALUES ('o4', '13', 1, 1);
                INSERT INTO reports VALUES (1, 'o1', 100000, 0,0,0,0,0,0,0,0,0, 0,0,0);
                INSERT INTO reports VALUES (2, 'o2', 200000, 0,0,0,0,0,0,0,0,0, 0,0,0);
                INSERT INTO reports VALUES (3, 'o3', 300000, 0,0,0,0,0,0,0,0,0, 0,0,0);
                INSERT INTO reports VALUES (4, 'o4', 400000, 0,0,0,0,0,0,0,0,0, 0,0,0);
                """
            )
            pconn.commit()
            pconn.close()

            bconn = sqlite3.connect(base_db)
            bconn.row_factory = sqlite3.Row
            bconn.executescript(
                """
                CREATE TABLE form_02_summary (
                    report_uid INTEGER PRIMARY KEY,
                    income_current_year INTEGER, total_expense INTEGER,
                    dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                    donation_political_org INTEGER, donation_anonymous INTEGER,
                    business_income_total INTEGER, loan_income_total INTEGER,
                    grant_income_total INTEGER, other_income_total INTEGER,
                    ordinary_expense_total INTEGER, political_expense_total INTEGER
                );
                CREATE TABLE form_13_expense_summary (
                    report_uid INTEGER PRIMARY KEY,
                    ordinary_expense_total INTEGER, political_expense_total INTEGER, expense_grand_total INTEGER
                );
                INSERT INTO form_02_summary VALUES (1, 100000, 0, 0,0,0,0,0,0,0,0,0, 0,0);
                INSERT INTO form_02_summary VALUES (2, 200000, 0, 0,0,0,0,0,0,0,0,0, 0,0);
                INSERT INTO form_02_summary VALUES (3, 300000, 0, 0,0,0,0,0,0,0,0,0, 0,0);
                INSERT INTO form_02_summary VALUES (4, 400000, 0, 0,0,0,0,0,0,0,0,0, 0,0);
                """
            )
            bconn.commit()

            with open(ver_json, "w", encoding="utf-8") as f:
                json.dump({"x.pdf": {"report_uid": 4}}, f)

            excluded = load_verified_report_uids(ver_json)
            self.assertEqual(excluded, {4})

            self.assertEqual(
                load_target_uids(bconn, pub_db, min_diff=1, max_diff=10_000_000, pref_codes=["42"]),
                [3, 1],
            )
            self.assertEqual(
                load_target_uids(bconn, pub_db, min_diff=1, max_diff=10_000_000, diet_related_only=True, exclude_uids=excluded),
                [1],
            )
            self.assertEqual(
                load_target_uids(bconn, pub_db, min_diff=1, max_diff=10_000_000, fund_management_only=True, exclude_uids=excluded),
                [2],
            )
            self.assertEqual(
                load_target_uids(bconn, pub_db, min_diff=1, max_diff=10_000_000, exclude_pref_codes=["42"], exclude_uids=excluded),
                [2],
            )
            self.assertEqual(
                load_target_uids(bconn, pub_db, min_diff=1, max_diff=10_000_000, exclude_p3_p6=True, exclude_uids=excluded),
                [3],
            )
            bconn.close()

    def test_compute_effective_summary_diff_prefers_f13_expense_grand_total(self):
        from scripts.reocr_100m_targets import compute_effective_summary_diff

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE form_02_summary (
                report_uid INTEGER PRIMARY KEY,
                income_current_year INTEGER, total_expense INTEGER,
                dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                donation_political_org INTEGER, donation_anonymous INTEGER,
                business_income_total INTEGER, loan_income_total INTEGER,
                grant_income_total INTEGER, other_income_total INTEGER,
                ordinary_expense_total INTEGER, political_expense_total INTEGER
            );
            CREATE TABLE form_13_expense_summary (
                report_uid INTEGER PRIMARY KEY,
                ordinary_expense_total INTEGER, political_expense_total INTEGER, expense_grand_total INTEGER
            );
            INSERT INTO form_02_summary VALUES (1, 100, 280, 100, 0,0,0,0,0,0,0,0, NULL, NULL);
            INSERT INTO form_13_expense_summary VALUES (1, 110, 515, 11121810);
            """
        )
        st = compute_effective_summary_diff(conn, 1)
        self.assertEqual(st["te"], 11121810)
        self.assertEqual(st["exp_diff"], 11121185)
        conn.close()

    def test_sanitize_clears_inflated_f13_grand_total_ge_10m_only_when_contradictory(self):
        from pipeline.base_db.reconcile_summary import sanitize_form02_impossible_amounts

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, report_group_key TEXT);
            CREATE TABLE form_02_summary (
                report_uid INTEGER PRIMARY KEY, carry_over_prev INTEGER, income_current_year INTEGER,
                total_income INTEGER, total_expense INTEGER, carry_over_next INTEGER,
                dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                donation_political_org INTEGER, donation_anonymous INTEGER,
                business_income_total INTEGER, loan_income_total INTEGER,
                grant_income_total INTEGER, other_income_total INTEGER,
                ordinary_expense_total INTEGER, political_expense_total INTEGER,
                confidence_flags TEXT
            );
            CREATE TABLE form_13_expense_summary (
                report_uid INTEGER PRIMARY KEY,
                ordinary_expense_total INTEGER, political_expense_total INTEGER,
                exp_personnel INTEGER, exp_utility INTEGER, exp_supplies INTEGER, exp_office INTEGER,
                exp_org_activity INTEGER, exp_election INTEGER, exp_business_total INTEGER,
                exp_business_media INTEGER, exp_business_pr INTEGER, exp_business_party INTEGER,
                exp_business_other INTEGER, exp_research INTEGER, exp_grants INTEGER, exp_other INTEGER,
                expense_grand_total INTEGER, confidence_flags TEXT
            );
            -- UID 21258-like: f2_te=280, ord+pol=625, f13_gt=11121810 (inflated >5x & != bd)
            INSERT INTO base_reports VALUES (21258, 'R7|46|kagoshima_1');
            INSERT INTO form_02_summary VALUES (21258, 136, 144, 280, 280, 0, 0,144,0,0,0,0,0,0,0, NULL,NULL, NULL);
            INSERT INTO form_13_expense_summary(report_uid, ordinary_expense_total, political_expense_total, expense_grand_total)
                VALUES (21258, 110, 515, 11121810);
            -- Valid self-consistent f13 >=10M: f2_te=100, ord+pol=12000000, f13_gt=12000000 (must keep!)
            INSERT INTO base_reports VALUES (90001, 'R7|13|valid_1');
            INSERT INTO form_02_summary VALUES (90001, 0, 12000000, 12000000, 100, 0, 0,12000000,0,0,0,0,0,0,0, NULL,NULL, NULL);
            INSERT INTO form_13_expense_summary(report_uid, ordinary_expense_total, political_expense_total, expense_grand_total)
                VALUES (90001, 5000000, 7000000, 12000000);
            """
        )
        actions_bad = sanitize_form02_impossible_amounts(conn, 21258)
        self.assertTrue(any(a["reason"] == "f13_grand_ge_10M_5x_inflated_vs_f2_and_bd" for a in actions_bad))
        self.assertIsNone(conn.execute("SELECT expense_grand_total FROM form_13_expense_summary WHERE report_uid=21258").fetchone()[0])

        actions_ok = sanitize_form02_impossible_amounts(conn, 90001)
        self.assertFalse(any(a["reason"] == "f13_grand_ge_10M_5x_inflated_vs_f2_and_bd" for a in actions_ok))
        self.assertEqual(conn.execute("SELECT expense_grand_total FROM form_13_expense_summary WHERE report_uid=90001").fetchone()[0], 12000000)
        conn.close()

    def test_detect_table_cells_subdivide_tall_5row_bands(self):
        # Synthetic 3511x2482-proportioned form_05 table:
        # 2 header rows (93px) + 3 tall 5-row bands (462, 461, 460px) + 2 footer rows (98, 96px) = 7 bands -> 19 rows
        h, w = 2482, 3511
        img = np.full((h, w, 3), 255, dtype=np.uint8)
        xs = [200, 1094, 2075, 2277, 2918, 3202]
        ys = [250, 343, 436, 898, 1359, 1819, 1917, 2013]
        for x in xs:
            cv2.line(img, (x, ys[0]), (x, ys[-1]), (0, 0, 0), 3)
        for y in ys:
            cv2.line(img, (xs[0], y), (xs[-1], y), (0, 0, 0), 3)

        grid_default = detect_table_cells(img)
        self.assertEqual(len(grid_default), 7)

        grid_sub = detect_table_cells(img, subdivide_tall_bands=True)
        self.assertEqual(len(grid_sub), 19)
        self.assertEqual(len(grid_sub[0]), 5)

    def test_deskew_small_angle_recovers_tilted_table(self):
        from pipeline.extractor import _deskew_small_angle

        h, w = 1600, 2200
        base = np.full((h, w, 3), 255, dtype=np.uint8)
        xs = [180, 700, 1250, 1500, 2000]
        ys = [200, 280, 360, 440, 520, 600, 680, 760]
        for x in xs:
            cv2.line(base, (x, ys[0]), (x, ys[-1]), (0, 0, 0), 3)
        for y in ys:
            cv2.line(base, (xs[0], y), (xs[-1], y), (0, 0, 0), 3)

        # Tilt by 1.2 degrees clockwise (tilted downward to the right)
        mat = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), -1.2, 1.0)
        tilted = cv2.warpAffine(
            base,
            mat,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255),
        )
        grid_tilted = detect_table_cells(tilted)
        self.assertLess(len(grid_tilted), 3)

        deskewed, angle_deg = _deskew_small_angle(tilted)
        self.assertGreater(abs(angle_deg), 0.8)
        grid_fixed = detect_table_cells(deskewed)
        self.assertEqual(len(grid_fixed), 7)
        self.assertEqual(len(grid_fixed[0]), 4)

    def test_detect_table_cells_valley_k5_with_taller_headers(self):
        # Simulate real 7081 p.4 / 3199 p.9 geometry: headers=107px, 3 tall 5-row bands=476px, footers=110px
        h, w = 2482, 3511
        img = np.full((h, w, 3), 255, dtype=np.uint8)
        xs = [200, 1094, 2075, 2277, 2918, 3202]
        ys = [250, 357, 464, 940, 1415, 1890, 2000, 2110]
        for x in xs:
            cv2.line(img, (x, ys[0]), (x, ys[-1]), (0, 0, 0), 3)
        for y in ys:
            cv2.line(img, (xs[0], y), (xs[-1], y), (0, 0, 0), 3)
        # Put dark synthetic text strokes inside the 5 rows of each 476px band (narrower than table rule threshold)
        for b_start in (464, 940, 1415):
            for r_i in range(5):
                yc = b_start + 47 + r_i * 95
                for tx in range(260, 820, 46):
                    cv2.rectangle(img, (tx, yc - 18), (tx + 28, yc + 18), (40, 40, 40), -1)

        grid_sub = detect_table_cells(img, subdivide_tall_bands=True)
        self.assertEqual(len(grid_sub), 19)
        self.assertEqual(len(grid_sub[0]), 5)

    def test_compact_wide_digit_cell_packs_spaced_digits_only(self):
        from pipeline.extractor import compact_wide_digit_cell

        # Wide 980x92 dotted box cell with 6 widely spaced digits -> compacted tightly
        wide = np.full((92, 980, 3), 255, dtype=np.uint8)
        for k in range(6):
            x0 = 360 + k * 92
            cv2.rectangle(wide, (x0, 26), (x0 + 28, 68), (0, 0, 0), -1)
        packed, nd = compact_wide_digit_cell(wide)
        self.assertEqual(nd, 6)
        self.assertLess(packed.shape[1], 320)

        # Normal compact comma-formatted number -> returned unchanged
        tight = np.full((92, 980, 3), 255, dtype=np.uint8)
        for k in range(6):
            x0 = 600 + k * 34
            cv2.rectangle(tight, (x0, 26), (x0 + 24, 68), (0, 0, 0), -1)
        same, nd_tight = compact_wide_digit_cell(tight)
        self.assertEqual(nd_tight, 6)
        self.assertEqual(same.shape[1], 980)


if __name__ == "__main__":
    unittest.main()
