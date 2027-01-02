# -*- coding: utf-8 -*-
"""Drop 234: Surgical idempotent repairs for P5 Wave 10 visually verified rows (200 DPI).

Loads scripts/drop234_wave10_plan.json generated strictly from 20 visual-audit shards (~295 pages).
Default mode is --dry-run (read-only counts). Pass --execute to write atomically.
Run twice against any DB to verify Run 2 reports strict 0 across all counters.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso

configure_utf8_stdio()

DEFAULT_PLAN_JSON = Path(__file__).resolve().parent / "drop234_wave10_plan.json"

TABLE_COLS: Dict[str, Tuple[str, str, str, str, str]] = {
    "form_05_grant_income": ("grantor_name_raw", "office_address_raw", "amount", "date_str", "entity_id"),
    "form_07_donations": ("donor_name_raw", "address_raw", "amount", "date_str", "entity_id"),
    "form_11_party_payments": ("payer_name_raw", "address_raw", "amount", "date_str", "entity_id"),
    "form_14_ordinary_expenses": ("payee_name_raw", "address_raw", "amount", "date_str", "entity_id"),
    "form_15_political_expenses": ("payee_name_raw", "address_raw", "amount", "date_str", "entity_id"),
    "form_16_grants_detail": ("recipient_name_raw", "office_address_raw", "amount", "date_str", "entity_id"),
}


def _all_entity_ref_columns(conn: sqlite3.Connection) -> List[Tuple[str, str]]:
    refs: List[Tuple[str, str]] = []
    for (tbl,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        if tbl in ("entities", "entity_clusters", "entity_sequences") or tbl.startswith("core_"):
            continue
        for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall():
            if c[1] in ("entity_id", "org_entity_id"):
                refs.append((tbl, c[1]))
    return refs


def _table_cols(conn: sqlite3.Connection, tbl: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}


def _check_dangling(conn: sqlite3.Connection, ref_cols: List[Tuple[str, str]]) -> Dict[str, int]:
    dangling: Dict[str, int] = {}
    for tbl, col in ref_cols:
        cnt = conn.execute(
            f"SELECT COUNT(*) FROM {tbl} t WHERE t.{col} IS NOT NULL AND t.{col} != '' "
            f"AND NOT EXISTS (SELECT 1 FROM entities e WHERE e.entity_id = t.{col})"
        ).fetchone()[0]
        if cnt:
            dangling[f"{tbl}.{col}"] = int(cnt)
    return dangling


def _entity_exists(conn: sqlite3.Connection, eid: str) -> bool:
    return conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (eid,)).fetchone() is not None


def _count_entity_refs(conn: sqlite3.Connection, eids: List[str], ref_cols: List[Tuple[str, str]]) -> Dict[str, int]:
    counts: Dict[str, int] = {e: 0 for e in eids}
    if not eids:
        return counts
    for i in range(0, len(eids), 400):
        chunk = eids[i : i + 400]
        ph = ",".join(["?"] * len(chunk))
        for tbl, col in ref_cols:
            for eid, cnt in conn.execute(
                f"SELECT {col}, COUNT(*) FROM {tbl} WHERE {col} IN ({ph}) GROUP BY {col}",
                chunk,
            ).fetchall():
                if eid in counts:
                    counts[eid] += int(cnt)
    return counts


def apply_drop234_wave10(
    base_db_path: Path,
    *,
    plan_json_path: Path = DEFAULT_PLAN_JSON,
    execute: bool = False,
) -> Dict[str, Any]:
    plan = json.loads(plan_json_path.read_text(encoding="utf-8"))
    if execute:
        conn = sqlite3.connect(str(base_db_path), timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
    else:
        conn = sqlite3.connect(f"file:{base_db_path.resolve()}?mode=ro", uri=True, timeout=60.0)
        conn.execute("PRAGMA busy_timeout=60000")

    now = utc_now_iso()
    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "row_updates": 0,
        "row_deletes": 0,
        "row_splits": 0,
        "split_inserted_rows": 0,
        "entity_type_updates": 0,
        "donor_cat_updates": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_after": {},
    }

    try:
        ref_cols = _all_entity_ref_columns(conn)
        table_col_cache: Dict[str, set[str]] = {}
        for tbl in TABLE_COLS:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone():
                table_col_cache[tbl] = _table_cols(conn, tbl)

        if execute:
            conn.execute("BEGIN")

        # 1. ROW_UPDATES
        for u in plan.get("row_updates", []):
            tbl = u["table"]
            if tbl not in table_col_cache:
                continue
            rid = int(u["id"])
            ruid = int(u["report_uid"])
            nmc, adc, amtc, dtc, eidc = TABLE_COLS[tbl]
            tcols = table_col_cache[tbl]
            row = conn.execute(
                f"SELECT {nmc}, {adc}, {amtc}, {dtc}, {eidc}"
                + (", row_kind" if "row_kind" in tcols else ", NULL")
                + f" FROM {tbl} WHERE id = ? AND report_uid = ?",
                (rid, ruid),
            ).fetchone()
            if row is None:
                continue
            c_nm, c_ad, c_amt, c_dt, c_eid, c_rk = row
            sets: List[str] = []
            vals: List[Any] = []
            name_changed = False
            addr_changed = False
            if u.get("name") is not None and u["name"] != c_nm:
                sets.append(f"{nmc} = ?")
                vals.append(u["name"])
                name_changed = True
            if u.get("addr") is not None and adc in tcols and u["addr"] != c_ad:
                sets.append(f"{adc} = ?")
                vals.append(u["addr"])
                addr_changed = True
            if u.get("amount") is not None and int(u["amount"]) != c_amt:
                sets.append(f"{amtc} = ?")
                vals.append(int(u["amount"]))
            if u.get("date") is not None and dtc in tcols and u["date"] != c_dt:
                sets.append(f"{dtc} = ?")
                vals.append(u["date"])
            if u.get("row_kind") is not None and "row_kind" in tcols and u["row_kind"] != c_rk:
                sets.append("row_kind = ?")
                vals.append(str(u["row_kind"]))
            if u.get("eid") is not None and eidc in tcols:
                target_eid = str(u["eid"])
                if _entity_exists(conn, target_eid) and target_eid != c_eid:
                    sets.append(f"{eidc} = ?")
                    vals.append(target_eid)
            elif u.get("clear_eid") and eidc in tcols and c_eid is not None:
                sets.append(f"{eidc} = NULL")
            if name_changed and "cleaned_name" in tcols:
                sets.append("cleaned_name = NULL")
            if addr_changed and "cleaned_address" in tcols:
                sets.append("cleaned_address = NULL")
            if not sets:
                continue
            stats["row_updates"] += 1
            if execute:
                vals.extend([rid, ruid])
                conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ? AND report_uid = ?", vals)

        # 2. ROW_DELETES
        for tbl, rid, ruid in plan.get("row_deletes", []):
            if tbl not in table_col_cache:
                continue
            exists = conn.execute(
                f"SELECT 1 FROM {tbl} WHERE id = ? AND report_uid = ?",
                (int(rid), int(ruid)),
            ).fetchone()
            if exists is None:
                continue
            stats["row_deletes"] += 1
            if execute:
                conn.execute(f"DELETE FROM {tbl} WHERE id = ? AND report_uid = ?", (int(rid), int(ruid)))

        # 3. ROW_SPLITS (copy template metadata columns from original row, delete original, insert parts)
        for sp in plan.get("row_splits", []):
            tbl = sp["table"]
            if tbl not in table_col_cache:
                continue
            rid = int(sp["id"])
            ruid = int(sp["report_uid"])
            parts = sp.get("parts") or []
            if not parts:
                continue
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall() if r[1] != "id"]
            row = conn.execute(
                f"SELECT {', '.join(cols)} FROM {tbl} WHERE id = ? AND report_uid = ?",
                (rid, ruid),
            ).fetchone()
            if row is None:
                continue
            stats["row_splits"] += 1
            stats["split_inserted_rows"] += len(parts)
            if execute:
                nmc, adc, amtc, dtc, eidc = TABLE_COLS[tbl]
                base_dict = dict(zip(cols, row))
                conn.execute(f"DELETE FROM {tbl} WHERE id = ? AND report_uid = ?", (rid, ruid))
                ph = ",".join(["?"] * len(cols))
                for p in parts:
                    d = dict(base_dict)
                    if nmc in d and p.get("name") is not None:
                        d[nmc] = p["name"]
                    if adc in d and p.get("addr") is not None:
                        d[adc] = p["addr"]
                    if amtc in d and p.get("amount") is not None:
                        d[amtc] = int(p["amount"])
                    if dtc in d and p.get("date") is not None:
                        d[dtc] = p["date"]
                    if "donor_category" in d and p.get("donor_category") is not None:
                        d["donor_category"] = str(p["donor_category"])
                    if "row_kind" in d and p.get("row_kind") is not None:
                        d["row_kind"] = str(p["row_kind"])
                    if eidc in d:
                        pe = p.get("eid")
                        d[eidc] = str(pe) if (pe and _entity_exists(conn, str(pe))) else None
                    for clear_col in ("cleaned_name", "cleaned_address"):
                        if clear_col in d:
                            d[clear_col] = None
                    conn.execute(
                        f"INSERT INTO {tbl} ({', '.join(cols)}) VALUES ({ph})",
                        [d[c] for c in cols],
                    )

        # 4. ENTITY_TYPE_UPDATES
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entities'").fetchone():
            ecols = _table_cols(conn, "entities")
            for eid, new_type in plan.get("entity_type_updates", []):
                cur = conn.execute("SELECT entity_type FROM entities WHERE entity_id = ?", (eid,)).fetchone()
                if cur is None or cur[0] == new_type:
                    continue
                stats["entity_type_updates"] += 1
                if execute:
                    if "updated_at" in ecols:
                        conn.execute(
                            "UPDATE entities SET entity_type = ?, updated_at = ? WHERE entity_id = ?",
                            (new_type, now, eid),
                        )
                    else:
                        conn.execute("UPDATE entities SET entity_type = ? WHERE entity_id = ?", (new_type, eid))

        # 5. DONOR_CAT_UPDATES (supports both row-level dict and legacy page-level [tbl, ruid, page_no, new_cat])
        for item in plan.get("donor_cat_updates", []):
            if isinstance(item, dict):
                tbl = item["table"]
                ruid = int(item["report_uid"])
                rid = int(item["id"])
                new_cat = str(item["new_cat"])
                if tbl not in table_col_cache or "donor_category" not in table_col_cache[tbl]:
                    continue
                row = conn.execute(
                    f"SELECT COALESCE(donor_category, '') FROM {tbl} WHERE id = ? AND report_uid = ?",
                    (rid, ruid),
                ).fetchone()
                if row is None or row[0] == new_cat:
                    continue
                stats["donor_cat_updates"] += 1
                if execute:
                    conn.execute(
                        f"UPDATE {tbl} SET donor_category = ? WHERE id = ? AND report_uid = ?",
                        (new_cat, rid, ruid),
                    )
            else:
                tbl, ruid, pg, new_cat = item
                if tbl not in table_col_cache or "donor_category" not in table_col_cache[tbl]:
                    continue
                cnt = conn.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE report_uid = ? AND page_no = ? AND COALESCE(donor_category, '') != ?",
                    (int(ruid), int(pg), new_cat),
                ).fetchone()[0]
                if not cnt:
                    continue
                stats["donor_cat_updates"] += int(cnt)
                if execute:
                    conn.execute(
                        f"UPDATE {tbl} SET donor_category = ? WHERE report_uid = ? AND page_no = ? AND COALESCE(donor_category, '') != ?",
                        (new_cat, int(ruid), int(pg), new_cat),
                    )

        # 6. ORPHAN_CANDIDATES (delete strictly only if 0 references remain across ALL tables)
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entities'").fetchone():
            cands = [str(e) for e in plan.get("orphan_candidates", []) if _entity_exists(conn, str(e))]
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_organizations'").fetchone():
                core_set = {
                    str(r[0]) for r in conn.execute("SELECT entity_id FROM core_organizations").fetchall() if r[0]
                }
                cands = [e for e in cands if e not in core_set]
            ref_counts = _count_entity_refs(conn, cands, ref_cols)
            zero_ref = [e for e in cands if ref_counts.get(e, 0) == 0]
            stats["deleted_zero_ref_entities"] = len(zero_ref)
            if execute and zero_ref:
                has_ec = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entity_clusters'").fetchone() is not None
                for i in range(0, len(zero_ref), 400):
                    chunk = zero_ref[i : i + 400]
                    ph = ",".join(["?"] * len(chunk))
                    if has_ec:
                        conn.execute(f"DELETE FROM entity_clusters WHERE entity_id IN ({ph})", chunk)
                    conn.execute(f"DELETE FROM entities WHERE entity_id IN ({ph})", chunk)

        dangling = _check_dangling(conn, ref_cols)
        stats["dangling_after"] = dangling
        if execute:
            if dangling:
                conn.execute("ROLLBACK")
                raise RuntimeError(f"[FAIL-FAST] Dangling entity references detected, rolled back: {dangling}")
            conn.commit()
    except Exception:
        if execute and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply Drop 234 P5 Wave 10 visually verified repairs.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--plan-json", default=str(DEFAULT_PLAN_JSON))
    parser.add_argument("--execute", action="store_true", help="Write changes atomically (default: read-only dry-run)")
    args = parser.parse_args()

    res = apply_drop234_wave10(
        Path(args.base_db),
        plan_json_path=Path(args.plan_json),
        execute=bool(args.execute),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
