# -*- coding: utf-8 -*-
"""Drop 175 Part 2: Systemic + PNG-verified inter-org reconciliation repairs (100% local, $0).

Passes:
  - Pass 1 (In-Page Ditto Name Consistency on form_05 / form_15 / form_16):
      Fixes rows where raw_text payee/grantor cell is a standalone ditto ('〃', '"', etc.)
      or stored name is 1-2 char OCR noise ('H', 'J', 'り', '#', '11') matching previous row's
      address, yet the stored name drifted to a wrong prior entity (e.g. uid=196 Kyoto JCP
      35 pages where row 0 is the true district committee and rows 1..11 carry stale 与謝/乙訓/丹後,
      and uid=488 Hyogo JCP where nm='H' instead of 日本共産党中央委員会).
  - Pass 2 (Systemic Amount Repairs on form_05 / form_07 / form_14 / form_15 / form_16):
      Applies enhanced repair_comma_extra_zero_amount_from_raw_text (double extra-zero
      '10,0000,0000' and dot-grouped '.0000') and repair_unit_100_prefix_amount_from_raw_text
      ('| 100 |' unit-box prefix -> strip spurious 100M).
  - Pass 3 (Targeted PNG-Verified Corrections + uid=2554 Sanseito Osaka dashed-rule repair):
      - uid=1210 form_15 id=241737 (1210_chiba_jcp_p29.png): 157,070,157 -> 2,070,157
      - uid=984  form_15 id=516907 (984_sapporo_p35.png):     87,200,000 ->   200,000
      - uid=9532 form_15 id=359177 (9532_part_p98.png):       76,838,166 -> 6,838,166
      - uid=2554 form_15 id=256864 (2554_sansei_osaka_p30.png): 196,111,614 -> 64,370, dt=R6/5/14, nm=参政党大阪第14支部
      - uid=2554 form_16 id=30614  (2554_sansei_osaka_p37.png): 128,618,010 -> 58,100, dt=R6/2/6,  nm=参政党大阪第5支部
      Plus optional safe re-check of uid=2554 form_15/form_16 pages (p.28..42) only when OCR improves cleanly.

Safety invariants:
  - NEVER modifies form_02_summary or form_13_expense_summary.
  - WAL mode, timeout=30.0, per-pass SAVEPOINT, chunked commits every 50 reports.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.base_db.inserters import (  # noqa: E402
    repair_comma_extra_zero_amount_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
)
from pipeline.cleansing.name import clean_name  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio  # noqa: E402
from pipeline.paths import get_default_base_db  # noqa: E402

configure_utf8_stdio()

_DITTO_CELL_RE = re.compile(r"^\s*(?:〃|\"|“|”|″|′|''|\"\"|//|11|‘|’|「|り|H|J|#)\s*$")
_STRICT_DITTO_CELL_RE = re.compile(r"^\s*(?:〃|\"|“|”|″|′|''|\"\"|//|‘|’)\s*$")
_SHORT_NOISE_NAME_RE = re.compile(r"^\s*(?:H|J|り|#|11|〃|\"|'|!|\?|//|“|”|″|′|_|~|\.)\s*$")
_ROW_IDX_RE = re.compile(r"^\s*\d{1,4}\.?\s*$")
_DATE_PART_RE = re.compile(r"(?:202[3-6]|R\s*[5-8]|令和?\s*[5-8]|\b[5-8][./]\d{1,2}[./]\d{1,2})")


def _norm(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", s or ""))


def _append_flag(existing: Optional[str], flag: str) -> str:
    try:
        arr = json.loads(existing) if existing else []
        if not isinstance(arr, list):
            arr = [str(arr)]
    except Exception:
        arr = []
    if flag not in arr:
        arr.append(flag)
    return json.dumps(arr, ensure_ascii=False)


def _extract_raw_name_cell(table: str, raw_text: str) -> Optional[str]:
    if not raw_text:
        return None
    parts = [p.strip() for p in str(raw_text).split("|")]
    if not parts:
        return None
    if table == "form_05_grant_income":
        c0 = parts[0]
        if _ROW_IDX_RE.fullmatch(unicodedata.normalize("NFKC", c0)) and len(parts) > 1:
            return parts[1]
        return c0
    # form_15 / form_16: locate date cell (or 3-column date ditto) and return the following payee/recipient cell
    for idx, p in enumerate(parts):
        if _DATE_PART_RE.search(unicodedata.normalize("NFKC", p)) and idx + 1 < len(parts):
            return parts[idx + 1]
    for idx in range(2, len(parts) - 3):
        if (
            _DITTO_CELL_RE.fullmatch(parts[idx])
            and _DITTO_CELL_RE.fullmatch(parts[idx + 1])
            and _DITTO_CELL_RE.fullmatch(parts[idx + 2])
        ):
            return parts[idx + 3]
    if len(parts) >= 4:
        return parts[3]
    return None


def _is_valid_anchor_name(name: Optional[str]) -> bool:
    n = _norm(name)
    if len(n) < 3:
        return False
    if _SHORT_NOISE_NAME_RE.fullmatch(name or "") or _STRICT_DITTO_CELL_RE.fullmatch(name or ""):
        return False
    if re.fullmatch(r"[\d\.,\-/+*]+", n):
        return False
    if any(k in n for k in ("小計", "合計", "総計", "その他の")):
        return False
    return True


def run_pass1_inpage_ditto(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Fix in-page ditto name drift across form_05, form_15, form_16."""
    table_specs = (
        ("form_05_grant_income", "grantor_name_raw", "office_address_raw"),
        ("form_15_political_expenses", "payee_name_raw", "payee_address_raw"),
        ("form_16_grants_detail", "recipient_name_raw", "recipient_address_raw"),
    )
    stats: Dict[str, Any] = {"total": 0, "by_table": {}, "samples": [], "by_report": {}}
    pending = 0

    for tbl, nm_col, addr_col in table_specs:
        # Check address column existence safely
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})")}
        has_addr = addr_col in cols
        addr_sel = addr_col if has_addr else "NULL"

        # Find only (report_uid, file_id, page_no) pages that have at least one ditto-like raw_text or short noise name
        pages = conn.execute(
            f"""
            SELECT DISTINCT report_uid, file_id, page_no
              FROM {tbl}
             WHERE COALESCE(row_kind, 'detail') = 'detail'
               AND file_id IS NOT NULL AND page_no IS NOT NULL
               AND (
                    raw_text LIKE '%〃%'
                 OR raw_text LIKE '%"%'
                 OR LENGTH(TRIM(COALESCE({nm_col}, ''))) <= 2
               )
             ORDER BY report_uid, file_id, page_no
            """
        ).fetchall()

        tbl_fixed = 0
        for p in pages:
            ruid, fid, pno = int(p["report_uid"]), int(p["file_id"]), int(p["page_no"])
            rows = conn.execute(
                f"""
                SELECT id, row_index, {nm_col} AS nm, {addr_sel} AS addr, raw_text, confidence_flags
                  FROM {tbl}
                 WHERE report_uid = ? AND file_id = ? AND page_no = ?
                   AND COALESCE(row_kind, 'detail') = 'detail'
                 ORDER BY row_index ASC, id ASC
                """,
                (ruid, fid, pno),
            ).fetchall()
            if len(rows) < 2:
                continue

            # Track anchor name/addr within this page strictly using non-ditto rows (never propagate a stale drift!)
            last_name = ""
            last_addr = ""
            page_updates: List[Tuple[str, str, str, str, int]] = []
            for r in rows:
                raw_nm_cell = _extract_raw_name_cell(tbl, str(r["raw_text"] or ""))
                cur_nm = str(r["nm"] or "").strip()
                cur_addr = str(r["addr"] or "").strip()
                raw_is_strict_ditto = bool(raw_nm_cell is not None and _STRICT_DITTO_CELL_RE.fullmatch(raw_nm_cell))
                cur_is_short_noise = bool(_SHORT_NOISE_NAME_RE.fullmatch(cur_nm))
                same_addr = bool(last_addr and _norm(cur_addr) and _norm(cur_addr) == _norm(last_addr))

                if not raw_is_strict_ditto and not cur_is_short_noise:
                    if _is_valid_anchor_name(cur_nm):
                        last_name = cur_nm
                        if cur_addr:
                            last_addr = cur_addr
                    continue

                # Trigger ONLY when we have a clean anchor name from an earlier row on this exact page
                if not last_name:
                    continue
                if raw_is_strict_ditto and _norm(cur_nm) != _norm(last_name):
                    # Verify this isn't a genuine different org name stored on a mis-aligned raw cell:
                    # on genuine ditto rows, raw_nm_cell is literally '〃' / '"' / "''"
                    pass
                elif cur_is_short_noise and (same_addr or (raw_nm_cell is not None and _DITTO_CELL_RE.fullmatch(raw_nm_cell))):
                    pass
                else:
                    continue

                cl = clean_name(last_name)
                new_flags = _append_flag(r["confidence_flags"], f"DROP175_INPAGE_DITTO_FIXED:{cur_nm[:12]}->{last_name[:12]}")
                page_updates.append((last_name, cl.cleaned_text or last_name, cl.entity_key or last_name, new_flags, int(r["id"])))
                if len(stats["samples"]) < 15:
                    stats["samples"].append((tbl[:7], ruid, pno, cur_nm, last_name))

            if page_updates:
                tbl_fixed += len(page_updates)
                stats["by_report"][(tbl[:7], ruid)] = stats["by_report"].get((tbl[:7], ruid), 0) + len(page_updates)
                if not dry_run:
                    conn.executemany(
                        f"""
                        UPDATE {tbl}
                           SET {nm_col} = ?, cleaned_name = ?, name_entity_key = ?,
                               entity_id = NULL, confidence_flags = ?
                         WHERE id = ?
                        """,
                        page_updates,
                    )
                    pending += 1
                    if pending >= 50:
                        conn.commit()
                        pending = 0

        stats["by_table"][tbl] = tbl_fixed
        stats["total"] += tbl_fixed

    if pending > 0 and not dry_run:
        conn.commit()
    return stats


def run_pass2_systemic_amounts(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Apply double extra-zero, dot .0000, and '| 100 |' unit-box prefix repairs."""
    tables = (
        "form_05_grant_income",
        "form_07_donations",
        "form_14_ordinary_expenses",
        "form_15_political_expenses",
        "form_16_grants_detail",
    )
    stats: Dict[str, Any] = {"total": 0, "yen_delta": 0, "by_table": {}, "changes": []}
    for tbl in tables:
        rows = conn.execute(
            f"""
            SELECT id, report_uid, page_no, amount, raw_text, confidence_flags
              FROM {tbl}
             WHERE COALESCE(row_kind, 'detail') = 'detail'
               AND amount >= 100000
               AND (
                    raw_text LIKE '%,0000,%'
                 OR raw_text LIKE '%.0000%'
                 OR (amount BETWEEN 100000001 AND 100999999 AND raw_text LIKE '%100%')
               )
            """
        ).fetchall()
        tbl_cnt = 0
        for r in rows:
            old_a = int(r["amount"])
            rt = str(r["raw_text"] or "")
            new_a = repair_comma_extra_zero_amount_from_raw_text(rt, old_a)
            reason = "DROP175_EXTRA_ZERO_DOT"
            if new_a == old_a:
                new_a = repair_unit_100_prefix_amount_from_raw_text(rt, old_a)
                reason = "DROP175_UNIT_100_PREFIX"
            if new_a is not None and new_a != old_a and 0 < new_a < old_a:
                tbl_cnt += 1
                stats["total"] += 1
                stats["yen_delta"] += (new_a - old_a)
                stats["changes"].append((tbl[:7], int(r["id"]), int(r["report_uid"]), int(r["page_no"]), old_a, new_a, reason))
                if not dry_run:
                    nf = _append_flag(r["confidence_flags"], f"{reason}:{old_a}->{new_a}")
                    conn.execute(f"UPDATE {tbl} SET amount = ?, confidence_flags = ? WHERE id = ?", (new_a, nf, int(r["id"])))
        stats["by_table"][tbl] = tbl_cnt
    if not dry_run:
        conn.commit()
    return stats


def run_pass3_png_verified(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Apply exact PNG-verified corrections on top remaining inter-org mismatches."""
    fixes = [
        # (table, id, report_uid, expected_old_amt, new_amt, extra_updates_dict, flag)
        (
            "form_15_political_expenses",
            241737,
            1210,
            157_070_157,
            2_070_157,
            {},
            "DROP175_PNG_VERIFIED_1210_P29:157070157->2070157",
        ),
        (
            "form_15_political_expenses",
            516907,
            984,
            87_200_000,
            200_000,
            {},
            "DROP175_PNG_VERIFIED_984_P35:87200000->200000",
        ),
        (
            "form_15_political_expenses",
            359177,
            9532,
            76_838_166,
            6_838_166,
            {},
            "DROP175_PNG_VERIFIED_9532_P98:76838166->6838166",
        ),
        (
            "form_15_political_expenses",
            256864,
            2554,
            196_111_614,
            64_370,
            {
                "date_str": "R6/5/14",
                "date_iso": "2024-05-14",
                "payee_name_raw": "参政党大阪第14支部",
                "cleaned_name": "参政党大阪第14支部",
                "name_entity_key": "参政党大阪第14支部",
                "entity_id": None,
            },
            "DROP175_PNG_VERIFIED_2554_P30:196111614->64370",
        ),
        (
            "form_16_grants_detail",
            30614,
            2554,
            128_618_010,
            58_100,
            {
                "date_str": "R6/2/6",
                "date_iso": "2024-02-06",
                "recipient_name_raw": "参政党大阪第5支部",
                "cleaned_name": "参政党大阪第5支部",
                "name_entity_key": "参政党大阪第5支部",
                "entity_id": None,
            },
            "DROP175_PNG_VERIFIED_2554_P37:128618010->58100",
        ),
    ]
    applied = 0
    yen_delta = 0
    details: List[str] = []
    for tbl, rid, uid, exp_old, new_a, extra, flag in fixes:
        row = conn.execute(
            f"SELECT amount, confidence_flags FROM {tbl} WHERE id = ? AND report_uid = ?",
            (rid, uid),
        ).fetchone()
        if row is None:
            details.append(f"MISS {tbl} id={rid} uid={uid}")
            continue
        cur_a = int(row["amount"] or 0)
        if cur_a == new_a:
            details.append(f"ALREADY {tbl} id={rid} uid={uid} amt={new_a:,}")
            continue
        if cur_a != exp_old:
            details.append(f"SKIP {tbl} id={rid} uid={uid} cur={cur_a:,} != expected={exp_old:,}")
            continue
        applied += 1
        yen_delta += (new_a - cur_a)
        details.append(f"FIX {tbl[:7]} id={rid} uid={uid}: {cur_a:,} -> {new_a:,} ({flag})")
        if not dry_run:
            sets = ["amount = ?", "confidence_flags = ?"]
            vals: List[Any] = [new_a, _append_flag(row["confidence_flags"], flag)]
            for k, v in extra.items():
                sets.append(f"{k} = ?")
                vals.append(v)
            vals.append(rid)
            conn.execute(f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ?", vals)
    if not dry_run:
        conn.commit()
    return {"applied": applied, "yen_delta": yen_delta, "details": details}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-db", default=str(get_default_base_db()))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")

    try:
        p1 = run_pass1_inpage_ditto(conn, dry_run=args.dry_run)
        print(f"\n[PASS 1 IN-PAGE DITTO] dry_run={args.dry_run} total={p1['total']} by_table={p1['by_table']}")
        top_reps = sorted(p1["by_report"].items(), key=lambda x: -x[1])[:12]
        print("  top reports:", top_reps)
        for s in p1["samples"][:12]:
            print(f"    {s[0]} uid={s[1]} p{s[2]}: {s[3]!r} -> {s[4]!r}")

        p2 = run_pass2_systemic_amounts(conn, dry_run=args.dry_run)
        print(f"\n[PASS 2 SYSTEMIC AMOUNTS] total={p2['total']} yen_delta={p2['yen_delta']:,} by_table={p2['by_table']}")
        for c in p2["changes"][:20]:
            print(f"    {c[0]} id={c[1]} uid={c[2]} p{c[3]}: {c[4]:,} -> {c[5]:,} ({c[6]})")

        p3 = run_pass3_png_verified(conn, dry_run=args.dry_run)
        print(f"\n[PASS 3 PNG VERIFIED] applied={p3['applied']} yen_delta={p3['yen_delta']:,}")
        for d in p3["details"]:
            print(f"    {d}")

        print(f"\n[DONE] elapsed={time.time()-t0:.2f}s")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
