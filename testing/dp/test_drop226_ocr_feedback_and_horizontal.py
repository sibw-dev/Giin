# -*- coding: utf-8 -*-
"""Unit tests for Drop 226: ocr_feedback #186-#192, horizontal Families 1-5, and strict idempotency."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline import core_etl, domain as pfdb
from pipeline.cleansing.name import (
    is_explicit_non_political_corp_name,
    is_non_entity_reference_name,
    split_trailing_address_from_name,
)
from scripts.apply_drop226_ocr_feedback_and_horizontal import apply_drop226


class TestDrop226OcrFeedbackAndHorizontal(unittest.TestCase):
    def test_family1_receipt_no_and_protected(self) -> None:
        for bad in ("No.-7", "No.-11", "No.-13", "NO -0", "№12", "No.5"):
            self.assertTrue(is_non_entity_reference_name(bad), f"expected non-entity: {bad!r}")
        for ok in ("No.8PIZZERIA", "ホテルNo. 1高松", "株式会社INO.C", "MONO-MAKE"):
            self.assertFalse(is_non_entity_reference_name(ok), f"should protect: {ok!r}")

    def test_family2_pure_purpose_and_protected(self) -> None:
        for bad in (
            "寄附交付金", "交付金", "会費", "調査研究費として", "自己資金の返還",
            "借入金の返済", "借入金返済", "振込", "政務活動費 按分1/2",
            "政務活動費と按分1/3(2/10~)", "の 寄附に対しての返金", "た、小分類した費目ごとに別",
        ):
            self.assertTrue(is_non_entity_reference_name(bad), f"expected non-entity: {bad!r}")
        for ok in ("消費税をなくす全国の会", "消費税廃止各界連絡会", "加田裕之 (調研費)", "森田ビル通商株式会社(光熱 費)"):
            self.assertFalse(is_non_entity_reference_name(ok), f"should protect: {ok!r}")

    def test_family3b_split_trailing_address_and_protected(self) -> None:
        cases = [
            (
                "一般社団法人野田総合政策研究所東京都港区虎ノ門1-16-2 岩尾ビル3階",
                ("一般社団法人野田総合政策研究所", "東京都港区虎ノ門1-16-2 岩尾ビル3階"),
            ),
            (
                "有限会社ライフファクトリー東京都江戸川区中葛西5-16-2-702",
                ("有限会社ライフファクトリー", "東京都江戸川区中葛西5-16-2-702"),
            ),
            (
                "山下良一長崎県長崎市若葉町14-12-2F",
                ("山下良一", "長崎県長崎市若葉町14-12-2F"),
            ),
            (
                "京王観光株式会社東京第2支店東京都新宿区新宿2-3-10 新宿御苑ビル2階",
                ("京王観光株式会社東京第2支店", "東京都新宿区新宿2-3-10 新宿御苑ビル2階"),
            ),
        ]
        for raw, expected in cases:
            self.assertEqual(split_trailing_address_from_name(raw), expected, raw)

        for untouched in (
            "ローソン春日三丁目店",
            "三州屋銀座1階",
            "シヅカ洋菓子店銀座5丁目",
            "株式会社草階建築設計事務所",
            "二階俊博",
            "東京都新宿区市谷本村町3-20新盛堂ビル4階",
            "自由民主党東京都参議院比例区第六十二支部",
            "福岡県庁",
        ):
            self.assertEqual(split_trailing_address_from_name(untouched), (untouched, ""), untouched)

    def test_family4_non_political_branch_and_protected(self) -> None:
        for non_pol in (
            "社)全日本司厨士協会関東総合地方本部静岡県東部支部",
            "新潟県建設業協会糸魚川支部",
            "関東信越税理士会茨城県支部連合会",
            "公益社団法人国民文化研究会",
            "一般社団法人千葉県宅地建物取引業協会南総支部",
            "東京都トラック協会足立支部",
            "全国賃貸管理ビジネス協会関東支部",
            "(財)国策研究会",
        ):
            self.assertTrue(is_explicit_non_political_corp_name(non_pol), non_pol)
            self.assertEqual(core_etl._infer_counterparty_entity_class("不明", non_pol), "unidentified_corp", non_pol)

        for pol in (
            "社会民主主義フォーラム",
            "一般財団法人国民政治協会",
            "全国警備業連盟",
            "戸塚区歯科医師会連盟",
            "日本会議栃木県議会議員連盟",
            "全国老人保健施設連盟",
            "神奈川県トラック協会政策研究会",
            "自由民主党東京都支部連合会",
        ):
            self.assertFalse(is_explicit_non_political_corp_name(pol), f"should protect: {pol!r}")

    def test_family5a_corp_abbrev_and_surname_protection(self) -> None:
        for corp in (
            "株 Ambee",
            "株DDM",
            "一財) 熊本テルサ",
            "公財)名古屋市文化振興事業団",
            "(独法)日本高速道路保有・債務返済機構",
            "有カタプルト・コーポレーション",
            "NPOグッドアース",
            "Msquare MIZUKI Color&Image Office",
        ):
            self.assertEqual(pfdb.infer_recipient_type(corp), "法人その他の団体", corp)
        for person in ("合田 恒彬", "服部 有実子", "奥本 有里", "鶴見 有史"):
            self.assertEqual(pfdb.infer_recipient_type(person), "個人", person)

    def test_family5b_date_chains(self) -> None:
        for bad in ("R7. 20", "R7/2/28 R7/2/28", "R7/5/30 R7/6/30 R7/7/31", "2025年2月28日", "R7/9", "令 7.12.30", "令 7.11.30"):
            self.assertTrue(is_non_entity_reference_name(bad), f"expected non-entity: {bad!r}")

    def test_apply_drop226_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT, entity_key TEXT, status TEXT DEFAULT 'active');
                CREATE TABLE entity_clusters (entity_id TEXT, unique_entity_id TEXT);
                CREATE TABLE base_reports (report_uid INTEGER PRIMARY KEY, fiscal_year TEXT, org_entity_id TEXT);
                CREATE TABLE r7_org_catalog (org_key TEXT, report_uid INTEGER);
                CREATE TABLE form_01_cover (report_uid INTEGER, fiscal_year TEXT, org_entity_id TEXT, office_address_raw TEXT);
                CREATE TABLE form_05_grant_income (id INTEGER PRIMARY KEY, report_uid INTEGER, page_no INTEGER, office_address_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, entity_id TEXT);
                CREATE TABLE form_07_donations (id INTEGER PRIMARY KEY, report_uid INTEGER, donor_name_raw TEXT, cleaned_name TEXT, name_entity_key TEXT, address_raw TEXT, entity_id TEXT);
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY, report_uid INTEGER, file_id INTEGER, job_id INTEGER, page_no INTEGER,
                    row_index INTEGER, extracted_at TEXT, row_kind TEXT, item_category TEXT, purpose_raw TEXT,
                    amount INTEGER, date_str TEXT, payee_name_raw TEXT, cleaned_name TEXT, name_entity_key TEXT,
                    address_raw TEXT, entity_id TEXT
                );

                INSERT INTO base_reports VALUES (22765, 'R7', 'D000000053028');
                INSERT INTO r7_org_catalog VALUES ('22:DISS:立憲民主党静岡県第1区総支部', 22765);
                INSERT INTO form_01_cover VALUES (22765, 'R7', 'D000000053028', '静岡市');

                INSERT INTO entities VALUES ('D000000053028', 'political_org', '立憲民主党静岡県第1区総支部', 'k0', 'active');
                INSERT INTO entities VALUES ('D000000019980', 'political_org', '社)全日本司厨士協会関東総合地方本部静岡県東部支部', 'k1', 'active');
                INSERT INTO entities VALUES ('P000000086677', 'individual', '株 Ambee', 'k2', 'active');
                INSERT INTO entities VALUES ('P000000078273', 'individual', 'No.-7', 'k3', 'active');
                INSERT INTO entities VALUES ('U000000034470', 'unidentified_corp', '一般社団法人野田総合政策研究所東京都港区虎ノ門1-16-2 岩尾ビル3階', 'k4', 'active');
                INSERT INTO entities VALUES ('P000000122264', 'individual', '合田 恒彬', 'k5', 'active');
                INSERT INTO entities VALUES ('D000000017609', 'political_org', '社会民主主義フォーラム', 'k6', 'active');
                INSERT INTO entities VALUES ('6380001006374', 'corporation', '不二石橋印刷株式会社', 'k7', 'active');

                INSERT INTO form_15_political_expenses VALUES (1, 13746, 1, 1, 17, 6, 'now', 'detail', '組織活動費', '会費', 11000, 'R7/7/8', '社)全日本司厨士協会関東総合地方本部静岡県東部支部', '社)全日本司厨士協会関東総合地方本部静岡県東部支部', 'k1', '静岡県', 'D000000019980');
                INSERT INTO form_15_political_expenses VALUES (2, 100, 1, 1, 1, 0, 'now', 'detail', '組織活動費', '委託', 100000, 'R7/1/1', '株 Ambee', '株 Ambee', 'k2', '東京都', 'P000000086677');
                INSERT INTO form_15_political_expenses VALUES (3, 100, 1, 1, 1, 1, 'now', 'detail', '組織活動費', '広告', 52800, 'R7/1/2', 'No.-7', 'No.-7', 'k3', NULL, 'P000000078273');
                INSERT INTO form_15_political_expenses VALUES (4, 13419, 1, 1, 1, 0, 'now', 'detail', '組織活動費', '会費', 200000, 'R7/1/3', '一般社団法人野田総合政策研究所東京都港区虎ノ門1-16-2 岩尾ビル3階', '一般社団法人野田総合政策研究所東京都港区虎ノ門1-16-2 岩尾ビル3階', 'k4', NULL, 'U000000034470');
                INSERT INTO form_15_political_expenses VALUES (5, 100, 1, 1, 1, 2, 'now', 'detail', '組織活動費', '報酬', 50000, 'R7/1/4', '合田 恒彬', '合田 恒彬', 'k5', '東京都', 'P000000122264');
                INSERT INTO form_15_political_expenses VALUES (6, 100, 1, 1, 1, 3, 'now', 'detail', '組織活動費', '会費', 50000, 'R7/1/5', '社会民主主義フォーラム', '社会民主主義フォーラム', 'k6', '東京都', 'D000000017609');
                INSERT INTO form_15_political_expenses VALUES (334466, 9106, 1, 1, 16, 2, 'now', 'detail', '宣伝事業費', '"', 52800, 'R7.04.14', 'No.-7', 'No.-7', 'k3', NULL, 'P000000078273');
                """
            )
            conn.commit()
            try:
                r1 = apply_drop226(conn, execute=True)
                self.assertEqual(r1["r22765_detached_r6"], 1)
                self.assertEqual(r1["part_b_addr_splits"], 1)
                self.assertEqual(r1["part_c_f4_d_reclass"], 1)
                self.assertEqual(r1["part_c_f5a_p_reclass"], 1)
                self.assertEqual(r1["part_d_non_entity_cleared"], 1)
                self.assertEqual(r1["deleted_zero_ref_entities"], 4)
                self.assertEqual(r1["dangling_after"], {})

                self.assertEqual(conn.execute("SELECT fiscal_year FROM base_reports WHERE report_uid=22765").fetchone()[0], "R6")
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM r7_org_catalog WHERE report_uid=22765").fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=334466").fetchone()[0], "6380001006374")
                self.assertEqual(conn.execute("SELECT cleaned_name, address_raw FROM form_15_political_expenses WHERE id=4").fetchone(), ("一般社団法人野田総合政策研究所", "東京都港区虎ノ門1-16-2 岩尾ビル3階"))
                self.assertEqual(conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=5").fetchone()[0], "P000000122264")
                self.assertEqual(conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=6").fetchone()[0], "D000000017609")

                r2 = apply_drop226(conn, execute=True)
                for k in (
                    "r22765_detached_r6", "part_a_updates", "part_a_deletes", "part_a_inserts",
                    "part_b_addr_splits", "part_c_f4_d_reclass", "part_c_f5a_p_reclass",
                    "part_d_non_entity_cleared", "deleted_zero_ref_entities",
                ):
                    self.assertEqual(r2[k], 0, f"Run 2 not idempotent for {k}: {r2[k]}")
                self.assertEqual(r2["dangling_after"], {})
            finally:
                conn.close()

    def test_core_etl_non_pol_corp_guard_and_unmerge(self) -> None:
        self.assertFalse(core_etl._is_clear_political_org_name("社)全日本司厨士協会関東総合地方本部静岡県東部支部"))
        self.assertFalse(core_etl._is_clear_political_org_name("全国賃貸管理ビジネス協会関東支部"))
        self.assertTrue(core_etl._is_clear_political_org_name("東京都社会保険労務士政治連盟中央統括支部"))
        self.assertTrue(core_etl._is_clear_political_org_name("自由民主党東京都支部連合会"))

        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(
                """
                CREATE TABLE entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT,
                    canonical_name TEXT,
                    entity_key TEXT,
                    prefecture TEXT DEFAULT '',
                    pref_code TEXT DEFAULT '00',
                    occupation TEXT DEFAULT '',
                    diet_member_id TEXT DEFAULT '',
                    corporate_number TEXT DEFAULT '',
                    private_address_key TEXT DEFAULT '',
                    status TEXT DEFAULT 'active',
                    merged_into_id TEXT DEFAULT '',
                    created_at TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                );
                CREATE TABLE entity_clusters (
                    entity_id TEXT PRIMARY KEY,
                    unique_entity_id TEXT,
                    reason TEXT,
                    updated_at TEXT
                );
                CREATE TABLE unique_entity_redirects (
                    old_unique_entity_id TEXT PRIMARY KEY,
                    new_unique_entity_id TEXT,
                    reason TEXT,
                    merged_at TEXT
                );
                CREATE TABLE core_organizations (
                    entity_id TEXT PRIMARY KEY,
                    org_name TEXT,
                    pref_code TEXT
                );
                CREATE TABLE core_reports (
                    report_uid INTEGER PRIMARY KEY,
                    org_entity_id TEXT,
                    fiscal_year TEXT
                );
                CREATE TABLE core_income_lines (
                    report_uid INTEGER,
                    donor_entity_id TEXT
                );
                CREATE TABLE core_expense_lines (
                    report_uid INTEGER,
                    recipient_org_entity_id TEXT,
                    payee_entity_id TEXT
                );
                INSERT INTO entities (entity_id, entity_type, canonical_name, pref_code) VALUES
                    ('D000000019980', 'political_org', '社)全日本司厨士協会関東総合地方本部静岡県東部支部', '22'),
                    ('U000000040097', 'unidentified_corp', '社)全日本司厨士協会関東総合地方本部静岡県東部支部', '00');
                INSERT INTO entity_clusters VALUES
                    ('D000000019980', 'D000000019980', 'sync_initial', '2026-12-12T00:00:00Z'),
                    ('U000000040097', 'D000000019980', 'corp_to_counterparty_pol_org_reconcile', '2026-12-30T04:00:00Z');
                INSERT INTO unique_entity_redirects VALUES
                    ('U000000040097', 'D000000019980', 'corp_to_counterparty_pol_org_reconcile', '2026-12-30T04:00:00Z');
                """
            )
            stats = core_etl.reconcile_political_org_clusters(
                conn,
                org_map={},
                pending_org_merges={},
                muni_full=set(),
                muni_stems=set(),
            )
            self.assertEqual(stats["non_pol_corp_unmerged"], 1)
            self.assertEqual(stats["corp_to_counterparty_pol_org_merged"], 0)
            row = conn.execute(
                "SELECT unique_entity_id, reason FROM entity_clusters WHERE entity_id = 'U000000040097'"
            ).fetchone()
            self.assertEqual(row, ("U000000040097", "non_pol_corp_guard"))
            redir_cnt = conn.execute(
                "SELECT COUNT(*) FROM unique_entity_redirects WHERE old_unique_entity_id = 'U000000040097'"
            ).fetchone()[0]
            self.assertEqual(redir_cnt, 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
