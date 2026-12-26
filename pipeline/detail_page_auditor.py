# -*- coding: utf-8 -*-
"""Detail-page subtotal anchor auditor (Priority 5 / Drop 180).

Finds pages in detail tables (`form_05`, `form_07`, `form_14`, `form_15`, `form_16`)
where `SUM(detail + other_aggregate)` disagrees with the page's printed `page_subtotal`
row (`subtotal_rows == 1`), enabling targeted local/VLM recovery without full re-OCR.
"""

from __future__ import annotations

import csv
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .io_utils import safe_replace

DETAIL_FORM_TABLES: Tuple[Tuple[int, str, str], ...] = (
    (5, "form_05_grant_income", "その5 交付金収入"),
    (7, "form_07_donations", "その7 寄附"),
    (14, "form_14_ordinary_expenses", "その14 経常経費"),
    (15, "form_15_political_expenses", "その15 政治活動費"),
    (16, "form_16_grants_detail", "その16 交付金支出"),
)

CSV_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("form_no", "様式番号"),
    ("table_name", "対象テーブル名"),
    ("report_uid", "論理報告書ID"),
    ("file_id", "PDFファイルID"),
    ("page_no", "ページ番号"),
    ("org_name", "政治団体名"),
    ("org_category", "団体属性カテゴリ"),
    ("detail_rows", "明細行数"),
    ("detail_sum", "明細合計額"),
    ("other_agg_sum", "その他合計額"),
    ("subtotal_amount", "頁小計額"),
    ("diff_yen", "差額_明細計マイナス頁小計"),
    ("abs_diff_yen", "絶対差額"),
    ("issue_type", "乖離種別"),
    ("file_path", "ローカルPDFパス"),
)


def _load_org_meta(public_conn: Optional[sqlite3.Connection]) -> Dict[int, Tuple[str, str]]:
    if public_conn is None:
        return {}
    meta: Dict[int, Tuple[str, str]] = {}
    for uid, name, cat in public_conn.execute(
        "SELECT r.report_uid, e.canonical_name, o.org_category "
        "FROM reports r "
        "LEFT JOIN entities e ON e.unique_entity_id = r.org_unique_entity_id "
        "LEFT JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id"
    ).fetchall():
        meta[int(uid)] = (str(name or ""), str(cat or ""))
    return meta


def audit_detail_page_subtotals(
    base_conn: sqlite3.Connection,
    *,
    public_conn: Optional[sqlite3.Connection] = None,
    form_nos: Optional[Sequence[int]] = None,
    min_diff: int = 1,
) -> Dict[str, Any]:
    """Audit `SUM(detail) == page_subtotal` on single-subtotal pages (`other_aggregate` excluded)."""
    wanted = {int(f) for f in form_nos} if form_nos else {f for f, _, _ in DETAIL_FORM_TABLES}
    org_meta = _load_org_meta(public_conn)
    per_form: List[Dict[str, Any]] = []
    mismatches: List[Dict[str, Any]] = []

    for fno, tbl, label in DETAIL_FORM_TABLES:
        if fno not in wanted:
            continue
        rows = base_conn.execute(
            f"""
            SELECT
                t.report_uid,
                t.file_id,
                t.page_no,
                SUM(CASE WHEN t.row_kind = 'detail' THEN 1 ELSE 0 END) AS detail_rows,
                SUM(CASE WHEN t.row_kind = 'detail' THEN COALESCE(t.amount, 0) ELSE 0 END) AS detail_sum,
                SUM(CASE WHEN t.row_kind = 'other_aggregate' THEN COALESCE(t.amount, 0) ELSE 0 END) AS other_agg_sum,
                SUM(CASE WHEN t.row_kind = 'page_subtotal' THEN 1 ELSE 0 END) AS subtotal_rows,
                MAX(CASE WHEN t.row_kind = 'page_subtotal' THEN t.amount ELSE NULL END) AS subtotal_amount,
                pf.file_path
            FROM {tbl} t
            LEFT JOIN pdf_files pf ON pf.file_id = t.file_id
            GROUP BY t.report_uid, t.file_id, t.page_no
            HAVING subtotal_rows = 1 AND subtotal_amount IS NOT NULL
            """
        ).fetchall()

        total_pages = len(rows)
        exact = 0
        under = 0
        over = 0
        form_abs_diff = 0
        for uid, fid, pno, d_rows, d_sum, o_sum, _s_rows, s_amt, fpath in rows:
            d_sum_i = int(d_sum or 0)
            o_sum_i = int(o_sum or 0)
            s_amt_i = int(s_amt)
            diff = d_sum_i - s_amt_i
            abs_diff = abs(diff)
            if abs_diff == 0:
                exact += 1
                continue
            if abs_diff < int(min_diff):
                continue
            if diff < 0:
                under += 1
                issue = "under_extracted"
            else:
                over += 1
                issue = "over_extracted"
            form_abs_diff += abs_diff
            org_name, org_cat = org_meta.get(int(uid), ("", ""))
            mismatches.append(
                {
                    "form_no": fno,
                    "table_name": tbl,
                    "report_uid": int(uid),
                    "file_id": int(fid),
                    "page_no": int(pno),
                    "org_name": org_name,
                    "org_category": org_cat,
                    "detail_rows": int(d_rows or 0),
                    "detail_sum": d_sum_i,
                    "other_agg_sum": o_sum_i,
                    "subtotal_amount": s_amt_i,
                    "diff_yen": diff,
                    "abs_diff_yen": abs_diff,
                    "issue_type": issue,
                    "file_path": str(fpath or ""),
                }
            )

        per_form.append(
            {
                "form_no": fno,
                "label": label,
                "table_name": tbl,
                "anchored_pages": total_pages,
                "exact_pages": exact,
                "exact_rate": round(exact / total_pages, 4) if total_pages else 0.0,
                "under_extracted_pages": under,
                "over_extracted_pages": over,
                "total_abs_diff_yen": form_abs_diff,
            }
        )

    mismatches.sort(key=lambda r: (-int(r["abs_diff_yen"]), int(r["report_uid"]), int(r["page_no"])))
    total_anchored = sum(f["anchored_pages"] for f in per_form)
    total_exact = sum(f["exact_pages"] for f in per_form)
    return {
        "total_anchored_pages": total_anchored,
        "total_exact_pages": total_exact,
        "total_exact_rate": round(total_exact / total_anchored, 4) if total_anchored else 0.0,
        "total_mismatch_pages": len(mismatches),
        "total_abs_diff_yen": sum(int(m["abs_diff_yen"]) for m in mismatches),
        "per_form": per_form,
        "mismatches": mismatches,
    }


def export_mismatches_csv(mismatches: Sequence[Dict[str, Any]], output_path: Path) -> Path:
    """Write 2-row-header UTF-8-BOM CSV atomically (`AGENTS.md` §5)."""
    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in CSV_COLUMNS])
        w.writerow([c[1] for c in CSV_COLUMNS])
        for row in mismatches:
            w.writerow([row.get(c[0], "") for c in CSV_COLUMNS])
    safe_replace(tmp, dst)
    return dst
