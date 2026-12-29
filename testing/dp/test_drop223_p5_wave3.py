# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 223 Shift-Left cleansing rules and idempotent remediation."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.cleansing.name import clean_name
from scripts.apply_drop223_p5_wave3 import apply_drop223


def _build_fixture_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE entities (
            entity_id TEXT PRIMARY KEY,
            entity_type TEXT,
            canonical_name TEXT,
            entity_key TEXT,
            status TEXT,
            merged_into_id TEXT
        );
        CREATE TABLE entity_clusters (
            entity_id TEXT PRIMARY KEY,
            unique_entity_id TEXT,
            reason TEXT,
            updated_at TEXT
        );
        CREATE TABLE form_02_summary (
            id INTEGER PRIMARY KEY,
            report_uid INTEGER,
            total_income INTEGER,
            carry_over_prev INTEGER,
            income_current_year INTEGER,
            total_expense INTEGER,
            carry_over_next INTEGER,
            donation_individual INTEGER,
            donation_corp INTEGER,
            donation_political_org INTEGER,
            donation_subtotal INTEGER,
            donation_total INTEGER
        );
        CREATE TABLE form_05_grant_income (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_uid INTEGER,
            file_id INTEGER,
            page_no INTEGER,
            row_index INTEGER,
            row_kind TEXT,
            grantor_name_raw TEXT,
            cleaned_name TEXT,
            name_entity_key TEXT,
            amount INTEGER,
            date_str TEXT,
            date_iso TEXT,
            office_address_raw TEXT,
            raw_text TEXT,
            entity_id TEXT
        );
        CREATE TABLE form_07_donations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_uid INTEGER,
            file_id INTEGER,
            page_no INTEGER,
            row_index INTEGER,
            row_kind TEXT,
            donor_category TEXT,
            donor_name_raw TEXT,
            cleaned_name TEXT,
            name_entity_key TEXT,
            amount INTEGER,
            date_str TEXT,
            date_iso TEXT,
            address_raw TEXT,
            cleaned_address TEXT,
            address_entity_key TEXT,
            prefecture TEXT,
            raw_text TEXT,
            confidence REAL,
            confidence_flags TEXT,
            entity_id TEXT
        );
        CREATE TABLE core_reports (
            report_uid INTEGER PRIMARY KEY,
            org_entity_id TEXT,
            fiscal_year INTEGER,
            source_pdf_name TEXT
        );
        CREATE TABLE base_reports (
            report_uid INTEGER PRIMARY KEY,
            org_entity_id TEXT,
            org_name_listed TEXT
        );
        """
    )
    conn.execute("INSERT INTO base_reports VALUES (1, 'D000000053935', '埼玉県歯科医師連盟')")
    conn.execute(
        "INSERT INTO entities VALUES ('D000000053935','political_org','埼玉県歯科医師連盟','埼玉県歯科医師連盟','active','')"
    )
    conn.execute(
        "INSERT INTO entities VALUES ('D000000046430','political_org','埼玉県歯科医師建築','埼玉県歯科医師建築','active','')"
    )
    conn.execute(
        "INSERT INTO entities VALUES ('D000000099999','political_org','APARES RECENTERES','APARESRECENTERES','active','')"
    )
    conn.execute(
        "INSERT INTO entities VALUES ('D000000088888','political_org','合併済み保持用','合併済み保持用','merged','D000000053935')"
    )
    conn.execute(
        "INSERT INTO entities VALUES ('P000000069545','individual','大窪孝司600,000','大窪孝司600,000','active','')"
    )
    conn.execute("INSERT INTO entity_clusters VALUES ('P000000069545','P000000069545','initial','2026-01-01T00:00:00Z')")
    conn.execute(
        "INSERT INTO entities VALUES ('U000000012606','unidentified_corp','株式会社金沢研解体業 120,00','株式会社金沢研解体業120,00','active','')"
    )
    conn.execute(
        "INSERT INTO entities VALUES ('U000000012613','unidentified_corp','株式会社国土開発センター120,0000','株式会社国土開発センター120,0000','active','')"
    )
    conn.execute("INSERT INTO entity_clusters VALUES ('D000000046430','D000000046430','initial','2026-01-01T00:00:00Z')")
    conn.execute("INSERT INTO entity_clusters VALUES ('D000000099999','D000000099999','initial','2026-01-01T00:00:00Z')")
    conn.execute("INSERT INTO form_02_summary VALUES (19761,8353,944111161,97795,4846366,4247669,66162,10,2340000,60000,3600000,3600000)")
    conn.execute(
        """INSERT INTO form_07_donations
           (id,report_uid,file_id,page_no,row_index,row_kind,donor_category,donor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,address_raw,cleaned_address,address_entity_key,prefecture,raw_text,confidence,confidence_flags,entity_id)
           VALUES (1070994,21758,1,4,1,'detail','政治団体','埼玉県歯科医師建築','埼玉県歯科医師建築','埼玉県歯科医師建築',22000,NULL,NULL,'さいたま市','','','埼玉県','',0.9,'[]','D000000046430')"""
    )
    conn.execute(
        """INSERT INTO form_07_donations
           (id,report_uid,file_id,page_no,row_index,row_kind,donor_category,donor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,address_raw,cleaned_address,address_entity_key,prefecture,raw_text,confidence,confidence_flags,entity_id)
           VALUES (742914,8353,1,5,2,'detail','個人','大窪孝司600,000','大窪孝司600,000','大窪孝司600,000',50000,NULL,NULL,'金沢市鳴和町又150','石川県金沢市鳴和町又150','石川県金沢市鳴和町又150','石川県','',0.9,'[]','P000000069545')"""
    )
    conn.execute(
        """INSERT INTO form_07_donations
           (id,report_uid,file_id,page_no,row_index,row_kind,donor_category,donor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,address_raw,cleaned_address,address_entity_key,prefecture,raw_text,confidence,confidence_flags,entity_id)
           VALUES (742923,8353,1,7,1,'detail','法人その他の団体','(株)金沢研解体業 120,00','株式会社金沢研解体業 120,00','株式会社金沢研解体業120,00',10000,NULL,NULL,'金沢市今昭町甲10','石川県金沢市今昭町甲10','石川県金沢市今昭町甲10','石川県','',0.9,'[]','U000000012606')"""
    )
    conn.execute(
        """INSERT INTO form_07_donations
           (id,report_uid,file_id,page_no,row_index,row_kind,donor_category,donor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,address_raw,cleaned_address,address_entity_key,prefecture,raw_text,confidence,confidence_flags,entity_id)
           VALUES (742931,8353,1,8,4,'detail','法人その他の団体','(株)国土開発センター120,0000','株式会社国土開発センター120,0000','株式会社国土開発センター120,0000',120000,NULL,NULL,'金沢市寺町3-9-41','石川県金沢市寺町3丁目9-41','石川県金沢市寺町3-9-41','石川県','',0.9,'[]','U000000012613')"""
    )
    conn.execute(
        """INSERT INTO form_07_donations
           (id,report_uid,file_id,page_no,row_index,row_kind,donor_category,donor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,address_raw,cleaned_address,address_entity_key,prefecture,raw_text,confidence,confidence_flags,entity_id)
           VALUES (1076518,22715,1,5,1,'detail','政治団体','石井正 J','石井正 J','石井正J',5000000,NULL,NULL,'昭和15-1-5','','','岡山県','',0.9,'[]','D000000088888')"""
    )
    conn.execute(
        """INSERT INTO form_05_grant_income
           (id,report_uid,file_id,page_no,row_index,row_kind,grantor_name_raw,cleaned_name,name_entity_key,amount,date_str,date_iso,office_address_raw,raw_text,entity_id)
           VALUES (52467,10245,1,3,0,'detail','APARES RECENTERES','APARES RECENTERES','APARESRECENTERES',2601000,NULL,NULL,'','','D000000099999')"""
    )
    conn.commit()


class TestDrop223P5Wave3(unittest.TestCase):
    def test_shift_left_rules(self) -> None:
        cases = [
            ("板蔵一昭60.000", "板蔵一昭"),
            ("伊藤 雄二 120,20", "伊藤雄二"),
            ("(株)エンカク運輸 60,0000", "株式会社エンカク運輸"),
            ("ピッグウェスト甲陽株式会社 $1,0000", "ピッグウェスト甲陽株式会社"),
            ("21世紀政策研究会", "21世紀政策研究会"),
            ("日本誠真会福岡県第1支部", "日本誠真会福岡県第1支部"),
            ("自本共産党西三河地区委員会", "日本共産党西三河地区委員会"),
            ("旧本共産党西三河地区委員会", "日本共産党西三河地区委員会"),
            ("左本共産党名古屋千種・名東・守山地区委員会", "日本共産党名古屋千種・名東・守山地区委員会"),
            ("F本共産党名古屋千種・名東・守山地区委員会", "日本共産党名古屋千種・名東・守山地区委員会"),
            ("口本共産党函館地区委員会", "日本共産党函館地区委員会"),
            ("日本共産受仙台地区委員会", "日本共産党仙台地区委員会"),
            ("日本共産税官城県委員会", "日本共産党宮城県委員会"),
            ("日本共産員北部地区委員会", "日本共産党北部地区委員会"),
            ("日本共産党佐賀県員会", "日本共産党佐賀県委員会"),
            ("日本共産党長崎県爾部地区委員", "日本共産党長崎県南部地区委員会"),
            ("参政党本部口", "参政党本部"),
            ("参政党本部 ロ", "参政党本部"),
            ("自由民主党宮城県支部連合会口", "自由民主党宮城県支部連合会"),
            ("全日本遊技産業政治連盟口", "全日本遊技産業政治連盟"),
            ("山口", "山口"),
            ("川口", "川口"),
            ("交付金の供与を受けた本部又は支部の名称日本共産党大阪府委員会", "日本共産党大阪府委員会"),
            ("自由民主党福岡県福岡市東区第二支部支部", "自由民主党福岡県福岡市東区第二支部"),
            ("VIV 自由民主党長野県支部連合会", "自由民主党長野県支部連合会"),
            ("reee 東京修友会", "東京修友会"),
            ("0 . Hr 昭和政経懇話会", "昭和政経懇話会"),
            ("TKC四国政経研究所", "TKC四国政経研究所"),
            ("全国LPガス政治連盟千葉県本部", "全国LPガス政治連盟千葉県本部"),
            ("日本維新の会衆議院兵I1県第2選挙区支部", "日本維新の会衆議院兵庫県第2選挙区支部"),
            ("自由民主党愛知県及部2連合会", "自由民主党愛知県支部連合会"),
            ("公明党書中総市部", "公明党書中総支部"),
            ("自由民主党検討市支部連命会", "自由民主党検討市支部連合会"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean_name(raw).cleaned_text, expected)

    def test_apply_drop223_execute_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vdir = Path(td)
            verdicts = [
                {
                    "table": "form_07_donations",
                    "group": "B_u8353",
                    "row_id": 742914,
                    "report_uid": 8353,
                    "action": "update_name",
                    "verified_name": "大窪孝司",
                    "verified_amount": 50000,
                    "verified_date_str": "R7/1/31",
                },
                {
                    "table": "form_07_donations",
                    "group": "C_p5_unlisted",
                    "row_id": 1076518,
                    "report_uid": 22715,
                    "action": "reclassify_other_or_non_political",
                    "verified_name": "石井正弘",
                    "verified_amount": 5000000,
                },
                {
                    "table": "form_05_grant_income",
                    "group": "C_p5_unlisted",
                    "row_id": 52467,
                    "report_uid": 10245,
                    "action": "split_rows",
                    "splits": [
                        {"name": "自由民主党長崎県支部連合会", "amount": 4200, "date_str": "R7/2/26", "address_raw": "長崎市江戸町7番3号"},
                        {"name": "自由民主党長崎県支部連合会", "amount": 3000, "date_str": "R7/11/7", "address_raw": "長崎市江戸町7番3号"},
                    ],
                },
            ]
            (vdir / "verdicts_s1.json").write_text(json.dumps(verdicts, ensure_ascii=False), encoding="utf-8")

            conn = sqlite3.connect(":memory:")
            _build_fixture_db(conn)
            r1 = apply_drop223(conn, visual_dir=vdir, execute=True)
            self.assertEqual(r1["summary_updates"], 1)
            self.assertEqual(r1["inserts_applied"], 23)
            self.assertEqual(r1["splits_applied"], 1)
            self.assertEqual(r1["reclassifies_applied"], 1)
            self.assertEqual(r1["deleted_zero_ref_entities"], 3)  # D000000046430, D000000099999, P000000069545
            self.assertEqual(r1["dangling_after"], {})
            # Merged entity D000000088888 must NOT be deleted!
            self.assertIsNotNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='D000000088888'").fetchone())
            # u8353 polluted entity P000000069545 must be cleared and deleted as zero-ref active orphan
            self.assertIsNone(conn.execute("SELECT entity_id FROM form_07_donations WHERE id=742914").fetchone()[0])
            self.assertIsNone(conn.execute("SELECT 1 FROM entities WHERE entity_id='P000000069545'").fetchone())
            # u21758 row 2 updated cleanly
            self.assertEqual(
                conn.execute("SELECT donor_name_raw, amount, entity_id FROM form_07_donations WHERE id=1070994").fetchone(),
                ("埼玉県歯科医師連盟", 212000, "D000000053935"),
            )
            # Re-run must be strictly idempotent (0/0/0/0/0)
            r2 = apply_drop223(conn, visual_dir=vdir, execute=True)
            self.assertEqual(r2["updates_applied"], 0)
            self.assertEqual(r2["inserts_applied"], 0)
            self.assertEqual(r2["splits_applied"], 0)
            self.assertEqual(r2["deletes_applied"], 0)
            self.assertEqual(r2["reclassifies_applied"], 0)
            self.assertEqual(r2["summary_updates"], 0)
            self.assertEqual(r2["deleted_zero_ref_entities"], 0)
            conn.close()


if __name__ == "__main__":
    unittest.main()
