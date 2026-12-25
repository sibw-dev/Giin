#!/usr/bin/env python3
"""D1 (local / remote) へマイグレーションおよび seed_*.sql を適用するヘルパー (Compact D1 対応)。"""

import argparse
import glob
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

if sys.platform == 'win32':
    if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
        try:
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import d1_ledger

BASE_DIR = os.path.dirname(_SCRIPT_DIR)
DEFAULT_REMOTE_MAX_WRITES = 95_000  # D1 Free プラン日次上限 100,000 rows_written に対する安全予算
DEFAULT_MULT_NODES = 1.0  # Compact D1 (WITHOUT ROWID・副次インデックス 0 本)

_BATCH_NUM_RE = re.compile(r'(\d+)')
_QUOTA_ERR_RE = re.compile(
    r'(?:daily|rows[ _]?written|free|write).{0,40}(?:limit|exceeded|quota)'
    r'|(?:exceeded|reached).{0,40}(?:limit|quota|writes)'
    r'|too many writes',
    re.IGNORECASE,
)


def verify_remote_safe(batches_dir: str) -> None:
    manifest_path = os.path.join(batches_dir, 'manifest.json')
    if not os.path.exists(manifest_path):
        print(
            f'[ERROR] Refusing --remote seed: manifest.json not found in {batches_dir}. '
            'Run "npm run sync:giin" first.',
            file=sys.stderr,
        )
        sys.exit(1)
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)
    if manifest.get('target') != 'public' or manifest.get('anonymize_individuals') is not True:
        print(
            f'[ERROR] Refusing --remote seed: {batches_dir} is not an anonymized public export '
            f'(target={manifest.get("target")}, anonymize_individuals={manifest.get("anonymize_individuals")}).',
            file=sys.stderr,
        )
        sys.exit(1)


def _batch_sort_key(path: str) -> Tuple[int, str]:
    base = os.path.basename(path)
    m = _BATCH_NUM_RE.search(base)
    return (int(m.group(1)) if m else 0, base)


def atomic_write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = f'{path}.tmp'
    with open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    for attempt in range(5):
        try:
            os.replace(tmp_path, path)
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))


def _count_sql_statements_text(sql_text: str) -> Dict[str, int]:
    """SQL テキスト内のテーブル別 INSERT / DELETE 行数を集計する。"""
    counts = {'search': 0, 'bundles': 0, 'meta': 0, 'other': 0}
    for line in sql_text.splitlines():
        s = line.lstrip()
        if not s or s.startswith('--'):
            continue
        if 'INTO entity_search' in s or 'FROM entity_search' in s or 'INTO graph_nodes' in s or 'FROM graph_nodes' in s:
            counts['search'] += 1
        elif 'INTO node_bundles' in s or 'FROM node_bundles' in s or 'INTO graph_edges' in s or 'FROM graph_edges' in s:
            counts['bundles'] += 1
        elif 'INTO meta_years' in s or 'FROM meta_years' in s:
            counts['meta'] += 1
        else:
            counts['other'] += 1
    return counts


def count_sql_statements(sql_path: str) -> Dict[str, int]:
    """SQL バッチ内のテーブル別 INSERT / DELETE 行数を集計する。"""
    with open(sql_path, 'r', encoding='utf-8') as f:
        return _count_sql_statements_text(f.read())


def estimate_batch_writes(
    counts: Dict[str, int],
    mult_search: float = 1.0,
    mult_bundles: float = 1.0,
) -> int:
    """Compact D1 (WITHOUT ROWID・副次インデックス 0 本) の rows_written 消費見込みを算出する。"""
    est = (
        counts.get('search', 0) * max(1.0, mult_search)
        + counts.get('bundles', 0) * max(1.0, mult_bundles)
        + counts.get('meta', 0) * 1.0
        + counts.get('other', 0) * 10.0
    )
    return max(1, int(round(est)))


def parse_wrangler_json_rows_written(output_text: str) -> int:
    """`npx wrangler d1 execute --json` の標準出力から meta.rows_written 合計を抽出する。"""
    text = (output_text or '').strip()
    if not text:
        return 0
    parsed: Any = None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find('[')
        end = text.rfind(']')
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                parsed = None
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        return 0
    total = 0
    for item in parsed:
        if not isinstance(item, dict):
            continue
        meta = item.get('meta')
        if isinstance(meta, dict) and meta.get('rows_written') is not None:
            total += int(meta['rows_written'])
    return total


def is_daily_write_limit_error(err_text: str) -> bool:
    return bool(_QUOTA_ERR_RE.search(err_text or ''))


def run_wrangler_sql(db_name: str, sql_path: str, remote: bool) -> Tuple[bool, int, str]:
    cmd = [
        'npx.cmd' if os.name == 'nt' else 'npx',
        'wrangler', 'd1', 'execute', db_name,
        '--remote' if remote else '--local',
        '--yes',
        '--json',
        '--file', sql_path,
    ]
    res = subprocess.run(cmd, cwd=BASE_DIR, capture_output=True, text=True, encoding='utf-8', errors='replace')
    rows_written = parse_wrangler_json_rows_written(res.stdout)
    if res.returncode != 0:
        err_msg = f'{res.stdout}\n{res.stderr}'.strip()
        return False, rows_written, err_msg
    return True, rows_written, ''


def _find_wrangler_local_sqlite(base_dir: Optional[str] = None) -> Optional[str]:
    eff_base = base_dir or BASE_DIR
    d1_dir = os.path.join(eff_base, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
    if not os.path.isdir(d1_dir):
        return None
    # wrangler.jsonc の database_id に対応する sqlite 優先、無ければ最大ファイル
    candidates = sorted(glob.glob(os.path.join(d1_dir, '*.sqlite')), key=lambda p: -os.path.getsize(p))
    for p in candidates:
        try:
            conn = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
            try:
                has_meta = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta_years'"
                ).fetchone()
                if has_meta:
                    return p
            finally:
                conn.close()
        except sqlite3.Error:
            continue
    return candidates[0] if candidates else None


def prune_stale_local_sqlite_files(base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Remove orphaned/stale Miniflare D1 SQLite files other than the active one."""
    eff_base = base_dir or BASE_DIR
    d1_dir = os.path.join(eff_base, '.wrangler', 'state', 'v3', 'd1', 'miniflare-D1DatabaseObject')
    if not os.path.isdir(d1_dir):
        return {'active': None, 'removed': [], 'freed_bytes': 0}
    active = _find_wrangler_local_sqlite(eff_base)
    if not active:
        return {'active': None, 'removed': [], 'freed_bytes': 0}
    active_abs = os.path.abspath(active)
    active_base = os.path.basename(active_abs)
    removed: List[str] = []
    freed = 0
    for name in sorted(os.listdir(d1_dir)):
        if '.sqlite' not in name:
            continue
        if name == 'metadata.sqlite' or name.startswith('metadata.sqlite-'):
            continue
        if name == active_base or name.startswith(active_base + '-'):
            continue
        fp = os.path.join(d1_dir, name)
        if not os.path.isfile(fp):
            continue
        try:
            sz = os.path.getsize(fp)
            os.remove(fp)
            removed.append(name)
            freed += sz
        except OSError as exc:
            print(f'[WARN] Could not remove stale SQLite {name}: {exc}', file=sys.stderr)
    return {'active': active_base, 'removed': removed, 'freed_bytes': freed}


def _run_fast_local_diff_sqlite(
    batch_files: List[str],
    batch_deltas: Dict[str, Dict[str, Any]],
    eff_ledger_path: Optional[str],
    base_dir: Optional[str] = None,
    *,
    chunk_size: int = 50,
) -> Tuple[int, int]:
    """ローカル Miniflare SQLite へ差分 SQL バッチをチャンク集約＋台帳一括更新で高速直接適用する。"""
    sqlite_path = _find_wrangler_local_sqlite(base_dir)
    if not sqlite_path:
        raise FileNotFoundError(
            'Local Miniflare D1 SQLite file not found. Run a full --fast-local seed first.'
        )

    t0 = time.time()
    total_rows = 0
    applied_deltas: List[Dict[str, Any]] = []
    conn = sqlite3.connect(sqlite_path, timeout=30.0)
    try:
        tables = {
            str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        missing = [t for t in ('meta_years', 'entity_search', 'node_bundles') if t not in tables]
        if missing:
            raise RuntimeError(
                f'[FAIL-FAST] Local D1 SQLite is missing required table(s): {", ".join(missing)}. '
                'Run a full --fast-local seed first.'
            )
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        conn.execute('PRAGMA cache_size=-1048576')
        conn.execute('PRAGMA wal_autocheckpoint=0')
        orig_journal = str((conn.execute('PRAGMA journal_mode').fetchone() or ['WAL'])[0] or 'WAL').upper()
        conn.execute('PRAGMA journal_mode=MEMORY')
        try:
            total = len(batch_files)
            eff_chunk = max(1, int(chunk_size))
            for start in range(0, total, eff_chunk):
                chunk = batch_files[start:start + eff_chunk]
                sql_parts: List[str] = []
                for bf in chunk:
                    with open(bf, 'r', encoding='utf-8') as f:
                        sql = f.read()
                    if sql.strip():
                        counts = _count_sql_statements_text(sql)
                        total_rows += counts['search'] + counts['bundles'] + counts['meta']
                        sql_parts.append(sql)
                    if eff_ledger_path and batch_deltas:
                        bf_name = os.path.basename(bf)
                        if bf_name in batch_deltas:
                            applied_deltas.append(batch_deltas[bf_name])
                if sql_parts:
                    try:
                        conn.executescript('BEGIN;\n' + '\n'.join(sql_parts) + '\nCOMMIT;')
                    except sqlite3.Error:
                        conn.rollback()
                        raise
                done = min(start + len(chunk), total)
                pct = done * 100.0 / total
                print(f'  [LOCAL][DIFF][FAST] {done}/{total} ({pct:.1f}%) ({time.time() - t0:.2f}s)')
        finally:
            restore_mode = 'WAL' if orig_journal == 'WAL' else orig_journal
            try:
                conn.execute('PRAGMA wal_autocheckpoint=1000')
                conn.execute(f'PRAGMA journal_mode={restore_mode}')
            except sqlite3.Error:
                pass
        _checkpoint_wal_safely(conn)
    finally:
        conn.close()

    if eff_ledger_path and applied_deltas and os.path.exists(eff_ledger_path):
        d1_ledger.apply_batch_deltas_bulk(eff_ledger_path, applied_deltas)

    print(f'  [LOCAL][DIFF][FAST] 完了: {len(batch_files)} バッチ / {total_rows:,} 行 ({time.time() - t0:.2f}s)')
    return len(batch_files), total_rows


_SEARCH_INSERT_SQL = (
    'INSERT OR REPLACE INTO entity_search ('
    'fiscal_year, neg_volume, node_id, node_type, label, party_name, color, x, y, size, '
    'total_in, total_out, total_volume, lod_tier, org_category, is_fund_management_org, '
    'is_diet_member_related_org, law_clause, prefecture, occupation, diet_member_id, house, '
    'source_pdf_name, source_pdf_url, report_uid, has_report, is_party_hq, incumbency_status, '
    'leaf_bundle_json'
    ') VALUES ('
    '?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?'
    ')'
)


def _search_row_tuple(r: Dict[str, Any]) -> Tuple[Any, ...]:
    return (
        str(r['fiscal_year']),
        int(r['neg_volume']),
        str(r['node_id']),
        str(r['node_type']),
        str(r['label']),
        str(r['party_name']),
        str(r['color']),
        float(r['x']),
        float(r['y']),
        float(r['size']),
        int(r['total_in']),
        int(r['total_out']),
        int(r['total_volume']),
        int(r['lod_tier']),
        str(r['org_category']),
        int(r.get('is_fund_management_org') or 0),
        int(r.get('is_diet_member_related_org') or 0),
        str(r.get('law_clause') or ''),
        str(r['prefecture']),
        str(r['occupation']),
        str(r['diet_member_id']),
        str(r['house']),
        str(r['source_pdf_name']),
        str(r['source_pdf_url']),
        int(r.get('report_uid') or 0),
        int(r.get('has_report') or 0),
        int(r.get('is_party_hq') or 0),
        str(r.get('incumbency_status') or ''),
        str(r.get('leaf_bundle_json') or ''),
    )


_RECREATE_SEARCH_AND_BUNDLES_STMTS = (
    'DROP TABLE IF EXISTS node_bundles',
    'DROP TABLE IF EXISTS entity_search',
    """CREATE TABLE IF NOT EXISTS entity_search (
        fiscal_year TEXT NOT NULL,
        neg_volume INTEGER NOT NULL,
        node_id TEXT NOT NULL,
        node_type TEXT NOT NULL,
        label TEXT NOT NULL,
        party_name TEXT NOT NULL DEFAULT '',
        color TEXT NOT NULL DEFAULT '#64748B',
        x REAL NOT NULL DEFAULT 0,
        y REAL NOT NULL DEFAULT 0,
        size REAL NOT NULL DEFAULT 4,
        total_in INTEGER NOT NULL DEFAULT 0,
        total_out INTEGER NOT NULL DEFAULT 0,
        total_volume INTEGER NOT NULL DEFAULT 0,
        lod_tier INTEGER NOT NULL DEFAULT 3,
        org_category TEXT NOT NULL DEFAULT '',
        is_fund_management_org INTEGER NOT NULL DEFAULT 0,
        is_diet_member_related_org INTEGER NOT NULL DEFAULT 0,
        law_clause TEXT NOT NULL DEFAULT '',
        prefecture TEXT NOT NULL DEFAULT '',
        occupation TEXT NOT NULL DEFAULT '',
        diet_member_id TEXT NOT NULL DEFAULT '',
        house TEXT NOT NULL DEFAULT '',
        source_pdf_name TEXT NOT NULL DEFAULT '',
        source_pdf_url TEXT NOT NULL DEFAULT '',
        report_uid INTEGER NOT NULL DEFAULT 0,
        has_report INTEGER NOT NULL DEFAULT 0,
        is_party_hq INTEGER NOT NULL DEFAULT 0,
        incumbency_status TEXT NOT NULL DEFAULT '',
        leaf_bundle_json TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (fiscal_year, neg_volume, node_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS node_bundles (
        fiscal_year TEXT NOT NULL,
        node_id TEXT NOT NULL,
        bundle_json TEXT NOT NULL,
        PRIMARY KEY (fiscal_year, node_id)
    ) WITHOUT ROWID""",
    'DELETE FROM meta_years',
)


def _checkpoint_wal_safely(conn: sqlite3.Connection) -> None:
    try:
        row = conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        if row and int(row[0] or 0) != 0:
            conn.execute('PRAGMA wal_checkpoint(PASSIVE)')
    except sqlite3.Error:
        try:
            conn.execute('PRAGMA wal_checkpoint(PASSIVE)')
        except sqlite3.Error:
            pass


def _has_diff_changes(diff_plan: Dict[str, Any]) -> bool:
    return any(
        bool(diff_plan.get(k))
        for k in (
            'delete_bundle_keys',
            'delete_search_keys',
            'upsert_bundles',
            'upsert_search',
            'delete_years',
            'upsert_metas',
        )
    )


def apply_direct_local_sqlite(
    sqlite_path: str,
    *,
    metas: List[Dict[str, Any]],
    search_rows: List[Dict[str, Any]],
    bundle_rows: List[Dict[str, Any]],
    diff_plan: Optional[Dict[str, Any]] = None,
    ledger_path: Optional[str] = None,
    target: str = 'local',
) -> Dict[str, int]:
    """SQL バッチファイル生成をバイパスし、Miniflare ローカル SQLite へ executemany() で直接投入する。"""
    if not sqlite_path or not os.path.isfile(sqlite_path):
        raise FileNotFoundError(f'Local Miniflare D1 SQLite file not found: {sqlite_path}')

    t0 = time.perf_counter()
    if diff_plan is not None and not _has_diff_changes(diff_plan):
        ro = sqlite3.connect(f'file:{sqlite_path}?mode=ro', uri=True, timeout=30.0)
        try:
            tables = {
                str(r[0]) for r in ro.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            missing = [t for t in ('meta_years', 'entity_search', 'node_bundles') if t not in tables]
            if missing:
                raise RuntimeError(
                    f'[FAIL-FAST] Local D1 SQLite is missing required table(s): {", ".join(missing)}. '
                    'Run a full --fast-local seed first.'
                )
        finally:
            ro.close()
        elapsed = time.perf_counter() - t0
        print(f'  [DIRECT-LOCAL-SQLITE] 差分なし (upserts=0, deletes=0, {elapsed:.2f}s)')
        return {'applied_rows': 0, 'upserts': 0, 'deletes': 0}

    upserts = 0
    deletes = 0
    conn = sqlite3.connect(sqlite_path, timeout=30.0)
    try:
        tables = {
            str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        missing = [t for t in ('meta_years', 'entity_search', 'node_bundles') if t not in tables]
        if missing:
            raise RuntimeError(
                f'[FAIL-FAST] Local D1 SQLite is missing required table(s): {", ".join(missing)}. '
                'Run a full --fast-local seed first.'
            )
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        conn.execute('PRAGMA cache_size=-1048576')
        conn.execute('PRAGMA wal_autocheckpoint=0')
        orig_journal = str((conn.execute('PRAGMA journal_mode').fetchone() or ['WAL'])[0] or 'WAL').upper()
        conn.execute('PRAGMA journal_mode=MEMORY')
        try:
            with conn:
                if diff_plan is not None:
                    del_b = sorted(
                        (str(fy), str(nid)) for fy, nid in (diff_plan.get('delete_bundle_keys') or [])
                    )
                    if del_b:
                        conn.executemany('DELETE FROM node_bundles WHERE fiscal_year = ? AND node_id = ?', del_b)
                        deletes += len(del_b)
                    del_s = sorted(
                        (str(fy), int(nv), str(nid)) for fy, nv, nid in (diff_plan.get('delete_search_keys') or [])
                    )
                    if del_s:
                        conn.executemany(
                            'DELETE FROM entity_search WHERE fiscal_year = ? AND neg_volume = ? AND node_id = ?',
                            del_s,
                        )
                        deletes += len(del_s)
                    up_b = sorted(
                        (
                            (str(b['fiscal_year']), str(b['node_id']), str(b['bundle_json']))
                            for b, _h in (diff_plan.get('upsert_bundles') or [])
                        ),
                        key=lambda t: (t[0], t[1]),
                    )
                    if up_b:
                        conn.executemany(
                            'INSERT OR REPLACE INTO node_bundles (fiscal_year, node_id, bundle_json) VALUES (?, ?, ?)',
                            up_b,
                        )
                        upserts += len(up_b)
                    up_s = sorted(
                        (_search_row_tuple(r) for r, _h in (diff_plan.get('upsert_search') or [])),
                        key=lambda t: (t[0], t[1], t[2]),
                    )
                    if up_s:
                        conn.executemany(_SEARCH_INSERT_SQL, up_s)
                        upserts += len(up_s)
                    del_y = sorted((str(fy),) for fy in (diff_plan.get('delete_years') or []))
                    if del_y:
                        conn.executemany('DELETE FROM meta_years WHERE fiscal_year = ?', del_y)
                        deletes += len(del_y)
                    up_m = sorted(
                        (
                            (
                                str(m['fiscal_year']), str(m['label']), int(m['org_count']), int(m['node_count']),
                                int(m['edge_count']), int(m['total_income']), int(m['total_expense']),
                            )
                            for m, _h in (diff_plan.get('upsert_metas') or [])
                        ),
                        key=lambda t: t[0],
                    )
                    if up_m:
                        conn.executemany(
                            'INSERT OR REPLACE INTO meta_years '
                            '(fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?)',
                            up_m,
                        )
                        upserts += len(up_m)
                else:
                    # Recreate WITHOUT ROWID tables sequentially inside a single transaction (preserves ocr_feedback)
                    for stmt in _RECREATE_SEARCH_AND_BUNDLES_STMTS:
                        conn.execute(stmt)
                    if bundle_rows:
                        bundle_tuples = sorted(
                            (
                                (str(b['fiscal_year']), str(b['node_id']), str(b['bundle_json']))
                                for b in bundle_rows
                            ),
                            key=lambda t: (t[0], t[1]),
                        )
                        conn.executemany(
                            'INSERT OR REPLACE INTO node_bundles (fiscal_year, node_id, bundle_json) VALUES (?, ?, ?)',
                            bundle_tuples,
                        )
                        upserts += len(bundle_tuples)
                    if search_rows:
                        search_tuples = sorted(
                            (_search_row_tuple(r) for r in search_rows),
                            key=lambda t: (t[0], t[1], t[2]),
                        )
                        conn.executemany(_SEARCH_INSERT_SQL, search_tuples)
                        upserts += len(search_tuples)
                    if metas:
                        meta_tuples = sorted(
                            (
                                (
                                    str(m['fiscal_year']), str(m['label']), int(m['org_count']), int(m['node_count']),
                                    int(m['edge_count']), int(m['total_income']), int(m['total_expense']),
                                )
                                for m in metas
                            ),
                            key=lambda t: t[0],
                        )
                        conn.executemany(
                            'INSERT OR REPLACE INTO meta_years '
                            '(fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?)',
                            meta_tuples,
                        )
                        upserts += len(meta_tuples)
        finally:
            restore_mode = 'WAL' if orig_journal == 'WAL' else orig_journal
            try:
                conn.execute('PRAGMA wal_autocheckpoint=1000')
                conn.execute(f'PRAGMA journal_mode={restore_mode}')
            except sqlite3.Error:
                pass
        _checkpoint_wal_safely(conn)
    finally:
        conn.close()

    if ledger_path:
        if diff_plan is not None and os.path.exists(ledger_path):
            d1_ledger.apply_diff_plan_to_ledger(ledger_path, diff_plan)
        else:
            d1_ledger.write_full_ledger_snapshot(ledger_path, metas, search_rows, bundle_rows, target=target)

    elapsed = time.perf_counter() - t0
    print(
        f'  [DIRECT-LOCAL-SQLITE] 完了: upserts={upserts:,}, deletes={deletes:,}, '
        f'total={upserts + deletes:,} ({elapsed:.2f}s)'
    )
    return {'applied_rows': upserts + deletes, 'upserts': upserts, 'deletes': deletes}


def _run_fast_local_sqlite(
    db_name: str,
    batch_files: List[str],
    init_sql_path: str,
    feedback_sql_path: Optional[str],
    skip_init: bool,
    *,
    vacuum: bool = False,
    base_dir: Optional[str] = None,
    sql_runner: Optional[Callable[[str, str, bool], Tuple[bool, int, str]]] = None,
    chunk_size: int = 50,
) -> None:
    """ローカル Miniflare SQLite へ高速一括投入する（0002_local_feedback.sql は非破壊維持）。"""
    runner = sql_runner or run_wrangler_sql
    sqlite_path = _find_wrangler_local_sqlite(base_dir)
    if not skip_init:
        if sqlite_path is not None:
            init_conn = sqlite3.connect(sqlite_path, timeout=15)
            try:
                init_conn.execute('PRAGMA synchronous=OFF')
                with open(init_sql_path, 'r', encoding='utf-8') as f:
                    init_conn.executescript(f.read())
                if feedback_sql_path and os.path.exists(feedback_sql_path):
                    with open(feedback_sql_path, 'r', encoding='utf-8') as f:
                        init_conn.executescript(f.read())
                init_conn.commit()
            finally:
                init_conn.close()
        else:
            ok, _, err_msg = runner(db_name, init_sql_path, False)
            if not ok:
                print(f'[ERROR] {os.path.basename(init_sql_path)} failed:\n{err_msg}', file=sys.stderr)
                sys.exit(1)
            if feedback_sql_path and os.path.exists(feedback_sql_path):
                ok_fb, _, err_fb = runner(db_name, feedback_sql_path, False)
                if not ok_fb:
                    print(f'[ERROR] {os.path.basename(feedback_sql_path)} failed:\n{err_fb}', file=sys.stderr)
                    sys.exit(1)
            sqlite_path = _find_wrangler_local_sqlite(base_dir)

    if not sqlite_path:
        print('[ERROR] Local Miniflare D1 SQLite file not found after migration.', file=sys.stderr)
        sys.exit(1)

    t0 = time.time()
    conn = sqlite3.connect(sqlite_path, timeout=30.0)
    try:
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        conn.execute('PRAGMA cache_size=-1048576')
        conn.execute('PRAGMA wal_autocheckpoint=0')
        orig_journal = str((conn.execute('PRAGMA journal_mode').fetchone() or ['WAL'])[0] or 'WAL').upper()
        conn.execute('PRAGMA journal_mode=MEMORY')
        try:
            total = len(batch_files)
            eff_chunk = max(1, int(chunk_size))
            for start in range(0, total, eff_chunk):
                chunk = batch_files[start:start + eff_chunk]
                sql_parts: List[str] = []
                for bf in chunk:
                    with open(bf, 'r', encoding='utf-8') as f:
                        s = f.read()
                    if s.strip():
                        sql_parts.append(s)
                if sql_parts:
                    try:
                        conn.executescript('BEGIN;\n' + '\n'.join(sql_parts) + '\nCOMMIT;')
                    except sqlite3.Error:
                        conn.rollback()
                        raise
                done = min(start + len(chunk), total)
                pct = done * 100.0 / total
                print(f'  [LOCAL][FAST] {done}/{total} ({pct:.1f}%) ({time.time() - t0:.1f}s)')
        finally:
            restore_mode = 'WAL' if orig_journal == 'WAL' else orig_journal
            try:
                conn.execute('PRAGMA wal_autocheckpoint=1000')
                conn.execute(f'PRAGMA journal_mode={restore_mode}')
            except sqlite3.Error:
                pass
        conn.execute('ANALYZE')
        conn.commit()
        if vacuum:
            page_cnt = int((conn.execute('PRAGMA page_count').fetchone() or [0])[0] or 0)
            free_cnt = int((conn.execute('PRAGMA freelist_count').fetchone() or [0])[0] or 0)
            if page_cnt > 0 and free_cnt * 10 > page_cnt:
                conn.execute('VACUUM')
        _checkpoint_wal_safely(conn)
    finally:
        conn.close()
    try:
        size_mb = os.path.getsize(sqlite_path) / (1024 * 1024)
        print(f'  [LOCAL][FAST] SQLite 最適化完了: {size_mb:.2f} MiB ({os.path.basename(sqlite_path)})')
    except OSError:
        pass


def _compute_manifest_hash(manifest_path: str) -> str:
    with open(manifest_path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def _default_state(db_name: str, manifest_hash: str, total_batches: int) -> Dict[str, Any]:
    return {
        'db_name': db_name,
        'manifest_hash': manifest_hash,
        'total_batches': total_batches,
        'init_applied': False,
        'last_completed_index': 0,
        'total_rows_inserted': 0,
        'total_d1_rows_written': 0,
        'mult_search': DEFAULT_MULT_NODES,
        'mult_bundles': DEFAULT_MULT_NODES,
        'runs': [],
    }


def _print_status(state_path: Optional[str], total_batches: int, max_writes: int) -> None:
    if not state_path or not os.path.exists(state_path):
        print(f'[STATUS] 未実行 (0/{total_batches} バッチ, 次回開始: #1, 日次予算上限: {max_writes:,} rows_written)')
        return
    with open(state_path, 'r', encoding='utf-8') as f:
        st = json.load(f)
    done = int(st.get('last_completed_index', 0))
    tot = int(st.get('total_batches', total_batches)) or total_batches
    pct = (done * 100.0 / tot) if tot else 0.0
    today_utc = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    today_writes = sum(int(r.get('d1_rows_written', 0)) for r in st.get('runs', []) if r.get('utc_date') == today_utc)
    remaining = max(0, tot - done)
    print(
        f'[STATUS] {done}/{tot} バッチ完了 ({pct:.1f}%), '
        f'挿入行数累計={int(st.get("total_rows_inserted", 0)):,}, '
        f'D1書込累計={int(st.get("total_d1_rows_written", 0)):,}, '
        f'本日(UTC {today_utc})={today_writes:,}/{max_writes:,}, '
        f'残={remaining} バッチ'
    )


def seed_batches(
    *,
    db_name: str,
    batches_dir: str,
    remote: bool,
    start_index: Optional[int] = None,
    skip_init: bool = False,
    max_writes: Optional[int] = None,
    state_file: Optional[str] = None,
    reset: bool = False,
    force_today: bool = False,
    init_sql_path: Optional[str] = None,
    feedback_sql_path: Optional[str] = None,
    diff_mode: bool = False,
    ledger_path: Optional[str] = None,
    fast_local: bool = False,
    vacuum: bool = False,
    sql_runner: Optional[Callable[[str, str, bool], Tuple[bool, int, str]]] = None,
    utc_date_provider: Optional[Callable[[], str]] = None,
) -> Dict[str, Any]:
    mode = 'REMOTE' if remote else 'LOCAL'
    if diff_mode:
        mode = f'{mode}][DIFF'
        skip_init = True
    runner = sql_runner or run_wrangler_sql
    today_utc = utc_date_provider() if utc_date_provider else datetime.now(timezone.utc).strftime('%Y-%m-%d')
    eff_max_writes = DEFAULT_REMOTE_MAX_WRITES if (max_writes is None and remote) else (0 if max_writes is None else max(0, int(max_writes)))

    manifest_path = os.path.join(batches_dir, 'manifest.json')
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest_obj = json.load(f)
    manifest_hash = _compute_manifest_hash(manifest_path)
    batch_files = sorted(glob.glob(os.path.join(batches_dir, 'seed_*.sql')), key=_batch_sort_key)
    total = len(batch_files)
    if total == 0:
        if diff_mode and int(manifest_obj.get('batch_count', 0)) == 0:
            print(f'[{mode}] 差分 0 件のため投入不要です。')
            return _default_state(db_name, manifest_hash, 0)
        print(f'[ERROR] No seed_*.sql files found in {batches_dir}', file=sys.stderr)
        sys.exit(1)

    eff_ledger_path = ledger_path or d1_ledger.default_ledger_path('public' if remote else 'local')
    batch_deltas: Dict[str, Dict[str, Any]] = {}
    if diff_mode:
        if not os.path.exists(eff_ledger_path):
            print(f'[ERROR] Refusing --diff seed: ledger not found at {eff_ledger_path}', file=sys.stderr)
            sys.exit(1)
        deltas_path = os.path.join(batches_dir, 'batch_deltas.json')
        if os.path.exists(deltas_path):
            with open(deltas_path, 'r', encoding='utf-8') as f:
                batch_deltas = json.load(f)

    if fast_local and not remote and sql_runner is None:
        if diff_mode:
            _applied, inserted = _run_fast_local_diff_sqlite(batch_files, batch_deltas, eff_ledger_path)
            st = _default_state(db_name, manifest_hash, total)
            st['init_applied'] = True
            st['last_completed_index'] = total
            st['total_rows_inserted'] = inserted
            st['total_d1_rows_written'] = inserted
            return st
        eff_init = init_sql_path or os.path.join(BASE_DIR, 'migrations', '0001_init.sql')
        eff_fb = feedback_sql_path if feedback_sql_path is not None else os.path.join(BASE_DIR, 'migrations', '0002_local_feedback.sql')
        _run_fast_local_sqlite(db_name, batch_files, eff_init, eff_fb, skip_init, vacuum=vacuum)
        ledger_target_src = os.path.join(batches_dir, 'ledger_target.sqlite')
        if os.path.exists(ledger_target_src) and eff_ledger_path:
            d1_ledger.install_ledger_snapshot(ledger_target_src, eff_ledger_path)
        st = _default_state(db_name, manifest_hash, total)
        st['init_applied'] = not skip_init
        st['last_completed_index'] = total
        return st

    eff_state_file = state_file
    if eff_state_file is None and remote:
        eff_state_file = os.path.join(batches_dir, '.remote_seed_state.json')

    if eff_state_file and os.path.exists(eff_state_file) and not reset:
        with open(eff_state_file, 'r', encoding='utf-8') as f:
            state = json.load(f)
        if state.get('manifest_hash') != manifest_hash:
            if diff_mode:
                state = _default_state(db_name, manifest_hash, total)
            elif int(state.get('last_completed_index', 0)) > 0:
                print(
                    '[ERROR] manifest.json has changed since partial seed started. '
                    'Pass --reset to recreate remote tables cleanly.',
                    file=sys.stderr,
                )
                sys.exit(1)
        state['total_batches'] = total
    else:
        state = _default_state(db_name, manifest_hash, total)

    if start_index is not None:
        effective_start = max(1, int(start_index))
    else:
        effective_start = int(state.get('last_completed_index', 0)) + 1

    if effective_start > total:
        print(f'[{mode}] すでに全 {total}/{total} バッチ投入完了済みです。')
        return state

    today_prior_writes = 0
    if not force_today:
        today_prior_writes = sum(
            int(r.get('d1_rows_written', 0))
            for r in state.get('runs', [])
            if r.get('utc_date') == today_utc
        )

    if eff_max_writes > 0 and today_prior_writes >= eff_max_writes:
        print(
            f'[{mode}] 本日(UTC {today_utc})の書込予算に到達済みです '
            f'({today_prior_writes:,} / {eff_max_writes:,} rows_written)。'
            f'次回(UTC 00:00 / JST 09:00 以降)にバッチ #{effective_start}/{total} から再開してください: '
            'npm run d1:seed:remote'
        )
        return state

    session_writes = 0
    session_rows_inserted = 0
    session_batches = 0
    session_start_batch: Optional[int] = None
    run_entry: Optional[Dict[str, Any]] = None

    def _record_progress(d1_writes: int, inserted_rows: int, batch_idx: Optional[int]) -> None:
        nonlocal run_entry, session_start_batch
        state['total_d1_rows_written'] = int(state.get('total_d1_rows_written', 0)) + d1_writes
        state['total_rows_inserted'] = int(state.get('total_rows_inserted', 0)) + inserted_rows
        if batch_idx is not None:
            state['last_completed_index'] = batch_idx
            if session_start_batch is None:
                session_start_batch = batch_idx
        if eff_state_file:
            if run_entry is None:
                run_entry = {
                    'utc_date': today_utc,
                    'start_batch': session_start_batch or effective_start,
                    'end_batch': int(state['last_completed_index']),
                    'batches': session_batches,
                    'rows_inserted': session_rows_inserted,
                    'd1_rows_written': session_writes,
                }
                state.setdefault('runs', []).append(run_entry)
            else:
                run_entry['end_batch'] = int(state['last_completed_index'])
                run_entry['batches'] = session_batches
                run_entry['rows_inserted'] = session_rows_inserted
                run_entry['d1_rows_written'] = session_writes
            atomic_write_json(eff_state_file, state)

    if not skip_init and not state.get('init_applied', False) and effective_start == 1:
        eff_init_sql = init_sql_path or os.path.join(BASE_DIR, 'migrations', '0001_init.sql')
        if not os.path.exists(eff_init_sql):
            print(f'[ERROR] Required migration SQL not found: {eff_init_sql}', file=sys.stderr)
            sys.exit(1)
        print(f'[{mode}] Applying {os.path.basename(eff_init_sql)}...')
        ok, init_writes, err_msg = runner(db_name, eff_init_sql, remote)
        if not ok:
            print(f'[ERROR] {os.path.basename(eff_init_sql)} failed:\n{err_msg}', file=sys.stderr)
            sys.exit(1)
        if not remote:
            eff_fb_sql = feedback_sql_path if feedback_sql_path is not None else os.path.join(BASE_DIR, 'migrations', '0002_local_feedback.sql')
            if eff_fb_sql and os.path.exists(eff_fb_sql):
                ok_fb, fb_writes, err_fb = runner(db_name, eff_fb_sql, False)
                if not ok_fb:
                    print(f'[ERROR] {os.path.basename(eff_fb_sql)} failed:\n{err_fb}', file=sys.stderr)
                    sys.exit(1)
                init_writes += fb_writes
        state['init_applied'] = True
        session_writes += init_writes
        _record_progress(init_writes, 0, None)

    mult_search = float(state.get('mult_search', DEFAULT_MULT_NODES))
    mult_bundles = float(state.get('mult_bundles', DEFAULT_MULT_NODES))

    print(
        f'[{mode}] Seeding batches #{effective_start}..#{total} from {batches_dir} '
        f'(budget={eff_max_writes if eff_max_writes > 0 else "unlimited"}, today_used={today_prior_writes:,})...'
    )

    stopped_reason = 'completed'
    for idx in range(effective_start, total + 1):
        bf = batch_files[idx - 1]
        counts = count_sql_statements(bf)
        row_cnt = counts['search'] + counts['bundles'] + counts['meta']
        est_writes = estimate_batch_writes(counts, mult_search=mult_search, mult_bundles=mult_bundles)

        if eff_max_writes > 0 and (today_prior_writes + session_writes + est_writes) > eff_max_writes:
            can_force_first = (today_prior_writes == 0 and session_batches == 0 and est_writes <= 100_000)
            if not can_force_first:
                stopped_reason = 'budget'
                break

        ok, actual_writes, err_msg = runner(db_name, bf, remote)
        if not ok:
            if is_daily_write_limit_error(err_msg):
                stopped_reason = 'quota'
                print(
                    f'[{mode}] D1 daily write quota hit at batch #{idx} ({os.path.basename(bf)}); '
                    f'stopping cleanly at batch #{idx - 1}.',
                    file=sys.stderr,
                )
                break
            print(f'[ERROR] {os.path.basename(bf)} failed:\n{err_msg}', file=sys.stderr)
            sys.exit(1)

        eff_writes = actual_writes if actual_writes > 0 else est_writes
        if actual_writes > 0 and row_cnt > 0:
            obs_ratio = max(1.0, actual_writes / float(row_cnt))
            if counts['bundles'] == 0 and counts['search'] > 0:
                mult_search = round(max(1.0, obs_ratio), 3)
                state['mult_search'] = mult_search
            elif counts['search'] == 0 and counts['bundles'] > 0:
                mult_bundles = round(max(1.0, obs_ratio), 3)
                state['mult_bundles'] = mult_bundles

        session_batches += 1
        session_rows_inserted += row_cnt
        session_writes += eff_writes
        if diff_mode and eff_ledger_path and batch_deltas:
            bf_name = os.path.basename(bf)
            if bf_name in batch_deltas:
                d1_ledger.apply_batch_delta(eff_ledger_path, batch_deltas[bf_name])
        _record_progress(eff_writes, row_cnt, idx)

        if session_batches % 10 == 0 or idx == total:
            pct = idx * 100.0 / total
            print(
                f'  [{mode}] {idx}/{total} ({pct:.1f}%) '
                f'session_writes={session_writes:,} (today={today_prior_writes + session_writes:,})'
            )

    done_idx = int(state.get('last_completed_index', 0))
    remaining = max(0, total - done_idx)
    if remaining == 0:
        if not diff_mode and eff_ledger_path:
            ledger_target_src = os.path.join(batches_dir, 'ledger_target.sqlite')
            if os.path.exists(ledger_target_src):
                d1_ledger.install_ledger_snapshot(ledger_target_src, eff_ledger_path)
                print(f'[{mode}] ハッシュ台帳を最新化しました: {eff_ledger_path}')
        print(
            f'[{mode}] 完了! 全 {total}/{total} バッチ投入済み '
            f'(累計挿入={int(state["total_rows_inserted"]):,}行, 累計D1書込={int(state["total_d1_rows_written"]):,})'
        )
    else:
        pct = done_idx * 100.0 / total
        print(
            f'[{mode}] 本日分停止 ({stopped_reason}): {done_idx}/{total} バッチ完了 ({pct:.1f}%), '
            f'今回書込={session_writes:,} (本日累計={today_prior_writes + session_writes:,}), '
            f'残={remaining} バッチ。次回(UTC 00:00 / JST 09:00 以降)は "npm run d1:seed:remote" で再開してください。'
        )
    return state


def main():
    parser = argparse.ArgumentParser(description='Seed FundMesh Cloudflare D1 database (Compact D1 + Local Feedback)')
    parser.add_argument('--db-name', default='fundmesh-db')
    parser.add_argument('--remote', action='store_true', help='リモート本番D1へ投入する')
    parser.add_argument('--fast-local', action='store_true', help='ローカル Miniflare SQLite へ高速直接投入する')
    parser.add_argument('--vacuum', action='store_true', help='--fast-local フル投入後に不要領域が大きい場合のみ VACUUM を実行する')
    parser.add_argument('--batches-dir', default=None, help='SQLバッチディレクトリ')
    parser.add_argument('--start-index', type=int, default=None, help='再開用バッチ番号 (1始まり)')
    parser.add_argument('--skip-init', action='store_true', help='0001_init.sql をスキップ')
    parser.add_argument('--max-writes', type=int, default=None, help='1日あたりの D1 rows_written 上限 (remote既定: 95000, local既定: 0=無制限)')
    parser.add_argument('--state-file', default=None, help='再開状態の保存JSONファイルパス')
    parser.add_argument('--reset', action='store_true', help='再開状態を初期化し、0001_init.sql から再投入する')
    parser.add_argument('--status', action='store_true', help='現在の分割投入進捗を表示して終了する')
    parser.add_argument('--force-today', action='store_true', help='同日(UTC)の累計消費チェックを無視して追記実行する')
    parser.add_argument('--diff', action='store_true', help='差分 SQL バッチを投入し、成功バッチごとに d1_ledger.sqlite を更新する')
    parser.add_argument('--prune-stale-local', action='store_true', help='アクティブ以外の孤立ローカル Miniflare D1 SQLite ファイルを削除する')
    parser.add_argument('--ledger', default=None, help='D1 ハッシュ台帳 SQLite パス')
    args = parser.parse_args()

    if args.prune_stale_local:
        res = prune_stale_local_sqlite_files()
        freed_mb = res['freed_bytes'] / (1024 * 1024)
        print(
            f"[LOCAL][PRUNE] active={res['active']} removed={len(res['removed'])} "
            f"freed={freed_mb:.2f} MiB files={res['removed']}"
        )
        if not args.status and not args.fast_local and not args.remote and not args.diff and not args.batches_dir:
            return

    default_sub = ('seed_batches_public' if args.remote else 'seed_batches_local') + ('_diff' if args.diff else '')
    batches_dir = args.batches_dir or os.path.join(BASE_DIR, 'migrations', default_sub)

    if args.remote:
        verify_remote_safe(batches_dir)

    if not os.path.isdir(batches_dir):
        print(f'[ERROR] Seed batches directory not found: {batches_dir}', file=sys.stderr)
        sys.exit(1)

    manifest_path = os.path.join(batches_dir, 'manifest.json')
    if not os.path.exists(manifest_path):
        print(f'[ERROR] Required manifest.json not found in {batches_dir}', file=sys.stderr)
        sys.exit(1)
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest_obj = json.load(f)

    batch_files = sorted(glob.glob(os.path.join(batches_dir, 'seed_*.sql')), key=_batch_sort_key)
    total = len(batch_files)
    if total == 0:
        if args.diff and int(manifest_obj.get('batch_count', 0)) == 0:
            print('[DIFF] 差分 0 件のため投入不要です。')
            return
        print(f'[ERROR] No seed_*.sql files found in {batches_dir}', file=sys.stderr)
        sys.exit(1)

    eff_max_writes = DEFAULT_REMOTE_MAX_WRITES if (args.max_writes is None and args.remote) else (0 if args.max_writes is None else max(0, int(args.max_writes)))
    eff_state_file = args.state_file if args.state_file is not None else (os.path.join(batches_dir, '.remote_seed_state.json') if args.remote else None)

    if args.status:
        _print_status(eff_state_file, total, eff_max_writes)
        return

    seed_batches(
        db_name=args.db_name,
        batches_dir=batches_dir,
        remote=args.remote,
        start_index=args.start_index,
        skip_init=args.skip_init,
        max_writes=args.max_writes,
        state_file=args.state_file,
        reset=args.reset,
        force_today=args.force_today,
        diff_mode=args.diff,
        ledger_path=args.ledger,
        fast_local=args.fast_local,
        vacuum=args.vacuum,
    )


if __name__ == '__main__':
    main()
