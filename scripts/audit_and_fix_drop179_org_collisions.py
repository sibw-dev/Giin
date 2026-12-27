# -*- coding: utf-8 -*-
"""
scripts/audit_and_fix_drop179_org_collisions.py - Audit & safely repair base_reports/r7_org_catalog alignment.

1. Syncs entity_sequences bidirectionally between batch.db and base.db before allocating any new IDs.
2. Detects & repairs pre-Drop-179 base_reports.org_entity_id collisions where 2+ distinct
   (pref_code, build_political_org_reconcile_key(org_name_listed)) organizations share one entity_id
   (excluding national party HQs and 一般財団法人国民政治協会). Keeps the existing entity_id on the group
   matching entities.canonical_name/pref_code (or lowest report_uid), allocates fresh non-colliding
   political_org entity_ids for the other groups, and updates base_reports + form_01_cover in 50-row commits.
3. Syncs digitized R7 reports whose r7_org_catalog row is still marked 'undigitized' ONLY via:
   - exact filename match, OR
   - strict 1-to-1 (pref_code, build_political_org_reconcile_key) match where both report_uid count == 1
     and undigitized catalog org_key count == 1.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.domain import infer_party_from_text
from pipeline.entity_id import register_or_get_entity, sync_entity_sequences
from pipeline.io_utils import configure_utf8_stdio
from pipeline.org_matching import build_political_org_reconcile_key, normalize_compact_text

configure_utf8_stdio()

_NATIONAL_PARTY_NAMES = frozenset(
    {
        "自由民主党", "自由民主党本部", "立憲民主党", "立憲民主党本部", "公明党", "公明党本部",
        "日本共産党", "日本共産党中央委員会", "国民民主党", "国民民主党本部",
        "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "社会民主党全国連合",
        "日本保守党", "チームみらい", "みんなでつくる党", "NHKから国民を守る党",
        "一般財団法人国民政治協会", "国民政治協会",
    }
)


def _is_shared_national_hq(name: str) -> bool:
    comp = normalize_compact_text(name)
    if not comp:
        return False
    if comp in _NATIONAL_PARTY_NAMES or "国民政治協会" in comp:
        return True
    return False


def audit_and_optionally_fix(
    base_db: Path,
    batch_db: Optional[Path] = None,
    fiscal_year: str = "R7",
    execute: bool = False,
) -> Dict[str, Any]:
    conn = sqlite3.connect(str(base_db), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    try:
        seq_synced: Dict[str, Any] = {}
        if execute and batch_db is not None and batch_db.is_file():
            cb = sqlite3.connect(str(batch_db), timeout=60.0)
            cb.execute("PRAGMA journal_mode=WAL")
            try:
                hwm_up = sync_entity_sequences(cb, conn)
                hwm_dn = sync_entity_sequences(conn, cb)
                conn.commit()
                cb.commit()
                seq_synced = {"batch_to_base": hwm_up, "base_to_batch": hwm_dn}
            finally:
                cb.close()

        pref_name_by_code = {
            str(r[0]).zfill(2): str(r[1])
            for r in conn.execute("SELECT pref_code, pref_name FROM core_prefectures").fetchall()
        }
        ent_meta: Dict[str, Tuple[str, str]] = {
            str(eid): (str(pc or "00").zfill(2), str(nm or ""))
            for eid, pc, nm in conn.execute(
                "SELECT entity_id, pref_code, canonical_name FROM entities"
            ).fetchall()
        }
        has_f1_org_eid = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_01_cover'").fetchone()
            and any(
                str(r[1]) == "org_entity_id"
                for r in conn.execute("PRAGMA table_info(form_01_cover)").fetchall()
            )
        )

        # 1. Detect base_reports.org_entity_id sharing across distinct (pref_code, reconcile_key) groups
        eid_to_rows: Dict[str, List[Tuple[int, str, str, str]]] = defaultdict(list)
        for ruid, eid, pc, nm in conn.execute(
            """
            SELECT report_uid, COALESCE(org_entity_id, ''), COALESCE(pref_code, '00'), COALESCE(org_name_listed, '')
            FROM base_reports
            WHERE fiscal_year = ? AND COALESCE(org_entity_id, '') != ''
            ORDER BY report_uid ASC
            """,
            (fiscal_year,),
        ).fetchall():
            nm_s = str(nm or "")
            rk = build_political_org_reconcile_key(nm_s)
            eid_to_rows[str(eid)].append((int(ruid), str(pc).zfill(2), nm_s, rk))

        collisions: List[Dict[str, Any]] = []
        reallocated_reports = 0
        new_entities_created = 0
        for eid, items in eid_to_rows.items():
            # Group rows by (pref_code, reconcile_key)
            groups: Dict[Tuple[str, str], List[Tuple[int, str, str, str]]] = defaultdict(list)
            for item in items:
                _ruid, pc, nm_s, rk = item
                if not rk or _is_shared_national_hq(nm_s):
                    continue
                groups[(pc, rk)].append(item)
            if len(groups) < 2:
                continue

            # Determine which group keeps the existing entity_id:
            # prefer the group matching entities.(pref_code, canonical_name), else lowest report_uid
            e_pc, e_nm = ent_meta.get(eid, ("00", ""))
            e_rk = build_political_org_reconcile_key(e_nm)
            keep_key: Optional[Tuple[str, str]] = None
            if (e_pc, e_rk) in groups:
                keep_key = (e_pc, e_rk)
            else:
                rk_matches = [gk for gk in groups if e_rk and gk[1] == e_rk]
                if len(rk_matches) == 1:
                    keep_key = rk_matches[0]
                else:
                    keep_key = min(groups.keys(), key=lambda gk: min(x[0] for x in groups[gk]))

            split_entries = [gk for gk in sorted(groups.keys()) if gk != keep_key]
            collisions.append(
                {
                    "org_entity_id": eid,
                    "distinct_count": len(groups),
                    "keep_group": keep_key,
                    "split_groups": split_entries,
                    "samples": [(ruid, pc, nm) for ruid, pc, nm, _rk in items[:6]],
                }
            )

            if not execute:
                continue

            # Allocate fresh non-colliding entity_id per split group
            allocations: List[Tuple[str, List[int]]] = []
            for pc, rk in split_entries:
                grp_rows = groups[(pc, rk)]
                rep_nm = grp_rows[0][2]
                comp_key = f"{normalize_compact_text(rep_nm)}#{pc}"
                new_eid = register_or_get_entity(
                    conn,
                    entity_type="political_org",
                    canonical_name=rep_nm,
                    entity_key=comp_key,
                    prefecture=pref_name_by_code.get(pc, ""),
                    pref_code=pc,
                    is_private=True,
                )
                # Ensure we never collide back into the original eid
                if new_eid == eid:
                    new_eid = register_or_get_entity(
                        conn,
                        entity_type="political_org",
                        canonical_name=rep_nm,
                        entity_key=f"{comp_key}#u{grp_rows[0][0]}",
                        prefecture=pref_name_by_code.get(pc, ""),
                        pref_code=pc,
                        is_private=True,
                    )
                if new_eid != eid:
                    new_entities_created += 1
                    allocations.append((new_eid, [x[0] for x in grp_rows]))

            if allocations:
                for new_eid, ruids in allocations:
                    for i in range(0, len(ruids), 50):
                        chunk = [(new_eid, ruid) for ruid in ruids[i : i + 50]]
                        with conn:
                            conn.executemany(
                                "UPDATE base_reports SET org_entity_id = ? WHERE report_uid = ?",
                                chunk,
                            )
                            if has_f1_org_eid:
                                conn.executemany(
                                    "UPDATE form_01_cover SET org_entity_id = ? WHERE report_uid = ?",
                                    chunk,
                                )
                        reallocated_reports += len(chunk)

        if execute and batch_db is not None and batch_db.is_file():
            cb = sqlite3.connect(str(batch_db), timeout=60.0)
            cb.execute("PRAGMA journal_mode=WAL")
            try:
                sync_entity_sequences(conn, cb)
                cb.commit()
            finally:
                cb.close()

        # 2. Detect digitized R7 reports whose matching r7_org_catalog row is still 'undigitized'
        dig_by_fn: Dict[str, int] = {}
        dig_by_pref_key: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
        for ruid, fp, pc, nm in conn.execute(
            """
            SELECT br.report_uid, COALESCE(pf.file_path, ''), COALESCE(br.pref_code, '00'), COALESCE(br.org_name_listed, '')
            FROM base_reports br
            LEFT JOIN pdf_files pf ON pf.report_uid = br.report_uid
            WHERE br.fiscal_year = ?
            """,
            (fiscal_year,),
        ).fetchall():
            bn = os.path.basename(str(fp or ""))
            if bn:
                dig_by_fn[bn] = int(ruid)
            pcode = str(pc).zfill(2)
            rk = build_political_org_reconcile_key(str(nm or ""))
            if rk:
                dig_by_pref_key[(pcode, rk)].add(int(ruid))

        undig_rows = conn.execute(
            """
            SELECT org_key, pref_code, official_org_name, sample_pdf_name
            FROM r7_org_catalog
            WHERE fiscal_year = ? AND status = 'undigitized'
            """,
            (fiscal_year,),
        ).fetchall()

        undig_by_pref_key: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        for ok, pc, nm, _sfn in undig_rows:
            pcode = str(pc or "00").zfill(2)
            rk = build_political_org_reconcile_key(str(nm or ""))
            if rk:
                undig_by_pref_key[(pcode, rk)].append(str(ok))

        undig_updates: List[Tuple[int, str, str, str, str]] = []
        skipped_ambiguous = 0
        for ok, pc, nm, sfn in undig_rows:
            fn = os.path.basename(str(sfn or ""))
            pcode = str(pc or "00").zfill(2)
            rk = build_political_org_reconcile_key(str(nm or ""))
            hit_ruid: Optional[int] = None
            reason = ""
            if fn and fn in dig_by_fn:
                hit_ruid = dig_by_fn[fn]
                reason = "filename_exact"
            elif rk:
                hits = dig_by_pref_key.get((pcode, rk), set())
                cat_group = undig_by_pref_key.get((pcode, rk), [])
                if len(hits) == 1 and len(cat_group) == 1:
                    hit_ruid = next(iter(hits))
                    reason = "pref_reconcile_key_1to1"
                elif hits:
                    skipped_ambiguous += 1
            if hit_ruid is not None:
                undig_updates.append((hit_ruid, fiscal_year, str(ok), reason, str(nm or "")))

        if execute and undig_updates:
            for i in range(0, len(undig_updates), 50):
                chunk = [(u[0], u[1], u[2]) for u in undig_updates[i : i + 50]]
                with conn:
                    conn.executemany(
                        "UPDATE r7_org_catalog SET status = 'digitized', report_uid = ? WHERE fiscal_year = ? AND org_key = ?",
                        chunk,
                    )

        return {
            "seq_synced": seq_synced,
            "collisions_count": len(collisions),
            "collisions_sample": collisions[:15],
            "new_entities_created": new_entities_created,
            "reallocated_reports": reallocated_reports,
            "catalog_undigitized_to_digitized": len(undig_updates),
            "catalog_skipped_ambiguous": skipped_ambiguous,
            "catalog_updates_sample": [
                {"report_uid": u[0], "org_key": u[2], "reason": u[3], "name": u[4]}
                for u in undig_updates[:20]
            ],
            "executed": execute,
        }
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit/repair org_entity_id collisions and sync r7_org_catalog rows.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--batch-db", default=str(pf_paths.get_default_batch_db()))
    parser.add_argument("--fiscal-year", default="R7")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    res = audit_and_optionally_fix(
        base_db=Path(args.base_db),
        batch_db=Path(args.batch_db) if args.batch_db else None,
        fiscal_year=args.fiscal_year,
        execute=bool(args.execute and not args.dry_run),
    )
    print(f"[AUDIT] collisions_count={res['collisions_count']} new_entities={res['new_entities_created']} reallocated_reports={res['reallocated_reports']} executed={res['executed']}")
    if res["seq_synced"]:
        print(f"[AUDIT] seq_synced={res['seq_synced']}")
    for c in res["collisions_sample"]:
        print(f"  [COLLISION] {c['org_entity_id']} distinct={c['distinct_count']} keep={c['keep_group']} samples={c['samples'][:3]}")
    print(f"[AUDIT] catalog_undigitized_to_digitized={res['catalog_undigitized_to_digitized']} skipped_ambiguous={res['catalog_skipped_ambiguous']}")
    for u in res["catalog_updates_sample"]:
        print(f"  [SYNC-CAT] ruid={u['report_uid']} ({u['reason']}) {u['org_key']} {u['name']}")


if __name__ == "__main__":
    main()
