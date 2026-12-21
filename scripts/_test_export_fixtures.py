#!/usr/bin/env python3
"""Shared schema and mock DB fixtures for FundMesh Python test suites."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_BASE_DIR = os.path.dirname(_SCRIPT_DIR)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import d1_ledger
import export_from_giin
import export_ocr_feedback
import keys as fm_keys
import verify_public_assets


def _valid_corp(base12: str) -> str:
    return fm_keys.compute_corporate_check_digit(base12) + base12


UID_PARTY_JIMIN = 'D000000009001'
UID_PARTY_ISHIN = 'D000000009002'
UID_PARTY_RIKKEN = 'D000000009003'
UID_PARTY_IND = 'D000000009004'

UID_ORG_1 = 'D000000000001'
UID_ORG_2 = 'D000000000002'
UID_ORG_3 = 'D000000000003'
UID_ORG_4 = 'D000000000004'

UID_POL_10 = 'M000000000010'
UID_POL_20 = 'M000000000020'
UID_POL_30 = 'M000000000030'

UID_INDIV_OVER1M = 'P000000000001'
UID_INDIV_UNDER1M = 'P000000000002'
UID_INDIV_EMPTY = 'P000000000003'
UID_INDIV_PAYEE = 'P000000000004'

UID_CORP_FUNDER = 'U000000000004'
UID_POLORG_FUNDER = 'D000000000105'
UID_CORP_PRINT = 'U000000000011'
UID_CORP_OSAKA = 'U000000000012'
UID_EXTORG_X = 'D000000000113'

UID_CORP_VALID = _valid_corp('234567890123')
UID_CORP_OLD = 'U000000000091'
UID_INDIV_99 = 'P000000000099'


def _init_ssot_public_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        '''
        CREATE TABLE prefectures (pref_code TEXT PRIMARY KEY, pref_name TEXT);
        CREATE TABLE unique_entity_redirects (
            old_unique_entity_id TEXT PRIMARY KEY,
            new_unique_entity_id TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            merged_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE entities (
            unique_entity_id TEXT PRIMARY KEY,
            entity_type TEXT NOT NULL,
            canonical_name TEXT NOT NULL,
            prefecture TEXT NOT NULL DEFAULT '',
            occupation TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE parties (
            unique_entity_id TEXT PRIMARY KEY,
            party_name TEXT UNIQUE NOT NULL,
            official_name TEXT NOT NULL DEFAULT '',
            color_hex TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE organizations (
            unique_entity_id TEXT PRIMARY KEY,
            org_name TEXT NOT NULL,
            org_category TEXT NOT NULL DEFAULT '',
            pref_code TEXT NOT NULL DEFAULT '00',
            source_pdf_name TEXT NOT NULL DEFAULT '',
            org_source_pdf_name TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE politicians (
            unique_entity_id TEXT PRIMARY KEY,
            diet_member_id TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            house TEXT NOT NULL DEFAULT '',
            party TEXT NOT NULL DEFAULT '',
            pref_code TEXT NOT NULL DEFAULT '00'
        );
        CREATE TABLE org_politician_links (
            org_unique_entity_id TEXT NOT NULL,
            politician_unique_entity_id TEXT NOT NULL,
            fiscal_year TEXT NOT NULL,
            PRIMARY KEY (org_unique_entity_id, politician_unique_entity_id, fiscal_year)
        );
        CREATE TABLE org_party_links (
            org_unique_entity_id TEXT NOT NULL,
            party_unique_entity_id TEXT NOT NULL,
            is_headquarters INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (org_unique_entity_id, party_unique_entity_id)
        );
        CREATE TABLE reports (
            report_uid INTEGER PRIMARY KEY,
            org_unique_entity_id TEXT NOT NULL,
            fiscal_year TEXT NOT NULL,
            fiscal_year_label TEXT NOT NULL DEFAULT '令和7年',
            income_current_year INTEGER NOT NULL DEFAULT 0,
            total_expense INTEGER NOT NULL DEFAULT 0,
            pdf_url TEXT NOT NULL DEFAULT '',
            source_pdf_name TEXT NOT NULL DEFAULT '',
            org_source_pdf_name TEXT NOT NULL DEFAULT '',
            dues_amount INTEGER,
            donation_individual INTEGER,
            donation_corp INTEGER,
            donation_political_org INTEGER,
            donation_anonymous INTEGER,
            business_income_total INTEGER,
            loan_income_total INTEGER,
            grant_income_total INTEGER,
            other_income_total INTEGER,
            ordinary_expense_total INTEGER,
            political_expense_total INTEGER
        );
        CREATE TABLE income_lines (
            line_uid TEXT PRIMARY KEY,
            report_uid INTEGER NOT NULL,
            donor_unique_entity_id TEXT NOT NULL DEFAULT '',
            donor_type TEXT NOT NULL,
            payer_name TEXT NOT NULL,
            payer_prefecture TEXT NOT NULL DEFAULT '',
            payer_occupation TEXT NOT NULL DEFAULT '',
            occupation_category TEXT NOT NULL DEFAULT '',
            amount INTEGER NOT NULL,
            is_other_aggregate INTEGER NOT NULL DEFAULT 0,
            source_pdf_name TEXT NOT NULL DEFAULT '',
            org_source_pdf_name TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE expense_lines (
            line_uid TEXT PRIMARY KEY,
            report_uid INTEGER NOT NULL,
            expense_group TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            purpose TEXT NOT NULL DEFAULT '',
            payee_name TEXT NOT NULL,
            payee_prefecture TEXT NOT NULL DEFAULT '',
            recipient_type TEXT NOT NULL,
            recipient_org_unique_entity_id TEXT NOT NULL DEFAULT '',
            payee_unique_entity_id TEXT NOT NULL DEFAULT '',
            is_other_aggregate INTEGER NOT NULL DEFAULT 0,
            amount INTEGER NOT NULL,
            source_pdf_name TEXT NOT NULL DEFAULT '',
            org_source_pdf_name TEXT NOT NULL DEFAULT ''
        );
        '''
    )


def _create_mock_giin_db() -> sqlite3.Connection:
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    _init_ssot_public_schema(conn)

    conn.executemany(
        'INSERT INTO prefectures VALUES (?, ?)',
        [('13', '東京都'), ('27', '大阪府'), ('40', '福岡県'), ('01', '北海道')],
    )
    conn.executemany(
        'INSERT INTO parties VALUES (?, ?, ?, ?)',
        [
            (UID_PARTY_JIMIN, '自民', '自由民主党', '#D32F2F'),
            (UID_PARTY_ISHIN, '維新', '日本維新の会', '#6FBA2C'),
            (UID_PARTY_RIKKEN, '立憲', '立憲民主党', '#1565C0'),
            (UID_PARTY_IND, '無所属', '無所属', '#64748B'),
        ],
    )
    conn.executemany(
        'INSERT INTO entities VALUES (?, ?, ?, ?, ?)',
        [
            (UID_PARTY_JIMIN, 'party', '自民', '', ''),
            (UID_PARTY_ISHIN, 'party', '維新', '', ''),
            (UID_PARTY_RIKKEN, 'party', '立憲', '', ''),
            (UID_PARTY_IND, 'party', '無所属', '', ''),
            (UID_ORG_1, 'political_org', '自由民主党東京都支部', '東京都', ''),
            (UID_ORG_2, 'political_org', '日本維新の会大阪府支部', '大阪府', ''),
            (UID_ORG_3, 'political_org', '立憲民主党福岡県支部', '福岡県', ''),
            (UID_ORG_4, 'political_org', '無所属市民の会', '北海道', ''),
            (UID_POL_10, 'politician', '山田 太郎', '東京都', ''),
            (UID_POL_20, 'politician', '鈴木 花子', '大阪府', ''),
            (UID_POL_30, 'politician', '佐藤 次郎', '福岡県', ''),
            (UID_INDIV_OVER1M, 'individual', '高橋 一郎', '東京都', '会社役員'),
            (UID_INDIV_UNDER1M, 'individual', '秘密 太郎', '東京都', '会社員'),
            (UID_INDIV_EMPTY, 'individual', '匿名 花子', '', ''),
            (UID_INDIV_PAYEE, 'individual', '個人 講師', '東京都', ''),
            (UID_CORP_FUNDER, 'unidentified_corp', '株式会社テスト商事', '東京都', ''),
            (UID_POLORG_FUNDER, 'political_org', 'テスト後援会', '東京都', ''),
            (UID_CORP_PRINT, 'unidentified_corp', '株式会社印刷センター', '東京都', ''),
            (UID_CORP_OSAKA, 'unidentified_corp', '大阪印刷株式会社', '大阪府', ''),
            (UID_EXTORG_X, 'political_org', '受取政治団体X', '東京都', ''),
        ],
    )
    conn.executemany(
        'INSERT INTO organizations VALUES (?, ?, ?, ?, ?, ?)',
        [
            (UID_ORG_1, '自由民主党東京都支部', '政党の支部', '13', 'o1.pdf', 'org1.pdf'),
            (UID_ORG_2, '日本維新の会大阪府支部', '政党の支部', '27', 'o2.pdf', 'org2.pdf'),
            (UID_ORG_3, '立憲民主党福岡県支部', '政党の支部', '40', 'o3.pdf', 'org3.pdf'),
            (UID_ORG_4, '無所属市民の会', 'その他の政治団体', '01', 'o4.pdf', 'org4.pdf'),
        ],
    )
    conn.executemany(
        'INSERT INTO politicians VALUES (?, ?, ?, ?, ?, ?)',
        [
            (UID_POL_10, 'd10', '山田 太郎', '衆議院', '自民', '13'),
            (UID_POL_20, 'd20', '鈴木 花子', '参議院', '維新', '27'),
            (UID_POL_30, 'd30', '佐藤 次郎', '衆議院', '立憲', '40'),
        ],
    )
    conn.executemany(
        'INSERT INTO org_politician_links VALUES (?, ?, ?)',
        [(UID_ORG_1, UID_POL_10, 'R7'), (UID_ORG_2, UID_POL_20, 'R7'), (UID_ORG_3, UID_POL_30, 'R7')],
    )
    conn.executemany(
        'INSERT INTO org_party_links VALUES (?, ?, ?)',
        [
            (UID_ORG_1, UID_PARTY_JIMIN, 0),
            (UID_ORG_2, UID_PARTY_ISHIN, 0),
            (UID_ORG_3, UID_PARTY_RIKKEN, 0),
            (UID_ORG_4, UID_PARTY_IND, 0),
        ],
    )
    conn.executemany(
        '''INSERT INTO reports(
            report_uid, org_unique_entity_id, fiscal_year, fiscal_year_label,
            income_current_year, total_expense, pdf_url, source_pdf_name, org_source_pdf_name,
            dues_amount, donation_individual, donation_corp, donation_political_org,
            donation_anonymous, business_income_total, loan_income_total,
            grant_income_total, other_income_total, ordinary_expense_total, political_expense_total
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [
            (101, UID_ORG_1, 'R7', '令和7年', 5_000_000, 4_000_000, 'https://example.com/101.pdf', 'r101.pdf', 'org101.pdf',
             100_000, 1_000_000, 2_000_000, 1_500_000, 0, 400_000, None, 0, 0, 1_200_000, 2_800_000),
            (102, UID_ORG_2, 'R7', '令和7年', 3_000_000, 2_000_000, 'https://example.com/102.pdf', 'r102.pdf', 'org102.pdf',
             None, None, None, None, None, None, None, None, None, None, None),
            (103, UID_ORG_3, 'R7', '令和7年', 2_000_000, 1_500_000, 'https://example.com/103.pdf', 'r103.pdf', 'org103.pdf',
             None, None, None, None, None, None, None, None, None, None, None),
            (104, UID_ORG_4, 'R7', '令和7年', 1_000_000, 800_000, 'https://example.com/104.pdf', 'r104.pdf', 'org104.pdf',
             None, None, None, None, None, None, None, None, None, None, None),
        ],
    )
    conn.executemany(
        'INSERT INTO income_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        [
            ('101-07-1', 101, UID_INDIV_OVER1M, '個人', '高橋 一郎', '東京都', '会社役員', '役員', 600_000, 0, 'r101.pdf', 'org101.pdf'),
            ('102-07-2', 102, UID_INDIV_OVER1M, '個人', '高橋 一郎', '東京都', '会社役員', '役員', 500_000, 0, 'r102.pdf', 'org102.pdf'),
            ('101-07-3', 101, UID_INDIV_UNDER1M, '個人', '秘密 太郎', '東京都', '会社員', '会社員', 400_000, 0, 'r101.pdf', 'org101.pdf'),
            ('103-07-4', 103, UID_INDIV_EMPTY, '個人', '匿名 花子', '', '', '', 200_000, 0, 'r103.pdf', 'org103.pdf'),
            ('101-07-5', 101, UID_CORP_FUNDER, '法人その他の団体', '株式会社テスト商事', '東京都', '', '', 2_000_000, 0, 'r101.pdf', 'org101.pdf'),
            ('101-07-6', 101, UID_POLORG_FUNDER, '政治団体', 'テスト後援会', '東京都', '', '', 1_500_000, 0, 'r101.pdf', 'org101.pdf'),
        ],
    )
    conn.executemany(
        '''INSERT INTO expense_lines(
            line_uid, report_uid, expense_group, category, payee_name, payee_prefecture,
            recipient_type, recipient_org_unique_entity_id, payee_unique_entity_id,
            is_other_aggregate, amount, source_pdf_name, org_source_pdf_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [
            ('101-15-1', 101, '政治活動費', '寄附・交付金', '株式会社印刷センター', '東京都', '法人その他の団体', '', UID_CORP_PRINT, 0, 500_000, 'r101.pdf', 'org101.pdf'),
            ('101-14-2', 101, '経常経費', '事務所費', '株式会社印刷センター', '東京都', '法人その他の団体', '', UID_CORP_PRINT, 0, 300_000, 'r101.pdf', 'org101.pdf'),
            ('102-15-3', 102, '政治活動費', '組織活動費', '大阪印刷株式会社', '大阪府', '法人その他の団体', '', UID_CORP_OSAKA, 0, 450_000, 'r102.pdf', 'org102.pdf'),
            ('101-15-4', 101, '政治活動費', '寄附・交付金', '受取政治団体X', '東京都', '政治団体', '', UID_EXTORG_X, 0, 800_000, 'r101.pdf', 'org101.pdf'),
            ('101-15-5', 101, '政治活動費', '組織活動費', '個人 講師', '東京都', '個人', '', UID_INDIV_PAYEE, 0, 120_000, 'r101.pdf', 'org101.pdf'),
        ],
    )
    conn.commit()
    return conn


def _create_entity_unified_db() -> sqlite3.Connection:
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    _init_ssot_public_schema(conn)

    conn.executemany('INSERT INTO prefectures VALUES (?, ?)', [('13', '東京都'), ('27', '大阪府')])
    conn.executemany(
        'INSERT INTO parties VALUES (?, ?, ?, ?)',
        [(UID_PARTY_JIMIN, '自民', '自由民主党', '#D32F2F'), (UID_PARTY_ISHIN, '維新', '日本維新の会', '#6FBA2C')],
    )
    conn.executemany(
        'INSERT INTO entities VALUES (?, ?, ?, ?, ?)',
        [
            (UID_PARTY_JIMIN, 'party', '自民', '', ''),
            (UID_PARTY_ISHIN, 'party', '維新', '', ''),
            (UID_CORP_VALID, 'corporation', 'テスト商事株式会社', '東京都', ''),
            (UID_ORG_1, 'political_org', '甲政治団体', '東京都', ''),
            (UID_ORG_2, 'political_org', '乙政治団体', '大阪府', ''),
            (UID_ORG_3, 'political_org', '丙政治団体', '東京都', ''),
            (UID_INDIV_99, 'individual', '山田 実名', '東京都', '弁護士'),
        ],
    )
    conn.execute(
        "INSERT INTO unique_entity_redirects VALUES (?, ?, 'corp_promotion', '2026-12-12T00:00:00Z')",
        (UID_CORP_OLD, UID_CORP_VALID),
    )
    conn.executemany(
        'INSERT INTO organizations VALUES (?, ?, ?, ?, ?, ?)',
        [
            (UID_ORG_1, '甲政治団体', '国会議員関係政治団体', '13', 'o1.pdf', 'o1.pdf'),
            (UID_ORG_2, '乙政治団体', '政党の支部', '27', 'o2.pdf', 'o2.pdf'),
            (UID_ORG_3, '丙政治団体', 'その他の政治団体', '13', 'o3.pdf', 'o3.pdf'),
        ],
    )
    conn.executemany(
        'INSERT INTO org_party_links VALUES (?, ?, ?)',
        [(UID_ORG_1, UID_PARTY_JIMIN, 0), (UID_ORG_2, UID_PARTY_ISHIN, 0), (UID_ORG_3, UID_PARTY_JIMIN, 0)],
    )
    conn.executemany(
        '''INSERT INTO reports(
            report_uid, org_unique_entity_id, fiscal_year, fiscal_year_label,
            income_current_year, total_expense, pdf_url, source_pdf_name, org_source_pdf_name,
            dues_amount, donation_individual, donation_corp, donation_political_org,
            donation_anonymous, business_income_total, loan_income_total,
            grant_income_total, other_income_total, ordinary_expense_total, political_expense_total
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [
            (101, UID_ORG_1, 'R7', '令和7年', 2_000_000, 1_000_000, '', 'r1.pdf', 'r1.pdf',
             0, 500_000, 1_000_000, 500_000, 0, 0, None, 0, 0, 400_000, 600_000),
            (102, UID_ORG_2, 'R7', '令和7年', 1_000_000, 500_000, '', 'r2.pdf', 'r2.pdf',
             None, None, None, None, None, None, None, None, None, None, None),
            (103, UID_ORG_3, 'R7', '令和7年', 500_000, 400_000, '', 'r3.pdf', 'r3.pdf',
             None, None, None, None, None, None, None, None, None, None, None),
        ],
    )
    conn.executemany(
        'INSERT INTO income_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        [
            ('101-07-1', 101, UID_CORP_OLD, '法人その他の団体', 'テスト商事(株)', '東京都', '', '', 1_000_000, 0, 'r1.pdf', 'r1.pdf'),
            ('101-07-2', 101, UID_ORG_2, '政治団体', '乙政治団体', '大阪府', '', '', 500_000, 0, 'r1.pdf', 'r1.pdf'),
            ('101-07-3', 101, UID_INDIV_99, '個人', '山田 実名', '東京都', '弁護士', '専門職', 500_000, 0, 'r1.pdf', 'r1.pdf'),
        ],
    )
    conn.executemany(
        '''INSERT INTO expense_lines(
            line_uid, report_uid, expense_group, category, payee_name, payee_prefecture,
            recipient_type, recipient_org_unique_entity_id, payee_unique_entity_id,
            is_other_aggregate, amount, source_pdf_name, org_source_pdf_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        [
            ('102-14-1', 102, '経常経費', '事務所費', 'テスト商事株式会社', '東京都', '法人その他の団体', '', UID_CORP_VALID, 0, 400_000, 'r2.pdf', 'r2.pdf'),
            ('101-15-2', 101, '政治活動費', '調査研究費', '山田 実名', '東京都', '個人', '', UID_INDIV_99, 0, 600_000, 'r1.pdf', 'r1.pdf'),
            ('101-14-3', 101, '経常経費', '人件費', 'その他の人件費', '', 'その他集約', '', '', 1, 400_000, 'r1.pdf', 'r1.pdf'),
            ('103-15-4', 103, '政治活動費', '寄附・交付金', '乙政治団体', '大阪府', '政治団体', '', UID_ORG_2, 0, 300_000, 'r3.pdf', 'r3.pdf'),
        ],
    )
    conn.commit()
    return conn

