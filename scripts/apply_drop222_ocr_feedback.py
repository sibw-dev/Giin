# -*- coding: utf-8 -*-
"""Drop 222: Resolve all 16 open local ocr_feedback items (#170-#185) + sibling fixes ($0.00).

Usage:
    python scripts/apply_drop222_ocr_feedback.py --dry-run
    python scripts/apply_drop222_ocr_feedback.py --execute
    python scripts/apply_drop222_ocr_feedback.py --resolve-feedback
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import clean_name
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop220_inter_org_and_p5 import (
    TBL_CONFIG,
    _build_canonical_org_lookup,
    _count_entity_refs,
    _resolve_target_eid,
    audit_dangling_form_entity_ids,
)
from scripts.apply_drop221_outliers_and_p5 import _era_to_iso

DEFAULT_VISUAL_JSON = pf_paths.get_phase1_refresh_dir() / "drop222_visual" / "results.json"
DEFAULT_D1_DIR = REPO_ROOT / "fundmesh" / ".wrangler" / "state" / "v3" / "d1" / "miniflare-D1DatabaseObject"
FEEDBACK_IDS: Tuple[int, ...] = tuple(range(170, 186))


def apply_drop222(
    conn: sqlite3.Connection,
    *,
    results_json: Path = DEFAULT_VISUAL_JSON,
    pub_db_path: Optional[Path] = None,
    execute: bool = False,
) -> Dict[str, Any]:
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_clusters = "entity_clusters" in existing_tables
    has_redirects = "unique_entity_redirects" in existing_tables
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))
    canon_map = _build_canonical_org_lookup(conn, pub_db_path, vtrans)

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "updates_planned": 0,
        "updates_applied": 0,
        "reclassifies_planned": 0,
        "reclassifies_applied": 0,
        "deletes_planned": 0,
        "deletes_applied": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    recs: List[Dict[str, Any]] = json.loads(results_json.read_text(encoding="utf-8"))
    candidate_eids: Set[str] = set()
    pending_updates: List[Tuple[str, int, Dict[str, Any]]] = []
    pending_reclassifies: List[Tuple[str, int, Optional[int]]] = []
    pending_deletes: List[Tuple[str, int]] = []

    for rec in recs:
        tbl_key = str(rec.get("tbl") or "")
        rid = rec.get("id")
        if tbl_key not in TBL_CONFIG or rid is None:
            continue
        rid_i = int(rid)
        tbl_name, name_col = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        action = str(rec.get("action") or "")

        if action == "delete_noise":
            row = conn.execute(f"SELECT entity_id FROM {tbl_name} WHERE id = ?", (rid_i,)).fetchone()
            if row:
                if row[0]:
                    candidate_eids.add(str(row[0]))
                pending_deletes.append((tbl_name, rid_i))
        elif action == "reclassify_subtotal":
            row = conn.execute(f"SELECT row_kind, amount, entity_id FROM {tbl_name} WHERE id = ?", (rid_i,)).fetchone()
            if row:
                cur_rk, cur_amt, cur_eid = row
                pamt = int(rec["printed_amount"]) if rec.get("printed_amount") is not None else None
                need_rk = str(cur_rk or "") != "page_subtotal"
                need_amt = pamt is not None and (cur_amt is None or int(cur_amt) != pamt)
                if need_rk or need_amt:
                    if cur_eid:
                        candidate_eids.add(str(cur_eid))
                    pending_reclassifies.append((tbl_name, rid_i, pamt if need_amt else None))
        elif action in ("fix_name", "fix_amount", "fix_both"):
            tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_name})").fetchall()}
            sel_date = "date_str, date_iso" if "date_str" in tcols and "date_iso" in tcols else "NULL, NULL"
            addr_col = "office_address_raw" if "office_address_raw" in tcols else ("address_raw" if "address_raw" in tcols else None)
            sel_addr = addr_col if addr_col else "NULL"
            row = conn.execute(
                f"SELECT {name_col}, amount, entity_id, cleaned_name, name_entity_key, {sel_date}, {sel_addr} FROM {tbl_name} WHERE id = ?",
                (rid_i,),
            ).fetchone()
            if not row:
                continue
            cur_name, cur_amt, cur_eid, _cur_cn, _cur_ek, cur_dstr, _cur_diso, cur_addr = row
            changes: Dict[str, Any] = {}
            new_name = str(rec.get("printed_name") or "").strip() or None if action in ("fix_name", "fix_both") else None
            new_amt = int(rec["printed_amount"]) if action in ("fix_amount", "fix_both") and rec.get("printed_amount") is not None else None
            new_date = str(rec.get("printed_date") or "").strip() or None
            new_addr = str(rec.get("printed_address") or "").strip() or None

            if new_name is not None:
                cn = clean_name(new_name)
                resolved = _resolve_target_eid(new_name, canon_map, vtrans)
                if str(cur_name or "") != new_name:
                    changes[name_col] = new_name
                    changes["cleaned_name"] = cn.cleaned_text
                    changes["name_entity_key"] = cn.entity_key
                    changes["entity_id"] = resolved
                elif resolved is not None and cur_eid is None:
                    changes["entity_id"] = resolved
            if new_amt is not None and (cur_amt is None or int(cur_amt) != new_amt):
                changes["amount"] = new_amt
            if new_date is not None and "date_str" in tcols and str(cur_dstr or "").strip() != new_date:
                changes["date_str"] = new_date
                iso = _era_to_iso(new_date)
                if iso and "date_iso" in tcols:
                    changes["date_iso"] = iso
            if new_addr is not None and addr_col and not str(cur_addr or "").strip():
                changes[addr_col] = new_addr

            if changes:
                if cur_eid:
                    candidate_eids.add(str(cur_eid))
                pending_updates.append((tbl_name, rid_i, changes))

    stats["updates_planned"] = len(pending_updates)
    stats["reclassifies_planned"] = len(pending_reclassifies)
    stats["deletes_planned"] = len(pending_deletes)

    if not execute:
        return stats

    for i in range(0, len(pending_updates), 50):
        with conn:
            for tbl_name, rid_i, changes in pending_updates[i : i + 50]:
                cols = list(changes.keys())
                cur = conn.execute(
                    f"UPDATE {tbl_name} SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
                    [changes[c] for c in cols] + [rid_i],
                )
                stats["updates_applied"] += int(cur.rowcount or 0)

    for i in range(0, len(pending_reclassifies), 50):
        with conn:
            for tbl_name, rid_i, new_amt in pending_reclassifies[i : i + 50]:
                if new_amt is not None:
                    cur = conn.execute(
                        f"UPDATE {tbl_name} SET row_kind = 'page_subtotal', amount = ? WHERE id = ?",
                        (new_amt, rid_i),
                    )
                else:
                    cur = conn.execute(
                        f"UPDATE {tbl_name} SET row_kind = 'page_subtotal' WHERE id = ?",
                        (rid_i,),
                    )
                stats["reclassifies_applied"] += int(cur.rowcount or 0)

    for i in range(0, len(pending_deletes), 50):
        with conn:
            for tbl_name, rid_i in pending_deletes[i : i + 50]:
                cur = conn.execute(f"DELETE FROM {tbl_name} WHERE id = ?", (rid_i,))
                stats["deletes_applied"] += int(cur.rowcount or 0)

    # Delete strictly zero-reference active orphan entities
    zero_ref_to_delete: List[str] = []
    for eid in sorted(candidate_eids):
        if _count_entity_refs(conn, eid, existing_tables) > 0:
            continue
        if has_clusters:
            other_cl = conn.execute(
                "SELECT COUNT(*) FROM entity_clusters WHERE unique_entity_id = ? AND entity_id != ?",
                (eid, eid),
            ).fetchone()[0]
            if int(other_cl or 0) > 0:
                continue
        if has_redirects:
            other_rd = conn.execute(
                "SELECT COUNT(*) FROM unique_entity_redirects WHERE new_unique_entity_id = ?",
                (eid,),
            ).fetchone()[0]
            if int(other_rd or 0) > 0:
                continue
        row_ent = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
        if row_ent and str(row_ent[0]) == "active":
            zero_ref_to_delete.append(eid)

    if zero_ref_to_delete:
        with conn:
            for eid in zero_ref_to_delete:
                if has_clusters:
                    conn.execute("DELETE FROM entity_clusters WHERE entity_id = ?", (eid,))
                conn.execute("DELETE FROM entities WHERE entity_id = ?", (eid,))
                stats["deleted_zero_ref_entities"] += 1

    dangling_after = audit_dangling_form_entity_ids(conn)
    stats["dangling_after"] = dangling_after
    if dangling_after:
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 222 repair: {dangling_after}")
    return stats


def resolve_local_feedback(d1_dir: Path = DEFAULT_D1_DIR) -> Dict[str, Any]:
    dbs = sorted(d1_dir.glob("*.sqlite"), key=lambda p: p.stat().st_size, reverse=True)
    target_db = None
    for p in dbs:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            has = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ocr_feedback'").fetchone()
            if has:
                target_db = p
                break
        finally:
            c.close()
    if target_db is None:
        raise RuntimeError(f"ocr_feedback table not found under {d1_dir}")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = sqlite3.connect(str(target_db), timeout=30.0)
    try:
        placeholders = ",".join("?" for _ in FEEDBACK_IDS)
        with conn:
            cur = conn.execute(
                f"UPDATE ocr_feedback SET status = 'resolved', updated_at = ? WHERE feedback_id IN ({placeholders}) AND status != 'resolved'",
                (now_iso, *FEEDBACK_IDS),
            )
            updated = int(cur.rowcount or 0)
        counts = dict(conn.execute("SELECT status, COUNT(*) FROM ocr_feedback GROUP BY status").fetchall())
        return {"db": str(target_db), "updated": updated, "counts": counts}
    finally:
        conn.close()


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--resolve-feedback", action="store_true")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--public-db", default=str(pf_paths.get_default_public_db(REPO_ROOT)))
    parser.add_argument("--results-json", default=str(DEFAULT_VISUAL_JSON))
    args = parser.parse_args()

    if args.resolve_feedback:
        print(json.dumps(resolve_local_feedback(), ensure_ascii=False, indent=2))
        return

    conn = sqlite3.connect(args.base_db, timeout=60.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        stats = apply_drop222(
            conn,
            results_json=Path(args.results_json),
            pub_db_path=Path(args.public_db),
            execute=bool(args.execute),
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
