# -*- coding: utf-8 -*-
"""
scripts/reclean_p5_entities_l1.py - Drop 203 (CR-P5-02) OCR-zero L1 differential entity cleansing.

Applies single-SSoT `clean_name()` / `repair_political_org_ocr_misreads()` updates to active
counterparty-only `entities` (`entity_type='political_org'`) and reclassifies C2 explicit
non-political corps/neighborhood associations/faculties to `entity_type='unidentified_corp'`
(respecting the `entities` DDL CHECK constraint — NEVER 'corp_other').

WAL mode, timeout=30.0, 50-row commits, --dry-run default unless --execute is passed.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import (
    clean_name,
    is_explicit_non_political_corp_name,
    repair_political_org_ocr_misreads,
)
from pipeline.io_utils import configure_utf8_stdio

_PARTY_MARKERS = (
    "自由民主党", "立憲民主党", "公明党", "日本共産党", "国民民主党",
    "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "日本保守党",
    "チームみらい", "中道改革連合", "幸福実現党",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reclean_entities(base_db: Path, *, execute: bool = False, batch_size: int = 50) -> dict:
    conn = sqlite3.connect(str(base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        # Protect canonical core_organizations entity_ids from C2 reclassification
        core_eids = {
            str(r[0])
            for r in conn.execute("SELECT entity_id FROM core_organizations").fetchall()
            if r[0]
        }
        rows = conn.execute(
            "SELECT entity_id, canonical_name, entity_key FROM entities "
            "WHERE entity_type = 'political_org' AND status = 'active' "
            "ORDER BY entity_id"
        ).fetchall()

        name_updates: List[Tuple[str, str, str, str]] = []
        c2_reclass: List[Tuple[str, str, str]] = []
        now = _utc_now()

        for eid_r, nm_r, key_r in rows:
            eid = str(eid_r)
            old_name = str(nm_r or "")
            old_key = str(key_r or "")
            if not old_name:
                continue

            repaired = repair_political_org_ocr_misreads(old_name, collapse_spaces=True)
            cl = clean_name(repaired)
            new_name = cl.cleaned_text or old_name
            new_key = cl.entity_key or old_key

            # Only reclassify counterparty-only entities to 'unidentified_corp' (never 'corp_other')
            if (
                eid not in core_eids
                and is_explicit_non_political_corp_name(new_name)
                and not any(pm in new_name for pm in _PARTY_MARKERS)
            ):
                c2_reclass.append((new_name, now, eid))
                continue

            if eid not in core_eids and (new_name != old_name or new_key != old_key):
                name_updates.append((new_name, new_key, now, eid))

        print(
            f"[RECLEAN-L1] scanned={len(rows):,} name_updates={len(name_updates):,} "
            f"c2_to_unidentified_corp={len(c2_reclass):,} execute={execute}"
        )
        for nm, nk, _ts, eid in name_updates[:20]:
            old_nm = next((str(r[1]) for r in rows if str(r[0]) == eid), "")
            print(f"  [NAME] {eid}: {old_nm!r} -> {nm!r}")
        for nm, _ts, eid in c2_reclass[:20]:
            print(f"  [C2->unidentified_corp] {eid}: {nm!r}")

        applied_names = 0
        skipped_collisions = 0
        applied_c2 = 0
        if execute:
            for i in range(0, len(name_updates), batch_size):
                chunk = name_updates[i : i + batch_size]
                for item in chunk:
                    try:
                        conn.execute(
                            "UPDATE entities SET canonical_name = ?, entity_key = ?, updated_at = ? WHERE entity_id = ?",
                            item,
                        )
                        applied_names += 1
                    except sqlite3.IntegrityError:
                        # Unique key collision: update canonical_name only so core_etl cluster-merges safely
                        conn.execute(
                            "UPDATE entities SET canonical_name = ?, updated_at = ? WHERE entity_id = ?",
                            (item[0], item[2], item[3]),
                        )
                        skipped_collisions += 1
                conn.commit()
            for i in range(0, len(c2_reclass), batch_size):
                chunk = c2_reclass[i : i + batch_size]
                conn.executemany(
                    "UPDATE entities SET entity_type = 'unidentified_corp', canonical_name = ?, updated_at = ? WHERE entity_id = ?",
                    chunk,
                )
                applied_c2 += len(chunk)
                conn.commit()
            print(
                f"[RECLEAN-L1][DONE] applied_names={applied_names:,} "
                f"key_collisions_name_only={skipped_collisions:,} applied_c2={applied_c2:,}"
            )
        return {
            "scanned": len(rows),
            "name_updates": len(name_updates),
            "c2_reclass": len(c2_reclass),
            "applied_names": applied_names,
            "key_collisions_name_only": skipped_collisions,
            "applied_c2": applied_c2,
        }
    finally:
        conn.close()


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 203 OCR-zero L1 entity cleansing & C2 reclassification.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--batch-size", type=int, default=50)
    args = parser.parse_args()
    reclean_entities(Path(args.base_db), execute=args.execute, batch_size=args.batch_size)


if __name__ == "__main__":
    main()
