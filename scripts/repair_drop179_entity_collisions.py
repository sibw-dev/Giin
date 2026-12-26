# -*- coding: utf-8 -*-
"""Drop 179 one-time lossless repair for batch.db <-> base.db entity_sequences collisions.

Steps:
  1. Advance batch.db.entity_sequences to >= base.db.entity_sequences (all prefixes D/M/P/U).
  2. Identify all batch.db entities created >= 2026-12-26 whose entity_id (prefix D/P/U)
     already existed in the pre-Drop178 backup base.db with a different canonical_name or entity_type.
  3. Losslessly restore those overwritten rows in base.db.entities from the pre-Drop178 backup.
  4. Allocate clean non-colliding entity_ids in base.db for the collided batch.db entities
     using register_or_get_entity() -> entity_id_remap.
  5. Remap entity_id on detail rows of the newly synced Drop 178 reports (report_uid > 21285 /
     created_at >= 2026-12-26) in 50-report chunks across all entity-bearing form tables.
  6. Audit that 0 collided references remain in the 45 Drop 178 reports and D000000021720 is restored.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.entity_id.registry import register_or_get_entity, sync_entity_sequences
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_batch_db

configure_utf8_stdio()

DEFAULT_PRE_DROP178_BACKUP = Path(r"D:\local_data\Giin\backups\20261226_090830\base.db")

ENTITY_DETAIL_TABLES: Tuple[Tuple[str, str], ...] = (
    ("form_04_loans", "lender_name_raw"),
    ("form_05_grant_income", "grantor_name_raw"),
    ("form_07_donations", "donor_name_raw"),
    ("form_08_donation_mediation", "mediator_name_raw"),
    ("form_11_party_payments", "payer_name_raw"),
    ("form_12_party_mediation", "mediator_name_raw"),
    ("form_14_ordinary_expenses", "payee_name_raw"),
    ("form_15_political_expenses", "payee_name_raw"),
    ("form_16_grants_detail", "recipient_name_raw"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Drop 179 lossless repair of entity_id collisions")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--batch-db", default=str(get_default_batch_db()))
    parser.add_argument("--backup-db", default=str(DEFAULT_PRE_DROP178_BACKUP))
    parser.add_argument("--since", default="2026-12-26")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--commit-chunk", type=int, default=50)
    args = parser.parse_args()

    t0 = time.perf_counter()
    backup_path = Path(args.backup_db)
    if not backup_path.is_file():
        raise FileNotFoundError(f"Pre-Drop178 backup not found: {backup_path}")

    bak_conn = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True, timeout=30.0)
    bak_conn.row_factory = sqlite3.Row

    if args.dry_run:
        base_conn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
        batch_conn = sqlite3.connect(f"file:{args.batch_db}?mode=ro", uri=True, timeout=30.0)
    else:
        base_conn = sqlite3.connect(args.base_db, timeout=30.0)
        base_conn.execute("PRAGMA journal_mode=WAL")
        base_conn.execute("PRAGMA busy_timeout=30000")
        batch_conn = sqlite3.connect(args.batch_db, timeout=30.0)
        batch_conn.execute("PRAGMA journal_mode=WAL")
        batch_conn.execute("PRAGMA busy_timeout=30000")

    base_conn.row_factory = sqlite3.Row
    batch_conn.row_factory = sqlite3.Row

    try:
        seq_before_base = dict(base_conn.execute("SELECT prefix, next_seq FROM entity_sequences").fetchall())
        seq_before_batch = dict(batch_conn.execute("SELECT prefix, next_seq FROM entity_sequences").fetchall())

        # Load new Drop 178 batch.db entities
        new_batch_rows = [
            dict(r)
            for r in batch_conn.execute(
                "SELECT * FROM entities WHERE created_at >= ? AND substr(entity_id, 1, 1) IN ('D', 'P', 'U') ORDER BY entity_id",
                (args.since,),
            ).fetchall()
        ]
        eids = [str(r["entity_id"]) for r in new_batch_rows]
        bak_map: Dict[str, Dict[str, Any]] = {}
        for i in range(0, len(eids), 500):
            chunk = eids[i : i + 500]
            ph = ",".join("?" for _ in chunk)
            for r in bak_conn.execute(f"SELECT * FROM entities WHERE entity_id IN ({ph})", chunk).fetchall():
                bak_map[str(r["entity_id"])] = dict(r)

        collided: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for bd in new_batch_rows:
            eid = str(bd["entity_id"])
            old = bak_map.get(eid)
            if old is None:
                continue
            if str(old.get("entity_type") or "") != str(bd.get("entity_type") or "") or str(old.get("canonical_name") or "") != str(bd.get("canonical_name") or ""):
                collided.append((old, bd))

        by_pfx: Dict[str, int] = {}
        for old, _bd in collided:
            p = str(old["entity_id"])[0]
            by_pfx[p] = by_pfx.get(p, 0) + 1

        # Identify newly synced Drop 178 report_uids
        new_uids = [
            int(r[0])
            for r in base_conn.execute(
                "SELECT report_uid FROM base_reports WHERE created_at >= ? ORDER BY report_uid",
                (args.since,),
            ).fetchall()
        ]
        collided_eid_set = {str(old["entity_id"]) for old, _bd in collided}

        # Count affected detail rows before repair
        affected_by_table: Dict[str, int] = {}
        total_affected_rows = 0
        if new_uids and collided_eid_set:
            u_ph = ",".join("?" for _ in new_uids)
            for tbl, _ncol in ENTITY_DETAIL_TABLES:
                cnt = 0
                rows = base_conn.execute(
                    f"SELECT entity_id FROM {tbl} WHERE report_uid IN ({u_ph}) AND entity_id IS NOT NULL AND entity_id != ''",
                    new_uids,
                ).fetchall()
                for rr in rows:
                    if str(rr[0]) in collided_eid_set:
                        cnt += 1
                affected_by_table[tbl] = cnt
                total_affected_rows += cnt

        remap: Dict[str, str] = {}
        updated_by_table: Dict[str, int] = {}
        seq_after_base = seq_before_base
        seq_after_batch = seq_before_batch
        audit_21720_after: Optional[Dict[str, Any]] = None
        audit_21337_kobe_after: List[Any] = []
        audit_remaining_collided = 0

        if not args.dry_run:
            # 1. Sync sequences both ways (ensure base >= max and batch >= base)
            seq_after_base = sync_entity_sequences(batch_conn, base_conn)
            base_conn.commit()

            # 2. Losslessly restore all collided entities in base.db from pre-Drop178 backup
            cols = [
                "entity_id", "entity_type", "canonical_name", "entity_key",
                "prefecture", "pref_code", "occupation", "diet_member_id",
                "corporate_number", "private_address_key", "status", "merged_into_id",
                "created_at", "updated_at",
            ]
            ph_c = ",".join("?" for _ in cols)
            for i in range(0, len(collided), args.commit_chunk):
                chunk = collided[i : i + args.commit_chunk]
                for old, _bd in chunk:
                    base_conn.execute(
                        f"INSERT OR REPLACE INTO entities({','.join(cols)}) VALUES ({ph_c})",
                        tuple(old.get(c) for c in cols),
                    )
                base_conn.commit()

            # 3. Allocate fresh non-colliding entity_ids in base.db for the collided batch.db entities
            for i in range(0, len(collided), args.commit_chunk):
                chunk = collided[i : i + args.commit_chunk]
                for old, bd in chunk:
                    old_eid = str(old["entity_id"])
                    new_eid = register_or_get_entity(
                        base_conn,
                        entity_type=str(bd.get("entity_type") or "political_org"),
                        canonical_name=str(bd.get("canonical_name") or ""),
                        entity_key=str(bd.get("entity_key") or bd.get("canonical_name") or ""),
                        prefecture=str(bd.get("prefecture") or ""),
                        pref_code=str(bd.get("pref_code") or "00"),
                        occupation=str(bd.get("occupation") or ""),
                        diet_member_id=str(bd.get("diet_member_id") or ""),
                        corporate_number=(str(bd.get("corporate_number") or "").strip() or None),
                        address_key=str(bd.get("private_address_key") or ""),
                        is_private=True,
                    )
                    remap[old_eid] = new_eid
                base_conn.commit()

            # 4. Also check if any new Drop 178 report itself had base_reports.org_entity_id collided
            for i in range(0, len(new_uids), args.commit_chunk):
                u_chunk = new_uids[i : i + args.commit_chunk]
                u_ph = ",".join("?" for _ in u_chunk)
                for uid, oeid in base_conn.execute(
                    f"SELECT report_uid, org_entity_id FROM base_reports WHERE report_uid IN ({u_ph}) AND org_entity_id IS NOT NULL",
                    u_chunk,
                ).fetchall():
                    if str(oeid) in remap:
                        base_conn.execute(
                            "UPDATE base_reports SET org_entity_id = ? WHERE report_uid = ?",
                            (remap[str(oeid)], int(uid)),
                        )
                base_conn.commit()

            # 5. Remap detail rows ONLY in newly synced Drop 178 reports (50-report chunked commits)
            for tbl, _ncol in ENTITY_DETAIL_TABLES:
                t_upd = 0
                for i in range(0, len(new_uids), args.commit_chunk):
                    u_chunk = new_uids[i : i + args.commit_chunk]
                    u_ph = ",".join("?" for _ in u_chunk)
                    rows = base_conn.execute(
                        f"SELECT id, entity_id FROM {tbl} WHERE report_uid IN ({u_ph}) AND entity_id IS NOT NULL AND entity_id != ''",
                        u_chunk,
                    ).fetchall()
                    pairs = [(remap[str(r[1])], int(r[0])) for r in rows if str(r[1]) in remap]
                    if pairs:
                        base_conn.executemany(f"UPDATE {tbl} SET entity_id = ? WHERE id = ?", pairs)
                        base_conn.commit()
                        t_upd += len(pairs)
                updated_by_table[tbl] = t_upd

            # 6. Sync batch.db.entity_sequences forward >= base.db
            seq_after_batch = sync_entity_sequences(base_conn, batch_conn)
            batch_conn.commit()
            seq_after_base = dict(base_conn.execute("SELECT prefix, next_seq FROM entity_sequences").fetchall())

            # 7. Audit post-repair state
            r21720 = base_conn.execute(
                "SELECT entity_id, entity_type, canonical_name, pref_code, prefecture FROM entities WHERE entity_id = 'D000000021720'"
            ).fetchone()
            audit_21720_after = dict(r21720) if r21720 else None
            audit_21337_kobe_after = [
                list(r)
                for r in base_conn.execute(
                    """
                    SELECT f.id, f.payee_name_raw, f.entity_id, e.canonical_name, e.pref_code
                      FROM form_15_political_expenses f
                      LEFT JOIN entities e ON e.entity_id = f.entity_id
                     WHERE f.report_uid = 21337 AND f.payee_name_raw LIKE '%神戸市医師連盟%'
                    """
                ).fetchall()
            ]
            if new_uids and collided_eid_set:
                u_ph = ",".join("?" for _ in new_uids)
                for tbl, _ncol in ENTITY_DETAIL_TABLES:
                    for rr in base_conn.execute(
                        f"SELECT entity_id FROM {tbl} WHERE report_uid IN ({u_ph}) AND entity_id IS NOT NULL AND entity_id != ''",
                        new_uids,
                    ).fetchall():
                        if str(rr[0]) in collided_eid_set:
                            audit_remaining_collided += 1

        out = {
            "mode": "dry-run" if args.dry_run else "live",
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "seq_before_base": seq_before_base,
            "seq_before_batch": seq_before_batch,
            "seq_after_base": seq_after_base,
            "seq_after_batch": seq_after_batch,
            "new_batch_entities": len(new_batch_rows),
            "collided_entities": len(collided),
            "collided_by_prefix": by_pfx,
            "new_drop178_report_uids": len(new_uids),
            "affected_detail_rows_before": total_affected_rows,
            "affected_by_table": affected_by_table,
            "remapped_entities": len(remap),
            "updated_by_table": updated_by_table,
            "audit_21720_after": audit_21720_after,
            "audit_21337_kobe_after": audit_21337_kobe_after,
            "audit_remaining_collided_refs": audit_remaining_collided,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    finally:
        bak_conn.close()
        base_conn.close()
        batch_conn.close()


if __name__ == "__main__":
    main()
