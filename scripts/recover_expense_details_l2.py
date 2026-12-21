# -*- coding: utf-8 -*-
"""Phase 1 (L2 / zero-OCR) deterministic item_category recovery for form_14 / form_15.

Fills ONLY NULL/empty ``item_category`` rows in ``form_14_ordinary_expenses`` and
``form_15_political_expenses`` using four strict deterministic rules (no guessing):
  1. same_page_unique: Same ``job_id`` has exactly 1 distinct valid non-empty category.
  2. row_text_header: Row's ``raw_text`` / ``purpose_raw`` uniquely matches a legal category.
  3. prev_page_consecutive: Nearest preceding consecutive page of the same ``form_no``
     within the same ``(report_uid, file_id)`` (stopping at any form boundary) has
     exactly 1 distinct valid non-empty category.
  4. form13_single_nonzero: Report's ``form_13_expense_summary`` has exactly 1 positive
     category column for that form.

Ambiguous rows (0 or >=2 candidates) remain NULL. Commits in 50-report chunks.
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.paths import get_default_base_db  # noqa: E402

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if _stream and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

FORM_14_VALID_CATEGORIES: Tuple[str, ...] = (
    "光熱水費",
    "備品・消耗品費",
    "事務所費",
)

FORM_15_VALID_CATEGORIES: Tuple[str, ...] = (
    "組織活動費",
    "選挙関係費",
    "機関紙誌の発行その他の事業費",
    "調査研究費",
    "寄附・交付金",
    "その他の経費",
)

FORM_14_HEADER_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("光熱水費", ("光熱水費",)),
    ("備品・消耗品費", ("備品・消耗品費", "備品消耗品費")),
    ("事務所費", ("事務所費",)),
)

FORM_15_HEADER_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("組織活動費", ("組織活動費",)),
    ("選挙関係費", ("選挙関係費",)),
    (
        "機関紙誌の発行その他の事業費",
        (
            "機関紙誌の発行その他の事業費",
            "機関紙誌の発行",
            "宣伝事業費",
            "政治資金パーティー開催事業費",
            "その他の事業費",
        ),
    ),
    ("調査研究費", ("調査研究費",)),
    ("寄附・交付金", ("寄附・交付金", "寄附交付金")),
    ("その他の経費", ("その他の経費",)),
)

FORM_14_F13_COLS: Tuple[Tuple[str, str], ...] = (
    ("exp_utility", "光熱水費"),
    ("exp_supplies", "備品・消耗品費"),
    ("exp_office", "事務所費"),
)

FORM_15_F13_COLS: Tuple[Tuple[str, str], ...] = (
    ("exp_org_activity", "組織活動費"),
    ("exp_election", "選挙関係費"),
    ("exp_business_total", "機関紙誌の発行その他の事業費"),
    ("exp_research", "調査研究費"),
    ("exp_grants", "寄附・交付金"),
    ("exp_other", "その他の経費"),
)


def _normalize_compact(text: Optional[str]) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    return re.sub(r"[\s\u3000\|｜]+", "", s)


def _canonical_valid_category(form_no: int, raw_cat: Optional[str]) -> Optional[str]:
    if not raw_cat:
        return None
    s = unicodedata.normalize("NFKC", str(raw_cat)).strip()
    if not s:
        return None
    if "|" in s:
        s = s.split("|", 1)[0].strip()
    valid = FORM_14_VALID_CATEGORIES if form_no == 14 else FORM_15_VALID_CATEGORIES
    if s in valid:
        return s
    return None


def match_row_text_category(form_no: int, raw_text: Optional[str], purpose_raw: Optional[str] = None) -> Optional[str]:
    """Return canonical category iff row text uniquely matches one legal category header."""
    comp = _normalize_compact(raw_text) + " " + _normalize_compact(purpose_raw)
    if not comp.strip():
        return None
    rules = FORM_14_HEADER_RULES if form_no == 14 else FORM_15_HEADER_RULES
    hits: Set[str] = set()
    for canonical, tokens in rules:
        if any(tok in comp for tok in tokens):
            hits.add(canonical)
    if len(hits) == 1:
        return next(iter(hits))
    return None


def _single_nonzero_f13_category(
    f13_row: Optional[sqlite3.Row],
    col_map: Sequence[Tuple[str, str]],
) -> Optional[str]:
    if f13_row is None:
        return None
    positive: List[str] = []
    for col, label in col_map:
        val = f13_row[col]
        if val is not None and int(val) > 0:
            positive.append(label)
    if len(positive) == 1:
        return positive[0]
    return None


def recover_form_categories(
    conn: sqlite3.Connection,
    form_no: int,
    *,
    execute: bool = False,
    chunk_size: int = 50,
) -> Dict[str, int]:
    """Deterministically recover NULL/empty item_category rows for form_no 14 or 15."""
    if form_no not in (14, 15):
        raise ValueError(f"Unsupported form_no: {form_no}")
    table = "form_14_ordinary_expenses" if form_no == 14 else "form_15_political_expenses"
    f13_cols = FORM_14_F13_COLS if form_no == 14 else FORM_15_F13_COLS
    has_sub_cat = form_no == 15

    # Find target report_uids that have at least one NULL/empty item_category row
    target_uids = [
        int(r[0])
        for r in conn.execute(
            f"""
            SELECT DISTINCT report_uid
              FROM {table}
             WHERE item_category IS NULL OR TRIM(item_category) = ''
             ORDER BY report_uid
            """
        ).fetchall()
    ]

    stats: Dict[str, int] = {
        "form_no": form_no,
        "target_reports": len(target_uids),
        "target_rows": 0,
        "resolved_same_page": 0,
        "resolved_row_text": 0,
        "resolved_prev_page": 0,
        "resolved_form13": 0,
        "resolved_total": 0,
        "remaining_null": 0,
        "resolved_pages": 0,
        "resolved_reports": 0,
    }
    if not target_uids:
        return stats

    old_row_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    resolved_page_ids: Set[int] = set()
    resolved_report_ids: Set[int] = set()

    try:
        for start in range(0, len(target_uids), max(1, chunk_size)):
            chunk = target_uids[start : start + max(1, chunk_size)]
            ph = ",".join("?" for _ in chunk)

            # Load all rows for chunk reports
            sub_sel = ", sub_category" if has_sub_cat else ""
            all_rows = conn.execute(
                f"""
                SELECT id, report_uid, file_id, job_id, page_no, item_category, raw_text, purpose_raw{sub_sel}
                  FROM {table}
                 WHERE report_uid IN ({ph})
                 ORDER BY report_uid, file_id, page_no, id
                """,
                chunk,
            ).fetchall()

            # Load page_jobs sequence for chunk reports (to stop at cross-form boundaries)
            pj_by_file: Dict[int, Dict[int, int]] = defaultdict(dict)
            for pj_r in conn.execute(
                f"""
                SELECT pf.file_id, pj.page_no, COALESCE(pj.form_no, -1) AS form_no
                  FROM page_jobs pj
                  JOIN pdf_files pf ON pf.file_id = pj.file_id
                 WHERE pf.report_uid IN ({ph})
                """,
                chunk,
            ).fetchall():
                pj_by_file[int(pj_r["file_id"])][int(pj_r["page_no"])] = int(pj_r["form_no"])

            # Load form_13 summary rows for chunk reports
            f13_col_sql = ", ".join(c for c, _ in f13_cols)
            f13_by_uid: Dict[int, sqlite3.Row] = {}
            for f13_r in conn.execute(
                f"SELECT report_uid, {f13_col_sql} FROM form_13_expense_summary WHERE report_uid IN ({ph})",
                chunk,
            ).fetchall():
                f13_by_uid[int(f13_r["report_uid"])] = f13_r

            # Index unique valid categories by job_id and by (file_id, page_no)
            cats_by_job: Dict[int, Set[str]] = defaultdict(set)
            subcats_by_job: Dict[int, Set[str]] = defaultdict(set)
            cats_by_file_page: Dict[Tuple[int, int], Set[str]] = defaultdict(set)
            subcats_by_file_page: Dict[Tuple[int, int], Set[str]] = defaultdict(set)

            for r in all_rows:
                ccat = _canonical_valid_category(form_no, r["item_category"])
                if ccat:
                    jid = int(r["job_id"])
                    fid = int(r["file_id"])
                    pno = int(r["page_no"])
                    cats_by_job[jid].add(ccat)
                    cats_by_file_page[(fid, pno)].add(ccat)
                    if has_sub_cat and r["sub_category"] and str(r["sub_category"]).strip():
                        subcats_by_job[jid].add(str(r["sub_category"]).strip())
                        subcats_by_file_page[(fid, pno)].add(str(r["sub_category"]).strip())

            updates: List[Tuple] = []
            for r in all_rows:
                raw_cat = r["item_category"]
                if raw_cat is not None and str(raw_cat).strip() != "":
                    continue
                stats["target_rows"] += 1
                rid = int(r["id"])
                uid = int(r["report_uid"])
                fid = int(r["file_id"])
                jid = int(r["job_id"])
                pno = int(r["page_no"])

                chosen_cat: Optional[str] = None
                chosen_sub: Optional[str] = None
                rule_key: Optional[str] = None

                # Rule 1: same-page unique valid category
                job_cats = cats_by_job.get(jid)
                if job_cats and len(job_cats) == 1:
                    chosen_cat = next(iter(job_cats))
                    rule_key = "resolved_same_page"
                    if has_sub_cat:
                        jsc = subcats_by_job.get(jid)
                        chosen_sub = next(iter(jsc)) if jsc and len(jsc) == 1 else chosen_cat

                # Rule 2: row text unique legal category header
                if chosen_cat is None:
                    txt_cat = match_row_text_category(form_no, r["raw_text"], r["purpose_raw"])
                    if txt_cat is not None:
                        chosen_cat = txt_cat
                        rule_key = "resolved_row_text"
                        if has_sub_cat:
                            chosen_sub = chosen_cat

                # Rule 3: nearest preceding consecutive page of the same form_no
                if chosen_cat is None:
                    file_pages = pj_by_file.get(fid, {})
                    cur_p = pno - 1
                    while cur_p >= 1:
                        cur_fno = file_pages.get(cur_p)
                        if cur_fno is None or cur_fno != form_no:
                            break
                        pcats = cats_by_file_page.get((fid, cur_p))
                        if pcats:
                            if len(pcats) == 1:
                                chosen_cat = next(iter(pcats))
                                rule_key = "resolved_prev_page"
                                if has_sub_cat:
                                    psc = subcats_by_file_page.get((fid, cur_p))
                                    chosen_sub = next(iter(psc)) if psc and len(psc) == 1 else chosen_cat
                            break
                        cur_p -= 1

                # Rule 4: single non-zero form_13 category column
                if chosen_cat is None:
                    f13_cat = _single_nonzero_f13_category(f13_by_uid.get(uid), f13_cols)
                    if f13_cat is not None:
                        chosen_cat = f13_cat
                        rule_key = "resolved_form13"
                        if has_sub_cat:
                            chosen_sub = chosen_cat

                if chosen_cat is not None and rule_key is not None:
                    stats[rule_key] += 1
                    stats["resolved_total"] += 1
                    resolved_page_ids.add(jid)
                    resolved_report_ids.add(uid)
                    if has_sub_cat:
                        cur_sub = r["sub_category"]
                        new_sub = cur_sub if (cur_sub is not None and str(cur_sub).strip() != "") else chosen_sub
                        updates.append((chosen_cat, new_sub, rid))
                    else:
                        updates.append((chosen_cat, rid))
                else:
                    stats["remaining_null"] += 1

            if execute and updates:
                if has_sub_cat:
                    conn.executemany(
                        f"UPDATE {table} SET item_category = ?, sub_category = ? WHERE id = ?",
                        updates,
                    )
                else:
                    conn.executemany(
                        f"UPDATE {table} SET item_category = ? WHERE id = ?",
                        updates,
                    )
                conn.commit()
    finally:
        conn.row_factory = old_row_factory

    stats["resolved_pages"] = len(resolved_page_ids)
    stats["resolved_reports"] = len(resolved_report_ids)
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 1 L2 deterministic item_category recovery for form_14/15")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--dry-run", action="store_true", help="Report recoverable counts without modifying DB")
    parser.add_argument("--execute", action="store_true", help="Persist recovered categories to base.db")
    parser.add_argument("--chunk-size", type=int, default=50, help="Reports per commit chunk (default: 50)")
    args = parser.parse_args()

    if args.execute and args.dry_run:
        print("[ERROR] Specify either --dry-run or --execute, not both.", file=sys.stderr)
        return 1
    do_execute = bool(args.execute)

    if not os.path.exists(args.base_db):
        print(f"[FAIL-FAST] base.db not found: {args.base_db}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(args.base_db, timeout=30.0)
    try:
        if do_execute:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
        for fno in (14, 15):
            st = recover_form_categories(conn, fno, execute=do_execute, chunk_size=args.chunk_size)
            mode = "EXECUTE" if do_execute else "DRY-RUN"
            print(
                f"[L2:{mode}] form_{fno}: target_rows={st['target_rows']} target_reports={st['target_reports']} "
                f"resolved={st['resolved_total']} (same_page={st['resolved_same_page']}, "
                f"row_text={st['resolved_row_text']}, prev_page={st['resolved_prev_page']}, "
                f"form13={st['resolved_form13']}) pages={st['resolved_pages']} "
                f"reports={st['resolved_reports']} remaining_null={st['remaining_null']}"
            )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
