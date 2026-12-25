# -*- coding: utf-8 -*-
"""Drop 176 Step 1: Structural L2 detail & cross-prefecture cluster cleanup (100% local, $0, OCR zero).

Passes:
  - Pass 1a: Dot middle 4-zero (.0000.), dot-thousands Y+M+D(+house_no) concat, and
             middle 3-digit box vertical-rule over-strip repairs on form_05/07/14/15/16.
  - Pass 1b: 3-column Y/M/D date ditto misindexed payee recovery on form_14/15/16
             (clears stale entity_id so build_core() re-links cleanly).
  - Pass 1c: 1-to-1 dirty form_15 <- clean form_16 twin amount repair on (report_uid, norm_name, norm_dt),
             including clean form_16 rows whose stored amount was NULL.
  - Pass 2:  Split automatic cross-prefecture homonym merges in unique_entity_redirects / entity_clusters
             (never splits national HQ entities or 一般財団法人国民政治協会).

Safety invariants:
  - NEVER modifies form_02_summary, form_13_expense_summary, or core_reports.
  - WAL mode, timeout=30.0, chunked commits every 50 reports.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.base_db.inserters import (  # noqa: E402
    _EXP_3DITTO_SET,
    _is_valid_recovered_payee,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_dot_thousands_ymd_concat_from_raw_text,
    repair_middle_box_vertical_rule_from_raw_text,
)
from pipeline.cleansing.name import clean_name  # noqa: E402
from pipeline.core_etl import (  # noqa: E402
    _HQ_ORG_TO_PARTY,
    _extract_strict_clean_box_amount,
    _reconcile_key_cached,
)
from pipeline.domain import PREF_NAME_TO_CODE, normalize_and_validate_date  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso  # noqa: E402
from pipeline.paths import get_default_base_db  # noqa: E402

configure_utf8_stdio()

_AUTO_CROSS_PREF_REASONS = (
    "wave1_exact_norm_dedup",
    "clean_org_name_dedup",
    "pol_org_exact_reconcile",
    "edge_symbol_strip_exact_merge",
)
_NATIONAL_EXEMPT_NAMES: Set[str] = set(_HQ_ORG_TO_PARTY.keys()) | {"一般財団法人国民政治協会"}
_PDF_PREF_RE = re.compile(r"^202\d_([^_]+)_")
_ADDR_LIKE_CAND_RE = re.compile(r"(?:\d+丁目|\d+-\d+-\d+)")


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


def _commit_if_needed(conn: sqlite3.Connection, dry_run: bool, seen_reports: Set[int], pending_ops: int) -> int:
    if dry_run:
        return pending_ops
    if len(seen_reports) >= 50:
        conn.commit()
        seen_reports.clear()
        return 0
    return pending_ops


def run_pass1a_amount_repairs(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Apply dot .0000., dot-thousands YMD concat, and middle-box vertical-rule repairs."""
    tables = (
        "form_05_grant_income",
        "form_07_donations",
        "form_14_ordinary_expenses",
        "form_15_political_expenses",
        "form_16_grants_detail",
    )
    stats: Dict[str, Any] = {
        "total_rows": 0,
        "total_delta_yen": 0,
        "by_rule": {"dot_mid_0000": 0, "dot_ymd_concat": 0, "mid_box_vr": 0},
        "by_table": {},
        "samples": [],
    }
    seen_reports: Set[int] = set()
    pending = 0
    for tbl in tables:
        tbl_cnt = 0
        rows = conn.execute(
            f"""
            SELECT id, report_uid, amount, date_str, confidence_flags, raw_text
              FROM {tbl}
             WHERE COALESCE(row_kind, 'detail') = 'detail'
               AND amount IS NOT NULL AND amount > 0
               AND raw_text IS NOT NULL
            """
        ).fetchall()
        for row_id, ruid, amt, dstr, cflags, raw_text in rows:
            cur = int(amt)
            new_amt = cur
            new_dstr = dstr
            applied: List[str] = []

            a1 = repair_comma_extra_zero_amount_from_raw_text(raw_text, new_amt)
            if a1 is not None and a1 != new_amt:
                new_amt = int(a1)
                applied.append("dot_mid_0000")

            a2, rec_d = repair_dot_thousands_ymd_concat_from_raw_text(raw_text, new_amt)
            if a2 is not None and a2 != new_amt:
                new_amt = int(a2)
                if not new_dstr and rec_d:
                    new_dstr = rec_d
                applied.append("dot_ymd_concat")

            a3 = repair_middle_box_vertical_rule_from_raw_text(raw_text, new_amt)
            if a3 is not None and a3 != new_amt:
                new_amt = int(a3)
                applied.append("mid_box_vr")

            if new_amt == cur:
                continue
            delta = new_amt - cur
            stats["total_rows"] += 1
            stats["total_delta_yen"] += delta
            tbl_cnt += 1
            for r_tag in applied:
                stats["by_rule"][r_tag] += 1
            if len(stats["samples"]) < 15:
                stats["samples"].append({
                    "table": tbl,
                    "id": row_id,
                    "report_uid": ruid,
                    "old_amt": cur,
                    "new_amt": new_amt,
                    "rules": applied,
                    "raw": str(raw_text)[:90],
                })
            if not dry_run:
                new_flags = _append_flag(cflags, f"DROP176_AMT_FIXED:{'+'.join(applied)}")
                conn.execute(
                    f"UPDATE {tbl} SET amount = ?, date_str = ?, confidence_flags = ? WHERE id = ?",
                    (new_amt, new_dstr, new_flags, row_id),
                )
                seen_reports.add(int(ruid))
                pending = _commit_if_needed(conn, dry_run, seen_reports, pending + 1)
        if tbl_cnt:
            stats["by_table"][tbl] = tbl_cnt
    if not dry_run and pending:
        conn.commit()
    return stats


def run_pass1b_3col_date_ditto(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Recover misindexed payee names following 3-column date ditto cells ('\" | 〃 | 〃 | Name |')."""
    specs = (
        ("form_14_ordinary_expenses", "payee_name_raw"),
        ("form_15_political_expenses", "payee_name_raw"),
        ("form_16_grants_detail", "recipient_name_raw"),
    )
    stats: Dict[str, Any] = {"total_rows": 0, "by_table": {}, "samples": []}
    seen_reports: Set[int] = set()
    pending = 0
    for tbl, ncol in specs:
        tbl_cnt = 0
        rows = conn.execute(
            f"""
            SELECT id, report_uid, {ncol}, amount, confidence_flags, raw_text
              FROM {tbl}
             WHERE COALESCE(row_kind, 'detail') = 'detail'
               AND raw_text IS NOT NULL
            """
        ).fetchall()
        for row_id, ruid, cur_nm, amt, cflags, raw_text in rows:
            nrt = unicodedata.normalize("NFKC", str(raw_text))
            parts = [p.strip() for p in nrt.split("|") if p.strip()]
            if len(parts) < 6:
                continue
            cand: Optional[str] = None
            for i in range(2, len(parts) - 3):
                if (
                    parts[i] in _EXP_3DITTO_SET
                    and parts[i + 1] in _EXP_3DITTO_SET
                    and parts[i + 2] in _EXP_3DITTO_SET
                ):
                    c_try = parts[i + 3].strip()
                    if (
                        len(c_try) >= 2
                        and c_try not in _EXP_3DITTO_SET
                        and not _ADDR_LIKE_CAND_RE.search(c_try)
                        and _is_valid_recovered_payee(c_try)
                    ):
                        cand = c_try
                        break
            if not cand:
                continue
            cur_s = str(cur_nm or "").strip()
            if cur_s == cand:
                continue
            # Also skip if normalized strings already match
            if re.sub(r"[\s\u3000]+", "", cur_s) == re.sub(r"[\s\u3000]+", "", cand):
                continue
            stats["total_rows"] += 1
            tbl_cnt += 1
            if len(stats["samples"]) < 15:
                stats["samples"].append({
                    "table": tbl,
                    "id": row_id,
                    "report_uid": ruid,
                    "old_name": cur_s,
                    "new_name": cand,
                    "amt": amt,
                })
            if not dry_run:
                cf_res = clean_name(cand)
                cleaned = (getattr(cf_res, "cleaned_text", None) or cand)
                ek = (getattr(cf_res, "entity_key", None) or None)
                new_flags = _append_flag(cflags, "DROP176_3DITTO_PAYEE_FIXED")
                conn.execute(
                    f"""
                    UPDATE {tbl}
                       SET {ncol} = ?, cleaned_name = ?, name_entity_key = ?,
                           entity_id = NULL, confidence_flags = ?
                     WHERE id = ?
                    """,
                    (cand, cleaned, ek, new_flags, row_id),
                )
                seen_reports.add(int(ruid))
                pending = _commit_if_needed(conn, dry_run, seen_reports, pending + 1)
        if tbl_cnt:
            stats["by_table"][tbl] = tbl_cnt
    if not dry_run and pending:
        conn.commit()
    return stats


def run_pass1c_f15_from_clean_f16(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Repair dirty form_15 amounts from clean 1-to-1 form_16 twin rows (including NULL form_16.amount)."""
    def _mk_key(ruid: int, nm: Optional[str], dstr: Optional[str]) -> Optional[Tuple[int, str, str]]:
        nk = _reconcile_key_cached(str(nm or ""))
        dt_raw = str(dstr or "").strip()
        nd = normalize_and_validate_date(dt_raw) or dt_raw
        if not nk or not nd:
            return None
        return (int(ruid), nk, nd)

    f15_by_key: Dict[Tuple[int, str, str], List[Tuple[int, Optional[int], Optional[str], str]]] = defaultdict(list)
    for row_id, ruid, nm, amt, dstr, cflags, raw_text in conn.execute(
        """
        SELECT id, report_uid, payee_name_raw, amount, date_str, confidence_flags, raw_text
          FROM form_15_political_expenses
         WHERE COALESCE(row_kind, 'detail') = 'detail'
           AND raw_text IS NOT NULL
        """
    ).fetchall():
        k = _mk_key(ruid, nm, dstr)
        if k is not None:
            f15_by_key[k].append((int(row_id), (int(amt) if amt is not None else None), cflags, str(raw_text)))

    f16_by_key: Dict[Tuple[int, str, str], List[Tuple[int, Optional[int], str]]] = defaultdict(list)
    for row_id, ruid, nm, amt, dstr, raw_text in conn.execute(
        """
        SELECT id, report_uid, recipient_name_raw, amount, date_str, raw_text
          FROM form_16_grants_detail
         WHERE COALESCE(row_kind, 'detail') = 'detail'
           AND raw_text IS NOT NULL
        """
    ).fetchall():
        k = _mk_key(ruid, nm, dstr)
        if k is not None:
            f16_by_key[k].append((int(row_id), (int(amt) if amt is not None else None), str(raw_text)))

    stats: Dict[str, Any] = {"total_rows": 0, "net_delta_yen": 0, "samples": []}
    seen_reports: Set[int] = set()
    pending = 0

    for k, f16_list in f16_by_key.items():
        f15_list = f15_by_key.get(k)
        if not f15_list:
            continue
        # Remove exact matching (amt == f16_clean or amt == f16_amt) pairs first
        rem_f15: List[Tuple[int, Optional[int], Optional[str], str]] = []
        rem_f16: List[Tuple[int, Optional[int], str]] = []
        used_f16: Set[int] = set()
        for r15 in f15_list:
            r15_id, r15_amt, r15_flags, r15_rt = r15
            matched = False
            if r15_amt is not None and r15_amt > 0:
                for idx16, (r16_id, r16_amt, r16_rt) in enumerate(f16_list):
                    if idx16 in used_f16:
                        continue
                    c16 = _extract_strict_clean_box_amount(r16_rt)
                    if r15_amt == r16_amt or (c16 is not None and r15_amt == c16):
                        used_f16.add(idx16)
                        matched = True
                        break
            if not matched:
                rem_f15.append(r15)
        for idx16, r16 in enumerate(f16_list):
            if idx16 not in used_f16:
                rem_f16.append(r16)
        if len(rem_f15) != 1 or len(rem_f16) != 1:
            continue
        r15_id, r15_amt, r15_flags, r15_rt = rem_f15[0]
        r16_id, _r16_amt, r16_rt = rem_f16[0]
        if _extract_strict_clean_box_amount(r15_rt) is not None:
            continue
        f16_clean = _extract_strict_clean_box_amount(r16_rt)
        if f16_clean is None or f16_clean < 50_000 or f16_clean == r15_amt:
            continue
        old_val = r15_amt or 0
        stats["total_rows"] += 1
        stats["net_delta_yen"] += (f16_clean - old_val)
        if len(stats["samples"]) < 20:
            stats["samples"].append({
                "report_uid": k[0],
                "name_key": k[1],
                "date": k[2],
                "f15_id": r15_id,
                "f16_id": r16_id,
                "old_f15_amt": r15_amt,
                "new_f15_amt": f16_clean,
                "f15_raw": r15_rt[:70],
                "f16_raw": r16_rt[:70],
            })
        if not dry_run:
            new_flags = _append_flag(r15_flags, f"DROP176_F15_FROM_F16:{r16_id}")
            conn.execute(
                "UPDATE form_15_political_expenses SET amount = ?, confidence_flags = ? WHERE id = ?",
                (f16_clean, new_flags, r15_id),
            )
            seen_reports.add(int(k[0]))
            pending = _commit_if_needed(conn, dry_run, seen_reports, pending + 1)

    if not dry_run and pending:
        conn.commit()
    return stats


def _pdf_pref_code(fn: Optional[str]) -> str:
    m = _PDF_PREF_RE.match(str(fn or ""))
    if not m:
        return "00"
    nm = m.group(1)
    if nm == "総務省":
        return "00"
    return PREF_NAME_TO_CODE.get(nm, "00")


def run_pass2_cross_pref_split(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, Any]:
    """Split automatic cross-prefecture homonym merges in unique_entity_redirects & entity_clusters."""
    ent_meta: Dict[str, Tuple[str, str]] = {
        str(eid): (str(nm or ""), str(pc or "00").zfill(2))
        for eid, nm, pc in conn.execute("SELECT entity_id, canonical_name, pref_code FROM entities").fetchall()
    }
    org_meta: Dict[str, Tuple[str, str, str]] = {
        str(eid): (str(nm or ""), str(pc or "00").zfill(2), str(rep or "").strip())
        for eid, nm, pc, rep in conn.execute(
            "SELECT entity_id, org_name, pref_code, representative_name FROM core_organizations"
        ).fetchall()
    }
    rep_prefs: Dict[str, Set[str]] = defaultdict(set)
    rep_has_soumu: Set[str] = set()
    for oeid, fn in conn.execute(
        "SELECT org_entity_id, source_pdf_name FROM core_reports WHERE fiscal_year = 'R7'"
    ).fetchall():
        oeid_s = str(oeid or "")
        m = _PDF_PREF_RE.match(str(fn or ""))
        if not m:
            continue
        pnm = m.group(1)
        if pnm == "総務省":
            rep_has_soumu.add(oeid_s)
        else:
            pc = PREF_NAME_TO_CODE.get(pnm)
            if pc:
                rep_prefs[oeid_s].add(pc)

    def _effective_prefs(eid: str) -> Tuple[Set[str], bool]:
        if eid in rep_prefs or eid in rep_has_soumu:
            return set(rep_prefs.get(eid, set())), (eid in rep_has_soumu)
        pc_set: Set[str] = set()
        om = org_meta.get(eid)
        if om and om[1] not in ("00", ""):
            pc_set.add(om[1])
        em = ent_meta.get(eid)
        if not pc_set and em and em[1] not in ("00", ""):
            pc_set.add(em[1])
        return pc_set, False

    def _is_exempt(eid: str) -> bool:
        nm_e = ent_meta.get(eid, ("", "00"))[0]
        nm_o = org_meta.get(eid, ("", "00", ""))[0]
        return (nm_e in _NATIONAL_EXEMPT_NAMES) or (nm_o in _NATIONAL_EXEMPT_NAMES)

    ph = ",".join("?" for _ in _AUTO_CROSS_PREF_REASONS)
    candidates = conn.execute(
        f"""
        SELECT ec.entity_id, ec.unique_entity_id, ec.reason
          FROM entity_clusters ec
         WHERE ec.entity_id != ec.unique_entity_id
           AND ec.reason IN ({ph})
        """,
        _AUTO_CROSS_PREF_REASONS,
    ).fetchall()

    splits: List[Tuple[str, str, str, Set[str], Set[str]]] = []
    for src_eid_r, dst_uid_r, rsn in candidates:
        src_eid = str(src_eid_r)
        dst_uid = str(dst_uid_r)
        if _is_exempt(src_eid) or _is_exempt(dst_uid):
            continue
        s_prefs, s_soumu = _effective_prefs(src_eid)
        d_prefs, d_soumu = _effective_prefs(dst_uid)
        do_split = False
        if s_prefs and d_prefs and s_prefs.isdisjoint(d_prefs):
            do_split = True
        elif (s_soumu and d_prefs and not d_soumu) or (d_soumu and s_prefs and not s_soumu):
            s_rep = re.sub(r"[\s\u3000]+", "", org_meta.get(src_eid, ("", "", ""))[2])
            d_rep = re.sub(r"[\s\u3000]+", "", org_meta.get(dst_uid, ("", "", ""))[2])
            if s_rep and d_rep and s_rep != d_rep:
                do_split = True
        if do_split:
            splits.append((src_eid, dst_uid, str(rsn), s_prefs or ({"00"} if s_soumu else set()), d_prefs or ({"00"} if d_soumu else set())))

    stats: Dict[str, Any] = {
        "split_count": len(splits),
        "by_reason": {},
        "samples": [],
    }
    now_ts = utc_now_iso()
    for src_eid, dst_uid, rsn, sp, dp in splits:
        stats["by_reason"][rsn] = stats["by_reason"].get(rsn, 0) + 1
        if len(stats["samples"]) < 20:
            stats["samples"].append({
                "src": src_eid,
                "src_name": ent_meta.get(src_eid, ("", ""))[0],
                "src_prefs": sorted(sp),
                "dst": dst_uid,
                "dst_name": ent_meta.get(dst_uid, ("", ""))[0],
                "dst_prefs": sorted(dp),
                "reason": rsn,
            })
    if not dry_run and splits:
        for i in range(0, len(splits), 200):
            chunk = splits[i : i + 200]
            conn.executemany(
                "UPDATE entity_clusters SET unique_entity_id = ?, reason = 'drop176_cross_pref_homonym_split', updated_at = ? WHERE entity_id = ?",
                [(s[0], now_ts, s[0]) for s in chunk],
            )
            conn.executemany(
                "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = ?",
                [(s[0],) for s in chunk],
            )
            conn.commit()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Drop 176 Step 1 local L2 & cross-prefecture cluster cleanup")
    parser.add_argument("--base-db", default=get_default_base_db(), help="Path to base.db")
    parser.add_argument("--dry-run", action="store_true", help="Inspect changes without writing")
    args = parser.parse_args()

    t0 = time.perf_counter()
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        res = {
            "dry_run": bool(args.dry_run),
            "pass1a_amounts": run_pass1a_amount_repairs(conn, dry_run=args.dry_run),
            "pass1b_3col_date_ditto": run_pass1b_3col_date_ditto(conn, dry_run=args.dry_run),
            "pass1c_f15_from_clean_f16": run_pass1c_f15_from_clean_f16(conn, dry_run=args.dry_run),
            "pass2_cross_pref_split": run_pass2_cross_pref_split(conn, dry_run=args.dry_run),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
