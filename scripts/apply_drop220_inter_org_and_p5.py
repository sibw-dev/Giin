# -*- coding: utf-8 -*-
"""Drop 220: Visually verified inter-org mismatch & P5 unlisted fixes ($0.00).

Applies:
  1. Group A (`results_grpA.json`): form_07 / form_05 ditto/overwrite & OCR fixes
     (u9504 ¥224.2M, u9478 ¥30M, u9920 ¥10M, u9416 ¥23M+, u13555 TKC 13 orgs ¥37.2M,
      u13328 5 orgs ¥10.1M, u13547 2 orgs ¥4.7M, u12693 2 orgs ¥4.2M, u9468 f9515 p4 14 rows,
      u800 p7/p9 6 rows, u4540 p13 12 rows, u22463 ¥5M, u3833 ¥3M, u9532 p43, u5745 p4,
      u8306 f8328 p5 9 crossed-out rows deleted).
  2. Group B (`results_grpB1..B3.json`): u9691 (自民党本部) 100 right-truncated / OCR-clipped
     branch rows (¥282.8M) restored to exact printed official branch names.
  3. Group C (`results_grpC.json` + `verify_u9701_p003.png`):
     - u9468 f9516 p80 phantom rows id=560776 (¥112.1M) & id=560777 (¥1.10B) deleted.
     - u692 p12 fused row id=512032 (¥5.22B) split into 3 verified rows (¥303,942).
     - u1104 p6 fused row id=240974 (¥1.00B) split into 4 verified rows (¥221,850).
     - u7510 p56 id=307403: ¥11,842,050 信政会 -> ¥842,050 美光印刷㈱.
     - u9532 f9605 p77 id=361983: ¥121,610,694 -> ¥21,610,694 (-¥100M).
     - u1610 p208 id=248518: ¥13,886,303 -> ¥3,886,303 (-¥10M); id=248520: ¥44,564,654 -> ¥4,564,654 (-¥40M).
     - u1612 p172 id=248593: ¥42,069,373 -> ¥2,069,373 (-¥40M); id=248595: ¥658,550 -> ¥1,658,550 (+¥1M).
     - u11621 p57-58 id=435957: ¥51,950,000 -> ¥5,950,000; id=435973: NULL -> ¥13,000,000; id=435976: ¥110,000 -> ¥11,000,000.
     - u22425 p27 id=574455/574458 -> 自由民主党東京都参議院比例区第五十八支部; id=574456 -> 第二十支部.
     - u9701 p3 id=61696/61700 -> 自由民主党東京都参議院比例区第三十四支部 (verified via verify_u9701_p003.png).
  4. Strict unique 1-hop entity merges for unambiguous variant-kanji / trailing-事務局 P5 duplicates
     (resolved against public.db:organizations; multi-pref homonyms like 真政会/新風会/地域政策研究会 untouched).
  5. Strict zero-ref orphan entity deletion (entity_clusters -> entities; respects status CHECK) & zero dangling assert.

Usage:
    python scripts/apply_drop220_inter_org_and_p5.py --dry-run
    python scripts/apply_drop220_inter_org_and_p5.py --execute
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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

DEFAULT_VISUAL_DIR = pf_paths.get_phase1_refresh_dir() / "drop220_visual"

ALL_REF_TABLES: Tuple[Tuple[str, str], ...] = (
    ("form_01_cover", "org_entity_id"),
    ("form_04_loans", "entity_id"),
    ("form_05_grant_income", "entity_id"),
    ("form_07_donations", "entity_id"),
    ("form_08_donation_mediation", "entity_id"),
    ("form_11_party_payments", "entity_id"),
    ("form_12_party_mediation", "entity_id"),
    ("form_14_ordinary_expenses", "entity_id"),
    ("form_15_political_expenses", "entity_id"),
    ("form_16_grants_detail", "entity_id"),
    ("base_reports", "org_entity_id"),
)

TBL_CONFIG: Dict[str, Tuple[str, str]] = {
    "form_05": ("form_05_grant_income", "grantor_name_raw"),
    "form_07": ("form_07_donations", "donor_name_raw"),
    "form_15": ("form_15_political_expenses", "payee_name_raw"),
    "form_16": ("form_16_grants_detail", "recipient_name_raw"),
}

# Verified targeted Group C row overrides: (tbl_key, id, new_name_or_None, new_amount_or_None, note)
GROUP_C_UPDATES: Tuple[Tuple[str, int, Optional[str], Optional[int], str], ...] = (
    ("form_15", 307403, "美光印刷㈱", 842_050, "u7510 p56 row6: dashed lines misread as leading 11"),
    ("form_15", 361983, None, 21_610_694, "u9532 f9605 p77 row526: vertical rule misread as leading 1 (+100M)"),
    ("form_15", 248518, None, 3_886_303, "u1610 f1631 p208 row10: handwritten tick misread as leading 1 (+10M)"),
    ("form_15", 248520, None, 4_564_654, "u1610 f1631 p208 row12: handwritten tick misread as leading 4 (+40M)"),
    ("form_15", 248593, None, 2_069_373, "u1612 f1633 p172 row6: handwritten tick misread as leading 4 (+40M)"),
    ("form_15", 248595, None, 1_658_550, "u1612 f1633 p172 row8: dropped leading 1 (-1M)"),
    ("form_15", 435957, None, 5_950_000, "u11621 p57 row1: printed 5,950,000 misread as 51,950,000"),
    ("form_15", 435973, None, 13_000_000, "u11621 p58 row16: NULL -> printed 13,000,000"),
    ("form_15", 435976, None, 11_000_000, "u11621 p58 row19: 110,000 -> printed 11,000,000"),
    ("form_15", 574455, "自由民主党東京都参議院比例区第五十八支部", None, "u22425 p27 row1: OCR 五一八 -> 五十八"),
    ("form_15", 574456, "自由民主党東京都参議院比例区第二十支部", None, "u22425 p27 row2: OCR 第二一 -> 第二十"),
    ("form_15", 574458, "自由民主党東京都参議院比例区第五十八支部", None, "u22425 p27 row4: OCR 五一八 -> 五十八"),
    ("form_05", 61696, "自由民主党東京都参議院比例区第三十四支部", None, "u9701 f11615 p3 row4: OCR 自主/三十九 -> 自由/三十四"),
    ("form_05", 61700, "自由民主党東京都参議院比例区第三十四支部", None, "u9701 f11615 p3 row8: OCR 自主/三十九 -> 自由/三十四"),
)

# Phantom garbage rows to DELETE: (tbl_key, id, note)
PHANTOM_DELETES: Tuple[Tuple[str, int, str], ...] = (
    ("form_15", 560776, "u9468 f9516 p80 phantom fused ¥112.1M"),
    ("form_15", 560777, "u9468 f9516 p80 phantom ¥1.10B ARERE TORESTARE"),
)

# Fused rows to replace with exact visually verified sub-rows
FUSED_SPLITS: Dict[int, List[Dict[str, Any]]] = {
    512032: [  # u692 p12: 3 real rows totaling ¥303,942
        {"purpose_raw": "飲物", "amount": 104_252, "date_str": "R7/1/27", "date_iso": "2025-01-27", "payee_name_raw": "石橋商事(株)", "address_raw": "枝幸郡枝幸町梅ヶ枝町180番地1"},
        {"purpose_raw": "オードブル", "amount": 145_100, "date_str": "R7/1/28", "date_iso": "2025-01-28", "payee_name_raw": "(有)きたや", "address_raw": "枝幸郡枝幸町栄町469番地1"},
        {"purpose_raw": "会場料", "amount": 54_590, "date_str": "R7/1/28", "date_iso": "2025-01-28", "payee_name_raw": "指定管理者シビル開発", "address_raw": "枝幸郡枝幸町本町"},
    ],
    240974: [  # u1104 p6: 4 real rows totaling ¥221,850
        {"purpose_raw": "飲食代", "amount": 50_200, "date_str": "R6/2/27", "date_iso": "2024-02-27", "payee_name_raw": "焼肉光園", "address_raw": "紋別市幸町6丁目2-2"},
        {"purpose_raw": "飲食代", "amount": 57_500, "date_str": "R6/5/10", "date_iso": "2024-05-10", "payee_name_raw": "有限会社政寿司", "address_raw": "紋別市幸町6丁目"},
        {"purpose_raw": "飲食代", "amount": 53_100, "date_str": "R6/8/1", "date_iso": "2024-08-01", "payee_name_raw": "焼肉光園", "address_raw": "紋別市幸町6丁目2-2"},
        {"purpose_raw": "飲食代", "amount": 61_050, "date_str": "R6/12/20", "date_iso": "2024-12-20", "payee_name_raw": "ホテルオホーツクパレス紋別 みゆき観光開発株式会社", "address_raw": "北海道紋別市幸町5-1-35"},
    ],
}

# Strictly unambiguous old-kanji / verified same-entity P5 duplicates -> canonical unique org in public.db:organizations
EXPLICIT_UNIQUE_MERGES: Tuple[Tuple[str, str], ...] = (
    ("D000000001664", "D000000046175"),  # 北海道藥剤師連盟 -> 北海道薬剤師連盟
    ("D000000040278", "D000000008101"),  # 高鳥修一後援会 -> 髙鳥修一後援会
    ("D000000000547", "D000000000541"),  # 山下雄平後援会 (Tokyo office -> Saga HQ)
    ("D000000008152", "D000000005038"),  # 都工組政治連盟 (exact same street address 中央区築地3-4-13)
    ("D000000000974", "D000000005337"),  # 未来総合研究会 (都城市妻ヶ丘町48-12 / 長峯誠)
)


def _norm_key(s: str, vtrans: Dict[int, str]) -> str:
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(s or ""))).translate(vtrans)


def _count_entity_refs(conn: sqlite3.Connection, entity_id: str, existing_tables: Set[str]) -> int:
    total = 0
    for tbl, col in ALL_REF_TABLES:
        if tbl not in existing_tables:
            continue
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {col} = ?", (entity_id,)).fetchone()[0]
        total += int(cnt or 0)
    return total


def audit_dangling_form_entity_ids(conn: sqlite3.Connection) -> Dict[str, List[Tuple[str, int]]]:
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    dangling: Dict[str, List[Tuple[str, int]]] = {}
    for tbl, col in ALL_REF_TABLES:
        if tbl not in existing_tables or tbl == "base_reports":
            continue
        rows = conn.execute(
            f"""
            SELECT f.{col}, COUNT(*) AS cnt
            FROM {tbl} f
            LEFT JOIN entities e ON e.entity_id = f.{col}
            WHERE f.{col} IS NOT NULL AND TRIM(f.{col}) != '' AND e.entity_id IS NULL
            GROUP BY f.{col}
            ORDER BY f.{col}
            """
        ).fetchall()
        if rows:
            dangling[tbl] = [(str(r[0]), int(r[1])) for r in rows]
    return dangling


def _build_canonical_org_lookup(
    base_conn: sqlite3.Connection,
    pub_db_path: Optional[Path],
    vtrans: Dict[int, str],
) -> Dict[str, str]:
    """Build strictly UNIQUE reconcile_key/norm_name -> active unique_entity_id map."""
    by_key: Dict[str, Set[str]] = {}
    active_eids = {
        str(r[0])
        for r in base_conn.execute("SELECT entity_id FROM entities WHERE status = 'active'").fetchall()
    }

    def _add(nm: str, eid: str) -> None:
        if not nm or not eid or eid not in active_eids:
            return
        nk = _norm_key(nm, vtrans)
        if nk:
            by_key.setdefault(nk, set()).add(eid)
        rk = build_political_org_reconcile_key(nm)
        if rk:
            by_key.setdefault(rk, set()).add(eid)

    if pub_db_path and pub_db_path.is_file():
        pconn = sqlite3.connect(f"file:{pub_db_path}?mode=ro", uri=True, timeout=30.0)
        try:
            for eid, nm in pconn.execute("SELECT unique_entity_id, org_name FROM organizations").fetchall():
                _add(str(nm or ""), str(eid or ""))
        finally:
            pconn.close()
    else:
        for eid, nm in base_conn.execute(
            "SELECT org_entity_id, org_name_listed FROM base_reports WHERE org_entity_id IS NOT NULL"
        ).fetchall():
            _add(str(nm or ""), str(eid or ""))

    return {k: next(iter(v)) for k, v in by_key.items() if len(v) == 1}


def _resolve_target_eid(new_name: str, canon_map: Dict[str, str], vtrans: Dict[int, str]) -> Optional[str]:
    nk = _norm_key(new_name, vtrans)
    if nk in canon_map:
        return canon_map[nk]
    rk = build_political_org_reconcile_key(new_name)
    if rk in canon_map:
        return canon_map[rk]
    return None


def _repoint_merge_1hop(
    conn: sqlite3.Connection,
    old_eid: str,
    new_eid: str,
    existing_tables: Set[str],
    has_clusters: bool,
    has_redirects: bool,
) -> int:
    """Repoint all refs from old_eid to new_eid (1-hop flattened) and mark old_eid merged."""
    if old_eid == new_eid:
        return 0
    old_row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (old_eid,)).fetchone()
    new_row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (new_eid,)).fetchone()
    if not old_row or not new_row or str(new_row[0]) != "active":
        return 0

    moved = 0
    for tbl, col in ALL_REF_TABLES:
        if tbl not in existing_tables:
            continue
        cur = conn.execute(f"UPDATE {tbl} SET {col} = ? WHERE {col} = ?", (new_eid, old_eid))
        moved += int(cur.rowcount or 0)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if has_clusters:
        cl_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(entity_clusters)").fetchall()}
        if "updated_at" in cl_cols and "reason" in cl_cols:
            conn.execute(
                "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE unique_entity_id = ?",
                (new_eid, "drop220_verified_unique_merge", now_iso, old_eid),
            )
            conn.execute(
                "INSERT OR REPLACE INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, ?, ?)",
                (old_eid, new_eid, "drop220_verified_unique_merge", now_iso),
            )
        else:
            conn.execute("UPDATE entity_clusters SET unique_entity_id = ? WHERE unique_entity_id = ?", (new_eid, old_eid))
            conn.execute(
                "INSERT OR IGNORE INTO entity_clusters(entity_id, unique_entity_id) VALUES (?, ?)",
                (old_eid, new_eid),
            )
    if has_redirects:
        rd_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(unique_entity_redirects)").fetchall()}
        if "merged_at" in rd_cols and "reason" in rd_cols:
            conn.execute(
                "UPDATE unique_entity_redirects SET new_unique_entity_id = ?, reason = ?, merged_at = ? WHERE new_unique_entity_id = ?",
                (new_eid, "drop220_verified_unique_merge", now_iso, old_eid),
            )
            conn.execute(
                "INSERT OR REPLACE INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
                (old_eid, new_eid, "drop220_verified_unique_merge", now_iso),
            )
        else:
            conn.execute(
                "UPDATE unique_entity_redirects SET new_unique_entity_id = ? WHERE new_unique_entity_id = ?",
                (new_eid, old_eid),
            )
            conn.execute(
                "INSERT OR REPLACE INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id) VALUES (?, ?)",
                (old_eid, new_eid),
            )
    has_merged_into = any(
        str(r[1]) == "merged_into_id" for r in conn.execute("PRAGMA table_info(entities)").fetchall()
    )
    if has_merged_into:
        conn.execute("UPDATE entities SET merged_into_id = ? WHERE merged_into_id = ?", (new_eid, old_eid))
        conn.execute("UPDATE entities SET status = 'merged', merged_into_id = ? WHERE entity_id = ?", (new_eid, old_eid))
    else:
        conn.execute("UPDATE entities SET status = 'merged' WHERE entity_id = ?", (old_eid,))
    return moved


def apply_drop220(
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
        "deletes_planned": 0,
        "deletes_applied": 0,
        "splits_planned": 0,
        "splits_applied": 0,
        "merges_planned": 0,
        "merges_applied": 0,
        "merge_refs_moved": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    candidate_eids: Set[str] = set()
    update_ops: List[Tuple[str, int, Optional[str], Optional[int], str]] = []
    delete_ops: List[Tuple[str, int, str]] = list(PHANTOM_DELETES)

    # 1. Load Group A findings
    grp_a_path = visual_dir / "results_grpA.json"
    if grp_a_path.is_file():
        for rec in json.loads(grp_a_path.read_text(encoding="utf-8")):
            rid = rec.get("id")
            if rid is None:
                continue
            tbl_key = str(rec.get("tbl") or "")
            if tbl_key not in TBL_CONFIG:
                continue
            action = str(rec.get("action") or "")
            if action == "delete_noise":
                delete_ops.append((tbl_key, int(rid), f"grpA:{rec.get('note','')}"))
            elif action == "fix_name":
                pnm = str(rec.get("printed_name") or "").strip()
                if pnm:
                    update_ops.append((tbl_key, int(rid), pnm, None, f"grpA_name:{rec.get('note','')}"))
            elif action == "fix_both":
                pnm = str(rec.get("printed_name") or "").strip() or None
                pamt = int(rec["amount"]) if rec.get("amount") is not None else None
                update_ops.append((tbl_key, int(rid), pnm, pamt, f"grpA_both:{rec.get('note','')}"))

    # 2. Load Group B1+B2+B3 findings (u9691)
    for bfn in ("results_grpB1.json", "results_grpB2.json", "results_grpB3.json"):
        bp = visual_dir / bfn
        if not bp.is_file():
            continue
        for rec in json.loads(bp.read_text(encoding="utf-8")):
            rid = rec.get("id")
            tbl_key = str(rec.get("tbl") or "")
            if rid is None or tbl_key not in TBL_CONFIG:
                continue
            action = str(rec.get("action") or "")
            if action in ("fix_name", "fix_both"):
                pnm = str(rec.get("printed_full_name") or "").strip() or None
                pamt = int(rec["printed_amount"]) if action == "fix_both" and rec.get("printed_amount") is not None else None
                update_ops.append((tbl_key, int(rid), pnm, pamt, f"grpB:{rec.get('note','')}"))
            elif action == "delete_subtotal":
                delete_ops.append((tbl_key, int(rid), f"grpB_sub:{rec.get('note','')}"))

    # 3. Group C targeted overrides (override any overlapping grpA/grpB entry cleanly by precedence)
    for op in GROUP_C_UPDATES:
        update_ops.append(op)

    # Deduplicate updates by (tbl_key, id) — later entry wins (Group C wins over A/B)
    dedup_updates: Dict[Tuple[str, int], Tuple[str, int, Optional[str], Optional[int], str]] = {}
    for op in update_ops:
        dedup_updates[(op[0], op[1])] = op

    dedup_deletes: Dict[Tuple[str, int], Tuple[str, int, str]] = {}
    for op in delete_ops:
        dedup_deletes[(op[0], op[1])] = op

    # Filter out updates targeting rows scheduled for deletion
    for dk in list(dedup_deletes.keys()):
        dedup_updates.pop(dk, None)

    # Compute exact pending updates
    pending_updates: List[Tuple[str, str, int, Optional[str], Optional[int], Optional[str], Optional[str], Optional[str], bool]] = []
    for (tbl_key, rid), (_, _, new_name, new_amt, _note) in sorted(dedup_updates.items()):
        tbl_name, name_col = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        row = conn.execute(
            f"SELECT {name_col}, amount, entity_id, cleaned_name, name_entity_key FROM {tbl_name} WHERE id = ?",
            (rid,),
        ).fetchone()
        if not row:
            continue
        cur_name, cur_amt, cur_eid, cur_cname, cur_ekey = row
        need_name = new_name is not None and str(cur_name or "") != new_name
        need_amt = new_amt is not None and (cur_amt is None or int(cur_amt) != int(new_amt))
        target_cname = cur_cname
        target_ekey = cur_ekey
        target_eid = cur_eid
        repoint_eid = False
        if new_name is not None:
            cn = clean_name(new_name)
            target_cname = cn.cleaned_text
            target_ekey = cn.entity_key
            resolved = _resolve_target_eid(new_name, canon_map, vtrans)
            if resolved != cur_eid:
                if need_name or (resolved is not None and cur_eid is None):
                    target_eid = resolved
                    repoint_eid = True
        if need_name or need_amt or repoint_eid:
            if cur_eid:
                candidate_eids.add(str(cur_eid))
            pending_updates.append(
                (tbl_name, name_col, rid, new_name, new_amt, target_cname, target_ekey, target_eid, need_name or repoint_eid)
            )

    stats["updates_planned"] = len(pending_updates)

    pending_deletes: List[Tuple[str, int]] = []
    for (tbl_key, rid) in sorted(dedup_deletes.keys()):
        tbl_name, _ = TBL_CONFIG[tbl_key]
        if tbl_name not in existing_tables:
            continue
        row = conn.execute(f"SELECT entity_id FROM {tbl_name} WHERE id = ?", (rid,)).fetchone()
        if row:
            if row[0]:
                candidate_eids.add(str(row[0]))
            pending_deletes.append((tbl_name, rid))
    stats["deletes_planned"] = len(pending_deletes)

    pending_splits: List[int] = []
    if "form_15_political_expenses" in existing_tables:
        for fid_row in sorted(FUSED_SPLITS.keys()):
            row = conn.execute(
                "SELECT id, entity_id FROM form_15_political_expenses WHERE id = ?", (fid_row,)
            ).fetchone()
            if row:
                if row[1]:
                    candidate_eids.add(str(row[1]))
                pending_splits.append(fid_row)
    stats["splits_planned"] = len(pending_splits)

    pending_merges: List[Tuple[str, str]] = []
    for old_eid, new_eid in EXPLICIT_UNIQUE_MERGES:
        r_old = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (old_eid,)).fetchone()
        r_new = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (new_eid,)).fetchone()
        if r_old and r_new and str(r_old[0]) == "active" and str(r_new[0]) == "active":
            pending_merges.append((old_eid, new_eid))
    stats["merges_planned"] = len(pending_merges)

    if not execute:
        return stats

    # Apply updates in 50-row commits
    for i in range(0, len(pending_updates), 50):
        chunk = pending_updates[i : i + 50]
        with conn:
            for tbl_name, name_col, rid, new_name, new_amt, target_cname, target_ekey, target_eid, upd_name in chunk:
                sets: List[str] = []
                params: List[Any] = []
                if upd_name and new_name is not None:
                    sets.extend([f"{name_col} = ?", "cleaned_name = ?", "name_entity_key = ?", "entity_id = ?"])
                    params.extend([new_name, target_cname, target_ekey, target_eid])
                elif upd_name:
                    sets.append("entity_id = ?")
                    params.append(target_eid)
                if new_amt is not None:
                    sets.append("amount = ?")
                    params.append(int(new_amt))
                if sets:
                    params.append(rid)
                    cur = conn.execute(f"UPDATE {tbl_name} SET {', '.join(sets)} WHERE id = ?", params)
                    stats["updates_applied"] += int(cur.rowcount or 0)

    # Apply phantom/crossed-out deletes in 50-row commits
    for i in range(0, len(pending_deletes), 50):
        chunk = pending_deletes[i : i + 50]
        with conn:
            for tbl_name, rid in chunk:
                cur = conn.execute(f"DELETE FROM {tbl_name} WHERE id = ?", (rid,))
                stats["deletes_applied"] += int(cur.rowcount or 0)

    # Apply fused splits atomically
    if pending_splits:
        with conn:
            for old_id in pending_splits:
                orig = conn.execute(
                    "SELECT report_uid, file_id, job_id, page_no, confidence, item_category, sub_category, raw_text, extracted_at, row_kind "
                    "FROM form_15_political_expenses WHERE id = ?",
                    (old_id,),
                ).fetchone()
                if not orig:
                    continue
                ruid, file_id, job_id, pno, conf, item_cat, sub_cat, raw_txt, ext_at, row_kind = orig
                conn.execute("DELETE FROM form_15_political_expenses WHERE id = ?", (old_id,))
                max_idx_row = conn.execute(
                    "SELECT COALESCE(MAX(row_index), -1) FROM form_15_political_expenses WHERE report_uid=? AND file_id=? AND page_no=?",
                    (ruid, file_id, pno),
                ).fetchone()
                next_idx = int(max_idx_row[0]) + 1
                for sub in FUSED_SPLITS[old_id]:
                    cn = clean_name(sub["payee_name_raw"])
                    resolved = _resolve_target_eid(sub["payee_name_raw"], canon_map, vtrans)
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
                            f"[DROP220_SPLIT:{old_id}] {sub['payee_name_raw']} | {sub['amount']}",
                            ext_at, row_kind or "detail", item_cat, sub_cat,
                            sub["purpose_raw"], int(sub["amount"]), sub["date_str"], sub["date_iso"],
                            sub["payee_name_raw"], sub["address_raw"],
                            cn.cleaned_text, cn.entity_key, resolved,
                        ),
                    )
                    next_idx += 1
                stats["splits_applied"] += 1

    # Apply explicit unique 1-hop merges
    if pending_merges:
        with conn:
            for old_eid, new_eid in pending_merges:
                moved = _repoint_merge_1hop(conn, old_eid, new_eid, existing_tables, has_clusters, has_redirects)
                stats["merges_applied"] += 1
                stats["merge_refs_moved"] += moved

    # Delete strictly zero-reference orphan entities (respecting status CHECK IN ('active','merged'))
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
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 220 repair: {dangling_after}")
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
        stats = apply_drop220(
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
