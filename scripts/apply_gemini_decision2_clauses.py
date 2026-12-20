# -*- coding: utf-8 -*-
"""Apply verified Gemini Decision 2 cover classifications to form_01_cover in base.db.

Rules:
1. Promote checked clauses:
   If diet_org_disposition == 'has_clause_check' AND conf >= 0.70 AND detected_clauses non-empty:
   Set is_diet_clause_1/2/3/deemed = 1 where prob >= 0.50 else 0 (never downgrade an existing 1 to 0).
2. Clear confirmed blank Priority A OCR hallucinations:
   If priority == 'A' AND diet_org_disposition == 'not_diet_related_org'
      AND conf >= 0.95 AND candidate_name_filled_prob < 0.10:
   Set diet_candidate_name = NULL, diet_candidates_json = NULL, is_diet_clause_1/2/3/deemed = 0.
3. Never touch 'unclear_needs_review' or 'diet_candidate_listed_no_check'.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Tuple

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pipeline.paths import get_default_base_db  # noqa: E402

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

CLAUSE_PROB_MAP: Tuple[Tuple[str, str], ...] = (
    ("is_diet_clause_1", "clause_1_prob"),
    ("is_diet_clause_2", "clause_2_prob"),
    ("is_diet_clause_3", "clause_3_prob"),
    ("is_diet_deemed", "clause_deemed_prob"),
)


def load_verified_rows(paths: List[str]) -> Dict[int, Dict[str, Any]]:
    by_uid: Dict[int, Dict[str, Any]] = {}
    for p_str in paths:
        p = Path(p_str)
        if not p.is_file():
            raise FileNotFoundError(f"Results JSONL not found: {p}")
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                continue
            uid = int(obj["report_uid"])
            by_uid[uid] = obj
    return by_uid


def run(args: argparse.Namespace) -> int:
    rows_by_uid = load_verified_rows(args.results_jsonl)
    print(f"[INIT] Loaded {len(rows_by_uid)} verified rows from {len(args.results_jsonl)} file(s) execute={args.execute}", flush=True)

    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")

    promoted: List[Tuple[int, str, str, Dict[str, int]]] = []
    cleared: List[Tuple[int, str, str]] = []
    skipped_no_f1 = 0
    skipped_other = 0
    pending = 0

    try:
        for uid in sorted(rows_by_uid):
            r = rows_by_uid[uid]
            disp = str(r.get("diet_org_disposition") or "")
            conf = float(r.get("diet_org_disposition_conf") or 0.0)
            pri = str(r.get("priority") or "").upper()
            det = str(r.get("detected_clauses") or "").strip()
            cand_p = float(r.get("candidate_name_filled_prob") if r.get("candidate_name_filled_prob") is not None else 1.0)

            f1 = conn.execute(
                """
                SELECT id, is_diet_clause_1, is_diet_clause_2, is_diet_clause_3, is_diet_deemed,
                       diet_candidate_name, diet_candidates_json
                  FROM form_01_cover
                 WHERE report_uid = ?
                 ORDER BY id ASC
                 LIMIT 1
                """,
                (uid,),
            ).fetchone()
            if f1 is None:
                if disp == "has_clause_check" and conf >= args.promote_min_conf and det:
                    f2 = conn.execute(
                        "SELECT file_id, job_id FROM form_02_summary WHERE report_uid = ? ORDER BY id ASC LIMIT 1",
                        (uid,),
                    ).fetchone()
                    if f2 is not None:
                        vals = {
                            db_col: (1 if (r.get(prob_key) is not None and float(r[prob_key]) >= args.clause_prob_threshold) else 0)
                            for db_col, prob_key in CLAUSE_PROB_MAP
                        }
                        promoted.append((uid, pri, f"{r.get('org_name', '')} -> {det} [INSERT f1]", vals))
                        if args.execute:
                            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                            conn.execute(
                                """
                                INSERT INTO form_01_cover(
                                    report_uid, file_id, job_id, page_no, row_index, confidence,
                                    confidence_flags, extracted_at,
                                    is_diet_clause_1, is_diet_clause_2, is_diet_clause_3, is_diet_deemed
                                ) VALUES (?, ?, ?, 1, 0, ?, 'gemini_decision_2', ?, ?, ?, ?, ?)
                                """,
                                (
                                    uid,
                                    int(f2["file_id"]),
                                    int(f2["job_id"]),
                                    round(conf, 4),
                                    now_iso,
                                    vals["is_diet_clause_1"],
                                    vals["is_diet_clause_2"],
                                    vals["is_diet_clause_3"],
                                    vals["is_diet_deemed"],
                                ),
                            )
                            pending += 1
                        continue
                skipped_no_f1 += 1
                continue

            if disp == "has_clause_check" and conf >= args.promote_min_conf and det:
                updates: Dict[str, int] = {}
                for db_col, prob_key in CLAUSE_PROB_MAP:
                    prob_val = r.get(prob_key)
                    if prob_val is None:
                        continue
                    new_v = 1 if float(prob_val) >= args.clause_prob_threshold else 0
                    old_v = f1[db_col]
                    if old_v == 1 and new_v == 0:
                        continue
                    if old_v != new_v:
                        updates[db_col] = new_v
                if updates:
                    promoted.append((uid, pri, f"{r.get('org_name', '')} -> {det}", updates))
                    if args.execute:
                        set_sql = ", ".join(f"{k} = ?" for k in updates)
                        conn.execute(
                            f"UPDATE form_01_cover SET {set_sql} WHERE id = ?",
                            list(updates.values()) + [int(f1["id"])],
                        )
                        pending += 1
            elif (
                pri == "A"
                and disp == "not_diet_related_org"
                and conf >= args.clear_min_conf
                and cand_p < args.clear_max_cand_prob
            ):
                if (
                    f1["diet_candidate_name"] is not None
                    or f1["diet_candidates_json"] is not None
                    or any(f1[c] != 0 for c, _ in CLAUSE_PROB_MAP)
                ):
                    cleared.append((uid, pri, str(r.get("org_name") or "")))
                    if args.execute:
                        conn.execute(
                            """
                            UPDATE form_01_cover
                               SET diet_candidate_name = NULL,
                                   diet_candidates_json = NULL,
                                   is_diet_clause_1 = 0,
                                   is_diet_clause_2 = 0,
                                   is_diet_clause_3 = 0,
                                   is_diet_deemed = 0
                             WHERE id = ?
                            """,
                            (int(f1["id"]),),
                        )
                        pending += 1
            else:
                skipped_other += 1

            if args.execute and pending >= 50:
                conn.commit()
                pending = 0

        if args.execute and pending > 0:
            conn.commit()
    finally:
        conn.close()

    print(f"\n[SUMMARY] promoted={len(promoted)} cleared={len(cleared)} skipped_no_f1={skipped_no_f1} skipped_other={skipped_other}", flush=True)
    for uid, pri, desc, upd in promoted:
        print(f"  [PROMOTE][{pri}] uid={uid:5d} {desc} {upd}", flush=True)
    for uid, pri, name in cleared:
        print(f"  [CLEAR  ][{pri}] uid={uid:5d} {name}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply verified Gemini Decision 2 cover results to base.db.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--results-jsonl", action="append", required=True)
    parser.add_argument("--promote-min-conf", type=float, default=0.70)
    parser.add_argument("--clause-prob-threshold", type=float, default=0.50)
    parser.add_argument("--clear-min-conf", type=float, default=0.95)
    parser.add_argument("--clear-max-cand-prob", type=float, default=0.10)
    parser.add_argument("--execute", action="store_true")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
