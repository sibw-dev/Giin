# -*- coding: utf-8 -*-
"""Drop 231: r7_org_catalog hygiene & R6-leak detachment script (idempotent, --dry-run default).

Actions applied to base.db (R7):
  1-A. Sync already-digitized active R7 base_reports back to undigitized catalog rows (41 rows).
  1-B. Deactivate Okinawa standalone 政治資金監査報告書 base_reports (8 rows) and delete all
       pref_code='47' official_org_name LIKE '%監査報告書%' rows from r7_org_catalog.
  1-C. Detach 4 R6-only dissolution reports mistakenly in active R7 base_reports
       (r22758, r22761, r22735, r22304) and delete their catalog rows + 14:DISS:自由民主党川崎市支部連合会青年局.
  1-D. Delete R6-only leftover undigitized rows from r7_org_catalog (44 rows; keeps the 12 rows
       scheduled for genuine R7 PDF replacement in Step 2-A).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.io_utils import configure_utf8_stdio
from pipeline.org_matching import build_political_org_reconcile_key
from pipeline.paths import get_default_base_db

configure_utf8_stdio()

# 1-B: Okinawa standalone audit reports (not 収支報告書)
OKINAWA_AUDIT_REPORT_UIDS: Tuple[int, ...] = (7855, 7857, 7859, 7861, 7896, 7903, 7907, 7910)

# 1-C: Cover-verified R6 dissolution reports mistakenly filed under fiscal_year='R7'
R6_LEAK_ACTIVE_R7_UIDS: Tuple[int, ...] = (22758, 22761, 22735, 22304)
R6_LEAK_EXTRA_CATALOG_KEYS: Tuple[str, ...] = ("14:DISS:自由民主党川崎市支部連合会青年局",)

# 1-D: Keep these 12 undigitized rows because genuine R7 PDFs replace them in Step 2-A
REPLACE_12_CATALOG_KEYS: frozenset[str] = frozenset(
    {
        "01:D:D000000033015",  # 新・室蘭政経同交会
        "06:D:D000000032001",  # 自由民主党山形県上山市第一支部
        "06:D:D000000031998",  # 渋谷耕一後援会
        "06:D:D000000032005",  # 芳賀道也高畠町後援会
        "07:D:D000000032035",  # 品川まさと連合後援会
        "07:D:D000000032038",  # 安藤さとし後援会
        "07:D:D000000032045",  # 湯座一平後援会
        "08:D:D000000032121",  # 茨城県社会民主主義フォーラム
        "27:U:大阪府第1区医療政策連絡協議会",
        "27:D:D000000031977",  # 新仁会
        "37:D:D000000005694",  # 参政党香川県支部連合会
        "43:D:D000000029559",  # 公明党熊本県本部
    }
)


def _plan_actions(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Compute exact idempotent mutations without writing."""
    # Load base_reports + part_no=1 pdf basenames
    br_rows = conn.execute(
        """
        SELECT br.report_uid, br.fiscal_year, br.pref_code, br.report_group_key,
               br.org_name_listed, br.is_active, pf.file_path
        FROM base_reports br
        LEFT JOIN pdf_files pf ON pf.report_uid = br.report_uid AND pf.part_no = 1
        """
    ).fetchall()

    r7_by_pdf: Dict[str, int] = {}
    r7_by_pref_key: Dict[Tuple[str, str], List[int]] = {}
    r6_pdfs: Set[str] = set()
    existing_group_keys: Set[str] = set()
    br_by_uid: Dict[int, Tuple[Any, ...]] = {}

    for uid, fy, pc, gk, nm, act, fp in br_rows:
        uid_i = int(uid)
        br_by_uid[uid_i] = (uid_i, str(fy or ""), str(pc or "00").zfill(2), str(gk or ""), str(nm or ""), int(act or 0))
        if gk:
            existing_group_keys.add(str(gk))
        bname = os.path.basename(fp) if fp else ""
        if fy == "R7" and int(act or 0) == 1:
            if bname:
                r7_by_pdf[bname] = uid_i
            k = build_political_org_reconcile_key(str(nm or ""))
            if k:
                r7_by_pref_key.setdefault((str(pc or "00").zfill(2), k), []).append(uid_i)
        elif fy == "R6" and bname:
            r6_pdfs.add(bname)

    already_digitized_uids: Set[int] = {
        int(r[0])
        for r in conn.execute(
            "SELECT report_uid FROM r7_org_catalog WHERE fiscal_year='R7' AND status='digitized' AND report_uid IS NOT NULL"
        ).fetchall()
    }

    # 1-A: Sync already-digitized active R7 base_reports back to undigitized rows
    sync_1a: List[Tuple[str, int, str]] = []
    undig_rows = conn.execute(
        """
        SELECT org_key, pref_code, official_org_name, sample_pdf_name
        FROM r7_org_catalog
        WHERE fiscal_year='R7' AND status='undigitized'
        ORDER BY pref_code, org_key
        """
    ).fetchall()
    claimed_uids: Set[int] = set(already_digitized_uids)
    for ok, pc, nm, spdf in undig_rows:
        ok_s = str(ok or "")
        pc_s = str(pc or "00").zfill(2)
        nm_s = str(nm or "")
        spdf_s = str(spdf or "")
        if pc_s == "47" and "監査報告書" in nm_s:
            continue
        hit_uid: Optional[int] = None
        if spdf_s and spdf_s in r7_by_pdf:
            hit_uid = r7_by_pdf[spdf_s]
        else:
            k = build_political_org_reconcile_key(nm_s)
            if k and (pc_s, k) in r7_by_pref_key:
                cands = r7_by_pref_key[(pc_s, k)]
                if len(cands) == 1:
                    hit_uid = cands[0]
        if hit_uid is not None and hit_uid not in claimed_uids:
            sync_1a.append((ok_s, hit_uid, nm_s))
            claimed_uids.add(hit_uid)

    # 1-B: Okinawa standalone audit reports
    okinawa_deactivate_uids = [
        uid for uid in OKINAWA_AUDIT_REPORT_UIDS if uid in br_by_uid and br_by_uid[uid][5] == 1
    ]
    okinawa_del_keys = [
        str(r[0])
        for r in conn.execute(
            "SELECT org_key FROM r7_org_catalog WHERE fiscal_year='R7' AND pref_code='47' AND official_org_name LIKE '%監査報告書%'"
        ).fetchall()
    ]

    # 1-C: Active R7 base_reports that are cover-verified R6 dissolution filings
    r6_leak_updates: List[Dict[str, Any]] = []
    for uid in R6_LEAK_ACTIVE_R7_UIDS:
        row = br_by_uid.get(uid)
        if not row:
            continue
        _, fy, _, gk, nm, act = row
        if fy == "R7" and act == 1:
            target_gk = ("R6|" + gk.split("|", 1)[1]) if gk.startswith("R7|") else gk
            collision = (target_gk != gk) and (target_gk in existing_group_keys)
            r6_leak_updates.append(
                {
                    "report_uid": uid,
                    "org_name_listed": nm,
                    "old_gk": gk,
                    "target_gk": target_gk,
                    "collision_deactivate": collision,
                }
            )
    r6_leak_del_keys = [
        str(r[0])
        for r in conn.execute(
            f"""
            SELECT org_key FROM r7_org_catalog
            WHERE fiscal_year='R7'
              AND (report_uid IN ({",".join("?" * len(R6_LEAK_ACTIVE_R7_UIDS))})
                   OR org_key IN ({",".join("?" * len(R6_LEAK_EXTRA_CATALOG_KEYS))}))
            """,
            (*R6_LEAK_ACTIVE_R7_UIDS, *R6_LEAK_EXTRA_CATALOG_KEYS),
        ).fetchall()
    ]

    # 1-D: Delete R6-only leftover undigitized rows (excluding the 12 Step 2-A replacement targets)
    sync_1a_keys = {x[0] for x in sync_1a}
    del_1d_rows: List[Tuple[str, str, str, str]] = []
    for ok, pc, nm, spdf in undig_rows:
        ok_s = str(ok or "")
        pc_s = str(pc or "00").zfill(2)
        nm_s = str(nm or "")
        spdf_s = str(spdf or "")
        if ok_s in sync_1a_keys or ok_s in REPLACE_12_CATALOG_KEYS:
            continue
        if pc_s == "47" and "監査報告書" in nm_s:
            continue
        if spdf_s and spdf_s in r6_pdfs and spdf_s not in r7_by_pdf:
            del_1d_rows.append((ok_s, pc_s, nm_s, spdf_s))

    return {
        "sync_1a": sync_1a,
        "okinawa_deactivate_uids": okinawa_deactivate_uids,
        "okinawa_del_keys": okinawa_del_keys,
        "r6_leak_updates": r6_leak_updates,
        "r6_leak_del_keys": r6_leak_del_keys,
        "del_1d_rows": del_1d_rows,
    }


def apply_catalog_hygiene(base_db: Path, *, apply: bool = False) -> Dict[str, Any]:
    conn = sqlite3.connect(str(base_db), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    try:
        plan = _plan_actions(conn)
        if apply:
            with conn:
                # 1-A
                for ok, uid, _nm in plan["sync_1a"]:
                    conn.execute(
                        "UPDATE r7_org_catalog SET status='digitized', report_uid=? WHERE fiscal_year='R7' AND org_key=?",
                        (uid, ok),
                    )
                # 1-B
                for uid in plan["okinawa_deactivate_uids"]:
                    conn.execute("UPDATE base_reports SET is_active=0 WHERE report_uid=?", (uid,))
                if plan["okinawa_del_keys"]:
                    conn.executemany(
                        "DELETE FROM r7_org_catalog WHERE fiscal_year='R7' AND org_key=?",
                        [(k,) for k in plan["okinawa_del_keys"]],
                    )
                # 1-C
                for upd in plan["r6_leak_updates"]:
                    if upd["collision_deactivate"]:
                        conn.execute(
                            "UPDATE base_reports SET is_active=0 WHERE report_uid=?",
                            (upd["report_uid"],),
                        )
                    else:
                        conn.execute(
                            "UPDATE base_reports SET fiscal_year='R6', report_group_key=? WHERE report_uid=?",
                            (upd["target_gk"], upd["report_uid"]),
                        )
                if plan["r6_leak_del_keys"]:
                    conn.executemany(
                        "DELETE FROM r7_org_catalog WHERE fiscal_year='R7' AND org_key=?",
                        [(k,) for k in plan["r6_leak_del_keys"]],
                    )
                # 1-D
                if plan["del_1d_rows"]:
                    conn.executemany(
                        "DELETE FROM r7_org_catalog WHERE fiscal_year='R7' AND org_key=?",
                        [(r[0],) for r in plan["del_1d_rows"]],
                    )
        return {
            "applied": apply,
            "sync_1a_count": len(plan["sync_1a"]),
            "okinawa_deactivate_count": len(plan["okinawa_deactivate_uids"]),
            "okinawa_del_count": len(plan["okinawa_del_keys"]),
            "r6_leak_update_count": len(plan["r6_leak_updates"]),
            "r6_leak_del_count": len(plan["r6_leak_del_keys"]),
            "del_1d_count": len(plan["del_1d_rows"]),
            "plan": plan,
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Drop 231 r7_org_catalog hygiene & R6-leak detachment")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--apply", action="store_true", help="Commit changes (default: dry-run)")
    args = parser.parse_args()

    res = apply_catalog_hygiene(args.base_db, apply=args.apply)
    mode = "APPLIED" if res["applied"] else "DRY-RUN"
    print(f"[{mode}] base_db={args.base_db}")
    print(f"  1-A sync_to_digitized:     {res['sync_1a_count']}")
    print(f"  1-B okinawa_deactivate_br: {res['okinawa_deactivate_count']}")
    print(f"  1-B okinawa_delete_cat:    {res['okinawa_del_count']}")
    print(f"  1-C r6_leak_update_br:     {res['r6_leak_update_count']}")
    print(f"  1-C r6_leak_delete_cat:    {res['r6_leak_del_count']}")
    print(f"  1-D r6_leftover_del_cat:   {res['del_1d_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
