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

import d1_ledger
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

    def test_bulk_delta_and_fast_local_diff_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            d1_dir = os.path.join(tmp, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
            os.makedirs(d1_dir, exist_ok=True)
            sqlite_path = os.path.join(d1_dir, 'local.sqlite')
            init_sql = os.path.join(_SCRIPT_DIR, '..', 'migrations', '0001_init.sql')
            conn = sqlite3.connect(sqlite_path)
            try:
                with open(init_sql, 'r', encoding='utf-8') as f:
                    conn.executescript(f.read())
                conn.commit()
            finally:
                conn.close()

            ledger_path = os.path.join(tmp, 'd1_ledger_local.sqlite')
            d1_ledger.write_full_ledger_snapshot(ledger_path, [], [], [], target='local')

            b1 = os.path.join(tmp, 'seed_00001.sql')
            b2 = os.path.join(tmp, 'seed_00002.sql')
            with open(b1, 'w', encoding='utf-8') as f:
                f.write(
                    "INSERT OR REPLACE INTO meta_years (fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) "
                    "VALUES ('R7', '2025年', 1, 1, 0, 100, 50);\n"
                )
            with open(b2, 'w', encoding='utf-8') as f:
                f.write(
                    "INSERT OR REPLACE INTO node_bundles (fiscal_year, node_id, bundle_json) VALUES ('R7', 'org:1', '[]');\n"
                )

            deltas = {
                'seed_00001.sql': {
                    'upsert_metas': [['R7', 'hash_m1']],
                    'upsert_bundles': [],
                    'upsert_search': [],
                    'delete_bundles': [],
                    'delete_search': [],
                    'delete_years': [],
                },
                'seed_00002.sql': {
                    'upsert_metas': [],
                    'upsert_bundles': [['R7', 'org:1', 'hash_b1']],
                    'upsert_search': [],
                    'delete_bundles': [],
                    'delete_search': [],
                    'delete_years': [],
                },
            }

            with mock.patch.object(d1_ledger, 'apply_batch_deltas_bulk', wraps=d1_ledger.apply_batch_deltas_bulk) as spy:
                applied, rows = seed_d1._run_fast_local_diff_sqlite(
                    [b1, b2], deltas, ledger_path, base_dir=tmp, chunk_size=1
                )
                self.assertEqual(applied, 2)
                self.assertEqual(rows, 2)
                self.assertEqual(spy.call_count, 1)

            lc = sqlite3.connect(ledger_path)
            try:
                self.assertEqual(lc.execute('SELECT fiscal_year, row_hash FROM ledger_years').fetchall(), [('R7', 'hash_m1')])
                self.assertEqual(lc.execute('SELECT fiscal_year, node_id, row_hash FROM ledger_bundles').fetchall(), [('R7', 'org:1', 'hash_b1')])
            finally:
                lc.close()

    def test_apply_direct_local_sqlite_full_and_diff_preserves_feedback(self):
        with tempfile.TemporaryDirectory() as tmp:
            sqlite_path = os.path.join(tmp, 'local.sqlite')
            init_sql = os.path.join(_SCRIPT_DIR, '..', 'migrations', '0001_init.sql')
            conn = sqlite3.connect(sqlite_path)
            try:
                with open(init_sql, 'r', encoding='utf-8') as f:
                    conn.executescript(f.read())
                conn.execute('CREATE TABLE ocr_feedback (id INTEGER PRIMARY KEY, note TEXT)')
                conn.execute("INSERT INTO ocr_feedback (id, note) VALUES (1, 'keep-me')")
                conn.commit()
            finally:
                conn.close()

            ledger_path = os.path.join(tmp, 'd1_ledger_local.sqlite')
            metas = [{'fiscal_year': 'R7', 'label': '2025年', 'org_count': 1, 'node_count': 1, 'edge_count': 0, 'total_income': 100, 'total_expense': 50}]
            search_rows = [{
                'fiscal_year': 'R7', 'neg_volume': -150, 'node_id': 'org:1', 'node_type': 'organization',
                'label': 'A', 'party_name': '', 'color': '#64748B', 'x': 1.5, 'y': -2.5, 'size': 12.0,
                'total_in': 100, 'total_out': 50, 'total_volume': 150, 'lod_tier': 1,
                'org_category': 'その他の政治団体', 'is_fund_management_org': 0, 'is_diet_member_related_org': 0,
                'law_clause': '', 'prefecture': '東京都', 'occupation': '', 'diet_member_id': '', 'house': '',
                'source_pdf_name': '', 'source_pdf_url': '', 'report_uid': 1, 'has_report': 1,
                'is_party_hq': 0, 'incumbency_status': '', 'leaf_bundle_json': '',
            }]
            bundle_rows = [{'fiscal_year': 'R7', 'node_id': 'org:1', 'bundle_json': '[[1]]'}]

            res_full = seed_d1.apply_direct_local_sqlite(
                sqlite_path, metas=metas, search_rows=search_rows, bundle_rows=bundle_rows,
                diff_plan=None, ledger_path=ledger_path, target='local',
            )
            self.assertEqual(res_full['upserts'], 3)
            self.assertEqual(res_full['deletes'], 0)

            # Update volume -> diff deletes old neg_volume PK and inserts new PK
            search_rows2 = [dict(search_rows[0], neg_volume=-300, total_volume=300)]
            diff_plan = d1_ledger.compute_diff(ledger_path, metas, search_rows2, bundle_rows)
            res_diff = seed_d1.apply_direct_local_sqlite(
                sqlite_path, metas=metas, search_rows=search_rows2, bundle_rows=bundle_rows,
                diff_plan=diff_plan, ledger_path=ledger_path, target='local',
            )
            self.assertEqual(res_diff['deletes'], 1)
            self.assertEqual(res_diff['upserts'], 1)

            chk = sqlite3.connect(sqlite_path)
            try:
                self.assertEqual(chk.execute('SELECT note FROM ocr_feedback WHERE id=1').fetchone()[0], 'keep-me')
                self.assertEqual(chk.execute('SELECT neg_volume, total_volume FROM entity_search').fetchall(), [(-300, 300)])
                # Verify zero diff after direct ledger update
                self.assertEqual(
                    d1_ledger.compute_diff(ledger_path, metas, search_rows2, bundle_rows)['summary']['upsert_search'],
                    0,
                )
            finally:
                chk.close()

    def test_apply_radial_layout_quantized_radii_and_reuse_coords(self):
        def _mk_node(nid, ntype, party='', vol=100_000, hq=0, has_rep=1, tier=1):
            return {
                'node_id': nid, 'node_type': ntype, 'party_name': party, 'total_volume': vol,
                'total_in': vol // 2, 'total_out': vol // 2, 'is_party_hq': hq,
                'has_report': has_rep, 'lod_tier': tier, 'org_category': '政党の支部' if ntype == 'organization' else '',
                'x': 0.0, 'y': 0.0, 'size': 10.0,
            }

        nodes = {
            'p1': _mk_node('p1', 'party', '自民', 10_000_000, hq=1),
            'p2': _mk_node('p2', 'party', '立憲', 8_000_000, hq=1),
        }
        for i in range(10):
            nodes[f'j{i}'] = _mk_node(f'j{i}', 'organization', '自民', 500_000 - i * 1000)
        for i in range(5):
            nodes[f'r{i}'] = _mk_node(f'r{i}', 'organization', '立憲', 400_000 - i * 1000)

        puid = {'自民': 'p1', '立憲': 'p2'}
        export_from_giin.apply_radial_layout(nodes, {}, {}, puid)
        y_p2_before = nodes['p2']['y']
        cached = {nid: (n['x'], n['y']) for nid, n in nodes.items()}

        # Adding 1 org to 自民 should keep disc_radii quantized (p2 hub stays fixed) and reuse cached coords
        nodes['j_new'] = _mk_node('j_new', 'organization', '自民', 123_000)
        export_from_giin.apply_radial_layout(nodes, {}, {}, puid, reuse_layout_coords=cached)
        self.assertEqual(nodes['p2']['y'], y_p2_before)
        for nid, (cx, cy) in cached.items():
            self.assertEqual((nodes[nid]['x'], nodes[nid]['y']), (cx, cy))
        # New node gets a distinct non-overlapping coordinate
        self.assertNotIn((nodes['j_new']['x'], nodes['j_new']['y']), set(cached.values()))

    def test_sync_local_fast_dry_run_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, 'migrations', 'd1_ledger_local.sqlite')
            os.makedirs(os.path.dirname(ledger), exist_ok=True)
            with open(ledger, 'wb') as f:
                f.write(b'sqlite')
            d1_dir = os.path.join(tmp, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
            os.makedirs(d1_dir, exist_ok=True)
            c = sqlite3.connect(os.path.join(d1_dir, 'local.sqlite'))
            try:
                c.execute('CREATE TABLE meta_years (fiscal_year TEXT PRIMARY KEY)')
                c.commit()
            finally:
                c.close()

            with mock.patch.object(sync_local_fast, 'BASE_DIR', tmp):
                import io
                from contextlib import redirect_stdout
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = sync_local_fast.main(['--dry-run', '--skip-build'])
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn('--direct-local-sqlite', out)
                self.assertIn('--reuse-layout', out)
                self.assertIn('skipped; direct SQLite apply', out)

                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    rc2 = sync_local_fast.main(['--dry-run', '--skip-build', '--legacy-sql', '--recompute-layout'])
                self.assertEqual(rc2, 0)
                out2 = buf2.getvalue()
                self.assertNotIn('--direct-local-sqlite', out2)
                self.assertNotIn('--reuse-layout', out2)
                self.assertIn('seed_d1.py', out2)

    def test_reuse_layout_ignores_synthetic_other_nodes_and_caches_layout(self):
        def _mk_node(nid, ntype, party='', vol=100_000, hq=0, has_rep=1, tier=1):
            return {
                'node_id': nid, 'node_type': ntype, 'party_name': party, 'total_volume': vol,
                'total_in': vol // 2, 'total_out': vol // 2, 'is_party_hq': hq,
                'has_report': has_rep, 'lod_tier': tier, 'org_category': '政党の支部' if ntype == 'organization' else '',
                'x': 0.0, 'y': 0.0, 'size': 10.0,
            }

        nodes = {'p1': _mk_node('p1', 'party', '自民', 10_000_000, hq=1)}
        for i in range(19):
            nodes[f'org:{i}'] = _mk_node(f'org:{i}', 'organization', '自民', 500_000 - i * 1000)
        # 5 synthetic nodes = 20% of total (previously caused hit/len(nodes) = 80% < 90% silent disable!)
        for i in range(3):
            nodes[f'org:{i}#other_in'] = _mk_node(f'org:{i}#other_in', 'other_income', '', 10_000, has_rep=0, tier=3)
        for i in range(2):
            nodes[f'org:{i}#other_out'] = _mk_node(f'org:{i}#other_out', 'other_expense', '', 10_000, has_rep=0, tier=3)

        puid = {'自民': 'p1'}
        export_from_giin.apply_radial_layout(nodes, {}, {}, puid)
        searchable_only_cache = {
            nid: (nd['x'], nd['y'])
            for nid, nd in nodes.items()
            if nd['node_type'] not in ('other_income', 'other_expense')
        }
        full_cache = {nid: (nd['x'], nd['y']) for nid, nd in nodes.items()}

        # Mutate coords before re-running layout with entity_search-only cache
        for nd in nodes.values():
            nd['x'] = -999.0
            nd['y'] = -999.0
        export_from_giin.apply_radial_layout(nodes, {}, {}, puid, reuse_layout_coords=searchable_only_cache)
        for nid, (cx, cy) in searchable_only_cache.items():
            self.assertEqual((nodes[nid]['x'], nodes[nid]['y']), (cx, cy))

        # Round-trip full cache (including #other_in / #other_out) via d1_ledger.ledger_layout
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = os.path.join(tmp, 'd1_ledger_local.sqlite')
            d1_ledger.write_full_ledger_snapshot(ledger_path, [], [], [], target='local')
            d1_ledger.save_layout_coords(
                ledger_path,
                'R7',
                [(nid, cx, cy) for nid, (cx, cy) in full_cache.items()],
            )
            loaded = export_from_giin.load_existing_layout_from_sqlite('', 'R7', ledger_path=ledger_path)
            self.assertEqual(loaded, full_cache)
            # Preserved across write_full_ledger_snapshot
            d1_ledger.write_full_ledger_snapshot(ledger_path, [], [], [], target='local')
            self.assertEqual(d1_ledger.load_layout_coords(ledger_path, 'R7'), full_cache)

    def test_ledger_v1_compat_and_v2_auto_upgrade_from_local_sqlite(self):
        metas = [{'fiscal_year': 'R7', 'label': '2025年', 'org_count': 1, 'node_count': 1, 'edge_count': 0, 'total_income': 100, 'total_expense': 50}]
        search_rows = [{
            'fiscal_year': 'R7', 'neg_volume': -150, 'node_id': 'org:1', 'node_type': 'organization',
            'label': 'テスト団体', 'party_name': '自民', 'color': '#3B82F6', 'x': 12.34, 'y': -56.78, 'size': 9.5,
            'total_in': 100, 'total_out': 50, 'total_volume': 150, 'lod_tier': 1,
            'org_category': '政党の支部', 'is_fund_management_org': 0, 'is_diet_member_related_org': 1,
            'law_clause': '1', 'prefecture': '東京都', 'occupation': '', 'diet_member_id': '001', 'house': '衆',
            'source_pdf_name': 'a.pdf', 'source_pdf_url': 'https://example.com/a.pdf', 'report_uid': 10, 'has_report': 1,
            'is_party_hq': 0, 'incumbency_status': '現職', 'leaf_bundle_json': '[["x"]]',
        }]
        bundle_rows = [{'fiscal_year': 'R7', 'node_id': 'org:1', 'bundle_json': '[["org:1"],[],[],[],[],[]]'}]

        with tempfile.TemporaryDirectory() as tmp:
            # 1) Legacy v1 ledger (no hash_version meta row) stays 100% compatible with compute_diff
            v1_ledger = os.path.join(tmp, 'd1_ledger.sqlite')
            conn = sqlite3.connect(v1_ledger)
            try:
                d1_ledger.init_ledger(conn)
                with conn:
                    conn.execute("INSERT INTO ledger_meta VALUES ('target', 'public')")
                    conn.execute(
                        'INSERT INTO ledger_years VALUES (?, ?)',
                        ('R7', d1_ledger.hash_meta_row(metas[0], version='1')),
                    )
                    conn.execute(
                        'INSERT INTO ledger_search VALUES (?, ?, ?, ?)',
                        ('R7', 'org:1', -150, d1_ledger.hash_search_row(search_rows[0], version='1')),
                    )
                    conn.execute(
                        'INSERT INTO ledger_bundles VALUES (?, ?, ?)',
                        ('R7', 'org:1', d1_ledger.hash_bundle_row(bundle_rows[0], version='1')),
                    )
            finally:
                conn.close()

            diff_v1 = d1_ledger.compute_diff(v1_ledger, metas, search_rows, bundle_rows)
            self.assertEqual(diff_v1['hash_version'], '1')
            self.assertEqual(diff_v1['summary']['upsert_metas'], 0)
            self.assertEqual(diff_v1['summary']['upsert_search'], 0)
            self.assertEqual(diff_v1['summary']['upsert_bundles'], 0)

            # 2) Auto-upgrade v1 local ledger -> v2 directly from Miniflare SQLite (preserving ledger_layout)
            local_sqlite = os.path.join(tmp, 'local.sqlite')
            init_sql = os.path.join(_SCRIPT_DIR, '..', 'migrations', '0001_init.sql')
            sconn = sqlite3.connect(local_sqlite)
            try:
                with open(init_sql, 'r', encoding='utf-8') as f:
                    sconn.executescript(f.read())
                sconn.commit()
            finally:
                sconn.close()
            seed_d1.apply_direct_local_sqlite(
                local_sqlite, metas=metas, search_rows=search_rows, bundle_rows=bundle_rows, diff_plan=None
            )
            d1_ledger.save_layout_coords(v1_ledger, 'R7', [('org:1#other_in', 7.25, -8.5)])
            upgraded = d1_ledger.ensure_local_ledger_v2_from_sqlite(v1_ledger, local_sqlite, target='local')
            self.assertTrue(upgraded)
            # Second call is a no-op
            self.assertFalse(d1_ledger.ensure_local_ledger_v2_from_sqlite(v1_ledger, local_sqlite, target='local'))
            # Layout preserved
            self.assertEqual(d1_ledger.load_layout_coords(v1_ledger, 'R7'), {'org:1#other_in': (7.25, -8.5)})
            # Diff against v2 ledger is zero on identical data
            diff_v2 = d1_ledger.compute_diff(v1_ledger, metas, search_rows, bundle_rows)
            self.assertEqual(diff_v2['hash_version'], '2')
            self.assertEqual(diff_v2['summary']['upsert_metas'], 0)
            self.assertEqual(diff_v2['summary']['upsert_search'], 0)
            self.assertEqual(diff_v2['summary']['upsert_bundles'], 0)

    def test_zero_diff_direct_local_sqlite_skips_writes_and_orjson_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            sqlite_path = os.path.join(tmp, 'local.sqlite')
            init_sql = os.path.join(_SCRIPT_DIR, '..', 'migrations', '0001_init.sql')
            conn = sqlite3.connect(sqlite_path)
            try:
                with open(init_sql, 'r', encoding='utf-8') as f:
                    conn.executescript(f.read())
                conn.commit()
            finally:
                conn.close()

            empty_plan = {
                'upsert_metas': [], 'delete_years': [],
                'upsert_search': [], 'delete_search_keys': [],
                'upsert_bundles': [], 'delete_bundle_keys': [],
            }
            mtime_before = os.stat(sqlite_path).st_mtime_ns
            res = seed_d1.apply_direct_local_sqlite(
                sqlite_path, metas=[], search_rows=[], bundle_rows=[], diff_plan=empty_plan
            )
            self.assertEqual(res, {'applied_rows': 0, 'upserts': 0, 'deletes': 0})
            self.assertEqual(os.stat(sqlite_path).st_mtime_ns, mtime_before)

        # Verify stdlib fallback when orjson is unavailable (Ubuntu CI environment)
        payload = {'k': '日本語', 'n': [1, 2, 3]}
        with mock.patch.object(export_from_giin, 'orjson', None):
            self.assertEqual(export_from_giin._dumps_compact_str(payload), '{"k":"日本語","n":[1,2,3]}')
            self.assertEqual(export_from_giin._dumps_compact_bytes(payload), '{"k":"日本語","n":[1,2,3]}'.encode('utf-8'))


if __name__ == '__main__':
    unittest.main()
