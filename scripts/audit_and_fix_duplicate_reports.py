# -*- coding: utf-8 -*-
"""
scripts/audit_and_fix_duplicate_reports.py - Audit and deterministically repair duplicate/non-R7 reports in base.db.

Drop 214:
  - Category A: Yamanashi (pref_code=19) non-R7 URLs (teiki02..teiki06, teili03, r6kaisan) -> re-tag fiscal_year
  - Category B: Osaka (141859/08*.pdf) & Fukuoka (6-r81127-1r8*.pdf) R8 dissolution PDFs -> fiscal_year='R8'
  - Category C: Split PDF parts (Yamaguchi (2_2)/(2_3)/(3_3), Hokkaido （その2）) -> merge detail rows to Part 1 (if any) & deactivate child
  - Category D: Other same-org_entity_id duplicate R7 reports -> audit PDF page 1 text / carry-over chain / correction markers,
                apply only deterministically confirmed fixes (never guess!).

Usage:
  .venv\\Scripts\\python.exe scripts/audit_and_fix_duplicate_reports.py --dry-run
  .venv\\Scripts\\python.exe scripts/audit_and_fix_duplicate_reports.py --apply [--confirmed-json path]
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.base_db.metadata import infer_fiscal_year_from_url
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso
from pipeline.paths import get_default_base_db, get_phase1_refresh_dir

configure_utf8_stdio()

_DETAIL_TABLES: Tuple[str, ...] = (
    "form_03_dues",
    "form_04_party_tickets",
    "form_05_grant_income",
    "form_06_other_income",
    "form_07_donations",
    "form_08_mediated_donations",
    "form_09_party_income",
    "form_10_specified_party",
    "form_11_party_payments",
    "form_12_party_mediation",
    "form_14_ordinary_expenses",
    "form_15_political_expenses",
    "form_16_grants_detail",
    "form_17_assets",
    "form_18_liabilities",
    "form_19_donations_other",
    "form_20_misc",
)

_SPLIT_CHILD_RE = re.compile(
    r"(?:[（(]\s*([2-9]|1[0-9]|20)\s*[/／_]\s*([2-9]|1[0-9]|20)\s*[）)]"
    r"|[（(]\s*その\s*([2-9]|1[0-9]|20)\s*[）)])"
)


def _detect_cover_fy_from_pdf(pdf_path: str) -> Tuple[str, str]:
    """Read text layer of PDF page 1 (if available) to check explicit 令和N年分."""
    if not pdf_path or not Path(pdf_path).is_file():
        return "", ""
    try:
        import pdfplumber

        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                return "", ""
            txt = pdf.pages[0].extract_text() or ""
            norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", txt))
            m = re.search(r"令和0?([2-9])年分", norm)
            if m:
                return f"R{int(m.group(1))}", norm[:120]
            return "", norm[:120]
    except Exception:
        return "", ""


def _replace_group_key_fy(group_key: str, new_fy: str) -> str:
    parts = str(group_key or "").split("|")
    if len(parts) >= 2 and re.match(r"^R\d+$", parts[0]):
        parts[0] = new_fy
        return "|".join(parts)
    return f"{new_fy}|{group_key}"


def _count_detail_rows(conn: sqlite3.Connection, report_uid: int, existing_tables: Set[str]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for tbl in _DETAIL_TABLES:
        if tbl not in existing_tables:
            continue
        cnt = int(conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE report_uid = ?", (report_uid,)).fetchone()[0])
        if cnt > 0:
            counts[tbl] = cnt
    return counts


def _load_confirmed_overrides(path: Optional[Path]) -> Dict[int, Dict[str, Any]]:
    if not path or not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: Dict[int, Dict[str, Any]] = {}
    for k, v in raw.items():
        if isinstance(v, dict) and str(k).isdigit():
            out[int(k)] = v
    return out


def build_repair_plan(
    conn: sqlite3.Connection,
    confirmed_overrides: Optional[Dict[int, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Inspect active R7 base_reports and produce deterministic repair actions."""
    confirmed = confirmed_overrides or {}
    existing_tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    actions: List[Dict[str, Any]] = []
    planned_uids: Set[int] = set()

    # 1. Explicit non-R7 URL tokens across ALL active R7 base_reports (Yamanashi, Osaka R8, Fukuoka R8)
    url_rows = conn.execute(
        """
        SELECT br.report_uid, br.pref_code, br.org_entity_id, br.org_name_listed, br.report_group_key,
               br.filing_type,
               COALESCE((SELECT pf.source_pdf_url FROM pdf_files pf WHERE pf.report_uid = br.report_uid AND pf.source_pdf_url LIKE 'http%' LIMIT 1), '') AS pdf_url,
               COALESCE((SELECT pf.file_path FROM pdf_files pf WHERE pf.report_uid = br.report_uid LIMIT 1), '') AS file_path
          FROM base_reports br
         WHERE br.fiscal_year = 'R7' AND br.is_active = 1
        """
    ).fetchall()

    for r in url_rows:
        uid = int(r[0])
        pref = str(r[1] or "")
        oeid = str(r[2] or "")
        oname = str(r[3] or "")
        gkey = str(r[4] or "")
        ftype = str(r[5] or "regular")
        purl = str(r[6] or "")
        fpath = str(r[7] or "")
        inferred_fy = infer_fiscal_year_from_url(purl)
        if inferred_fy and inferred_fy != "R7":
            new_ftype = "dissolution" if (inferred_fy == "R8" or "kaisan" in purl.lower() or "解散" in Path(fpath).name) else ftype
            actions.append(
                {
                    "report_uid": uid,
                    "pref_code": pref,
                    "org_entity_id": oeid,
                    "org_name": oname,
                    "action": "SET_FISCAL_YEAR",
                    "new_fiscal_year": inferred_fy,
                    "new_filing_type": new_ftype,
                    "parent_report_uid": "",
                    "reason": f"url_fy_token:{inferred_fy}",
                    "file_name": Path(fpath).name if fpath else "",
                    "pdf_url": purl,
                    "detail_rows": "",
                    "chain_info": "",
                }
            )
            planned_uids.add(uid)

    # 2. Apply explicitly confirmed overrides (verified via PDF visual inspection)
    if confirmed:
        ph = ",".join("?" for _ in confirmed)
        ov_rows = conn.execute(
            f"""
            SELECT br.report_uid, br.pref_code, br.org_entity_id, br.org_name_listed, br.filing_type,
                   COALESCE((SELECT pf.source_pdf_url FROM pdf_files pf WHERE pf.report_uid = br.report_uid AND pf.source_pdf_url LIKE 'http%' LIMIT 1), '') AS pdf_url,
                   COALESCE((SELECT pf.file_path FROM pdf_files pf WHERE pf.report_uid = br.report_uid LIMIT 1), '') AS file_path
              FROM base_reports br
             WHERE br.report_uid IN ({ph}) AND br.is_active = 1
            """,
            tuple(confirmed.keys()),
        ).fetchall()
        for r in ov_rows:
            uid = int(r[0])
            if uid in planned_uids:
                continue
            ov = confirmed[uid]
            act = str(ov.get("action") or "").strip()
            if act not in ("SET_FISCAL_YEAR", "DEACTIVATE", "MERGE_SPLIT_CHILD", "MARK_CORRECTION", "KEEP_DISTINCT"):
                continue
            fpath = str(r[6] or "")
            d_cnts = _count_detail_rows(conn, uid, existing_tables)
            actions.append(
                {
                    "report_uid": uid,
                    "pref_code": str(r[1] or ""),
                    "org_entity_id": str(r[2] or ""),
                    "org_name": str(r[3] or ""),
                    "action": act,
                    "new_fiscal_year": str(ov.get("new_fiscal_year") or ""),
                    "new_filing_type": str(ov.get("new_filing_type") or str(r[4] or "regular")),
                    "parent_report_uid": str(ov.get("parent_report_uid") or ""),
                    "reason": str(ov.get("reason") or "pdf_visual_verified"),
                    "file_name": Path(fpath).name if fpath else "",
                    "pdf_url": str(r[5] or ""),
                    "detail_rows": json.dumps(d_cnts, ensure_ascii=False) if d_cnts else "{}",
                    "chain_info": str(ov.get("note") or ""),
                }
            )
            planned_uids.add(uid)

    # 3. Remaining duplicate active R7 reports sharing the same core_organizations.entity_id
    dup_groups = conn.execute(
        """
        SELECT cr.org_entity_id, br.pref_code, co.org_name, GROUP_CONCAT(cr.report_uid) AS uids
          FROM core_reports cr
          JOIN base_reports br ON br.report_uid = cr.report_uid
          JOIN core_organizations co ON co.entity_id = cr.org_entity_id
         WHERE cr.fiscal_year = 'R7' AND br.is_active = 1
         GROUP BY cr.org_entity_id
        HAVING COUNT(*) > 1
         ORDER BY br.pref_code, co.org_name
        """
    ).fetchall()

    for g in dup_groups:
        uids = [int(x) for x in str(g[3]).split(",") if int(x) not in planned_uids]
        if len(uids) < 2:
            continue
        ph = ",".join("?" for _ in uids)
        sub = conn.execute(
            f"""
            SELECT br.report_uid, br.pref_code, br.org_entity_id, br.org_name_listed, br.filing_type,
                   cr.carry_over_prev, cr.income_current_year, cr.total_expense, cr.carry_over_next,
                   cr.source_pdf_name, cr.pdf_url,
                   COALESCE((SELECT pf.file_path FROM pdf_files pf WHERE pf.report_uid = br.report_uid LIMIT 1), '') AS file_path
              FROM base_reports br
              JOIN core_reports cr ON cr.report_uid = br.report_uid
             WHERE br.report_uid IN ({ph})
             ORDER BY br.report_uid
            """,
            uids,
        ).fetchall()

        # Detect split children when a Part 1 exists in the same group
        part1_candidates = [x for x in sub if not _SPLIT_CHILD_RE.search(unicodedata.normalize("NFKC", str(x[9] or "")))]
        if not part1_candidates:
            part1_candidates = [
                x
                for x in sub
                if re.search(r"[（(]\s*1\s*[/／_]\s*\d+\s*[）)]|[（(]\s*その\s*1\s*[）)]", unicodedata.normalize("NFKC", str(x[9] or "")))
            ]
        parent_uid = int(part1_candidates[0][0]) if len(part1_candidates) == 1 else None

        handled_in_group: Set[int] = set()
        if parent_uid is not None:
            for x in sub:
                uid = int(x[0])
                if uid == parent_uid:
                    continue
                fn_norm = unicodedata.normalize("NFKC", str(x[9] or ""))
                if _SPLIT_CHILD_RE.search(fn_norm):
                    d_cnts = _count_detail_rows(conn, uid, existing_tables)
                    actions.append(
                        {
                            "report_uid": uid,
                            "pref_code": str(x[1] or ""),
                            "org_entity_id": str(x[2] or ""),
                            "org_name": str(x[3] or ""),
                            "action": "MERGE_SPLIT_CHILD",
                            "new_fiscal_year": "",
                            "new_filing_type": "",
                            "parent_report_uid": str(parent_uid),
                            "reason": "split_pdf_part_child",
                            "file_name": str(x[9] or ""),
                            "pdf_url": str(x[10] or ""),
                            "detail_rows": json.dumps(d_cnts, ensure_ascii=False),
                            "chain_info": f"parent={parent_uid}",
                        }
                    )
                    planned_uids.add(uid)
                    handled_in_group.add(uid)

        remaining = [x for x in sub if int(x[0]) not in handled_in_group]
        if len(remaining) < 2:
            continue

        # Report remaining pairs for explicit verification (audit PDF page 1 + carry-over chain)
        chain_edges: List[str] = []
        for a in remaining:
            for b in remaining:
                if int(a[0]) != int(b[0]) and a[8] not in (None, 0) and a[8] == b[5]:
                    chain_edges.append(f"{a[0]}.next({a[8]})=={b[0]}.prev({b[5]})")
        chain_str = ";".join(chain_edges)

        for x in remaining:
            uid = int(x[0])
            pdf_fy, _snip = _detect_cover_fy_from_pdf(str(x[11] or ""))
            d_cnts = _count_detail_rows(conn, uid, existing_tables)
            actions.append(
                {
                    "report_uid": uid,
                    "pref_code": str(x[1] or ""),
                    "org_entity_id": str(x[2] or ""),
                    "org_name": str(x[3] or ""),
                    "action": "NEEDS_REVIEW",
                    "new_fiscal_year": pdf_fy if (pdf_fy and pdf_fy != "R7") else "",
                    "new_filing_type": "",
                    "parent_report_uid": "",
                    "reason": f"cover_text_fy={pdf_fy}" if pdf_fy else "same_eid_dup_r7",
                    "file_name": str(x[9] or ""),
                    "pdf_url": str(x[10] or ""),
                    "detail_rows": json.dumps(d_cnts, ensure_ascii=False),
                    "chain_info": f"prev={x[5]},inc={x[6]},exp={x[7]},next={x[8]}" + (f"|{chain_str}" if chain_str else ""),
                }
            )

    return actions


def apply_repair_plan(
    conn: sqlite3.Connection,
    actions: Sequence[Dict[str, Any]],
    *,
    batch_size: int = 50,
) -> Dict[str, int]:
    """Apply deterministic actions in 50-row batched commits."""
    existing_tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    has_r7_catalog = "r7_org_catalog" in existing_tables
    now = utc_now_iso()
    stats: Dict[str, int] = defaultdict(int)
    executable = [a for a in actions if a["action"] in ("SET_FISCAL_YEAR", "DEACTIVATE", "MERGE_SPLIT_CHILD", "MARK_CORRECTION")]

    planned_non_r7 = {
        int(a["report_uid"])
        for a in executable
        if a["action"] == "SET_FISCAL_YEAR" and str(a.get("new_fiscal_year") or "") != "R7"
    }

    for i in range(0, len(executable), batch_size):
        chunk = executable[i : i + batch_size]
        try:
            conn.execute("BEGIN")
            for a in chunk:
                uid = int(a["report_uid"])
                act = a["action"]
                if act == "SET_FISCAL_YEAR":
                    new_fy = str(a["new_fiscal_year"] or "").strip()
                    new_ftype = str(a.get("new_filing_type") or "").strip()
                    row = conn.execute(
                        "SELECT report_group_key, filing_type FROM base_reports WHERE report_uid = ?",
                        (uid,),
                    ).fetchone()
                    if not row:
                        continue
                    old_gkey, old_ftype = str(row[0] or ""), str(row[1] or "regular")
                    eff_ftype = new_ftype or old_ftype
                    new_gkey = _replace_group_key_fy(old_gkey, new_fy)
                    # Avoid UNIQUE constraint collision on report_group_key
                    collide = conn.execute(
                        "SELECT report_uid FROM base_reports WHERE report_group_key = ? AND report_uid != ?",
                        (new_gkey, uid),
                    ).fetchone()
                    if collide:
                        new_gkey = f"{new_gkey}#u{uid}"
                    conn.execute(
                        """
                        UPDATE base_reports
                           SET fiscal_year = ?, filing_type = ?, report_group_key = ?, updated_at = ?
                         WHERE report_uid = ?
                        """,
                        (new_fy, eff_ftype, new_gkey, now, uid),
                    )
                    if has_r7_catalog:
                        sib_rows = conn.execute(
                            """
                            SELECT report_uid, org_entity_id FROM base_reports
                             WHERE fiscal_year = 'R7' AND is_active = 1 AND report_uid != ?
                               AND (
                                   (org_entity_id = (SELECT org_entity_id FROM base_reports WHERE report_uid = ?) AND COALESCE(org_entity_id, '') != '')
                                   OR (pref_code = (SELECT pref_code FROM base_reports WHERE report_uid = ?) AND org_name_listed = (SELECT org_name_listed FROM base_reports WHERE report_uid = ?))
                               )
                             ORDER BY CASE WHEN org_entity_id = (SELECT org_entity_id FROM base_reports WHERE report_uid = ?) THEN 0 ELSE 1 END,
                                      report_uid DESC
                            """,
                            (uid, uid, uid, uid, uid),
                        ).fetchall()
                        sib_uid = next((int(sr[0]) for sr in sib_rows if int(sr[0]) not in planned_non_r7), None)
                        if sib_uid is not None:
                            conn.execute(
                                "UPDATE r7_org_catalog SET report_uid = ? WHERE report_uid = ?",
                                (sib_uid, uid),
                            )
                            stats["catalog_repointed"] += 1
                        else:
                            conn.execute(
                                "UPDATE r7_org_catalog SET report_uid = NULL, status = 'non_report' WHERE report_uid = ?",
                                (uid,),
                            )
                            stats["catalog_non_report"] += 1
                    stats[f"SET_FISCAL_YEAR:{new_fy}"] += 1

                elif act == "DEACTIVATE":
                    conn.execute(
                        "UPDATE base_reports SET is_active = 0, updated_at = ? WHERE report_uid = ?",
                        (now, uid),
                    )
                    if has_r7_catalog:
                        parent_s = str(a.get("parent_report_uid") or "").strip()
                        if parent_s.isdigit():
                            conn.execute(
                                "UPDATE r7_org_catalog SET report_uid = ? WHERE report_uid = ?",
                                (int(parent_s), uid),
                            )
                    stats["DEACTIVATE"] += 1

                elif act == "MARK_CORRECTION":
                    conn.execute(
                        "UPDATE base_reports SET filing_type = 'amendment', revision_no = MAX(revision_no, 1), updated_at = ? WHERE report_uid = ?",
                        (now, uid),
                    )
                    stats["MARK_CORRECTION"] += 1

                elif act == "MERGE_SPLIT_CHILD":
                    parent_uid = int(a["parent_report_uid"])
                    for tbl in _DETAIL_TABLES:
                        if tbl not in existing_tables:
                            continue
                        cur = conn.execute(
                            f"UPDATE {tbl} SET report_uid = ? WHERE report_uid = ?",
                            (parent_uid, uid),
                        )
                        if cur.rowcount:
                            stats["moved_detail_rows"] += int(cur.rowcount)
                    # Attach child PDF file record under parent report_uid when safe (distinct part_no)
                    if "pdf_files" in existing_tables:
                        p_max_part = int(
                            conn.execute(
                                "SELECT COALESCE(MAX(part_no), 1) FROM pdf_files WHERE report_uid = ?",
                                (parent_uid,),
                            ).fetchone()[0]
                        )
                        child_pfs = conn.execute(
                            "SELECT file_id FROM pdf_files WHERE report_uid = ? ORDER BY part_no, file_id",
                            (uid,),
                        ).fetchall()
                        for idx, (fid,) in enumerate(child_pfs, start=1):
                            conn.execute(
                                "UPDATE pdf_files SET report_uid = ?, part_no = ? WHERE file_id = ?",
                                (parent_uid, p_max_part + idx, fid),
                            )
                        new_total = p_max_part + len(child_pfs)
                        if child_pfs:
                            conn.execute(
                                "UPDATE pdf_files SET total_parts = ? WHERE report_uid = ?",
                                (new_total, parent_uid),
                            )
                    conn.execute(
                        "UPDATE base_reports SET is_active = 0, updated_at = ? WHERE report_uid = ?",
                        (now, uid),
                    )
                    if has_r7_catalog:
                        conn.execute(
                            "UPDATE r7_org_catalog SET report_uid = ? WHERE report_uid = ?",
                            (parent_uid, uid),
                        )
                    stats["MERGE_SPLIT_CHILD"] += 1
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return dict(stats)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit and fix duplicate/non-R7 reports in base.db.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Write audit CSV without modifying base.db")
    mode.add_argument("--apply", action="store_true", help="Apply deterministic repair actions to base.db")
    parser.add_argument("--base-db", type=str, default=str(get_default_base_db()))
    parser.add_argument("--confirmed-json", type=str, default="")
    parser.add_argument(
        "--out-csv",
        type=str,
        default=str(get_phase1_refresh_dir() / "duplicate_reports_audit.csv"),
    )
    args = parser.parse_args()

    confirmed = _load_confirmed_overrides(Path(args.confirmed_json)) if args.confirmed_json else {}
    uri = f"file:{Path(args.base_db).resolve()}?mode=ro" if args.dry_run else args.base_db
    conn = sqlite3.connect(uri, uri=args.dry_run, timeout=60.0)
    try:
        if not args.dry_run:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=60000")
        actions = build_repair_plan(conn, confirmed_overrides=confirmed)

        out_csv = Path(args.out_csv)
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "report_uid",
            "pref_code",
            "org_entity_id",
            "org_name",
            "action",
            "new_fiscal_year",
            "new_filing_type",
            "parent_report_uid",
            "reason",
            "file_name",
            "pdf_url",
            "detail_rows",
            "chain_info",
        ]
        with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(actions)

        summary: Dict[str, int] = defaultdict(int)
        for a in actions:
            key = f"{a['action']}:{a['new_fiscal_year']}" if a["action"] == "SET_FISCAL_YEAR" else a["action"]
            summary[key] += 1
        print(f"[AUDIT] Wrote {len(actions)} rows to {out_csv}")
        print(f"[AUDIT] Plan summary: {dict(summary)}")

        if args.apply:
            stats = apply_repair_plan(conn, actions, batch_size=50)
            print(f"[APPLY] Stats: {stats}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
