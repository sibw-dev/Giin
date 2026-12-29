# -*- coding: utf-8 -*-
"""Drop 223: u21758 row 2, u8353 form_07 & summary, and 317 visually audited P5 unlisted targets ($0.00).

Loads `verdicts_s1.json` .. `verdicts_s5.json` from `drop223_visual/` plus:
  - Group A: `u21758` (`form_07_donations.id = 1070994`) -> `埼玉県歯科医師連盟`, `212,000`, `D000000053935`.
  - Group B: `u8353` (`report_uid = 8353`) `form_02_summary.id = 19761` verified totals + 29 `form_07` rows
             + idempotent insert of 23 visually verified missing rows on p5/p7/p8 (diff = 0 JPY vs summary).
  - Group C: 317 P5 unlisted visual verdicts (`update_name`, `update_amount`, `update_name_and_amount`,
             `split_rows`, `delete_row`, `reclassify_other_or_non_political`) + canonical `entity_id` resolution
             + `r22458 p16` filer-typo `日本共産党佐賀県員会` -> cleaned `日本共産党佐賀県委員会` (raw text preserved).
  - Strict zero-ref `status='active'` orphan entity cleanup (`entity_clusters` -> `entities`).
  - Fail-Fast `dangling_after == {}` assertion & strict idempotency on re-run (`0/0/0/0/0`).

Usage:
    python scripts/apply_drop223_p5_wave3.py --dry-run
    python scripts/apply_drop223_p5_wave3.py --execute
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
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop220_inter_org_and_p5 import (
    TBL_CONFIG,
    _build_canonical_org_lookup,
    _count_entity_refs,
    _resolve_target_eid,
    audit_dangling_form_entity_ids,
)
from scripts.apply_drop221_outliers_and_p5 import _era_to_iso

DEFAULT_VISUAL_DIR = pf_paths.get_phase1_refresh_dir() / "drop223_visual"

TABLE_FULL_TO_KEY: Dict[str, str] = {
    "form_05_grant_income": "form_05",
    "form_07_donations": "form_07",
    "form_15_political_expenses": "form_15",
    "form_16_grants_detail": "form_16",
}

U21758_ROW2_FIX: Dict[str, Any] = {
    "table": "form_07_donations",
    "row_id": 1070994,
    "donor_name_raw": "埼玉県歯科医師連盟",
    "amount": 212000,
    "entity_id": "D000000053935",
}

KARAKAMI_F15_FIX: Dict[str, Any] = {
    "table": "form_15_political_expenses",
    "row_id": 579271,
    "payee_name_raw": "自由民主党石川県金沢市第7支部",
    "date_str": "2025.2.10",
    "date_iso": "2025-02-10",
    "entity_id": "D000000022877",
}

U8353_SUMMARY_FIX: Dict[str, int] = {
    "total_income": 4944161,
    "carry_over_prev": 97795,
    "income_current_year": 4846366,
    "total_expense": 4247999,
    "carry_over_next": 696162,
    "donation_individual": 1200000,
    "donation_corp": 2340000,
    "donation_political_org": 60000,
    "donation_subtotal": 3600000,
    "donation_total": 3600000,
}

# Verified directly on r8353_p005.png, r8353_p007.png, r8353_p008.png (exact 0-yen match to form_02_summary)
U8353_MISSING_ROWS: Tuple[Dict[str, Any], ...] = (
    # p5 大窪孝司 50,000 × 11 ditto rows (R7/2/28 .. R7/12/30)
    *[
        {
            "template_id": 742914,
            "page_no": 5,
            "row_index": idx,
            "donor_category": "個人",
            "donor_name_raw": "大窪孝司",
            "amount": 50000,
            "date_str": ds,
            "address_raw": "金沢市鳴和町又150",
            "cleaned_address": "石川県金沢市鳴和町又150",
            "address_entity_key": "石川県金沢市鳴和町又150",
            "prefecture": "石川県",
            "keep_template_entity_id": False,
        }
        for idx, ds in enumerate(
            [
                "R7/2/28",
                "R7/3/31",
                "R7/4/30",
                "R7/5/30",
                "R7/6/30",
                "R7/7/31",
                "R7/8/29",
                "R7/9/30",
                "R7/10/31",
                "R7/11/28",
                "R7/12/30",
            ],
            start=100,
        )
    ],
    # p7 (株)金沢研解体業 10,000 × 11 ditto rows (R7/2/17 .. R7/12/15)
    *[
        {
            "template_id": 742923,
            "page_no": 7,
            "row_index": idx,
            "donor_category": "法人その他の団体",
            "donor_name_raw": "(株)金沢研解体業",
            "amount": 10000,
            "date_str": ds,
            "address_raw": "金沢市今昭町甲10",
            "cleaned_address": "石川県金沢市今昭町甲10",
            "address_entity_key": "石川県金沢市今昭町甲10",
            "prefecture": "石川県",
            "keep_template_entity_id": False,
        }
        for idx, ds in enumerate(
            [
                "R7/2/17",
                "R7/3/17",
                "R7/4/15",
                "R7/5/15",
                "R7/6/16",
                "R7/7/15",
                "R7/8/20",
                "R7/9/16",
                "R7/10/15",
                "R7/11/17",
                "R7/12/15",
            ],
            start=100,
        )
    ],
    # p8 (有)シマコー 120,000 R7/2/7
    {
        "template_id": 742931,
        "page_no": 8,
        "row_index": 100,
        "donor_category": "法人その他の団体",
        "donor_name_raw": "(有)シマコー",
        "amount": 120000,
        "date_str": "R7/2/7",
        "address_raw": "小松市丸内町鹿小屋3-2",
        "cleaned_address": "石川県小松市丸内町鹿小屋3丁目2",
        "address_entity_key": "石川県小松市丸内町鹿小屋3-2",
        "prefecture": "石川県",
        "keep_template_entity_id": False,
    },
)


def _load_verdicts(visual_dir: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx in range(1, 6):
        fp = visual_dir / f"verdicts_s{idx}.json"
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


def apply_drop223(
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
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))
    canon_map = _build_canonical_org_lookup(conn, pub_db_path, vtrans)

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "updates_planned": 0,
        "updates_applied": 0,
        "inserts_planned": 0,
        "inserts_applied": 0,
        "splits_planned": 0,
        "splits_applied": 0,
        "deletes_planned": 0,
        "deletes_applied": 0,
        "reclassifies_planned": 0,
        "reclassifies_applied": 0,
        "summary_updates": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_before": audit_dangling_form_entity_ids(conn),
        "dangling_after": {},
    }

    candidate_eids: Set[str] = set()
    batch = 0

    def _safe_resolve_eid(
        cleaned_nm: str,
        *,
        allow_person_or_corp: bool = False,
        fallback_keep: Optional[str] = None,
    ) -> Optional[str]:
        if allow_person_or_corp:
            return fallback_keep
        eid = _resolve_target_eid(cleaned_nm, canon_map, vtrans)
        if eid:
            row = conn.execute("SELECT status FROM entities WHERE entity_id = ?", (eid,)).fetchone()
            if row and str(row[0]) == "active":
                return eid
        return None

    # --- 1. Group A: u21758 row 2 ---
    if "form_07_donations" in existing_tables:
        r2 = conn.execute(
            "SELECT donor_name_raw, cleaned_name, name_entity_key, amount, entity_id FROM form_07_donations WHERE id = ?",
            (U21758_ROW2_FIX["row_id"],),
        ).fetchone()
        if r2:
            cur_nm, cur_cn, cur_ek, cur_amt, cur_eid = r2
            cn = clean_name(U21758_ROW2_FIX["donor_name_raw"])
            target_eid = U21758_ROW2_FIX["entity_id"]
            eid_ok = bool(conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (target_eid,)).fetchone())
            new_eid = target_eid if eid_ok else _safe_resolve_eid(cn.cleaned_text)
            if (
                cur_nm != U21758_ROW2_FIX["donor_name_raw"]
                or cur_cn != cn.cleaned_text
                or cur_ek != cn.entity_key
                or cur_amt != U21758_ROW2_FIX["amount"]
                or cur_eid != new_eid
            ):
                stats["updates_planned"] += 1
                if cur_eid and cur_eid != new_eid:
                    candidate_eids.add(str(cur_eid))
                if execute:
                    conn.execute(
                        "UPDATE form_07_donations SET donor_name_raw=?, cleaned_name=?, name_entity_key=?, amount=?, entity_id=? WHERE id=?",
                        (
                            U21758_ROW2_FIX["donor_name_raw"],
                            cn.cleaned_text,
                            cn.entity_key,
                            U21758_ROW2_FIX["amount"],
                            new_eid,
                            U21758_ROW2_FIX["row_id"],
                        ),
                    )
                    stats["updates_applied"] += 1
                    batch = _flush_if_needed(conn, batch + 1, execute)

    # --- 1b. Group A2: karakami (r22789) f15 row 579271 -> 自由民主党石川県金沢市第7支部 ---
    if "form_15_political_expenses" in existing_tables:
        kf = conn.execute(
            "SELECT payee_name_raw, cleaned_name, name_entity_key, date_str, date_iso, entity_id FROM form_15_political_expenses WHERE id = ?",
            (KARAKAMI_F15_FIX["row_id"],),
        ).fetchone()
        if kf:
            cur_nm, cur_cn, cur_ek, cur_ds, cur_di, cur_eid = kf
            cn = clean_name(KARAKAMI_F15_FIX["payee_name_raw"])
            target_eid = KARAKAMI_F15_FIX["entity_id"]
            eid_ok = bool(conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (target_eid,)).fetchone())
            new_eid = target_eid if eid_ok else _safe_resolve_eid(cn.cleaned_text)
            if (
                cur_nm != KARAKAMI_F15_FIX["payee_name_raw"]
                or cur_cn != cn.cleaned_text
                or cur_ek != cn.entity_key
                or cur_ds != KARAKAMI_F15_FIX["date_str"]
                or cur_di != KARAKAMI_F15_FIX["date_iso"]
                or cur_eid != new_eid
            ):
                stats["updates_planned"] += 1
                if cur_eid and cur_eid != new_eid:
                    candidate_eids.add(str(cur_eid))
                if execute:
                    conn.execute(
                        "UPDATE form_15_political_expenses SET payee_name_raw=?, cleaned_name=?, name_entity_key=?, date_str=?, date_iso=?, entity_id=? WHERE id=?",
                        (
                            KARAKAMI_F15_FIX["payee_name_raw"],
                            cn.cleaned_text,
                            cn.entity_key,
                            KARAKAMI_F15_FIX["date_str"],
                            KARAKAMI_F15_FIX["date_iso"],
                            new_eid,
                            KARAKAMI_F15_FIX["row_id"],
                        ),
                    )
                    stats["updates_applied"] += 1
                    batch = _flush_if_needed(conn, batch + 1, execute)

    # --- 2. Group B: u8353 form_02_summary ---
    if "form_02_summary" in existing_tables:
        s2_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(form_02_summary)").fetchall()}
        check_cols = [k for k in U8353_SUMMARY_FIX if k in s2_cols]
        if check_cols:
            s2_row = conn.execute(
                f"SELECT {', '.join(check_cols)} FROM form_02_summary WHERE id = 19761 AND report_uid = 8353"
            ).fetchone()
            if s2_row:
                diffs = {k: U8353_SUMMARY_FIX[k] for k, v in zip(check_cols, s2_row) if v != U8353_SUMMARY_FIX[k]}
                if diffs:
                    stats["summary_updates"] += 1
                    if execute:
                        sets = ", ".join(f"{k}=?" for k in diffs)
                        conn.execute(
                            f"UPDATE form_02_summary SET {sets} WHERE id = 19761 AND report_uid = 8353",
                            list(diffs.values()),
                        )
                        batch = _flush_if_needed(conn, batch + 1, execute)

    # --- 3. Group B: u8353 23 missing printed rows (idempotent) ---
    if "form_07_donations" in existing_tables:
        f07_cols = [str(r[1]) for r in conn.execute("PRAGMA table_info(form_07_donations)").fetchall()]
        for item in U8353_MISSING_ROWS:
            tmpl = conn.execute(
                f"SELECT {', '.join(f07_cols)} FROM form_07_donations WHERE id = ?",
                (item["template_id"],),
            ).fetchone()
            if not tmpl:
                continue
            d_iso = _era_to_iso(item["date_str"])
            cn = clean_name(item["donor_name_raw"])
            exists = conn.execute(
                "SELECT 1 FROM form_07_donations WHERE report_uid=8353 AND page_no=? AND date_iso=? AND amount=? AND cleaned_name=? LIMIT 1",
                (item["page_no"], d_iso, item["amount"], cn.cleaned_text),
            ).fetchone()
            if exists:
                continue
            stats["inserts_planned"] += 1
            if execute:
                row_dict = dict(zip(f07_cols, tmpl))
                row_dict.pop("id", None)
                row_dict["page_no"] = item["page_no"]
                row_dict["row_index"] = item["row_index"]
                row_dict["row_kind"] = "detail"
                row_dict["donor_category"] = item["donor_category"]
                row_dict["donor_name_raw"] = item["donor_name_raw"]
                row_dict["cleaned_name"] = cn.cleaned_text
                row_dict["name_entity_key"] = cn.entity_key
                row_dict["amount"] = item["amount"]
                row_dict["date_str"] = item["date_str"]
                row_dict["date_iso"] = d_iso
                row_dict["address_raw"] = item["address_raw"]
                row_dict["cleaned_address"] = item["cleaned_address"]
                row_dict["address_entity_key"] = item["address_entity_key"]
                row_dict["prefecture"] = item["prefecture"]
                row_dict["raw_text"] = f"DROP223_VISUAL_VERIFIED|{item['donor_name_raw']}|{item['amount']}|{item['date_str']}"
                row_dict["confidence"] = 1.0
                row_dict["confidence_flags"] = "[]"
                if not item["keep_template_entity_id"]:
                    row_dict["entity_id"] = None
                ins_cols = list(row_dict.keys())
                conn.execute(
                    f"INSERT INTO form_07_donations ({', '.join(ins_cols)}) VALUES ({', '.join(['?']*len(ins_cols))})",
                    [row_dict[c] for c in ins_cols],
                )
                stats["inserts_applied"] += 1
                batch = _flush_if_needed(conn, batch + 1, execute)

    # --- 4. Load visual verdicts S1-S5 ---
    verdicts = _load_verdicts(visual_dir)
    for rec in verdicts:
        tbl_full = str(rec.get("table") or "")
        if tbl_full == "form_02_summary":
            continue  # handled above
        tbl_key = TABLE_FULL_TO_KEY.get(tbl_full)
        if not tbl_key or tbl_full not in existing_tables:
            continue
        _tbl_name, name_col = TBL_CONFIG[tbl_key]
        rid = int(rec["row_id"])
        action = str(rec.get("action") or "")
        is_u8353 = str(rec.get("group") or "").startswith("B_u8353")

        tcols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_full})").fetchall()}
        addr_col = "office_address_raw" if "office_address_raw" in tcols else ("address_raw" if "address_raw" in tcols else None)

        if action == "delete_row":
            row = conn.execute(f"SELECT entity_id FROM {tbl_full} WHERE id = ?", (rid,)).fetchone()
            if not row:
                continue
            if row[0]:
                candidate_eids.add(str(row[0]))
            stats["deletes_planned"] += 1
            if execute:
                conn.execute(f"DELETE FROM {tbl_full} WHERE id = ?", (rid,))
                stats["deletes_applied"] += 1
                batch = _flush_if_needed(conn, batch + 1, execute)
            continue

        if action == "split_rows":
            splits = rec.get("splits") or []
            if not splits:
                continue
            parent = conn.execute(f"SELECT * FROM {tbl_full} WHERE id = ?", (rid,)).fetchone()
            if not parent:
                continue
            col_names = [str(r[1]) for r in conn.execute(f"PRAGMA table_info({tbl_full})").fetchall()]
            pdict = dict(zip(col_names, parent))
            if pdict.get("entity_id"):
                candidate_eids.add(str(pdict["entity_id"]))
            # Idempotency guard: if parent deleted it's already skipped above; still check duplicates
            stats["splits_planned"] += 1
            if execute:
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
                        new_row["row_index"] = int(pdict.get("row_index") or 0) + sidx
                    if "date_str" in new_row and s_date:
                        new_row["date_str"] = str(s_date)
                        if "date_iso" in new_row:
                            new_row["date_iso"] = _era_to_iso(str(s_date)) or new_row.get("date_iso")
                    if addr_col and s_addr:
                        new_row[addr_col] = str(s_addr)
                    new_row["entity_id"] = _safe_resolve_eid(cn.cleaned_text)
                    new_row["raw_text"] = f"DROP223_SPLIT|{s_name}|{s_amt}|{s_date or ''}"
                    ins_cols = list(new_row.keys())
                    conn.execute(
                        f"INSERT INTO {tbl_full} ({', '.join(ins_cols)}) VALUES ({', '.join(['?']*len(ins_cols))})",
                        [new_row[c] for c in ins_cols],
                    )
                stats["splits_applied"] += 1
                batch = _flush_if_needed(conn, batch + 1, execute)
            continue

        if action == "reclassify_other_or_non_political":
            sel_cols = [name_col, "cleaned_name", "name_entity_key", "amount", "entity_id"]
            if "donor_category" in tcols:
                sel_cols.append("donor_category")
            if addr_col:
                sel_cols.append(addr_col)
            if "date_str" in tcols:
                sel_cols.append("date_str")
            row = conn.execute(f"SELECT {', '.join(sel_cols)} FROM {tbl_full} WHERE id = ?", (rid,)).fetchone()
            if not row:
                continue
            rdict = dict(zip(sel_cols, row))
            changes: Dict[str, Any] = {}
            if rid == 1076518 and tbl_full == "form_07_donations":
                # r22715 p5: 石井正弘 individual debt forgiveness (NOT political org D000000052909)
                cn = clean_name("石井正弘")
                target = {
                    "donor_category": "個人",
                    "donor_name_raw": "石井正弘",
                    "cleaned_name": cn.cleaned_text,
                    "name_entity_key": cn.entity_key,
                    "amount": 5000000,
                    "entity_id": None,
                }
                if addr_col:
                    target[addr_col] = "岡山市北区丸の内1-5-22-605"
                if "date_str" in tcols:
                    target["date_str"] = "R7/7/25"
                if "date_iso" in tcols:
                    target["date_iso"] = "2025-07-25"
                for k, v in target.items():
                    if k in rdict and rdict[k] != v:
                        changes[k] = v
                    elif k == "date_iso" and "donor_name_raw" in changes:
                        changes[k] = v
            else:
                # r9057 p34 id=333453/333454: event fee 会費 (clear political_org link if any)
                cur_eid = rdict.get("entity_id")
                if cur_eid and str(cur_eid).startswith("D"):
                    changes["entity_id"] = None
            if changes:
                if rdict.get("entity_id") and "entity_id" in changes:
                    candidate_eids.add(str(rdict["entity_id"]))
                stats["reclassifies_planned"] += 1
                if execute:
                    sets = ", ".join(f"{k}=?" for k in changes)
                    conn.execute(f"UPDATE {tbl_full} SET {sets} WHERE id = ?", list(changes.values()) + [rid])
                    stats["reclassifies_applied"] += 1
                    batch = _flush_if_needed(conn, batch + 1, execute)
            continue

        if action == "keep_genuine":
            # Special case: r22458 p16 literal filer-typo 日本共産党佐賀県員会 -> preserve raw, re-clean via Shift-Left rule
            if rec.get("report_uid") == 22458 and "県員会" in str(rec.get("current_name") or ""):
                row = conn.execute(
                    f"SELECT cleaned_name, name_entity_key, entity_id FROM {tbl_full} WHERE id = ?",
                    (rid,),
                ).fetchone()
                if row:
                    cur_cn, cur_ek, cur_eid = row
                    cn = clean_name(str(rec.get("current_name") or ""))
                    new_eid = _safe_resolve_eid(cn.cleaned_text)
                    if cur_cn != cn.cleaned_text or cur_ek != cn.entity_key or (new_eid and cur_eid != new_eid):
                        stats["updates_planned"] += 1
                        if cur_eid and new_eid and cur_eid != new_eid:
                            candidate_eids.add(str(cur_eid))
                        if execute:
                            conn.execute(
                                f"UPDATE {tbl_full} SET cleaned_name=?, name_entity_key=?, entity_id=? WHERE id=?",
                                (cn.cleaned_text, cn.entity_key, new_eid or cur_eid, rid),
                            )
                            stats["updates_applied"] += 1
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
                continue
            rdict = dict(zip(sel_cols, row))
            changes = {}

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
                    if not is_u8353:
                        new_eid = _safe_resolve_eid(cn.cleaned_text)
                        if new_eid is None and rdict["entity_id"]:
                            # Only clear old bad political_org/unidentified entity if name actually changed
                            if rdict["cleaned_name"] != cn.cleaned_text:
                                changes["entity_id"] = None
                        elif new_eid is not None and rdict["entity_id"] != new_eid:
                            changes["entity_id"] = new_eid
                    else:
                        # Clear polluted u8353 P/U entities (refs=1, trailing amounts in canonical_name) so Stage 4 re-links cleanly
                        if rdict["entity_id"] and (rdict[name_col] != new_raw or rdict["cleaned_name"] != cn.cleaned_text):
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
                # Only update address if missing or visibly corrupted (different from verified)
                if not cur_addr:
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

    # --- 5. Strict zero-ref status='active' orphan cleanup ---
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
        raise RuntimeError(f"FAIL-FAST: dangling entity_ids remain after Drop 223: {stats['dangling_after']}")
    return stats


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Apply Drop 223 visual & P5 unlisted fixes")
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
        res = apply_drop223(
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
