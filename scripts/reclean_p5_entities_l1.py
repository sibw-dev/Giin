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

_DETAIL_FORM_TABLES: Tuple[str, ...] = (
    "form_05_grant_income",
    "form_07_donations",
    "form_11_party_payments",
    "form_15_political_expenses",
    "form_16_grants_detail",
)


def _get_existing_detail_tables(conn: sqlite3.Connection) -> List[str]:
    present = {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    return [t for t in _DETAIL_FORM_TABLES if t in present]


def sync_form_rows_for_entity_update(
    conn: sqlite3.Connection,
    entity_id: str,
    new_name: str,
    new_key: str,
    *,
    reclass_to_corp: bool = False,
    detail_tables: List[str] | None = None,
) -> int:
    """Propagate entity rename / C2 reclassification into form_* detail tables to prevent core_etl boomerang.

    When `reclass_to_corp=True`, clears `entity_id = NULL` on matching form_* rows so core_etl allocates
    or links a clean `U...` (`unidentified_corp`) entity instead of pulling the old `D...` ID back.
    """
    tables = detail_tables if detail_tables is not None else _get_existing_detail_tables(conn)
    total = 0
    for tbl in tables:
        if reclass_to_corp:
            cur = conn.execute(
                f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ?, entity_id = NULL WHERE entity_id = ?",
                (new_name, new_key, entity_id),
            )
        else:
            cur = conn.execute(
                f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ? WHERE entity_id = ?",
                (new_name, new_key, entity_id),
            )
        total += max(0, int(cur.rowcount or 0))
    return total


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reclean_entities(base_db: Path, *, execute: bool = False, batch_size: int = 50) -> dict:
    conn = sqlite3.connect(str(base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        # Protect canonical core_organizations entity_ids AND r7_org_catalog orgs from C2 reclassification
        core_eids = {
            str(r[0])
            for r in conn.execute("SELECT entity_id FROM core_organizations").fetchall()
            if r[0]
        }
        cat_keys = set()
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='r7_org_catalog'").fetchone():
            from pipeline.org_matching import extract_political_org_reconcile_keys
            for (cnm,) in conn.execute(
                "SELECT official_org_name FROM r7_org_catalog WHERE fiscal_year='R7' AND status!='non_report'"
            ).fetchall():
                for ck in extract_political_org_reconcile_keys(str(cnm or "")):
                    cat_keys.add(ck)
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
                if cat_keys:
                    from pipeline.org_matching import extract_political_org_reconcile_keys
                    if any(ck in cat_keys for ck in extract_political_org_reconcile_keys(new_name)):
                        continue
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
        form_rows_synced = 0
        already_reclass_form_cleared = 0
        detail_tables = _get_existing_detail_tables(conn)
        # Drop 206: also propagate any previously C2-reclassified D... unidentified_corp rows into form_*
        stale_d_corps = [
            (str(r[0]), str(r[1] or ""), str(r[2] or ""))
            for r in conn.execute(
                "SELECT entity_id, canonical_name, entity_key FROM entities "
                "WHERE entity_type = 'unidentified_corp' AND status = 'active' AND entity_id LIKE 'D%'"
            ).fetchall()
        ]
        if execute:
            for i in range(0, len(name_updates), batch_size):
                chunk = name_updates[i : i + batch_size]
                for item in chunk:
                    new_nm, new_ky, ts_val, eid_val = item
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
                            (new_nm, ts_val, eid_val),
                        )
                        skipped_collisions += 1
                    form_rows_synced += sync_form_rows_for_entity_update(
                        conn, eid_val, new_nm, new_ky, reclass_to_corp=False, detail_tables=detail_tables
                    )
                conn.commit()
            for i in range(0, len(c2_reclass), batch_size):
                chunk = c2_reclass[i : i + batch_size]
                for new_nm, ts_val, eid_val in chunk:
                    cl_c2 = clean_name(new_nm)
                    c2_key = cl_c2.entity_key or new_nm
                    conn.execute(
                        "UPDATE entities SET entity_type = 'unidentified_corp', canonical_name = ?, updated_at = ? WHERE entity_id = ?",
                        (new_nm, ts_val, eid_val),
                    )
                    form_rows_synced += sync_form_rows_for_entity_update(
                        conn, eid_val, new_nm, c2_key, reclass_to_corp=True, detail_tables=detail_tables
                    )
                    applied_c2 += 1
                conn.commit()
            for i in range(0, len(stale_d_corps), batch_size):
                chunk = stale_d_corps[i : i + batch_size]
                for eid_val, nm_val, ky_val in chunk:
                    cl_sc = clean_name(nm_val)
                    already_reclass_form_cleared += sync_form_rows_for_entity_update(
                        conn, eid_val, cl_sc.cleaned_text or nm_val, cl_sc.entity_key or ky_val,
                        reclass_to_corp=True, detail_tables=detail_tables,
                    )
                conn.commit()
            print(
                f"[RECLEAN-L1][DONE] applied_names={applied_names:,} "
                f"key_collisions_name_only={skipped_collisions:,} applied_c2={applied_c2:,} "
                f"form_rows_synced={form_rows_synced:,} stale_d_corps_cleared={already_reclass_form_cleared:,}"
            )
        return {
            "scanned": len(rows),
            "name_updates": len(name_updates),
            "c2_reclass": len(c2_reclass),
            "stale_d_corps": len(stale_d_corps),
            "applied_names": applied_names,
            "key_collisions_name_only": skipped_collisions,
            "applied_c2": applied_c2,
            "form_rows_synced": form_rows_synced,
            "stale_d_corps_cleared": already_reclass_form_cleared,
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
