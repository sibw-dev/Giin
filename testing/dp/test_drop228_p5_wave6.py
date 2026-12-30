# -*- coding: utf-8 -*-
"""Unit tests for Drop 228: Pillar 1 OCR/non-pol rules, reconcile keys, protection guards, and idempotency."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    repair_political_org_ocr_misreads,
)
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.apply_drop228_p5_wave6 import apply_drop228


class TestDrop228P5Wave6(unittest.TestCase):
    def test_pillar1_ocr_repairs_and_fixed_point(self) -> None:
        cases = [
            ("自由民主党長崎県長崎市第十支都", "自由民主党長崎県長崎市第十支部"),
            ("自由民主党長崎県支部連合会", "自由民主党長崎県支部連合会"),
            ("自由民主党岡山県総支郎", "自由民主党岡山県総支部"),
            ("日本共産党南部地区委会員", "日本共産党南部地区委員会"),
            ("中国電力労働組合政治連盟岡山統括本括", "中国電力労働組合政治連盟岡山統括本部"),
            ("工藤彰三政経セミ十一", "工藤彰三政経セミナー"),
            ("香川県行政響士政治連盟", "香川県行政書士政治連盟"),
            ("社会民主主議フォーラム", "社会民主主義フォーラム"),
            ("自由民主党会計課", "自由民主党本部"),
            ("自由民主党福井県参議院理学区第三支部", "自由民主党福井県参議院選挙区第三支部"),
            ("五十嵐清後援会総連合会代表五十嵐清", "五十嵐清後援会総連合会"),
        ]
        for raw, expected in cases:
            out = repair_political_org_ocr_misreads(raw)
            self.assertEqual(out, expected, raw)
            # Fixed-point idempotency
            self.assertEqual(repair_political_org_ocr_misreads(out), out, out)

        # False-positive protection: parliamentary accounting offices and real place names
        for keep in ("衆議院事務局庶務部会計課", "参議院事務局庶務部会計課", "大分県目田市"):
            self.assertEqual(repair_political_org_ocr_misreads(keep), keep, keep)

    def test_non_political_vendors_and_protected_orgs(self) -> None:
        for np in (
            "情報社会研究所",
            "株式会社情報社会研究所",
            "政治広報システム研究所",
            "JAROS/21世紀フォーラム日本事務局",
            "雑草の会",
            "視覚障害者友情の会",
        ):
            self.assertTrue(is_explicit_non_political_corp_name(np), np)
        for pol in (
            "中国電力労働組合政治連盟広島統括本部",
            "日本自動車工業会政治活動委員会",
            "21世紀政策研究会",
            "自由民主党",
            "神奈川県トラック協会政策研究会",
        ):
            self.assertFalse(is_explicit_non_political_corp_name(pol), pol)

    def test_seiji_dantai_prefix_reconcile_key_only(self) -> None:
        # clean_name MUST NOT strip 政治団体 prefix unconditionally
        self.assertEqual(clean_name("政治団体まちだみらい").cleaned_text, "政治団体まちだみらい")
        keys = extract_political_org_reconcile_keys("政治団体まちだみらい")
        self.assertIn("政治団体まちだみらい", keys)
        self.assertIn("まちだみらい", keys)
        # Short name < 4 chars after stripping must not strip to tiny collision key
        short_keys = extract_political_org_reconcile_keys("政治団体正徳会")
        self.assertNotIn("正徳会", short_keys)

    def test_apply_drop228_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT, status TEXT DEFAULT 'active');
                CREATE TABLE entity_clusters (entity_id TEXT, unique_entity_id TEXT);
                CREATE TABLE core_organizations (entity_id TEXT PRIMARY KEY, org_name TEXT, pref_code TEXT);
                CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER DEFAULT 1, job_id INTEGER DEFAULT 1, page_no INTEGER, row_index INTEGER DEFAULT 0, confidence REAL DEFAULT 1.0, confidence_flags TEXT DEFAULT '[]', raw_text TEXT DEFAULT '', extracted_at TEXT DEFAULT '', row_kind TEXT DEFAULT 'detail', grantor_name_raw TEXT DEFAULT '', amount INTEGER, date_str TEXT, date_iso TEXT, office_address_raw TEXT DEFAULT '', cleaned_name TEXT, name_entity_key TEXT, cleaned_address TEXT DEFAULT '', address_entity_key TEXT DEFAULT '', prefecture TEXT DEFAULT '', entity_id TEXT);
                CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, row_index INTEGER DEFAULT 0, cleaned_name TEXT, name_entity_key TEXT, amount INTEGER, date_str TEXT, date_iso TEXT, donor_type TEXT, entity_id TEXT);
                CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER DEFAULT 1, job_id INTEGER DEFAULT 1, page_no INTEGER, row_index INTEGER DEFAULT 0, confidence REAL DEFAULT 1.0, confidence_flags TEXT DEFAULT '[]', raw_text TEXT DEFAULT '', extracted_at TEXT DEFAULT '', row_kind TEXT DEFAULT 'detail', item_category TEXT DEFAULT '', sub_category TEXT DEFAULT '', purpose_raw TEXT DEFAULT '', amount INTEGER, date_str TEXT, date_iso TEXT, payee_name_raw TEXT DEFAULT '', address_raw TEXT DEFAULT '', cleaned_name TEXT, name_entity_key TEXT, cleaned_address TEXT DEFAULT '', address_entity_key TEXT DEFAULT '', prefecture TEXT DEFAULT '', entity_id TEXT);
                CREATE TABLE form_16_grants_detail (id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, row_index INTEGER DEFAULT 0, cleaned_name TEXT, name_entity_key TEXT, amount INTEGER, entity_id TEXT);

                INSERT INTO entities VALUES ('6020001138501', 'corporation', '株式会社情報社会研究所', 'active');
                INSERT INTO entities VALUES ('D000000014195', 'political_org', 'JAROS/21世紀フォーラム日本事務局', 'active');
                INSERT INTO entities VALUES ('D000000002631', 'political_org', '情報社会研究所', 'active');
                INSERT INTO entities VALUES ('D000000042358', 'political_org', '中国電力労働組合政治連盟広島統新木氏', 'active');
                INSERT INTO entities VALUES ('D000000005059', 'political_org', '政治団体正德会', 'active');
                INSERT INTO entities VALUES ('D000000034209', 'political_org', '正徳会', 'active');
                INSERT INTO entities VALUES ('D000000023750', 'political_org', '21世紀政策研究会(鈴木 宗男)', 'active');
                INSERT INTO entities VALUES ('D000000000039', 'political_org', '21世紀政策研究会', 'active');
                INSERT INTO entities VALUES ('D000000013758', 'political_org', '自由民主党長崎県支部連合会', 'active');
                INSERT INTO entities VALUES ('D000000014823', 'political_org', '自由研究所', 'active');
                INSERT INTO entities VALUES ('D000000010458', 'political_org', 'はせ浩金沢市後援会', 'active');
                INSERT INTO entities VALUES ('D000000010469', 'political_org', '金沢市後援会', 'active');
                INSERT INTO entities VALUES ('D000000006677', 'political_org', '自由民主党岡山県支部連合会', 'active');
                INSERT INTO entities VALUES ('D000000005166', 'political_org', '参政党宮城県支部連合会', 'active');
                INSERT INTO entities VALUES ('D000000005429', 'political_org', '二勇尾尾荒九', 'active');
                INSERT INTO entities VALUES ('D000000000943', 'political_org', 'やまだ賢司後援会', 'active');
                INSERT INTO entities VALUES ('D000000016652', 'political_org', 'ありむら治子後援会', 'active');
                INSERT INTO entities VALUES ('D000000024695', 'political_org', '恭友会', 'active');
                INSERT INTO entities VALUES ('D000000001340', 'political_org', '自由民主党愛知県第十四選挙区支部', 'active');
                INSERT INTO core_organizations VALUES ('D000000034209', '正徳会', '29');
                INSERT INTO core_organizations VALUES ('D000000023750', '21世紀政策研究会(鈴木 宗男)', '00');
                INSERT INTO core_organizations VALUES ('D000000013758', '自由民主党長崎県支部連合会', '42');
                INSERT INTO core_organizations VALUES ('D000000010458', 'はせ浩金沢市後援会', '17');

                INSERT INTO form_15_political_expenses (id, report_uid, page_no, row_index, cleaned_name, amount, entity_id) VALUES
                  (399231, 9749, 147, 0, 'JAROS/21世紀フォーラム日本事務局', 1000000, 'D000000014195'),
                  (327396, 8731, 42, 4, '情報社会研究所', 3960000, 'D000000002631'),
                  (438047, 11637, 12, 0, 'やまだ賢司後援会', 1000, 'D000000000943'),
                  (438051, 11637, 12, 4, NULL, 10020000, NULL),
                  (438061, 11637, 12, 14, NULL, 100640000, NULL);
                INSERT INTO form_05_grant_income (id, report_uid, page_no, row_index, cleaned_name, amount, date_str, date_iso, entity_id) VALUES
                  (52508, 10265, 3, 0, '自由研究所', 11200000, NULL, NULL, 'D000000014823'),
                  (52509, 10265, 3, 1, '自由研究更地行記等ニテ', 27531, NULL, NULL, NULL),
                  (66817, 4309, 4, 0, '政党宮城県支部連合会', 252365, NULL, NULL, NULL),
                  (66818, 4309, 4, 1, '政党宮城県支部連合会', 66557, 'R7/2/13', '2025-02-13', NULL),
                  (66821, 4309, 4, 4, '二 の 計', 252365, NULL, NULL, NULL),
                  (38075, 5661, 6, 0, '(その5)', 3, NULL, NULL, NULL),
                  (38082, 5661, 6, 7, '日本共産党西部地区委員会', 1115746, 'R7/4/6', '2025-04-06', NULL),
                  (200000, 99999, 1, 0, 'anchor', 0, NULL, NULL, NULL);
                INSERT INTO form_07_donations (id, report_uid, page_no, row_index, cleaned_name, amount, date_str, date_iso, donor_type, entity_id) VALUES
                  (1066450, 11669, 6, 0, '21世紀政策研究会', 5388710, 'R7/3/24', '2025-03-24', '政治団体', 'D000000000039'),
                  (743420, 8370, 15, 0, '金沢市後援会', 2000001, NULL, NULL, '政治団体', 'D000000010469'),
                  (592678, 4604, 15, 2, '二勇尾尾荒九', 600792, NULL, NULL, '政治団体', 'D000000005429'),
                  (761107, 8630, 6, 0, '大野正雄', 300000, '07/01/20', '2025-01-20', '個人', NULL),
                  (761119, 8630, 6, 12, 'O: CONT', 8600000, NULL, NULL, '個人', NULL);
                INSERT INTO form_16_grants_detail (id, report_uid, page_no, row_index, cleaned_name, amount, entity_id) VALUES
                  (33269, 5661, 92, 0, '日本共産党西部地区委員会', 127281, NULL),
                  (1, 200, 1, 0, '政治団体正德会', 10000, 'D000000005059');
                """
            )
            conn.commit()
            try:
                r1 = apply_drop228(conn, execute=True)
                self.assertEqual(r1["dangling_after"], {})
                self.assertEqual(r1["part_a_non_pol_cleared"], 1)
                self.assertEqual(r1["part_a_corp_relinked"], 1)
                self.assertEqual(conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=399231").fetchone()[0], None)
                self.assertEqual(conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=327396").fetchone()[0], "6020001138501")
                self.assertEqual(conn.execute("SELECT canonical_name FROM entities WHERE entity_id='D000000042358'").fetchone()[0], "中国電力労働組合政治連盟広島統括本部")
                self.assertEqual(conn.execute("SELECT entity_id FROM form_16_grants_detail WHERE id=1").fetchone()[0], "D000000034209")
                self.assertEqual(conn.execute("SELECT COUNT(*), SUM(amount) FROM form_15_political_expenses WHERE report_uid=11637 AND page_no=12").fetchone(), (15, 640000))
                self.assertEqual(conn.execute("SELECT COUNT(*), SUM(amount) FROM form_05_grant_income WHERE report_uid=10265 AND page_no=3").fetchone(), (4, 426000))
                self.assertEqual(conn.execute("SELECT amount, date_str FROM form_05_grant_income WHERE id=38082").fetchone(), (115746, "R7/1/31"))
                self.assertEqual(conn.execute("SELECT amount FROM form_16_grants_detail WHERE id=33269").fetchone()[0], 1127281)
                self.assertEqual(conn.execute("SELECT cleaned_name, amount, entity_id FROM form_07_donations WHERE id=743420").fetchone(), ("はせ浩金沢市後援会", 2000000, "D000000010458"))
                self.assertEqual(conn.execute("SELECT cleaned_name, donor_type, entity_id FROM form_07_donations WHERE id=592678").fetchone(), ("荒尾勇二", "個人", None))
                self.assertIsNone(conn.execute("SELECT 1 FROM form_07_donations WHERE id=761119").fetchone())

                r2 = apply_drop228(conn, execute=True)
                for k in (
                    "part_a_non_pol_cleared", "part_a_corp_relinked", "part_a_ocr_repaired",
                    "part_b_r9691_and_hq_fixes", "part_c_d_hotspot_fixes", "part_d_pillar4_fixes",
                    "deleted_zero_ref_entities",
                ):
                    self.assertEqual(r2[k], 0, f"Run 2 not idempotent for {k}: {r2[k]}")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
