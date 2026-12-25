# -*- coding: utf-8 -*-
"""Compact D1 差分投入用のハッシュ台帳 (migrations/d1_ledger.sqlite) 管理モジュール。"""

import hashlib
import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PUBLIC_LEDGER = os.path.join(BASE_DIR, 'migrations', 'd1_ledger.sqlite')
DEFAULT_LOCAL_LEDGER = os.path.join(BASE_DIR, 'migrations', 'd1_ledger_local.sqlite')
LEDGER_HASH_VERSION = '2'

LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS ledger_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_years (
    fiscal_year TEXT PRIMARY KEY,
    row_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_search (
    fiscal_year TEXT NOT NULL,
    node_id TEXT NOT NULL,
    neg_volume INTEGER NOT NULL,
    row_hash TEXT NOT NULL,
    PRIMARY KEY (fiscal_year, node_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ledger_bundles (
    fiscal_year TEXT NOT NULL,
    node_id TEXT NOT NULL,
    row_hash TEXT NOT NULL,
    PRIMARY KEY (fiscal_year, node_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ledger_layout (
    fiscal_year TEXT NOT NULL,
    node_id TEXT NOT NULL,
    x REAL NOT NULL,
    y REAL NOT NULL,
    PRIMARY KEY (fiscal_year, node_id)
) WITHOUT ROWID;
"""


def default_ledger_path(target: str) -> str:
    return DEFAULT_PUBLIC_LEDGER if target == 'public' else DEFAULT_LOCAL_LEDGER


def init_ledger(conn: sqlite3.Connection) -> None:
    conn.executescript(LEDGER_DDL)


def get_ledger_hash_version(conn: sqlite3.Connection) -> str:
    tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    if 'ledger_meta' not in tables:
        return '1'
    row = conn.execute("SELECT value FROM ledger_meta WHERE key = 'hash_version'").fetchone()
    return str(row[0]) if row and row[0] is not None else '1'


def load_layout_coords(
    ledger_path: Optional[str],
    fiscal_year: str,
) -> Dict[str, Tuple[float, float]]:
    """台帳の ledger_layout から指定年度の (node_id -> (x, y)) キャッシュを読み込む。"""
    if not ledger_path or not os.path.exists(ledger_path):
        return {}
    conn = sqlite3.connect(f'file:{ledger_path}?mode=ro', uri=True)
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger_layout'"
        ).fetchone()
        if not has_tbl:
            return {}
        rows = conn.execute(
            'SELECT node_id, x, y FROM ledger_layout WHERE fiscal_year = ?',
            (str(fiscal_year),),
        ).fetchall()
        return {str(nid): (float(x), float(y)) for nid, x, y in rows}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def save_layout_coords(
    ledger_path: Optional[str],
    fiscal_year: str,
    coords_items: Iterable[Tuple[str, float, float]],
) -> int:
    """全ノード (other_income / other_expense 含む) の座標キャッシュを ledger_layout へ保存する。"""
    if not ledger_path or not os.path.exists(ledger_path):
        return 0
    fy = str(fiscal_year)
    rows = sorted(
        ((fy, str(nid), float(x), float(y)) for nid, x, y in coords_items),
        key=lambda t: t[1],
    )
    conn = sqlite3.connect(ledger_path, timeout=15)
    try:
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        init_ledger(conn)
        with conn:
            conn.execute('DELETE FROM ledger_layout WHERE fiscal_year = ?', (fy,))
            if rows:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_layout (fiscal_year, node_id, x, y) VALUES (?, ?, ?, ?)',
                    rows,
                )
    finally:
        conn.close()
    return len(rows)


def _canonical_hash(values: Iterable[Any]) -> str:
    raw = json.dumps(list(values), ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def _fast_hash_fields(fields: Sequence[str]) -> str:
    payload = '\x1f'.join(f'{len(s)}:{s}' for s in fields)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]


def _fmt_float_v2(val: Any) -> str:
    return f'{float(val or 0.0):.4f}'


def _hash_meta_values_v2(
    fiscal_year: Any,
    label: Any,
    org_count: Any,
    node_count: Any,
    edge_count: Any,
    total_income: Any,
    total_expense: Any,
) -> str:
    return _fast_hash_fields((
        str(fiscal_year or ''),
        str(label or ''),
        str(int(org_count or 0)),
        str(int(node_count or 0)),
        str(int(edge_count or 0)),
        str(int(total_income or 0)),
        str(int(total_expense or 0)),
    ))


def _hash_search_values_v2(
    fiscal_year: Any,
    neg_volume: Any,
    node_id: Any,
    node_type: Any,
    label: Any,
    party_name: Any,
    color: Any,
    x: Any,
    y: Any,
    size: Any,
    total_in: Any,
    total_out: Any,
    total_volume: Any,
    lod_tier: Any,
    org_category: Any,
    is_fund_management_org: Any,
    is_diet_member_related_org: Any,
    law_clause: Any,
    prefecture: Any,
    occupation: Any,
    diet_member_id: Any,
    house: Any,
    source_pdf_name: Any,
    source_pdf_url: Any,
    report_uid: Any,
    has_report: Any,
    is_party_hq: Any,
    incumbency_status: Any,
    leaf_bundle_json: Any,
) -> str:
    return _fast_hash_fields((
        str(fiscal_year or ''),
        str(int(neg_volume or 0)),
        str(node_id or ''),
        str(node_type or ''),
        str(label or ''),
        str(party_name or ''),
        str(color or ''),
        _fmt_float_v2(x),
        _fmt_float_v2(y),
        _fmt_float_v2(size),
        str(int(total_in or 0)),
        str(int(total_out or 0)),
        str(int(total_volume or 0)),
        str(int(lod_tier or 3)),
        str(org_category or ''),
        str(int(is_fund_management_org or 0)),
        str(int(is_diet_member_related_org or 0)),
        str(law_clause or ''),
        str(prefecture or ''),
        str(occupation or ''),
        str(diet_member_id or ''),
        str(house or ''),
        str(source_pdf_name or ''),
        str(source_pdf_url or ''),
        str(int(report_uid or 0)),
        str(int(has_report or 0)),
        str(int(is_party_hq or 0)),
        str(incumbency_status or ''),
        str(leaf_bundle_json or ''),
    ))


def _hash_bundle_values_v2(fiscal_year: Any, node_id: Any, bundle_json: Any) -> str:
    return _fast_hash_fields((
        str(fiscal_year or ''),
        str(node_id or ''),
        str(bundle_json or ''),
    ))


def hash_meta_row(row: Dict[str, Any], *, version: str = LEDGER_HASH_VERSION) -> str:
    if str(version) == '1':
        return _canonical_hash([
            str(row.get('fiscal_year') or ''),
            str(row.get('label') or ''),
            int(row.get('org_count') or 0),
            int(row.get('node_count') or 0),
            int(row.get('edge_count') or 0),
            int(row.get('total_income') or 0),
            int(row.get('total_expense') or 0),
        ])
    return _hash_meta_values_v2(
        row.get('fiscal_year'),
        row.get('label'),
        row.get('org_count'),
        row.get('node_count'),
        row.get('edge_count'),
        row.get('total_income'),
        row.get('total_expense'),
    )


def hash_search_row(row: Dict[str, Any], *, version: str = LEDGER_HASH_VERSION) -> str:
    if str(version) == '1':
        return _canonical_hash([
            str(row.get('fiscal_year') or ''),
            int(row.get('neg_volume') or 0),
            str(row.get('node_id') or ''),
            str(row.get('node_type') or ''),
            str(row.get('label') or ''),
            str(row.get('party_name') or ''),
            str(row.get('color') or ''),
            float(row.get('x') or 0.0),
            float(row.get('y') or 0.0),
            float(row.get('size') or 0.0),
            int(row.get('total_in') or 0),
            int(row.get('total_out') or 0),
            int(row.get('total_volume') or 0),
            int(row.get('lod_tier') or 3),
            str(row.get('org_category') or ''),
            int(row.get('is_fund_management_org') or 0),
            int(row.get('is_diet_member_related_org') or 0),
            str(row.get('law_clause') or ''),
            str(row.get('prefecture') or ''),
            str(row.get('occupation') or ''),
            str(row.get('diet_member_id') or ''),
            str(row.get('house') or ''),
            str(row.get('source_pdf_name') or ''),
            str(row.get('source_pdf_url') or ''),
            int(row.get('report_uid') or 0),
            int(row.get('has_report') or 0),
            int(row.get('is_party_hq') or 0),
            str(row.get('incumbency_status') or ''),
            str(row.get('leaf_bundle_json') or ''),
        ])
    return _hash_search_values_v2(
        row.get('fiscal_year'),
        row.get('neg_volume'),
        row.get('node_id'),
        row.get('node_type'),
        row.get('label'),
        row.get('party_name'),
        row.get('color'),
        row.get('x'),
        row.get('y'),
        row.get('size'),
        row.get('total_in'),
        row.get('total_out'),
        row.get('total_volume'),
        row.get('lod_tier'),
        row.get('org_category'),
        row.get('is_fund_management_org'),
        row.get('is_diet_member_related_org'),
        row.get('law_clause'),
        row.get('prefecture'),
        row.get('occupation'),
        row.get('diet_member_id'),
        row.get('house'),
        row.get('source_pdf_name'),
        row.get('source_pdf_url'),
        row.get('report_uid'),
        row.get('has_report'),
        row.get('is_party_hq'),
        row.get('incumbency_status'),
        row.get('leaf_bundle_json'),
    )


def hash_bundle_row(row: Dict[str, Any], *, version: str = LEDGER_HASH_VERSION) -> str:
    if str(version) == '1':
        return _canonical_hash([
            str(row.get('fiscal_year') or ''),
            str(row.get('node_id') or ''),
            str(row.get('bundle_json') or ''),
        ])
    return _hash_bundle_values_v2(
        row.get('fiscal_year'),
        row.get('node_id'),
        row.get('bundle_json'),
    )


def _read_existing_layout_rows(ledger_path: str) -> List[Tuple[str, str, float, float]]:
    if not ledger_path or not os.path.exists(ledger_path):
        return []
    conn = sqlite3.connect(f'file:{ledger_path}?mode=ro', uri=True)
    try:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger_layout'"
        ).fetchone()
        if not has_tbl:
            return []
        rows = conn.execute(
            'SELECT fiscal_year, node_id, x, y FROM ledger_layout ORDER BY fiscal_year, node_id'
        ).fetchall()
        return [(str(fy), str(nid), float(x), float(y)) for fy, nid, x, y in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def write_full_ledger_snapshot(
    out_path: str,
    metas: List[Dict[str, Any]],
    search_rows: List[Dict[str, Any]],
    bundle_rows: List[Dict[str, Any]],
    *,
    target: str,
) -> str:
    """現在出力全体の Compact D1 ハッシュ台帳スナップショットをアトミックに保存する。"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    preserved_layout = _read_existing_layout_rows(out_path)
    tmp_path = f'{out_path}.tmp'
    if os.path.exists(tmp_path):
        os.remove(tmp_path)

    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    sorted_metas = sorted(metas, key=lambda m: str(m['fiscal_year']))
    sorted_search = sorted(search_rows, key=lambda r: (str(r['fiscal_year']), str(r['node_id'])))
    sorted_bundles = sorted(bundle_rows, key=lambda b: (str(b['fiscal_year']), str(b['node_id'])))

    conn = sqlite3.connect(tmp_path)
    try:
        conn.execute('PRAGMA journal_mode=OFF')
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        init_ledger(conn)
        with conn:
            conn.executemany(
                'INSERT OR REPLACE INTO ledger_meta (key, value) VALUES (?, ?)',
                [
                    ('target', str(target)),
                    ('hash_version', LEDGER_HASH_VERSION),
                    ('updated_at', now_iso),
                    ('search_count', str(len(sorted_search))),
                    ('bundle_count', str(len(sorted_bundles))),
                ],
            )
            conn.executemany(
                'INSERT OR REPLACE INTO ledger_years (fiscal_year, row_hash) VALUES (?, ?)',
                [(str(m['fiscal_year']), hash_meta_row(m, version=LEDGER_HASH_VERSION)) for m in sorted_metas],
            )
            conn.executemany(
                'INSERT OR REPLACE INTO ledger_search (fiscal_year, node_id, neg_volume, row_hash) VALUES (?, ?, ?, ?)',
                [
                    (str(r['fiscal_year']), str(r['node_id']), int(r['neg_volume']), hash_search_row(r, version=LEDGER_HASH_VERSION))
                    for r in sorted_search
                ],
            )
            conn.executemany(
                'INSERT OR REPLACE INTO ledger_bundles (fiscal_year, node_id, row_hash) VALUES (?, ?, ?)',
                [
                    (str(b['fiscal_year']), str(b['node_id']), hash_bundle_row(b, version=LEDGER_HASH_VERSION))
                    for b in sorted_bundles
                ],
            )
            if preserved_layout:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_layout (fiscal_year, node_id, x, y) VALUES (?, ?, ?, ?)',
                    preserved_layout,
                )
    finally:
        conn.close()

    os.replace(tmp_path, out_path)
    return out_path


def ensure_local_ledger_v2_from_sqlite(
    ledger_path: str,
    local_sqlite_path: str,
    *,
    target: str = 'local',
) -> bool:
    """ローカル Miniflare SQLite から直接 v2 高速ハッシュ台帳を再構築（旧 v1 台帳の自動アップグレード）する。"""
    if not local_sqlite_path or not os.path.isfile(local_sqlite_path):
        return False

    preserved_layout: List[Tuple[str, str, float, float]] = []
    if os.path.exists(ledger_path):
        lconn = sqlite3.connect(f'file:{ledger_path}?mode=ro', uri=True)
        try:
            tables = {
                str(r[0]) for r in lconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if (
                {'ledger_years', 'ledger_search', 'ledger_bundles'}.issubset(tables)
                and get_ledger_hash_version(lconn) == LEDGER_HASH_VERSION
            ):
                return False
            if 'ledger_layout' in tables:
                preserved_layout = [
                    (str(fy), str(nid), float(x), float(y))
                    for fy, nid, x, y in lconn.execute(
                        'SELECT fiscal_year, node_id, x, y FROM ledger_layout ORDER BY fiscal_year, node_id'
                    ).fetchall()
                ]
        finally:
            lconn.close()

    t0 = time.perf_counter()
    src = sqlite3.connect(f'file:{local_sqlite_path}?mode=ro', uri=True, timeout=30.0)
    try:
        src_tables = {
            str(r[0]) for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if not {'meta_years', 'entity_search', 'node_bundles'}.issubset(src_tables):
            return False

        year_rows = sorted(
            (
                (str(r[0]), _hash_meta_values_v2(*r))
                for r in src.execute(
                    'SELECT fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense '
                    'FROM meta_years'
                )
            ),
            key=lambda t: t[0],
        )
        search_hashes = sorted(
            (
                (str(r[0]), str(r[2]), int(r[1]), _hash_search_values_v2(*r))
                for r in src.execute(
                    'SELECT fiscal_year, neg_volume, node_id, node_type, label, party_name, color, '
                    'x, y, size, total_in, total_out, total_volume, lod_tier, org_category, '
                    'is_fund_management_org, is_diet_member_related_org, law_clause, prefecture, '
                    'occupation, diet_member_id, house, source_pdf_name, source_pdf_url, '
                    'report_uid, has_report, is_party_hq, incumbency_status, leaf_bundle_json '
                    'FROM entity_search'
                )
            ),
            key=lambda t: (t[0], t[1]),
        )
        bundle_hashes = sorted(
            (
                (str(r[0]), str(r[1]), _hash_bundle_values_v2(*r))
                for r in src.execute('SELECT fiscal_year, node_id, bundle_json FROM node_bundles')
            ),
            key=lambda t: (t[0], t[1]),
        )
    finally:
        src.close()

    os.makedirs(os.path.dirname(os.path.abspath(ledger_path)), exist_ok=True)
    tmp_path = f'{ledger_path}.tmp'
    if os.path.exists(tmp_path):
        os.remove(tmp_path)

    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    dst = sqlite3.connect(tmp_path)
    try:
        dst.execute('PRAGMA journal_mode=OFF')
        dst.execute('PRAGMA synchronous=OFF')
        dst.execute('PRAGMA temp_store=MEMORY')
        init_ledger(dst)
        with dst:
            dst.executemany(
                'INSERT OR REPLACE INTO ledger_meta (key, value) VALUES (?, ?)',
                [
                    ('target', str(target)),
                    ('hash_version', LEDGER_HASH_VERSION),
                    ('updated_at', now_iso),
                    ('search_count', str(len(search_hashes))),
                    ('bundle_count', str(len(bundle_hashes))),
                ],
            )
            if year_rows:
                dst.executemany(
                    'INSERT OR REPLACE INTO ledger_years (fiscal_year, row_hash) VALUES (?, ?)',
                    year_rows,
                )
            if search_hashes:
                dst.executemany(
                    'INSERT OR REPLACE INTO ledger_search (fiscal_year, node_id, neg_volume, row_hash) VALUES (?, ?, ?, ?)',
                    search_hashes,
                )
            if bundle_hashes:
                dst.executemany(
                    'INSERT OR REPLACE INTO ledger_bundles (fiscal_year, node_id, row_hash) VALUES (?, ?, ?)',
                    bundle_hashes,
                )
            if preserved_layout:
                dst.executemany(
                    'INSERT OR REPLACE INTO ledger_layout (fiscal_year, node_id, x, y) VALUES (?, ?, ?, ?)',
                    preserved_layout,
                )
    finally:
        dst.close()

    os.replace(tmp_path, ledger_path)
    elapsed = time.perf_counter() - t0
    print(
        f'[LEDGER][UPGRADE] Rebuilt v{LEDGER_HASH_VERSION} hash ledger from local SQLite: '
        f'years={len(year_rows)}, search={len(search_hashes):,}, bundles={len(bundle_hashes):,} ({elapsed:.2f}s)'
    )
    return True


def install_ledger_snapshot(src_path: str, dst_path: str) -> str:
    """完了済みの ledger_target.sqlite を本番台帳パスへアトミックに配置する。"""
    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    tmp_path = f'{dst_path}.tmp'
    shutil.copy2(src_path, tmp_path)
    os.replace(tmp_path, dst_path)
    return dst_path


def compute_diff(
    ledger_path: str,
    metas: List[Dict[str, Any]],
    search_rows: List[Dict[str, Any]],
    bundle_rows: List[Dict[str, Any]],
    *,
    redirects: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """既存 Compact D1 ハッシュ台帳と現在出力を比較し、UPSERT / DELETE 差分計画を返す。"""
    if not ledger_path or not os.path.exists(ledger_path):
        raise FileNotFoundError(
            f'[FAIL-FAST] D1 hash ledger not found: {ledger_path}. '
            'Run a full seed (sync:giin + d1:seed:remote:reset) before using --diff.'
        )

    conn = sqlite3.connect(f'file:{ledger_path}?mode=ro', uri=True)
    try:
        init_check = {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for req in ('ledger_years', 'ledger_search', 'ledger_bundles'):
            if req not in init_check:
                raise RuntimeError(
                    f'[FAIL-FAST] Incompatible or corrupted Compact D1 ledger (missing {req}): {ledger_path}'
                )

        hash_version = get_ledger_hash_version(conn)
        old_years: Dict[str, str] = {
            str(r[0]): str(r[1]) for r in conn.execute('SELECT fiscal_year, row_hash FROM ledger_years').fetchall()
        }
        old_search: Dict[Tuple[str, str], Tuple[int, str]] = {
            (str(r[0]), str(r[1])): (int(r[2]), str(r[3]))
            for r in conn.execute('SELECT fiscal_year, node_id, neg_volume, row_hash FROM ledger_search').fetchall()
        }
        old_bundles: Dict[Tuple[str, str], str] = {
            (str(r[0]), str(r[1])): str(r[2])
            for r in conn.execute('SELECT fiscal_year, node_id, row_hash FROM ledger_bundles').fetchall()
        }
    finally:
        conn.close()

    cur_year_hashes: Dict[str, str] = {}
    upsert_metas: List[Tuple[Dict[str, Any], str]] = []
    for m in sorted(metas, key=lambda x: str(x['fiscal_year'])):
        fy = str(m['fiscal_year'])
        h = hash_meta_row(m, version=hash_version)
        cur_year_hashes[fy] = h
        if old_years.get(fy) != h:
            upsert_metas.append((m, h))
    delete_years = sorted(fy for fy in old_years if fy not in cur_year_hashes)

    cur_search_keys: set[Tuple[str, str]] = set()
    delete_search_keys: List[Tuple[str, int, str]] = []  # (fiscal_year, old_neg_volume, node_id)
    upsert_search: List[Tuple[Dict[str, Any], str]] = []

    for r in sorted(search_rows, key=lambda x: (str(x['fiscal_year']), int(x['neg_volume']), str(x['node_id']))):
        nk = (str(r['fiscal_year']), str(r['node_id']))
        cur_search_keys.add(nk)
        new_neg = int(r['neg_volume'])
        h = hash_search_row(r, version=hash_version)
        prev = old_search.get(nk)
        if prev is None:
            upsert_search.append((r, h))
        else:
            old_neg, old_h = prev
            if old_neg != new_neg:
                # entity_search PK is (fiscal_year, neg_volume, node_id): delete old PK before inserting new neg_volume
                delete_search_keys.append((nk[0], old_neg, nk[1]))
                upsert_search.append((r, h))
            elif old_h != h:
                upsert_search.append((r, h))

    redir_map = redirects or {}
    redirect_deleted_nodes = 0
    for nk in sorted(old_search):
        if nk not in cur_search_keys:
            old_neg, _ = old_search[nk]
            delete_search_keys.append((nk[0], old_neg, nk[1]))
            if nk[1] in redir_map:
                redirect_deleted_nodes += 1

    cur_bundle_keys: set[Tuple[str, str]] = set()
    upsert_bundles: List[Tuple[Dict[str, Any], str]] = []
    for b in sorted(bundle_rows, key=lambda x: (str(x['fiscal_year']), str(x['node_id']))):
        bk = (str(b['fiscal_year']), str(b['node_id']))
        cur_bundle_keys.add(bk)
        h = hash_bundle_row(b, version=hash_version)
        if old_bundles.get(bk) != h:
            upsert_bundles.append((b, h))

    delete_bundle_keys: List[Tuple[str, str]] = []
    for bk in sorted(old_bundles):
        if bk not in cur_bundle_keys:
            delete_bundle_keys.append(bk)

    return {
        'hash_version': hash_version,
        'upsert_metas': upsert_metas,
        'delete_years': delete_years,
        'upsert_search': upsert_search,
        'delete_search_keys': delete_search_keys,
        'upsert_bundles': upsert_bundles,
        'delete_bundle_keys': delete_bundle_keys,
        'summary': {
            'upsert_metas': len(upsert_metas),
            'delete_years': len(delete_years),
            'upsert_search': len(upsert_search),
            'delete_search': len(delete_search_keys),
            'redirect_deleted_nodes': redirect_deleted_nodes,
            'upsert_bundles': len(upsert_bundles),
            'delete_bundles': len(delete_bundle_keys),
        },
    }


def apply_batch_delta(ledger_path: str, delta: Dict[str, Any]) -> None:
    """1 バッチ分の台帳差分を単一トランザクションで d1_ledger.sqlite へ反映する。"""
    if not os.path.exists(ledger_path):
        raise FileNotFoundError(f'[FAIL-FAST] Ledger not found for delta apply: {ledger_path}')

    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    conn = sqlite3.connect(ledger_path)
    try:
        init_ledger(conn)
        with conn:
            del_bundles = delta.get('delete_bundles') or []
            if del_bundles:
                conn.executemany(
                    'DELETE FROM ledger_bundles WHERE fiscal_year = ? AND node_id = ?',
                    [(str(fy), str(nid)) for fy, nid in del_bundles],
                )
            del_search = delta.get('delete_search') or []
            if del_search:
                conn.executemany(
                    'DELETE FROM ledger_search WHERE fiscal_year = ? AND node_id = ? AND neg_volume = ?',
                    [(str(fy), str(nid), int(neg_vol)) for fy, neg_vol, nid in del_search],
                )
            up_bundles = delta.get('upsert_bundles') or []
            if up_bundles:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_bundles (fiscal_year, node_id, row_hash) VALUES (?, ?, ?)',
                    [(str(fy), str(nid), str(h)) for fy, nid, h in up_bundles],
                )
            up_search = delta.get('upsert_search') or []
            if up_search:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_search (fiscal_year, node_id, neg_volume, row_hash) VALUES (?, ?, ?, ?)',
                    [(str(fy), str(nid), int(neg_vol), str(h)) for fy, neg_vol, nid, h in up_search],
                )
            del_years = delta.get('delete_years') or []
            if del_years:
                conn.executemany(
                    'DELETE FROM ledger_years WHERE fiscal_year = ?',
                    [(str(fy),) for fy in del_years],
                )
            up_metas = delta.get('upsert_metas') or []
            if up_metas:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_years (fiscal_year, row_hash) VALUES (?, ?)',
                    [(str(fy), str(h)) for fy, h in up_metas],
                )
            conn.execute(
                'INSERT OR REPLACE INTO ledger_meta (key, value) VALUES (?, ?)',
                ('updated_at', now_iso),
            )
    finally:
        conn.close()


def apply_batch_deltas_bulk(ledger_path: str, deltas: Sequence[Dict[str, Any]]) -> None:
    """複数バッチ分の台帳差分を単一接続・単一トランザクションで一括反映する。"""
    if not deltas:
        return
    if not os.path.exists(ledger_path):
        raise FileNotFoundError(f'[FAIL-FAST] Ledger not found for bulk delta apply: {ledger_path}')

    del_bundles: List[Tuple[str, str]] = []
    del_search: List[Tuple[str, str, int]] = []
    up_bundles: List[Tuple[str, str, str]] = []
    up_search: List[Tuple[str, str, int, str]] = []
    del_years: List[Tuple[str,]] = []
    up_metas: List[Tuple[str, str]] = []

    for delta in deltas:
        if not delta:
            continue
        del_bundles.extend((str(fy), str(nid)) for fy, nid in (delta.get('delete_bundles') or []))
        del_search.extend((str(fy), str(nid), int(neg_vol)) for fy, neg_vol, nid in (delta.get('delete_search') or []))
        up_bundles.extend((str(fy), str(nid), str(h)) for fy, nid, h in (delta.get('upsert_bundles') or []))
        up_search.extend((str(fy), str(nid), int(neg_vol), str(h)) for fy, neg_vol, nid, h in (delta.get('upsert_search') or []))
        del_years.extend((str(fy),) for fy in (delta.get('delete_years') or []))
        up_metas.extend((str(fy), str(h)) for fy, h in (delta.get('upsert_metas') or []))

    if not (del_bundles or del_search or up_bundles or up_search or del_years or up_metas):
        return

    del_bundles.sort()
    del_search.sort()
    up_bundles.sort(key=lambda t: (t[0], t[1]))
    up_search.sort(key=lambda t: (t[0], t[1]))
    del_years.sort()
    up_metas.sort(key=lambda t: t[0])

    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    conn = sqlite3.connect(ledger_path, timeout=15)
    try:
        conn.execute('PRAGMA synchronous=OFF')
        conn.execute('PRAGMA temp_store=MEMORY')
        init_ledger(conn)
        with conn:
            if del_bundles:
                conn.executemany(
                    'DELETE FROM ledger_bundles WHERE fiscal_year = ? AND node_id = ?',
                    del_bundles,
                )
            if del_search:
                conn.executemany(
                    'DELETE FROM ledger_search WHERE fiscal_year = ? AND node_id = ? AND neg_volume = ?',
                    del_search,
                )
            if up_bundles:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_bundles (fiscal_year, node_id, row_hash) VALUES (?, ?, ?)',
                    up_bundles,
                )
            if up_search:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_search (fiscal_year, node_id, neg_volume, row_hash) VALUES (?, ?, ?, ?)',
                    up_search,
                )
            if del_years:
                conn.executemany(
                    'DELETE FROM ledger_years WHERE fiscal_year = ?',
                    del_years,
                )
            if up_metas:
                conn.executemany(
                    'INSERT OR REPLACE INTO ledger_years (fiscal_year, row_hash) VALUES (?, ?)',
                    up_metas,
                )
            conn.execute(
                'INSERT OR REPLACE INTO ledger_meta (key, value) VALUES (?, ?)',
                ('updated_at', now_iso),
            )
    finally:
        conn.close()


def apply_diff_plan_to_ledger(ledger_path: str, diff_plan: Dict[str, Any]) -> None:
    """compute_diff() の結果辞書を直接単一接続・単一トランザクションで台帳へ反映する。"""
    delta = {
        'delete_bundles': [(str(fy), str(nid)) for fy, nid in (diff_plan.get('delete_bundle_keys') or [])],
        'delete_search': [(str(fy), int(neg_vol), str(nid)) for fy, neg_vol, nid in (diff_plan.get('delete_search_keys') or [])],
        'upsert_bundles': [(str(b['fiscal_year']), str(b['node_id']), str(h)) for b, h in (diff_plan.get('upsert_bundles') or [])],
        'upsert_search': [(str(r['fiscal_year']), int(r['neg_volume']), str(r['node_id']), str(h)) for r, h in (diff_plan.get('upsert_search') or [])],
        'delete_years': [str(fy) for fy in (diff_plan.get('delete_years') or [])],
        'upsert_metas': [(str(m['fiscal_year']), str(h)) for m, h in (diff_plan.get('upsert_metas') or [])],
    }
    apply_batch_deltas_bulk(ledger_path, [delta])
