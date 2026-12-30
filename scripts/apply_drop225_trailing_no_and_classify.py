# -*- coding: utf-8 -*-
"""Drop 225: Trailing checkmark 'ノ' cleanup, verified visual fixes, and entity reclassification ($0.00).

Operations (all idempotent, dry-run by default, chunked commits of 50):
  1. Tier 1 (SSoT rule): Clean trailing checkmark 'ノ'/'ﾉ' across all counterparty `form_*`
     tables using `pipeline.cleansing.name.strip_trailing_checkmark_no` + `clean_name()`,
     clearing `entity_id = NULL` on modified rows so Stage 4 re-links/re-classifies cleanly.
  2. Tier 2 (NTA 5.86M Corp Index proof): For remaining `unidentified_corp` rows ending in
     `<katakana>ノ` (excluding `テクノ` / `ビジネスイノ`), strip trailing `ノ` ONLY when the
     `...ノ` key is absent from `nta_corporations` AND the stripped key IS present in
     `nta_corporations` (or active `corporation` entities in `base.db`).
  3. Verified visual fixes (Step 1, 200 DPI PDF inspection):
     - `r22361` `form_01_cover` (`M000000001531`): `桃王 健吾ノ` -> `椛田 健吾`
     - `r2196 p9 id=255083` (`U000000004543`): `株式会社スタジオくとうてノ` -> `株式会社スタジオくとうてん`
     - `r1612` & `r9112` `form_07_donations`: misclassified `donor_category='政治団体'` personal
       rows -> `'個人'` (guarded against any org keywords)
     - `r9691` `form_15_political_expenses` (address-anchored):
       - `NECネクサソリューショ*` / `NECネクサンリュー*` (`芝3-23`) -> `NECネクサソリューションズ株式会社` (`7010401022924`)
       - `NECキャピタルソリュー*` (`港南2-15`) -> `NECキャピタルソリューション株式会社` (`8010401021784`)
  4. Reclassify stale `P` (`individual`) links on `form_14` / `form_15` where the cleaned name now
     matches `infer_recipient_type() in ('法人その他の団体', '政治団体')` by clearing `entity_id = NULL`
     so Stage 4 assigns proper `U` / 13-digit corp / `D` entity IDs.
  5. Delete strict zero-reference `status='active'` orphan entities (`entity_clusters` -> `entities`)
     and assert `dangling_after == {}`.

Usage:
    python scripts/apply_drop225_trailing_no_and_classify.py --dry-run
    python scripts/apply_drop225_trailing_no_and_classify.py --execute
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

from pipeline import domain as pfdb
from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import clean_name, strip_trailing_checkmark_no
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop220_inter_org_and_p5 import (
    ALL_REF_TABLES,
    audit_dangling_form_entity_ids,
)

DEFAULT_NTA_DB = Path(r"D:\local_data\Giin\private\nta_corp\nta_corp_index.db")

COUNTERPARTY_TABLES: Tuple[Tuple[str, str], ...] = (
    ("form_04_loans", "lender_name_raw"),
    ("form_05_grant_income", "grantor_name_raw"),
    ("form_07_donations", "donor_name_raw"),
    ("form_14_ordinary_expenses", "payee_name_raw"),
    ("form_15_political_expenses", "payee_name_raw"),
    ("form_16_grants_detail", "recipient_name_raw"),
)

_KATA_NO_EXCLUDE_SUFFIXES = ("テクノ", "ビジネスイノ")
_ORG_GUARD_RE = re.compile(r"(?:党|委員会|支部|後援会|連盟|の会|政治団体|株式会社|有限会社|合同会社)")
_KATA_PREV_NO_RE = re.compile(r"[\u30a0-\u30ffー][ノﾉ]$")
_NEC_NEXS_CORP_NO = "7010401022924"
_NEC_NEXS_NAME = "NECネクサソリューションズ株式会社"
_NEC_CAP_CORP_NO = "8010401021784"
_NEC_CAP_NAME = "NECキャピタルソリューション株式会社"


def _flush_if_needed(conn: sqlite3.Connection, pending: int, execute: bool, chunk: int = 50) -> int:
    if execute and pending >= chunk:
        conn.commit()
        return 0
    return pending


def _norm_key(text: str, vtrans: Dict[int, str]) -> str:
    s = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", text or ""))
    return s.translate(vtrans) if vtrans else s


def _nta_lookup(nta_conn: Optional[sqlite3.Connection], ekey: str) -> List[str]:
    if nta_conn is None or not ekey:
        return []
    rows = nta_conn.execute(
        "SELECT corporate_number FROM nta_corporations WHERE entity_key = ? LIMIT 5",
        (ekey,),
    ).fetchall()
    return [str(r[0]) for r in rows if r and r[0]]


def apply_drop225(
    conn: sqlite3.Connection,
    *,
    nta_db_path: Optional[Path] = DEFAULT_NTA_DB,
    execute: bool = False,
) -> Dict[str, Any]:
    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_clusters = "entity_clusters" in existing_tables
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))

    nta_conn: Optional[sqlite3.Connection] = None
    if nta_db_path is not None and nta_db_path.is_file():
        nta_conn = sqlite3.connect(f"file:{nta_db_path}?mode=ro", uri=True, timeout=30.0)

    dangling_before = audit_dangling_form_entity_ids(conn)
    touched_eids: Set[str] = set()
    pending = 0

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "cover_fixed": 0,
        "visual_kutouten_fixed": 0,
        "donor_cat_fixed": 0,
        "nec_rows_fixed": 0,
        "tier1_rows_updated": 0,
        "tier2_nta_rows_updated": 0,
        "stale_p_reclassified_rows": 0,
        "stale_no_entity_links_cleared": 0,
        "deleted_zero_ref_entities": 0,
        "tier1_samples": [],
        "tier2_samples": [],
        "reclass_samples": [],
        "dangling_before": dangling_before,
        "dangling_after": {},
    }

    try:
        # ------------------------------------------------------------------
        # A. Verified visual fixes
        # ------------------------------------------------------------------
        # A1. r22361 form_01_cover (M000000001531 '桃王 健吾ノ' -> '椛田 健吾')
        if "form_01_cover" in existing_tables:
            f01_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(form_01_cover)").fetchall()}
            if {"report_uid", "diet_candidate_name", "diet_candidates_json"} <= f01_cols:
                r22361 = conn.execute(
                    "SELECT report_uid, representative_name_raw, diet_candidate_name, diet_candidates_json "
                    "FROM form_01_cover WHERE report_uid = 22361"
                ).fetchone()
                if r22361 is not None:
                    cur_rep = str(r22361[1] or "")
                    cur_cand = str(r22361[2] or "")
                    cur_json = str(r22361[3] or "")
                    new_rep = "椛田 健吾" if ("桃" in cur_rep or cur_rep.endswith("ノ")) else cur_rep
                    new_cand = "椛田 健吾" if ("桃王" in cur_cand or "健吾ノ" in cur_cand) else cur_cand
                    new_json = (
                        json.dumps([{"name": "椛田 健吾", "office": "参議院議員"}], ensure_ascii=False)
                        if ("桃王" in cur_json or "健吾ノ" in cur_json)
                        else cur_json
                    )
                    if (new_rep, new_cand, new_json) != (cur_rep, cur_cand, cur_json):
                        stats["cover_fixed"] += 1
                        if execute:
                            conn.execute(
                                "UPDATE form_01_cover SET representative_name_raw = ?, diet_candidate_name = ?, "
                                "diet_candidates_json = ? WHERE report_uid = 22361",
                                (new_rep, new_cand, new_json),
                            )
                            pending += 1
                            pending = _flush_if_needed(conn, pending, execute)

        # A2. r2196 p9 id=255083 ('株式会社スタジオくとうてノ' -> '株式会社スタジオくとうてん')
        if "form_15_political_expenses" in existing_tables:
            f15_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(form_15_political_expenses)").fetchall()}
            row_k = conn.execute(
                "SELECT id, payee_name_raw, cleaned_name, name_entity_key, entity_id "
                "FROM form_15_political_expenses WHERE id = 255083 AND report_uid = 2196"
            ).fetchone()
            if row_k is not None:
                cur_raw, cur_cl, cur_key, cur_eid = row_k[1], row_k[2], row_k[3], row_k[4]
                target = "株式会社スタジオくとうてん"
                if cur_cl != target or cur_raw != target:
                    stats["visual_kutouten_fixed"] += 1
                    if cur_eid:
                        touched_eids.add(str(cur_eid))
                    if execute:
                        conn.execute(
                            "UPDATE form_15_political_expenses SET payee_name_raw = ?, cleaned_name = ?, "
                            "name_entity_key = ?, entity_id = NULL WHERE id = 255083",
                            (target, target, target),
                        )
                        pending += 1
                        pending = _flush_if_needed(conn, pending, execute)

            # A3. r9691 NEC address-anchored canonicalization
            if {"address_raw", "payee_name_raw", "cleaned_name", "name_entity_key", "entity_id"} <= f15_cols:
                nec_targets = [
                    (
                        "SELECT id, payee_name_raw, cleaned_name, name_entity_key, entity_id "
                        "FROM form_15_political_expenses "
                        "WHERE report_uid = 9691 AND COALESCE(address_raw, '') LIKE '%芝3-23%' "
                        "AND (COALESCE(payee_name_raw, '') LIKE '%NECネクサ%' "
                        "     OR COALESCE(payee_name_raw, '') LIKE '%ネクサンリュー%' "
                        "     OR COALESCE(cleaned_name, '') LIKE '%NECネクサ%' "
                        "     OR COALESCE(cleaned_name, '') LIKE '%ネクサンリュー%')",
                        _NEC_NEXS_NAME,
                        _NEC_NEXS_CORP_NO,
                    ),
                    (
                        "SELECT id, payee_name_raw, cleaned_name, name_entity_key, entity_id "
                        "FROM form_15_political_expenses "
                        "WHERE report_uid = 9691 AND COALESCE(address_raw, '') LIKE '%港南2-15%' "
                        "AND (COALESCE(payee_name_raw, '') LIKE '%NECキャピタル%' "
                        "     OR COALESCE(cleaned_name, '') LIKE '%NECキャピタル%')",
                        _NEC_CAP_NAME,
                        _NEC_CAP_CORP_NO,
                    ),
                ]
                for sql, tgt_name, tgt_eid in nec_targets:
                    has_tgt_ent = (
                        conn.execute("SELECT 1 FROM entities WHERE entity_id = ? AND status = 'active'", (tgt_eid,)).fetchone()
                        is not None
                    )
                    eff_eid = tgt_eid if has_tgt_ent else None
                    for r in conn.execute(sql).fetchall():
                        rid, _raw, cur_cl, cur_key, cur_eid = r
                        if cur_cl != tgt_name or cur_key != tgt_name or cur_eid != eff_eid:
                            stats["nec_rows_fixed"] += 1
                            if cur_eid:
                                touched_eids.add(str(cur_eid))
                            if execute:
                                conn.execute(
                                    "UPDATE form_15_political_expenses SET cleaned_name = ?, "
                                    "name_entity_key = ?, entity_id = ? WHERE id = ?",
                                    (tgt_name, tgt_name, eff_eid, rid),
                                )
                                pending += 1
                                pending = _flush_if_needed(conn, pending, execute)

        # A4. r1612 & r9112 form_07_donations misclassified donor_category='政治団体' -> '個人'
        if "form_07_donations" in existing_tables:
            f07_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(form_07_donations)").fetchall()}
            if {"report_uid", "donor_category", "donor_name_raw", "cleaned_name", "entity_id"} <= f07_cols:
                rows_cat = conn.execute(
                    "SELECT id, report_uid, donor_name_raw, cleaned_name, entity_id "
                    "FROM form_07_donations "
                    "WHERE report_uid IN (1612, 9112) AND donor_category = '政治団体'"
                ).fetchall()
                for rid, _uid, raw_nm, cl_nm, cur_eid in rows_cat:
                    chk = str(cl_nm or raw_nm or "")
                    if _ORG_GUARD_RE.search(chk):
                        continue
                    stats["donor_cat_fixed"] += 1
                    if cur_eid:
                        touched_eids.add(str(cur_eid))
                    if execute:
                        conn.execute(
                            "UPDATE form_07_donations SET donor_category = '個人', entity_id = NULL WHERE id = ?",
                            (rid,),
                        )
                        pending += 1
                        pending = _flush_if_needed(conn, pending, execute)

        # ------------------------------------------------------------------
        # B. Tier 1: SSoT trailing 'ノ'/'ﾉ' cleanup across all counterparty tables
        # ------------------------------------------------------------------
        for tbl, raw_col in COUNTERPARTY_TABLES:
            if tbl not in existing_tables:
                continue
            cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if raw_col not in cols or "cleaned_name" not in cols:
                continue
            has_key = "name_entity_key" in cols
            has_eid = "entity_id" in cols
            sel_key = "name_entity_key" if has_key else "''"
            sel_eid = "entity_id" if has_eid else "NULL"
            cand_rows = conn.execute(
                f"""
                SELECT id, {raw_col}, cleaned_name, {sel_key}, {sel_eid}
                  FROM {tbl}
                 WHERE RTRIM(COALESCE(cleaned_name, '')) LIKE '%ノ'
                    OR RTRIM(COALESCE(cleaned_name, '')) LIKE '%ﾉ'
                    OR RTRIM(COALESCE({raw_col}, '')) LIKE '%ノ'
                    OR RTRIM(COALESCE({raw_col}, '')) LIKE '%ﾉ'
                """
            ).fetchall()
            for rid, raw_val, cl_val, key_val, eid_val in cand_rows:
                raw_s = "" if raw_val is None else str(raw_val)
                cl_s = "" if cl_val is None else str(cl_val)
                # Preserve explicit visual fix target if already in dry-run (くとうてノ is guarded in regex too)
                base_src = cl_s if cl_s else raw_s
                new_cl_chk = strip_trailing_checkmark_no(base_src)
                new_raw_chk = strip_trailing_checkmark_no(raw_s)
                if new_cl_chk == base_src and new_raw_chk == raw_s:
                    continue
                cl_res = clean_name(new_cl_chk)
                new_cl = cl_res.cleaned_text or new_cl_chk
                new_key = cl_res.entity_key or _norm_key(new_cl, vtrans)
                new_raw = new_raw_chk if new_raw_chk != raw_s else raw_s
                # Only act when something actually changes
                if new_cl == cl_s and new_raw == raw_s and (not has_key or new_key == str(key_val or "")):
                    continue
                stats["tier1_rows_updated"] += 1
                if len(stats["tier1_samples"]) < 25:
                    stats["tier1_samples"].append(
                        {"table": tbl, "id": rid, "old": base_src, "new": new_cl}
                    )
                cl_changed = new_cl != cl_s
                if cl_changed and eid_val:
                    touched_eids.add(str(eid_val))
                if execute:
                    if has_key and has_eid and cl_changed:
                        conn.execute(
                            f"UPDATE {tbl} SET {raw_col} = ?, cleaned_name = ?, name_entity_key = ?, entity_id = NULL WHERE id = ?",
                            (new_raw, new_cl, new_key, rid),
                        )
                    elif has_key:
                        conn.execute(
                            f"UPDATE {tbl} SET {raw_col} = ?, cleaned_name = ?, name_entity_key = ? WHERE id = ?",
                            (new_raw, new_cl, new_key, rid),
                        )
                    else:
                        conn.execute(
                            f"UPDATE {tbl} SET {raw_col} = ?, cleaned_name = ? WHERE id = ?",
                            (new_raw, new_cl, rid),
                        )
                    pending += 1
                    pending = _flush_if_needed(conn, pending, execute)

        # ------------------------------------------------------------------
        # C. Tier 2: NTA-proven trailing 'ノ' cleanup for unidentified_corp katakana+'ノ'
        # ------------------------------------------------------------------
        tier2_decisions: Dict[str, Tuple[str, Optional[str]]] = {}  # old_eid -> (new_name, target_corp_eid_or_None)
        u_rows = conn.execute(
            """
            SELECT entity_id, canonical_name, entity_key
              FROM entities
             WHERE status = 'active'
               AND entity_type = 'unidentified_corp'
               AND (RTRIM(canonical_name) LIKE '%ノ' OR RTRIM(canonical_name) LIKE '%ﾉ')
            """
        ).fetchall()
        for u_eid, u_cname, u_ekey in u_rows:
            s = str(u_cname or "").strip()
            if not _KATA_PREV_NO_RE.search(s):
                continue
            if any(s.endswith(ex) for ex in _KATA_NO_EXCLUDE_SUFFIXES):
                continue
            stripped = s[:-1].strip()
            if len(stripped) < 3:
                continue
            orig_k = _norm_key(s, vtrans)
            strip_k = _norm_key(stripped, vtrans)
            # Check NTA strictly: orig_k must NOT exist, strip_k MUST exist (or active corporation entity in base.db)
            if _nta_lookup(nta_conn, orig_k):
                continue
            nta_hits = _nta_lookup(nta_conn, strip_k)
            base_corp_hits = [
                str(r[0])
                for r in conn.execute(
                    "SELECT entity_id FROM entities WHERE status = 'active' AND entity_type = 'corporation' AND entity_key = ? LIMIT 3",
                    (strip_k,),
                ).fetchall()
            ]
            if not nta_hits and not base_corp_hits:
                continue
            # Only link directly when unambiguous 1 active corporation entity exists in base.db
            tgt_eid: Optional[str] = base_corp_hits[0] if len(base_corp_hits) == 1 else None
            tier2_decisions[str(u_eid)] = (stripped, tgt_eid)

        if tier2_decisions:
            ph = ",".join("?" for _ in tier2_decisions)
            eids_tuple = tuple(tier2_decisions.keys())
            for tbl, _raw_col in COUNTERPARTY_TABLES:
                if tbl not in existing_tables:
                    continue
                cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if "entity_id" not in cols or "cleaned_name" not in cols:
                    continue
                has_key = "name_entity_key" in cols
                rows_u = conn.execute(
                    f"SELECT id, entity_id, cleaned_name FROM {tbl} WHERE entity_id IN ({ph})",
                    eids_tuple,
                ).fetchall()
                for rid, eid_val, cur_cl in rows_u:
                    old_eid = str(eid_val)
                    stripped, tgt_eid = tier2_decisions[old_eid]
                    new_key = _norm_key(stripped, vtrans)
                    stats["tier2_nta_rows_updated"] += 1
                    if len(stats["tier2_samples"]) < 25:
                        stats["tier2_samples"].append(
                            {"table": tbl, "id": rid, "old_eid": old_eid, "old": cur_cl, "new": stripped, "target_eid": tgt_eid}
                        )
                    touched_eids.add(old_eid)
                    if execute:
                        if has_key:
                            conn.execute(
                                f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ?, entity_id = ? WHERE id = ?",
                                (stripped, new_key, tgt_eid, rid),
                            )
                        else:
                            conn.execute(
                                f"UPDATE {tbl} SET cleaned_name = ?, entity_id = ? WHERE id = ?",
                                (stripped, tgt_eid, rid),
                            )
                        pending += 1
                        pending = _flush_if_needed(conn, pending, execute)

        # ------------------------------------------------------------------
        # D. Re-clear stale 'P' (individual) links on form_14 / form_15 that now classify as org/corp
        # ------------------------------------------------------------------
        for tbl in ("form_14_ordinary_expenses", "form_15_political_expenses"):
            if tbl not in existing_tables:
                continue
            cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if not {"entity_id", "cleaned_name", "payee_name_raw"} <= cols:
                continue
            rows_p = conn.execute(
                f"""
                SELECT id, entity_id, payee_name_raw, cleaned_name
                  FROM {tbl}
                 WHERE entity_id LIKE 'P%'
                """
            ).fetchall()
            for rid, eid_val, raw_nm, cl_nm in rows_p:
                eff = strip_trailing_checkmark_no(str(cl_nm or raw_nm or "").strip())
                if not eff:
                    continue
                rec_type = pfdb.infer_recipient_type(eff, is_other_aggregate=False, matched_org_id=None)
                if rec_type in ("法人その他の団体", "政治団体"):
                    stats["stale_p_reclassified_rows"] += 1
                    if len(stats["reclass_samples"]) < 30:
                        stats["reclass_samples"].append(
                            {"table": tbl, "id": rid, "old_eid": str(eid_val), "name": eff, "new_type": rec_type}
                        )
                    touched_eids.add(str(eid_val))
                    if execute:
                        conn.execute(f"UPDATE {tbl} SET entity_id = NULL WHERE id = ?", (rid,))
                        pending += 1
                        pending = _flush_if_needed(conn, pending, execute)

        # Also catch any Tier 1/2-cleaned individual entities in touched_eids that now classify differently
        if execute and pending > 0:
            conn.commit()
            pending = 0

        # ------------------------------------------------------------------
        # D2. Clear stale links to active non-corp entities whose canonical_name
        #     still carries a trailing checkmark 'ノ'/'ﾉ'
        # ------------------------------------------------------------------
        for tbl, col in ALL_REF_TABLES:
            if not tbl.startswith("form_") or tbl == "form_01_cover" or tbl not in existing_tables:
                continue
            tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if col not in tcols or "id" not in tcols:
                continue
            has_cleaned = "cleaned_name" in tcols
            has_ekey = "name_entity_key" in tcols
            raw_col = next((c for c in tcols if c.endswith("_name_raw")), None)
            sel_cols = ["t.id", f"t.{col}", "e.canonical_name"]
            if has_cleaned:
                sel_cols.append("t.cleaned_name")
            if raw_col:
                sel_cols.append(f"t.{raw_col}")
            rows_no = conn.execute(
                f"""
                SELECT {', '.join(sel_cols)}
                FROM {tbl} t
                JOIN entities e ON t.{col} = e.entity_id
                WHERE e.status = 'active'
                  AND e.entity_type != 'corporation'
                  AND (e.canonical_name LIKE '%ノ' OR e.canonical_name LIKE '%ﾉ')
                """
            ).fetchall()
            for row_no in rows_no:
                idx = 0
                rid = row_no[idx]; idx += 1
                eid_val = str(row_no[idx]); idx += 1
                e_cname = str(row_no[idx] or ""); idx += 1
                cl_nm = str(row_no[idx] or "") if has_cleaned else ""; idx += int(has_cleaned)
                raw_nm = str(row_no[idx] or "") if raw_col else ""
                if strip_trailing_checkmark_no(e_cname) == e_cname:
                    continue
                touched_eids.add(eid_val)
                stats["stale_no_entity_links_cleared"] += 1
                if execute:
                    if has_cleaned and cl_nm:
                        new_cl = strip_trailing_checkmark_no(cl_nm)
                        if (
                            raw_col
                            and not raw_nm.rstrip().endswith(("ノ", "ﾉ"))
                            and new_cl.rstrip().endswith(("ノ", "ﾉ"))
                        ):
                            new_cl = re.sub(r"[\s\u3000]*[ノﾉ]+$", "", new_cl).strip()
                        if new_cl != cl_nm:
                            if has_ekey:
                                conn.execute(
                                    f"UPDATE {tbl} SET {col} = NULL, cleaned_name = ?, name_entity_key = ? WHERE id = ?",
                                    (new_cl, _norm_key(new_cl, vtrans), rid),
                                )
                            else:
                                conn.execute(
                                    f"UPDATE {tbl} SET {col} = NULL, cleaned_name = ? WHERE id = ?",
                                    (new_cl, rid),
                                )
                        else:
                            conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                    else:
                        conn.execute(f"UPDATE {tbl} SET {col} = NULL WHERE id = ?", (rid,))
                    pending += 1
                    pending = _flush_if_needed(conn, pending, execute)
        if execute and pending > 0:
            conn.commit()
            pending = 0

        # ------------------------------------------------------------------
        # E. Strict zero-reference orphan entity cleanup (single bulk scan)
        # ------------------------------------------------------------------
        if execute and touched_eids:
            referenced_eids: Set[str] = set()
            for tbl, col in ALL_REF_TABLES:
                if tbl not in existing_tables:
                    continue
                for (ref_eid,) in conn.execute(
                    f"SELECT DISTINCT {col} FROM {tbl} WHERE {col} IS NOT NULL AND {col} != ''"
                ).fetchall():
                    referenced_eids.add(str(ref_eid))
            candidates = sorted(touched_eids - referenced_eids)
            for eid in candidates:
                ent_row = conn.execute(
                    "SELECT status FROM entities WHERE entity_id = ?", (eid,)
                ).fetchone()
                if ent_row is None or ent_row[0] != "active":
                    continue
                if has_clusters:
                    conn.execute(
                        "DELETE FROM entity_clusters WHERE entity_id = ? OR unique_entity_id = ?",
                        (eid, eid),
                    )
                conn.execute("DELETE FROM entities WHERE entity_id = ?", (eid,))
                stats["deleted_zero_ref_entities"] += 1
                pending += 1
                pending = _flush_if_needed(conn, pending, execute)
            if pending > 0:
                conn.commit()

        dangling_after = audit_dangling_form_entity_ids(conn)
        stats["dangling_after"] = dangling_after
        if dangling_after:
            raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 225: {dangling_after}")
        return stats
    finally:
        if nta_conn is not None:
            nta_conn.close()


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 225: trailing ノ cleanup & entity reclassification.")
    parser.add_argument("--base-db", type=Path, default=pf_paths.get_phase1_refresh_dir() / "base.db")
    parser.add_argument("--nta-db", type=Path, default=DEFAULT_NTA_DB)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True)
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    execute = bool(args.execute)
    db_path = args.base_db
    if not db_path.is_file():
        raise FileNotFoundError(f"base.db not found: {db_path}")

    uri_mode = "" if execute else "?mode=ro"
    conn = sqlite3.connect(f"file:{db_path.as_posix()}{uri_mode}", uri=True, timeout=30.0)
    try:
        if execute:
            conn.execute("PRAGMA journal_mode=WAL")
        stats = apply_drop225(
            conn,
            nta_db_path=args.nta_db if args.nta_db.is_file() else None,
            execute=execute,
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
