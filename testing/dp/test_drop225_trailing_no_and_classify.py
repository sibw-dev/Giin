# -*- coding: utf-8 -*-
"""Unit tests for Drop 225: trailing checkmark 'ノ' cleanup, entity classification fixes, and idempotency."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline import core_etl, domain as pfdb
from pipeline.base_db import init_base_db_schema
from pipeline.cleansing.name import clean_name, strip_trailing_checkmark_no
from pipeline.core_etl import build_core
from pipeline.entity_id.registry import register_or_get_entity
from scripts.apply_drop225_trailing_no_and_classify import apply_drop225
from testing.dp._fixtures import StubAddrResolver


class TestDrop225TrailingNoAndClassify(unittest.TestCase):
    def test_strip_trailing_checkmark_no_positive_and_protected(self) -> None:
        # Positive: spaced, kanji, hiragana, punctuation, repeated katakana, org loanword suffix
        positives = [
            ("山野秀男ノ", "山野秀男"),
            ("櫻田義孝ノ", "櫻田義孝"),
            ("横畑和幸後援会連合会ノ", "横畑和幸後援会連合会"),
            ("兵庫維新の会ノ", "兵庫維新の会"),
            ("下田商事株式会社ノ", "下田商事株式会社"),
            ("日本郵便株式会社 ノ", "日本郵便株式会社"),
            ("Fithe ノ", "Fithe"),
            ("鉄板居酒屋武蔵 ノ", "鉄板居酒屋武蔵"),
            ("万両 肥後橋店ノ", "万両 肥後橋店"),
            ("吉武 みゆきノ", "吉武 みゆき"),
            ("有限会社末広・ノ", "有限会社末広・"),
            ("会田タケノノ", "会田タケノ"),
            ("第一木村ビルノ", "第一木村ビル"),
            ("公明党出版サービスノ", "公明党出版サービス"),
            ("株式会社クレディセゾンノ", "株式会社クレディセゾン"),
            ("淡路島観光ホテルノ", "淡路島観光ホテル"),
            ("山和モータースノ", "山和モータース"),
            ("株式会社プリントパックノ", "株式会社プリントパック"),
            ("衆議院議員笹川博義政経セミナーノ", "衆議院議員笹川博義政経セミナー"),
            ("宮川包装資材株式会社/ノ", "宮川包装資材株式会社/"),
            ("月芸州ミナミナモナ.ノ", "月芸州ミナミナモナ."),
        ]
        for raw, expected in positives:
            self.assertEqual(strip_trailing_checkmark_no(raw), expected, f"raw={raw!r}")

        # Negative: genuine katakana corporate/person names ending in ノ & guarded くとうてノ
        protected = [
            "株式会社ヤマノ",
            "株式会社ボンジョルノ",
            "株式会社アクアジオテクノ",
            "株式会社タカノ",
            "株式会社ナカノ",
            "株式会社ヒラノ",
            "株式会社ニシノ",
            "株式会社オクノ",
            "株式会社クサノ",
            "株式会社ミズノ",
            "有限会社ピアノ",
            "ホテルリバージュアケボノ",
            "株式会社ホテルモリノ",
            "合同会社オレノ",
            "南 キヨノ",
            "佐々木 ソノ",
            "東海フミノ",
            "木村チヨノ",
            "野津 イソノ",
            "富士フイルムビジネスイノ",
            "株式会社スタジオくとうてノ",
            "ノ",
        ]
        for nm in protected:
            self.assertEqual(strip_trailing_checkmark_no(nm), nm, f"should protect {nm!r}")

    def test_clean_name_and_entity_class_fix(self) -> None:
        self.assertEqual(clean_name("横畑和幸後援会連合会ノ").cleaned_text, "横畑和幸後援会連合会")
        self.assertEqual(clean_name("日本郵便株式会社 ノ").cleaned_text, "日本郵便株式会社")
        self.assertEqual(clean_name("株式会社ボンジョルノ").cleaned_text, "株式会社ボンジョルノ")

        # _infer_counterparty_entity_class fix (is_political_org_hint / is_organization)
        self.assertEqual(core_etl._infer_counterparty_entity_class("不明", "横畑和幸後援会連合会"), "political_org")
        self.assertEqual(core_etl._infer_counterparty_entity_class("不明", "東京法務局"), "unidentified_corp")
        self.assertEqual(core_etl._infer_counterparty_entity_class("不明", "山田太郎"), "individual")

        # domain.infer_recipient_type shop/gov additions & surname protection
        for org_nm in ("東京法務局", "法務省", "栗原駐車場", "鉄板居酒屋武蔵", "万両肥後橋店", "広東菜館群愛飯店本店", "NECネクサソリューショ"):
            self.assertEqual(pfdb.infer_recipient_type(org_nm), "法人その他の団体", org_nm)
        for person_nm in ("山田太郎", "本田一郎", "小川花子", "花園健太"):
            self.assertEqual(pfdb.infer_recipient_type(person_nm), "個人", person_nm)

    def test_apply_drop225_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            nta_db = Path(td) / "nta.db"

            ncon = sqlite3.connect(nta_db)
            ncon.execute(
                "CREATE TABLE nta_corporations (corporate_number TEXT PRIMARY KEY, name TEXT, entity_key TEXT)"
            )
            ncon.execute(
                "INSERT INTO nta_corporations VALUES ('3140001008109', '株式会社シンエー', '株式会社シンエー')"
            )
            ncon.commit()
            ncon.close()

            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT,
                    canonical_name TEXT,
                    entity_key TEXT,
                    status TEXT DEFAULT 'active'
                );
                CREATE TABLE entity_clusters (
                    entity_id TEXT,
                    unique_entity_id TEXT
                );
                CREATE TABLE form_01_cover (
                    report_uid INTEGER,
                    org_entity_id TEXT,
                    representative_name_raw TEXT,
                    diet_candidate_name TEXT,
                    diet_candidates_json TEXT
                );
                CREATE TABLE form_07_donations (
                    id INTEGER PRIMARY KEY,
                    report_uid INTEGER,
                    donor_category TEXT,
                    donor_name_raw TEXT,
                    cleaned_name TEXT,
                    name_entity_key TEXT,
                    entity_id TEXT
                );
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY,
                    report_uid INTEGER,
                    payee_name_raw TEXT,
                    cleaned_name TEXT,
                    name_entity_key TEXT,
                    address_raw TEXT,
                    entity_id TEXT
                );
                INSERT INTO entities VALUES ('P000000000001', 'individual', '山野秀男ノ', '山野秀男ノ', 'active');
                INSERT INTO entities VALUES ('U000000001122', 'unidentified_corp', '株式会社シンエーノ', '株式会社シンエーノ', 'active');
                INSERT INTO entities VALUES ('3140001008109', 'corporation', '株式会社シンエー', '株式会社シンエー', 'active');
                INSERT INTO entities VALUES ('P000000000002', 'individual', '東京法務局', '東京法務局', 'active');
                INSERT INTO entities VALUES ('7010401022924', 'corporation', 'NECネクサソリューションズ株式会社', 'NECネクサソリューションズ株式会社', 'active');
                INSERT INTO entities VALUES ('8010401021784', 'corporation', 'NECキャピタルソリューション株式会社', 'NECキャピタルソリューション株式会社', 'active');
                INSERT INTO entities VALUES ('P000000000003', 'individual', '山田太郎', '山田太郎', 'active');
                INSERT INTO entities VALUES ('U000000004543', 'unidentified_corp', '株式会社スタジオくとうてノ', '株式会社スタジオくとうてノ', 'active');
                INSERT INTO entities VALUES ('D000000002790', 'political_org', '安部幸子ノ', '安部幸子ノ', 'active');

                INSERT INTO form_01_cover VALUES (22361, NULL, '桃田 /', '桃王 健吾ノ', '[{"name": "桃王 健吾ノ", "office": "参議院議員"}]');
                INSERT INTO form_07_donations VALUES (1, 1612, '政治団体', '安部幸子ノ', '安部幸子ノ', '安部幸子ノ', 'D000000002790');
                INSERT INTO form_07_donations VALUES (2, 100, '個人', '山野秀男ノ', '山野秀男ノ', '山野秀男ノ', 'P000000000001');
                INSERT INTO form_07_donations VALUES (3, 100, '個人', '山田太郎', '山田太郎', '山田太郎', 'P000000000003');
                INSERT INTO form_15_political_expenses VALUES (10, 200, '株式会社シンエーノ', '株式会社シンエーノ', '株式会社シンエーノ', '兵庫県', 'U000000001122');
                INSERT INTO form_15_political_expenses VALUES (11, 200, '東京法務局', '東京法務局', '東京法務局', '東京都', 'P000000000002');
                INSERT INTO form_15_political_expenses VALUES (255083, 2196, '株式会社スタジオくとうてノ', '株式会社スタジオくとうてノ', '株式会社スタジオくとうてノ', '大阪市', 'U000000004543');
                INSERT INTO form_15_political_expenses VALUES (20, 9691, 'NECネクサソリューショ', NULL, NULL, '東京都港区芝3-23-1', NULL);
                INSERT INTO form_15_political_expenses VALUES (21, 9691, 'NECキャピタルソリュー', NULL, NULL, '東京都港区港南2-15-3', NULL);
                """
            )
            conn.commit()

            try:
                # Dry run makes no changes
                dr = apply_drop225(conn, nta_db_path=nta_db, execute=False)
                self.assertEqual(dr["cover_fixed"], 1)
                self.assertEqual(dr["visual_kutouten_fixed"], 1)
                self.assertEqual(dr["donor_cat_fixed"], 1)
                self.assertEqual(dr["nec_rows_fixed"], 2)
                self.assertGreaterEqual(dr["tier1_rows_updated"], 2)
                self.assertEqual(dr["tier2_nta_rows_updated"], 1)
                self.assertEqual(dr["stale_p_reclassified_rows"], 1)
                self.assertEqual(dr["dangling_after"], {})

                # Execute Run 1
                r1 = apply_drop225(conn, nta_db_path=nta_db, execute=True)
                self.assertEqual(r1["cover_fixed"], 1)
                self.assertEqual(r1["visual_kutouten_fixed"], 1)
                self.assertEqual(r1["donor_cat_fixed"], 1)
                self.assertEqual(r1["nec_rows_fixed"], 2)
                self.assertEqual(r1["tier2_nta_rows_updated"], 1)
                self.assertEqual(r1["stale_p_reclassified_rows"], 1)
                self.assertGreaterEqual(r1["deleted_zero_ref_entities"], 4)
                self.assertEqual(r1["dangling_after"], {})

                # Verify spot values
                self.assertEqual(
                    conn.execute("SELECT diet_candidate_name FROM form_01_cover WHERE report_uid=22361").fetchone()[0],
                    "椛田 健吾",
                )
                self.assertEqual(
                    conn.execute("SELECT cleaned_name FROM form_15_political_expenses WHERE id=255083").fetchone()[0],
                    "株式会社スタジオくとうてん",
                )
                self.assertEqual(
                    conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=10").fetchone()[0],
                    "3140001008109",
                )
                self.assertEqual(
                    conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=20").fetchone()[0],
                    "7010401022924",
                )
                self.assertEqual(
                    conn.execute("SELECT entity_id FROM form_15_political_expenses WHERE id=21").fetchone()[0],
                    "8010401021784",
                )
                self.assertEqual(
                    conn.execute("SELECT entity_id FROM form_07_donations WHERE id=3").fetchone()[0],
                    "P000000000003",
                )

                # Execute Run 2 -> strict 0/0/0/0 idempotency
                r2 = apply_drop225(conn, nta_db_path=nta_db, execute=True)
                for k in (
                    "cover_fixed",
                    "visual_kutouten_fixed",
                    "donor_cat_fixed",
                    "nec_rows_fixed",
                    "tier1_rows_updated",
                    "tier2_nta_rows_updated",
                    "stale_p_reclassified_rows",
                    "stale_no_entity_links_cleared",
                    "deleted_zero_ref_entities",
                ):
                    self.assertEqual(r2[k], 0, f"Run 2 not idempotent for {k}: {r2[k]}")
                self.assertEqual(r2["dangling_after"], {})
            finally:
                conn.close()

    def test_step_d2_clears_stale_no_entity_links_and_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "base.db"
            conn = sqlite3.connect(db)
            conn.executescript(
                """
                CREATE TABLE entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT,
                    canonical_name TEXT,
                    entity_key TEXT,
                    status TEXT DEFAULT 'active'
                );
                CREATE TABLE form_07_donations (
                    id INTEGER PRIMARY KEY,
                    report_uid INTEGER,
                    donor_category TEXT,
                    donor_name_raw TEXT,
                    cleaned_name TEXT,
                    name_entity_key TEXT,
                    entity_id TEXT
                );
                INSERT INTO entities VALUES ('U000000009238', 'unidentified_corp', '前田会計事務所ノ', '前田会計事務所ノ', 'active');
                INSERT INTO entities VALUES ('U000000009233', 'unidentified_corp', '株式会社サンワライフ ノ', '株式会社サンワライフノ', 'active');
                INSERT INTO form_07_donations VALUES (1, 100, '法人その他の団体', '前田会計事務所', '前田会計事務所', '前田会計事務所', 'U000000009238');
                INSERT INTO form_07_donations VALUES (2, 100, '法人その他の団体', '(株)サンワライフ', '株式会社サンワライフノ', '株式会社サンワライフノ', 'U000000009233');
                """
            )
            conn.commit()
            try:
                r1 = apply_drop225(conn, nta_db_path=None, execute=True)
                self.assertEqual(r1["stale_no_entity_links_cleared"], 2)
                self.assertEqual(r1["deleted_zero_ref_entities"], 2)
                self.assertEqual(r1["dangling_after"], {})
                rows = conn.execute(
                    "SELECT id, cleaned_name, name_entity_key, entity_id FROM form_07_donations ORDER BY id"
                ).fetchall()
                self.assertEqual(rows[0], (1, "前田会計事務所", "前田会計事務所", None))
                self.assertEqual(rows[1], (2, "株式会社サンワライフ", "株式会社サンワライフ", None))

                r2 = apply_drop225(conn, nta_db_path=None, execute=True)
                self.assertEqual(r2["stale_no_entity_links_cleared"], 0)
                self.assertEqual(r2["deleted_zero_ref_entities"], 0)
                self.assertEqual(r2["dangling_after"], {})
            finally:
                conn.close()

    def test_ditto_expansion_with_trailing_no_survives_build_core(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text('window.DIET_DATA = {"members": []};\n', encoding="utf-8")
            Path(member_db).write_text(json.dumps({"lookup_index": {}, "meta": {}}), encoding="utf-8")
            Path(pages_csv).write_text(
                "都道府県,年度,区分,URL,遷移ルール,備考\n東京都,令和7年,直リンク,https://example.com/t,DIRECT,\n",
                encoding="utf-8-sig",
            )
            db_path = tdir / "base.db"
            conn = sqlite3.connect(db_path)
            try:
                init_base_db_schema(conn)
                org_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="テスト後援会", entity_key="テスト後援会", pref_code="13"
                )
                conn.execute(
                    """
                    INSERT INTO base_reports(
                        report_uid, fiscal_year, pref_code, jurisdiction_type,
                        report_group_key, org_name_listed, org_entity_id, filing_type,
                        revision_no, is_active, created_at, updated_at
                    ) VALUES (1001, 'R7', '13', 'prefecture', 'R7|13|テスト後援会|regular|0', 'テスト後援会', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) VALUES (1, 1001, 1, 1, 't.pdf', 'h', 2, 'https://example.com/t.pdf', 'now')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (1, 1, 1, 1, 'done', 'now')"
                )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_other) VALUES (1001, 1, 1, 1, 0, 'now', 'テスト後援会', 1)"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, total_income, income_current_year, total_expense, carry_over_prev, carry_over_next, donation_political_org) VALUES (1001, 1, 1, 1, 0, 'now', 200000, 200000, 0, 0, 200000, 200000)"
                )
                conn.execute(
                    """
                    INSERT INTO form_07_donations(
                        report_uid, file_id, job_id, page_no, row_index, extracted_at,
                        row_kind, donor_category, donor_name_raw, cleaned_name,
                        amount, address_raw, prefecture, entity_id
                    ) VALUES
                        (1001, 1, 1, 2, 0, 'now', 'detail', '政治団体', '日本行政書士政治連盟ノ', '日本行政書士政治連盟ノ', 100000, '東京都目黒区青葉台3-1-6', '東京都', NULL),
                        (1001, 1, 1, 2, 1, 'now', 'detail', '政治団体', '〃', '〃', 100000, '〃', '東京都', NULL)
                    """
                )
                conn.commit()

                build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db,
                    overrides_dir=str(tdir / "empty_overrides"),
                    address_resolver=StubAddrResolver(),
                    progress_every=0,
                )
                rows = conn.execute(
                    "SELECT payer_name, is_other_aggregate, amount FROM core_income_lines WHERE report_uid = 1001 ORDER BY line_uid"
                ).fetchall()
                self.assertEqual(len(rows), 2)
                for payer_name, is_other, amount in rows:
                    self.assertEqual(payer_name, "日本行政書士政治連盟")
                    self.assertEqual(is_other, 0)
                    self.assertEqual(amount, 100000)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
