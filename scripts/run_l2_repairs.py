# -*- coding: utf-8 -*-
"""Non-regressive deterministic L2 repair runner for adjusting R7 reports (Phase 2 / Drop 142).

Zero OCR and zero paid API calls:
- Skips all reports locked in `seijishikin_overrides/R7_verified.json`.
- Pass 1 (Rule L2-1): reparses `form_02_summary.raw_text` ONLY when prefecture numbered
  row-code template ('1'..'5') is detected, gated by strict `SAVEPOINT` improvement.
- Pass 2 (Rules L2-2..L2-7 + existing reconcile_summary): runs deterministic summary
  identity & breakdown repairs, gated by strict `SAVEPOINT` improvement.
- Default mode is `--dry-run` (rolls back everything). Pass `--execute` to commit in
  50-report batches.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.base_db import (  # noqa: E402
    repair_form02_summary_identities,
    repair_income_detail_forms_from_raw,
    validate_income_breakdown_consistency,
)
from pipeline.forms import parse_son2_summary_structured  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio  # noqa: E402
from pipeline.paths import get_default_base_db, get_default_public_db  # noqa: E402

DEFAULT_VERIFIED_JSON = _REPO_ROOT / "seijishikin_overrides" / "R7_verified.json"
_ROW_CODE_TEMPLATE_RE = re.compile(
    r"(?:収入総額[^\n]*?(?:\||ー|-)\s*1\s*\||前年からの[^\n]*?(?:\||ー|-)\s*2\s*\||本年の収入額[^\n]*?(?:\||ー|-)\s*3\s*\||支出総額[^\n]*?(?:\||ー|-)\s*4\s*\||翌年への繰越額[^\n]*?(?:\||ー|-)\s*5\s*\|)"
)
_INC_BD_COLS = (
    "dues_amount",
    "donation_individual",
    "donation_corp",
    "donation_political_org",
    "donation_anonymous",
    "business_income_total",
    "loan_income_total",
    "grant_income_total",
    "other_income_total",
)
_CORE5_COLS = (
    "total_income",
    "carry_over_prev",
    "income_current_year",
    "total_expense",
    "carry_over_next",
)


def _load_verified_uids(verified_json_path: Path) -> Set[int]:
    uids: Set[int] = set()
    if not verified_json_path.is_file():
        return uids
    data = json.loads(verified_json_path.read_text(encoding="utf-8"))
    for entry in data.values():
        if isinstance(entry, dict) and str(entry.get("report_uid", "")).isdigit():
            uids.add(int(entry["report_uid"]))
    return uids


def compute_effective_diff(conn: sqlite3.Connection, report_uid: int) -> Tuple[int, int, int]:
    """Return `(inc_diff, exp_diff, total_diff)` from `base.db` `form_02_summary` + `form_13_expense_summary`."""
    f2 = conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
    if f2 is None:
        return 0, 0, 0
    f2d = dict(f2)
    f13 = conn.execute(
        "SELECT ordinary_expense_total, political_expense_total FROM form_13_expense_summary WHERE report_uid = ?",
        (report_uid,),
    ).fetchone()
    f_val = int(f2d.get("income_current_year") or 0)
    inc_bd = sum(int(f2d.get(c) or 0) for c in _INC_BD_COLS)
    h_val = int(f2d.get("total_expense") or 0)
    if f13 is not None and (f13[0] is not None or f13[1] is not None):
        u_val = int(f13[0] or 0)
        v_val = int(f13[1] or 0)
    else:
        u_val = int(f2d.get("ordinary_expense_total") or 0)
        v_val = int(f2d.get("political_expense_total") or 0)
    inc_diff = abs(f_val - inc_bd)
    exp_diff = abs(h_val - (u_val + v_val))
    return inc_diff, exp_diff, inc_diff + exp_diff


def _raw_text_to_grid(raw_text: str) -> List[List[Tuple[str, float]]]:
    grid: List[List[Tuple[str, float]]] = []
    for ln in (raw_text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        cells = [(p.strip(), 0.9) for p in ln.split(" | ") if p.strip()]
        if cells:
            grid.append(cells)
    return grid


def _select_target_uids(
    public_db_path: Path,
    base_conn: sqlite3.Connection,
    verified_uids: Set[int],
    *,
    run_all: bool = False,
    limit: int = 0,
) -> List[int]:
    if run_all:
        rows = base_conn.execute(
            "SELECT DISTINCT report_uid FROM form_02_summary ORDER BY report_uid ASC"
        ).fetchall()
        uids = [int(r[0]) for r in rows if int(r[0]) not in verified_uids]
    else:
        pconn = sqlite3.connect(f"file:{public_db_path}?mode=ro", uri=True, timeout=30.0)
        try:
            rows = pconn.execute("""
                SELECT r.report_uid
                FROM reports r
                WHERE abs(COALESCE(r.income_current_year,0) - (
                    COALESCE(r.dues_amount,0)+COALESCE(r.donation_individual,0)+COALESCE(r.donation_corp,0)
                    +COALESCE(r.donation_political_org,0)+COALESCE(r.donation_anonymous,0)
                    +COALESCE(r.business_income_total,0)+COALESCE(r.loan_income_total,0)
                    +COALESCE(r.grant_income_total,0)+COALESCE(r.other_income_total,0)
                )) > 0
                OR abs(COALESCE(r.total_expense,0) - (
                    COALESCE(r.ordinary_expense_total,0)+COALESCE(r.political_expense_total,0)
                )) > 0
                ORDER BY r.report_uid ASC
            """).fetchall()
        finally:
            pconn.close()
        uids = [int(r[0]) for r in rows if int(r[0]) not in verified_uids]
    if limit > 0:
        uids = uids[:limit]
    return uids


def run_l2_repairs(
    conn: sqlite3.Connection,
    target_uids: Sequence[int],
    *,
    execute: bool = False,
    commit_every: int = 50,
) -> Dict[str, Any]:
    """Run Pass 1 (Rule L2-1) + Pass 2 (Rules L2-2..L2-7) with strict SAVEPOINT gating."""
    t0 = time.monotonic()
    improved_count = 0
    exact_zero_gained = 0
    total_yen_reduced = 0
    reasons: Counter[str] = Counter()
    pending_commits = 0
    pass1_improved = 0
    pass2_improved = 0

    if not execute:
        conn.execute("SAVEPOINT sp_l2_dry_run_outer")

    try:
      for uid in target_uids:
        _, _, before_diff = compute_effective_diff(conn, uid)
        if before_diff == 0:
            continue
        cur_diff = before_diff
        uid_improved = False

        # Pass 1: Rule L2-1 prefecture numbered row-code reparse from stored raw_text
        f2_raw_row = conn.execute(
            "SELECT raw_text FROM form_02_summary WHERE report_uid = ?",
            (uid,),
        ).fetchone()
        raw_txt = str(f2_raw_row[0] or "") if f2_raw_row else ""
        if raw_txt and _ROW_CODE_TEMPLATE_RE.search(raw_txt):
            conn.execute("SAVEPOINT sp_l2_reparse")
            try:
                parsed = parse_son2_summary_structured(_raw_text_to_grid(raw_txt), fallback_text=raw_txt)
                updates = {c: parsed[c] for c in _CORE5_COLS if parsed.get(c) is not None}
                if updates:
                    set_sql = ", ".join(f"{c} = ?" for c in updates)
                    conn.execute(
                        f"UPDATE form_02_summary SET {set_sql} WHERE report_uid = ?",
                        list(updates.values()) + [uid],
                    )
                _, _, after_p1 = compute_effective_diff(conn, uid)
                if after_p1 < cur_diff:
                    conn.execute("RELEASE SAVEPOINT sp_l2_reparse")
                    cur_diff = after_p1
                    pass1_improved += 1
                    uid_improved = True
                    reasons["drop142_l2_1_row_code_reparse"] += 1
                else:
                    conn.execute("ROLLBACK TO SAVEPOINT sp_l2_reparse")
                    conn.execute("RELEASE SAVEPOINT sp_l2_reparse")
            except Exception:
                conn.execute("ROLLBACK TO SAVEPOINT sp_l2_reparse")
                conn.execute("RELEASE SAVEPOINT sp_l2_reparse")
                raise

        # Pass 2: Rules L2-2..L2-7 + existing reconcile_summary deterministic rules
        if cur_diff > 0:
            conn.execute("SAVEPOINT sp_l2_rules")
            try:
                acts1 = repair_form02_summary_identities(conn, uid)
                acts2 = validate_income_breakdown_consistency(conn, uid)
                acts3 = repair_income_detail_forms_from_raw(conn, uid)
                _, _, after_p2 = compute_effective_diff(conn, uid)
                if after_p2 < cur_diff:
                    conn.execute("RELEASE SAVEPOINT sp_l2_rules")
                    cur_diff = after_p2
                    pass2_improved += 1
                    uid_improved = True
                    for a in (acts1 or []) + (acts2 or []):
                        reasons[str(a.get("reason") or "unknown")] += 1
                    if isinstance(acts3, int) and acts3 > 0:
                        reasons["repair_income_detail_forms_from_raw"] += acts3
                    elif isinstance(acts3, list):
                        for a in acts3:
                            reasons[str(a.get("reason") or "repair_income_detail_forms_from_raw")] += 1
                else:
                    conn.execute("ROLLBACK TO SAVEPOINT sp_l2_rules")
                    conn.execute("RELEASE SAVEPOINT sp_l2_rules")
            except Exception:
                try:
                    conn.execute("ROLLBACK TO SAVEPOINT sp_l2_rules")
                    conn.execute("RELEASE SAVEPOINT sp_l2_rules")
                except sqlite3.OperationalError:
                    pass
                raise

        if uid_improved:
            improved_count += 1
            total_yen_reduced += before_diff - cur_diff
            if cur_diff == 0:
                exact_zero_gained += 1
            pending_commits += 1
            if execute and pending_commits >= max(1, commit_every):
                conn.commit()
                pending_commits = 0

    finally:
        if execute:
            conn.commit()
        else:
            conn.execute("ROLLBACK TO SAVEPOINT sp_l2_dry_run_outer")
            conn.execute("RELEASE SAVEPOINT sp_l2_dry_run_outer")

    return {
        "mode": "execute" if execute else "dry_run",
        "target_count": len(target_uids),
        "improved_count": improved_count,
        "pass1_row_code_improved": pass1_improved,
        "pass2_rules_improved": pass2_improved,
        "exact_zero_gained": exact_zero_gained,
        "total_yen_reduced": total_yen_reduced,
        "actions_by_reason": dict(reasons.most_common()),
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Non-regressive deterministic L2 repair runner (Drop 142).")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--verified-json", default=str(DEFAULT_VERIFIED_JSON))
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--commit-every", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    verified_uids = _load_verified_uids(Path(args.verified_json))
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        target_uids = _select_target_uids(
            Path(args.public_db),
            conn,
            verified_uids,
            run_all=bool(args.all),
            limit=int(args.limit),
        )
        summary = run_l2_repairs(
            conn,
            target_uids,
            execute=(bool(args.execute) and not bool(args.dry_run)),
            commit_every=int(args.commit_every),
        )
    finally:
        conn.close()

    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
