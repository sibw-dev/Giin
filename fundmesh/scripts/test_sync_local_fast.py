#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for sync_local_fast.py, differential static writes, and direct local SQLite seeding."""

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import export_from_giin
import seed_d1
import sync_local_fast


class SyncLocalFastTest(unittest.TestCase):
    def test_sync_dir_diff_copy_skip_update_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'src')
            dst = os.path.join(tmp, 'dst')
            os.makedirs(os.path.join(src, 'tiles', 'R7'), exist_ok=True)
            with open(os.path.join(src, 'a.json'), 'wb') as f:
                f.write(b'{"a":1}')
            with open(os.path.join(src, 'tiles', 'R7', '0_0.json'), 'wb') as f:
                f.write(b'{"tile":0}')

            s1 = sync_local_fast.sync_dir_diff(src, dst)
            self.assertEqual(s1, {'copied': 2, 'skipped': 0, 'removed': 0})

            # Second identical run skips all files and preserves mtime
            a_dst = os.path.join(dst, 'a.json')
            mtime_before = os.stat(a_dst).st_mtime_ns
            s2 = sync_local_fast.sync_dir_diff(src, dst)
            self.assertEqual(s2, {'copied': 0, 'skipped': 2, 'removed': 0})
            self.assertEqual(os.stat(a_dst).st_mtime_ns, mtime_before)

            # Same-size content change is detected via hash and copied; stale file removed
            with open(os.path.join(src, 'a.json'), 'wb') as f:
                f.write(b'{"a":2}')
            stale = os.path.join(dst, 'tiles', 'R7', 'stale.json')
            with open(stale, 'wb') as f:
                f.write(b'old')
            # Force mtime_ns mismatch to exercise hash comparison branch
            st_a = os.stat(os.path.join(src, 'a.json'))
            os.utime(a_dst, ns=(st_a.st_atime_ns, st_a.st_mtime_ns))
            os.utime(os.path.join(src, 'a.json'), ns=(st_a.st_atime_ns, st_a.st_mtime_ns + 1_000_000_000))
            s3 = sync_local_fast.sync_dir_diff(src, dst)
            self.assertEqual(s3['copied'], 1)
            self.assertEqual(s3['skipped'], 1)
            self.assertEqual(s3['removed'], 1)
            self.assertFalse(os.path.exists(stale))
            with open(a_dst, 'rb') as f:
                self.assertEqual(f.read(), b'{"a":2}')

    def test_should_rebuild_frontend_ignores_meta_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'src', 'data'), exist_ok=True)
            os.makedirs(os.path.join(tmp, 'worker'), exist_ok=True)
            src_app = os.path.join(tmp, 'src', 'App.tsx')
            meta_json = os.path.join(tmp, 'src', 'data', 'meta_summary.json')
            with open(src_app, 'w', encoding='utf-8') as f:
                f.write('export default () => null;\n')
            with open(meta_json, 'w', encoding='utf-8') as f:
                f.write('{}\n')

            # Missing dist/index.html -> must rebuild
            rebuild, _reason = sync_local_fast.should_rebuild_frontend(tmp)
            self.assertTrue(rebuild)

            dist_index = os.path.join(tmp, 'dist', 'index.html')
            os.makedirs(os.path.dirname(dist_index), exist_ok=True)
            with open(dist_index, 'w', encoding='utf-8') as f:
                f.write('<html></html>')
            now_ns = time.time_ns()
            os.utime(src_app, ns=(now_ns - 5_000_000_000, now_ns - 5_000_000_000))
            os.utime(dist_index, ns=(now_ns, now_ns))
            # Newer meta_summary.json must NOT trigger rebuild
            os.utime(meta_json, ns=(now_ns + 5_000_000_000, now_ns + 5_000_000_000))
            rebuild, reason = sync_local_fast.should_rebuild_frontend(tmp)
            self.assertFalse(rebuild, reason)

            # Force build overrides
            rebuild, _ = sync_local_fast.should_rebuild_frontend(tmp, force_build=True)
            self.assertTrue(rebuild)

            # Newer src/App.tsx triggers rebuild
            os.utime(src_app, ns=(now_ns + 5_000_000_000, now_ns + 5_000_000_000))
            rebuild, reason = sync_local_fast.should_rebuild_frontend(tmp)
            self.assertTrue(rebuild)
            self.assertIn('App.tsx', reason)

    def test_select_sync_mode_auto_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            mode, _ = sync_local_fast.select_sync_mode(tmp)
            self.assertEqual(mode, 'full')

            ledger = os.path.join(tmp, 'migrations', 'd1_ledger_local.sqlite')
            os.makedirs(os.path.dirname(ledger), exist_ok=True)
            with open(ledger, 'wb') as f:
                f.write(b'sqlite')
            # Still full because Miniflare SQLite missing
            mode, _ = sync_local_fast.select_sync_mode(tmp)
            self.assertEqual(mode, 'full')

            d1_dir = os.path.join(tmp, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
            os.makedirs(d1_dir, exist_ok=True)
            db_file = os.path.join(d1_dir, 'local.sqlite')
            conn = sqlite3.connect(db_file)
            try:
                conn.execute('CREATE TABLE meta_years (fiscal_year TEXT PRIMARY KEY)')
                conn.commit()
            finally:
                conn.close()

            mode, _ = sync_local_fast.select_sync_mode(tmp)
            self.assertEqual(mode, 'diff')

            mode, _ = sync_local_fast.select_sync_mode(tmp, force_full=True)
            self.assertEqual(mode, 'full')

    def test_write_static_snapshots_differential_and_stale_sweep(self):
        metas = [{'fiscal_year': 'R7', 'label': '2025年', 'org_count': 1, 'node_count': 1, 'edge_count': 0, 'total_income': 100, 'total_expense': 50}]
        nodes = [{
            'fiscal_year': 'R7',
            'node_id': 'org:1',
            'node_type': 'organization',
            'label': 'テスト団体',
            'party_name': '',
            'color': '#64748B',
            'x': 0.0,
            'y': 0.0,
            'size': 10.0,
            'total_in': 100,
            'total_out': 50,
            'total_volume': 150,
            'lod_tier': 1,
            'org_category': 'その他の政治団体',
            'is_fund_management_org': 0,
            'is_diet_member_related_org': 0,
            'law_clause': '',
            'prefecture': '東京都',
            'occupation': '',
            'diet_member_id': '',
            'house': '',
            'source_pdf_name': '',
            'source_pdf_url': '',
            'report_uid': 1,
            'has_report': 1,
            'is_party_hq': 0,
            'incumbency_status': '',
        }]
        with tempfile.TemporaryDirectory() as tmp:
            paths1 = export_from_giin.write_static_snapshots(
                metas, nodes, [], static_dir=tmp, target='local', anonymize_individuals=False
            )
            self.assertGreater(len(paths1), 0)
            ov_path = os.path.join(tmp, 'overview_R7.json')
            stale_top = os.path.join(tmp, 'obsolete.json')
            stale_tile_dir = os.path.join(tmp, 'tiles', 'R6', '1')
            os.makedirs(stale_tile_dir, exist_ok=True)
            stale_tile = os.path.join(stale_tile_dir, '9_9.json')
            with open(stale_top, 'wb') as f:
                f.write(b'{}')
            with open(stale_tile, 'wb') as f:
                f.write(b'{}')

            old_ns = os.stat(ov_path).st_mtime_ns - 10_000_000_000
            os.utime(ov_path, ns=(old_ns, old_ns))

            export_from_giin.write_static_snapshots(
                metas, nodes, [], static_dir=tmp, target='local', anonymize_individuals=False
            )
            # Identical file was NOT rewritten (mtime preserved)
            self.assertEqual(os.stat(ov_path).st_mtime_ns, old_ns)
            # Stale files were removed
            self.assertFalse(os.path.exists(stale_top))
            self.assertFalse(os.path.exists(stale_tile))

    def test_fast_local_sqlite_skips_wrangler_when_db_exists_and_skips_vacuum(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1_dir = os.path.join(tmp, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
            os.makedirs(d1_dir, exist_ok=True)
            sqlite_path = os.path.join(d1_dir, 'local.sqlite')
            conn = sqlite3.connect(sqlite_path)
            try:
                conn.execute('CREATE TABLE meta_years (fiscal_year TEXT PRIMARY KEY)')
                conn.commit()
            finally:
                conn.close()

            init_sql = os.path.join(tmp, '0001_init.sql')
            with open(init_sql, 'w', encoding='utf-8') as f:
                f.write(
                    'DROP TABLE IF EXISTS meta_years;\n'
                    'CREATE TABLE meta_years (fiscal_year TEXT PRIMARY KEY, label TEXT);\n'
                )
            batch1 = os.path.join(tmp, 'seed_00001.sql')
            batch2 = os.path.join(tmp, 'seed_00002.sql')
            with open(batch1, 'w', encoding='utf-8') as f:
                f.write("INSERT OR REPLACE INTO meta_years VALUES ('R7', '2025年');\n")
            with open(batch2, 'w', encoding='utf-8') as f:
                f.write("INSERT OR REPLACE INTO meta_years VALUES ('R6', '2024年');\n")

            fake_runner = mock.MagicMock(side_effect=AssertionError('wrangler should not be called'))
            seed_d1._run_fast_local_sqlite(
                'fundmesh-db',
                [batch1, batch2],
                init_sql,
                None,
                skip_init=False,
                vacuum=False,
                base_dir=tmp,
                sql_runner=fake_runner,
                chunk_size=10,
            )
            fake_runner.assert_not_called()

            chk = sqlite3.connect(sqlite_path)
            try:
                rows = chk.execute('SELECT fiscal_year, label FROM meta_years ORDER BY fiscal_year').fetchall()
                self.assertEqual(rows, [('R6', '2024年'), ('R7', '2025年')])
                jm = chk.execute('PRAGMA journal_mode').fetchone()[0]
                self.assertIn(str(jm).lower(), ('wal', 'delete'))
            finally:
                chk.close()


if __name__ == '__main__':
    unittest.main()
