#!/usr/bin/env python3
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
from _test_export_fixtures import (
    _BASE_DIR,
    _SCRIPT_DIR,
    _create_mock_giin_db,
    _init_ssot_public_schema,
    _valid_corp,
    UID_PARTY_JIMIN,
    UID_PARTY_ISHIN,
    UID_PARTY_RIKKEN,
    UID_PARTY_IND,
    UID_ORG_1,
    UID_ORG_2,
    UID_ORG_3,
    UID_ORG_4,
    UID_POL_10,
    UID_POL_20,
    UID_POL_30,
    UID_INDIV_OVER1M,
    UID_INDIV_UNDER1M,
    UID_INDIV_EMPTY,
    UID_INDIV_PAYEE,
    UID_CORP_FUNDER,
    UID_POLORG_FUNDER,
    UID_CORP_PRINT,
    UID_CORP_OSAKA,
    UID_EXTORG_X,
    UID_CORP_VALID,
    UID_CORP_OLD,
    UID_INDIV_99,
)

class TestDonorAnalyticsAndDataQuality(unittest.TestCase):
    def _build_fixture_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(':memory:')
        conn.executescript(
            '''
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
            CREATE TABLE politicians (
                unique_entity_id TEXT PRIMARY KEY,
                diet_member_id TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                house TEXT NOT NULL DEFAULT '',
                constituency TEXT NOT NULL DEFAULT '',
                party TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE organizations (
                unique_entity_id TEXT PRIMARY KEY,
                org_name TEXT NOT NULL,
                org_category TEXT NOT NULL DEFAULT '',
                law_clause TEXT NOT NULL DEFAULT '',
                is_fund_management_org INTEGER NOT NULL DEFAULT 0,
                is_diet_member_related_org INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE org_politician_links (
                org_unique_entity_id TEXT NOT NULL,
                politician_unique_entity_id TEXT NOT NULL,
                fiscal_year TEXT NOT NULL
            );
            CREATE TABLE org_party_links (
                org_unique_entity_id TEXT NOT NULL,
                party_unique_entity_id TEXT NOT NULL,
                is_headquarters INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE prefectures (
                pref_code TEXT PRIMARY KEY,
                pref_name TEXT NOT NULL
            );
            CREATE TABLE pdf_coverage (
                fiscal_year TEXT NOT NULL,
                pref_code TEXT NOT NULL,
                total_pdf_count INTEGER NOT NULL DEFAULT 0,
                digitized_pdf_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (fiscal_year, pref_code)
            );
            CREATE TABLE reports (
                report_uid INTEGER PRIMARY KEY,
                org_unique_entity_id TEXT NOT NULL,
                fiscal_year TEXT NOT NULL,
                fiscal_year_label TEXT NOT NULL,
                income_current_year INTEGER NOT NULL DEFAULT 0,
                total_expense INTEGER NOT NULL DEFAULT 0,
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
                donor_unique_entity_id TEXT NOT NULL,
                donor_type TEXT NOT NULL,
                payer_name TEXT NOT NULL,
                payer_prefecture TEXT NOT NULL DEFAULT '',
                occupation_category TEXT NOT NULL DEFAULT '',
                amount INTEGER NOT NULL,
                is_other_aggregate INTEGER NOT NULL DEFAULT 0
            );
            '''
        )
        conn.executemany(
            'INSERT INTO parties VALUES (?, ?, ?, ?)',
            [
                (UID_PARTY_JIMIN, '自民', '自由民主党', '#D32F2F'),
                (UID_PARTY_IND, '無所属', '無所属', '#64748B'),
            ],
        )
        conn.executemany(
            'INSERT INTO politicians VALUES (?, ?, ?, ?, ?, ?)',
            [
                (UID_POL_10, '001', '山田 太郎', '衆議院', '東京1区', '自民'),
            ],
        )
        conn.executemany(
            'INSERT INTO organizations VALUES (?, ?, ?, ?, ?, ?)',
            [
                (UID_ORG_1, '自民党支部1', '政党の支部', '1号', 1, 1),
                (UID_ORG_2, '政党本部A', '政党', '', 0, 0),
                (UID_ORG_3, '一般政治団体B', 'その他の政治団体', '', 0, 0),
                (UID_ORG_4, '政治資金団体C', '政治資金団体', '2号', 0, 1),
            ],
        )
        conn.execute(
            'INSERT INTO org_politician_links VALUES (?, ?, ?)',
            (UID_ORG_1, UID_POL_10, 'R7'),
        )
        conn.executemany(
            'INSERT INTO org_party_links VALUES (?, ?, ?)',
            [
                (UID_ORG_2, UID_PARTY_JIMIN, 1),
                (UID_ORG_4, UID_PARTY_JIMIN, 0),
            ],
        )
        conn.executemany(
            'INSERT INTO prefectures VALUES (?, ?)',
            [
                ('00', '総務省'),
                ('01', '北海道'),
            ],
        )
        conn.executemany(
            'INSERT INTO pdf_coverage VALUES (?, ?, ?, ?)',
            [
                ('R7', '00', 100, 40),
                ('R7', '01', 200, 50),
            ],
        )
        conn.executemany(
            'INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [
                # Exact match (both 0 diff)
                (1, UID_ORG_1, 'R7', '令和7年', 1000, 500, 0, 1000, 0, 0, 0, 0, 0, 0, 0, 200, 300),
                # Income mismatch only (diff = 50_000 -> 10万円未満)
                (2, UID_ORG_2, 'R7', '令和7年', 200000, 100000, 0, 150000, 0, 0, 0, 0, 0, 0, 0, 100000, 0),
                # Both mismatch (max_diff = 120_000_000 -> 1億円以上)
                (3, UID_ORG_3, 'R7', '令和7年', 150000000, 5000000, 0, 30000000, 0, 0, 0, 0, 0, 0, 0, 1000000, 0),
                # Expense mismatch only (diff = 500_000 -> 10万〜100万円)
                (4, UID_ORG_4, 'R7', '令和7年', 1000000, 1000000, 0, 1000000, 0, 0, 0, 0, 0, 0, 0, 500000, 0),
            ],
        )
        conn.executemany(
            'INSERT INTO income_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            [
                # Branch org (linked to member 001 -> included in overall/party/member)
                ('L1', 1, UID_INDIV_OVER1M, '個人', '秘密 氏名', '東京都', '会社役員', 1_500_000, 0),
                ('L2', 1, UID_CORP_FUNDER, '法人その他の団体', '株式会社テスト', '大阪府', '法人', 500_000, 0),
                ('L3', 1, 'P_OTHER', '個人', 'その他', '', '', 100_000, 1),
                # Party HQ without org_politician_links -> included in overall/party, NOT in by_member
                ('L4', 2, UID_CORP_FUNDER, '法人その他の団体', '株式会社テスト', '大阪府', '法人', 2_000_000, 0),
                # Non-Diet-related その他の政治団体 -> MUST be excluded from all scopes
                ('L5', 3, UID_INDIV_UNDER1M, '個人', '対象外 太郎', '東京都', '会社員', 999_999, 0),
                # Political fund org (政治資金団体) -> included via org_party_links
                ('L6', 4, UID_POLORG_FUNDER, '政治団体', 'テスト連盟', '東京都', '政治団体', 300_000, 0),
            ],
        )
        return conn

    def test_donor_analytics_omits_personal_names_and_links_real_party_node(self):
        conn = self._build_fixture_db()
        try:
            payload = export_from_giin.build_donor_analytics_for_year(
                conn, 'R7', palette_colors={'自民': '#D32F2F'}, anonymize_individuals=True
            )
        finally:
            conn.close()

        self.assertEqual(payload['schema_version'], 'preagg-v1')
        self.assertNotIn('donors', payload)
        # 3 unique donors across org1 (branch), org2 (party HQ), org4 (political fund org); org3 excluded
        self.assertEqual(payload['donor_count'], 3)
        self.assertEqual(payload['org_count'], 3)
        serialized = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn('秘密 氏名', serialized)
        self.assertNotIn('対象外 太郎', serialized)
        self.assertNotIn('payer_name', serialized)
        self.assertNotIn('full_address', serialized)

        self.assertEqual(payload['overall']['all']['uniqueCount'], 3)
        self.assertEqual(payload['overall']['all']['orgCount'], 3)
        self.assertEqual(payload['overall']['all']['totalAmount'], 4_300_000)
        self.assertEqual(payload['overall']['個人']['uniqueCount'], 1)
        self.assertEqual(payload['by_party']['自民']['all']['uniqueCount'], 3)
        self.assertEqual(payload['by_party']['自民']['all']['orgCount'], 3)
        self.assertEqual(payload['by_party']['自民']['all']['totalAmount'], 4_300_000)
        # Member 001 gets only branch org (L1 + L2 = 2,000,000), NOT party HQ (L4)
        self.assertEqual(payload['by_member']['001']['all']['totalAmount'], 2_000_000)
        self.assertEqual(payload['by_member']['001']['個人']['totalAmount'], 1_500_000)
        self.assertEqual(len(payload['party_comparison']['all']), 1)
        self.assertEqual(payload['party_comparison']['all'][0]['party'], '自民')
        self.assertEqual(payload['party_comparison']['all'][0]['orgCount'], 3)

        party_map = {p['name']: p for p in payload['parties']}
        self.assertEqual(party_map['自民']['node_id'], UID_PARTY_JIMIN)
        self.assertEqual(party_map['無所属']['node_id'], '')
        self.assertEqual(payload['members'][0]['node_id'], UID_POL_10)

    def test_data_quality_totals_and_buckets_are_consistent(self):
        conn = self._build_fixture_db()
        conn.executescript(
            '''
            CREATE TABLE quality_org_coverage (
                fiscal_year TEXT NOT NULL,
                dimension TEXT NOT NULL,
                dim_key TEXT NOT NULL,
                dim_label TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                total_orgs INTEGER NOT NULL DEFAULT 0,
                matched_orgs INTEGER NOT NULL DEFAULT 0,
                adjusting_orgs INTEGER NOT NULL DEFAULT 0,
                zero_excluded_orgs INTEGER NOT NULL DEFAULT 0,
                undigitized_orgs INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (fiscal_year, dimension, dim_key)
            );
            INSERT INTO quality_org_coverage VALUES
                ('R7', 'category', '政党', '政党', 1, 13, 13, 0, 0, 0),
                ('R7', 'category', 'その他の政治団体', 'その他の政治団体', 4, 100, 15, 5, 10, 70),
                ('R7', 'attribute', '資金管理団体', '資金管理団体', 1, 50, 8, 2, 5, 35),
                ('R7', 'prefecture', '00', '総務省', 0, 13, 13, 0, 0, 0),
                ('R7', 'prefecture', '13', '東京都', 13, 100, 15, 5, 10, 70);
            CREATE TABLE quality_priority_matrix (
                fiscal_year TEXT NOT NULL,
                priority_rank INTEGER NOT NULL,
                attr_key TEXT NOT NULL,
                attr_label TEXT NOT NULL,
                is_known_only INTEGER NOT NULL DEFAULT 0,
                total_orgs INTEGER NOT NULL DEFAULT 0,
                zero_excluded_orgs INTEGER,
                undigitized_orgs INTEGER NOT NULL DEFAULT 0,
                digitized_orgs INTEGER NOT NULL DEFAULT 0,
                matched_orgs INTEGER NOT NULL DEFAULT 0,
                adjusting_orgs INTEGER NOT NULL DEFAULT 0,
                reconcil_total_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_matched_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_actionable_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_below_50k_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_amount_mismatch INTEGER NOT NULL DEFAULT 0,
                reconcil_omission_suspect INTEGER NOT NULL DEFAULT 0,
                reconcil_undigitized INTEGER NOT NULL DEFAULT 0,
                reconcil_counterparty_missing INTEGER NOT NULL DEFAULT 0,
                phase_label TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (fiscal_year, priority_rank)
            );
            INSERT INTO quality_priority_matrix VALUES
                ('R7', 3, 'diet_member_related', '国会議員関係政治団体', 0, 2751, 156, 0, 2595, 2026, 569, 13956, 1267, 6621, 6068, 1666, 3666, 239, 1050, 'データ化済・調整中＆突合残'),
                ('R7', 4, 'party_branch', '政党の支部', 0, 8126, 245, 0, 7881, 4153, 3728, 20436, 1938, 13038, 5460, 3978, 5603, 280, 3177, 'データ化済・調整中＆突合残'),
                ('R7', 5, 'transacting_with_p1_4', '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)', 1, 8143, NULL, 6163, 1980, 1215, 765, 16330, 1108, 9814, 5408, 828, 2761, 1910, 4315, '相手先特定・データ化/名寄せ待ち');
            '''
        )
        try:
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
        finally:
            conn.close()

        s = dq['summary']
        self.assertEqual(s['org_total'], 4)
        self.assertEqual(s['org_matched'], 1)
        self.assertEqual(s['org_adjusting'], 3)
        self.assertEqual(s['report_total'], 4)
        self.assertEqual(s['report_exact_match'], 1)

        self.assertEqual(sum(r['total'] for r in dq['by_category']), s['org_total'])
        self.assertEqual(sum(r['total'] for r in dq['by_flag_cross']), s['org_total'])
        self.assertEqual(sum(dq['by_mismatch_type'].values()), s['org_adjusting'])
        self.assertEqual(sum(b['count'] for b in dq['by_diff_bucket']), s['org_adjusting'])

        cs = dq['coverage_summary']
        self.assertIsNotNone(cs)
        self.assertEqual(cs['total_orgs'], 113)
        self.assertEqual(cs['digitized_orgs'], 33)
        self.assertEqual(cs['matched_orgs'], 28)
        self.assertEqual(cs['adjusting_orgs'], 5)
        self.assertEqual(cs['zero_excluded_orgs'], 10)
        self.assertEqual(cs['undigitized_orgs'], 70)
        self.assertAlmostEqual(cs['processed_rate'], round(43 / 113 * 100, 1))
        self.assertEqual(len(dq['coverage_by_category']), 2)
        self.assertEqual(len(dq['coverage_by_attribute']), 1)
        self.assertEqual(len(dq['coverage_by_prefecture']), 2)
        self.assertEqual(dq['coverage_by_prefecture'][0]['label'], '総務省')

        p1 = dq['by_flag_cross'][0]
        self.assertEqual(p1['total'], 1)
        self.assertEqual(p1['adjusting'], 0)

        buckets = {b['label']: b['count'] for b in dq['by_diff_bucket']}
        self.assertEqual(buckets['10万円未満'], 1)
        self.assertEqual(buckets['10万〜100万円'], 1)
        self.assertEqual(buckets['1億円以上'], 1)

        pc = dq['pdf_coverage']
        self.assertIsNotNone(pc)
        self.assertEqual(pc['total_pdfs'], 300)
        self.assertEqual(pc['digitized_pdfs'], 90)
        self.assertEqual(pc['digitized_rate'], 30.0)
        self.assertEqual(len(pc['by_prefecture']), 2)
        self.assertEqual(pc['by_prefecture'][0]['pref_name'], '総務省')
        self.assertEqual(pc['by_prefecture'][0]['digitized_rate'], 40.0)

        pm = dq['priority_matrix']
        self.assertEqual(len(pm), 3)
        self.assertEqual([r['priority_rank'] for r in pm], [3, 4, 5])
        self.assertEqual(pm[0]['label'], '国会議員関係政治団体')
        self.assertEqual(pm[1]['label'], '政党の支部')
        self.assertEqual(pm[0]['coverage_rate'], 100.0)
        self.assertEqual(pm[0]['adjusting_rate'], round(569 / 2595 * 100, 1))
        self.assertEqual(pm[0]['reconcil_undigitized'], 239)
        self.assertEqual(pm[0]['reconcil_counterparty_missing'], 1050)
        self.assertEqual(
            pm[0]['reconcil_amount_mismatch']
            + pm[0]['reconcil_omission_suspect']
            + pm[0]['reconcil_undigitized']
            + pm[0]['reconcil_counterparty_missing'],
            pm[0]['reconcil_actionable_pairs'],
        )
        self.assertIsNone(pm[2]['zero_excluded_orgs'])
        self.assertTrue(pm[2]['is_known_only'])
        self.assertIsNone(pm[2]['unlisted_actionable_orgs'])
        self.assertIsNone(pm[2]['unlisted_non_actionable_orgs'])

    def test_build_data_quality_reads_p5_unlisted_split_columns(self):
        conn = self._build_fixture_db()
        conn.executescript(
            '''
            CREATE TABLE quality_priority_matrix (
                fiscal_year TEXT NOT NULL,
                priority_rank INTEGER NOT NULL,
                attr_key TEXT NOT NULL,
                attr_label TEXT NOT NULL,
                is_known_only INTEGER NOT NULL DEFAULT 0,
                total_orgs INTEGER NOT NULL DEFAULT 0,
                zero_excluded_orgs INTEGER,
                undigitized_orgs INTEGER NOT NULL DEFAULT 0,
                digitized_orgs INTEGER NOT NULL DEFAULT 0,
                matched_orgs INTEGER NOT NULL DEFAULT 0,
                source_error_orgs INTEGER NOT NULL DEFAULT 0,
                adjusting_orgs INTEGER NOT NULL DEFAULT 0,
                reconcil_total_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_matched_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_actionable_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_below_50k_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_account_asymmetry_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_cross_entity_pairs INTEGER NOT NULL DEFAULT 0,
                reconcil_amount_mismatch INTEGER NOT NULL DEFAULT 0,
                reconcil_omission_suspect INTEGER NOT NULL DEFAULT 0,
                reconcil_undigitized INTEGER NOT NULL DEFAULT 0,
                reconcil_counterparty_missing INTEGER NOT NULL DEFAULT 0,
                unlisted_actionable_orgs INTEGER,
                unlisted_non_actionable_orgs INTEGER,
                phase_label TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (fiscal_year, priority_rank)
            );
            INSERT INTO quality_priority_matrix VALUES
                ('R7', 4, 'party_branch', '政党の支部', 0, 8560, 227, 0, 8333, 8330, 3, 0, 20782, 6370, 9075, 5220, 103, 14, 3357, 4224, 0, 1494, NULL, NULL, '総括表一致済（原本ミス 3）・団体間突合残'),
                ('R7', 5, 'transacting_with_p1_4', '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)', 0, 3216, 27, 0, 3189, 2373, 1, 815, 12462, 2436, 5133, 4683, 200, 10, 801, 2383, 0, 1949, 1643, 1899, '公開カタログ分 100% データ化済・総括表不一致 815（未収載: 要対応 1,643 / 5万円以下等 1,899）');

            CREATE TABLE quality_priority_matrix_history (
                fiscal_year TEXT NOT NULL,
                snapshot_order INTEGER NOT NULL,
                snapshot_id TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                snapshot_label TEXT NOT NULL,
                priority_rank INTEGER NOT NULL,
                attr_key TEXT NOT NULL,
                attr_label TEXT NOT NULL,
                total_orgs INTEGER NOT NULL,
                zero_excluded_orgs INTEGER,
                undigitized_orgs INTEGER NOT NULL,
                coverage_rate REAL NOT NULL,
                digitized_orgs INTEGER NOT NULL,
                matched_orgs INTEGER NOT NULL,
                source_error_orgs INTEGER NOT NULL DEFAULT 0,
                adjusting_orgs INTEGER NOT NULL,
                adjusting_rate REAL NOT NULL,
                reconcil_total_pairs INTEGER NOT NULL,
                reconcil_matched_pairs INTEGER NOT NULL,
                reconcil_actionable_pairs INTEGER NOT NULL,
                reconcil_below_50k_pairs INTEGER,
                reconcil_account_asymmetry_pairs INTEGER,
                reconcil_cross_entity_pairs INTEGER,
                reconcil_amount_mismatch INTEGER,
                reconcil_omission_suspect INTEGER,
                reconcil_undigitized INTEGER,
                reconcil_counterparty_missing INTEGER,
                unlisted_actionable_orgs INTEGER,
                unlisted_non_actionable_orgs INTEGER,
                PRIMARY KEY (fiscal_year, snapshot_id, priority_rank)
            );
            INSERT INTO quality_priority_matrix_history VALUES
                ('R7', 0, 's1', '2026-12-27', '12/27', 5, 'transacting_with_p1_4', '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)',
                 3216, 27, 0, 100.0, 3189, 2373, 1, 815, 25.6, 12462, 2436, 5133,
                 4683, 200, 10, 801, 2383, 0, 1949, NULL, NULL),
                ('R7', 1, 's2', '2026-12-28', '12/28 (最新)', 5, 'transacting_with_p1_4', '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)',
                 3216, 27, 0, 100.0, 3189, 2373, 1, 815, 25.6, 12462, 2436, 5133,
                 4683, 200, 10, 801, 2383, 0, 1949, 1643, 1899);
            '''
        )
        try:
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
        finally:
            conn.close()
        pm = dq['priority_matrix']
        self.assertIsNone(pm[0]['unlisted_actionable_orgs'])
        self.assertIsNone(pm[0]['unlisted_non_actionable_orgs'])
        self.assertEqual(pm[1]['unlisted_actionable_orgs'], 1643)
        self.assertEqual(pm[1]['unlisted_non_actionable_orgs'], 1899)
        hist = dq['priority_matrix_history']
        self.assertIsNone(hist[0]['rows'][0]['unlisted_actionable_orgs'])
        self.assertIsNone(hist[0]['rows'][0]['unlisted_non_actionable_orgs'])
        self.assertEqual(hist[1]['rows'][0]['unlisted_actionable_orgs'], 1643)
        self.assertEqual(hist[1]['rows'][0]['unlisted_non_actionable_orgs'], 1899)

    def test_build_data_quality_reads_priority_matrix_history(self):
        conn = self._build_fixture_db()
        conn.executescript(
            '''
            CREATE TABLE quality_priority_matrix_history (
                fiscal_year TEXT NOT NULL,
                snapshot_order INTEGER NOT NULL,
                snapshot_id TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                snapshot_label TEXT NOT NULL,
                priority_rank INTEGER NOT NULL,
                attr_key TEXT NOT NULL,
                attr_label TEXT NOT NULL,
                total_orgs INTEGER NOT NULL,
                zero_excluded_orgs INTEGER,
                undigitized_orgs INTEGER NOT NULL,
                coverage_rate REAL NOT NULL,
                digitized_orgs INTEGER NOT NULL,
                matched_orgs INTEGER NOT NULL,
                adjusting_orgs INTEGER NOT NULL,
                adjusting_rate REAL NOT NULL,
                reconcil_total_pairs INTEGER NOT NULL,
                reconcil_matched_pairs INTEGER NOT NULL,
                reconcil_actionable_pairs INTEGER NOT NULL,
                PRIMARY KEY (fiscal_year, snapshot_id, priority_rank)
            );
            INSERT INTO quality_priority_matrix_history VALUES
                ('R7', 0, 's1', '2026-12-22', '12/22 (Drop 129)', 3, 'diet_related', '国会議員関係政治団体', 2751, 156, 0, 100.0, 2595, 2026, 569, 21.9, 13956, 1267, 6621),
                ('R7', 1, 's2', '2026-12-24', '12/24 (Drop 143)', 3, 'diet_related', '国会議員関係政治団体', 2969, 156, 0, 100.0, 2813, 2545, 268, 9.5, 14247, 1281, 6770);
            '''
        )
        try:
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
        finally:
            conn.close()
        hist = dq['priority_matrix_history']
        self.assertEqual(len(hist), 2)
        self.assertEqual([h['snapshot_id'] for h in hist], ['s1', 's2'])
        self.assertEqual(hist[0]['rows'][0]['adjusting_rate'], 21.9)
        self.assertEqual(hist[1]['rows'][0]['adjusting_rate'], 9.5)
        self.assertEqual(hist[1]['rows'][0]['matched_orgs'], 2545)
        self.assertIsNone(hist[0]['rows'][0]['reconcil_account_asymmetry_pairs'])
        self.assertIsNone(hist[0]['rows'][0]['reconcil_undigitized'])

    def test_build_data_quality_reads_priority_matrix_history_five_and_four_buckets(self):
        conn = self._build_fixture_db()
        conn.executescript(
            '''
            CREATE TABLE quality_priority_matrix_history (
                fiscal_year TEXT NOT NULL,
                snapshot_order INTEGER NOT NULL,
                snapshot_id TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                snapshot_label TEXT NOT NULL,
                priority_rank INTEGER NOT NULL,
                attr_key TEXT NOT NULL,
                attr_label TEXT NOT NULL,
                total_orgs INTEGER NOT NULL,
                zero_excluded_orgs INTEGER,
                undigitized_orgs INTEGER NOT NULL,
                coverage_rate REAL NOT NULL,
                digitized_orgs INTEGER NOT NULL,
                matched_orgs INTEGER NOT NULL,
                source_error_orgs INTEGER NOT NULL DEFAULT 0,
                adjusting_orgs INTEGER NOT NULL,
                adjusting_rate REAL NOT NULL,
                reconcil_total_pairs INTEGER NOT NULL,
                reconcil_matched_pairs INTEGER NOT NULL,
                reconcil_actionable_pairs INTEGER NOT NULL,
                reconcil_below_50k_pairs INTEGER,
                reconcil_account_asymmetry_pairs INTEGER,
                reconcil_cross_entity_pairs INTEGER,
                reconcil_amount_mismatch INTEGER,
                reconcil_omission_suspect INTEGER,
                reconcil_undigitized INTEGER,
                reconcil_counterparty_missing INTEGER,
                PRIMARY KEY (fiscal_year, snapshot_id, priority_rank)
            );
            INSERT INTO quality_priority_matrix_history VALUES
                ('R7', 0, 's1', '2026-12-26', '12/26 (Drop 187)', 4, 'party_branch', '政党の支部',
                 8249, 245, 0, 100.0, 8004, 8002, 2, 0, 0.0, 20793, 5393, 10262,
                 NULL, NULL, NULL, NULL, NULL, NULL, NULL),
                ('R7', 1, 's2', '2026-12-27', '12/27 (最新)', 4, 'party_branch', '政党の支部',
                 8249, 245, 0, 100.0, 8004, 8002, 2, 0, 0.0, 20644, 5619, 9800,
                 5128, 89, 8, 2998, 4015, 233, 2554);
            '''
        )
        try:
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
        finally:
            conn.close()
        hist = dq['priority_matrix_history']
        self.assertEqual(len(hist), 2)
        legacy_row = hist[0]['rows'][0]
        new_row = hist[1]['rows'][0]
        self.assertIsNone(legacy_row['reconcil_below_50k_pairs'])
        self.assertIsNone(legacy_row['reconcil_account_asymmetry_pairs'])
        self.assertEqual(new_row['source_error_orgs'], 2)
        self.assertEqual(new_row['reconcil_below_50k_pairs'], 5128)
        self.assertEqual(new_row['reconcil_account_asymmetry_pairs'], 89)
        self.assertEqual(new_row['reconcil_cross_entity_pairs'], 8)
        self.assertEqual(new_row['reconcil_amount_mismatch'], 2998)
        self.assertEqual(new_row['reconcil_omission_suspect'], 4015)
        self.assertEqual(new_row['reconcil_undigitized'], 233)
        self.assertEqual(new_row['reconcil_counterparty_missing'], 2554)

    def test_build_data_quality_reads_mece_history(self):
        conn = self._build_fixture_db()
        conn.executescript(
            '''
            CREATE TABLE quality_mece_history (
                fiscal_year TEXT NOT NULL,
                snapshot_order INTEGER NOT NULL,
                snapshot_id TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                snapshot_label TEXT NOT NULL,
                category_order INTEGER NOT NULL,
                category_key TEXT NOT NULL,
                category_label TEXT NOT NULL,
                has_reconcil_split INTEGER NOT NULL DEFAULT 0,
                verified_full INTEGER NOT NULL DEFAULT 0,
                matched_no_unmatch INTEGER NOT NULL DEFAULT 0,
                matched_has_unmatch INTEGER NOT NULL DEFAULT 0,
                adjusting INTEGER NOT NULL DEFAULT 0,
                zero_excluded INTEGER NOT NULL DEFAULT 0,
                undigitized INTEGER NOT NULL DEFAULT 0,
                total_orgs INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (fiscal_year, snapshot_id, category_order)
            );
            INSERT INTO quality_mece_history VALUES
                ('R7', 0, 's1', '2026-12-22', '12/22 (Drop 129)', 3, 'party_branch', '政党の支部', 0, 0, 0, 4153, 3728, 245, 0, 8126),
                ('R7', 1, 's2', '2026-12-24', '12/24 (Drop 143)', 3, 'party_branch', '政党の支部', 1, 220, 979, 3430, 3271, 245, 0, 8145);
            '''
        )
        try:
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
        finally:
            conn.close()
        mh = dq['mece_history']
        self.assertEqual(len(mh), 2)
        self.assertFalse(mh[0]['rows'][0]['has_reconcil_split'])
        self.assertTrue(mh[1]['rows'][0]['has_reconcil_split'])
        self.assertEqual(mh[1]['rows'][0]['verified_full'], 220)
        self.assertEqual(mh[1]['rows'][0]['matched_no_unmatch'], 979)

    def test_build_dining_venues_for_year_reads_table(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.executescript(
            '''
            CREATE TABLE dining_venues (
                fiscal_year TEXT NOT NULL,
                venue_id TEXT NOT NULL,
                venue_name TEXT NOT NULL,
                prefecture TEXT NOT NULL,
                address TEXT NOT NULL,
                lat REAL,
                lng REAL,
                org_count INTEGER NOT NULL,
                tx_count INTEGER NOT NULL,
                total_amount INTEGER NOT NULL,
                avg_amount INTEGER NOT NULL,
                top_parties_json TEXT NOT NULL,
                top_orgs_json TEXT NOT NULL
            );
            INSERT INTO dining_venues VALUES (
                'R7', 'V001', '新橋亭', '東京都', '東京都港区新橋2丁目4-2',
                35.667, 139.757, 13, 17, 1640523, 96501,
                '[{"party":"自民","amount":1200000}]',
                '[{"org_id":"D1","org_name":"団体A","party":"自民","amount":1200000,"tx_count":10,"pdf_url":"https://example.com/a.pdf"}]'
            );
            '''
        )
        try:
            payload = export_from_giin.build_dining_venues_for_year(conn, 'R7', palette_colors={'自民': '#D32F2F'})
        finally:
            conn.close()
        self.assertEqual(payload['summary']['venue_count'], 1)
        self.assertEqual(payload['summary']['geocoded_count'], 1)
        self.assertEqual(payload['venues'][0]['venue_name'], '新橋亭')
        self.assertEqual(payload['party_colors']['自民'], '#D32F2F')

    def test_source_error_excluded_from_adjusting_and_emitted_in_breakdown(self):
        conn = self._build_fixture_db()
        try:
            conn.execute("ALTER TABLE reports ADD COLUMN verified_status TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE reports ADD COLUMN source_error_note TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE reports ADD COLUMN pdf_url TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "UPDATE reports SET verified_status='source_error', source_error_note='公開原本上の不整合', pdf_url='https://example.com/u2.pdf' WHERE report_uid=2"
            )
            dq = export_from_giin.build_data_quality_for_year(conn, 'R7')
            # report_uid=2 is now source_error (not adjusting!)
            self.assertEqual(dq['summary']['org_source_error'], 1)
            self.assertEqual(dq['summary']['report_source_error'], 1)
            self.assertEqual(dq['summary']['org_adjusting'], 2)
            self.assertEqual(dq['summary']['org_matched'], 1)
            self.assertEqual(dq['by_mismatch_type'], {'income_only': 0, 'expense_only': 1, 'both': 1})
            self.assertEqual(len(dq['source_error_items']), 1)
            self.assertEqual(dq['source_error_items'][0]['report_uid'], 2)
            self.assertEqual(dq['source_error_items'][0]['note'], '公開原本上の不整合')
            self.assertEqual(dq['source_error_items'][0]['diff_amount'], 50000)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
