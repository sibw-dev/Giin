# -*- coding: utf-8 -*-
"""Drop 221: Visually verified >=¥100M detail outliers, R7/M/D shifts, carryover leaks & P5 OCR fixes ($0.00).

Loads `results_s1.json` .. `results_s5.json` from `drop221_visual/` (146 targets across 109 PDF pages)
plus targeted `EXTRA_UPDATES` (`u9539 id=561476` `E 本維新の会議院沖縄県第2選挙区支部`), applies:
  - `fix_name` / `fix_amount` / `fix_both` (50-row chunked commits, canonical entity_id resolution)
  - `reclassify_subtotal` (`row_kind='page_subtotal'` + printed amount if corrected)
  - `delete_noise` (blank/crossed-out/misrouted rows)
  - `split` (atomic replacement for both `form_15` and `form_07` fused rows)
  - strict zero-ref `status='active'` orphan entity cleanup (`entity_clusters` -> `entities`)
  - Fail-Fast `dangling_after == {}` assertion & strict idempotency on re-run (`0/0/0/0/0`).

Usage:
    python scripts/apply_drop221_outliers_and_p5.py --dry-run
    python scripts/apply_drop221_outliers_and_p5.py --execute
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import clean_name
from pipeline.io_utils import configure_utf8_stdio
from pipeline.org_matching import build_political_org_reconcile_key
from scripts.apply_drop220_inter_org_and_p5 import (
    ALL_REF_TABLES,
    TBL_CONFIG,
    _build_canonical_org_lookup,
    _count_entity_refs,
    _norm_key,
    _resolve_target_eid,
    audit_dangling_form_entity_ids,
)

DEFAULT_VISUAL_DIR = pf_paths.get_phase1_refresh_dir() / "drop221_visual"

EXTRA_UPDATES: Tuple[Tuple[str, int, Optional[str], Optional[int], Optional[str], str], ...] = (
    (
        "form_15",
        561476,
        "日本維新の会衆議院沖縄県第2選挙区支部",
        None,
        None,
        "u9539 p109: OCR dropped 衆議 in 日本維新の会衆議院沖縄県第2選挙区支部",
    ),
)

_RE_ERA_DATE = re.compile(r"^[Rr](\d+)[/\.\-](\d{1,2})[/\.\-](\d{1,2})$")


def _era_to_iso(date_str: Optional[str]) -> Optional[str]:
    if not date_str:
        return None
    m = _RE_ERA_DATE.match(str(date_str).strip())
    if not m:
        return None
    year = 2018 + int(m.group(1))
    return f"{year:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _load_visual_records(visual_dir: Path) -> List[Dict[str, Any]]:
    recs: List[Dict[str, Any]] = []
    for idx in range(1, 6):
        fp = visual_dir / f"results_s{idx}.json"
        if fp.is_file():
            recs.extend(json.loads(fp.read_text(encoding="utf-8")))
    return recs


def apply_drop221(
    conn: sqlite3.Connection,
    *,
    visual_dir: Path = DEFAULT_VISUAL_DIR,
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
        "splits_planned": 0,
        "splits_applied": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    candidate_eids: Set[str] = set()
    update_ops: Dict[Tuple[str, int], Tuple[Optional[str], Optional[int], Optional[str], Optional[str]]] = {}
    reclassify_ops: Dict[Tuple[str, int], Optional[int]] = {}
    delete_ops: Set[Tuple[str, int]] = set()
    split_ops: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    for rec in _load_visual_records(visual_dir):
        tbl_key = str(rec.get("tbl") or "")
        rid = rec.get("id")
        if tbl_key not in TBL_CONFIG or rid is None:
            continue
        key = (tbl_key, int(rid))
        action = str(rec.get("action") or "")
        if action == "keep_db":
            continue
        elif action == "delete_noise":
            delete_ops.add(key)
        elif action == "reclassify_subtotal":
            pamt = int(rec["printed_amount"]) if rec.get("printed_amount") is not None else None
            reclassify_ops[key] = pamt
        elif action == "split":
            srows = rec.get("split_rows") or []
            if srows:
                split_ops[key] = srows
        elif action == "fix_name":
            pnm = str(rec.get("printed_name") or "").strip() or None
            pdt = str(rec.get("printed_date") or "").strip() or None
            paddr = str(rec.get("printed_address") or "").strip() or None
            if pnm:
                update_ops[key] = (pnm, None, pdt, paddr)
        elif action == "fix_amount":
            pamt = int(rec["printed_amount"]) if rec.get("printed_amount") is not None else None
            pdt = str(rec.get("printed_date") or "").strip() or None
            if pamt is not None:
                update_ops[key] = (None, pamt, pdt, None)
        elif action == "fix_both":
            pnm = str(rec.get("printed_name") or "").strip() or None
            pamt = int(rec["printed_amount"]) if rec.get("printed_amount") is not None else None
            pdt = str(rec.get("printed_date") or "").strip() or None
            paddr = str(rec.get("printed_address") or "").strip() or None
            update_ops[key] = (pnm, pamt, pdt, paddr)

    for tbl_key, rid, pnm, pamt, pdt, _note in EXTRA_UPDATES:
        key = (tbl_key, int(rid))
        if key not in delete_ops and key not in split_ops:
            update_ops[key] = (pnm, pamt, pdt, None)

    # Filter precedence: delete > split > reclassify > update
    for dk in delete_ops:
        split_ops.pop(dk, None)
        reclassify_ops.pop(dk, None)
        update_ops.pop(dk, None)
    for sk in split_ops:
        reclassify_ops.pop(sk, None)
        update_ops.pop(sk, None)
    for rk in reclassify_ops:
        update_ops.pop(rk, None)

    # Plan updates
    pending_updates: List[Tuple[str, str, int, Dict[str, Any]]] = []
    for (tbl_key, rid), (new_name, new_amt, new_date, new_addr) in sorted(update_ops.items()):
        tbl_name, name_col = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_name})").fetchall()}
        sel_date = "date_str, date_iso" if "date_str" in tcols and "date_iso" in tcols else "NULL, NULL"
        sel_addr = "address_raw" if "address_raw" in tcols else "NULL"
        row = conn.execute(
            f"SELECT {name_col}, amount, entity_id, cleaned_name, name_entity_key, {sel_date}, {sel_addr} FROM {tbl_name} WHERE id = ?",
            (rid,),
        ).fetchone()
        if not row:
            continue
        cur_name, cur_amt, cur_eid, cur_cname, cur_ekey, cur_dstr, cur_diso, cur_addr = row
        changes: Dict[str, Any] = {}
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
        if new_amt is not None and (cur_amt is None or int(cur_amt) != int(new_amt)):
            changes["amount"] = int(new_amt)
        if new_date is not None and "date_str" in tcols and (not cur_dstr or not str(cur_dstr).strip()):
            changes["date_str"] = new_date
            iso = _era_to_iso(new_date)
            if iso and "date_iso" in tcols:
                changes["date_iso"] = iso
        if new_addr is not None and "address_raw" in tcols and str(cur_addr or "") != new_addr and not str(cur_addr or "").strip():
            changes["address_raw"] = new_addr
        if changes:
            if cur_eid:
                candidate_eids.add(str(cur_eid))
            pending_updates.append((tbl_name, name_col, rid, changes))
    stats["updates_planned"] = len(pending_updates)

    # Plan reclassifies
    pending_reclassifies: List[Tuple[str, int, Optional[int]]] = []
    for (tbl_key, rid), new_amt in sorted(reclassify_ops.items()):
        tbl_name, _ = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        row = conn.execute(f"SELECT row_kind, amount, entity_id FROM {tbl_name} WHERE id = ?", (rid,)).fetchone()
        if not row:
            continue
        cur_rk, cur_amt, cur_eid = row
        need_rk = str(cur_rk or "") != "page_subtotal"
        need_amt = new_amt is not None and (cur_amt is None or int(cur_amt) != int(new_amt))
        if need_rk or need_amt:
            if cur_eid:
                candidate_eids.add(str(cur_eid))
            pending_reclassifies.append((tbl_name, rid, new_amt if need_amt else None))
    stats["reclassifies_planned"] = len(pending_reclassifies)

    # Plan deletes
    pending_deletes: List[Tuple[str, int]] = []
    for tbl_key, rid in sorted(delete_ops):
        tbl_name, _ = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        row = conn.execute(f"SELECT entity_id FROM {tbl_name} WHERE id = ?", (rid,)).fetchone()
        if row:
            if row[0]:
                candidate_eids.add(str(row[0]))
            pending_deletes.append((tbl_name, rid))
    stats["deletes_planned"] = len(pending_deletes)

    # Plan splits
    pending_splits: List[Tuple[str, int, List[Dict[str, Any]]]] = []
    for (tbl_key, rid), srows in sorted(split_ops.items()):
        tbl_name, _ = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        row = conn.execute(f"SELECT entity_id FROM {tbl_name} WHERE id = ?", (rid,)).fetchone()
        if row:
            if row[0]:
                candidate_eids.add(str(row[0]))
            pending_splits.append((tbl_name, rid, srows))
    stats["splits_planned"] = len(pending_splits)

    if not execute:
        return stats

    # Apply updates (50-row commits)
    for i in range(0, len(pending_updates), 50):
        chunk = pending_updates[i : i + 50]
        with conn:
            for tbl_name, _ncol, rid, changes in chunk:
                cols = list(changes.keys())
                sql = f"UPDATE {tbl_name} SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?"
                cur = conn.execute(sql, [changes[c] for c in cols] + [rid])
                stats["updates_applied"] += int(cur.rowcount or 0)

    # Apply reclassifies (50-row commits)
    for i in range(0, len(pending_reclassifies), 50):
        chunk = pending_reclassifies[i : i + 50]
        with conn:
            for tbl_name, rid, new_amt in chunk:
                if new_amt is not None:
                    cur = conn.execute(
                        f"UPDATE {tbl_name} SET row_kind = 'page_subtotal', amount = ? WHERE id = ?",
                        (int(new_amt), rid),
                    )
                else:
                    cur = conn.execute(
                        f"UPDATE {tbl_name} SET row_kind = 'page_subtotal' WHERE id = ?",
                        (rid,),
                    )
                stats["reclassifies_applied"] += int(cur.rowcount or 0)

    # Apply deletes (50-row commits)
    for i in range(0, len(pending_deletes), 50):
        chunk = pending_deletes[i : i + 50]
        with conn:
            for tbl_name, rid in chunk:
                cur = conn.execute(f"DELETE FROM {tbl_name} WHERE id = ?", (rid,))
                stats["deletes_applied"] += int(cur.rowcount or 0)

    # Apply splits atomically
    if pending_splits:
        with conn:
            for tbl_name, old_id, srows in pending_splits:
                if tbl_name == "form_15_political_expenses":
                    orig = conn.execute(
                        "SELECT report_uid, file_id, job_id, page_no, confidence, item_category, sub_category, extracted_at, row_kind "
                        "FROM form_15_political_expenses WHERE id = ?",
                        (old_id,),
                    ).fetchone()
                    if not orig:
                        continue
                    ruid, file_id, job_id, pno, conf, item_cat, sub_cat, ext_at, row_kind = orig
                    conn.execute("DELETE FROM form_15_political_expenses WHERE id = ?", (old_id,))
                    next_idx = int(
                        conn.execute(
                            "SELECT COALESCE(MAX(row_index), -1) FROM form_15_political_expenses WHERE report_uid=? AND file_id=? AND page_no=?",
                            (ruid, file_id, pno),
                        ).fetchone()[0]
                    ) + 1
                    for sub in srows:
                        nm = str(sub.get("payee_name_raw") or sub.get("donor_name_raw") or "").strip()
                        cn = clean_name(nm)
                        resolved = _resolve_target_eid(nm, canon_map, vtrans)
                        dstr = str(sub.get("date_str") or "").strip() or None
                        diso = _era_to_iso(dstr)
                        conn.execute(
                            """
                            INSERT INTO form_15_political_expenses(
                                report_uid, file_id, job_id, page_no, row_index, confidence,
                                raw_text, extracted_at, row_kind, item_category, sub_category,
                                purpose_raw, amount, date_str, date_iso, payee_name_raw, address_raw,
                                cleaned_name, name_entity_key, entity_id
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                ruid, file_id, job_id, pno, next_idx, conf,
                                f"[DROP221_SPLIT:{old_id}] {nm} | {sub['amount']}",
                                ext_at, row_kind or "detail", item_cat, sub_cat,
                                sub.get("purpose_raw"), int(sub["amount"]), dstr, diso,
                                nm, sub.get("address_raw") or "",
                                cn.cleaned_text, cn.entity_key, resolved,
                            ),
                        )
                        next_idx += 1
                    stats["splits_applied"] += 1
                elif tbl_name == "form_07_donations":
                    orig = conn.execute(
                        "SELECT report_uid, file_id, job_id, page_no, confidence, donor_category, extracted_at, row_kind "
                        "FROM form_07_donations WHERE id = ?",
                        (old_id,),
                    ).fetchone()
                    if not orig:
                        continue
                    ruid, file_id, job_id, pno, conf, donor_cat, ext_at, row_kind = orig
                    conn.execute("DELETE FROM form_07_donations WHERE id = ?", (old_id,))
                    next_idx = int(
                        conn.execute(
                            "SELECT COALESCE(MAX(row_index), -1) FROM form_07_donations WHERE report_uid=? AND file_id=? AND page_no=?",
                            (ruid, file_id, pno),
                        ).fetchone()[0]
                    ) + 1
                    for sub in srows:
                        nm = str(sub.get("donor_name_raw") or sub.get("payee_name_raw") or "").strip()
                        cn = clean_name(nm)
                        resolved = _resolve_target_eid(nm, canon_map, vtrans)
                        dstr = str(sub.get("date_str") or "").strip() or None
                        diso = _era_to_iso(dstr)
                        conn.execute(
                            """
                            INSERT INTO form_07_donations(
                                report_uid, file_id, job_id, page_no, row_index, confidence,
                                raw_text, extracted_at, row_kind, donor_category,
                                donor_name_raw, amount, date_str, date_iso, address_raw,
                                cleaned_name, name_entity_key, entity_id
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                ruid, file_id, job_id, pno, next_idx, conf,
                                f"[DROP221_SPLIT:{old_id}] {nm} | {sub['amount']}",
                                ext_at, row_kind or "detail", donor_cat,
                                nm, int(sub["amount"]), dstr, diso, sub.get("address_raw") or "",
                                cn.cleaned_text, cn.entity_key, resolved,
                            ),
                        )
                        next_idx += 1
                    stats["splits_applied"] += 1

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
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 221 repair: {dangling_after}")
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--public-db", default=str(pf_paths.get_default_public_db(REPO_ROOT)))
    parser.add_argument("--visual-dir", default=str(DEFAULT_VISUAL_DIR))
    args = parser.parse_args()

    conn = sqlite3.connect(args.base_db, timeout=60.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        stats = apply_drop221(
            conn,
            visual_dir=Path(args.visual_dir),
            pub_db_path=Path(args.public_db),
            execute=bool(args.execute),
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
