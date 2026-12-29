# -*- coding: utf-8 -*-
"""Drop 224: Cross-year (R5/R6/R8) PDF separation + P5 Unlisted Wave 4 fixes ($0.00).

Part A — Cross-year separation (from `cover_verdicts_c1..c3.json`):
  - Skips any report with NO `keep_r7`/`keep_r7_part` file on disk (e.g. `r4444` 自由民主党石巻市支部).
  - For every `detach_r6`/`detach_r5`/`detach_r4`/`detach_old` `file_id`:
      - Fails fast unless the report still retains >= 1 `keep_r7`/`keep_r7_part` row in `pdf_files`.
      - Deletes ONLY rows with `report_uid = ru AND file_id = old_fid` across all `form_*` tables.
      - Deletes the detached `pdf_files` entry and logs all removed metadata to
        `drop224_visual/detached_cross_year_files.json`.

Part B — P5 Unlisted Wave 4 visual verdicts (from `p5_verdicts_w1.json`, `p5_verdicts_w2.json`):
  - `r5489 p7` (`form_16_grants_detail`): replaces the 7 fused/corrupted rows (`33039..33045`)
    with the 12 visually verified handwritten rows summing to ¥479,000 exact (idempotent).
  - `update_name` / `update_name_and_amount`: updates raw/cleaned/key/amount/date/address and
    resolves `entity_id` to canonical `political_org` (or `NULL` for Stage 4 re-mint).
  - Strict zero-ref `status='active'` orphan cleanup (`entity_clusters` -> `entities`).
  - Fail-Fast `dangling_after == {}` assertion & strict idempotency on re-run (`0/0/0/0/0`).

Usage:
    python scripts/apply_drop224_cross_year_and_p5.py --dry-run
    python scripts/apply_drop224_cross_year_and_p5.py --execute
"""

from __future__ import annotations

import argparse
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
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio
from scripts.apply_drop220_inter_org_and_p5 import (
    TBL_CONFIG,
    _build_canonical_org_lookup,
    _count_entity_refs,
    _resolve_target_eid,
    audit_dangling_form_entity_ids,
)
from scripts.apply_drop221_outliers_and_p5 import _era_to_iso

DEFAULT_VISUAL_DIR = pf_paths.get_phase1_refresh_dir() / "drop224_visual"

DETACH_DECISIONS = frozenset({"detach_r6", "detach_r5", "detach_r4", "detach_old"})
KEEP_DECISIONS = frozenset({"keep_r7", "keep_r7_part"})

TABLE_FULL_TO_KEY: Dict[str, str] = {
    "form_05_grant_income": "form_05",
    "form_07_donations": "form_07",
    "form_14_ordinary_expenses": "form_14",
    "form_15_political_expenses": "form_15",
    "form_16_grants_detail": "form_16",
}


def _load_cover_verdicts(visual_dir: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx in range(1, 4):
        fp = visual_dir / f"cover_verdicts_c{idx}.json"
        if fp.is_file():
            out.extend(json.loads(fp.read_text(encoding="utf-8")))
    return out


def _load_p5_verdicts(visual_dir: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx in range(1, 3):
        fp = visual_dir / f"p5_verdicts_w{idx}.json"
        if fp.is_file():
            out.extend(json.loads(fp.read_text(encoding="utf-8")))
    return out


def _flush_if_needed(conn: sqlite3.Connection, pending: int, execute: bool, chunk: int = 50) -> int:
    if execute and pending >= chunk:
        conn.commit()
        return 0
    return pending


def _should_skip_address(addr: Optional[str]) -> bool:
    if not addr:
        return True
    s = str(addr).strip()
    return not s or s.lower() in ("null", "none") or len(s) < 3


def apply_drop224(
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
    form_tables_with_fid: List[Tuple[str, bool]] = []
    for t in sorted(existing_tables):
        if not t.startswith("form_"):
            continue
        cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({t})").fetchall()}
        if "report_uid" in cols and "file_id" in cols:
            form_tables_with_fid.append((t, "entity_id" in cols))

    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))
    canon_map = _build_canonical_org_lookup(conn, pub_db_path, vtrans)

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "detached_reports": 0,
        "detached_files_planned": 0,
        "detached_files_applied": 0,
        "detached_form_rows_deleted": 0,
        "skipped_no_r7_reports": [],
        "updates_planned": 0,
        "updates_applied": 0,
        "splits_planned": 0,
        "splits_applied": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    candidate_eids: Set[str] = set()
    detached_log: List[Dict[str, Any]] = []
    batch = 0

    def _safe_resolve_eid(cleaned_nm: str) -> Optional[str]:
        eid = _resolve_target_eid(cleaned_nm, canon_map, vtrans)
        if eid:
            row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
            if row and str(row[0]) == "active":
                return eid
        return None

    # --- PART A: Cross-year PDF separation ---
    cover_verdicts = _load_cover_verdicts(visual_dir)
    if "pdf_files" in existing_tables:
        for rep in cover_verdicts:
            ru = int(rep["report_uid"])
            keep_ids = {int(f["file_id"]) for f in rep["files"] if f["decision"] in KEEP_DECISIONS}
            detach_files = [f for f in rep["files"] if f["decision"] in DETACH_DECISIONS]
            if not detach_files:
                continue
            if not keep_ids:
                stats["skipped_no_r7_reports"].append(ru)
                continue
            # Fail-Fast guard: verify >= 1 keep_r7 file actually exists in pdf_files
            k_ph = ",".join(["?"] * len(keep_ids))
            live_keeps = conn.execute(
                f"SELECT COUNT(*) FROM pdf_files WHERE report_uid = ? AND file_id IN ({k_ph})",
                [ru] + sorted(keep_ids),
            ).fetchone()[0]
            if live_keeps < 1:
                raise RuntimeError(f"FAIL-FAST: report_uid={ru} has 0 live keep_r7 files in pdf_files!")

            rep_detached_any = False
            for df in detach_files:
                old_fid = int(df["file_id"])
                pf_row = conn.execute(
                    "SELECT file_id, file_path, file_hash, total_pages FROM pdf_files WHERE report_uid = ? AND file_id = ?",
                    (ru, old_fid),
                ).fetchone()
                if not pf_row:
                    continue
                rep_detached_any = True
                stats["detached_files_planned"] += 1
                per_tbl_deleted: Dict[str, int] = {}
                for tbl, has_eid in form_tables_with_fid:
                    cnt = conn.execute(
                        f"SELECT COUNT(*) FROM {tbl} WHERE report_uid = ? AND file_id = ?",
                        (ru, old_fid),
                    ).fetchone()[0]
                    if cnt > 0:
                        per_tbl_deleted[tbl] = int(cnt)
                        stats["detached_form_rows_deleted"] += int(cnt)
                        if execute:
                            if has_eid:
                                for (eid,) in conn.execute(
                                    f"SELECT DISTINCT entity_id FROM {tbl} WHERE report_uid = ? AND file_id = ? AND entity_id IS NOT NULL",
                                    (ru, old_fid),
                                ).fetchall():
                                    candidate_eids.add(str(eid))
                            conn.execute(
                                f"DELETE FROM {tbl} WHERE report_uid = ? AND file_id = ?",
                                (ru, old_fid),
                            )
                if execute:
                    conn.execute(
                        "DELETE FROM pdf_files WHERE report_uid = ? AND file_id = ?",
                        (ru, old_fid),
                    )
                    stats["detached_files_applied"] += 1
                    batch = _flush_if_needed(conn, batch + 1, execute)
                detached_log.append(
                    {
                        "report_uid": ru,
                        "file_id": old_fid,
                        "decision": df["decision"],
                        "printed_year": df.get("printed_year"),
                        "file_path": pf_row[1],
                        "file_hash": pf_row[2],
                        "total_pages": pf_row[3],
                        "deleted_rows_by_table": per_tbl_deleted,
                    }
                )
            if rep_detached_any:
                stats["detached_reports"] += 1

    if execute and detached_log:
        conn.commit()
        batch = 0
        atomic_write_json(visual_dir / "detached_cross_year_files.json", detached_log)

    # --- PART B: P5 Unlisted Wave 4 visual verdicts ---
    p5_verdicts = _load_p5_verdicts(visual_dir)
    for rec in p5_verdicts:
        tbl_full = str(rec.get("table") or "")
        tbl_key = TABLE_FULL_TO_KEY.get(tbl_full)
        if not tbl_key or tbl_full not in existing_tables:
            continue
        _tbl_name, name_col = TBL_CONFIG[tbl_key]
        rid = int(rec["row_id"])
        action = str(rec.get("action") or "")

        tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_full})").fetchall()}
        addr_col = "office_address_raw" if "office_address_raw" in tcols else ("address_raw" if "address_raw" in tcols else None)

        if action == "split_rows":
            splits = rec.get("splits") or []
            if not splits:
                continue
            parent = conn.execute(f"SELECT * FROM {tbl_full} WHERE id = ?", (rid,)).fetchone()
            if not parent:
                continue
            col_names = [str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_full})").fetchall()]
            pdict = dict(zip(col_names, parent))
            stats["splits_planned"] += 1
            if execute:
                # Special clean replacement for r5489 p7 (remove all 7 fused/garbled rows 33039..33045 -> 12 exact rows ¥479,000)
                if int(rec.get("report_uid") or 0) == 5489 and int(rec.get("page_no") or 0) == 7 and tbl_full == "form_16_grants_detail":
                    for (eid,) in conn.execute(
                        "SELECT DISTINCT entity_id FROM form_16_grants_detail WHERE report_uid=5489 AND page_no=7 AND entity_id IS NOT NULL"
                    ).fetchall():
                        candidate_eids.add(str(eid))
                    conn.execute("DELETE FROM form_16_grants_detail WHERE report_uid=5489 AND page_no=7")
                else:
                    if pdict.get("entity_id"):
                        candidate_eids.add(str(pdict["entity_id"]))
                    conn.execute(f"DELETE FROM {tbl_full} WHERE id = ?", (rid,))

                for sidx, sp in enumerate(splits):
                    s_name = str(sp["name"]).strip()
                    s_amt = int(sp["amount"])
                    s_date = sp.get("date_str")
                    s_addr = sp.get("address_raw")
                    cn = clean_name(s_name)
                    new_row = dict(pdict)
                    new_row.pop("id", None)
                    new_row[name_col] = s_name
                    new_row["cleaned_name"] = cn.cleaned_text
                    new_row["name_entity_key"] = cn.entity_key
                    new_row["amount"] = s_amt
                    if "row_index" in new_row:
                        new_row["row_index"] = sidx
                    if "date_str" in new_row and s_date:
                        new_row["date_str"] = str(s_date)
                        if "date_iso" in new_row:
                            new_row["date_iso"] = _era_to_iso(str(s_date)) or new_row.get("date_iso")
                    if addr_col and s_addr:
                        new_row[addr_col] = str(s_addr)
                    new_row["entity_id"] = _safe_resolve_eid(cn.cleaned_text)
                    new_row["raw_text"] = f"DROP224_SPLIT|{s_name}|{s_amt}|{s_date or ''}"
                    ins_cols = list(new_row.keys())
                    conn.execute(
                        f"INSERT INTO {tbl_full} ({', '.join(ins_cols)}) VALUES ({', '.join(['?']*len(ins_cols))})",
                        [new_row[c] for c in ins_cols],
                    )
                stats["splits_applied"] += 1
                batch = _flush_if_needed(conn, batch + 1, execute)
            continue

        if action in ("update_name", "update_amount", "update_name_and_amount"):
            sel_cols = [name_col, "cleaned_name", "name_entity_key", "amount", "entity_id"]
            if "date_str" in tcols:
                sel_cols.append("date_str")
            if "date_iso" in tcols:
                sel_cols.append("date_iso")
            if addr_col:
                sel_cols.append(addr_col)
            row = conn.execute(f"SELECT {', '.join(sel_cols)} FROM {tbl_full} WHERE id = ?", (rid,)).fetchone()
            if not row:
                # May already have been deleted as part of Part A cross-year detachment (e.g. r4330 fid=14552)
                continue
            rdict = dict(zip(sel_cols, row))
            changes: Dict[str, Any] = {}

            if action in ("update_name", "update_name_and_amount"):
                new_raw = str(rec.get("verified_name") or "").strip()
                if new_raw:
                    cn = clean_name(new_raw)
                    if rdict[name_col] != new_raw:
                        changes[name_col] = new_raw
                    if rdict["cleaned_name"] != cn.cleaned_text:
                        changes["cleaned_name"] = cn.cleaned_text
                    if rdict["name_entity_key"] != cn.entity_key:
                        changes["name_entity_key"] = cn.entity_key
                    new_eid = _safe_resolve_eid(cn.cleaned_text)
                    if new_eid is not None and rdict["entity_id"] != new_eid:
                        changes["entity_id"] = new_eid
                    elif new_eid is None and rdict["entity_id"] and (rdict["cleaned_name"] != cn.cleaned_text):
                        changes["entity_id"] = None

            if action in ("update_amount", "update_name_and_amount") and rec.get("verified_amount") is not None:
                v_amt = int(rec["verified_amount"])
                if rdict["amount"] != v_amt:
                    changes["amount"] = v_amt

            v_date = rec.get("verified_date_str")
            if v_date and "date_str" in tcols and not rdict.get("date_str"):
                changes["date_str"] = str(v_date)
                v_iso = _era_to_iso(str(v_date))
                if v_iso and "date_iso" in tcols:
                    changes["date_iso"] = v_iso

            v_addr = rec.get("verified_address")
            if addr_col and not _should_skip_address(v_addr):
                cur_addr = str(rdict.get(addr_col) or "")
                # Fix empty or duplicated-name-in-address or known corrupted addresses
                if not cur_addr or (rdict.get(name_col) and str(rdict[name_col])[:6] in cur_addr and len(cur_addr) > 15):
                    changes[addr_col] = str(v_addr).strip()

            if changes:
                if "entity_id" in changes and rdict.get("entity_id"):
                    candidate_eids.add(str(rdict["entity_id"]))
                stats["updates_planned"] += 1
                if execute:
                    sets = ", ".join(f"{k}=?" for k in changes)
                    conn.execute(f"UPDATE {tbl_full} SET {sets} WHERE id = ?", list(changes.values()) + [rid])
                    stats["updates_applied"] += 1
                    batch = _flush_if_needed(conn, batch + 1, execute)

    # --- PART C: Strict zero-ref status='active' orphan cleanup ---
    if execute:
        conn.commit()
        for eid in sorted(candidate_eids):
            ent = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
            if not ent or str(ent[0]) != "active":
                continue
            if _count_entity_refs(conn, eid, existing_tables) == 0:
                if has_clusters:
                    conn.execute("DELETE FROM entity_clusters WHERE entity_id = ?", (eid,))
                conn.execute("DELETE FROM entities WHERE entity_id = ? AND status = 'active'", (eid,))
                stats["deleted_zero_ref_entities"] += 1
        conn.commit()

    stats["dangling_after"] = audit_dangling_form_entity_ids(conn)
    if execute and stats["dangling_after"]:
        raise RuntimeError(f"FAIL-FAST: dangling entity_ids remain after Drop 224: {stats['dangling_after']}")
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Apply Drop 224 cross-year PDF separation and P5 Wave 4 fixes")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--dry-run", action="store_true")
    grp.add_argument("--execute", action="store_true")
    parser.add_argument("--base-db", type=Path, default=pf_paths.get_phase1_refresh_dir() / "base.db")
    parser.add_argument("--public-db", type=Path, default=pf_paths.get_default_public_db())
    parser.add_argument("--visual-dir", type=Path, default=DEFAULT_VISUAL_DIR)
    args = parser.parse_args()

    conn = sqlite3.connect(str(args.base_db), timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        res = apply_drop224(
            conn,
            visual_dir=args.visual_dir,
            pub_db_path=args.public_db if args.public_db.is_file() else None,
            execute=args.execute,
        )
    finally:
        conn.close()
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
