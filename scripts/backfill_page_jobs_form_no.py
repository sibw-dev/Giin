# -*- coding: utf-8 -*-
"""Non-destructively backfill `base.db` `page_jobs.form_no` from `batch.db`.

Only updates two strictly safe cases (500-row commit batches, WAL, timeout=30s):
1. `page_jobs.form_no IS NULL OR page_jobs.form_no = 0` when `batch.db` has
   `status = 'done' AND detected_form_no > 0`.
2. `page_jobs.page_no = 1 AND page_jobs.form_no = 15` when `batch.db` has
   `detected_form_no = 1`.

Dry-run is the default; pass `--execute` to commit changes.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Dict, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.io_utils import configure_utf8_stdio, utc_now_iso  # noqa: E402
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_batch_db,
    get_default_public_db,
)


def load_batch_form_map(batch_db_path: str) -> Dict[Tuple[str, int], int]:
    """Load `(pdf_basename, page_no) -> detected_form_no` from `batch.db` (read-only)."""
    conn = sqlite3.connect(f"file:{batch_db_path}?mode=ro", uri=True, timeout=30.0)
    try:
        out: Dict[Tuple[str, int], int] = {}
        sql = """
            SELECT pf.file_path, pj.page_no, pj.detected_form_no
            FROM page_jobs pj
            JOIN pdf_files pf ON pf.file_id = pj.file_id
            WHERE pj.status = 'done'
              AND pj.detected_form_no IS NOT NULL
              AND pj.detected_form_no > 0
        """
        for fp, pno, det in conn.execute(sql).fetchall():
            if not fp:
                continue
            out[(Path(str(fp)).name, int(pno))] = int(det)
        return out
    finally:
        conn.close()


def backfill_page_jobs_form_no(
    base_db_path: str,
    batch_db_path: str,
    *,
    public_db_path: Optional[str] = None,
    commit_batch_size: int = 500,
    execute: bool = False,
) -> Dict[str, object]:
    """Dry-run or execute non-destructive `page_jobs.form_no` backfill."""
    batch_map = load_batch_form_map(batch_db_path)
    conn = sqlite3.connect(
        f"file:{base_db_path}?mode=ro" if not execute else base_db_path,
        uri=(not execute),
        timeout=30.0,
    )
    if execute:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 30000")

    try:
        before_null_or_zero = 0
        before_p1_15 = 0
        updates: list[Tuple[int, int, str]] = []
        restored_null_or_zero = 0
        restored_p1_from_15 = 0

        rows = conn.execute(
            """
            SELECT pj.job_id, pj.page_no, pj.form_no, pf.file_path, pf.report_uid
            FROM page_jobs pj
            JOIN pdf_files pf ON pf.file_id = pj.file_id
            """
        ).fetchall()

        for job_id, pno, fno, fp, _uid in rows:
            pno_i = int(pno)
            bn = Path(str(fp)).name if fp else ""
            b_det = batch_map.get((bn, pno_i))
            is_unclass = fno is None or int(fno) == 0
            if is_unclass:
                before_null_or_zero += 1
                if b_det is not None:
                    updates.append((int(b_det), int(job_id), "null_zero"))
                    restored_null_or_zero += 1
            elif pno_i == 1 and int(fno) == 15:
                before_p1_15 += 1
                if b_det == 1:
                    updates.append((1, int(job_id), "p1_15"))
                    restored_p1_from_15 += 1

        committed_batches = 0
        now = utc_now_iso()
        if execute and updates:
            bs = max(1, int(commit_batch_size))
            for i in range(0, len(updates), bs):
                chunk = updates[i : i + bs]
                conn.executemany(
                    "UPDATE page_jobs SET form_no = ?, updated_at = ? WHERE job_id = ?",
                    [(new_fno, now, jid) for new_fno, jid, _kind in chunk],
                )
                conn.commit()
                committed_batches += 1

        after_null_or_zero = before_null_or_zero - restored_null_or_zero
        after_p1_15 = before_p1_15 - restored_p1_from_15

        rem_p3_unclass: Optional[int] = None
        if public_db_path and Path(public_db_path).is_file():
            pconn = sqlite3.connect(f"file:{public_db_path}?mode=ro", uri=True, timeout=30.0)
            try:
                p3_adj_uids = {
                    int(r[0])
                    for r in pconn.execute(
                        """
                        SELECT r.report_uid
                        FROM reports r
                        JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
                        WHERE o.is_diet_member_related_org = 1
                          AND (
                              COALESCE(r.income_current_year, 0) != (
                                  COALESCE(r.dues_amount,0)+COALESCE(r.donation_individual,0)+COALESCE(r.donation_corp,0)
                                  +COALESCE(r.donation_political_org,0)+COALESCE(r.donation_anonymous,0)
                                  +COALESCE(r.business_income_total,0)+COALESCE(r.loan_income_total,0)
                                  +COALESCE(r.grant_income_total,0)+COALESCE(r.other_income_total,0)
                              )
                              OR COALESCE(r.total_expense, 0) != (
                                  COALESCE(r.ordinary_expense_total,0)+COALESCE(r.political_expense_total,0)
                              )
                          )
                        """
                    ).fetchall()
                }
            finally:
                pconn.close()

            updated_jids = {jid for _nf, jid, _k in updates}
            cnt_rem = 0
            for job_id, _pno, fno, _fp, uid in rows:
                if int(uid) not in p3_adj_uids:
                    continue
                if (fno is None or int(fno) == 0) and int(job_id) not in updated_jids:
                    cnt_rem += 1
            rem_p3_unclass = cnt_rem

        return {
            "execute": bool(execute),
            "batch_map_entries": len(batch_map),
            "before_null_or_zero": before_null_or_zero,
            "restored_null_or_zero": restored_null_or_zero,
            "after_null_or_zero": after_null_or_zero,
            "before_p1_15": before_p1_15,
            "restored_p1_from_15": restored_p1_from_15,
            "after_p1_15": after_p1_15,
            "committed_batches": committed_batches,
            "remaining_unclassified_in_p3_adjusting": rem_p3_unclass,
        }
    finally:
        conn.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Backfill base.db page_jobs.form_no from batch.db.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--batch-db", default=str(get_default_batch_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--commit-batch-size", type=int, default=500)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    summary = backfill_page_jobs_form_no(
        args.base_db,
        args.batch_db,
        public_db_path=args.public_db,
        commit_batch_size=args.commit_batch_size,
        execute=bool(args.execute),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
