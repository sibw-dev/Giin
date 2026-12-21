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
    _create_entity_unified_db,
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

class LocalFeedbackAndSafetyTest(unittest.TestCase):
    def test_0001_init_preserves_ocr_feedback_and_csv_follows_two_row_null_spec(self):
        import csv
        with open(os.path.join(_BASE_DIR, 'migrations', '0001_init.sql'), encoding='utf-8') as f:
            init_sql = f.read()
        with open(os.path.join(_BASE_DIR, 'migrations', '0002_local_feedback.sql'), encoding='utf-8') as f:
            fb_sql = f.read()

        conn = sqlite3.connect(':memory:')
        try:
            conn.executescript(init_sql)
            conn.executescript(fb_sql)
            conn.execute(
                'INSERT INTO ocr_feedback (fiscal_year, report_uid, node_id, label, node_type, issue_type, note) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                ('R7', None, UID_ORG_1, 'テスト政治団体', 'organization', 'amount_error', '桁落ち'),
            )
            conn.commit()

            # Re-applying 0001_init.sql + 0002_local_feedback.sql must NOT delete existing feedback records
            conn.executescript(init_sql)
            conn.executescript(fb_sql)
            cnt = conn.execute('SELECT COUNT(*) FROM ocr_feedback').fetchone()[0]
            self.assertEqual(cnt, 1)

            with tempfile.TemporaryDirectory() as tmpd:
                jpath = os.path.join(tmpd, 'q.json')
                cpath = os.path.join(tmpd, 'q.csv')
                res = export_ocr_feedback.export_feedback_from_conn(conn, jpath, cpath)
                self.assertEqual(res['count'], 1)
                with open(cpath, 'r', encoding='utf-8-sig', newline='') as f:
                    rows = list(csv.reader(f))
                self.assertEqual(len(rows), 3)
                self.assertEqual(rows[0][0], 'feedback_id')
                self.assertEqual(rows[1][0], 'レビュー記録ID')
                # Nullable SQL NULL columns must be exported as literal 'NULL'
                self.assertEqual(rows[2][rows[0].index('report_uid')], 'NULL')
                self.assertEqual(rows[2][rows[0].index('source_pdf_url')], 'NULL')
        finally:
            conn.close()

    def test_verify_public_assets_blocks_local_or_un_anonymized_exports(self):
        conn = _create_entity_unified_db()
        try:
            meta, nodes, edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=False)
            with tempfile.TemporaryDirectory() as tmpd:
                export_from_giin.write_static_snapshots(
                    [meta],
                    nodes,
                    edges,
                    static_dir=tmpd,
                    target='local',
                    anonymize_individuals=False,
                )
                with self.assertRaises(ValueError):
                    verify_public_assets.verify_public_assets_dir(tmpd)

                # Even if manifest claims public, un-anonymized individual labels must be blocked
                mpath = os.path.join(tmpd, 'manifest.json')
                with open(mpath, 'r', encoding='utf-8') as f:
                    m = json.load(f)
                m['target'] = 'public'
                m['anonymize_individuals'] = True
                with open(mpath, 'w', encoding='utf-8') as f:
                    json.dump(m, f)
                with self.assertRaises(ValueError):
                    verify_public_assets.verify_public_assets_dir(tmpd)
        finally:
            conn.close()

    def test_search_index_static_export_and_chunking(self):
        conn = _create_entity_unified_db()
        try:
            meta_pub, nodes_pub, edges_pub = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            with tempfile.TemporaryDirectory() as tmpd:
                export_from_giin.write_static_snapshots(
                    [meta_pub],
                    nodes_pub,
                    edges_pub,
                    static_dir=tmpd,
                    target='public',
                    anonymize_individuals=True,
                )
                idx_path = os.path.join(tmpd, 'search_index_R7.json')
                self.assertTrue(os.path.exists(idx_path))
                with open(idx_path, 'r', encoding='utf-8') as f:
                    idx = json.load(f)
                self.assertEqual(idx['node_cols'], export_from_giin.STATIC_SEARCH_COLS)
                type_col = idx['node_cols'].index('node_type')
                self.assertFalse(any(r[type_col] == 'individual' for r in idx['nodes']))

                with open(os.path.join(tmpd, 'manifest.json'), 'r', encoding='utf-8') as f:
                    manifest = json.load(f)
                self.assertIn('search_index_R7.json', [e['name'] for e in manifest['files']])
                ver = verify_public_assets.verify_public_assets_dir(tmpd)
                self.assertGreater(ver['checked_files'], 0)

            meta_loc, nodes_loc, edges_loc = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=False)
            with tempfile.TemporaryDirectory() as tmpd_loc:
                export_from_giin.write_static_snapshots(
                    [meta_loc],
                    nodes_loc,
                    edges_loc,
                    static_dir=tmpd_loc,
                    target='local',
                    anonymize_individuals=False,
                    max_chunk_bytes=900,
                )
                with open(os.path.join(tmpd_loc, 'search_index_R7.json'), 'r', encoding='utf-8') as f:
                    wrapper = json.load(f)
                self.assertIn('chunks', wrapper)
                self.assertGreater(len(wrapper['chunks']), 1)
                total_loc_rows = 0
                for cname in wrapper['chunks']:
                    cpath = os.path.join(tmpd_loc, cname)
                    self.assertTrue(os.path.exists(cpath))
                    with open(cpath, 'r', encoding='utf-8') as cf:
                        cpayload = json.load(cf)
                    total_loc_rows += len(cpayload['nodes'])
                self.assertGreater(total_loc_rows, 0)
        finally:
            conn.close()

    def test_unaffiliated_not_treated_as_party_and_keeps_pol_org_link(self):
        conn = _create_mock_giin_db()
        try:
            uid_pol_ind = 'M000000000099'
            conn.execute(
                'INSERT INTO entities VALUES (?, ?, ?, ?, ?)',
                (uid_pol_ind, 'politician', '無所属 議員', '北海道', ''),
            )
            conn.execute(
                'INSERT INTO politicians VALUES (?, ?, ?, ?, ?, ?)',
                (uid_pol_ind, '999', '無所属 議員', '衆議院', '無所属', '01'),
            )
            conn.execute(
                'INSERT OR IGNORE INTO org_party_links VALUES (?, ?, ?)',
                (UID_ORG_4, UID_PARTY_IND, 0),
            )
            conn.execute(
                'INSERT INTO org_politician_links VALUES (?, ?, ?)',
                (UID_ORG_4, uid_pol_ind, 'R7'),
            )
            conn.commit()

            meta, nodes, edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=False)
            nmap = {n['node_id']: n for n in nodes}

            # 1. 「無所属」の party ノードは生成されない
            party_nodes = [n for n in nodes if n['node_type'] == 'party']
            self.assertTrue(party_nodes)
            self.assertFalse(any(n['label'] == '無所属' or n['party_name'] in ('', '無所属', 'その他') for n in party_nodes))
            self.assertNotIn(UID_PARTY_IND, nmap)

            # 2. 無所属団体・無所属議員の party_name は ''、色は #64748B
            self.assertEqual(nmap[UID_ORG_4]['party_name'], '')
            self.assertEqual(nmap[UID_ORG_4]['color'], '#64748B')
            self.assertEqual(nmap[uid_pol_ind]['party_name'], '')
            self.assertEqual(nmap[uid_pol_ind]['color'], '#64748B')

            # 3. 政党所属/政党紐づけの affiliation 線は張られず、議員->関係政治団体の線は維持される
            org4_pol_affs = [
                e for e in edges
                if e['edge_type'] == 'affiliation'
                and (e['source_id'] in (UID_ORG_4, uid_pol_ind) or e['target_id'] in (UID_ORG_4, uid_pol_ind))
            ]
            self.assertTrue(any(e['source_id'] == uid_pol_ind and e['target_id'] == UID_ORG_4 and e['category'] == '関係政治団体' for e in org4_pol_affs))
            self.assertFalse(any(e['category'] in ('所属政党', '政党紐づけ') for e in org4_pol_affs))

            # 4. meta.json の parties にも無所属が含まれない
            with tempfile.TemporaryDirectory() as tmpd:
                export_from_giin.write_static_snapshots(
                    [meta], nodes, edges, static_dir=tmpd, target='public', anonymize_individuals=False
                )
                with open(os.path.join(tmpd, 'meta.json'), 'r', encoding='utf-8') as f:
                    meta_json = json.load(f)
                party_names = [p['party_name'] for p in meta_json['parties']]
                self.assertNotIn('無所属', party_names)
                self.assertNotIn('', party_names)
        finally:
            conn.close()

    def test_org_label_appends_politician_name_except_party_hq(self):
        conn = _create_mock_giin_db()
        try:
            uid_hq = 'D000000001099'
            conn.execute(
                'INSERT INTO entities VALUES (?, ?, ?, ?, ?)',
                (uid_hq, 'political_org', '参政党本部テスト', '東京都', ''),
            )
            conn.execute(
                'INSERT INTO organizations VALUES (?, ?, ?, ?, ?, ?)',
                (uid_hq, '参政党本部テスト', '政党', '13', 'hq.pdf', 'hq_org.pdf'),
            )
            conn.execute(
                'INSERT INTO org_politician_links VALUES (?, ?, ?)',
                (uid_hq, UID_POL_10, 'R7'),
            )
            conn.execute(
                '''INSERT INTO reports(
                    report_uid, org_unique_entity_id, fiscal_year, fiscal_year_label,
                    income_current_year, total_expense, pdf_url, source_pdf_name, org_source_pdf_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (199, uid_hq, 'R7', '令和7年', 1_000_000, 500_000, 'https://example.com/199.pdf', 'hq.pdf', 'hq_org.pdf'),
            )
            conn.commit()

            _meta, nodes, _edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=False)
            nmap = {n['node_id']: n for n in nodes}

            # 議員紐づけあり団体は「団体名（議員名）」になる
            self.assertEqual(nmap[UID_ORG_1]['label'], '自由民主党東京都支部（山田 太郎）')
            # 議員未紐づけ団体はそのまま
            self.assertEqual(nmap[UID_ORG_4]['label'], '無所属市民の会')
            # 政党本部 (org_category == '政党') は議員紐づけがあっても付与しない
            self.assertEqual(nmap[uid_hq]['label'], '参政党本部テスト')
        finally:
            conn.close()

    def test_party_bands_and_unaffiliated_are_strictly_disjoint(self):
        nodes = {
            'P_JIMIN': {
                'node_id': 'P_JIMIN', 'node_type': 'party', 'label': '自由民主党',
                'party_name': '自民', 'color': '#D32F2F', 'total_in': 100, 'total_out': 100,
                'total_volume': 200_000_000, 'lod_tier': 1, 'size': 40.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党', 'has_report': 1, 'is_party_hq': 1,
            },
            'P_ISHIN': {
                'node_id': 'P_ISHIN', 'node_type': 'party', 'label': '日本維新の会',
                'party_name': '維新', 'color': '#6FBA2C', 'total_in': 100, 'total_out': 100,
                'total_volume': 100_000_000, 'lod_tier': 1, 'size': 36.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党', 'has_report': 1, 'is_party_hq': 1,
            },
            'P_CHUDO': {
                'node_id': 'P_CHUDO', 'node_type': 'party', 'label': '中道改革連合',
                'party_name': '中道', 'color': '#607D8B', 'total_in': 100, 'total_out': 100,
                'total_volume': 50_000_000, 'lod_tier': 1, 'size': 32.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党', 'has_report': 1, 'is_party_hq': 1,
            },
            'M_SHIGETOKU': {
                'node_id': 'M_SHIGETOKU', 'node_type': 'politician', 'label': '重徳 和彦',
                'party_name': '中道', 'color': '#607D8B', 'total_in': 1000, 'total_out': 1000,
                'total_volume': 2_000_000, 'lod_tier': 1, 'size': 16.0, 'x': 0.0, 'y': 0.0,
                'org_category': '国会議員', 'has_report': 0, 'is_party_hq': 0,
            },
        }
        # Add Tier 1-2 orgs for 自民 & 維新 & 中道, plus 120 Tier-3 unaffiliated orgs
        for i in range(15):
            oid = f'O_JIMIN_{i}'
            nodes[oid] = {
                'node_id': oid, 'node_type': 'party', 'label': oid,
                'party_name': '自民', 'color': '#D32F2F', 'total_in': 500_000, 'total_out': 500_000,
                'total_volume': 1_000_000, 'lod_tier': 2, 'size': 15.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党の支部', 'has_report': 1, 'is_party_hq': 0,
            }
        for i in range(12):
            oid = f'O_ISHIN_{i}'
            nodes[oid] = {
                'node_id': oid, 'node_type': 'party', 'label': oid,
                'party_name': '維新', 'color': '#6FBA2C', 'total_in': 500_000, 'total_out': 500_000,
                'total_volume': 1_000_000, 'lod_tier': 2, 'size': 15.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党の支部', 'has_report': 1, 'is_party_hq': 0,
            }
        for i in range(8):
            oid = f'O_CHUDO_{i}'
            nodes[oid] = {
                'node_id': oid, 'node_type': 'party', 'label': oid,
                'party_name': '中道', 'color': '#607D8B', 'total_in': 500_000, 'total_out': 500_000,
                'total_volume': 1_000_000, 'lod_tier': 2, 'size': 15.0, 'x': 0.0, 'y': 0.0,
                'org_category': '政党の支部', 'has_report': 1, 'is_party_hq': 0,
            }
        for i in range(120):
            oid = f'O_UNAFF_{i}'
            nodes[oid] = {
                'node_id': oid, 'node_type': 'organization', 'label': oid,
                'party_name': '', 'color': '#64748B', 'total_in': 100_000, 'total_out': 100_000,
                'total_volume': 200_000, 'lod_tier': 3 if i >= 5 else 2, 'size': 12.0, 'x': 0.0, 'y': 0.0,
                'org_category': 'その他の政治団体', 'has_report': 1, 'is_party_hq': 0,
            }
        # Also verify unsubmitted counterparty political_org stays off X=0 hub axis
        nodes['D_UNSUB'] = {
            'node_id': 'D_UNSUB', 'node_type': 'organization', 'label': '公明党熊本県本部',
            'party_name': '自民', 'color': '#D32F2F', 'total_in': 100_000, 'total_out': 0,
            'total_volume': 100_000, 'lod_tier': 2, 'size': 10.0, 'x': 0.0, 'y': 0.0,
            'org_category': '政治団体', 'has_report': 0, 'is_party_hq': 0,
        }
        org_pol_map = {'O_CHUDO_0': [{'unique_entity_id': 'M_SHIGETOKU'}]}
        party_uid_by_name = {'自民': 'P_JIMIN', '維新': 'P_ISHIN', '中道': 'P_CHUDO'}
        export_from_giin.apply_radial_layout(nodes, {}, org_pol_map, party_uid_by_name)

        # Only HQ hubs sit fixed at X = 0
        self.assertEqual(nodes['P_JIMIN']['x'], 0.0)
        self.assertEqual(nodes['P_ISHIN']['x'], 0.0)
        self.assertEqual(nodes['P_CHUDO']['x'], 0.0)
        self.assertTrue(any(nodes[f'O_JIMIN_{i}']['x'] != 0.0 for i in range(15)))

        jimin_ys = [n['y'] for n in nodes.values() if n['party_name'] == '自民']
        ishin_ys = [n['y'] for n in nodes.values() if n['party_name'] == '維新']
        chudo_ys = [n['y'] for n in nodes.values() if n['party_name'] == '中道']
        unaff_ys = [n['y'] for n in nodes.values() if n['party_name'] == '']

        self.assertGreater(min(jimin_ys), max(ishin_ys))
        self.assertGreater(min(ishin_ys), max(chudo_ys))
        self.assertLess(max(unaff_ys), min(chudo_ys) - 100.0)
        self.assertGreaterEqual(nodes['M_SHIGETOKU']['y'], min(chudo_ys))
        self.assertLessEqual(nodes['M_SHIGETOKU']['y'], max(chudo_ys))



class PublicSnapshotAnonymizationSafetyTest(unittest.TestCase):
    def test_verify_public_assets_rejects_donor_name_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'donor_analytics_R7.json'), 'w', encoding='utf-8') as f:
                json.dump({'donors': [{'k': 'P1', 'n': '山田花子'}]}, f)
            with open(os.path.join(tmp, 'manifest.json'), 'w', encoding='utf-8') as f:
                json.dump(
                    {
                        'target': 'public',
                        'anonymize_individuals': True,
                        'files': [{'name': 'donor_analytics_R7.json', 'bytes': 40}],
                    },
                    f,
                )
            with self.assertRaises(ValueError):
                verify_public_assets.verify_public_assets_dir(tmp)


    def test_anonymize_graph_for_public_stage_passes_verify_public_assets(self):
        local_nodes = [
            {
                'fiscal_year': 'R7',
                'node_id': 'D000000000001',
                'node_type': 'organization',
                'label': 'テスト後援会',
                'party_name': '自民',
                'color': '#D32F2F',
                'x': 10.0,
                'y': 20.0,
                'size': 8.0,
                'total_in': 100000,
                'total_out': 50000,
                'total_volume': 150000,
                'lod_tier': 1,
                'org_category': 'その他の政治団体',
                'is_fund_management_org': 0,
                'is_diet_member_related_org': 1,
                'law_clause': '1号',
                'prefecture': '東京都',
                'occupation': '',
                'diet_member_id': '',
                'house': '',
                'source_pdf_name': 'test.pdf',
                'source_pdf_url': 'https://example.com/test.pdf',
                'report_uid': 1,
                'has_report': 1,
                'is_party_hq': 0,
                'incumbency_status': '',
            },
            {
                'fiscal_year': 'R7',
                'node_id': 'P000000000001',
                'node_type': 'individual',
                'label': '山田 太郎',
                'party_name': '',
                'color': '#94A3B8',
                'x': -50.0,
                'y': 30.0,
                'size': 4.0,
                'total_in': 50000,
                'total_out': 100000,
                'total_volume': 150000,
                'lod_tier': 2,
                'org_category': '個人',
                'is_fund_management_org': 0,
                'is_diet_member_related_org': 0,
                'law_clause': '',
                'prefecture': '東京都',
                'occupation': '会社員',
                'diet_member_id': '',
                'house': '',
                'source_pdf_name': 'test.pdf',
                'source_pdf_url': 'https://example.com/test.pdf',
                'report_uid': 0,
                'has_report': 0,
                'is_party_hq': 0,
                'incumbency_status': '',
            },
        ]
        local_edges = [
            {
                'edge_id': 'E1',
                'fiscal_year': 'R7',
                'source_id': 'D000000000001',
                'target_id': 'P000000000001',
                'edge_type': 'expense',
                'amount': 50000,
                'tx_count': 2,
                'lod_tier': 2,
                'category': '人件費（山田 太郎様 給与 ほか1件）',
                'source_pdf_name': 'test.pdf',
                'source_pdf_url': 'https://example.com/test.pdf',
                'report_uid': 1,
            }
        ]
        pub_nodes, pub_edges = export_from_giin.anonymize_graph_for_public_stage(local_nodes, local_edges)
        self.assertEqual(pub_nodes[1]['label'], '個人（東京都・会社員）')
        self.assertEqual(local_nodes[1]['label'], '山田 太郎')  # Non-mutating
        self.assertNotIn('山田', pub_edges[0]['category'])
        self.assertIn('給与', pub_edges[0]['category'])

        with tempfile.TemporaryDirectory() as stage_dir:
            metas = [{
                'fiscal_year': 'R7',
                'label': '令和7年',
                'org_count': 1,
                'node_count': 2,
                'edge_count': 1,
                'total_income': 100000,
                'total_expense': 50000,
            }]
            export_from_giin.write_static_snapshots(
                metas,
                pub_nodes,
                pub_edges,
                static_dir=stage_dir,
                target='public',
                anonymize_individuals=True,
            )
            res = verify_public_assets.verify_public_assets_dir(stage_dir)
            self.assertEqual(res['checked_individuals'], 1)

    def test_verify_public_assets_rejects_individual_label_leak_in_snapshot(self):
        with tempfile.TemporaryDirectory() as stage_dir:
            metas = [{
                'fiscal_year': 'R7',
                'label': '令和7年',
                'org_count': 0,
                'node_count': 1,
                'edge_count': 0,
                'total_income': 0,
                'total_expense': 0,
            }]
            leaked_nodes = [{
                'fiscal_year': 'R7',
                'node_id': 'P000000000999',
                'node_type': 'individual',
                'label': '漏洩 太郎',
                'party_name': '',
                'color': '#94A3B8',
                'x': 0.0,
                'y': 0.0,
                'size': 4.0,
                'total_in': 0,
                'total_out': 10000,
                'total_volume': 10000,
                'lod_tier': 2,
                'org_category': '個人',
                'is_fund_management_org': 0,
                'is_diet_member_related_org': 0,
                'law_clause': '',
                'prefecture': '東京都',
                'occupation': '会社員',
                'diet_member_id': '',
                'house': '',
                'source_pdf_name': '',
                'source_pdf_url': '',
                'report_uid': 0,
                'has_report': 0,
                'is_party_hq': 0,
                'incumbency_status': '',
            }]
            export_from_giin.write_static_snapshots(
                metas,
                leaked_nodes,
                [],
                static_dir=stage_dir,
                target='public',
                anonymize_individuals=False,
            )
            with self.assertRaises((AssertionError, RuntimeError, ValueError, SystemExit)):
                verify_public_assets.verify_public_assets_dir(stage_dir)


if __name__ == '__main__':
    unittest.main()
