#!/usr/bin/env python3
"""
Giin 公開用 SQLite DB (data/political_funds_public.db) から
FundMesh (Cloudflare D1) 用のグラフノード・エッジ SQL バッチを生成する。

- 個人情報保護: 個人の詳細住所はソースDB自体に存在せず、都道府県・職業カテゴリのみ出力。
- 0円団体除外: 対象年度で収入・支出ともに0円の政治団体は完全に除外。
- 事前レイアウト: 政党セクター別の螺旋クラスタ配置 (x, y) と LOD 階層 (1/2/3) を算出。
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import stat
import sys
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    import orjson  # type: ignore[import-not-found]
except ImportError:
    orjson = None

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import keys as fm_keys
import d1_ledger

BASE_DIR = os.path.dirname(_SCRIPT_DIR)
DEFAULT_OUT_DIR = os.path.join(BASE_DIR, 'migrations', 'seed_batches')

# Radial party-centered layout spacing parameters (no hard vertical X-band walls)
CENTER_CONTOUR_BIN_H = 80.0


def resolve_giin_dir(giin_dir: Optional[str] = None) -> str:
    """Giin（データ基盤）参照元ディレクトリを解決する。

    優先順: 引数 giin_dir -> 環境変数 GIIN_DIR -> モノレポ親ディレクトリ (pipeline/ 存在時) -> 兄弟フォルダ ../Giin
    """
    if giin_dir and str(giin_dir).strip():
        return os.path.abspath(os.path.expanduser(str(giin_dir).strip()))
    env_dir = os.environ.get('GIIN_DIR', '').strip()
    if env_dir:
        return os.path.abspath(os.path.expanduser(env_dir))
    parent_dir = os.path.dirname(BASE_DIR)
    if os.path.isdir(os.path.join(parent_dir, 'pipeline')):
        return os.path.abspath(parent_dir)
    return os.path.abspath(os.path.join(parent_dir, 'Giin'))


def resolve_public_db_path(
    giin_dir: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    """Data Platform 公開用 SQLite DB (political_funds_public.db) のパスを解決する。"""
    if db_path and str(db_path).strip():
        return os.path.abspath(os.path.expanduser(str(db_path).strip()))
    base = resolve_giin_dir(giin_dir)
    return os.path.join(base, 'data', 'political_funds_public.db')


DEFAULT_GIIN_DIR = resolve_giin_dir()
DEFAULT_GIIN_PUBLIC_DB = resolve_public_db_path()


def load_party_colors_from_db(conn: sqlite3.Connection) -> Dict[str, str]:
    """公開用 SQLite DB の parties テーブル (party_name / official_name / color_hex) から政党カラーを読み込む（未定義時は即停止）。"""
    cols = {r[1] for r in conn.execute('PRAGMA table_info(parties)').fetchall()}
    if 'color_hex' not in cols:
        raise RuntimeError("[FAIL-FAST] Required column 'color_hex' missing in parties table.")
    full_col = 'official_name' if 'official_name' in cols else ('party_full_name' if 'party_full_name' in cols else None)
    select_fields = ['party_name', 'color_hex']
    if full_col:
        select_fields.append(f'{full_col} AS party_full_name')
    rows = conn.execute(f"SELECT {', '.join(select_fields)} FROM parties").fetchall()
    color_map: Dict[str, str] = {}
    for row in rows:
        if isinstance(row, sqlite3.Row):
            short = (row['party_name'] or '').strip()
            c_hex = (row['color_hex'] or '').strip()
            full = (row['party_full_name'] or '').strip() if full_col else ''
        else:
            short = (row[0] or '').strip()
            c_hex = (row[1] or '').strip()
            full = (row[2] or '').strip() if (full_col and len(row) > 2) else ''
        if short and c_hex:
            color_map[short] = c_hex
            if full:
                color_map[full] = c_hex
    if not color_map:
        raise RuntimeError("[FAIL-FAST] No party color_hex rows found in parties table.")
    return color_map


REQUIRED_GIIN_TABLES: Tuple[str, ...] = (
    'prefectures',
    'parties',
    'organizations',
    'politicians',
    'org_politician_links',
    'org_party_links',
    'reports',
    'income_lines',
    'expense_lines',
    'entities',
    'unique_entity_redirects',
)


def validate_giin_public_db_schema(conn: sqlite3.Connection) -> None:
    """Verify all required tables exist in Giin public SQLite DB (Fail-Fast)."""
    existing = {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    missing = [t for t in REQUIRED_GIIN_TABLES if t not in existing]
    if missing:
        raise RuntimeError(
            f"[FAIL-FAST] Giin public DB is missing required table(s): {', '.join(missing)}"
        )

FY_LABELS = {'R7': '令和7年', 'R6': '令和6年'}

PARTY_FORMAL_NAMES: Dict[str, str] = {
    '自民': '自由民主党',
    '立憲': '立憲民主党',
    '維新': '日本維新の会',
    '国民': '国民民主党',
    '公明': '公明党',
    '参政': '参政党',
    'みらい': 'チームみらい',
    '共産': '日本共産党',
    'いのち': 'いのちの党（旧・れいわ新選組）',
    '社民': '社会民主党',
    '保守': '日本保守党',
    '中道': '中道改革連合',
    '民主改革の会': '民主改革の会',
    '沖縄': '沖縄の風',
}

NON_PARTY_NAMES = frozenset({'', '無所属', 'その他'})


def _is_real_party(party_name: Optional[str]) -> bool:
    """無所属・その他・空文字を除外し、実在政党かどうかを判定する。"""
    return str(party_name or '').strip() not in NON_PARTY_NAMES

SPLIT_PDF_RE = re.compile(r'(?:[（(]\s*[0-9０-９]+\s*[／/]\s*[0-9０-９]+\s*[）)]|〔[^〕]*〕)')

BREAKDOWN_COLS: Tuple[str, ...] = (
    'dues_amount',
    'donation_individual',
    'donation_corp',
    'donation_political_org',
    'donation_anonymous',
    'business_income_total',
    'loan_income_total',
    'grant_income_total',
    'other_income_total',
    'ordinary_expense_total',
    'political_expense_total',
)

_NOISE_PURPOSE_EXACT = frozenset({'', '!!', '〃', '〃〃', '同上', '―', '-', 'ー', '・', '不明', 'その他', 'なし', '無', 'null', 'none'})
_NOISE_PURPOSE_RE = re.compile(r'^[\s\W\d_]+$', re.UNICODE)
_NON_PERSON_NAME_PREFIXES = frozenset({'税理士', '弁護士', '司法書士', '行政書士', '公認会計士', '社会保険労務士', '医師', '株式会社', '有限会社'})


def _clean_expense_purpose(
    raw_purpose: str,
    *,
    payee_names: Sequence[str] = (),
    anonymize_person: bool = False,
) -> str:
    """支出の目的を正規化し、ノイズ記号や（公開版個人宛て時の）個人名を除去する。"""
    s = unicodedata.normalize('NFKC', str(raw_purpose or ''))
    s = re.sub(r'\s+', ' ', s).strip()
    if not s or s.lower() in _NOISE_PURPOSE_EXACT:
        return ''
    if _NOISE_PURPOSE_RE.match(s) or len(s) <= 1:
        return ''

    if anonymize_person and payee_names:
        tokens: List[str] = []
        seen_tok: set[str] = set()
        for nm in payee_names:
            norm_nm = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(nm or ''))).strip()
            if not norm_nm:
                continue
            compact_nm = re.sub(r'\s+', '', norm_nm)
            cands = [norm_nm, compact_nm] + [
                p for p in norm_nm.split(' ') if len(p) >= 2 and p not in _NON_PERSON_NAME_PREFIXES
            ]
            for c in cands:
                if len(c) >= 2 and c not in seen_tok:
                    seen_tok.add(c)
                    tokens.append(c)
        tokens.sort(key=len, reverse=True)
        for tok in tokens:
            esc = re.escape(tok)
            s = re.sub(rf'[(（][^)）]*{esc}[^)）]*[)）]', ' ', s)
            s = re.sub(rf'{esc}(?:\s*(?:様|氏|殿|先生|さん|へ))?', ' ', s)
        s = re.sub(r'[(（]\s*[)）]', ' ', s)
        s = re.sub(r'\s+', ' ', s).strip(' 　・/,-‐―')
        if not s or s.lower() in _NOISE_PURPOSE_EXACT or _NOISE_PURPOSE_RE.match(s) or len(s) <= 1:
            return ''

    if len(s) > 60:
        s = s[:59].rstrip() + '…'
    return s


def normalize_org_name(name: str) -> str:
    """分割PDFサフィックス（例: '（１０／１１）〔支出(6)〕'）を除去して団体名を正規化する。"""
    cleaned = SPLIT_PDF_RE.sub('', name or '')
    return re.sub(r'\s+', ' ', cleaned).strip()


def _stable_angle(key: str) -> float:
    h = int(hashlib.sha256(key.encode('utf-8')).hexdigest()[:8], 16)
    return (h % 36000) / 36000.0 * 2.0 * math.pi


def _log_size(volume: int, lo: float, hi: float, scale: float = 1e9) -> float:
    if volume <= 0:
        return lo
    ratio = min(1.0, math.log10(max(1, volume)) / math.log10(scale))
    return round(lo + (hi - lo) * max(0.0, ratio), 2)


_SAFE_HTTP_URL_RE = re.compile(r'^https?://', re.IGNORECASE)


def _safe_http_url(val: Any) -> str:
    s = str(val or '').strip()
    return s if (s and _SAFE_HTTP_URL_RE.match(s)) else ''


def _sql_str(val: Any) -> str:
    if val is None:
        return "''"
    s = str(val).replace("'", "''")
    return f"'{s}'"


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    try:
        return {str(r[1]) for r in conn.execute(f'PRAGMA table_info({table_name})').fetchall()}
    except sqlite3.OperationalError:
        return set()


def _load_entity_resolution_maps(
    conn: sqlite3.Connection,
) -> Tuple[Dict[str, str], Dict[str, Dict[str, str]]]:
    """Load unique_entity_redirects and metadata from SSoT public DB entities."""
    redirect_map: Dict[str, str] = {}
    entity_meta: Dict[str, Dict[str, str]] = {}

    redir_cols = _table_columns(conn, 'unique_entity_redirects')
    if {'old_unique_entity_id', 'new_unique_entity_id'}.issubset(redir_cols):
        for r in conn.execute('SELECT old_unique_entity_id, new_unique_entity_id FROM unique_entity_redirects').fetchall():
            old_id = (r['old_unique_entity_id'] or '').strip()
            new_id = (r['new_unique_entity_id'] or '').strip()
            if old_id and new_id and old_id != new_id:
                redirect_map[old_id] = new_id

    ent_cols = _table_columns(conn, 'entities')
    if {'unique_entity_id', 'entity_type', 'canonical_name'}.issubset(ent_cols):
        has_pref = 'prefecture' in ent_cols
        has_occ = 'occupation' in ent_cols
        sel = [
            'unique_entity_id',
            'entity_type',
            'canonical_name',
            'prefecture' if has_pref else "'' AS prefecture",
            'occupation' if has_occ else "'' AS occupation",
        ]
        for r in conn.execute(f'SELECT {", ".join(sel)} FROM entities').fetchall():
            uid = (r['unique_entity_id'] or '').strip()
            if not uid:
                continue
            entity_meta[uid] = {
                'entity_type': (r['entity_type'] or '').strip(),
                'canonical_name': (r['canonical_name'] or '').strip(),
                'prefecture': (r['prefecture'] or '').strip(),
                'occupation': (r['occupation'] or '').strip(),
            }

    return redirect_map, entity_meta


def _resolve_eid(raw_eid: Optional[str], alias_map: Dict[str, str]) -> str:
    cur = (raw_eid or '').strip()
    if not cur:
        return ''
    seen = {cur}
    for _ in range(16):
        nxt = alias_map.get(cur)
        if not nxt or nxt in seen:
            break
        seen.add(nxt)
        cur = nxt
    return cur


_COUNTERPARTY_PARTY_RULES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'自由民主|自民党|自臼民主'), '自民'),
    (re.compile(r'立憲民主'), '立憲'),
    (re.compile(r'公明党|公明覚'), '公明'),
    (re.compile(r'日本維新の会|維新の会'), '維新'),
    (re.compile(r'国民民主'), '国民'),
    (re.compile(r'日本共産党|共産党'), '共産'),
    (re.compile(r'れいわ新選組|いのちの党'), 'いのち'),
    (re.compile(r'社会民主|社民党'), '社民'),
    (re.compile(r'参政党'), '参政'),
    (re.compile(r'日本保守党'), '保守'),
    (re.compile(r'チームみらい'), 'みらい'),
)


def infer_party_from_org_label(label: Optional[str]) -> str:
    """Infer short party name from a political organization's display label."""
    s = str(label or '').strip()
    if not s:
        return ''
    for pat, short in _COUNTERPARTY_PARTY_RULES:
        if pat.search(s):
            return short
    return ''


def _classify_counterparty(
    kind_hint: str,
    eid: str,
    emeta: Dict[str, str],
) -> str:
    """Return canonical counterparty bucket: 'individual' | 'political_org' | 'corp'."""
    etype = emeta.get('entity_type', '')
    if kind_hint == '個人' or (eid and (eid.startswith(('P', 'M')) or etype in ('individual', 'politician'))):
        return 'individual'
    if kind_hint == '政治団体' or (eid and (eid.startswith('D') or etype in ('political_org', 'party'))):
        return 'political_org'
    return 'corp'


def load_existing_layout_from_sqlite(
    sqlite_path: str,
    fiscal_year: str,
    *,
    ledger_path: Optional[str] = None,
) -> Dict[str, Tuple[float, float]]:
    """既存ローカル台帳 (ledger_layout) と Miniflare SQLite (entity_search) から (node_id -> (x, y)) を読み込む。"""
    coords: Dict[str, Tuple[float, float]] = {}
    if ledger_path:
        coords.update(d1_ledger.load_layout_coords(ledger_path, fiscal_year))
    if not sqlite_path or not os.path.isfile(sqlite_path):
        return coords
    conn = sqlite3.connect(f'file:{sqlite_path}?mode=ro', uri=True)
    try:
        rows = conn.execute(
            'SELECT node_id, x, y FROM entity_search WHERE fiscal_year = ?',
            (str(fiscal_year),),
        ).fetchall()
        for nid, x, y in rows:
            coords[str(nid)] = (float(x), float(y))
        return coords
    except sqlite3.Error:
        return coords
    finally:
        conn.close()


def apply_radial_layout(
    nodes: Dict[str, Dict[str, Any]],
    edges: Dict[str, Dict[str, Any]],
    org_pol_map: Dict[str, List[Dict[str, Any]]],
    party_uid_by_name: Dict[str, str],
    reuse_layout_coords: Optional[Dict[str, Tuple[float, float]]] = None,
) -> None:
    """各政党（本部）ノードを中心に放射状・ボイドレスに配置し、法人・個人は収支大小で左右へ配置する。"""
    PARTY_LANE_ORDER = ['自民', '維新', '国民', '立憲', '公明', '参政', '共産', 'いのち', '保守', '社民', 'みらい']
    golden = 2.399963229728653
    cached_coords: Dict[str, Tuple[float, float]] = {}
    reuse_active = False
    if reuse_layout_coords and nodes:
        eligible_nids = [
            nid for nid, nd in nodes.items()
            if nd.get('node_type') not in ('other_income', 'other_expense')
        ]
        denom = len(eligible_nids) if eligible_nids else len(nodes)
        hit = sum(1 for nid in (eligible_nids or nodes) if nid in reuse_layout_coords)
        if denom > 0 and hit >= int(denom * 0.9):
            cached_coords = reuse_layout_coords
            reuse_active = True
        else:
            print(
                f'[WARN][REUSE-LAYOUT] hit_rate={hit:,}/{denom:,} (<90%); '
                'falling back to full radial layout recomputation'
            )
    def _is_hq(n: Dict[str, Any]) -> bool:
        return int(n.get('is_party_hq') or 0) == 1

    def _is_submitted_org(n: Dict[str, Any]) -> bool:
        return n['node_type'] in ('party', 'organization') and not _is_hq(n) and int(n.get('has_report') or 0) == 1

    def _is_unsubmitted_polorg(n: Dict[str, Any]) -> bool:
        return n['node_type'] == 'organization' and not _is_hq(n) and int(n.get('has_report') or 0) == 0

    def _is_center_core(n: Dict[str, Any]) -> bool:
        return _is_hq(n) or n['node_type'] == 'politician' or _is_submitted_org(n)

    party_nodes = [n for n in nodes.values() if _is_hq(n)]

    def _party_sort_key(n: Dict[str, Any]) -> Tuple[int, int, int]:
        pname = n['party_name'] or ''
        if pname in PARTY_LANE_ORDER:
            return (0, PARTY_LANE_ORDER.index(pname), -n['total_volume'])
        if not _is_real_party(pname):
            return (2, 0, -n['total_volume'])
        return (1, 0, -n['total_volume'])

    party_nodes.sort(key=_party_sort_key)

    pols_by_party: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for n in nodes.values():
        if n['node_type'] == 'politician':
            pkey = n['party_name'] if _is_real_party(n.get('party_name')) else ''
            pols_by_party[pkey].append(n)

    org_nodes = [n for n in nodes.values() if _is_submitted_org(n)]
    # Unaffiliated orgs donating to a party or party branch anchor near their top-donated party hub
    # (without altering their neutral party_name='' or color='#64748B').
    donated_party_amt: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in edges.values():
        if e.get('edge_type') not in ('income', 'expense'):
            continue
        amt = int(e.get('amount') or 0)
        if amt <= 0:
            continue
        src = nodes.get(e['source_id'])
        tgt = nodes.get(e['target_id'])
        if src is None or tgt is None or src is tgt:
            continue
        if _is_submitted_org(src) and not _is_real_party(src.get('party_name')):
            if (
                tgt['node_type'] == 'party'
                or tgt.get('org_category') in ('政党', '政党の支部')
            ) and _is_real_party(tgt.get('party_name')):
                donated_party_amt[src['node_id']][tgt['party_name']] += amt
    org_donated_party: Dict[str, str] = {}
    for oid, pmap in donated_party_amt.items():
        org_donated_party[oid] = max(
            pmap.items(),
            key=lambda kv: (
                kv[1],
                -(PARTY_LANE_ORDER.index(kv[0]) if kv[0] in PARTY_LANE_ORDER else 999),
                kv[0],
            ),
        )[0]

    ext_party_polorgs = [
        n for n in nodes.values()
        if _is_unsubmitted_polorg(n)
        and _is_real_party(n.get('party_name'))
    ]
    orgs_by_party_count: Dict[str, int] = defaultdict(int)
    for on in org_nodes:
        okey = (on['party_name'] if _is_real_party(on.get('party_name')) else '') or org_donated_party.get(on['node_id'], '')
        orgs_by_party_count[okey] += 1
    for en in ext_party_polorgs:
        orgs_by_party_count[en['party_name']] += 1

    # Party hubs + fallback unaffiliated group ('') stacked vertically along X = 0
    hub_specs: List[Tuple[str, Optional[Dict[str, Any]]]] = [
        (pn['party_name'] or '', pn) for pn in party_nodes
    ]
    if pols_by_party.get('') or any(
        ((on['party_name'] if _is_real_party(on.get('party_name')) else '') or org_donated_party.get(on['node_id'], '')) == ''
        for on in org_nodes
    ):
        hub_specs.append(('', None))

    disc_radii: List[float] = []
    for pname, _pn in hub_specs:
        cnt = len(pols_by_party.get(pname, [])) + orgs_by_party_count.get(pname, 0)
        raw_r = max(180.0, 42.0 * math.sqrt(cnt + 1) + 60.0)
        disc_radii.append(math.ceil(raw_r / 200.0) * 200.0)

    party_gap = 180.0
    unaffiliated_extra_gap = 400.0
    gap_list: List[float] = []
    for i in range(max(0, len(hub_specs) - 1)):
        nxt_pname = hub_specs[i + 1][0]
        gap_list.append(party_gap + (unaffiliated_extra_gap if nxt_pname == '' else 0.0))
    total_h = sum(2.0 * r for r in disc_radii) + sum(gap_list)
    cur_top = total_h / 2.0
    party_hubs: Dict[str, Tuple[float, float]] = {}  # party_name -> (hub_y, disc_r)
    center_y_bounds: Dict[str, Tuple[float, float]] = {}
    for idx_h, ((pname, pn), dr) in enumerate(zip(hub_specs, disc_radii)):
        cy = cur_top - dr
        gap_after = gap_list[idx_h] if idx_h < len(gap_list) else 0.0
        cur_top -= 2.0 * dr + gap_after
        if pn is not None:
            if reuse_active and pn['node_id'] in cached_coords:
                cx_cached, cy_cached = cached_coords[pn['node_id']]
                pn['x'] = round(cx_cached, 2)
                pn['y'] = round(cy_cached, 2)
                cy = cy_cached
            else:
                pn['x'] = 0.0
                pn['y'] = round(cy, 2)
            pn['size'] = _log_size(pn['total_volume'], 30.8, 57.2, 3e9)
            center_y_bounds[pn['node_id']] = (cy - dr, cy + dr)
        party_hubs[pname] = (cy, dr)

    def _clamp_center_y(node_id: str, cy: float, r: float) -> float:
        bounds = center_y_bounds.get(node_id)
        if bounds is None:
            return cy
        lo = bounds[0] + r
        hi = bounds[1] - r
        if lo <= hi:
            return max(lo, min(hi, cy))
        return (bounds[0] + bounds[1]) * 0.5

    # 1. Place politicians radially around their party headquarters node (X=0, Y=cy)
    party_pol_inner_r: Dict[str, float] = {}
    for pname, plist in pols_by_party.items():
        plist.sort(key=lambda n: -n['total_volume'])
        cy, dr_p = party_hubs.get(pname, (0.0, 180.0))
        party_r = float(nodes[party_uid_by_name[pname]]['size']) if pname in party_uid_by_name and party_uid_by_name[pname] in nodes else 32.0
        max_r = party_r + 30.0
        for idx, pn in enumerate(plist):
            ang = idx * golden
            r_pol = party_r + 30.0 + 20.0 * math.sqrt(idx + 1)
            max_r = max(max_r, r_pol)
            pn['size'] = _log_size(pn['total_volume'], 14.3, 29.7, 5e8)
            center_y_bounds[pn['node_id']] = (cy - dr_p, cy + dr_p)
            pn['x'] = round(math.cos(ang) * r_pol, 2)
            pn['y'] = round(_clamp_center_y(pn['node_id'], cy + math.sin(ang) * r_pol, float(pn['size'])), 2)
        party_pol_inner_r[pname] = max_r

    # 2. Place political organizations radially around linked same-party politician or party headquarters
    orgs_by_anchor: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for on in org_nodes:
        org_pname = on['party_name'] if _is_real_party(on.get('party_name')) else ''
        pols = org_pol_map.get(on['node_id'], [])
        pol_anchor = ''
        if pols:
            cand_uid = str(pols[0]['unique_entity_id'])
            cand_node = nodes.get(cand_uid)
            cand_pname = (cand_node.get('party_name') if cand_node and _is_real_party(cand_node.get('party_name')) else '')
            if (not org_pname) or (cand_pname == org_pname):
                pol_anchor = cand_uid
        if pol_anchor:
            anchor_id = pol_anchor
        else:
            eff_pname = org_pname or org_donated_party.get(on['node_id'], '')
            anchor_id = (party_uid_by_name.get(eff_pname) or f'__hub__:{eff_pname}') if eff_pname else '__hub__:'
        orgs_by_anchor[anchor_id].append(on)

    for anchor_id, olist in orgs_by_anchor.items():
        is_pol_anchor = False
        hub_pname = ''
        if anchor_id in nodes:
            ax = float(nodes[anchor_id]['x'])
            ay = float(nodes[anchor_id]['y'])
            if nodes[anchor_id]['node_type'] == 'politician':
                is_pol_anchor = True
                a_pname = nodes[anchor_id].get('party_name') or ''
                hub_pname = a_pname if _is_real_party(a_pname) else ''
            else:
                hub_pname = nodes[anchor_id].get('party_name') or ''
        elif anchor_id.startswith('__hub__:'):
            hub_pname = anchor_id[len('__hub__:'):]
            ax = 0.0
            ay = party_hubs.get(hub_pname, (0.0, 180.0))[0]
        else:
            ax = 0.0
            ay = 0.0

        hub_y_b, hub_dr_b = party_hubs.get(hub_pname, (ay, 180.0))
        olist.sort(key=lambda n: -n['total_volume'])
        base_r = 24.0 if is_pol_anchor else party_pol_inner_r.get(hub_pname, 56.0)
        step_r = 16.0 if is_pol_anchor else 30.0
        for idx, on in enumerate(olist):
            r = base_r + step_r * math.sqrt(idx + 1)
            ang = _stable_angle(on['node_id']) + idx * golden
            on['size'] = _log_size(on['total_volume'], 11.0, 35.2, 5e8)
            center_y_bounds[on['node_id']] = (hub_y_b - hub_dr_b, hub_y_b + hub_dr_b)
            on['x'] = round(ax + math.cos(ang) * r, 2)
            on['y'] = round(_clamp_center_y(on['node_id'], ay + math.sin(ang) * r, float(on['size'])), 2)

    # 3. Collect neighbor organization coordinates & edge counts for external nodes
    neighbor_orgs: Dict[str, List[Tuple[float, float, int]]] = defaultdict(list)
    income_edge_count: Dict[str, int] = defaultdict(int)
    expense_edge_count: Dict[str, int] = defaultdict(int)
    for e in edges.values():
        if e['edge_type'] == 'income':
            income_edge_count[e['source_id']] += 1
            tgt = nodes.get(e['target_id'])
            if tgt is not None and tgt['node_type'] in ('organization', 'party'):
                neighbor_orgs[e['source_id']].append((float(tgt['x']), float(tgt['y']), int(e['amount'])))
        elif e['edge_type'] == 'expense':
            expense_edge_count[e['target_id']] += 1
            src = nodes.get(e['source_id'])
            if src is not None and src['node_type'] in ('organization', 'party'):
                neighbor_orgs[e['target_id']].append((float(src['x']), float(src['y']), int(e['amount'])))

    # 4. Partition nodes strictly into Center (political parties/politicians/orgs), Left, and Right
    center_nodes: List[Dict[str, Any]] = [
        n for n in nodes.values() if _is_center_core(n)
    ]
    left_nodes: List[Dict[str, Any]] = []
    right_nodes: List[Dict[str, Any]] = []
    deferred_external_lr: List[Tuple[str, Dict[str, Any], float, float]] = []

    fallback_center_y = party_hubs.get('', (0.0, 160.0))[0]
    ext_party_polorgs_by_party: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for nid, n in nodes.items():
        if _is_center_core(n):
            continue
        anchors = neighbor_orgs.get(nid, [])
        if anchors:
            w_tot = sum(max(1, a[2]) for a in anchors)
            cx_a = sum(a[0] * max(1, a[2]) for a in anchors) / w_tot
            cy_a = sum(a[1] * max(1, a[2]) for a in anchors) / w_tot
        else:
            cx_a = 0.0
            cy_a = fallback_center_y

        ang = _stable_angle(nid)
        is_political_org = _is_unsubmitted_polorg(n)

        if n['node_type'] == 'other_income':
            n['size'] = _log_size(n['total_volume'], 6.2, 15.4, 3e8)
            deferred_external_lr.append(('left', n, cy_a + math.sin(ang) * 18.0, ang))
        elif n['node_type'] == 'other_expense':
            n['size'] = _log_size(n['total_volume'], 6.2, 15.4, 3e8)
            deferred_external_lr.append(('right', n, cy_a + math.sin(ang) * 18.0, ang))
        elif is_political_org:
            # External political organizations stay in Center; real-party orgs belong in their party's disc
            n['size'] = _log_size(n['total_volume'], 7.0, 20.9, 2e8)
            ext_pname = n['party_name'] if _is_real_party(n.get('party_name')) else ''
            if ext_pname and ext_pname in party_hubs:
                ext_party_polorgs_by_party[ext_pname].append(n)
            else:
                bias_x = -24.0 if int(n.get('total_out') or 0) >= int(n.get('total_in') or 0) else 24.0
                n['x'] = round(cx_a + bias_x + math.cos(ang) * 42.0, 2)
                n['y'] = round(cy_a + math.sin(ang) * 42.0, 2)
                center_nodes.append(n)
        else:
            # Corporations & individuals strictly belong to Left (out >= in) or Right (in > out)
            if n['node_type'] == 'corp':
                n['size'] = _log_size(n['total_volume'], 7.0, 20.9, 2e8)
            else:
                n['size'] = _log_size(n['total_volume'], 4.4, 12.1, 1e7)

            tot_out = int(n.get('total_out') or 0)
            tot_in = int(n.get('total_in') or 0)
            side = 'left' if tot_out >= tot_in else 'right'
            deferred_external_lr.append((side, n, cy_a + math.sin(ang) * 45.0, ang))

    for ext_pname, elist in ext_party_polorgs_by_party.items():
        hub_y, disc_r = party_hubs[ext_pname]
        base_r = max(party_pol_inner_r.get(ext_pname, 56.0), disc_r * 0.35)
        max_ext_r = max(base_r + 32.0, disc_r * 0.9)
        elist.sort(key=lambda nd: (-int(nd.get('total_volume') or 0), str(nd['node_id'])))
        for idx, en in enumerate(elist):
            r = min(max_ext_r, base_r + 26.0 * math.sqrt(idx + 1))
            e_ang = _stable_angle(en['node_id']) + idx * golden
            center_y_bounds[en['node_id']] = (hub_y - disc_r, hub_y + disc_r)
            en['x'] = round(math.cos(e_ang) * r, 2)
            en['y'] = round(_clamp_center_y(en['node_id'], hub_y + math.sin(e_ang) * r, float(en['size'])), 2)
            center_nodes.append(en)

    # Shared spatial-hash packing state across Center, Left, and Right so no region ever overlaps
    cell_size = 76.0  # >= max non-party min_d (36 + 36 + 3.5 = 75.5)
    pad = 3.5
    t3_cell = 36.0
    floor = math.floor
    cos = math.cos
    sin = math.sin
    sqrt = math.sqrt

    grid: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = defaultdict(list)
    large_nodes: List[Tuple[float, float, float]] = []  # r > 36 (party hubs)
    t3_cell_count: Dict[Tuple[int, int], int] = defaultdict(int)

    def _pack_tier12_and_collect_t3(
        col_nodes: List[Dict[str, Any]],
        x_constraint_fn: Optional[Callable[[float, float, float], float]] = None,
    ) -> List[Dict[str, Any]]:
        t12_nodes = [nd for nd in col_nodes if int(nd.get('lod_tier') or 3) in (1, 2)]
        t3_nodes = [nd for nd in col_nodes if int(nd.get('lod_tier') or 3) not in (1, 2)]
        t12_nodes.sort(
            key=lambda nd: (
                0 if _is_hq(nd) else 1,
                -int(nd.get('total_volume') or 0),
                -(income_edge_count.get(nd['node_id'], 0) + expense_edge_count.get(nd['node_id'], 0)),
                str(nd['node_id']),
            )
        )
        t3_nodes.sort(
            key=lambda nd: (
                -int(nd.get('total_volume') or 0),
                -(income_edge_count.get(nd['node_id'], 0) + expense_edge_count.get(nd['node_id'], 0)),
                str(nd['node_id']),
            )
        )

        if reuse_active:
            cached_t12 = [nd for nd in t12_nodes if nd['node_id'] in cached_coords]
            fresh_t12 = [nd for nd in t12_nodes if nd['node_id'] not in cached_coords]
            for nd in cached_t12:
                r = max(2.0, float(nd['size']))
                cx, cy = cached_coords[nd['node_id']]
                cx = round(cx, 2)
                cy = round(cy, 2)
                if _is_hq(nd) or r > 36.0:
                    large_nodes.append((cx, cy, r))
                else:
                    grid[(int(floor(cx / cell_size)), int(floor(cy / cell_size)))].append((cx, cy, r))
                t3_cell_count[(int(floor(cx / t3_cell)), int(floor(cy / t3_cell)))] += 2
                nd['x'] = cx
                nd['y'] = cy
            t12_nodes = fresh_t12

        for nd in t12_nodes:
            r = max(2.0, float(nd['size']))
            if _is_hq(nd):
                cx = float(nd['x'])
                cy = float(nd['y'])
                large_nodes.append((cx, cy, r))
                t3_cell_count[(int(floor(cx / t3_cell)), int(floor(cy / t3_cell)))] += 2
                nd['x'] = round(cx, 2)
                nd['y'] = round(cy, 2)
                continue

            x0 = float(nd['x'])
            y0 = _clamp_center_y(nd['node_id'], float(nd['y']), r)
            if x_constraint_fn is not None:
                x0 = x_constraint_fn(x0, y0, r)

            step = max(r * 1.4, 22.0)
            max_probes = 1600
            best_x, best_y = x0, y0
            best_ov = 10 ** 9
            base_ang = _stable_angle(nd['node_id'])

            for k in range(max_probes + 1):
                if k == 0:
                    cx, cy = x0, y0
                else:
                    rad = step * sqrt(k) if k <= 500 else step * sqrt(500) + (k - 500) * 4.0
                    ang = base_ang + k * golden
                    cx = x0 + cos(ang) * rad
                    cy = _clamp_center_y(nd['node_id'], y0 + sin(ang) * rad, r)
                    if x_constraint_fn is not None:
                        cx = x_constraint_fn(cx, cy, r)

                ov = 0
                for px, py, pr in large_nodes:
                    dx = cx - px
                    dy = cy - py
                    min_d = r + pr + pad
                    if dx * dx + dy * dy < min_d * min_d:
                        ov += 1
                        if ov >= best_ov:
                            break

                if ov < best_ov:
                    gx = int(floor(cx / cell_size))
                    gy = int(floor(cy / cell_size))
                    for dgx in (-1, 0, 1):
                        for dgy in (-1, 0, 1):
                            bucket = grid.get((gx + dgx, gy + dgy))
                            if not bucket:
                                continue
                            for px, py, pr in bucket:
                                dx = cx - px
                                dy = cy - py
                                min_d = r + pr + pad
                                if dx * dx + dy * dy < min_d * min_d:
                                    ov += 1
                                    if ov >= best_ov:
                                        break
                            if ov >= best_ov:
                                break
                        if ov >= best_ov:
                            break

                if ov < best_ov:
                    best_ov = ov
                    best_x, best_y = cx, cy
                    if ov == 0:
                        break

            if r > 36.0:
                large_nodes.append((best_x, best_y, r))
            else:
                grid[(int(floor(best_x / cell_size)), int(floor(best_y / cell_size)))].append((best_x, best_y, r))
            t3_cell_count[(int(floor(best_x / t3_cell)), int(floor(best_y / t3_cell)))] += 2
            nd['x'] = round(best_x, 2)
            nd['y'] = round(best_y, 2)

        return t3_nodes

    def _pack_tier3(
        t3_nodes: List[Dict[str, Any]],
        x_constraint_fn: Optional[Callable[[float, float, float], float]] = None,
        side_dir: float = 0.0,
    ) -> None:
        bucket_counts: Dict[Tuple[int, int], int] = defaultdict(int)
        t3_local_cell = 28.0
        for nd in t3_nodes:
            if reuse_active and nd['node_id'] in cached_coords:
                cx, cy = cached_coords[nd['node_id']]
                cx = round(cx, 2)
                cy = round(cy, 2)
                t3_cell_count[(int(floor(cx / t3_local_cell)), int(floor(cy / t3_local_cell)))] += 1
                nd['x'] = cx
                nd['y'] = cy
                continue
            r = max(2.0, float(nd['size']))
            x0 = float(nd['x'])
            y0 = float(nd['y'])
            base_ang = _stable_angle(nd['node_id'])

            bkey = (int(floor(y0 / 260.0)), int(floor(x0 / 260.0)))
            b_idx = bucket_counts[bkey]
            bucket_counts[bkey] = b_idx + 1
            if b_idx > 0:
                spread_r = 24.0 * sqrt(b_idx)
                spread_ang = base_ang + b_idx * golden
                if side_dir < 0.0:
                    x0 -= abs(cos(spread_ang)) * spread_r * 1.15
                    y0 += sin(spread_ang) * spread_r * 0.85
                elif side_dir > 0.0:
                    x0 += abs(cos(spread_ang)) * spread_r * 1.15
                    y0 += sin(spread_ang) * spread_r * 0.85
                else:
                    x0 += cos(spread_ang) * spread_r
                    y0 += sin(spread_ang) * spread_r

            if x_constraint_fn is not None:
                x0 = x_constraint_fn(x0, y0, r)
            y0 = _clamp_center_y(nd['node_id'], y0, r)

            best_x, best_y = x0, y0
            best_cnt = 10 ** 9

            for k in range(33):
                if k == 0:
                    cx, cy = x0, y0
                else:
                    rad = 32.0 * sqrt(k)
                    ang = base_ang + k * golden
                    cx = x0 + cos(ang) * rad
                    cy = _clamp_center_y(nd['node_id'], y0 + sin(ang) * rad, r)
                    if x_constraint_fn is not None:
                        cx = x_constraint_fn(cx, cy, r)
                cnt = t3_cell_count.get((int(floor(cx / t3_local_cell)), int(floor(cy / t3_local_cell))), 0)
                if cnt < best_cnt:
                    best_cnt = cnt
                    best_x, best_y = cx, cy
                    if cnt == 0:
                        break

            t3_cell_count[(int(floor(best_x / t3_local_cell)), int(floor(best_y / t3_local_cell)))] += 1
            nd['x'] = round(best_x, 2)
            nd['y'] = round(best_y, 2)

    # Pass 1: Pack Center Tier 1-2 first to establish the organic contour of each party disc
    center_t3 = _pack_tier12_and_collect_t3(center_nodes)

    bin_min_x: Dict[int, float] = {}
    bin_max_x: Dict[int, float] = {}
    for nd in center_nodes:
        if int(nd.get('lod_tier') or 3) not in (1, 2):
            continue
        nx = float(nd['x'])
        ny = float(nd['y'])
        nr = max(2.0, float(nd['size']))
        b_lo = int(floor((ny - nr) / CENTER_CONTOUR_BIN_H))
        b_hi = int(floor((ny + nr) / CENTER_CONTOUR_BIN_H))
        for b in range(b_lo, b_hi + 1):
            prev_min = bin_min_x.get(b)
            bin_min_x[b] = (nx - nr) if prev_min is None else min(prev_min, nx - nr)
            prev_max = bin_max_x.get(b)
            bin_max_x[b] = (nx + nr) if prev_max is None else max(prev_max, nx + nr)

    def _center_contour_bounds(y: float) -> Tuple[float, float]:
        b0 = int(floor(y / CENTER_CONTOUR_BIN_H))
        mins: List[float] = []
        maxs: List[float] = []
        for b in (b0 - 1, b0, b0 + 1):
            if b in bin_min_x:
                mins.append(bin_min_x[b])
            if b in bin_max_x:
                maxs.append(bin_max_x[b])
        c_min = min(mins) if mins else 0.0
        c_max = max(maxs) if maxs else 0.0
        return (min(0.0, c_min), max(0.0, c_max))

    def _left_bound(cx: float, cy: float, r: float) -> float:
        limit = _center_contour_bounds(cy)[0] - r - pad - 6.0
        if cx > limit:
            # Smoothly push/reflect outward to the left so nodes never pile onto a vertical seam
            return limit - (cx - limit) * 0.5
        return cx

    def _right_bound(cx: float, cy: float, r: float) -> float:
        limit = _center_contour_bounds(cy)[1] + r + pad + 6.0
        if cx < limit:
            # Smoothly push/reflect outward to the right so nodes never pile onto a vertical seam
            return limit + (limit - cx) * 0.5
        return cx

    # Seed Left and Right initial coordinates outside Center contour by absolute income/expense across ALL tiers
    for side, n, cy, ang in deferred_external_lr:
        r = max(2.0, float(n['size']))
        c_min_x, c_max_x = _center_contour_bounds(cy)
        nid = n['node_id']

        if side == 'left':
            if n['node_type'] == 'other_income':
                x0 = c_min_x - r - 14.0 - abs(cos(ang)) * 40.0
            else:
                out_amt = max(1_000, int(n.get('total_out') or n.get('total_volume') or 0))
                amt_ratio = (min(9.0, max(3.0, math.log10(out_amt))) - 3.0) / 6.0
                deg = max(1, income_edge_count.get(nid, 1))
                deg_ratio = min(1.0, math.log10(deg) / 2.0)
                single_shift = 420.0 if deg == 1 else 0.0
                x0 = (
                    c_min_x
                    - r
                    - 18.0
                    - single_shift
                    - (1.0 - amt_ratio) * 2400.0
                    - (1.0 - deg_ratio) * 360.0
                    - abs(cos(ang)) * 60.0
                )
            n['x'] = round(x0, 2)
            n['y'] = round(cy, 2)
            left_nodes.append(n)
        else:
            if n['node_type'] == 'other_expense':
                x0 = c_max_x + r + 14.0 + abs(cos(ang)) * 40.0
            else:
                in_amt = max(1_000, int(n.get('total_in') or n.get('total_volume') or 0))
                amt_ratio = (min(9.0, max(3.0, math.log10(in_amt))) - 3.0) / 6.0
                deg = max(1, expense_edge_count.get(nid, 1))
                deg_ratio = min(1.0, math.log10(deg) / 2.0)
                x0 = (
                    c_max_x
                    + r
                    + 18.0
                    + (1.0 - amt_ratio) * 2400.0
                    + (1.0 - deg_ratio) * 360.0
                    + abs(cos(ang)) * 60.0
                )
            n['x'] = round(x0, 2)
            n['y'] = round(cy, 2)
            right_nodes.append(n)

    # Pass 2: Pack Left & Right Tier 1-2 nodes hugging Center contour with NO outer X walls
    left_t3 = _pack_tier12_and_collect_t3(left_nodes, x_constraint_fn=_left_bound)
    right_t3 = _pack_tier12_and_collect_t3(right_nodes, x_constraint_fn=_right_bound)

    # Pass 3: Pack Tier 3 nodes (bucketed radial fan + cell-density dispersion) without outer X walls
    _pack_tier3(center_t3, side_dir=0.0)
    _pack_tier3(left_t3, x_constraint_fn=_left_bound, side_dir=-1.0)
    _pack_tier3(right_t3, x_constraint_fn=_right_bound, side_dir=1.0)


apply_five_band_layout = apply_radial_layout


def build_graph_for_year(
    conn: sqlite3.Connection,
    fy: str,
    anonymize_individuals: bool = True,
    palette_colors: Optional[Dict[str, str]] = None,
    reuse_layout_coords: Optional[Dict[str, Tuple[float, float]]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    conn.row_factory = sqlite3.Row
    validate_giin_public_db_schema(conn)

    # Load formal party names, colors, and dedicated party unique_entity_id from parties table
    formal_party_map = dict(PARTY_FORMAL_NAMES)
    party_color_map: Dict[str, str] = (
        dict(palette_colors) if palette_colors is not None else load_party_colors_from_db(conn)
    )
    if not party_color_map:
        raise RuntimeError("[FAIL-FAST] Empty party_color_map in build_graph_for_year().")
    cols = {r[1] for r in conn.execute('PRAGMA table_info(parties)').fetchall()}
    has_color = 'color_hex' in cols
    full_col = 'official_name' if 'official_name' in cols else ('party_full_name' if 'party_full_name' in cols else None)
    select_fields = ['unique_entity_id', 'party_name']
    if full_col:
        select_fields.append(f'{full_col} AS party_full_name')
    if has_color:
        select_fields.append('color_hex')
    select_cols = ', '.join(select_fields)

    redirect_map, entity_meta = _load_entity_resolution_maps(conn)
    party_uid_by_name: Dict[str, str] = {}
    for pr in conn.execute(f'SELECT {select_cols} FROM parties').fetchall():
        p_uid = _resolve_eid(pr['unique_entity_id'], redirect_map)
        short = (pr['party_name'] or '').strip()
        full = (pr['party_full_name'] or '').strip() if full_col else ''
        if short and p_uid:
            if not fm_keys.is_valid_entity_id(p_uid):
                raise ValueError(f"[FAIL-FAST] Invalid parties.unique_entity_id for {short!r}: {p_uid!r}")
            party_uid_by_name[short] = p_uid
        if short and full:
            formal_party_map[short] = full
        if has_color:
            c_hex = (pr['color_hex'] or '').strip()
            if short and c_hex:
                party_color_map[short] = c_hex
                if full:
                    party_color_map[full] = c_hex

    def get_party_formal(short_name: str) -> str:
        s = (short_name or '').strip()
        return formal_party_map.get(s, s or '無所属')

    def get_party_color(short_name: str) -> str:
        return party_color_map.get((short_name or '').strip(), '#64748B')

    def get_party_uid(short_name: str) -> str:
        s = (short_name or '').strip() or '無所属'
        uid = party_uid_by_name.get(s) or party_uid_by_name.get('無所属')
        if not uid:
            raise ValueError(f"[FAIL-FAST] Party {s!r} not registered in parties table")
        return uid

    # 1. Reports & orgs for this fiscal year (keyed by org unique_entity_id)
    rep_cols = _table_columns(conn, 'reports')
    avail_bd_cols = [c for c in BREAKDOWN_COLS if c in rep_cols]
    bd_select_sql = (', ' + ', '.join(f'r.{c}' for c in avail_bd_cols)) if avail_bd_cols else ''
    has_vs_col = 'verified_status' in rep_cols
    has_sen_col = 'source_error_note' in rep_cols
    vs_sql = ", COALESCE(r.verified_status, '') AS verified_status" if has_vs_col else ", '' AS verified_status"
    sen_sql = ", COALESCE(r.source_error_note, '') AS source_error_note" if has_sen_col else ", '' AS source_error_note"
    org_cols = _table_columns(conn, 'organizations')
    org_attr_sql = (
        f", COALESCE(o.law_clause, '') AS law_clause" if 'law_clause' in org_cols else ", '' AS law_clause"
    ) + (
        f", COALESCE(o.is_fund_management_org, 0) AS is_fund_management_org"
        if 'is_fund_management_org' in org_cols
        else ", 0 AS is_fund_management_org"
    ) + (
        f", COALESCE(o.is_diet_member_related_org, 0) AS is_diet_member_related_org"
        if 'is_diet_member_related_org' in org_cols
        else ", 0 AS is_diet_member_related_org"
    )
    reports = conn.execute(
        f'''SELECT r.report_uid, r.org_unique_entity_id, r.fiscal_year,
                  COALESCE(r.income_current_year, 0) AS inc_curr,
                  COALESCE(r.total_expense, 0) AS exp_tot,
                  COALESCE(NULLIF(r.org_source_pdf_name, ''), NULLIF(o.org_source_pdf_name, ''), r.source_pdf_name, o.source_pdf_name, '') AS src_pdf,
                  COALESCE(r.pdf_url, '') AS src_pdf_url,
                  o.org_name, COALESCE(o.org_category, '') AS org_category{org_attr_sql},
                  COALESCE(pf.pref_name, '') AS pref_name{vs_sql}{sen_sql}{bd_select_sql}
           FROM reports r
           JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
           LEFT JOIN prefectures pf ON pf.pref_code = o.pref_code
           WHERE r.fiscal_year = ?''',
        (fy,),
    ).fetchall()

    # Sum itemized income & expense per org unique_entity_id
    inc_cols = _table_columns(conn, 'income_lines')
    inc_cat_expr = "COALESCE(NULLIF(i.category, ''), i.donor_type)" if 'category' in inc_cols else 'i.donor_type'
    inc_rows = conn.execute(
        f'''SELECT r.org_unique_entity_id, i.donor_unique_entity_id, i.donor_type,
                   {inc_cat_expr} AS inc_cat, i.payer_name,
                   i.is_other_aggregate,
                   COALESCE(NULLIF(i.payer_prefecture, ''), '不明') AS pref,
                   COALESCE(NULLIF(i.occupation_category, ''), '不明') AS occ,
                   COALESCE(NULLIF(i.payer_occupation, ''), NULLIF(i.occupation_category, ''), '職業未記載') AS occ_raw,
                   COALESCE(NULLIF(i.org_source_pdf_name, ''), NULLIF(r.org_source_pdf_name, ''), i.source_pdf_name, r.source_pdf_name, '') AS src_pdf,
                   COALESCE(r.pdf_url, '') AS src_pdf_url,
                   SUM(i.amount) AS amt, COUNT(*) AS cnt, MAX(r.report_uid) AS report_uid
            FROM income_lines i
            JOIN reports r ON r.report_uid = i.report_uid
            WHERE r.fiscal_year = ? AND i.amount > 0
            GROUP BY r.org_unique_entity_id, i.donor_unique_entity_id, i.donor_type, inc_cat, i.is_other_aggregate''',
        (fy,),
    ).fetchall()

    exp_rows = conn.execute(
        '''SELECT r.org_unique_entity_id, e.recipient_type, e.recipient_org_unique_entity_id,
                  e.payee_unique_entity_id, e.payee_name, e.is_other_aggregate,
                  COALESCE(NULLIF(e.payee_prefecture, ''), '不明') AS pref,
                  COALESCE(NULLIF(e.expense_group, ''), '') AS exp_group,
                  COALESCE(NULLIF(e.category, ''), '') AS cat,
                  COALESCE(NULLIF(e.org_source_pdf_name, ''), NULLIF(r.org_source_pdf_name, ''), e.source_pdf_name, r.source_pdf_name, '') AS src_pdf,
                  COALESCE(r.pdf_url, '') AS src_pdf_url,
                  SUM(e.amount) AS amt, COUNT(*) AS cnt, MAX(r.report_uid) AS report_uid
           FROM expense_lines e
           JOIN reports r ON r.report_uid = e.report_uid
           WHERE r.fiscal_year = ? AND e.amount > 0
           GROUP BY r.org_unique_entity_id, e.recipient_type, e.recipient_org_unique_entity_id,
                    e.payee_unique_entity_id, e.is_other_aggregate,
                    COALESCE(NULLIF(e.expense_group, ''), ''), COALESCE(NULLIF(e.category, ''), '')''',
        (fy,),
    ).fetchall()

    exp_cols = _table_columns(conn, 'expense_lines')
    has_exp_purpose = 'purpose' in exp_cols
    exp_purposes_by_key: Dict[Tuple[str, str, str, str, str, str], List[Tuple[str, str]]] = defaultdict(list)
    if has_exp_purpose:
        for pr in conn.execute(
            '''SELECT r.org_unique_entity_id, e.recipient_type, e.recipient_org_unique_entity_id,
                      e.payee_unique_entity_id, COALESCE(e.payee_name, '') AS payee_name,
                      COALESCE(NULLIF(e.expense_group, ''), '') AS exp_group,
                      COALESCE(NULLIF(e.category, ''), '') AS cat,
                      COALESCE(e.purpose, '') AS purpose
               FROM expense_lines e
               JOIN reports r ON r.report_uid = e.report_uid
               WHERE r.fiscal_year = ? AND e.amount > 0 AND e.is_other_aggregate = 0
                 AND COALESCE(e.purpose, '') != ''
               ORDER BY e.amount DESC, e.rowid ASC''',
            (fy,),
        ).fetchall():
            pkey = (
                _resolve_eid(pr['org_unique_entity_id'], redirect_map),
                str(pr['recipient_type'] or ''),
                _resolve_eid(pr['recipient_org_unique_entity_id'], redirect_map),
                _resolve_eid(pr['payee_unique_entity_id'], redirect_map),
                str(pr['exp_group'] or ''),
                str(pr['cat'] or ''),
            )
            plist = exp_purposes_by_key[pkey]
            if len(plist) < 8:
                plist.append((str(pr['purpose'] or ''), str(pr['payee_name'] or '')))

    inc_by_org: Dict[str, List[sqlite3.Row]] = defaultdict(list)
    inc_sum_by_org: Dict[str, int] = defaultdict(int)
    for r in inc_rows:
        org_uid = _resolve_eid(r['org_unique_entity_id'], redirect_map)
        inc_by_org[org_uid].append(r)
        if not int(r['is_other_aggregate'] or 0):
            inc_sum_by_org[org_uid] += int(r['amt'])

    exp_by_org: Dict[str, List[sqlite3.Row]] = defaultdict(list)
    exp_sum_by_org: Dict[str, int] = defaultdict(int)
    for r in exp_rows:
        org_uid = _resolve_eid(r['org_unique_entity_id'], redirect_map)
        exp_by_org[org_uid].append(r)
        if not int(r['is_other_aggregate'] or 0):
            exp_sum_by_org[org_uid] += int(r['amt'])

    # Aggregate report totals per org_unique_entity_id
    org_meta: Dict[str, Dict[str, Any]] = {}
    for r in reports:
        org_uid = _resolve_eid(r['org_unique_entity_id'], redirect_map)
        if not fm_keys.is_valid_entity_id(org_uid):
            raise ValueError(f"[FAIL-FAST] Invalid org_unique_entity_id in reports: {org_uid!r}")
        clean_name = normalize_org_name(r['org_name']) or r['org_name']
        cat = r['org_category'] or ''
        rep_uid = int(r['report_uid'])
        rep_vol = int(r['inc_curr']) + int(r['exp_tot'])
        if org_uid not in org_meta:
            org_meta[org_uid] = {
                'org_uid': org_uid,
                'report_uid': rep_uid,
                'best_rep_vol': rep_vol,
                'org_name': clean_name,
                'org_category': cat,
                'law_clause': str(r['law_clause'] or ''),
                'is_fund_management_org': int(r['is_fund_management_org'] or 0),
                'is_diet_member_related_org': int(r['is_diet_member_related_org'] or 0),
                'pref_name': r['pref_name'],
                'inc_curr': 0,
                'exp_tot': 0,
                'src_pdf': r['src_pdf'],
                'src_pdf_url': r['src_pdf_url'],
                'breakdown_sums': [0] * len(BREAKDOWN_COLS),
                'has_breakdown': False,
                'has_unverified_diff': False,
                'has_source_error_diff': False,
                'source_error_notes': [],
            }
        else:
            if rep_vol > org_meta[org_uid]['best_rep_vol']:
                org_meta[org_uid]['report_uid'] = rep_uid
                org_meta[org_uid]['best_rep_vol'] = rep_vol
                if r['src_pdf']:
                    org_meta[org_uid]['src_pdf'] = r['src_pdf']
                if r['src_pdf_url']:
                    org_meta[org_uid]['src_pdf_url'] = r['src_pdf_url']
            if org_meta[org_uid]['org_category'] in ('', 'その他の政治団体') and cat and cat != 'その他の政治団体':
                org_meta[org_uid]['org_category'] = cat
            if not org_meta[org_uid]['law_clause'] and r['law_clause']:
                org_meta[org_uid]['law_clause'] = str(r['law_clause'])
            if int(r['is_fund_management_org'] or 0) == 1:
                org_meta[org_uid]['is_fund_management_org'] = 1
            if int(r['is_diet_member_related_org'] or 0) == 1:
                org_meta[org_uid]['is_diet_member_related_org'] = 1
        org_meta[org_uid]['inc_curr'] += int(r['inc_curr'])
        org_meta[org_uid]['exp_tot'] += int(r['exp_tot'])
        for idx_bd, col_bd in enumerate(BREAKDOWN_COLS):
            if col_bd in avail_bd_cols:
                val_bd = r[col_bd]
                if val_bd is not None:
                    org_meta[org_uid]['breakdown_sums'][idx_bd] += int(val_bd)
                    org_meta[org_uid]['has_breakdown'] = True
        if avail_bd_cols:
            r_inc_sum = sum(int(r[c] or 0) for c in avail_bd_cols[:9])
            r_exp_sum = sum(int(r[c] or 0) for c in avail_bd_cols[9:11])
            if abs(int(r['inc_curr']) - r_inc_sum) > 0 or abs(int(r['exp_tot']) - r_exp_sum) > 0:
                if str(r['verified_status'] or '') == 'source_error':
                    org_meta[org_uid]['has_source_error_diff'] = True
                    sen = str(r['source_error_note'] or '').strip()
                    if sen and sen not in org_meta[org_uid]['source_error_notes']:
                        org_meta[org_uid]['source_error_notes'].append(sen)
                else:
                    org_meta[org_uid]['has_unverified_diff'] = True
        if not org_meta[org_uid]['src_pdf'] and r['src_pdf']:
            org_meta[org_uid]['src_pdf'] = r['src_pdf']
        if not org_meta[org_uid]['src_pdf_url'] and r['src_pdf_url']:
            org_meta[org_uid]['src_pdf_url'] = r['src_pdf_url']

    # Filter out organizations where BOTH income AND expense are 0
    active_orgs: Dict[str, Dict[str, Any]] = {}
    for org_uid, om in org_meta.items():
        eff_inc = max(om['inc_curr'], inc_sum_by_org.get(org_uid, 0))
        eff_exp = max(om['exp_tot'], exp_sum_by_org.get(org_uid, 0))
        if eff_inc <= 0 and eff_exp <= 0:
            continue
        om['eff_inc'] = eff_inc
        om['eff_exp'] = eff_exp
        om['volume'] = eff_inc + eff_exp
        om['unique_entity_id'] = org_uid
        active_orgs[org_uid] = om

    # Load org -> party and org -> politician links
    org_party_map: Dict[str, List[str]] = defaultdict(list)
    counterparty_party_map: Dict[str, str] = {}
    for r in conn.execute(
        '''SELECT opl.org_unique_entity_id, pt.party_name
           FROM org_party_links opl
           JOIN parties pt ON pt.unique_entity_id = opl.party_unique_entity_id
           ORDER BY opl.is_headquarters DESC'''
    ).fetchall():
        org_uid = _resolve_eid(r['org_unique_entity_id'], redirect_map)
        if org_uid in active_orgs:
            if r['party_name'] not in org_party_map[org_uid]:
                org_party_map[org_uid].append(r['party_name'])
        elif org_uid not in counterparty_party_map and r['party_name']:
            counterparty_party_map[org_uid] = r['party_name']

    org_pol_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    org_pol_seen: Dict[str, set[str]] = defaultdict(set)
    pol_info: Dict[str, Dict[str, Any]] = {}
    pol_tbl_cols = _table_columns(conn, 'politicians')
    pol_office_expr = "COALESCE(p.office_type, '') AS office_type" if 'office_type' in pol_tbl_cols else "'' AS office_type"
    pol_cat_expr = (
        "COALESCE(NULLIF(p.politician_category, ''), '国会議員') AS politician_category"
        if 'politician_category' in pol_tbl_cols
        else "'国会議員' AS politician_category"
    )
    pol_inc_expr = (
        "COALESCE(p.incumbency_status, '') AS incumbency_status"
        if 'incumbency_status' in pol_tbl_cols
        else "CASE WHEN COALESCE(p.diet_member_id, '') != '' THEN 'incumbent' ELSE '' END AS incumbency_status"
    )
    for r in conn.execute(
        f'''SELECT opol.org_unique_entity_id, p.unique_entity_id AS pol_uid, p.diet_member_id,
                   p.name, p.house, p.party, {pol_office_expr}, {pol_cat_expr}, {pol_inc_expr},
                   COALESCE(pf.pref_name, '') AS pref_name
            FROM org_politician_links opol
            JOIN politicians p ON p.unique_entity_id = opol.politician_unique_entity_id
            LEFT JOIN prefectures pf ON pf.pref_code = p.pref_code
            WHERE opol.fiscal_year = ?
            GROUP BY opol.org_unique_entity_id, p.unique_entity_id''',
        (fy,),
    ).fetchall():
        org_uid = _resolve_eid(r['org_unique_entity_id'], redirect_map)
        if org_uid not in active_orgs:
            continue
        pol_uid = _resolve_eid(r['pol_uid'], redirect_map)
        if not fm_keys.is_valid_entity_id(pol_uid):
            raise ValueError(f"[FAIL-FAST] Invalid politician unique_entity_id: {pol_uid!r}")
        if pol_uid in org_pol_seen[org_uid]:
            continue
        org_pol_seen[org_uid].add(pol_uid)
        p_obj = {
            'unique_entity_id': pol_uid,
            'diet_member_id': r['diet_member_id'] or '',
            'name': r['name'],
            'house': r['house'] or '',
            'party': r['party'] or '無所属',
            'office_type': r['office_type'] or '',
            'politician_category': r['politician_category'] or '国会議員',
            'incumbency_status': r['incumbency_status'] or '',
            'pref_name': r['pref_name'] or '',
        }
        pol_info[pol_uid] = p_obj
        org_pol_map[org_uid].append(p_obj)
        if p_obj['party'] and p_obj['party'] not in org_party_map[org_uid]:
            org_party_map[org_uid].append(p_obj['party'])

    nodes: Dict[str, Dict[str, Any]] = {}
    edges: Dict[str, Dict[str, Any]] = {}

    def ensure_node(nid: str, **kwargs):
        if nid not in nodes:
            nodes[nid] = {
                'fiscal_year': fy,
                'node_id': nid,
                'node_type': kwargs.get('node_type', 'organization'),
                'label': kwargs.get('label', nid),
                'party_name': kwargs.get('party_name', ''),
                'color': kwargs.get('color', '#64748B'),
                'x': 0.0,
                'y': 0.0,
                'size': 4.0,
                'total_in': 0,
                'total_out': 0,
                'total_volume': 0,
                'lod_tier': kwargs.get('lod_tier', 3),
                'org_category': kwargs.get('org_category', ''),
                'law_clause': kwargs.get('law_clause', ''),
                'is_fund_management_org': int(kwargs.get('is_fund_management_org', 0) or 0),
                'is_diet_member_related_org': int(kwargs.get('is_diet_member_related_org', 0) or 0),
                'prefecture': kwargs.get('prefecture', ''),
                'occupation': kwargs.get('occupation', ''),
                'diet_member_id': kwargs.get('diet_member_id', ''),
                'house': kwargs.get('house', ''),
                'source_pdf_name': kwargs.get('source_pdf_name', ''),
                'source_pdf_url': _safe_http_url(kwargs.get('source_pdf_url', '')),
                'report_uid': int(kwargs.get('report_uid', 0) or 0),
                'has_report': int(kwargs.get('has_report', 0) or 0),
                'is_party_hq': int(kwargs.get('is_party_hq', 0) or 0),
                'incumbency_status': str(kwargs.get('incumbency_status') or ''),
            }
        else:
            n = nodes[nid]
            n['lod_tier'] = min(n['lod_tier'], kwargs.get('lod_tier', 3))
            if not n['report_uid'] and kwargs.get('report_uid'):
                n['report_uid'] = int(kwargs['report_uid'])
            if int(kwargs.get('has_report', 0) or 0) == 1:
                n['has_report'] = 1
            if int(kwargs.get('is_party_hq', 0) or 0) == 1:
                n['is_party_hq'] = 1
            if not n.get('incumbency_status') and kwargs.get('incumbency_status'):
                n['incumbency_status'] = str(kwargs['incumbency_status'])
            if not n['source_pdf_name'] and kwargs.get('source_pdf_name'):
                n['source_pdf_name'] = kwargs['source_pdf_name']
            if not n['org_category'] and kwargs.get('org_category'):
                n['org_category'] = kwargs['org_category']
            if not n['law_clause'] and kwargs.get('law_clause'):
                n['law_clause'] = kwargs['law_clause']
            if int(kwargs.get('is_fund_management_org', 0) or 0) == 1:
                n['is_fund_management_org'] = 1
            if int(kwargs.get('is_diet_member_related_org', 0) or 0) == 1:
                n['is_diet_member_related_org'] = 1
            if not n['source_pdf_url']:
                safe_url = _safe_http_url(kwargs.get('source_pdf_url', ''))
                if safe_url:
                    n['source_pdf_url'] = safe_url
            if not n['party_name'] and kwargs.get('party_name'):
                n['party_name'] = kwargs['party_name']
            in_pref = kwargs.get('prefecture') or ''
            if (not n['prefecture'] or n['prefecture'] == '不明') and in_pref and in_pref != '不明':
                n['prefecture'] = in_pref
            in_occ = kwargs.get('occupation') or ''
            if n['occupation'] in ('', 'その他・不明', '不明', '職業未記載') and in_occ not in ('', 'その他・不明', '不明', '職業未記載'):
                n['occupation'] = in_occ
            in_label = kwargs.get('label') or ''
            if (
                anonymize_individuals
                and n['node_type'] == 'individual'
                and n['label'].startswith('個人（')
                and '・' not in n['label']
                and in_label.startswith('個人（')
                and '・' in in_label
            ):
                n['label'] = in_label

    def add_edge(
        src: str,
        tgt: str,
        etype: str,
        amount: int,
        tx_count: int,
        lod_tier: int,
        category: str = '',
        src_pdf: str = '',
        src_pdf_url: str = '',
        report_uid: int = 0,
    ):
        if src == tgt:
            return
        eid = fm_keys.make_edge_id(fy, src, tgt, etype, category)
        if eid in edges:
            edges[eid]['amount'] += amount
            edges[eid]['tx_count'] += tx_count
            edges[eid]['lod_tier'] = min(edges[eid]['lod_tier'], lod_tier)
            if not edges[eid]['report_uid'] and report_uid:
                edges[eid]['report_uid'] = int(report_uid)
        else:
            edges[eid] = {
                'fiscal_year': fy,
                'edge_id': eid,
                'source_id': src,
                'target_id': tgt,
                'edge_type': etype,
                'amount': amount,
                'tx_count': tx_count,
                'lod_tier': lod_tier,
                'category': category,
                'source_pdf_name': src_pdf,
                'source_pdf_url': _safe_http_url(src_pdf_url),
                'report_uid': int(report_uid or 0),
            }

    # Rank active orgs by volume to assign lod_tier=1 to top 120 or >= 5M yen or having expense details
    sorted_org_uids = sorted(active_orgs.keys(), key=lambda uid: -active_orgs[uid]['volume'])
    top_tier1_orgs = set(sorted_org_uids[:120])

    party_name_by_uid: Dict[str, str] = {
        uid: pname for pname, uid in party_uid_by_name.items() if _is_real_party(pname)
    }
    pol_vol: Dict[str, Tuple[int, int]] = defaultdict(lambda: (0, 0))

    # 2. Add party, politician, and organization nodes + affiliation edges
    for org_uid, om in active_orgs.items():
        hq_party_name = party_name_by_uid.get(org_uid, '')
        if hq_party_name:
            # Unified party + headquarters node: keep node_type='party', formal party label,
            # and HQ's own income/expense volume (NOT sum of subordinate branches).
            p_nid = fm_keys.make_node_id(org_uid)
            ensure_node(
                p_nid,
                node_type='party',
                label=get_party_formal(hq_party_name),
                party_name=hq_party_name,
                color=get_party_color(hq_party_name),
                lod_tier=1,
                org_category='政党',
                prefecture=om['pref_name'],
                source_pdf_name=om['src_pdf'],
                source_pdf_url=om['src_pdf_url'],
                report_uid=om['report_uid'],
                has_report=1,
                is_party_hq=1,
            )
            nodes[p_nid]['total_in'] = om['inc_curr']
            nodes[p_nid]['total_out'] = om['exp_tot']
            own_vol = om['inc_curr'] + om['exp_tot']
            nodes[p_nid]['total_volume'] = own_vol if own_vol > 0 else om['volume']
            if om['has_breakdown']:
                bd_list = list(om['breakdown_sums'])
                if om.get('has_source_error_diff') and not om.get('has_unverified_diff'):
                    bd_list.extend([1, ' / '.join(om.get('source_error_notes') or [])])
                nodes[p_nid]['_breakdown'] = bd_list
            continue

        parties = [p for p in org_party_map.get(org_uid, []) if _is_real_party(p)]
        primary_party = parties[0] if parties else ''
        org_nid = fm_keys.make_node_id(org_uid)
        org_lod = 1 if (org_uid in top_tier1_orgs or om['volume'] >= 5_000_000 or org_uid in exp_by_org) else 2
        pols = org_pol_map.get(org_uid, [])
        pol_names = list(dict.fromkeys(str(p.get('name') or '').strip() for p in pols if str(p.get('name') or '').strip()))
        org_label = f"{om['org_name']}（{'・'.join(pol_names)}）" if (pol_names and om['org_category'] != '政党') else om['org_name']
        org_node_type = 'party' if om['org_category'] in ('政党', '政党の支部') else 'organization'
        ensure_node(
            org_nid,
            node_type=org_node_type,
            label=org_label,
            party_name=primary_party,
            color=get_party_color(primary_party or '無所属'),
            lod_tier=org_lod,
            org_category=om['org_category'],
            law_clause=om.get('law_clause', ''),
            is_fund_management_org=om.get('is_fund_management_org', 0),
            is_diet_member_related_org=om.get('is_diet_member_related_org', 0),
            prefecture=om['pref_name'],
            source_pdf_name=om['src_pdf'],
            source_pdf_url=om['src_pdf_url'],
            report_uid=om['report_uid'],
            has_report=1,
            is_party_hq=0,
        )
        nodes[org_nid]['total_in'] = om['inc_curr']
        nodes[org_nid]['total_out'] = om['exp_tot']
        nodes[org_nid]['total_volume'] = om['volume']
        if om['has_breakdown']:
            bd_list = list(om['breakdown_sums'])
            if om.get('has_source_error_diff') and not om.get('has_unverified_diff'):
                bd_list.extend([1, ' / '.join(om.get('source_error_notes') or [])])
            nodes[org_nid]['_breakdown'] = bd_list

        p_nid = ''
        if _is_real_party(primary_party):
            p_nid = fm_keys.make_node_id(get_party_uid(primary_party))
            ensure_node(
                p_nid,
                node_type='party',
                label=get_party_formal(primary_party),
                party_name=primary_party,
                color=get_party_color(primary_party),
                lod_tier=1,
                org_category='政党',
                has_report=0,
                is_party_hq=1,
            )

        if pols:
            for pol in pols:
                pol_uid = pol['unique_entity_id']
                pol_nid = fm_keys.make_node_id(pol_uid)
                raw_pol_party = str(pol['party'] or '').strip()
                pol_party = (raw_pol_party if _is_real_party(raw_pol_party) else '') or primary_party
                ensure_node(
                    pol_nid,
                    node_type='politician',
                    label=pol['name'],
                    party_name=pol_party,
                    color=get_party_color(pol_party or '無所属'),
                    lod_tier=1 if org_lod == 1 else 2,
                    org_category=pol.get('politician_category') or '国会議員',
                    prefecture=pol.get('pref_name') or om['pref_name'],
                    occupation='' if pol.get('house') else str(pol.get('office_type') or ''),
                    diet_member_id=pol['diet_member_id'],
                    house=pol['house'],
                    has_report=0,
                    is_party_hq=0,
                    incumbency_status=str(pol.get('incumbency_status') or ''),
                )
                prev_in, prev_out = pol_vol[pol_uid]
                pol_vol[pol_uid] = (prev_in + om['eff_inc'], prev_out + om['eff_exp'])
                # Party -> Politician affiliation (実在政党のみ。無所属は政党ノード/所属線を作らない)
                if _is_real_party(pol_party):
                    pol_p_nid = fm_keys.make_node_id(get_party_uid(pol_party))
                    ensure_node(
                        pol_p_nid,
                        node_type='party',
                        label=get_party_formal(pol_party),
                        party_name=pol_party,
                        color=get_party_color(pol_party),
                        lod_tier=1,
                        org_category='政党',
                        has_report=0,
                        is_party_hq=1,
                    )
                    add_edge(pol_p_nid, pol_nid, 'affiliation', 0, 1, 1 if org_lod == 1 else 2, '所属政党')
                add_edge(pol_nid, org_nid, 'affiliation', om['volume'], 1, org_lod, '関係政治団体', om['src_pdf'], '', om['report_uid'])
        elif _is_real_party(primary_party) and p_nid:
            add_edge(p_nid, org_nid, 'affiliation', om['volume'], 1, org_lod, '政党紐づけ', om['src_pdf'], '', om['report_uid'])

    # Update politician aggregated volumes (party nodes keep HQ's own volume)
    for pol_uid, (pin, pout) in pol_vol.items():
        pol_nid = fm_keys.make_node_id(pol_uid)
        if pol_nid in nodes:
            nodes[pol_nid]['total_in'] = pin
            nodes[pol_nid]['total_out'] = pout
            nodes[pol_nid]['total_volume'] = pin + pout

    # 3. Add income edges (donor -> org) & other_income synthetic aggregate
    for org_uid, om in active_orgs.items():
        org_nid = fm_keys.make_node_id(org_uid)
        primary_party = nodes[org_nid]['party_name']
        itemized_inc = 0
        for ir in inc_by_org.get(org_uid, []):
            if int(ir['is_other_aggregate'] or 0):
                continue  # Folded into {org_uid}#other_in below
            amt = int(ir['amt'])
            cnt = int(ir['cnt'])
            rep_uid = int(ir['report_uid'] or om['report_uid'])
            itemized_inc += amt
            dtype = ir['donor_type'] or '個人'
            edge_cat = (ir['inc_cat'] or dtype).strip()
            dname = (ir['payer_name'] or '不明').strip()
            pref = (ir['pref'] or '不明').strip() or '不明'
            occ_raw = (ir['occ_raw'] or '職業未記載').strip() or '職業未記載'
            donor_uid = _resolve_eid(ir['donor_unique_entity_id'], redirect_map)
            dnid = fm_keys.make_node_id(donor_uid)

            if donor_uid in active_orgs or (donor_uid in pol_info and dnid in nodes):
                elod = 1 if amt >= 1_000_000 else 2
                add_edge(dnid, org_nid, 'income', amt, cnt, elod, edge_cat, ir['src_pdf'], ir['src_pdf_url'], rep_uid)
                continue

            emeta = entity_meta.get(donor_uid, {})
            bucket = _classify_counterparty(dtype, donor_uid, emeta)
            eff_pref = pref if pref != '不明' else (emeta.get('prefecture') or '不明')
            if bucket == 'individual':
                ntype = 'individual'
                dcolor = '#94A3B8'
                elod = 2 if amt >= 500_000 else 3
                eff_occ = occ_raw if occ_raw != '職業未記載' else (emeta.get('occupation') or '職業未記載')
                display_label = f'個人（{eff_pref}・{eff_occ}）' if anonymize_individuals else (emeta.get('canonical_name') or dname)
                inferred_party = ''
                node_cat = '個人'
                node_occ = eff_occ
            elif bucket == 'political_org':
                ntype = 'organization'
                elod = 1 if amt >= 1_000_000 else (2 if amt >= 100_000 else 3)
                display_label = emeta.get('canonical_name') or dname
                inferred_party = counterparty_party_map.get(donor_uid) or infer_party_from_org_label(display_label)
                dcolor = party_color_map.get(inferred_party, '#8B5CF6') if inferred_party else '#8B5CF6'
                node_cat = '政治団体'
                node_occ = ir['occ']
            else:
                ntype = 'corp'
                elod = 1 if amt >= 1_000_000 else (2 if amt >= 100_000 else 3)
                display_label = emeta.get('canonical_name') or dname
                inferred_party = counterparty_party_map.get(donor_uid) or ''
                dcolor = party_color_map.get(inferred_party, '#F59E0B') if inferred_party else '#F59E0B'
                node_cat = '法人その他の団体'
                node_occ = ir['occ']

            ensure_node(
                dnid,
                node_type=ntype,
                label=display_label,
                party_name=inferred_party,
                color=dcolor,
                lod_tier=elod,
                org_category=node_cat,
                prefecture=eff_pref,
                occupation=node_occ,
                source_pdf_name=ir['src_pdf'],
                source_pdf_url=ir['src_pdf_url'],
            )
            nodes[dnid]['total_out'] += amt
            nodes[dnid]['total_volume'] += amt
            add_edge(dnid, org_nid, 'income', amt, cnt, elod, edge_cat, ir['src_pdf'], ir['src_pdf_url'], rep_uid)

        rem_inc = max(0, om['inc_curr'] - itemized_inc)
        if rem_inc > 0:
            oin_nid = fm_keys.make_node_id(org_uid, 'other_in')
            ensure_node(
                oin_nid,
                node_type='other_income',
                label=f'その他の収入 ({om["org_name"][:12]})',
                party_name=primary_party,
                color='#38BDF8',
                lod_tier=2,
                org_category='その他収入（総括表差額）',
                prefecture=om['pref_name'],
                source_pdf_name=om['src_pdf'],
                source_pdf_url=om['src_pdf_url'],
                report_uid=om['report_uid'],
            )
            nodes[oin_nid]['total_out'] = rem_inc
            nodes[oin_nid]['total_volume'] = rem_inc
            add_edge(oin_nid, org_nid, 'income', rem_inc, 1, 2, 'その他の収入', om['src_pdf'], om['src_pdf_url'], om['report_uid'])

        # 4. Add expense edges (org -> recipient) & other_expense synthetic aggregate
        itemized_exp = 0
        for er in exp_by_org.get(org_uid, []):
            if int(er['is_other_aggregate'] or 0):
                continue  # Folded into {org_uid}#other_out below
            amt = int(er['amt'])
            cnt = int(er['cnt'])
            rep_uid = int(er['report_uid'] or om['report_uid'])
            itemized_exp += amt
            rtype = er['recipient_type'] or '不明'
            rname = (er['payee_name'] or '不明').strip()
            rec_org_raw_resolved = _resolve_eid(er['recipient_org_unique_entity_id'], redirect_map)
            payee_uid = _resolve_eid(er['payee_unique_entity_id'], redirect_map)
            rec_org_uid = rec_org_raw_resolved
            if (not rec_org_uid or rec_org_uid not in active_orgs) and payee_uid and payee_uid in active_orgs:
                rec_org_uid = payee_uid

            is_indiv_anon = False
            cand_payee_names: List[str] = [rname]
            if (rec_org_uid and rec_org_uid in active_orgs) or (payee_uid in pol_info and fm_keys.make_node_id(payee_uid) in nodes):
                rnid = fm_keys.make_node_id(rec_org_uid if (rec_org_uid and rec_org_uid in active_orgs) else payee_uid)
                elod = 1 if amt >= 1_000_000 else 2
            else:
                target_uid = payee_uid or rec_org_uid
                rnid = fm_keys.make_node_id(target_uid)
                emeta = entity_meta.get(target_uid, {})
                bucket = _classify_counterparty(rtype, target_uid, emeta)
                rpref_raw = (er['pref'] or '不明').strip() or '不明'
                rpref = rpref_raw if rpref_raw != '不明' else (emeta.get('prefecture') or '不明')
                if bucket == 'individual':
                    is_indiv_anon = bool(anonymize_individuals)
                    ntype = 'individual'
                    rcolor = '#94A3B8'
                    elod = 2 if amt >= 500_000 else 3
                    ent_occ = (emeta.get('occupation') or '').strip()
                    if anonymize_individuals:
                        exp_label = f'個人（{rpref}・{ent_occ}）' if ent_occ else f'個人（{rpref}）'
                    else:
                        exp_label = emeta.get('canonical_name') or rname
                    if emeta.get('canonical_name'):
                        cand_payee_names.append(emeta['canonical_name'])
                    exp_party = ''
                    node_cat = '個人'
                    node_occ = ent_occ
                elif bucket == 'political_org':
                    ntype = 'organization'
                    elod = 1 if amt >= 1_000_000 else (2 if amt >= 100_000 else 3)
                    exp_label = emeta.get('canonical_name') or rname
                    exp_party = counterparty_party_map.get(target_uid) or infer_party_from_org_label(exp_label)
                    rcolor = party_color_map.get(exp_party, '#8B5CF6') if exp_party else '#8B5CF6'
                    node_cat = '政治団体'
                    node_occ = ''
                else:
                    ntype = 'corp'
                    elod = 1 if amt >= 1_000_000 else (2 if amt >= 100_000 else 3)
                    exp_label = emeta.get('canonical_name') or rname
                    exp_party = counterparty_party_map.get(target_uid) or ''
                    rcolor = party_color_map.get(exp_party, '#F59E0B') if exp_party else '#F59E0B'
                    node_cat = '法人その他の団体'
                    node_occ = ''
                ensure_node(
                    rnid,
                    node_type=ntype,
                    label=exp_label,
                    party_name=exp_party,
                    color=rcolor,
                    lod_tier=elod,
                    org_category=node_cat,
                    prefecture=rpref,
                    occupation=node_occ,
                    source_pdf_name=er['src_pdf'],
                    source_pdf_url=er['src_pdf_url'],
                )
                nodes[rnid]['total_in'] += amt
                nodes[rnid]['total_volume'] += amt

            exp_group = (er['exp_group'] or '').strip()
            exp_cat = (er['cat'] or '').strip()
            if exp_group and exp_cat and exp_group not in exp_cat:
                base_cat = f'{exp_group}/{exp_cat}'
            else:
                base_cat = exp_cat or exp_group or '支出'
            cleaned_purp = ''
            if has_exp_purpose:
                pkey = (
                    org_uid,
                    str(er['recipient_type'] or ''),
                    rec_org_raw_resolved,
                    payee_uid,
                    exp_group,
                    exp_cat,
                )
                for raw_purp, row_payee in exp_purposes_by_key.get(pkey, ()):
                    cleaned_purp = _clean_expense_purpose(
                        raw_purp,
                        payee_names=[*cand_payee_names, row_payee],
                        anonymize_person=is_indiv_anon,
                    )
                    if cleaned_purp:
                        break
            if cleaned_purp:
                edge_cat = f'{base_cat}（{cleaned_purp} ほか{cnt - 1}件）' if cnt > 1 else f'{base_cat}（{cleaned_purp}）'
            else:
                edge_cat = base_cat
            add_edge(org_nid, rnid, 'expense', amt, cnt, elod, edge_cat, er['src_pdf'], er['src_pdf_url'], rep_uid)

        rem_exp = max(0, om['exp_tot'] - itemized_exp)
        if rem_exp > 0:
            oex_nid = fm_keys.make_node_id(org_uid, 'other_out')
            ensure_node(
                oex_nid,
                node_type='other_expense',
                label=f'その他の支出 ({om["org_name"][:12]})',
                party_name=primary_party,
                color='#FB7185',
                lod_tier=2,
                org_category='その他支出（総括表差額）',
                prefecture=om['pref_name'],
                source_pdf_name=om['src_pdf'],
                source_pdf_url=om['src_pdf_url'],
                report_uid=om['report_uid'],
            )
            nodes[oex_nid]['total_in'] = rem_exp
            nodes[oex_nid]['total_volume'] = rem_exp
            add_edge(org_nid, oex_nid, 'expense', rem_exp, 1, 2, 'その他の支出', om['src_pdf'], om['src_pdf_url'], om['report_uid'])

    # 5. Precompute 5-band + vertical party lane coordinates & pack Tier 1-2 without 4+ pileups
    apply_five_band_layout(
        nodes,
        edges,
        org_pol_map,
        party_uid_by_name,
        reuse_layout_coords=reuse_layout_coords,
    )

    meta = {
        'fiscal_year': fy,
        'label': fm_keys.fiscal_year_label(fy),
        'org_count': len(active_orgs),
        'node_count': len(nodes),
        'edge_count': len(edges),
        'total_income': sum(om['eff_inc'] for om in active_orgs.values()),
        'total_expense': sum(om['eff_exp'] for om in active_orgs.values()),
    }
    return meta, list(nodes.values()), list(edges.values())


def _remove_tree_safe(path: str) -> None:
    if not os.path.exists(path):
        return

    def _onexc(_func, p, _exc_info):
        try:
            os.chmod(p, stat.S_IWRITE)
            _func(p)
        except OSError:
            pass

    for attempt in range(5):
        try:
            if os.path.isdir(path):
                shutil.rmtree(path, onerror=_onexc)
            else:
                os.chmod(path, stat.S_IWRITE)
                os.remove(path)
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))


def _dumps_compact_bytes(payload: Any) -> bytes:
    """Serialize payload to compact UTF-8 JSON bytes (uses orjson when installed)."""
    if orjson is not None:
        return orjson.dumps(payload)
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def _dumps_compact_str(payload: Any) -> str:
    """Serialize payload to compact UTF-8 JSON string (uses orjson when installed)."""
    if orjson is not None:
        return orjson.dumps(payload).decode('utf-8')
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def _atomic_write_bytes_if_changed(path: str, data: bytes) -> Tuple[int, bool]:
    """Write bytes atomically only when the destination does not exist or content changed."""
    size_bytes = len(data)
    if os.path.exists(path):
        try:
            if os.path.getsize(path) == size_bytes:
                with open(path, 'rb') as rf:
                    if rf.read() == data:
                        return size_bytes, False
        except OSError:
            pass
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = f'{path}.tmp'
    with open(tmp_path, 'wb') as f:
        f.write(data)
    for attempt in range(5):
        try:
            os.replace(tmp_path, path)
            return size_bytes, True
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))
    return size_bytes, True


def _atomic_write_text(path: str, content: str) -> int:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = f'{path}.tmp'
    with open(tmp_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)
    for attempt in range(5):
        try:
            os.replace(tmp_path, path)
            return os.path.getsize(path)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))
    return os.path.getsize(path)


MAX_BUNDLE_EDGES = 150
MAX_BUNDLE_BYTES = 75_000
MAX_SQL_FILE_BYTES = 3_000_000
PUBLIC_CORP_SEARCH_MIN_VOLUME = 100_000


def build_compact_d1_records(
    all_nodes: List[Dict[str, Any]],
    all_edges: List[Dict[str, Any]],
    *,
    target: str = 'public',
    public_corp_min_volume: int = PUBLIC_CORP_SEARCH_MIN_VOLUME,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """1日書込予算内の Compact D1 用 (entity_search, node_bundles) レコードを構築する。"""
    vis_node_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for n in all_nodes:
        if n.get('node_type') in ('other_income', 'other_expense'):
            continue
        vis_node_map[(str(n['fiscal_year']), str(n['node_id']))] = n

    other_inc_by_org: Dict[Tuple[str, str], int] = defaultdict(int)
    other_exp_by_org: Dict[Tuple[str, str], int] = defaultdict(int)
    incident_edges: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)

    for e in all_edges:
        fy = str(e['fiscal_year'])
        src = str(e.get('source_id') or '')
        tgt = str(e.get('target_id') or '')
        amt = int(e.get('amount') or 0)
        if src.endswith('#other_in'):
            other_inc_by_org[(fy, tgt)] += amt
        elif tgt.endswith('#other_out'):
            other_exp_by_org[(fy, src)] += amt
        else:
            if (fy, src) in vis_node_map:
                incident_edges[(fy, src)].append(e)
            if (fy, tgt) in vis_node_map and tgt != src:
                incident_edges[(fy, tgt)].append(e)

    node_tuple_cache: Dict[Tuple[str, str], List[Any]] = {
        nk: [n[c] for c in STATIC_NODE_COLS] for nk, n in vis_node_map.items()
    }
    edge_tuple_cache: Dict[int, List[Any]] = {}

    def _edge_tuple(edge: Dict[str, Any]) -> List[Any]:
        eid_obj = id(edge)
        cached = edge_tuple_cache.get(eid_obj)
        if cached is None:
            cached = [edge[c] for c in STATIC_EDGE_COLS]
            edge_tuple_cache[eid_obj] = cached
        return cached

    def _pack_bundle(fy: str, nid: str, max_edges: int = MAX_BUNDLE_EDGES) -> str:
        n = vis_node_map[(fy, nid)]
        node_tuple = node_tuple_cache[(fy, nid)]
        o_in = int(other_inc_by_org.get((fy, nid), 0))
        o_out = int(other_exp_by_org.get((fy, nid), 0))
        inc_list = sorted(
            incident_edges.get((fy, nid), []),
            key=lambda e: (-int(e.get('amount') or 0), str(e['edge_id'])),
        )
        top_edges = inc_list[:max_edges]

        def _serialize_bytes(sub: List[Dict[str, Any]]) -> bytes:
            peer_ids: List[str] = []
            seen_peers: set[str] = {nid}
            edge_tuples: List[List[Any]] = []
            for e in sub:
                edge_tuples.append(_edge_tuple(e))
                s = str(e['source_id'])
                t = str(e['target_id'])
                for peer_id in (s, t):
                    if peer_id not in seen_peers and (fy, peer_id) in vis_node_map:
                        seen_peers.add(peer_id)
                        peer_ids.append(peer_id)
            peer_tuples = [node_tuple_cache[(fy, pid)] for pid in peer_ids]
            payload: List[Any] = [node_tuple, peer_tuples, edge_tuples, o_in, o_out]
            if int(n.get('has_report') or 0) == 1 and n.get('_breakdown') is not None:
                payload.append(n['_breakdown'])
            return _dumps_compact_bytes(payload)

        packed_bytes = _serialize_bytes(top_edges)
        while len(packed_bytes) > MAX_BUNDLE_BYTES and len(top_edges) > 10:
            next_len = max(10, int(len(top_edges) * 0.75))
            if next_len >= len(top_edges):
                next_len = len(top_edges) - 1
            top_edges = top_edges[:next_len]
            packed_bytes = _serialize_bytes(top_edges)
        return packed_bytes.decode('utf-8')

    sorted_vis_items = sorted(
        vis_node_map.items(),
        key=lambda kv: (-int(kv[1].get('total_volume') or 0), kv[0][0], kv[0][1]),
    )

    bundle_rows: List[Dict[str, Any]] = []
    bundle_keys: set[Tuple[str, str]] = set()
    for nk, n in sorted_vis_items:
        fy, nid = nk
        ntype = str(n.get('node_type') or '')
        deg = len(incident_edges.get(nk, []))
        has_other = (nk in other_inc_by_org) or (nk in other_exp_by_org)
        if ntype in ('party', 'politician', 'organization') or deg >= 2 or has_other:
            bundle_keys.add(nk)
            bundle_rows.append({
                'fiscal_year': fy,
                'node_id': nid,
                'node_type': ntype,
                'total_volume': int(n.get('total_volume') or 0),
                'bundle_json': _pack_bundle(fy, nid, max_edges=MAX_BUNDLE_EDGES),
            })

    search_rows: List[Dict[str, Any]] = []
    for nk, n in sorted_vis_items:
        fy, nid = nk
        ntype = str(n.get('node_type') or '')
        vol = int(n.get('total_volume') or 0)
        deg = len(incident_edges.get(nk, []))
        if target == 'public':
            if ntype == 'individual':
                continue
            if ntype == 'corp' and deg < 2 and vol < public_corp_min_volume:
                continue

        leaf_json = '' if nk in bundle_keys else _pack_bundle(fy, nid, max_edges=5)
        search_rows.append({
            'fiscal_year': fy,
            'neg_volume': -vol,
            'node_id': nid,
            'node_type': ntype,
            'label': str(n.get('label') or ''),
            'party_name': str(n.get('party_name') or ''),
            'color': str(n.get('color') or '#64748B'),
            'x': float(n.get('x') or 0.0),
            'y': float(n.get('y') or 0.0),
            'size': float(n.get('size') or 4.0),
            'total_in': int(n.get('total_in') or 0),
            'total_out': int(n.get('total_out') or 0),
            'total_volume': vol,
            'lod_tier': int(n.get('lod_tier') or 3),
            'org_category': str(n.get('org_category') or ''),
            'law_clause': str(n.get('law_clause') or ''),
            'is_fund_management_org': int(n.get('is_fund_management_org') or 0),
            'is_diet_member_related_org': int(n.get('is_diet_member_related_org') or 0),
            'prefecture': str(n.get('prefecture') or ''),
            'occupation': str(n.get('occupation') or ''),
            'diet_member_id': str(n.get('diet_member_id') or ''),
            'house': str(n.get('house') or ''),
            'source_pdf_name': str(n.get('source_pdf_name') or ''),
            'source_pdf_url': str(n.get('source_pdf_url') or ''),
            'report_uid': int(n.get('report_uid') or 0),
            'has_report': int(n.get('has_report') or 0),
            'is_party_hq': int(n.get('is_party_hq') or 0),
            'incumbency_status': str(n.get('incumbency_status') or ''),
            'leaf_bundle_json': leaf_json,
        })

    return search_rows, bundle_rows


def _meta_upsert_sql(m: Dict[str, Any]) -> str:
    return (
        "INSERT OR REPLACE INTO meta_years (fiscal_year, label, org_count, node_count, edge_count, total_income, total_expense) VALUES ("
        f"{_sql_str(m['fiscal_year'])}, {_sql_str(m['label'])}, {m['org_count']}, {m['node_count']}, {m['edge_count']}, {m['total_income']}, {m['total_expense']});"
    )


def _bundle_upsert_sql(b: Dict[str, Any]) -> str:
    return (
        "INSERT OR REPLACE INTO node_bundles (fiscal_year, node_id, bundle_json) VALUES ("
        f"{_sql_str(b['fiscal_year'])}, {_sql_str(b['node_id'])}, {_sql_str(b['bundle_json'])});"
    )


def _search_upsert_sql(r: Dict[str, Any]) -> str:
    return (
        "INSERT OR REPLACE INTO entity_search (fiscal_year, neg_volume, node_id, node_type, label, party_name, color, x, y, size, "
        "total_in, total_out, total_volume, lod_tier, org_category, is_fund_management_org, is_diet_member_related_org, law_clause, prefecture, occupation, diet_member_id, house, source_pdf_name, source_pdf_url, report_uid, has_report, is_party_hq, incumbency_status, leaf_bundle_json) VALUES ("
        f"{_sql_str(r['fiscal_year'])}, {int(r['neg_volume'])}, {_sql_str(r['node_id'])}, {_sql_str(r['node_type'])}, {_sql_str(r['label'])}, "
        f"{_sql_str(r['party_name'])}, {_sql_str(r['color'])}, {r['x']}, {r['y']}, {r['size']}, "
        f"{int(r['total_in'])}, {int(r['total_out'])}, {int(r['total_volume'])}, {int(r['lod_tier'])}, "
        f"{_sql_str(r['org_category'])}, {int(r.get('is_fund_management_org') or 0)}, {int(r.get('is_diet_member_related_org') or 0)}, {_sql_str(r.get('law_clause') or '')}, "
        f"{_sql_str(r['prefecture'])}, {_sql_str(r['occupation'])}, "
        f"{_sql_str(r['diet_member_id'])}, {_sql_str(r['house'])}, {_sql_str(r['source_pdf_name'])}, {_sql_str(r['source_pdf_url'])}, "
        f"{int(r.get('report_uid') or 0)}, {int(r.get('has_report') or 0)}, {int(r.get('is_party_hq') or 0)}, {_sql_str(r.get('incumbency_status') or '')}, {_sql_str(r.get('leaf_bundle_json') or '')});"
    )


def write_sql_batches(
    metas: List[Dict[str, Any]],
    search_rows: List[Dict[str, Any]],
    bundle_rows: List[Dict[str, Any]],
    out_dir: str,
    batch_size: int = 400,
    max_file_bytes: int = MAX_SQL_FILE_BYTES,
) -> List[str]:
    """Compact D1 (meta_years / node_bundles / entity_search) 用 SQL バッチファイルを生成する。"""
    os.makedirs(out_dir, exist_ok=True)
    for fn in os.listdir(out_dir):
        if fn.endswith('.sql') or fn == 'batch_deltas.json':
            os.remove(os.path.join(out_dir, fn))

    files: List[str] = []
    idx = 0

    def _emit_chunked(stmts: Sequence[str]) -> None:
        nonlocal idx
        cur: List[str] = []
        cur_bytes = 0
        for s in stmts:
            s_bytes = len(s.encode('utf-8')) + 1
            if cur and (len(cur) >= batch_size or cur_bytes + s_bytes > max_file_bytes):
                idx += 1
                path = os.path.join(out_dir, f'seed_{idx:05d}.sql')
                _atomic_write_text(path, '\n'.join(cur) + '\n')
                files.append(path)
                cur = [s]
                cur_bytes = s_bytes
            else:
                cur.append(s)
                cur_bytes += s_bytes
        if cur:
            idx += 1
            path = os.path.join(out_dir, f'seed_{idx:05d}.sql')
            _atomic_write_text(path, '\n'.join(cur) + '\n')
            files.append(path)

    if metas:
        _emit_chunked([_meta_upsert_sql(m) for m in sorted(metas, key=lambda x: str(x['fiscal_year']), reverse=True)])

    ordered_bundles = sorted(
        bundle_rows,
        key=lambda b: (
            0 if b.get('node_type') in ('party', 'politician', 'organization') else 1,
            -int(b.get('total_volume') or 0),
            str(b['fiscal_year']),
            str(b['node_id']),
        ),
    )
    if ordered_bundles:
        _emit_chunked([_bundle_upsert_sql(b) for b in ordered_bundles])

    ordered_search = sorted(
        search_rows,
        key=lambda r: (str(r['fiscal_year']), int(r['neg_volume']), str(r['node_id'])),
    )
    if ordered_search:
        _emit_chunked([_search_upsert_sql(r) for r in ordered_search])

    return files


def write_diff_sql_batches(
    diff_plan: Dict[str, Any],
    out_dir: str,
    batch_size: int = 400,
    max_file_bytes: int = MAX_SQL_FILE_BYTES,
) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """Compact D1 差分計画 (UPSERT/DELETE) から SQL バッチとバッチ別台帳デルタを出力する。"""
    os.makedirs(out_dir, exist_ok=True)
    for fn in os.listdir(out_dir):
        if fn.endswith('.sql') or fn == 'batch_deltas.json':
            os.remove(os.path.join(out_dir, fn))

    ordered_ops: List[Tuple[str, Dict[str, Any]]] = []

    for fy, nid in diff_plan.get('delete_bundle_keys', []):
        ordered_ops.append((
            f"DELETE FROM node_bundles WHERE fiscal_year = {_sql_str(fy)} AND node_id = {_sql_str(nid)};",
            {'delete_bundles': [fy, nid]},
        ))

    for fy, neg_vol, nid in diff_plan.get('delete_search_keys', []):
        ordered_ops.append((
            f"DELETE FROM entity_search WHERE fiscal_year = {_sql_str(fy)} AND neg_volume = {int(neg_vol)} AND node_id = {_sql_str(nid)};",
            {'delete_search': [fy, int(neg_vol), nid]},
        ))

    for b, h in diff_plan.get('upsert_bundles', []):
        ordered_ops.append((
            _bundle_upsert_sql(b),
            {'upsert_bundles': [str(b['fiscal_year']), str(b['node_id']), h]},
        ))

    for r, h in diff_plan.get('upsert_search', []):
        ordered_ops.append((
            _search_upsert_sql(r),
            {'upsert_search': [str(r['fiscal_year']), int(r['neg_volume']), str(r['node_id']), h]},
        ))

    for fy in diff_plan.get('delete_years', []):
        ordered_ops.append((
            f"DELETE FROM meta_years WHERE fiscal_year = {_sql_str(fy)};",
            {'delete_years': fy},
        ))

    for m, h in diff_plan.get('upsert_metas', []):
        ordered_ops.append((
            _meta_upsert_sql(m),
            {'upsert_metas': [str(m['fiscal_year']), h]},
        ))

    files: List[str] = []
    batch_deltas: Dict[str, Dict[str, Any]] = {}
    idx = 0

    def _flush(chunk: List[Tuple[str, Dict[str, Any]]]) -> None:
        nonlocal idx
        idx += 1
        fn = f'seed_{idx:05d}.sql'
        path = os.path.join(out_dir, fn)
        stmts: List[str] = []
        delta: Dict[str, Any] = {
            'delete_bundles': [],
            'delete_search': [],
            'upsert_bundles': [],
            'upsert_search': [],
            'delete_years': [],
            'upsert_metas': [],
        }
        for sql, info in chunk:
            stmts.append(sql)
            for k, v in info.items():
                delta[k].append(v)
        _atomic_write_text(path, '\n'.join(stmts) + '\n')
        files.append(path)
        batch_deltas[fn] = delta

    cur: List[Tuple[str, Dict[str, Any]]] = []
    cur_bytes = 0
    for op in ordered_ops:
        s_bytes = len(op[0].encode('utf-8')) + 1
        if cur and (len(cur) >= batch_size or cur_bytes + s_bytes > max_file_bytes):
            _flush(cur)
            cur = [op]
            cur_bytes = s_bytes
        else:
            cur.append(op)
            cur_bytes += s_bytes
    if cur:
        _flush(cur)

    deltas_path = os.path.join(out_dir, 'batch_deltas.json')
    _atomic_write_json(deltas_path, batch_deltas)
    return files, batch_deltas


STATIC_NODE_COLS = [
    'fiscal_year',
    'node_id',
    'node_type',
    'label',
    'party_name',
    'color',
    'x',
    'y',
    'size',
    'total_in',
    'total_out',
    'total_volume',
    'lod_tier',
    'org_category',
    'is_fund_management_org',
    'is_diet_member_related_org',
    'law_clause',
    'prefecture',
    'occupation',
    'diet_member_id',
    'house',
    'source_pdf_name',
    'source_pdf_url',
    'report_uid',
    'has_report',
    'is_party_hq',
    'incumbency_status',
]

STATIC_EDGE_COLS = [
    'fiscal_year',
    'edge_id',
    'source_id',
    'target_id',
    'edge_type',
    'amount',
    'tx_count',
    'lod_tier',
    'category',
    'source_pdf_name',
    'source_pdf_url',
    'report_uid',
]

STATIC_SEARCH_COLS = [
    'node_id',
    'node_type',
    'label',
    'party_name',
    'color',
    'x',
    'y',
    'size',
    'total_in',
    'total_out',
    'total_volume',
    'lod_tier',
    'org_category',
    'is_fund_management_org',
    'is_diet_member_related_org',
    'law_clause',
    'prefecture',
    'occupation',
    'diet_member_id',
    'house',
    'has_report',
    'is_party_hq',
    'incumbency_status',
]

DEFAULT_MAX_STATIC_CHUNK_BYTES = 20 * 1024 * 1024
CLOUDFLARE_MAX_ASSET_BYTES = 25 * 1024 * 1024


def _json_utf8_bytes(payload: Any) -> int:
    return len(_dumps_compact_bytes(payload))


def _split_rows_by_utf8_budget(rows: Sequence[Any], row_budget: int) -> List[List[Any]]:
    """シリアライズ後の UTF-8 バイト長が row_budget 以下になるよう配列チャンクへ分割する。"""
    if not rows:
        return []
    budget = max(1, int(row_budget))
    chunks: List[List[Any]] = []
    current: List[Any] = []
    current_bytes = 2  # '[]'
    for row in rows:
        item_bytes = _json_utf8_bytes(row)
        added = item_bytes + (1 if current else 0)
        if current and current_bytes + added > budget:
            chunks.append(current)
            current = [row]
            current_bytes = 2 + item_bytes
        else:
            current.append(row)
            current_bytes += added
    if current:
        chunks.append(current)
    return chunks


TILE_LEVEL_SPECS: List[Tuple[int, int, int, int, float]] = [
    # (z, lod_tier, cols, rows, max_ratio)
    (1, 2, 4, 8, 0.28),
    (2, 3, 8, 24, 0.075),
]


def _atomic_write_json(path: str, payload: Any) -> int:
    """UTF-8 JSONを一時ファイル経由でアトミックに書き出し（同一内容時はスキップ）、ファイルサイズ(bytes)を返す。"""
    raw = _dumps_compact_bytes(payload)
    size_bytes, _changed = _atomic_write_bytes_if_changed(path, raw)
    return size_bytes


MECE_CATEGORY_ORDER = ('政党', '政治資金団体', '政党の支部', 'その他の政治団体')
DIFF_BUCKET_SPECS: Tuple[Tuple[str, Optional[int]], ...] = (
    ('10万円未満', 100_000),
    ('10万〜100万円', 1_000_000),
    ('100万〜1,000万円', 10_000_000),
    ('1,000万〜1億円', 100_000_000),
    ('1億円以上', None),
)


def _round_pct(part: int, total: int) -> float:
    return round((part / total) * 100.0, 1) if total > 0 else 0.0


def build_donor_analytics_for_year(
    conn: sqlite3.Connection,
    fiscal_year: str,
    palette_colors: Optional[Dict[str, str]] = None,
    anonymize_individuals: bool = True,
) -> Dict[str, Any]:
    """Build privacy-safe donor analytics JSON payload for a fiscal year.

    Personal names (`n`) and detailed addresses are intentionally omitted so
    public and local payloads share the exact same anonymized analytical schema.
    """
    conn.row_factory = sqlite3.Row
    fy = str(fiscal_year or '').strip()
    redirect_map, _ = _load_entity_resolution_maps(conn)

    # Party metadata (use real graph node_id only for real parties)
    party_cols = _table_columns(conn, 'parties')
    full_col = 'official_name' if 'official_name' in party_cols else ("full_name" if "full_name" in party_cols else None)
    has_color = 'color_hex' in party_cols
    p_select = ['unique_entity_id', 'party_name']
    if full_col:
        p_select.append(f'{full_col} AS official_name')
    if has_color:
        p_select.append('color_hex')
    parties_meta: List[Dict[str, Any]] = []
    party_color_map: Dict[str, str] = dict(palette_colors or {})
    for pr in conn.execute(f"SELECT {', '.join(p_select)} FROM parties ORDER BY party_name").fetchall():
        pname = str(pr['party_name'] or '').strip()
        if not pname:
            continue
        official = str(pr['official_name'] or '').strip() if full_col else pname
        c_hex = (str(pr['color_hex'] or '').strip() if has_color else '') or party_color_map.get(pname, '#64748B')
        party_color_map[pname] = c_hex
        raw_uid = str(pr['unique_entity_id'] or '').strip()
        resolved_uid = _resolve_eid(raw_uid, redirect_map) if (raw_uid and _is_real_party(pname)) else ''
        parties_meta.append({
            'name': pname,
            'official_name': official or pname,
            'node_id': resolved_uid,
            'color': c_hex,
        })

    # Politician metadata
    pol_cols = _table_columns(conn, 'politicians')
    house_col = 'house' if 'house' in pol_cols else "'' AS house"
    const_col = 'constituency' if 'constituency' in pol_cols else "'' AS constituency"
    members_meta: List[Dict[str, Any]] = []
    for mr in conn.execute(
        f"""
        SELECT unique_entity_id, diet_member_id, name, party, {house_col}, {const_col}
        FROM politicians
        WHERE COALESCE(diet_member_id, '') != ''
        ORDER BY CAST(diet_member_id AS INTEGER), diet_member_id
        """
    ).fetchall():
        raw_uid = str(mr['unique_entity_id'] or '').strip()
        resolved_uid = _resolve_eid(raw_uid, redirect_map) if raw_uid else ''
        members_meta.append({
            'id': str(mr['diet_member_id']).strip(),
            'node_id': resolved_uid,
            'name': str(mr['name'] or '').strip(),
            'party': str(mr['party'] or '').strip(),
            'house': str(mr['house'] or '').strip(),
            'constituency': str(mr['constituency'] or '').strip(),
        })

    # Fiscal year label
    fy_row = conn.execute(
        "SELECT fiscal_year_label FROM reports WHERE fiscal_year = ? AND COALESCE(fiscal_year_label, '') != '' LIMIT 1",
        (fy,),
    ).fetchone()
    fy_label = str(fy_row['fiscal_year_label']).strip() if fy_row else fy

    # Primary party resolution per organization (zero double-counting across parties)
    org_party_map: Dict[str, str] = {}
    if _table_columns(conn, 'org_party_links'):
        for row_pl in conn.execute(
            """
            SELECT opl.org_unique_entity_id, pt.party_name
            FROM org_party_links opl
            JOIN parties pt ON pt.unique_entity_id = opl.party_unique_entity_id
            WHERE COALESCE(pt.party_name, '') != ''
            """
        ).fetchall():
            oid = str(row_pl['org_unique_entity_id'] or '').strip()
            pname = str(row_pl['party_name'] or '').strip()
            if oid and pname and oid not in org_party_map:
                org_party_map[oid] = pname

    org_members_map: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    if _table_columns(conn, 'org_politician_links'):
        for row_mp in conn.execute(
            """
            SELECT DISTINCT opl.org_unique_entity_id, o.org_category, p.diet_member_id, p.party
            FROM org_politician_links opl
            JOIN organizations o ON o.unique_entity_id = opl.org_unique_entity_id
            JOIN politicians p ON p.unique_entity_id = opl.politician_unique_entity_id
            WHERE (opl.fiscal_year = ? OR opl.fiscal_year = '')
              AND COALESCE(p.diet_member_id, '') != ''
            """,
            (fy,),
        ).fetchall():
            oid = str(row_mp['org_unique_entity_id'] or '').strip()
            ocat = str(row_mp['org_category'] or '').strip()
            mid = str(row_mp['diet_member_id'] or '').strip()
            mparty = str(row_mp['party'] or '').strip()
            if oid and mparty and oid not in org_party_map:
                org_party_map[oid] = mparty
            # Exclude party HQ (org_category == '政党') from individual politician attribution
            if oid and mid and ocat != '政党':
                org_members_map[oid].append((mid, mparty))

    # Expanded party-wide donor scope:
    # 政党, 政党の支部, 政治資金団体, and 国会議員関係政治団体 (is_diet_member_related_org = 1)
    org_cols = _table_columns(conn, 'organizations')
    if 'is_diet_member_related_org' in org_cols:
        scope_clause = "(o.org_category IN ('政党', '政党の支部', '政治資金団体') OR o.is_diet_member_related_org = 1)"
    else:
        scope_clause = "o.org_category IN ('政党', '政党の支部', '政治資金団体')"

    rows = conn.execute(
        f"""
        SELECT
            l.donor_unique_entity_id AS donor_uid,
            l.donor_type,
            MAX(l.payer_prefecture) AS prefecture,
            MAX(l.occupation_category) AS occupation_category,
            o.unique_entity_id AS org_uid,
            SUM(l.amount) AS total_amount,
            COUNT(*) AS gift_count
        FROM income_lines l
        JOIN reports r ON r.report_uid = l.report_uid
        JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
        WHERE r.fiscal_year = ?
          AND l.is_other_aggregate = 0
          AND l.donor_unique_entity_id != ''
          AND l.amount > 0
          AND {scope_clause}
        GROUP BY l.donor_unique_entity_id, l.donor_type, o.unique_entity_id
        ORDER BY total_amount DESC, donor_uid ASC
        """,
        (fy,),
    ).fetchall()

    by_donor: Dict[str, Dict[str, Any]] = {}
    all_scope_orgs: set = set()
    for r in rows:
        duid = str(r['donor_uid'])
        dtype = str(r['donor_type'] or '個人').strip() or '個人'
        pref = str(r['prefecture'] or '').strip()
        occ = str(r['occupation_category'] or '').strip()
        oid = str(r['org_uid'] or '').strip()
        if oid:
            all_scope_orgs.add(oid)
        entry = by_donor.get(duid)
        if entry is None:
            entry = {
                'k': duid,
                't': dtype,
                'p': pref,
                'o': occ,
                'total': 0,
                'gifts': [],
            }
            by_donor[duid] = entry
        amt = int(r['total_amount'] or 0)
        entry['total'] += amt
        entry['gifts'].append({
            'oid': oid,
            'party': org_party_map.get(oid) or '無所属',
            'amt': amt,
            'cnt': int(r['gift_count'] or 1),
        })

    donors_list = sorted(by_donor.values(), key=lambda x: (-x['total'], x['k']))

    # Pre-aggregate all scopes x donor types so /donors loads in ~tens of ms with zero client row scans.
    DONOR_TYPES = ('all', '個人', '法人その他の団体', '政治団体')
    PREFECTURE_ORDER = (
        '北海道', '青森県', '岩手県', '宮城県', '秋田県', '山形県', '福島県',
        '茨城県', '栃木県', '群馬県', '埼玉県', '千葉県', '東京都', '神奈川県',
        '新潟県', '富山県', '石川県', '福井県', '山梨県', '長野県', '岐阜県',
        '静岡県', '愛知県', '三重県', '滋賀県', '京都府', '大阪府', '兵庫県',
        '奈良県', '和歌山県', '鳥取県', '島根県', '岡山県', '広島県', '山口県',
        '徳島県', '香川県', '愛媛県', '高知県', '福岡県', '佐賀県', '長崎県',
        '熊本県', '大分県', '宮崎県', '鹿児島県', '沖縄県', '全国', '総務省', '海外', '日本国外', '不明',
    )
    pref_rank = {name: idx for idx, name in enumerate(PREFECTURE_ORDER)}

    def _norm_pref(raw_pref: str) -> str:
        t = (raw_pref or '').strip()
        if not t:
            return '不明'
        if t == '総務省':
            return '全国'
        return t

    def _norm_occ(raw_occ: str, dtype: str) -> str:
        t = (raw_occ or '').strip()
        return t if t else ('不明' if dtype == '個人' else dtype)

    def _new_bucket() -> Dict[str, Any]:
        return {
            'uniqueCount': 0,
            'totalAmount': 0,
            'orgIds': set(),
            'memberIds': set(),
            'overallPartyCounts': defaultdict(int),
            'overallPartyAmounts': defaultdict(int),
            'occMap': {},
            'prefMap': {},
        }

    def _add_to_bucket(
        b: Dict[str, Any],
        matched_amt: int,
        oids: set,
        mids: set,
        donor_party_amt: Dict[str, int],
        occ_key: str,
        pref_key: str,
        include_party_breakdown: bool,
    ) -> None:
        b['uniqueCount'] += 1
        b['totalAmount'] += matched_amt
        b['orgIds'].update(oids)
        b['memberIds'].update(mids)
        if include_party_breakdown:
            primary_party = sorted(donor_party_amt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            b['overallPartyCounts'][primary_party] += 1
            for pk, pa in donor_party_amt.items():
                b['overallPartyAmounts'][pk] += pa
        else:
            primary_party = ''

        o_entry = b['occMap'].get(occ_key)
        if o_entry is None:
            o_entry = {'name': occ_key, 'count': 0, 'amount': 0}
            if include_party_breakdown:
                o_entry['byParty'] = defaultdict(int)
                o_entry['amountByParty'] = defaultdict(int)
            b['occMap'][occ_key] = o_entry
        o_entry['count'] += 1
        o_entry['amount'] += matched_amt
        if include_party_breakdown:
            o_entry['byParty'][primary_party] += 1
            for pk, pa in donor_party_amt.items():
                o_entry['amountByParty'][pk] += pa

        p_entry = b['prefMap'].get(pref_key)
        if p_entry is None:
            p_entry = {'name': pref_key, 'count': 0, 'amount': 0}
            if include_party_breakdown:
                p_entry['byParty'] = defaultdict(int)
                p_entry['amountByParty'] = defaultdict(int)
            b['prefMap'][pref_key] = p_entry
        p_entry['count'] += 1
        p_entry['amount'] += matched_amt
        if include_party_breakdown:
            p_entry['byParty'][primary_party] += 1
            for pk, pa in donor_party_amt.items():
                p_entry['amountByParty'][pk] += pa

    def _finalize_bucket(b: Dict[str, Any], include_party_breakdown: bool) -> Dict[str, Any]:
        u = b['uniqueCount']
        tot = b['totalAmount']
        avg = round(tot / u) if u > 0 else None

        def _fmt_list(raw_map: Dict[str, Any], use_pref_order: bool) -> List[Dict[str, Any]]:
            items = list(raw_map.values())
            if use_pref_order:
                items.sort(key=lambda x: (-x['count'], -x['amount'], pref_rank.get(x['name'], 999)))
            else:
                items.sort(key=lambda x: (-x['count'], -x['amount'], x['name']))
            out: List[Dict[str, Any]] = []
            for it in items:
                row: Dict[str, Any] = {
                    'name': it['name'],
                    'count': it['count'],
                    'amount': it['amount'],
                    'ratio': _round_pct(it['count'], u),
                    'amountRatio': _round_pct(it['amount'], tot),
                }
                if include_party_breakdown:
                    row['byParty'] = dict(it['byParty'])
                    row['amountByParty'] = dict(it['amountByParty'])
                out.append(row)
            return out

        result: Dict[str, Any] = {
            'uniqueCount': u,
            'totalAmount': tot,
            'avgAmount': avg,
            'orgCount': len(b['orgIds']),
            'memberCount': len(b['memberIds']),
            'occupations': _fmt_list(b['occMap'], False),
            'prefectures': _fmt_list(b['prefMap'], True),
        }
        if include_party_breakdown:
            result['partyOrder'] = [
                p for p, _ in sorted(b['overallPartyCounts'].items(), key=lambda kv: (-kv[1], kv[0]))
            ]
            result['partyOrderByAmount'] = [
                p for p, _ in sorted(b['overallPartyAmounts'].items(), key=lambda kv: (-kv[1], kv[0]))
            ]
        return result

    party_counts: Dict[str, int] = defaultdict(int)
    member_ids_with_donors_set: set = set()
    overall_buckets: Dict[str, Dict[str, Any]] = {dt: _new_bucket() for dt in DONOR_TYPES}
    party_buckets: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(lambda: {dt: _new_bucket() for dt in DONOR_TYPES})
    member_buckets: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(lambda: {dt: _new_bucket() for dt in DONOR_TYPES})

    # Party comparison buckets per donorType
    pc_buckets: Dict[str, Dict[str, Dict[str, Any]]] = {dt: {} for dt in DONOR_TYPES}

    for d in donors_list:
        dtype = d['t'] or '個人'
        occ_key = _norm_occ(d['o'], dtype)
        pref_key = _norm_pref(d['p'])
        gifts = d['gifts']

        donor_total = 0
        donor_oids: set = set()
        donor_mids: set = set()
        per_party_amt: Dict[str, int] = defaultdict(int)
        per_party_oids: Dict[str, set] = defaultdict(set)
        per_party_mids: Dict[str, set] = defaultdict(set)
        per_member_amt: Dict[str, int] = defaultdict(int)
        per_member_oids: Dict[str, set] = defaultdict(set)
        per_member_party: Dict[str, str] = {}

        for g in gifts:
            oid = str(g['oid'] or '')
            amt = int(g['amt'] or 0)
            if amt <= 0:
                continue
            pkey = g['party'] or '無所属'
            party_counts[pkey] += 1
            donor_total += amt
            if oid:
                donor_oids.add(oid)
                per_party_oids[pkey].add(oid)
            per_party_amt[pkey] += amt
            for mid, mparty in org_members_map.get(oid, ()):
                member_ids_with_donors_set.add(mid)
                donor_mids.add(mid)
                per_party_mids[pkey].add(mid)
                per_member_amt[mid] += amt
                if oid:
                    per_member_oids[mid].add(oid)
                per_member_party[mid] = mparty or pkey

        if donor_total <= 0:
            continue

        applicable_types = ('all', dtype) if dtype in ('個人', '法人その他の団体', '政治団体') else ('all',)

        for dt in applicable_types:
            _add_to_bucket(
                overall_buckets[dt], donor_total, donor_oids, donor_mids, per_party_amt, occ_key, pref_key, True
            )
            for pkey, pamt in per_party_amt.items():
                _add_to_bucket(
                    party_buckets[pkey][dt],
                    pamt,
                    per_party_oids[pkey],
                    per_party_mids[pkey],
                    {pkey: pamt},
                    occ_key,
                    pref_key,
                    False,
                )
                pcb_map = pc_buckets[dt]
                pcb = pcb_map.get(pkey)
                if pcb is None:
                    pcb = {
                        'party': pkey,
                        'uniqueCount': 0,
                        'totalAmount': 0,
                        'orgIds': set(),
                        'memberIds': set(),
                        'typeCounts': {'個人': 0, '法人その他の団体': 0, '政治団体': 0},
                        'typeAmounts': {'個人': 0, '法人その他の団体': 0, '政治団体': 0},
                        'occMap': {},
                        'prefMap': {},
                    }
                    pcb_map[pkey] = pcb
                pcb['uniqueCount'] += 1
                pcb['totalAmount'] += pamt
                pcb['orgIds'].update(per_party_oids[pkey])
                pcb['memberIds'].update(per_party_mids[pkey])
                tk = dtype if dtype in ('個人', '法人その他の団体', '政治団体') else '法人その他の団体'
                pcb['typeCounts'][tk] += 1
                pcb['typeAmounts'][tk] += pamt
                oc = pcb['occMap'].get(occ_key)
                if oc is None:
                    oc = {'count': 0, 'amount': 0}
                    pcb['occMap'][occ_key] = oc
                oc['count'] += 1
                oc['amount'] += pamt
                pf = pcb['prefMap'].get(pref_key)
                if pf is None:
                    pf = {'count': 0, 'amount': 0}
                    pcb['prefMap'][pref_key] = pf
                pf['count'] += 1
                pf['amount'] += pamt

            for mid, mamt in per_member_amt.items():
                mp = per_member_party[mid]
                _add_to_bucket(
                    member_buckets[mid][dt],
                    mamt,
                    per_member_oids[mid],
                    {mid},
                    {mp: mamt},
                    occ_key,
                    pref_key,
                    False,
                )

    def _top3_list(raw_map: Dict[str, Dict[str, int]], denom: int, by_amount: bool) -> List[Dict[str, Any]]:
        key_fn = (lambda kv: (-kv[1]['amount'], -kv[1]['count'], kv[0])) if by_amount else (
            lambda kv: (-kv[1]['count'], -kv[1]['amount'], kv[0])
        )
        out: List[Dict[str, Any]] = []
        for name, obj in sorted(raw_map.items(), key=key_fn)[:3]:
            val = obj['amount'] if by_amount else obj['count']
            out.append({
                'name': name,
                'count': obj['count'],
                'amount': obj['amount'],
                'value': val,
                'ratio': _round_pct(val, denom),
            })
        return out

    overall_out = {dt: _finalize_bucket(overall_buckets[dt], True) for dt in DONOR_TYPES}
    by_party_out: Dict[str, Dict[str, Any]] = {}
    for pname, dt_map in party_buckets.items():
        entry = {dt: _finalize_bucket(dt_map[dt], False) for dt in DONOR_TYPES if dt_map[dt]['uniqueCount'] > 0}
        if entry:
            by_party_out[pname] = entry

    by_member_out: Dict[str, Dict[str, Any]] = {}
    for mid, dt_map in member_buckets.items():
        entry = {dt: _finalize_bucket(dt_map[dt], False) for dt in DONOR_TYPES if dt_map[dt]['uniqueCount'] > 0}
        if entry:
            by_member_out[mid] = entry

    party_comparison_out: Dict[str, List[Dict[str, Any]]] = {}
    for dt in DONOR_TYPES:
        rows_pc: List[Dict[str, Any]] = []
        for pcb in pc_buckets[dt].values():
            u = pcb['uniqueCount']
            if u <= 0:
                continue
            tot = pcb['totalAmount']
            rows_pc.append({
                'party': pcb['party'],
                'uniqueCount': u,
                'totalAmount': tot,
                'avgAmount': round(tot / u),
                'orgCount': len(pcb['orgIds']),
                'memberCount': len(pcb['memberIds']),
                'typeCounts': pcb['typeCounts'],
                'typeAmounts': pcb['typeAmounts'],
                'topOccupationsByCount': _top3_list(pcb['occMap'], u, False),
                'topOccupationsByAmount': _top3_list(pcb['occMap'], tot, True),
                'topPrefecturesByCount': _top3_list(pcb['prefMap'], u, False),
                'topPrefecturesByAmount': _top3_list(pcb['prefMap'], tot, True),
            })
        rows_pc.sort(key=lambda r: (-r['totalAmount'], -r['uniqueCount'], r['party']))
        party_comparison_out[dt] = rows_pc

    return {
        'schema_version': 'preagg-v1',
        'fiscal_year': fy,
        'fiscal_year_label': fy_label,
        'anonymize_individuals': bool(anonymize_individuals),
        'donor_count': len(donors_list),
        'org_count': len(all_scope_orgs),
        'gift_row_count': len(rows),
        'privacy_note': '個人情報保護のため、詳細住所・寄附者氏名は公開データに含めず、都道府県と職業区分のみで集計しています。',
        'parties': parties_meta,
        'members': members_meta,
        'party_counts': dict(party_counts),
        'member_ids_with_donors': sorted(member_ids_with_donors_set, key=lambda x: (int(x) if x.isdigit() else 999999, x)),
        'overall': overall_out,
        'by_party': by_party_out,
        'by_member': by_member_out,
        'party_comparison': party_comparison_out,
    }


def _make_quality_row(label: str, total: int, adjusting: int, source_error: int = 0) -> Dict[str, Any]:
    matched = total - adjusting - source_error
    return {
        'label': label,
        'total': total,
        'matched': matched,
        'source_error': source_error,
        'adjusting': adjusting,
        'adjusting_rate': _round_pct(adjusting, total),
    }


def _bucket_label_for_diff(diff_amount: int) -> str:
    for label, upper in DIFF_BUCKET_SPECS:
        if upper is None or diff_amount < upper:
            return label
    return DIFF_BUCKET_SPECS[-1][0]


def build_dining_venues_for_year(
    conn: sqlite3.Connection,
    fiscal_year: str,
    palette_colors: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Read pure restaurant meeting/dining venues from public.db dining_venues table."""
    conn.row_factory = sqlite3.Row
    fy = fm_keys.fiscal_year_code(fiscal_year)
    fy_label = f'令和{int(fy[1:])}年' if fy.startswith('R') and fy[1:].isdigit() else fy
    venues: List[Dict[str, Any]] = []
    pref_set: set[str] = set()
    party_set: set[str] = set()
    geocoded_count = 0
    total_amount = 0
    total_tx_count = 0

    if _table_columns(conn, 'dining_venues'):
        rows = conn.execute(
            """
            SELECT venue_id, venue_name, prefecture, address, lat, lng,
                   org_count, tx_count, total_amount, avg_amount,
                   top_parties_json, top_orgs_json
            FROM dining_venues
            WHERE fiscal_year = ?
            ORDER BY org_count DESC, total_amount DESC, venue_id ASC
            """,
            (fy,),
        ).fetchall()
        for r in rows:
            pref = str(r['prefecture'] or '')
            if pref:
                pref_set.add(pref)
            try:
                top_parties = json.loads(r['top_parties_json'] or '[]')
            except Exception:
                top_parties = []
            try:
                top_orgs = json.loads(r['top_orgs_json'] or '[]')
            except Exception:
                top_orgs = []
            for tp in top_parties:
                pn = str((tp or {}).get('party') or '')
                if pn:
                    party_set.add(pn)
            lat = float(r['lat']) if r['lat'] is not None else None
            lng = float(r['lng']) if r['lng'] is not None else None
            if lat is not None and lng is not None:
                geocoded_count += 1
            amt = int(r['total_amount'] or 0)
            txc = int(r['tx_count'] or 0)
            total_amount += amt
            total_tx_count += txc
            venues.append({
                'venue_id': str(r['venue_id']),
                'venue_name': str(r['venue_name']),
                'prefecture': pref,
                'address': str(r['address'] or ''),
                'lat': lat,
                'lng': lng,
                'org_count': int(r['org_count'] or 0),
                'tx_count': txc,
                'total_amount': amt,
                'avg_amount': int(r['avg_amount'] or 0),
                'top_parties': top_parties,
                'top_orgs': top_orgs,
            })

    party_colors: Dict[str, str] = {}
    if palette_colors:
        for p in party_set:
            party_colors[p] = palette_colors.get(p, '#64748B')

    return {
        'fiscal_year': fy,
        'fiscal_year_label': fy_label,
        'generated_at': datetime.now(timezone.utc).astimezone().strftime('%Y/%m/%d %H:%M JST'),
        'summary': {
            'venue_count': len(venues),
            'geocoded_count': geocoded_count,
            'total_amount': total_amount,
            'total_tx_count': total_tx_count,
        },
        'prefectures': sorted(pref_set),
        'parties': sorted(party_set),
        'party_colors': party_colors,
        'venues': venues,
    }


def build_data_quality_for_year(
    conn: sqlite3.Connection,
    fiscal_year: str,
) -> Dict[str, Any]:
    """Compute deterministic data-quality metrics matching DetailPopup checkOrganizationBalance."""
    conn.row_factory = sqlite3.Row
    fy = str(fiscal_year or '').strip()
    rep_cols = _table_columns(conn, 'reports')
    vs_sql = "COALESCE(r.verified_status, '') AS verified_status" if 'verified_status' in rep_cols else "'' AS verified_status"
    sen_sql = "COALESCE(r.source_error_note, '') AS source_error_note" if 'source_error_note' in rep_cols else "'' AS source_error_note"
    pdf_url_sql = "COALESCE(r.pdf_url, '') AS pdf_url" if 'pdf_url' in rep_cols else "'' AS pdf_url"
    rows = conn.execute(
        f"""
        SELECT
            r.report_uid,
            r.fiscal_year_label,
            r.org_unique_entity_id,
            r.income_current_year,
            r.total_expense,
            r.dues_amount,
            r.donation_individual,
            r.donation_corp,
            r.donation_political_org,
            r.donation_anonymous,
            r.business_income_total,
            r.loan_income_total,
            r.grant_income_total,
            r.other_income_total,
            r.ordinary_expense_total,
            r.political_expense_total,
            o.org_name,
            o.org_category,
            o.law_clause,
            o.is_fund_management_org,
            o.is_diet_member_related_org,
            {vs_sql},
            {sen_sql},
            {pdf_url_sql}
        FROM reports r
        JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
        WHERE r.fiscal_year = ?
        """,
        (fy,),
    ).fetchall()

    fy_label = fy
    report_total = 0
    report_exact_match = 0
    report_source_error = 0
    source_error_items: List[Dict[str, Any]] = []

    org_state: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if fy_label == fy and str(r['fiscal_year_label'] or '').strip():
            fy_label = str(r['fiscal_year_label']).strip()
        report_total += 1
        inc_sum = (
            int(r['dues_amount'] or 0)
            + int(r['donation_individual'] or 0)
            + int(r['donation_corp'] or 0)
            + int(r['donation_political_org'] or 0)
            + int(r['donation_anonymous'] or 0)
            + int(r['business_income_total'] or 0)
            + int(r['loan_income_total'] or 0)
            + int(r['grant_income_total'] or 0)
            + int(r['other_income_total'] or 0)
        )
        exp_sum = int(r['ordinary_expense_total'] or 0) + int(r['political_expense_total'] or 0)
        inc_diff = abs(int(r['income_current_year'] or 0) - inc_sum)
        exp_diff = abs(int(r['total_expense'] or 0) - exp_sum)
        has_inc_mismatch = inc_diff > 0
        has_exp_mismatch = exp_diff > 0
        is_rep_source_error = (has_inc_mismatch or has_exp_mismatch) and str(r['verified_status'] or '') == 'source_error'
        if not has_inc_mismatch and not has_exp_mismatch:
            report_exact_match += 1
        elif is_rep_source_error:
            report_source_error += 1
            source_error_items.append({
                'report_uid': int(r['report_uid']),
                'org_id': str(r['org_unique_entity_id']),
                'org_name': str(r['org_name'] or ''),
                'org_category': str(r['org_category'] or '').strip() or '未分類',
                'diff_amount': max(inc_diff, exp_diff),
                'income_diff': inc_diff,
                'expense_diff': exp_diff,
                'note': str(r['source_error_note'] or ''),
                'pdf_url': str(r['pdf_url'] or ''),
            })

        oid = str(r['org_unique_entity_id'])
        st = org_state.get(oid)
        if st is None:
            st = {
                'org_category': str(r['org_category'] or '').strip() or '未分類',
                'law_clause': str(r['law_clause'] or '').strip() or '未設定',
                'is_fund': int(r['is_fund_management_org'] or 0) == 1,
                'is_diet': int(r['is_diet_member_related_org'] or 0) == 1,
                'has_inc': False,
                'has_exp': False,
                'has_source_error': False,
                'max_diff': 0,
            }
            org_state[oid] = st
        if is_rep_source_error:
            st['has_source_error'] = True
        else:
            if has_inc_mismatch:
                st['has_inc'] = True
            if has_exp_mismatch:
                st['has_exp'] = True
            cur_max = max(inc_diff, exp_diff)
            if cur_max > st['max_diff']:
                st['max_diff'] = cur_max

    org_total = len(org_state)
    org_adjusting = 0
    org_source_error = 0
    cat_counts: Dict[str, List[int]] = defaultdict(lambda: [0, 0, 0])
    flag_counts: Dict[str, List[int]] = {
        'fund_1': [0, 0, 0],
        'fund_0': [0, 0, 0],
        'diet_1': [0, 0, 0],
        'diet_0': [0, 0, 0],
    }
    cross_counts: Dict[Tuple[bool, bool], List[int]] = {
        (True, True): [0, 0, 0],
        (True, False): [0, 0, 0],
        (False, True): [0, 0, 0],
        (False, False): [0, 0, 0],
    }
    clause_counts: Dict[str, List[int]] = defaultdict(lambda: [0, 0, 0])
    mismatch_type = {'income_only': 0, 'expense_only': 0, 'both': 0}
    diff_buckets: Dict[str, int] = {lbl: 0 for lbl, _ in DIFF_BUCKET_SPECS}

    for st in org_state.values():
        is_adj = st['has_inc'] or st['has_exp']
        is_se = (not is_adj) and st['has_source_error']
        if is_adj:
            org_adjusting += 1
            if st['has_inc'] and st['has_exp']:
                mismatch_type['both'] += 1
            elif st['has_inc']:
                mismatch_type['income_only'] += 1
            else:
                mismatch_type['expense_only'] += 1
            diff_buckets[_bucket_label_for_diff(st['max_diff'])] += 1
        elif is_se:
            org_source_error += 1

        c_b = cat_counts[st['org_category']]
        c_b[0] += 1
        if is_adj:
            c_b[1] += 1
        elif is_se:
            c_b[2] += 1

        fk = 'fund_1' if st['is_fund'] else 'fund_0'
        dk = 'diet_1' if st['is_diet'] else 'diet_0'
        flag_counts[fk][0] += 1
        flag_counts[dk][0] += 1
        if is_adj:
            flag_counts[fk][1] += 1
            flag_counts[dk][1] += 1
        elif is_se:
            flag_counts[fk][2] += 1
            flag_counts[dk][2] += 1

        xb = cross_counts[(st['is_fund'], st['is_diet'])]
        xb[0] += 1
        if is_adj:
            xb[1] += 1
        elif is_se:
            xb[2] += 1

        if st['is_diet']:
            clb = clause_counts[st['law_clause']]
            clb[0] += 1
            if is_adj:
                clb[1] += 1
            elif is_se:
                clb[2] += 1

    ordered_cats = [c for c in MECE_CATEGORY_ORDER if c in cat_counts] + sorted(
        c for c in cat_counts if c not in MECE_CATEGORY_ORDER
    )
    by_category = [_make_quality_row(c, cat_counts[c][0], cat_counts[c][1], cat_counts[c][2]) for c in ordered_cats]

    by_flags = {
        'fund_management_1': _make_quality_row('資金管理団体（指定あり）', flag_counts['fund_1'][0], flag_counts['fund_1'][1], flag_counts['fund_1'][2]),
        'fund_management_0': _make_quality_row('資金管理団体（指定なし）', flag_counts['fund_0'][0], flag_counts['fund_0'][1], flag_counts['fund_0'][2]),
        'diet_related_1': _make_quality_row('国会議員関係政治団体（該当）', flag_counts['diet_1'][0], flag_counts['diet_1'][1], flag_counts['diet_1'][2]),
        'diet_related_0': _make_quality_row('国会議員関係政治団体（非該当）', flag_counts['diet_0'][0], flag_counts['diet_0'][1], flag_counts['diet_0'][2]),
    }

    cross_specs = (
        ((True, True), '資金管理団体 × 国会議員関係政治団体'),
        ((True, False), '資金管理団体 × 非国会議員関係'),
        ((False, True), '非資金管理 × 国会議員関係政治団体'),
        ((False, False), 'その他の一般団体'),
    )
    by_flag_cross = [
        _make_quality_row(label, cross_counts[key][0], cross_counts[key][1], cross_counts[key][2])
        for key, label in cross_specs
    ]

    by_law_clause = [
        _make_quality_row(clause, vals[0], vals[1], vals[2])
        for clause, vals in sorted(clause_counts.items(), key=lambda kv: (-kv[1][0], kv[0]))
    ]

    by_diff_bucket = [
        {
            'label': lbl,
            'count': diff_buckets[lbl],
            'share_rate': _round_pct(diff_buckets[lbl], org_adjusting),
        }
        for lbl, _ in DIFF_BUCKET_SPECS
    ]

    pdf_coverage: Optional[Dict[str, Any]] = None
    if _table_columns(conn, 'pdf_coverage') and _table_columns(conn, 'prefectures'):
        cov_rows = conn.execute(
            """
            SELECT c.pref_code, p.pref_name, c.total_pdf_count, c.digitized_pdf_count
            FROM pdf_coverage c
            JOIN prefectures p ON p.pref_code = c.pref_code
            WHERE c.fiscal_year = ?
            ORDER BY c.pref_code
            """,
            (fy,),
        ).fetchall()
        if cov_rows:
            total_pdfs = 0
            digitized_pdfs = 0
            by_pref: List[Dict[str, Any]] = []
            for cr in cov_rows:
                t_cnt = int(cr['total_pdf_count'] or 0)
                d_cnt = int(cr['digitized_pdf_count'] or 0)
                total_pdfs += t_cnt
                digitized_pdfs += d_cnt
                by_pref.append({
                    'pref_code': str(cr['pref_code']),
                    'pref_name': str(cr['pref_name']),
                    'total_pdfs': t_cnt,
                    'digitized_pdfs': d_cnt,
                    'digitized_rate': _round_pct(d_cnt, t_cnt),
                })
            pdf_coverage = {
                'total_pdfs': total_pdfs,
                'digitized_pdfs': digitized_pdfs,
                'digitized_rate': _round_pct(digitized_pdfs, total_pdfs),
                'by_prefecture': by_pref,
            }

    coverage_summary: Optional[Dict[str, Any]] = None
    coverage_by_category: List[Dict[str, Any]] = []
    coverage_by_attribute: List[Dict[str, Any]] = []
    coverage_by_prefecture: List[Dict[str, Any]] = []
    qcov_cols = _table_columns(conn, 'quality_org_coverage')
    if qcov_cols:
        se_qcov_sql = 'source_error_orgs' if 'source_error_orgs' in qcov_cols else '0 AS source_error_orgs'
        qcov_rows = conn.execute(
            f"""
            SELECT dimension, dim_key, dim_label, total_orgs, matched_orgs,
                   {se_qcov_sql}, adjusting_orgs, zero_excluded_orgs, undigitized_orgs
            FROM quality_org_coverage
            WHERE fiscal_year = ?
            ORDER BY dimension, sort_order, dim_key
            """,
            (fy,),
        ).fetchall()
        for qr in qcov_rows:
            tot = int(qr['total_orgs'] or 0)
            matched = int(qr['matched_orgs'] or 0)
            source_err = int(qr['source_error_orgs'] or 0)
            adjusting = int(qr['adjusting_orgs'] or 0)
            zero_ex = int(qr['zero_excluded_orgs'] or 0)
            undig = int(qr['undigitized_orgs'] or 0)
            digitized = matched + source_err + adjusting
            processed = digitized + zero_ex
            item = {
                'key': str(qr['dim_key']),
                'label': str(qr['dim_label']),
                'total_orgs': tot,
                'digitized_orgs': digitized,
                'matched_orgs': matched,
                'source_error_orgs': source_err,
                'adjusting_orgs': adjusting,
                'zero_excluded_orgs': zero_ex,
                'undigitized_orgs': undig,
                'processed_orgs': processed,
                'processed_rate': _round_pct(processed, tot),
            }
            dim = str(qr['dimension'])
            if dim == 'category':
                coverage_by_category.append(item)
            elif dim == 'attribute':
                coverage_by_attribute.append(item)
            elif dim == 'prefecture':
                coverage_by_prefecture.append(item)
        if coverage_by_category:
            tot_all = sum(r['total_orgs'] for r in coverage_by_category)
            m_all = sum(r['matched_orgs'] for r in coverage_by_category)
            se_all = sum(r['source_error_orgs'] for r in coverage_by_category)
            a_all = sum(r['adjusting_orgs'] for r in coverage_by_category)
            z_all = sum(r['zero_excluded_orgs'] for r in coverage_by_category)
            u_all = sum(r['undigitized_orgs'] for r in coverage_by_category)
            d_all = m_all + se_all + a_all
            p_all = d_all + z_all
            coverage_summary = {
                'key': 'all',
                'label': '合計',
                'total_orgs': tot_all,
                'digitized_orgs': d_all,
                'matched_orgs': m_all,
                'source_error_orgs': se_all,
                'adjusting_orgs': a_all,
                'zero_excluded_orgs': z_all,
                'undigitized_orgs': u_all,
                'processed_orgs': p_all,
                'processed_rate': _round_pct(p_all, tot_all),
            }

    priority_matrix: List[Dict[str, Any]] = []
    pm_cols = _table_columns(conn, 'quality_priority_matrix')
    if pm_cols:
        se_pm_sql = 'source_error_orgs' if 'source_error_orgs' in pm_cols else '0 AS source_error_orgs'
        aa_pm_sql = (
            'reconcil_account_asymmetry_pairs'
            if 'reconcil_account_asymmetry_pairs' in pm_cols
            else '0 AS reconcil_account_asymmetry_pairs'
        )
        ce_pm_sql = (
            'reconcil_cross_entity_pairs'
            if 'reconcil_cross_entity_pairs' in pm_cols
            else '0 AS reconcil_cross_entity_pairs'
        )
        undig_pm_sql = 'reconcil_undigitized' if 'reconcil_undigitized' in pm_cols else '0 AS reconcil_undigitized'
        ua_pm_sql = 'unlisted_actionable_orgs' if 'unlisted_actionable_orgs' in pm_cols else 'NULL AS unlisted_actionable_orgs'
        una_pm_sql = 'unlisted_non_actionable_orgs' if 'unlisted_non_actionable_orgs' in pm_cols else 'NULL AS unlisted_non_actionable_orgs'
        pm_rows = conn.execute(
            f"""
            SELECT priority_rank, attr_key, attr_label, is_known_only,
                   total_orgs, zero_excluded_orgs, undigitized_orgs, digitized_orgs,
                   matched_orgs, {se_pm_sql}, adjusting_orgs,
                   reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
                   reconcil_below_50k_pairs, {aa_pm_sql}, {ce_pm_sql},
                   reconcil_amount_mismatch, reconcil_omission_suspect,
                   {undig_pm_sql}, reconcil_counterparty_missing,
                   {ua_pm_sql}, {una_pm_sql}, phase_label
            FROM quality_priority_matrix
            WHERE fiscal_year = ?
            ORDER BY priority_rank
            """,
            (fy,),
        ).fetchall()
        for pr in pm_rows:
            tot = int(pr['total_orgs'] or 0)
            zero_ex_raw = pr['zero_excluded_orgs']
            zero_ex = int(zero_ex_raw) if zero_ex_raw is not None else None
            undig = int(pr['undigitized_orgs'] or 0)
            dig = int(pr['digitized_orgs'] or 0)
            mat = int(pr['matched_orgs'] or 0)
            se = int(pr['source_error_orgs'] or 0)
            adj = int(pr['adjusting_orgs'] or 0)
            cov_num = dig + (zero_ex if zero_ex is not None else 0)
            priority_matrix.append({
                'priority_rank': int(pr['priority_rank']),
                'key': str(pr['attr_key']),
                'label': str(pr['attr_label']),
                'is_known_only': int(pr['is_known_only'] or 0) == 1,
                'total_orgs': tot,
                'zero_excluded_orgs': zero_ex,
                'undigitized_orgs': undig,
                'coverage_rate': _round_pct(cov_num, tot),
                'digitized_orgs': dig,
                'matched_orgs': mat,
                'source_error_orgs': se,
                'adjusting_orgs': adj,
                'adjusting_rate': _round_pct(adj, dig),
                'reconcil_total_pairs': int(pr['reconcil_total_pairs'] or 0),
                'reconcil_matched_pairs': int(pr['reconcil_matched_pairs'] or 0),
                'reconcil_actionable_pairs': int(pr['reconcil_actionable_pairs'] or 0),
                'reconcil_below_50k_pairs': int(pr['reconcil_below_50k_pairs'] or 0),
                'reconcil_account_asymmetry_pairs': int(pr['reconcil_account_asymmetry_pairs'] or 0),
                'reconcil_cross_entity_pairs': int(pr['reconcil_cross_entity_pairs'] or 0),
                'reconcil_amount_mismatch': int(pr['reconcil_amount_mismatch'] or 0),
                'reconcil_omission_suspect': int(pr['reconcil_omission_suspect'] or 0),
                'reconcil_undigitized': int(pr['reconcil_undigitized'] or 0),
                'reconcil_counterparty_missing': int(pr['reconcil_counterparty_missing'] or 0),
                'unlisted_actionable_orgs': int(pr['unlisted_actionable_orgs']) if pr['unlisted_actionable_orgs'] is not None else None,
                'unlisted_non_actionable_orgs': int(pr['unlisted_non_actionable_orgs']) if pr['unlisted_non_actionable_orgs'] is not None else None,
                'phase_label': str(pr['phase_label'] or ''),
            })

    priority_matrix_history: List[Dict[str, Any]] = []
    pmh_cols = _table_columns(conn, 'quality_priority_matrix_history')
    if pmh_cols:
        se_pmh_sql = 'source_error_orgs' if 'source_error_orgs' in pmh_cols else '0 AS source_error_orgs'
        opt_pmh_cols = (
            'reconcil_below_50k_pairs',
            'reconcil_account_asymmetry_pairs',
            'reconcil_cross_entity_pairs',
            'reconcil_amount_mismatch',
            'reconcil_omission_suspect',
            'reconcil_undigitized',
            'reconcil_counterparty_missing',
            'unlisted_actionable_orgs',
            'unlisted_non_actionable_orgs',
        )
        opt_pmh_sql = ', '.join(
            col if col in pmh_cols else f'NULL AS {col}' for col in opt_pmh_cols
        )
        pmh_rows = conn.execute(
            f"""
            SELECT snapshot_order, snapshot_id, recorded_at, snapshot_label,
                   priority_rank, attr_key, attr_label,
                   total_orgs, zero_excluded_orgs, undigitized_orgs, coverage_rate,
                   digitized_orgs, matched_orgs, {se_pmh_sql}, adjusting_orgs, adjusting_rate,
                   reconcil_total_pairs, reconcil_matched_pairs, reconcil_actionable_pairs,
                   {opt_pmh_sql}
            FROM quality_priority_matrix_history
            WHERE fiscal_year = ?
            ORDER BY snapshot_order, priority_rank
            """,
            (fy,),
        ).fetchall()
        snap_map: Dict[str, Dict[str, Any]] = {}
        for hr in pmh_rows:
            sid = str(hr['snapshot_id'])
            snap = snap_map.get(sid)
            if snap is None:
                snap = {
                    'snapshot_id': sid,
                    'recorded_at': str(hr['recorded_at'] or ''),
                    'label': str(hr['snapshot_label'] or ''),
                    'rows': [],
                }
                snap_map[sid] = snap
                priority_matrix_history.append(snap)
            zero_ex_raw = hr['zero_excluded_orgs']
            row_item: Dict[str, Any] = {
                'priority_rank': int(hr['priority_rank']),
                'key': str(hr['attr_key']),
                'label': str(hr['attr_label']),
                'total_orgs': int(hr['total_orgs'] or 0),
                'zero_excluded_orgs': int(zero_ex_raw) if zero_ex_raw is not None else None,
                'undigitized_orgs': int(hr['undigitized_orgs'] or 0),
                'coverage_rate': round(float(hr['coverage_rate'] or 0.0), 1),
                'digitized_orgs': int(hr['digitized_orgs'] or 0),
                'matched_orgs': int(hr['matched_orgs'] or 0),
                'source_error_orgs': int(hr['source_error_orgs'] or 0),
                'adjusting_orgs': int(hr['adjusting_orgs'] or 0),
                'adjusting_rate': round(float(hr['adjusting_rate'] or 0.0), 1),
                'reconcil_total_pairs': int(hr['reconcil_total_pairs'] or 0),
                'reconcil_matched_pairs': int(hr['reconcil_matched_pairs'] or 0),
                'reconcil_actionable_pairs': int(hr['reconcil_actionable_pairs'] or 0),
            }
            for col in opt_pmh_cols:
                raw_v = hr[col]
                row_item[col] = int(raw_v) if raw_v is not None else None
            snap['rows'].append(row_item)

    mece_history: List[Dict[str, Any]] = []
    mh_cols = _table_columns(conn, 'quality_mece_history')
    if mh_cols:
        se_mh_sql = 'source_error' if 'source_error' in mh_cols else '0 AS source_error'
        mh_rows = conn.execute(
            f"""
            SELECT snapshot_order, snapshot_id, recorded_at, snapshot_label,
                   category_order, category_key, category_label, has_reconcil_split,
                   verified_full, matched_no_unmatch, matched_has_unmatch,
                   {se_mh_sql}, adjusting, zero_excluded, undigitized, total_orgs
            FROM quality_mece_history
            WHERE fiscal_year = ?
            ORDER BY snapshot_order, category_order
            """,
            (fy,),
        ).fetchall()
        msnap_map: Dict[str, Dict[str, Any]] = {}
        for mr in mh_rows:
            sid = str(mr['snapshot_id'])
            snap = msnap_map.get(sid)
            if snap is None:
                snap = {
                    'snapshot_id': sid,
                    'recorded_at': str(mr['recorded_at'] or ''),
                    'label': str(mr['snapshot_label'] or ''),
                    'rows': [],
                }
                msnap_map[sid] = snap
                mece_history.append(snap)
            snap['rows'].append({
                'category_order': int(mr['category_order']),
                'key': str(mr['category_key']),
                'label': str(mr['category_label']),
                'has_reconcil_split': int(mr['has_reconcil_split'] or 0) == 1,
                'verified_full': int(mr['verified_full'] or 0),
                'matched_no_unmatch': int(mr['matched_no_unmatch'] or 0),
                'matched_has_unmatch': int(mr['matched_has_unmatch'] or 0),
                'source_error': int(mr['source_error'] or 0),
                'adjusting': int(mr['adjusting'] or 0),
                'zero_excluded': int(mr['zero_excluded'] or 0),
                'undigitized': int(mr['undigitized'] or 0),
                'total_orgs': int(mr['total_orgs'] or 0),
            })

    org_matched = org_total - org_adjusting - org_source_error
    return {
        'fiscal_year': fy,
        'fiscal_year_label': fy_label,
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'summary': {
            'org_total': org_total,
            'org_matched': org_matched,
            'org_source_error': org_source_error,
            'org_source_error_rate': _round_pct(org_source_error, org_total),
            'org_adjusting': org_adjusting,
            'org_adjusting_rate': _round_pct(org_adjusting, org_total),
            'report_total': report_total,
            'report_exact_match': report_exact_match,
            'report_exact_match_rate': _round_pct(report_exact_match, report_total),
            'report_source_error': report_source_error,
        },
        'by_category': by_category,
        'by_flags': by_flags,
        'by_flag_cross': by_flag_cross,
        'by_law_clause': by_law_clause,
        'by_mismatch_type': mismatch_type,
        'by_diff_bucket': by_diff_bucket,
        'pdf_coverage': pdf_coverage,
        'coverage_summary': coverage_summary,
        'coverage_by_category': coverage_by_category,
        'coverage_by_attribute': coverage_by_attribute,
        'coverage_by_prefecture': coverage_by_prefecture,
        'priority_matrix': priority_matrix,
        'priority_matrix_history': priority_matrix_history,
        'mece_history': mece_history,
        'source_error_items': sorted(source_error_items, key=lambda x: (-x['diff_amount'], x['report_uid'])),
    }


def write_static_snapshots(
    metas: List[Dict[str, Any]],
    all_nodes: List[Dict[str, Any]],
    all_edges: List[Dict[str, Any]],
    static_dir: str,
    target: str,
    anonymize_individuals: bool,
    max_chunk_bytes: int = DEFAULT_MAX_STATIC_CHUNK_BYTES,
    search_rows: Optional[List[Dict[str, Any]]] = None,
    donor_analytics_by_fy: Optional[Dict[str, Dict[str, Any]]] = None,
    data_quality_by_fy: Optional[Dict[str, Dict[str, Any]]] = None,
    dining_venues_by_fy: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[str]:
    """Workers Static Assets 配信用の overview + 空間タイル JSON 群を差分出力する。"""
    os.makedirs(static_dir, exist_ok=True)

    written_files: List[Dict[str, Any]] = []
    written_paths: List[str] = []
    expected_abs_paths: set[str] = set()
    changed_count = 0
    skipped_count = 0

    def emit_json(rel_name: str, payload: Any, *, preencoded: Optional[bytes] = None) -> None:
        nonlocal changed_count, skipped_count
        out_path = os.path.join(static_dir, *rel_name.split('/'))
        raw = preencoded if preencoded is not None else _dumps_compact_bytes(payload)
        size_bytes = len(raw)
        if size_bytes >= CLOUDFLARE_MAX_ASSET_BYTES:
            raise RuntimeError(
                f'[FAIL-FAST] Static asset {rel_name} is {size_bytes:,} bytes '
                f'(>= {CLOUDFLARE_MAX_ASSET_BYTES:,} bytes Cloudflare limit)'
            )
        _sz, changed = _atomic_write_bytes_if_changed(out_path, raw)
        if changed:
            changed_count += 1
        else:
            skipped_count += 1
        expected_abs_paths.add(os.path.abspath(out_path))
        written_files.append({'name': rel_name, 'bytes': size_bytes})
        written_paths.append(out_path)

    def _emit_compact_graph_asset(
        rel_base: str,
        fy: str,
        lod_val: int,
        g_nodes: List[Dict[str, Any]],
        g_edges: List[Dict[str, Any]],
    ) -> List[str]:
        """1つのグラフJSONが max_chunk_bytes 超の場合は分割出力し、生成された相対ファイル名リストを返す。"""
        node_tuples = [[n[c] for c in STATIC_NODE_COLS] for n in g_nodes]
        edge_tuples = [[e[c] for c in STATIC_EDGE_COLS] for e in g_edges]
        full_graph = {
            'fiscal_year': fy,
            'lod': lod_val,
            'node_cols': STATIC_NODE_COLS,
            'nodes': node_tuples,
            'edge_cols': STATIC_EDGE_COLS,
            'edges': edge_tuples,
        }
        full_bytes = _dumps_compact_bytes(full_graph)
        if len(full_bytes) <= max_chunk_bytes:
            rel_fn = f'{rel_base}.json'
            emit_json(rel_fn, full_graph, preencoded=full_bytes)
            return [rel_fn]

        graph_overhead = _json_utf8_bytes({
            'fiscal_year': fy,
            'lod': lod_val,
            'node_cols': STATIC_NODE_COLS,
            'nodes': [],
            'edge_cols': STATIC_EDGE_COLS,
            'edges': [],
        })
        row_budget = max(1, max_chunk_bytes - graph_overhead)
        node_chunks = _split_rows_by_utf8_budget(node_tuples, row_budget)
        edge_chunks = _split_rows_by_utf8_budget(edge_tuples, row_budget)
        part_specs: List[Tuple[List[Any], List[Any]]] = (
            [(nc, []) for nc in node_chunks] + [([], ec) for ec in edge_chunks]
        )
        part_filenames: List[str] = []
        for idx, (pn, pe) in enumerate(part_specs, start=1):
            p_name = f'{rel_base}_p{idx}.json'
            emit_json(
                p_name,
                {
                    'fiscal_year': fy,
                    'lod': lod_val,
                    'node_cols': STATIC_NODE_COLS,
                    'nodes': pn,
                    'edge_cols': STATIC_EDGE_COLS,
                    'edges': pe,
                },
            )
            part_filenames.append(p_name)
        return part_filenames

    # 1. meta.json (GET /api/meta 互換)
    years_sorted = sorted(metas, key=lambda m: str(m['fiscal_year']), reverse=True)
    party_agg: Dict[Tuple[str, str], List[int]] = {}
    for n in all_nodes:
        if (
            n.get('node_type') in ('party', 'organization')
            and int(n.get('is_party_hq') or 0) == 0
            and int(n.get('has_report') or 0) == 1
            and _is_real_party(n.get('party_name'))
        ):
            key = (str(n['party_name']), str(n.get('color', '#64748B')))
            bucket = party_agg.get(key)
            vol = int(n.get('total_volume') or 0)
            if bucket is None:
                party_agg[key] = [1, vol]
            else:
                bucket[0] += 1
                bucket[1] += vol

    parties_list = [
        {
            'party_name': pname,
            'color': color,
            'node_count': counts[0],
            'volume': counts[1],
        }
        for (pname, color), counts in sorted(
            party_agg.items(),
            key=lambda kv: (-kv[1][1], kv[0][0]),
        )
    ]
    emit_json('meta.json', {'years': years_sorted, 'parties': parties_list})

    nodes_by_fy: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for n in all_nodes:
        if n.get('node_type') in ('other_income', 'other_expense'):
            continue
        nodes_by_fy[str(n['fiscal_year'])].append(n)

    edges_by_fy: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in all_edges:
        src = str(e.get('source_id') or '')
        tgt = str(e.get('target_id') or '')
        if src.endswith('#other_in') or tgt.endswith('#other_out'):
            continue
        edges_by_fy[str(e['fiscal_year'])].append(e)

    # 2. Per-year overview_{fy}.json (Tier 1) + spatial tiles_{fy}_index.json & tiles/{fy}/{z}/{tx}_{ty}.json
    for m in years_sorted:
        fy = str(m['fiscal_year'])
        fy_nodes = nodes_by_fy.get(fy, [])
        fy_edges = edges_by_fy.get(fy, [])
        fy_node_map: Dict[str, Dict[str, Any]] = {str(n['node_id']): n for n in fy_nodes}

        if fy_nodes:
            min_x = min(float(n['x']) - float(n['size']) for n in fy_nodes)
            max_x = max(float(n['x']) + float(n['size']) for n in fy_nodes)
            min_y = min(float(n['y']) - float(n['size']) for n in fy_nodes)
            max_y = max(float(n['y']) + float(n['size']) for n in fy_nodes)
        else:
            min_x, max_x, min_y, max_y = -1000.0, 1000.0, -1000.0, 1000.0
        if max_x <= min_x:
            max_x = min_x + 1.0
        if max_y <= min_y:
            max_y = min_y + 1.0
        bounds = {
            'min_x': round(min_x, 2),
            'max_x': round(max_x, 2),
            'min_y': round(min_y, 2),
            'max_y': round(max_y, 2),
        }

        # 2-A. overview_{fy}.json (lod_tier == 1)
        ov_nodes = sorted(
            (n for n in fy_nodes if int(n.get('lod_tier') or 3) == 1),
            key=lambda n: (-int(n.get('total_volume') or 0), str(n['node_id'])),
        )
        ov_edges = sorted(
            (e for e in fy_edges if int(e.get('lod_tier') or 3) == 1),
            key=lambda e: (-int(e.get('amount') or 0), str(e['edge_id'])),
        )
        ov_parts = _emit_compact_graph_asset(f'overview_{fy}', fy, 1, ov_nodes, ov_edges)
        if len(ov_parts) > 1:
            emit_json(f'overview_{fy}.json', {'fiscal_year': fy, 'lod': 1, 'chunks': ov_parts})

        # 2-B. Spatial tiles (z=1: Tier 2 4x4, z=2: Tier 3 8x8)
        levels_meta: List[Dict[str, Any]] = []
        span_x = bounds['max_x'] - bounds['min_x']
        span_y = bounds['max_y'] - bounds['min_y']

        for z, target_lod, cols, rows, max_ratio in TILE_LEVEL_SPECS:
            cell_w = span_x / cols
            cell_h = span_y / rows

            def _cell_of(nid: str) -> Optional[Tuple[int, int]]:
                nd = fy_node_map.get(nid)
                if nd is None:
                    return None
                tx = min(cols - 1, max(0, int((float(nd['x']) - bounds['min_x']) / span_x * cols)))
                ty = min(rows - 1, max(0, int((float(nd['y']) - bounds['min_y']) / span_y * rows)))
                return (tx, ty)

            tile_primary_ids: Dict[Tuple[int, int], set[str]] = defaultdict(set)
            for n in fy_nodes:
                if int(n.get('lod_tier') or 3) == target_lod:
                    cid = _cell_of(str(n['node_id']))
                    if cid is not None:
                        tile_primary_ids[cid].add(str(n['node_id']))

            tile_edges_map: Dict[Tuple[int, int], Dict[str, Dict[str, Any]]] = defaultdict(dict)
            for e in fy_edges:
                if int(e.get('lod_tier') or 3) != target_lod:
                    continue
                src = str(e['source_id'])
                tgt = str(e['target_id'])
                eid = str(e['edge_id'])
                src_nd = fy_node_map.get(src)
                tgt_nd = fy_node_map.get(tgt)
                attached = False
                if src_nd is not None and int(src_nd.get('lod_tier') or 3) == target_lod:
                    c_src = _cell_of(src)
                    if c_src is not None:
                        tile_edges_map[c_src][eid] = e
                        attached = True
                if tgt_nd is not None and int(tgt_nd.get('lod_tier') or 3) == target_lod:
                    c_tgt = _cell_of(tgt)
                    if c_tgt is not None:
                        tile_edges_map[c_tgt][eid] = e
                        attached = True
                if not attached:
                    c_fb = _cell_of(src) or _cell_of(tgt)
                    if c_fb is not None:
                        tile_edges_map[c_fb][eid] = e

            all_tile_keys = sorted(set(tile_primary_ids.keys()) | set(tile_edges_map.keys()))
            level_tiles: List[Dict[str, Any]] = []
            for tx, ty in all_tile_keys:
                nids = set(tile_primary_ids.get((tx, ty), set()))
                t_edges = sorted(
                    tile_edges_map.get((tx, ty), {}).values(),
                    key=lambda e: (-int(e.get('amount') or 0), str(e['edge_id'])),
                )
                # Self-contained tile anchors: include non-Tier-1 endpoints so cross-tile edges always draw
                for e in t_edges:
                    for ep in (str(e['source_id']), str(e['target_id'])):
                        ep_nd = fy_node_map.get(ep)
                        if ep_nd is not None and int(ep_nd.get('lod_tier') or 3) != 1:
                            nids.add(ep)
                t_nodes = sorted(
                    (fy_node_map[nid] for nid in nids if nid in fy_node_map),
                    key=lambda n: (-int(n.get('total_volume') or 0), str(n['node_id'])),
                )
                if not t_nodes and not t_edges:
                    continue

                rel_base = f'tiles/{fy}/{z}/{tx}_{ty}'
                t_files = _emit_compact_graph_asset(rel_base, fy, target_lod, t_nodes, t_edges)
                level_tiles.append({
                    'key': f'{z}:{tx}_{ty}',
                    'tx': tx,
                    'ty': ty,
                    'min_x': round(bounds['min_x'] + tx * cell_w, 2),
                    'max_x': round(bounds['min_x'] + (tx + 1) * cell_w, 2),
                    'min_y': round(bounds['min_y'] + ty * cell_h, 2),
                    'max_y': round(bounds['min_y'] + (ty + 1) * cell_h, 2),
                    'files': t_files,
                    'node_count': len(t_nodes),
                    'edge_count': len(t_edges),
                })

            levels_meta.append({
                'z': z,
                'lod': target_lod,
                'cols': cols,
                'rows': rows,
                'max_ratio': max_ratio,
                'tiles': level_tiles,
            })

        emit_json(
            f'tiles_{fy}_index.json',
            {
                'fiscal_year': fy,
                'bounds': bounds,
                'levels': levels_meta,
            },
        )

    search_rows_by_fy: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    if search_rows is not None:
        for sr in search_rows:
            search_rows_by_fy[str(sr['fiscal_year'])].append(sr)

    def _emit_compact_search_asset(fy: str, s_rows: Sequence[Dict[str, Any]]) -> None:
        """search_index_{fy}.json（20 MiB 超過時は _p1.. に自動分割）を書き出す。"""
        tuples = [[r.get(c) for c in STATIC_SEARCH_COLS] for r in s_rows]
        full_payload = {
            'fiscal_year': fy,
            'node_cols': STATIC_SEARCH_COLS,
            'nodes': tuples,
        }
        full_bytes = _dumps_compact_bytes(full_payload)
        if len(full_bytes) <= max_chunk_bytes:
            emit_json(f'search_index_{fy}.json', full_payload, preencoded=full_bytes)
            return

        overhead = _json_utf8_bytes({
            'fiscal_year': fy,
            'node_cols': STATIC_SEARCH_COLS,
            'nodes': [],
        })
        row_budget = max(1, max_chunk_bytes - overhead)
        chunks = _split_rows_by_utf8_budget(tuples, row_budget)
        part_filenames: List[str] = []
        for idx, chunk_rows in enumerate(chunks, start=1):
            p_name = f'search_index_{fy}_p{idx}.json'
            emit_json(
                p_name,
                {
                    'fiscal_year': fy,
                    'node_cols': STATIC_SEARCH_COLS,
                    'nodes': chunk_rows,
                },
            )
            part_filenames.append(p_name)
        emit_json(f'search_index_{fy}.json', {'fiscal_year': fy, 'chunks': part_filenames})

    # 3. search_index_{fy}.json (クライアント内即時検索インデックス)
    for m in years_sorted:
        fy = str(m['fiscal_year'])
        if search_rows is not None:
            fy_search_rows = sorted(
                search_rows_by_fy.get(fy, []),
                key=lambda r: (int(r.get('neg_volume') or 0), str(r['node_id'])),
            )
        else:
            fy_nodes = nodes_by_fy.get(fy, [])
            fy_edges = edges_by_fy.get(fy, [])
            deg_map: Dict[str, int] = defaultdict(int)
            if target == 'public':
                for e in fy_edges:
                    s = str(e.get('source_id') or '')
                    t = str(e.get('target_id') or '')
                    if s.endswith('#other_in') or t.endswith('#other_out'):
                        continue
                    deg_map[s] += 1
                    if t != s:
                        deg_map[t] += 1
            fy_search_rows = []
            for n in sorted(
                fy_nodes,
                key=lambda item: (-int(item.get('total_volume') or 0), str(item['node_id'])),
            ):
                ntype = str(n.get('node_type') or '')
                if ntype in ('other_income', 'other_expense'):
                    continue
                nid = str(n['node_id'])
                vol = int(n.get('total_volume') or 0)
                if target == 'public':
                    if ntype == 'individual':
                        continue
                    if ntype == 'corp' and deg_map.get(nid, 0) < 2 and vol < PUBLIC_CORP_SEARCH_MIN_VOLUME:
                        continue
                fy_search_rows.append(n)
        _emit_compact_search_asset(fy, fy_search_rows)

    # 3.5. donor_analytics_{fy}.json & data_quality_{fy}.json
    for m in years_sorted:
        fy = str(m['fiscal_year'])
        if donor_analytics_by_fy and fy in donor_analytics_by_fy:
            emit_json(f'donor_analytics_{fy}.json', donor_analytics_by_fy[fy])
        if data_quality_by_fy and fy in data_quality_by_fy:
            emit_json(f'data_quality_{fy}.json', data_quality_by_fy[fy])
        if dining_venues_by_fy and fy in dining_venues_by_fy:
            emit_json(f'venues_{fy}.json', dining_venues_by_fy[fy])

    # 4. manifest.json
    emit_json(
        'manifest.json',
        {
            'target': target,
            'anonymize_individuals': anonymize_individuals,
            'architecture': 'hybrid-tiles-compact-d1',
            'years': [str(m['fiscal_year']) for m in years_sorted],
            'files': written_files,
        },
    )

    # 5. Sweep stale JSON files and empty subdirectories under tiles/
    removed_count = 0
    for fn in os.listdir(static_dir):
        full = os.path.join(static_dir, fn)
        if (fn.endswith('.json') or fn.endswith('.json.tmp')) and os.path.isfile(full):
            if os.path.abspath(full) not in expected_abs_paths:
                _remove_tree_safe(full)
                removed_count += 1
    tiles_dir = os.path.join(static_dir, 'tiles')
    if os.path.isdir(tiles_dir):
        for root, dirs, files in os.walk(tiles_dir, topdown=False):
            for fn in files:
                fp = os.path.join(root, fn)
                if os.path.abspath(fp) not in expected_abs_paths:
                    _remove_tree_safe(fp)
                    removed_count += 1
            for dn in dirs:
                dp = os.path.join(root, dn)
                try:
                    if not os.listdir(dp):
                        os.rmdir(dp)
                except OSError:
                    pass
    if skipped_count or removed_count:
        print(
            f'[STATIC][DIFF] changed={changed_count}, skipped={skipped_count}, removed={removed_count} ({static_dir})'
        )
    return written_paths


_EXPENSE_PURPOSE_PAREN_RE = re.compile(r'^([^（]+?)（(.+?)( ほか\d+件)?）$')


def anonymize_graph_for_public_stage(
    all_nodes: Sequence[Dict[str, Any]],
    all_edges: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Derive public-anonymized node/edge copies in memory from an already-laid-out local graph."""
    indiv_names_by_nid: Dict[str, str] = {}
    pub_nodes: List[Dict[str, Any]] = []
    for n in all_nodes:
        if n.get('node_type') == 'individual':
            nid = str(n['node_id'])
            raw_lbl = str(n.get('label') or '').strip()
            if raw_lbl and not raw_lbl.startswith('個人（'):
                indiv_names_by_nid[nid] = raw_lbl
            pref = str(n.get('prefecture') or '不明').strip() or '不明'
            occ = str(n.get('occupation') or '').strip()
            anon_lbl = f'個人（{pref}・{occ}）' if occ else f'個人（{pref}）'
            nc = dict(n)
            nc['label'] = anon_lbl
            pub_nodes.append(nc)
        else:
            pub_nodes.append(n)

    pub_edges: List[Dict[str, Any]] = []
    for e in all_edges:
        tgt_id = str(e.get('target_id') or '')
        cat = str(e.get('category') or '')
        if e.get('edge_type') == 'expense' and tgt_id in indiv_names_by_nid and '（' in cat:
            m = _EXPENSE_PURPOSE_PAREN_RE.match(cat)
            if m:
                base_cat, raw_purp, suffix = m.group(1), m.group(2), m.group(3) or ''
                scrubbed = _clean_expense_purpose(
                    raw_purp,
                    payee_names=[indiv_names_by_nid[tgt_id]],
                    anonymize_person=True,
                )
                ec = dict(e)
                ec['category'] = f'{base_cat}（{scrubbed}{suffix}）' if scrubbed else base_cat
                pub_edges.append(ec)
                continue
        pub_edges.append(e)

    return pub_nodes, pub_edges


def main():
    parser = argparse.ArgumentParser(description='Giin公開DBからFundMesh D1用SQLバッチ・静的スナップショットを生成')
    parser.add_argument(
        '--giin-dir',
        default=None,
        help='Giin（データ基盤）ディレクトリパス（未指定時は環境変数 GIIN_DIR、モノレポ親ディレクトリ、または兄弟フォルダ ../Giin）',
    )
    parser.add_argument('--db', default=None, help='Data Platform 公開SQLite DBパス（未指定時は <giin-dir>/data/political_funds_public.db）')
    parser.add_argument('--target', choices=['local', 'public'], default='public', help='出力ターゲット (local=実名, public=全個人匿名)')
    parser.add_argument('--out-dir', default=None, help='SQLバッチ出力先ディレクトリ')
    parser.add_argument('--static-dir', default=None, help='静的JSONスナップショット出力先ディレクトリ（未指定時は public/data）')
    parser.add_argument('--static-only', action='store_true', help='SQLバッチを生成せず静的JSONスナップショットのみ出力する')
    parser.add_argument(
        '--verify-public-stage',
        action='store_true',
        help='--target local 実行時に同一レイアウトを再利用して一時ステージングへ公開匿名JSONを出力し verify_public_assets を実行する',
    )
    parser.add_argument('--diff', action='store_true', help='d1_ledger.sqlite と比較して差分 SQL バッチのみ出力する')
    parser.add_argument('--auto-diff', action='store_true', help='台帳（local時はSQLiteも）存在時は自動的に差分モード、不在時はフルモードで実行する')
    parser.add_argument('--direct-local-sqlite', action='store_true', help='--target local 専用: SQL バッチ生成を省略し Miniflare SQLite へ直接 executemany() 投入する')
    parser.add_argument('--reuse-layout', action='store_true', help='--target local 専用: 既存 Miniflare SQLite のノード座標を再利用して差分率を極小化する')
    parser.add_argument('--ledger', default=None, help='D1 ハッシュ台帳 SQLite パス (既定: migrations/d1_ledger.sqlite)')
    parser.add_argument('--years', default='R7', help='対象年度カンマ区切り')
    args = parser.parse_args()

    if args.direct_local_sqlite and args.target != 'local':
        print('[ERROR] --direct-local-sqlite is only allowed with --target local.', file=sys.stderr)
        sys.exit(1)
    if args.reuse_layout and args.target != 'local':
        print('[ERROR] --reuse-layout is only allowed with --target local.', file=sys.stderr)
        sys.exit(1)

    db_path = resolve_public_db_path(args.giin_dir, args.db)
    if not os.path.exists(db_path):
        print(
            f'[エラー] 公開DBが見つかりません: {db_path}\n'
            '環境変数 GIIN_DIR、--giin-dir、または --db で正しいパスを指定してください。',
            file=sys.stderr,
        )
        sys.exit(1)

    anonymize_individuals = args.target == 'public'
    ledger_path = args.ledger or d1_ledger.default_ledger_path(args.target)
    local_sqlite_path: Optional[str] = None
    if args.target == 'local' and (args.direct_local_sqlite or args.reuse_layout or args.auto_diff):
        import seed_d1 as _seed_d1_mod
        local_sqlite_path = _seed_d1_mod._find_wrangler_local_sqlite(BASE_DIR)

    if args.direct_local_sqlite and not local_sqlite_path:
        print(
            '[ERROR] --direct-local-sqlite requires an existing local Miniflare D1 SQLite database. '
            'Run a full seed first.',
            file=sys.stderr,
        )
        sys.exit(1)

    use_diff = bool(args.diff)
    if args.auto_diff and not use_diff:
        has_ledger = os.path.exists(ledger_path)
        has_local_db = True if args.target != 'local' else (local_sqlite_path is not None)
        if has_ledger and has_local_db:
            use_diff = True
            print(f'[AUTO-DIFF] 台帳検出のため差分モードで実行します ({ledger_path})')
        else:
            print(
                f'[AUTO-DIFF] 初回フルモードで実行します (ledger={has_ledger}, local_sqlite={has_local_db})'
            )

    default_batch_sub = f'seed_batches_{args.target}_diff' if use_diff else f'seed_batches_{args.target}'
    out_dir = args.out_dir or os.path.join(BASE_DIR, 'migrations', default_batch_sub)
    static_dir = args.static_dir or os.path.join(BASE_DIR, 'public', 'data')

    if args.target == 'local' and use_diff and local_sqlite_path and os.path.exists(ledger_path):
        d1_ledger.ensure_local_ledger_v2_from_sqlite(ledger_path, local_sqlite_path, target=args.target)

    def _open_ro_conn() -> sqlite3.Connection:
        try:
            c = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
        except sqlite3.Error:
            c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        return c

    conn = _open_ro_conn()
    metas, all_nodes, all_edges = [], [], []
    donor_analytics_by_fy: Dict[str, Dict[str, Any]] = {}
    data_quality_by_fy: Dict[str, Dict[str, Any]] = {}
    dining_venues_by_fy: Dict[str, Dict[str, Any]] = {}
    redirects: Dict[str, str] = {}
    try:
        palette_colors = load_party_colors_from_db(conn)
        for fy in [y.strip() for y in args.years.split(',') if y.strip()]:
            reuse_coords: Optional[Dict[str, Tuple[float, float]]] = None
            if args.reuse_layout and local_sqlite_path:
                reuse_coords = load_existing_layout_from_sqlite(
                    local_sqlite_path,
                    fy,
                    ledger_path=ledger_path,
                )
                if reuse_coords:
                    print(f'[{fy}][REUSE-LAYOUT] cached_coords={len(reuse_coords):,}')

            def _run_graph() -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
                c = _open_ro_conn()
                try:
                    return build_graph_for_year(
                        c,
                        fy,
                        anonymize_individuals=anonymize_individuals,
                        palette_colors=palette_colors,
                        reuse_layout_coords=reuse_coords,
                    )
                finally:
                    c.close()

            def _run_donors() -> Dict[str, Any]:
                c = _open_ro_conn()
                try:
                    return build_donor_analytics_for_year(
                        c, fy, palette_colors=palette_colors, anonymize_individuals=anonymize_individuals
                    )
                finally:
                    c.close()

            def _run_quality() -> Dict[str, Any]:
                c = _open_ro_conn()
                try:
                    return build_data_quality_for_year(c, fy)
                finally:
                    c.close()

            def _run_venues() -> Dict[str, Any]:
                c = _open_ro_conn()
                try:
                    return build_dining_venues_for_year(c, fy, palette_colors=palette_colors)
                finally:
                    c.close()

            with ThreadPoolExecutor(max_workers=4) as pool:
                fut_graph = pool.submit(_run_graph)
                fut_donors = pool.submit(_run_donors)
                fut_quality = pool.submit(_run_quality)
                fut_venues = pool.submit(_run_venues)
                meta, nodes, edges = fut_graph.result()
                donor_analytics_by_fy[fy] = fut_donors.result()
                data_quality_by_fy[fy] = fut_quality.result()
                dining_venues_by_fy[fy] = fut_venues.result()

            metas.append(meta)
            all_nodes.extend(nodes)
            all_edges.extend(edges)
            print(f'[{fy}][{args.target}] orgs={meta["org_count"]}, nodes={meta["node_count"]}, edges={meta["edge_count"]}, inc={meta["total_income"]:,}, exp={meta["total_expense"]:,}')
        if use_diff:
            redirects, _ = _load_entity_resolution_maps(conn)
    finally:
        conn.close()

    sql_count = 0
    search_rows: Optional[List[Dict[str, Any]]] = None
    if not args.static_only:
        search_rows, bundle_rows = build_compact_d1_records(
            all_nodes,
            all_edges,
            target=args.target,
        )
        manifest_payload: Dict[str, Any]
        if use_diff:
            diff_plan = d1_ledger.compute_diff(
                ledger_path,
                metas,
                search_rows,
                bundle_rows,
                redirects=redirects,
            )
            summary = diff_plan['summary']
            if args.direct_local_sqlite and local_sqlite_path:
                import seed_d1 as _seed_d1_mod
                direct_res = _seed_d1_mod.apply_direct_local_sqlite(
                    local_sqlite_path,
                    metas=metas,
                    search_rows=search_rows,
                    bundle_rows=bundle_rows,
                    diff_plan=diff_plan,
                    ledger_path=ledger_path,
                    target=args.target,
                )
                print(
                    f'[DIFF][DIRECT] upsert_bundles={summary["upsert_bundles"]:,}, delete_bundles={summary["delete_bundles"]:,}, '
                    f'upsert_search={summary["upsert_search"]:,}, delete_search={summary["delete_search"]:,} '
                    f'(redirects={summary["redirect_deleted_nodes"]:,}), upsert_metas={summary["upsert_metas"]:,}, '
                    f'applied={direct_res["applied_rows"]:,}'
                )
                manifest_payload = {
                    'mode': 'direct-diff',
                    'schema_version': 'compact-v2',
                    'target': args.target,
                    'anonymize_individuals': anonymize_individuals,
                    'years': [m['fiscal_year'] for m in metas],
                    'search_count': len(search_rows),
                    'bundle_count': len(bundle_rows),
                    'batch_count': 0,
                    'diff_summary': summary,
                }
            else:
                files, _deltas = write_diff_sql_batches(diff_plan, out_dir)
                sql_count = len(files)
                print(
                    f'[DIFF] upsert_bundles={summary["upsert_bundles"]:,}, delete_bundles={summary["delete_bundles"]:,}, '
                    f'upsert_search={summary["upsert_search"]:,}, delete_search={summary["delete_search"]:,} '
                    f'(redirects={summary["redirect_deleted_nodes"]:,}), upsert_metas={summary["upsert_metas"]:,}, batches={sql_count}'
                )
                manifest_payload = {
                    'mode': 'diff',
                    'schema_version': 'compact-v2',
                    'target': args.target,
                    'anonymize_individuals': anonymize_individuals,
                    'years': [m['fiscal_year'] for m in metas],
                    'search_count': len(search_rows),
                    'bundle_count': len(bundle_rows),
                    'batch_count': sql_count,
                    'batch_size': 400,
                    'diff_summary': summary,
                }
        else:
            if args.direct_local_sqlite and local_sqlite_path:
                import seed_d1 as _seed_d1_mod
                direct_res = _seed_d1_mod.apply_direct_local_sqlite(
                    local_sqlite_path,
                    metas=metas,
                    search_rows=search_rows,
                    bundle_rows=bundle_rows,
                    diff_plan=None,
                    ledger_path=ledger_path,
                    target=args.target,
                )
                manifest_payload = {
                    'mode': 'direct-full',
                    'schema_version': 'compact-v2',
                    'target': args.target,
                    'anonymize_individuals': anonymize_individuals,
                    'years': [m['fiscal_year'] for m in metas],
                    'search_count': len(search_rows),
                    'bundle_count': len(bundle_rows),
                    'total_rows_written_est': direct_res['applied_rows'],
                    'batch_count': 0,
                }
            else:
                files = write_sql_batches(metas, search_rows, bundle_rows, out_dir)
                sql_count = len(files)
                ledger_target_path = os.path.join(out_dir, 'ledger_target.sqlite')
                d1_ledger.write_full_ledger_snapshot(
                    ledger_target_path,
                    metas,
                    search_rows,
                    bundle_rows,
                    target=args.target,
                )
                manifest_payload = {
                    'mode': 'full',
                    'schema_version': 'compact-v2',
                    'target': args.target,
                    'anonymize_individuals': anonymize_individuals,
                    'years': [m['fiscal_year'] for m in metas],
                    'search_count': len(search_rows),
                    'bundle_count': len(bundle_rows),
                    'total_rows_written_est': len(metas) + len(search_rows) + len(bundle_rows),
                    'batch_count': sql_count,
                    'batch_size': 400,
                }
        if not args.direct_local_sqlite:
            manifest_path = os.path.join(out_dir, 'manifest.json')
            tmp_manifest = f'{manifest_path}.tmp'
            with open(tmp_manifest, 'w', encoding='utf-8') as f:
                json.dump(manifest_payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_manifest, manifest_path)
        print(
            f'[D1][{args.target}] entity_search={len(search_rows):,}, node_bundles={len(bundle_rows):,}, '
            f'est_writes={len(metas) + len(search_rows) + len(bundle_rows):,}, batches={sql_count}'
        )
        if args.target == 'local' and os.path.exists(ledger_path):
            nodes_by_fy: Dict[str, List[Tuple[str, float, float]]] = defaultdict(list)
            for nd in all_nodes:
                nodes_by_fy[str(nd['fiscal_year'])].append(
                    (str(nd['node_id']), float(nd['x']), float(nd['y']))
                )
            for fy_key, items in nodes_by_fy.items():
                d1_ledger.save_layout_coords(ledger_path, fy_key, items)

    static_files = write_static_snapshots(
        metas,
        all_nodes,
        all_edges,
        static_dir=static_dir,
        target=args.target,
        anonymize_individuals=anonymize_individuals,
        search_rows=search_rows,
        donor_analytics_by_fy=donor_analytics_by_fy,
        data_quality_by_fy=data_quality_by_fy,
        dining_venues_by_fy=dining_venues_by_fy,
    )
    total_static_bytes = sum(os.path.getsize(p) for p in static_files)

    summary_path = os.path.join(BASE_DIR, 'src', 'data', 'meta_summary.json')
    os.makedirs(os.path.dirname(summary_path), exist_ok=True)
    with open(summary_path, 'w', encoding='utf-8') as f:
        json.dump({'years': metas}, f, ensure_ascii=False, indent=2)
    print(
        f'[完了] target={args.target}, anonymize_individuals={anonymize_individuals}, '
        f'SQLバッチ={sql_count}ファイル ({out_dir}), '
        f'静的JSON={len(static_files)}ファイル / {total_static_bytes / 1024 / 1024:.2f} MB ({static_dir}), '
        f'total_nodes={len(all_nodes)}, total_edges={len(all_edges)}'
    )

    if args.verify_public_stage:
        import verify_public_assets

        if args.target == 'public':
            v_res = verify_public_assets.verify_public_assets_dir(static_dir)
            print(
                f'[OK] Public asset check passed: files={v_res["checked_files"]}, '
                f'individuals_verified={v_res["checked_individuals"]:,} ({v_res["data_dir"]})'
            )
        else:
            stage_dir = os.path.join(BASE_DIR, '.tmp_public_data_stage')
            _remove_tree_safe(stage_dir)
            try:
                pub_nodes, pub_edges = anonymize_graph_for_public_stage(all_nodes, all_edges)
                pub_donor_analytics = {
                    fy: {**payload, 'anonymize_individuals': True}
                    for fy, payload in donor_analytics_by_fy.items()
                }
                write_static_snapshots(
                    metas,
                    pub_nodes,
                    pub_edges,
                    static_dir=stage_dir,
                    target='public',
                    anonymize_individuals=True,
                    search_rows=None,
                    donor_analytics_by_fy=pub_donor_analytics,
                    data_quality_by_fy=data_quality_by_fy,
                    dining_venues_by_fy=dining_venues_by_fy,
                )
                v_res = verify_public_assets.verify_public_assets_dir(stage_dir)
                print(
                    f'[OK] Public asset stage check passed: files={v_res["checked_files"]}, '
                    f'individuals_verified={v_res["checked_individuals"]:,} ({v_res["data_dir"]})'
                )
            finally:
                _remove_tree_safe(stage_dir)


if __name__ == '__main__':
    main()
