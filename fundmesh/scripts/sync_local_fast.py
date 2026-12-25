#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FundMesh ローカル更新の高速オーケストレータ。

1. 台帳 (migrations/d1_ledger_local.sqlite) とローカル Miniflare D1 SQLite が揃っていれば自動的に差分モード (--diff)、
   初回や --full 指定時はフルモードで export_from_giin.py --target local → seed_d1.py --fast-local を実行する。
2. フロントエンド/Worker ソースコードに変更が無く dist/index.html が最新であれば npm run build をスキップし、
   public/data → dist/data の差分同期のみを行う。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
from typing import Dict, List, Optional, Tuple

if sys.platform == 'win32':
    for _stream in (sys.stdout, sys.stderr):
        if _stream and hasattr(_stream, 'reconfigure'):
            try:
                _stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import d1_ledger
import seed_d1

BASE_DIR = os.path.dirname(_SCRIPT_DIR)

_FRONTEND_CONFIG_FILES = ('index.html', 'package.json', 'vite.config.ts', 'tsconfig.json')
_FRONTEND_SOURCE_DIRS = ('src', 'worker')
_IGNORED_DATA_REL_PATHS = {os.path.normcase(os.path.normpath('src/data/meta_summary.json'))}


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _copy_file_atomic(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp_path = f'{dst}.tmp'
    shutil.copy2(src, tmp_path)
    for attempt in range(5):
        try:
            os.replace(tmp_path, dst)
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))


def sync_dir_diff(src_dir: str, dst_dir: str) -> Dict[str, int]:
    """src_dir → dst_dir を差分同期し、copied / skipped / removed 件数を返す。"""
    if not os.path.isdir(src_dir):
        raise FileNotFoundError(f'Source directory not found: {src_dir}')
    os.makedirs(dst_dir, exist_ok=True)

    copied = 0
    skipped = 0
    removed = 0
    expected_rels: set[str] = set()

    for root, _dirs, files in os.walk(src_dir):
        rel_root = os.path.relpath(root, src_dir)
        for fn in files:
            src_path = os.path.join(root, fn)
            rel_path = fn if rel_root == '.' else os.path.join(rel_root, fn)
            rel_norm = os.path.normcase(os.path.normpath(rel_path))
            expected_rels.add(rel_norm)
            dst_path = os.path.join(dst_dir, rel_path)

            need_copy = True
            if os.path.isfile(dst_path):
                src_st = os.stat(src_path)
                dst_st = os.stat(dst_path)
                if src_st.st_size == dst_st.st_size:
                    if src_st.st_mtime_ns == dst_st.st_mtime_ns:
                        need_copy = False
                    elif _file_sha256(src_path) == _file_sha256(dst_path):
                        need_copy = False
                        try:
                            os.utime(dst_path, ns=(src_st.st_atime_ns, src_st.st_mtime_ns))
                        except OSError:
                            pass
            if need_copy:
                _copy_file_atomic(src_path, dst_path)
                copied += 1
            else:
                skipped += 1

    for root, dirs, files in os.walk(dst_dir, topdown=False):
        rel_root = os.path.relpath(root, dst_dir)
        for fn in files:
            rel_path = fn if rel_root == '.' else os.path.join(rel_root, fn)
            if os.path.normcase(os.path.normpath(rel_path)) not in expected_rels:
                fp = os.path.join(root, fn)
                try:
                    os.remove(fp)
                    removed += 1
                except OSError:
                    pass
        for dn in dirs:
            dp = os.path.join(root, dn)
            try:
                if not os.listdir(dp):
                    os.rmdir(dp)
            except OSError:
                pass

    return {'copied': copied, 'skipped': skipped, 'removed': removed}


def should_rebuild_frontend(base_dir: str, *, force_build: bool = False) -> Tuple[bool, str]:
    """dist/index.html の鮮度を確認し、npm run build が必要かどうかを返す。"""
    if force_build:
        return True, '--force-build'

    dist_index = os.path.join(base_dir, 'dist', 'index.html')
    if not os.path.isfile(dist_index):
        return True, 'dist/index.html missing'

    dist_mtime_ns = os.stat(dist_index).st_mtime_ns

    for rel in _FRONTEND_CONFIG_FILES:
        fp = os.path.join(base_dir, rel)
        if os.path.isfile(fp) and os.stat(fp).st_mtime_ns > dist_mtime_ns:
            return True, f'{rel} updated'

    for sub in _FRONTEND_SOURCE_DIRS:
        sub_dir = os.path.join(base_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        for root, _dirs, files in os.walk(sub_dir):
            for fn in files:
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, base_dir)
                if os.path.normcase(os.path.normpath(rel)) in _IGNORED_DATA_REL_PATHS:
                    continue
                if os.stat(fp).st_mtime_ns > dist_mtime_ns:
                    return True, f'{rel} updated'

    return False, 'up-to-date'


def select_sync_mode(
    base_dir: str,
    *,
    force_full: bool = False,
    ledger_path: Optional[str] = None,
) -> Tuple[str, str]:
    """ローカル D1 台帳と SQLite の有無に基づき 'diff' または 'full' を返す。"""
    if force_full:
        return 'full', '--full specified'
    eff_ledger = ledger_path or os.path.join(base_dir, 'migrations', os.path.basename(d1_ledger.default_ledger_path('local')))
    has_ledger = os.path.isfile(eff_ledger)
    has_sqlite = seed_d1._find_wrangler_local_sqlite(base_dir) is not None
    if has_ledger and has_sqlite:
        return 'diff', 'local ledger and Miniflare SQLite present'
    return 'full', f'missing prerequisite (ledger={has_ledger}, sqlite={has_sqlite})'


def _run_cmd(cmd: List[str], *, cwd: str) -> None:
    res = subprocess.run(cmd, cwd=cwd)
    if res.returncode != 0:
        raise RuntimeError(f'Command failed (exit={res.returncode}): {" ".join(cmd)}')


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='FundMesh ローカル高速更新 (auto-diff + smart dist/data sync)')
    parser.add_argument('--full', action='store_true', help='差分モードを使わずフル再生成・フル投入を強制する')
    parser.add_argument('--force-build', action='store_true', help='コード未変更でも npm run build を強制実行する')
    parser.add_argument('--skip-build', action='store_true', help='dist/ ビルドおよび dist/data 同期をスキップする')
    parser.add_argument('--recompute-layout', action='store_true', help='既存ノード座標を再利用せず放射レイアウトを最初から再計算する')
    parser.add_argument('--legacy-sql', action='store_true', help='直接 SQLite 投入ではなく SQL バッチ経由 (seed_d1.py) で反映する')
    parser.add_argument('--years', default='R7', help='対象年度カンマ区切り')
    parser.add_argument('--giin-dir', default=None, help='Giin（データ基盤）ディレクトリパス')
    parser.add_argument('--db', default=None, help='Data Platform 公開SQLite DBパス')
    parser.add_argument('--dry-run', action='store_true', help='実行予定のモードとコマンドを表示して終了する')
    args = parser.parse_args(argv)

    mode, mode_reason = select_sync_mode(BASE_DIR, force_full=args.full)
    use_direct = (mode == 'diff') and (not args.legacy_sql)
    use_reuse_layout = (mode == 'diff') and (not args.recompute_layout)
    rebuild, build_reason = (False, '--skip-build') if args.skip_build else should_rebuild_frontend(
        BASE_DIR, force_build=args.force_build
    )

    py_exe = sys.executable
    export_cmd = [
        py_exe, '-u', os.path.join(_SCRIPT_DIR, 'export_from_giin.py'),
        '--target', 'local',
        '--years', args.years,
    ]
    if mode == 'diff':
        export_cmd.append('--diff')
    if use_direct:
        export_cmd.append('--direct-local-sqlite')
    if use_reuse_layout:
        export_cmd.append('--reuse-layout')
    if args.giin_dir:
        export_cmd.extend(['--giin-dir', args.giin_dir])
    if args.db:
        export_cmd.extend(['--db', args.db])

    seed_cmd = None
    if not use_direct:
        seed_cmd = [py_exe, '-u', os.path.join(_SCRIPT_DIR, 'seed_d1.py'), '--fast-local']
        if mode == 'diff':
            seed_cmd.append('--diff')

    npm_bin = 'npm.cmd' if os.name == 'nt' else 'npm'
    build_cmd = [npm_bin, 'run', 'build']

    route_label = 'direct-sqlite' if use_direct else 'sql-batch'
    layout_label = 'reuse-layout' if use_reuse_layout else 'recompute-layout'
    print(
        f'[SYNC-LOCAL-FAST] mode={mode} ({mode_reason}), route={route_label}, layout={layout_label}, '
        f'dist={("skip" if args.skip_build else ("build" if rebuild else "diff-sync"))} ({build_reason})'
    )
    if args.dry_run:
        print(f'  [DRY-RUN] export: {" ".join(export_cmd)}')
        if seed_cmd:
            print(f'  [DRY-RUN] seed  : {" ".join(seed_cmd)}')
        else:
            print('  [DRY-RUN] seed  : (skipped; direct SQLite apply inside export)')
        if not args.skip_build:
            print(f'  [DRY-RUN] dist  : {" ".join(build_cmd) if rebuild else "sync_dir_diff(public/data, dist/data)"}')
        return 0

    t_all = time.perf_counter()

    t0 = time.perf_counter()
    _run_cmd(export_cmd, cwd=BASE_DIR)
    t_export = time.perf_counter() - t0

    t_seed = 0.0
    if seed_cmd is not None:
        t0 = time.perf_counter()
        _run_cmd(seed_cmd, cwd=BASE_DIR)
        t_seed = time.perf_counter() - t0

    t_dist = 0.0
    if not args.skip_build:
        t0 = time.perf_counter()
        if rebuild:
            _run_cmd(build_cmd, cwd=BASE_DIR)
        else:
            src_data = os.path.join(BASE_DIR, 'public', 'data')
            dst_data = os.path.join(BASE_DIR, 'dist', 'data')
            stats = sync_dir_diff(src_data, dst_data)
            print(
                f'[DIST][DIFF] copied={stats["copied"]}, skipped={stats["skipped"]}, '
                f'removed={stats["removed"]} ({dst_data})'
            )
        t_dist = time.perf_counter() - t0

    t_total = time.perf_counter() - t_all
    print(
        f'[SYNC-LOCAL-FAST] 完了: mode={mode}, '
        f'export={t_export:.2f}s, seed_d1={t_seed:.2f}s, dist={t_dist:.2f}s, total={t_total:.2f}s'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
