#!/usr/bin/env python3
"""本番公開前チェック: 静的アセット群の匿名化・サイズ上限・必須構成を検証するガード。"""

import json
import os
import re
import sys
from typing import Any, Dict, List

if sys.platform == 'win32':
    for _stream in (sys.stdout, sys.stderr):
        if _stream and hasattr(_stream, 'reconfigure'):
            try:
                _stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLOUDFLARE_MAX_ASSET_BYTES = 25 * 1024 * 1024
CLOUDFLARE_MAX_FILES_SAFE = 19_000
ALLOWED_POLITICIAN_CATEGORIES = frozenset({'国会議員', '地方議会議員', '首長', '公職（種別未記載）'})
_POLITICIAN_NOISE_CHARS_RE = re.compile(r'[:{}[\]<>\"\\]|\(cid:\d+\)')


def verify_public_assets_dir(data_dir: str) -> Dict[str, Any]:
    """dist/data（または public/data）の公開安全性を検証する。違反時は ValueError / FileNotFoundError を送出。"""
    abs_dir = os.path.abspath(data_dir)
    if not os.path.isdir(abs_dir):
        raise FileNotFoundError(f'Public assets directory not found: {abs_dir}')

    manifest_path = os.path.join(abs_dir, 'manifest.json')
    if not os.path.exists(manifest_path):
        raise FileNotFoundError(f'Required manifest.json not found: {manifest_path}')

    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)

    target = manifest.get('target')
    anon = manifest.get('anonymize_individuals')
    if target != 'public' or anon is not True:
        raise ValueError(
            f'Refusing public deploy: manifest target={target!r}, anonymize_individuals={anon!r}. '
            'Run "npm run sync:giin" before deploying.'
        )

    files_spec = manifest.get('files')
    if not isinstance(files_spec, list) or len(files_spec) == 0:
        raise ValueError('Refusing public deploy: manifest.files is empty or invalid.')

    if len(files_spec) > CLOUDFLARE_MAX_FILES_SAFE:
        raise ValueError(
            f'Refusing public deploy: asset file count {len(files_spec):,} exceeds safe limit {CLOUDFLARE_MAX_FILES_SAFE:,}.'
        )

    checked_files = 0
    checked_individuals = 0
    checked_politicians = 0
    non_anonymized: List[str] = []
    invalid_politicians: List[str] = []

    for entry in files_spec:
        rel_name = entry.get('name') if isinstance(entry, dict) else None
        if not rel_name or not isinstance(rel_name, str):
            raise ValueError(f'Invalid manifest file entry: {entry!r}')
        fp = os.path.join(abs_dir, *rel_name.split('/'))
        if not os.path.isfile(fp):
            raise FileNotFoundError(f'Missing static asset listed in manifest: {fp}')
        sz = os.path.getsize(fp)
        if sz <= 0 or sz >= CLOUDFLARE_MAX_ASSET_BYTES:
            raise ValueError(
                f'Static asset {rel_name} size ({sz:,} bytes) violates (0, {CLOUDFLARE_MAX_ASSET_BYTES:,}) byte bounds.'
            )
        checked_files += 1

        if rel_name.endswith('.json'):
            with open(fp, 'r', encoding='utf-8') as jf:
                payload = json.load(jf)
            cols = payload.get('node_cols') if isinstance(payload, dict) else None
            rows = payload.get('nodes') if isinstance(payload, dict) else None
            if isinstance(cols, list) and isinstance(rows, list) and 'node_type' in cols and 'label' in cols:
                idx_type = cols.index('node_type')
                idx_label = cols.index('label')
                idx_cat = cols.index('org_category') if 'org_category' in cols else -1
                for r in rows:
                    if len(r) <= max(idx_type, idx_label):
                        continue
                    ntype = r[idx_type]
                    if ntype == 'individual':
                        checked_individuals += 1
                        lbl = str(r[idx_label] or '')
                        if not lbl.startswith('個人'):
                            non_anonymized.append(f'{rel_name}: {lbl}')
                            if len(non_anonymized) >= 10:
                                break
                    elif ntype == 'politician':
                        checked_politicians += 1
                        lbl = str(r[idx_label] or '').strip()
                        cat = str(r[idx_cat] or '').strip() if (idx_cat >= 0 and len(r) > idx_cat) else '国会議員'
                        if not lbl or _POLITICIAN_NOISE_CHARS_RE.search(lbl) or (cat and cat not in ALLOWED_POLITICIAN_CATEGORIES):
                            invalid_politicians.append(f'{rel_name}: label={lbl!r}, org_category={cat!r}')
                            if len(invalid_politicians) >= 10:
                                break
            if non_anonymized or invalid_politicians:
                break

            base_name = os.path.basename(rel_name)
            if base_name.startswith('donor_analytics_') and isinstance(payload, dict):
                if payload.get('schema_version') == 'preagg-v1' and 'donors' in payload:
                    non_anonymized.append(f'{rel_name}: preagg-v1 payload must not embed raw donors array')
                    break
                donors = payload.get('donors')
                if isinstance(donors, list):
                    forbidden_keys = ('n', 'payer_name', 'full_address')
                    for d in donors:
                        if isinstance(d, dict):
                            leaked = [k for k in forbidden_keys if k in d]
                            if leaked:
                                non_anonymized.append(f'{rel_name}: donor contains forbidden keys {leaked}')
                                if len(non_anonymized) >= 10:
                                    break
                if non_anonymized:
                    break

    if non_anonymized:
        raise ValueError(
            f'Refusing public deploy: found non-anonymized individual labels: {non_anonymized}'
        )
    if invalid_politicians:
        raise ValueError(
            f'Refusing public deploy: found invalid politician rows: {invalid_politicians}'
        )

    return {
        'data_dir': abs_dir,
        'target': target,
        'anonymize_individuals': anon,
        'checked_files': checked_files,
        'checked_individuals': checked_individuals,
        'checked_politicians': checked_politicians,
    }


def main() -> None:
    target_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE_DIR, 'dist', 'data')
    try:
        res = verify_public_assets_dir(target_dir)
    except Exception as exc:
        print(f'[BLOCKED] {exc}', file=sys.stderr)
        sys.exit(1)

    print(
        f'[OK] Public asset check passed: files={res["checked_files"]}, '
        f'individuals_verified={res["checked_individuals"]:,} ({res["data_dir"]})'
    )


if __name__ == '__main__':
    main()
