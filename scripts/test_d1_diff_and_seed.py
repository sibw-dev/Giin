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

class SeedD1SplitQuotaTest(unittest.TestCase):
    def test_write_sql_batches_compact_d1_and_sanitizes_local_urls(self):
        self.assertEqual(export_from_giin._safe_http_url('https://www.soumu.go.jp/a.pdf'), 'https://www.soumu.go.jp/a.pdf')
        self.assertEqual(export_from_giin._safe_http_url(r'D:\dev\Giin\Reports\2025\a.pdf'), '')

        conn = _create_entity_unified_db()
        try:
            meta, nodes, edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            search_pub, bundle_pub = export_from_giin.build_compact_d1_records(nodes, edges, target='public')
            self.assertFalse(any(r['node_type'] == 'individual' for r in search_pub))
            self.assertTrue(any(r['node_type'] == 'organization' for r in search_pub))
            self.assertTrue(any(b['node_id'] == UID_ORG_1 for b in bundle_pub))

            search_loc, bundle_loc = export_from_giin.build_compact_d1_records(nodes, edges, target='local')
            self.assertGreaterEqual(len(search_loc), len(search_pub))
            self.assertTrue(any(r['node_type'] == 'individual' for r in search_loc))
            self.assertEqual(len(bundle_loc), len(bundle_pub))

            with tempfile.TemporaryDirectory() as tmpd:
                files = export_from_giin.write_sql_batches([meta], search_pub, bundle_pub, tmpd, batch_size=3)
                names = [os.path.basename(p) for p in files]
                self.assertTrue(all(fn.startswith('seed_') and len(fn) == len('seed_00001.sql') for fn in names))
                contents = []
                for p in files:
                    with open(p, 'r', encoding='utf-8') as rf:
                        contents.append(rf.read())
                combined_sql = '\n'.join(contents)
                self.assertIn('INSERT OR REPLACE INTO meta_years', combined_sql)
                self.assertIn('INSERT OR REPLACE INTO node_bundles', combined_sql)
                self.assertIn('INSERT OR REPLACE INTO entity_search', combined_sql)
                self.assertEqual(combined_sql.count('INTO node_bundles'), len(bundle_pub))
                self.assertEqual(combined_sql.count('INTO entity_search'), len(search_pub))
                for line in combined_sql.splitlines():
                    if line.strip():
                        self.assertLess(len(line.encode('utf-8')), 95_000)

                # Apply to real SQLite schema and verify bundle unpacking
                init_path = os.path.join(_BASE_DIR, 'migrations', '0001_init.sql')
                test_db = sqlite3.connect(':memory:')
                with open(init_path, 'r', encoding='utf-8') as sf:
                    test_db.executescript(sf.read())
                test_db.executescript(combined_sql)
                b_raw = test_db.execute(
                    'SELECT bundle_json FROM node_bundles WHERE fiscal_year = ? AND node_id = ?',
                    ('R7', UID_ORG_1),
                ).fetchone()[0]
                unpacked = json.loads(b_raw)
                self.assertEqual(len(unpacked), 6)
                self.assertEqual(unpacked[0][1], UID_ORG_1)
                self.assertEqual(
                    unpacked[5],
                    [0, 500_000, 1_000_000, 500_000, 0, 0, 0, 0, 0, 400_000, 600_000],
                )
                party_raw = test_db.execute(
                    'SELECT bundle_json FROM node_bundles WHERE fiscal_year = ? AND node_id = ?',
                    ('R7', UID_PARTY_JIMIN),
                ).fetchone()[0]
                self.assertEqual(len(json.loads(party_raw)), 5)
                test_db.close()
        finally:
            conn.close()

    def test_breakdown_bundle_and_expense_purpose_with_anonymization(self):
        conn = _create_mock_giin_db()
        try:
            conn.executemany(
                '''INSERT INTO expense_lines(
                    line_uid, report_uid, expense_group, category, purpose, payee_name,
                    payee_prefecture, recipient_type, recipient_org_unique_entity_id,
                    payee_unique_entity_id, is_other_aggregate, amount, source_pdf_name, org_source_pdf_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                [
                    ('102-14-p1', 102, '経常経費', '事務所費', '!!', '大阪印刷株式会社', '大阪府', '法人その他の団体', '', UID_CORP_OSAKA, 0, 200_000, 'r102.pdf', 'org102.pdf'),
                    ('102-14-p2', 102, '経常経費', '事務所費', '家賃', '大阪印刷株式会社', '大阪府', '法人その他の団体', '', UID_CORP_OSAKA, 0, 150_000, 'r102.pdf', 'org102.pdf'),
                    ('102-14-p3', 102, '経常経費', '事務所費', '〃', '大阪印刷株式会社', '大阪府', '法人その他の団体', '', UID_CORP_OSAKA, 0, 150_000, 'r102.pdf', 'org102.pdf'),
                    ('103-15-p1', 103, '政治活動費', 'その他の経費', '借入金返済 (岩田和親様 へ)', '岩田 和親', '東京都', '個人', '', UID_INDIV_UNDER1M, 0, 300_000, 'r103.pdf', 'org103.pdf'),
                    ('103-15-p2', 103, '政治活動費', '組織活動費', '岩田 和親様', '岩田 和親', '東京都', '個人', '', UID_INDIV_OVER1M, 0, 250_000, 'r103.pdf', 'org103.pdf'),
                ],
            )
            conn.commit()
            _meta, _nodes, edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            osaka_office = [
                e for e in edges
                if e['edge_type'] == 'expense' and e['source_id'] == UID_ORG_2 and e['target_id'] == UID_CORP_OSAKA and '事務所費' in e['category']
            ]
            self.assertEqual(len(osaka_office), 1)
            self.assertEqual(osaka_office[0]['category'], '経常経費/事務所費（家賃 ほか2件）')
            self.assertEqual(osaka_office[0]['tx_count'], 3)

            indiv_purp_sanitized = [
                e for e in edges
                if e['edge_type'] == 'expense' and e['source_id'] == UID_ORG_3 and e['target_id'] == UID_INDIV_UNDER1M
            ]
            self.assertEqual(len(indiv_purp_sanitized), 1)
            self.assertEqual(indiv_purp_sanitized[0]['category'], '政治活動費/その他の経費（借入金返済）')
            self.assertNotIn('岩田', indiv_purp_sanitized[0]['category'])

            indiv_bare_name = [
                e for e in edges
                if e['edge_type'] == 'expense' and e['source_id'] == UID_ORG_3 and e['target_id'] == UID_INDIV_OVER1M
            ]
            self.assertEqual(len(indiv_bare_name), 1)
            self.assertEqual(indiv_bare_name[0]['category'], '政治活動費/組織活動費')
        finally:
            conn.close()

    def test_seed_d1_splits_across_utc_days_and_resumes_idempotently(self):
        import seed_d1

        self.assertEqual(
            seed_d1.parse_wrangler_json_rows_written(
                'wrangler banner\n[{"results": [], "success": true, "meta": {"rows_written": 1234}}]\n'
            ),
            1234,
        )
        self.assertTrue(seed_d1.is_daily_write_limit_error('Your account has exceeded the daily write limit of 100000'))
        self.assertFalse(seed_d1.is_daily_write_limit_error('UNIQUE constraint failed'))

        with tempfile.TemporaryDirectory() as tmpd:
            with open(os.path.join(tmpd, 'manifest.json'), 'w', encoding='utf-8') as f:
                json.dump({'target': 'public', 'anonymize_individuals': True}, f)
            init_sql = os.path.join(tmpd, '0001_init.sql')
            with open(init_sql, 'w', encoding='utf-8') as f:
                f.write('CREATE TABLE IF NOT EXISTS meta_years(fiscal_year TEXT PRIMARY KEY);\n')

            for b in range(1, 5):
                bf = os.path.join(tmpd, f'seed_{b:05d}.sql')
                with open(bf, 'w', encoding='utf-8') as f:
                    for k in range(1000):
                        f.write(f"INSERT OR REPLACE INTO entity_search VALUES ('R7', -{k}, 'n:{b}:{k}');\n")

            state_path = os.path.join(tmpd, '.remote_seed_state.json')
            executed = []

            def fake_runner(db_name: str, sql_path: str, remote: bool):
                executed.append((db_name, os.path.basename(sql_path), remote))
                if os.path.basename(sql_path) == '0001_init.sql':
                    return True, 12, ''
                return True, 1000, ''

            st1 = seed_d1.seed_batches(
                db_name='fundmesh-db',
                batches_dir=tmpd,
                remote=True,
                max_writes=2500,
                state_file=state_path,
                init_sql_path=init_sql,
                sql_runner=fake_runner,
                utc_date_provider=lambda: '2026-12-11',
            )
            self.assertEqual(st1['last_completed_index'], 2)
            self.assertTrue(st1['init_applied'])
            self.assertEqual(st1['total_d1_rows_written'], 2012)
            self.assertEqual([x[1] for x in executed], ['0001_init.sql', 'seed_00001.sql', 'seed_00002.sql'])

            executed.clear()
            seed_d1.seed_batches(
                db_name='fundmesh-db',
                batches_dir=tmpd,
                remote=True,
                max_writes=2012,
                state_file=state_path,
                init_sql_path=init_sql,
                sql_runner=fake_runner,
                utc_date_provider=lambda: '2026-12-11',
            )
            self.assertEqual(executed, [])

            st2 = seed_d1.seed_batches(
                db_name='fundmesh-db',
                batches_dir=tmpd,
                remote=True,
                max_writes=2500,
                state_file=state_path,
                init_sql_path=init_sql,
                sql_runner=fake_runner,
                utc_date_provider=lambda: '2026-12-12',
            )
            self.assertEqual(st2['last_completed_index'], 4)
            self.assertEqual([x[1] for x in executed], ['seed_00003.sql', 'seed_00004.sql'])


class D1DiffLedgerTest(unittest.TestCase):
    def test_zero_diff_emits_zero_batches_and_succeeds(self):
        import seed_d1

        conn = _create_mock_giin_db()
        try:
            meta, nodes, edges = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            search_rows, bundle_rows = export_from_giin.build_compact_d1_records(nodes, edges, target='public')
            with tempfile.TemporaryDirectory() as tmpd:
                ledger_path = os.path.join(tmpd, 'd1_ledger.sqlite')
                d1_ledger.write_full_ledger_snapshot(ledger_path, [meta], search_rows, bundle_rows, target='public')

                diff_plan = d1_ledger.compute_diff(ledger_path, [meta], search_rows, bundle_rows)
                self.assertEqual(diff_plan['summary']['upsert_search'], 0)
                self.assertEqual(diff_plan['summary']['delete_search'], 0)
                self.assertEqual(diff_plan['summary']['upsert_bundles'], 0)
                self.assertEqual(diff_plan['summary']['delete_bundles'], 0)
                self.assertEqual(diff_plan['summary']['upsert_metas'], 0)

                diff_dir = os.path.join(tmpd, 'diff_batches')
                files, _deltas = export_from_giin.write_diff_sql_batches(diff_plan, diff_dir)
                self.assertEqual(files, [])
                with open(os.path.join(diff_dir, 'manifest.json'), 'w', encoding='utf-8') as f:
                    json.dump(
                        {
                            'mode': 'diff',
                            'target': 'public',
                            'anonymize_individuals': True,
                            'years': ['R7'],
                            'batch_count': 0,
                        },
                        f,
                    )

                called = []
                seed_d1.seed_batches(
                    db_name='fundmesh-db',
                    batches_dir=diff_dir,
                    remote=True,
                    state_file=os.path.join(diff_dir, '.remote_seed_state.json'),
                    diff_mode=True,
                    ledger_path=ledger_path,
                    sql_runner=lambda *a: (called.append(a), (True, 0, ''))[1],
                )
                self.assertEqual(called, [])
        finally:
            conn.close()

    def test_single_row_edit_emits_minimal_diff_and_deletes_old_neg_volume(self):
        import seed_d1

        conn = _create_mock_giin_db()
        try:
            meta1, nodes1, edges1 = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            search1, bundle1 = export_from_giin.build_compact_d1_records(nodes1, edges1, target='public')
            with tempfile.TemporaryDirectory() as tmpd:
                ledger_path = os.path.join(tmpd, 'd1_ledger.sqlite')
                d1_ledger.write_full_ledger_snapshot(ledger_path, [meta1], search1, bundle1, target='public')

                conn.execute("UPDATE income_lines SET amount = amount + 1000000 WHERE line_uid = '101-07-5'")
                conn.execute('UPDATE reports SET income_current_year = income_current_year + 1000000 WHERE report_uid = 101')
                conn.commit()
                meta2, nodes2, edges2 = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
                search2, bundle2 = export_from_giin.build_compact_d1_records(nodes2, edges2, target='public')

                diff_plan = d1_ledger.compute_diff(ledger_path, [meta2], search2, bundle2)
                summ = diff_plan['summary']
                # Changing total_volume updates neg_volume PK so delete_search drops stale neg_volume keys
                self.assertGreater(summ['delete_search'], 0)
                self.assertEqual(summ['delete_bundles'], 0)
                self.assertGreater(summ['upsert_search'], 0)
                self.assertGreater(summ['upsert_bundles'], 0)
                self.assertLess(summ['upsert_bundles'], len(bundle2))
                self.assertEqual(summ['upsert_metas'], 1)

                diff_dir = os.path.join(tmpd, 'diff_batches')
                files, _deltas = export_from_giin.write_diff_sql_batches(diff_plan, diff_dir, batch_size=500)
                self.assertEqual(len(files), 1)
                with open(os.path.join(diff_dir, 'manifest.json'), 'w', encoding='utf-8') as f:
                    json.dump(
                        {
                            'mode': 'diff',
                            'target': 'public',
                            'anonymize_individuals': True,
                            'years': ['R7'],
                            'batch_count': len(files),
                        },
                        f,
                    )

                executed = []

                def fake_runner(db_name, sql_path, remote):
                    executed.append(os.path.basename(sql_path))
                    return True, 50, ''

                seed_d1.seed_batches(
                    db_name='fundmesh-db',
                    batches_dir=diff_dir,
                    remote=True,
                    state_file=os.path.join(diff_dir, '.remote_seed_state.json'),
                    diff_mode=True,
                    ledger_path=ledger_path,
                    sql_runner=fake_runner,
                )
                self.assertEqual(executed, ['seed_00001.sql'])

                diff_after = d1_ledger.compute_diff(ledger_path, [meta2], search2, bundle2)
                self.assertEqual(diff_after['summary']['upsert_search'], 0)
                self.assertEqual(diff_after['summary']['delete_search'], 0)
                self.assertEqual(diff_after['summary']['upsert_bundles'], 0)
                self.assertEqual(diff_after['summary']['upsert_metas'], 0)
        finally:
            conn.close()

    def test_redirect_merge_deletes_old_node_across_search_and_bundles(self):
        conn = _create_mock_giin_db()
        try:
            meta1, nodes1, edges1 = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
            search1, bundle1 = export_from_giin.build_compact_d1_records(nodes1, edges1, target='public')
            with tempfile.TemporaryDirectory() as tmpd:
                ledger_path = os.path.join(tmpd, 'd1_ledger.sqlite')
                d1_ledger.write_full_ledger_snapshot(ledger_path, [meta1], search1, bundle1, target='public')

                conn.execute(
                    "INSERT INTO unique_entity_redirects VALUES (?, ?, 'entity_merge', '2026-12-12T00:00:00Z')",
                    (UID_CORP_OSAKA, UID_CORP_PRINT),
                )
                conn.commit()
                redirects, _ = export_from_giin._load_entity_resolution_maps(conn)
                meta2, nodes2, edges2 = export_from_giin.build_graph_for_year(conn, 'R7', anonymize_individuals=True)
                search2, bundle2 = export_from_giin.build_compact_d1_records(nodes2, edges2, target='public')

                diff_plan = d1_ledger.compute_diff(ledger_path, [meta2], search2, bundle2, redirects=redirects)
                del_search_ids = [nid for _fy, _nv, nid in diff_plan['delete_search_keys']]
                self.assertIn(UID_CORP_OSAKA, del_search_ids)
                self.assertGreaterEqual(diff_plan['summary']['redirect_deleted_nodes'], 1)

                diff_dir = os.path.join(tmpd, 'diff_batches')
                files, _ = export_from_giin.write_diff_sql_batches(diff_plan, diff_dir)
                self.assertEqual(len(files), 1)
                with open(files[0], 'r', encoding='utf-8') as f:
                    sql_txt = f.read()
                self.assertIn(f"DELETE FROM entity_search WHERE fiscal_year = 'R7' AND neg_volume =", sql_txt)
                self.assertLess(sql_txt.index('DELETE FROM entity_search'), sql_txt.index('INSERT OR REPLACE INTO entity_search'))
        finally:
            conn.close()



class FastLocalDiffAndPruneTest(unittest.TestCase):
    def test_fast_local_diff_sqlite_and_prune_stale_local(self):
        import d1_ledger
        import seed_d1

        with tempfile.TemporaryDirectory() as tmp:
            d1_dir = os.path.join(tmp, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
            os.makedirs(d1_dir)
            active_db = os.path.join(d1_dir, 'active.sqlite')
            stale_db = os.path.join(d1_dir, 'stale_old.sqlite')
            stale_wal = os.path.join(d1_dir, 'stale_old.sqlite-wal')
            with open(stale_db, 'wb') as f:
                f.write(b'x' * 2048)
            with open(stale_wal, 'wb') as f:
                f.write(b'y' * 512)

            conn = sqlite3.connect(active_db)
            with open(os.path.join(_BASE_DIR, 'migrations', '0001_init.sql'), encoding='utf-8') as f:
                init_sql = f.read()
            with open(os.path.join(_BASE_DIR, 'migrations', '0002_local_feedback.sql'), encoding='utf-8') as f:
                fb_sql = f.read()
            conn.executescript(init_sql)
            conn.executescript(fb_sql)
            conn.execute(
                "INSERT INTO ocr_feedback (fiscal_year, node_id, label, node_type, issue_type, note) "
                "VALUES ('R7', 'D1', 'テスト会', 'organization', 'typo', 'keep me')"
            )
            conn.commit()
            conn.close()

            meta_db = os.path.join(d1_dir, 'metadata.sqlite')
            meta_wal = os.path.join(d1_dir, 'metadata.sqlite-wal')
            with open(meta_db, 'wb') as f:
                f.write(b'm' * 256)
            with open(meta_wal, 'wb') as f:
                f.write(b'w' * 128)

            # Prune must delete only stale files and preserve active.sqlite and metadata.sqlite*
            prune_res = seed_d1.prune_stale_local_sqlite_files(base_dir=tmp)
            self.assertEqual(prune_res['active'], 'active.sqlite')
            self.assertEqual(sorted(prune_res['removed']), ['stale_old.sqlite', 'stale_old.sqlite-wal'])
            self.assertTrue(os.path.isfile(active_db))
            self.assertTrue(os.path.isfile(meta_db))
            self.assertTrue(os.path.isfile(meta_wal))
            self.assertFalse(os.path.exists(stale_db))

            # Build initial ledger snapshot & apply a diff batch directly without wrangler
            ledger_path = os.path.join(tmp, 'd1_ledger_local.sqlite')
            d1_ledger.write_full_ledger_snapshot(ledger_path, [], [], [], target='local')

            diff_sql = os.path.join(tmp, 'seed_0001.sql')
            with open(diff_sql, 'w', encoding='utf-8') as f:
                f.write(
                    "INSERT OR REPLACE INTO meta_years "
                    "(fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) "
                    "VALUES ('R7', '令和7年', 1, 1, 0, 100, 50);\n"
                )
            deltas = {
                'seed_0001.sql': {
                    'upsert_metas': [('R7', 'abc123')],
                    'delete_years': [],
                    'upsert_search': [],
                    'delete_search': [],
                    'upsert_bundles': [],
                    'delete_bundles': [],
                }
            }
            applied, rows = seed_d1._run_fast_local_diff_sqlite(
                [diff_sql], deltas, ledger_path, base_dir=tmp
            )
            self.assertEqual(applied, 1)
            self.assertEqual(rows, 1)

            c_chk = sqlite3.connect(active_db)
            try:
                self.assertEqual(c_chk.execute("SELECT label, total_income FROM meta_years WHERE fiscal_year='R7'").fetchone(), ('令和7年', 100))
                self.assertEqual(c_chk.execute("SELECT COUNT(*) FROM ocr_feedback").fetchone()[0], 1)
            finally:
                c_chk.close()

            l_chk = sqlite3.connect(ledger_path)
            try:
                self.assertEqual(l_chk.execute("SELECT row_hash FROM ledger_years WHERE fiscal_year='R7'").fetchone(), ('abc123',))
            finally:
                l_chk.close()

            # Failing SQL batch must roll back active.sqlite AND leave d1_ledger untouched
            bad_sql = os.path.join(tmp, 'seed_0002.sql')
            with open(bad_sql, 'w', encoding='utf-8') as f:
                f.write(
                    "INSERT OR REPLACE INTO meta_years "
                    "(fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) "
                    "VALUES ('R8', '令和8年', 1, 1, 0, 999, 1);\n"
                    "INSERT INTO nonexistent_table_rollback_check VALUES (1);\n"
                )
            bad_deltas = {
                'seed_0002.sql': {
                    'upsert_metas': [('R8', 'badhash')],
                    'delete_years': [],
                    'upsert_search': [],
                    'delete_search': [],
                    'upsert_bundles': [],
                    'delete_bundles': [],
                }
            }
            with self.assertRaises(sqlite3.Error):
                seed_d1._run_fast_local_diff_sqlite(
                    [bad_sql], bad_deltas, ledger_path, base_dir=tmp
                )

            c_rb = sqlite3.connect(active_db)
            try:
                self.assertIsNone(c_rb.execute("SELECT 1 FROM meta_years WHERE fiscal_year='R8'").fetchone())
            finally:
                c_rb.close()

            l_rb = sqlite3.connect(ledger_path)
            try:
                self.assertIsNone(l_rb.execute("SELECT 1 FROM ledger_years WHERE fiscal_year='R8'").fetchone())
            finally:
                l_rb.close()


if __name__ == "__main__":
    unittest.main()
