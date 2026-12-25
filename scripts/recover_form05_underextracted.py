# -*- coding: utf-8 -*-
"""Drop 174: Recover under-extracted form_05_grant_income reports (100% local, $0).

Targets reports in ``core_reports`` with:
    grant_income_total >= 10,000,000
    AND SUM(form_05_grant_income detail) < 0.5 * grant_income_total

Two strictly non-regressive phases:
  - Phase 4A (Zero OCR): sync clean unsynced ``batch.db.extracted_rows`` on
    ``detected_form_no IN (5, '5')`` into ``base.db.form_05_grant_income``.
  - Phase 4B (Local Multi-Device Re-OCR): run spawned OpenVINO workers
    (default ``npu:1,gpu:1,cpu:3``) using ``extract_page_raw(..., subdivide_tall_bands=True)``
    on all remaining ``< 90%`` reports' ``form_05`` pages plus untyped gap pages
    between ``form_02`` and the first ``form_06``/``form_07`` (max 5/report).

Hard safety invariants:
  - NEVER modifies ``form_02_summary`` or ``form_13_expense_summary``.
  - Uses WAL mode, ``timeout=30.0``, per-report ``SAVEPOINT``, and 50-report chunked commits.
  - Zero paid external API calls; zero Muse sheet writes.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import queue
import re
import sqlite3
import sys
import time
import traceback
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from pipeline.base_db.inserters import (  # noqa: E402
    _insert_detail_row,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_leaked_reiwa_year_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)
from pipeline.base_db.metadata import _classify_row_kind  # noqa: E402
from pipeline.cleansing.name import clean_name  # noqa: E402
from pipeline.core_etl import _is_ditto_token, _is_subtotal_leak_name, _strip_attached_ditto_noise  # noqa: E402
from pipeline.domain import PREF_CODE_TO_NAME  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso  # noqa: E402
from pipeline.paths import get_default_base_db, get_default_batch_db  # noqa: E402

configure_utf8_stdio()

_EXTRA_DITTO_RE = re.compile(r"^\s*(?:11|//|''|\"\"|〃|\"|“|”|″|′|‘|’)\s*$")
_SKIP_NAME_TOKENS = ("別紙明細書", "別紙のとおり", "別紙参照", "この頁の小計", "この頁の小言", "小計", "合計", "総計")


def _norm_key(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000　]+", "", unicodedata.normalize("NFKC", s or ""))


def _is_f5_ditto_like(val: Optional[str]) -> bool:
    if not val:
        return True
    s = str(val).strip()
    if not s:
        return True
    return _is_ditto_token(s) or bool(_EXTRA_DITTO_RE.fullmatch(unicodedata.normalize("NFKC", s)))


def _repair_amount(raw_text: str, amt: Optional[int], existing_date: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
    if amt is None or amt <= 0:
        return None, existing_date
    v = int(amt)
    v = repair_comma_extra_zero_amount_from_raw_text(raw_text, v) or v
    v2, rec_dt = repair_leaked_reiwa_year_amount_from_raw_text(raw_text, v)
    if v2 is not None and v2 > 0:
        v = v2
    if not existing_date and rec_dt:
        existing_date = rec_dt
    v = repair_vertical_rule_amount_from_raw_text(raw_text, v) or v
    return v if v > 0 else None, existing_date


def _parse_workers_spec(spec: str) -> List[Tuple[str, int]]:
    cpu_cnt = os.cpu_count() or 8
    parts = [p.strip() for p in (spec or "").split(",") if p.strip()]
    counts: List[Tuple[str, int]] = []
    total = 0
    for p in parts:
        if ":" in p:
            dev, cnt_s = p.split(":", 1)
            cnt = int(cnt_s)
        else:
            dev, cnt = p, 1
        dev = dev.strip().lower()
        if cnt > 0:
            counts.append((dev, cnt))
            total += cnt
    if not counts:
        return [("npu", max(2, cpu_cnt // 4)), ("cpu", 2)]
    thr_accel = max(2, cpu_cnt // max(1, total))
    thr_cpu = max(1, min(4, cpu_cnt // max(1, total)))
    out: List[Tuple[str, int]] = []
    for dev, cnt in counts:
        thr = thr_cpu if dev == "cpu" else thr_accel
        for _ in range(cnt):
            out.append((dev, thr))
    return out


def _normalize_f5_rows(
    raw_rows: Sequence[Dict[str, Any]],
    *,
    f02_grant: int,
    prev_name: str = "",
    prev_addr: str = "",
) -> Tuple[List[Dict[str, Any]], str, str]:
    cleaned: List[Dict[str, Any]] = []
    cur_name = prev_name
    cur_addr = prev_addr
    max_row_amt = int(f02_grant * 1.01) if f02_grant > 0 else 0

    for row in raw_rows:
        rk = _classify_row_kind(row, ("detail", "page_subtotal", "other_aggregate", "total"))
        if rk != "detail":
            continue
        raw_nm = str(row.get("payer_or_payee") or "").strip()
        raw_addr = str(row.get("address") or "").strip()
        raw_txt = str(row.get("raw_text") or "").strip()
        date_str = str(row.get("date_str") or "").strip() or None

        nm_norm = _norm_key(raw_nm)
        if any(tok in nm_norm for tok in _SKIP_NAME_TOKENS) or _is_subtotal_leak_name(raw_nm):
            continue
        if any(tok in _norm_key(raw_txt[:24]) for tok in ("この頁の小計", "この頁の小言", "別紙明細書")):
            continue

        amt: Optional[int] = None
        if row.get("amount") is not None:
            try:
                amt = int(row["amount"])
            except Exception:
                amt = None
        elif row.get("amount_candidates"):
            c0 = row["amount_candidates"][0]
            if isinstance(c0, (int, float)):
                amt = int(c0)
        amt, date_str = _repair_amount(raw_txt, amt, date_str)
        if amt is None or amt <= 0:
            continue
        if max_row_amt > 0 and amt > max_row_amt:
            continue

        addr_is_ditto = _is_f5_ditto_like(raw_addr)
        addr = cur_addr if addr_is_ditto else raw_addr
        addr_key = _norm_key(addr)
        prev_addr_key = _norm_key(cur_addr)

        nm_clean = _strip_attached_ditto_noise(raw_nm)
        # Treat short 1-2 char OCR noise ('り', 'H', 'J') as ditto when the office address exactly matches the previous row.
        same_addr_short_ditto = bool(
            cur_name
            and addr_key
            and prev_addr_key
            and addr_key == prev_addr_key
            and len(_norm_key(nm_clean)) <= 2
        )
        if _is_f5_ditto_like(nm_clean) or same_addr_short_ditto:
            nm = cur_name
        else:
            nm = nm_clean

        if nm:
            cur_name = nm
        if addr:
            cur_addr = addr

        cleaned.append(
            {
                "payer_or_payee": nm or None,
                "amount": amt,
                "date_str": date_str,
                "address": addr or None,
                "remarks": str(row.get("remarks") or "").strip() or None,
                "raw_text": raw_txt,
                "confidence": float(row.get("confidence") or 0.0),
                "row_kind": "detail",
            }
        )
    return cleaned, cur_name, cur_addr


def _find_targets(
    conn: sqlite3.Connection,
    uids_filter: Optional[Sequence[int]] = None,
    max_coverage: float = 0.5,
) -> List[Dict[str, Any]]:
    uid_sql = ""
    params: List[Any] = [float(max_coverage)]
    if uids_filter:
        ph = ",".join("?" for _ in uids_filter)
        uid_sql = f"AND cr.report_uid IN ({ph})"
        params.extend(int(u) for u in uids_filter)

    rows = conn.execute(
        f"""
        WITH f5 AS (
            SELECT report_uid,
                   COUNT(*) AS cnt,
                   COALESCE(SUM(CASE WHEN COALESCE(row_kind,'detail')='detail' THEN amount ELSE 0 END), 0) AS detail_sum
              FROM form_05_grant_income
             WHERE COALESCE(row_kind, 'detail') = 'detail'
             GROUP BY report_uid
        )
        SELECT cr.report_uid,
               br.org_name_listed,
               br.pref_code,
               CAST(COALESCE(cr.grant_income_total, 0) AS INTEGER) AS f02_grant,
               CAST(COALESCE(f5.detail_sum, 0) AS INTEGER) AS f5_sum,
               COALESCE(f5.cnt, 0) AS f5_cnt
          FROM core_reports cr
          JOIN base_reports br ON br.report_uid = cr.report_uid
          LEFT JOIN f5 ON f5.report_uid = cr.report_uid
         WHERE cr.grant_income_total >= 10000000
           AND COALESCE(f5.detail_sum, 0) < cr.grant_income_total * ?
           {uid_sql}
         ORDER BY (cr.grant_income_total - COALESCE(f5.detail_sum, 0)) DESC
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def _solve_page_total_spurious_ones(cleaned: List[Dict[str, Any]], page_total: int) -> bool:
    """Resolve 1- or 2-row spurious leading/internal '1' digits proven against printed page_total (<=0.5%)."""
    if page_total < 10_000 or not cleaned:
        return False
    cur_sum = sum(int(r["amount"]) for r in cleaned)
    if cur_sum <= int(page_total * 1.025):
        return False
    tol = max(100, int(page_total * 0.005))

    cands_by_idx: Dict[int, List[int]] = {}
    for i, r in enumerate(cleaned):
        amt = int(r["amount"])
        if amt < 100_000:
            continue
        raw_t = str(r.get("raw_text") or "")
        # Skip genuine comma-formatted numbers matching amt
        comma_vals = {int(re.sub(r"[^\d]", "", m)) for m in re.findall(r"\d{1,3}(?:,\s*\d{3})+", raw_t)}
        if amt in comma_vals:
            continue
        s = str(amt)
        seen_c: Set[int] = set()
        for pos, ch in enumerate(s):
            if ch == "1":
                sub_s = s[:pos] + s[pos + 1 :]
                if not sub_s or sub_s.startswith("0"):
                    continue
                v = int(sub_s)
                if 0 < v < amt and v not in seen_c:
                    seen_c.add(v)
        if seen_c:
            cands_by_idx[i] = sorted(seen_c)

    if not cands_by_idx:
        return False

    # Step A: single-row spurious '1' deletion
    best_1: Optional[Tuple[int, int, int]] = None  # (abs_err, idx, new_amt)
    for i, cands in cands_by_idx.items():
        old_a = int(cleaned[i]["amount"])
        for c in cands:
            err = abs((cur_sum - old_a + c) - page_total)
            if err <= tol and (best_1 is None or err < best_1[0]):
                best_1 = (err, i, c)
    if best_1 is not None:
        _, i, new_a = best_1
        cleaned[i]["amount"] = new_a
        return True

    # Step B: two-row spurious '1' deletion (only when <= 16 rows)
    if len(cleaned) <= 16:
        idxs = sorted(cands_by_idx.keys())
        best_2: Optional[Tuple[int, int, int, int, int]] = None
        for a_pos in range(len(idxs)):
            i = idxs[a_pos]
            old_i = int(cleaned[i]["amount"])
            for ci in cands_by_idx[i]:
                d_i = old_i - ci
                for b_pos in range(a_pos + 1, len(idxs)):
                    j = idxs[b_pos]
                    old_j = int(cleaned[j]["amount"])
                    for cj in cands_by_idx[j]:
                        err = abs((cur_sum - d_i - (old_j - cj)) - page_total)
                        if err <= tol and (best_2 is None or err < best_2[0]):
                            best_2 = (err, i, ci, j, cj)
        if best_2 is not None:
            _, i, ci, j, cj = best_2
            cleaned[i]["amount"] = ci
            cleaned[j]["amount"] = cj
            return True
    return False


def _ensure_page_job_id(conn: sqlite3.Connection, base_file_id: int, page_no: int, form_no: int, now_iso: str) -> int:
    row = conn.execute(
        "SELECT job_id FROM page_jobs WHERE file_id = ? AND page_no = ?",
        (base_file_id, page_no),
    ).fetchone()
    if row is not None:
        return int(row[0])
    cur = conn.execute(
        """
        INSERT INTO page_jobs(file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, error_message, updated_at)
        VALUES (?, ?, ?, 'standard', 'done', 0, 0, NULL, ?)
        """,
        (base_file_id, page_no, form_no, now_iso),
    )
    return int(cur.lastrowid)


def _load_existing_enrich_map(conn: sqlite3.Connection, uid: int) -> Dict[str, Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT grantor_name_raw, cleaned_name, name_entity_key, cleaned_address,
               address_entity_key, postal_code, prefecture, cleaned_occupation, entity_id
          FROM form_05_grant_income
         WHERE report_uid = ? AND row_kind = 'detail' AND COALESCE(entity_id, '') <> ''
        """,
        (uid,),
    ).fetchall()
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        gk = _norm_key(r["grantor_name_raw"])
        if gk and gk not in out:
            out[gk] = dict(r)
    return out


def _apply_enrich_hints(row_dict: Dict[str, Any], enrich_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(row_dict)
    nm = str(out.get("payer_or_payee") or "").strip()
    gk = _norm_key(nm)
    er = enrich_map.get(gk)
    if er is not None:
        out["cleaned_name"] = er["cleaned_name"]
        out["name_entity_key"] = er["name_entity_key"]
        out["cleaned_address"] = er["cleaned_address"]
        out["address_entity_key"] = er["address_entity_key"]
        out["postal_code"] = er["postal_code"]
        out["prefecture"] = er["prefecture"]
        out["cleaned_occupation"] = er["cleaned_occupation"]
        out["entity_id"] = er["entity_id"]
    elif nm:
        cl = clean_name(nm)
        out["cleaned_name"] = cl.cleaned_text or nm
        out["name_entity_key"] = cl.entity_key or nm
    return out


def run_phase_4a(
    base_conn: sqlite3.Connection,
    batch_conn: sqlite3.Connection,
    targets: List[Dict[str, Any]],
    *,
    dry_run: bool,
    now_iso: str,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    stats: Dict[str, Any] = {
        "checked": 0,
        "updated": 0,
        "rows_inserted": 0,
        "yen_before": 0,
        "yen_after": 0,
    }
    updated_items: List[Dict[str, Any]] = []
    pending = 0

    for t in targets:
        stats["checked"] += 1
        uid = int(t["report_uid"])
        f02 = int(t["f02_grant"])
        cur_sum = int(t["f5_sum"])
        cur_cnt = int(t["f5_cnt"])
        pref_code = str(t["pref_code"] or "00").zfill(2)
        hint_pref = PREF_CODE_TO_NAME.get(pref_code, "")

        pfs = base_conn.execute(
            "SELECT file_id, file_path FROM pdf_files WHERE report_uid = ? ORDER BY part_no, file_id",
            (uid,),
        ).fetchall()
        if not pfs:
            continue

        all_pages_rows: List[Tuple[int, int, List[Dict[str, Any]]]] = []
        last_name, last_addr = "", ""
        for pf in pfs:
            base_fid = int(pf["file_id"])
            fpath = str(pf["file_path"] or "")
            bf = batch_conn.execute("SELECT file_id FROM pdf_files WHERE file_path = ?", (fpath,)).fetchone()
            if bf is None:
                continue
            bfid = int(bf[0])
            pjobs = batch_conn.execute(
                """
                SELECT job_id, page_no FROM page_jobs
                 WHERE file_id = ? AND detected_form_no IN (5, '5')
                 ORDER BY page_no ASC
                """,
                (bfid,),
            ).fetchall()
            for pj in pjobs:
                pno = int(pj["page_no"])
                erows = [
                    dict(r)
                    for r in batch_conn.execute(
                        "SELECT * FROM extracted_rows WHERE job_id = ? ORDER BY row_id ASC",
                        (int(pj["job_id"]),),
                    ).fetchall()
                ]
                if not erows:
                    continue
                cleaned, last_name, last_addr = _normalize_f5_rows(
                    erows, f02_grant=f02, prev_name=last_name, prev_addr=last_addr
                )
                if cleaned:
                    all_pages_rows.append((base_fid, pno, cleaned))

        if not all_pages_rows:
            continue

        batch_sum = sum(r["amount"] for _, _, rows in all_pages_rows for r in rows)
        if not (batch_sum > cur_sum and batch_sum <= int(f02 * 1.02)):
            continue
        if cur_cnt > 0 and batch_sum < cur_sum + 1_000_000:
            continue

        enrich_map = _load_existing_enrich_map(base_conn, uid)
        new_cnt = sum(len(rows) for _, _, rows in all_pages_rows)
        if not dry_run:
            base_conn.execute("SAVEPOINT sp_4a")
            try:
                base_conn.execute(
                    "DELETE FROM form_05_grant_income WHERE report_uid = ? AND COALESCE(row_kind, 'detail') = 'detail'",
                    (uid,),
                )
                for base_fid, pno, rows in all_pages_rows:
                    job_id = _ensure_page_job_id(base_conn, base_fid, pno, 5, now_iso)
                    for r_idx, r in enumerate(rows):
                        enriched = _apply_enrich_hints(r, enrich_map)
                        _insert_detail_row(
                            base_conn,
                            5,
                            uid,
                            base_fid,
                            job_id,
                            pno,
                            r_idx,
                            enriched,
                            now_iso,
                            hint_prefecture=hint_pref,
                        )
                base_conn.execute("RELEASE SAVEPOINT sp_4a")
            except Exception:
                base_conn.execute("ROLLBACK TO SAVEPOINT sp_4a")
                base_conn.execute("RELEASE SAVEPOINT sp_4a")
                raise
            pending += 1
            if pending >= 50:
                base_conn.commit()
                pending = 0

        stats["updated"] += 1
        stats["rows_inserted"] += new_cnt
        stats["yen_before"] += cur_sum
        stats["yen_after"] += batch_sum
        updated_items.append(
            {
                "phase": "4A",
                "uid": uid,
                "org": t["org_name_listed"],
                "f02": f02,
                "old_sum": cur_sum,
                "new_sum": batch_sum,
                "rows": new_cnt,
            }
        )

    if pending > 0 and not dry_run:
        base_conn.commit()
    return stats, updated_items


def _ocr_worker_main(
    worker_id: int,
    device: str,
    threads: int,
    task_queue: "mp.Queue[Optional[Dict[str, Any]]]",
    result_queue: "mp.Queue[Dict[str, Any]]",
) -> None:
    try:
        from pipeline.extractor import NdlOcrEngine, PdfDocumentCache, extract_page_raw

        os.environ["OMP_NUM_THREADS"] = str(max(1, threads))
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["MKL_NUM_THREADS"] = "1"
        try:
            engine = NdlOcrEngine(device=device)
        except Exception as exc:
            print(f"[WORKER {worker_id}:{device}] init failed ({exc}), falling back to cpu", flush=True)
            device = "cpu"
            engine = NdlOcrEngine(device="cpu")
        cache = PdfDocumentCache()
        result_queue.put({"type": "ready", "worker_id": worker_id, "device": device})
    except Exception as exc:
        result_queue.put({"type": "fatal", "worker_id": worker_id, "device": device, "error": str(exc)})
        return

    try:
        while True:
            task = task_queue.get()
            if task is None:
                break
            t0 = time.time()
            try:
                res = extract_page_raw(
                    cache,
                    engine,
                    int(task["base_file_id"]),
                    str(task["file_path"]),
                    int(task["page_no"]),
                    dpi=300,
                    subdivide_tall_bands=True,
                    force_form_no=5 if not task["is_gap"] else None,
                )
                result_queue.put(
                    {
                        "type": "result",
                        "worker_id": worker_id,
                        "device": device,
                        "uid": task["uid"],
                        "base_file_id": task["base_file_id"],
                        "page_no": task["page_no"],
                        "is_gap": task["is_gap"],
                        "detected_form_no": res.detected_form_no,
                        "page_total": res.page_total,
                        "raw_rows": res.raw_rows,
                        "elapsed": time.time() - t0,
                    }
                )
            except Exception as exc:
                result_queue.put(
                    {
                        "type": "error",
                        "worker_id": worker_id,
                        "device": device,
                        "uid": task["uid"],
                        "base_file_id": task["base_file_id"],
                        "page_no": task["page_no"],
                        "error": f"{exc}\n{traceback.format_exc()[-400:]}",
                        "elapsed": time.time() - t0,
                    }
                )
    finally:
        try:
            cache.close_all()
        except Exception:
            pass
        result_queue.put({"type": "done", "worker_id": worker_id, "device": device})


def _collect_phase_4b_tasks(
    base_conn: sqlite3.Connection,
    batch_conn: sqlite3.Connection,
    targets: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    tasks: List[Dict[str, Any]] = []
    meta_by_uid: Dict[int, Dict[str, Any]] = {}

    for t in targets:
        uid = int(t["report_uid"])
        f02 = int(t["f02_grant"])
        cur_sum = int(
            base_conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM form_05_grant_income WHERE report_uid = ? AND COALESCE(row_kind,'detail')='detail'",
                (uid,),
            ).fetchone()[0]
        )
        if cur_sum >= f02 * 0.90:
            continue

        pfs = base_conn.execute(
            "SELECT file_id, file_path FROM pdf_files WHERE report_uid = ? ORDER BY part_no, file_id",
            (uid,),
        ).fetchall()
        f5_pages: Set[Tuple[int, str, int]] = set()
        gap_pages: List[Tuple[int, str, int]] = []

        # Base DB known form_05 pages
        for r in base_conn.execute(
            """
            SELECT DISTINCT pj.file_id, pf.file_path, pj.page_no
              FROM page_jobs pj JOIN pdf_files pf ON pf.file_id = pj.file_id
             WHERE pf.report_uid = ? AND pj.form_no = 5
            """,
            (uid,),
        ).fetchall():
            if r["file_path"] and os.path.exists(r["file_path"]):
                f5_pages.add((int(r["file_id"]), str(r["file_path"]), int(r["page_no"])))
        for r in base_conn.execute(
            """
            SELECT DISTINCT f.file_id, pf.file_path, f.page_no
              FROM form_05_grant_income f JOIN pdf_files pf ON pf.file_id = f.file_id
             WHERE f.report_uid = ? AND f.page_no IS NOT NULL
            """,
            (uid,),
        ).fetchall():
            if r["file_path"] and os.path.exists(r["file_path"]):
                f5_pages.add((int(r["file_id"]), str(r["file_path"]), int(r["page_no"])))

        # Batch DB form_05 pages + untyped gap pages between form_02 and first form_06/07
        for pf in pfs:
            base_fid = int(pf["file_id"])
            fpath = str(pf["file_path"] or "")
            if not fpath or not os.path.exists(fpath):
                continue
            bf = batch_conn.execute("SELECT file_id FROM pdf_files WHERE file_path = ?", (fpath,)).fetchone()
            if bf is None:
                continue
            bfid = int(bf[0])
            bpjs = batch_conn.execute(
                "SELECT page_no, detected_form_no FROM page_jobs WHERE file_id = ? ORDER BY page_no ASC",
                (bfid,),
            ).fetchall()
            f2_ps = [int(p["page_no"]) for p in bpjs if str(p["detected_form_no"] or "") == "2"]
            f67_ps = [int(p["page_no"]) for p in bpjs if str(p["detected_form_no"] or "") in ("6", "7")]
            f5_ps_b = [int(p["page_no"]) for p in bpjs if str(p["detected_form_no"] or "") == "5"]
            for pno in f5_ps_b:
                f5_pages.add((base_fid, fpath, pno))
            lo = min(f2_ps) if f2_ps else 1
            f67_after = [p for p in f67_ps if p > lo]
            hi = min(f67_after) if f67_after else (max(f5_ps_b) + 2 if f5_ps_b else 15)
            for p in bpjs:
                pno = int(p["page_no"])
                fn = str(p["detected_form_no"] or "")
                if lo < pno < hi and fn in ("", "0", "None"):
                    if (base_fid, fpath, pno) not in f5_pages and len(gap_pages) < 5:
                        gap_pages.append((base_fid, fpath, pno))

        all_uid_tasks: List[Dict[str, Any]] = []
        for base_fid, fpath, pno in sorted(f5_pages):
            all_uid_tasks.append(
                {"uid": uid, "base_file_id": base_fid, "file_path": fpath, "page_no": pno, "is_gap": False}
            )
        for base_fid, fpath, pno in sorted(gap_pages):
            all_uid_tasks.append(
                {"uid": uid, "base_file_id": base_fid, "file_path": fpath, "page_no": pno, "is_gap": True}
            )
        if all_uid_tasks:
            tasks.extend(all_uid_tasks)
            meta_by_uid[uid] = {
                "uid": uid,
                "org": t["org_name_listed"],
                "pref_code": str(t["pref_code"] or "00").zfill(2),
                "f02": f02,
                "old_sum": cur_sum,
            }
    return tasks, meta_by_uid


def _apply_report_phase_4b(
    base_conn: sqlite3.Connection,
    meta: Dict[str, Any],
    page_results: List[Dict[str, Any]],
    *,
    dry_run: bool,
    now_iso: str,
) -> Optional[Dict[str, Any]]:
    uid = int(meta["uid"])
    f02 = int(meta["f02"])
    hint_pref = PREF_CODE_TO_NAME.get(meta["pref_code"], "")

    # Sort chronologically by (file_id, page_no) so ditto names/addresses propagate across pages
    page_results_sorted = sorted(page_results, key=lambda x: (int(x["base_file_id"]), int(x["page_no"])))

    existing_rows = base_conn.execute(
        """
        SELECT file_id, page_no, amount
          FROM form_05_grant_income
         WHERE report_uid = ? AND COALESCE(row_kind, 'detail') = 'detail'
        """,
        (uid,),
    ).fetchall()
    old_by_page: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for er in existing_rows:
        key = (int(er["file_id"] or 0), int(er["page_no"] or 0))
        cnt, sm = old_by_page.get(key, (0, 0))
        old_by_page[key] = (cnt + 1, sm + int(er["amount"] or 0))

    cur_rep_sum = sum(sm for _, sm in old_by_page.values())
    orig_rep_sum = cur_rep_sum
    enrich_map = _load_existing_enrich_map(base_conn, uid)

    last_name, last_addr = "", ""
    accepted_pages: List[Tuple[int, int, List[Dict[str, Any]], int, int]] = []
    skipped_over_pt = 0
    skipped_over_cap = 0

    for pr in page_results_sorted:
        if pr.get("type") != "result":
            continue
        is_gap = bool(pr.get("is_gap"))
        det_fn = pr.get("detected_form_no")
        raw_rows = pr.get("raw_rows") or []
        if is_gap:
            txt_blob = " ".join(str(r.get("raw_text") or "") for r in raw_rows[:5])
            if det_fn != 5 and "交付金" not in txt_blob:
                continue

        cleaned, last_name, last_addr = _normalize_f5_rows(
            raw_rows, f02_grant=f02, prev_name=last_name, prev_addr=last_addr
        )
        if not cleaned:
            continue

        bfid = int(pr["base_file_id"])
        pno = int(pr["page_no"])
        old_cnt, old_sum = old_by_page.get((bfid, pno), (0, 0))
        new_cnt = len(cleaned)
        new_sum = sum(int(r["amount"]) for r in cleaned)
        page_total = pr.get("page_total")
        if page_total is not None and int(page_total) >= 10000:
            pt_int = int(page_total)
            if new_sum > int(pt_int * 1.025):
                if _solve_page_total_spurious_ones(cleaned, pt_int):
                    new_sum = sum(int(r["amount"]) for r in cleaned)
                else:
                    skipped_over_pt += 1
                    continue

        pt_exact_match = (
            page_total is not None
            and int(page_total) >= 10000
            and abs(new_sum - int(page_total)) <= max(100, int(int(page_total) * 0.025))
            and new_sum >= old_sum
        )
        strictly_better = (new_sum > old_sum) or (new_sum == old_sum and new_cnt > old_cnt) or pt_exact_match
        if not strictly_better:
            continue

        projected = cur_rep_sum - old_sum + new_sum
        if projected > int(f02 * 1.03):
            skipped_over_cap += 1
            continue

        accepted_pages.append((bfid, pno, cleaned, old_sum, new_sum))
        cur_rep_sum = projected

    if not accepted_pages:
        return None

    if not dry_run:
        base_conn.execute("SAVEPOINT sp_4b")
        try:
            for bfid, pno, cleaned, _old_s, _new_s in accepted_pages:
                base_conn.execute(
                    """
                    DELETE FROM form_05_grant_income
                     WHERE report_uid = ? AND file_id = ? AND page_no = ?
                       AND COALESCE(row_kind, 'detail') = 'detail'
                    """,
                    (uid, bfid, pno),
                )
                job_id = _ensure_page_job_id(base_conn, bfid, pno, 5, now_iso)
                base_conn.execute(
                    "UPDATE page_jobs SET form_no = 5, updated_at = ? WHERE job_id = ? AND COALESCE(form_no, 0) IN (0, 5)",
                    (now_iso, job_id),
                )
                for r_idx, r in enumerate(cleaned):
                    enriched = _apply_enrich_hints(r, enrich_map)
                    _insert_detail_row(
                        base_conn,
                        5,
                        uid,
                        bfid,
                        job_id,
                        pno,
                        r_idx,
                        enriched,
                        now_iso,
                        hint_prefecture=hint_pref,
                    )
            base_conn.execute("RELEASE SAVEPOINT sp_4b")
        except Exception:
            base_conn.execute("ROLLBACK TO SAVEPOINT sp_4b")
            base_conn.execute("RELEASE SAVEPOINT sp_4b")
            raise

    return {
        "phase": "4B",
        "uid": uid,
        "org": meta["org"],
        "f02": f02,
        "old_sum": orig_rep_sum,
        "new_sum": cur_rep_sum,
        "pages_accepted": len(accepted_pages),
        "rows": sum(len(x[2]) for x in accepted_pages),
        "skipped_over_pt": skipped_over_pt,
        "skipped_over_cap": skipped_over_cap,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-db", default=str(get_default_base_db()))
    ap.add_argument("--batch-db", default=str(get_default_batch_db()))
    ap.add_argument("--workers", default="npu:1,gpu:1,cpu:3")
    ap.add_argument("--uids", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--phase-a-only", action="store_true")
    ap.add_argument("--phase-b-only", action="store_true")
    ap.add_argument("--max-coverage", type=float, default=0.50)
    args = ap.parse_args()

    t_start = time.time()
    now_iso = utc_now_iso()
    uids_filter = [int(x.strip()) for x in args.uids.split(",") if x.strip()] if args.uids else None

    base_conn = sqlite3.connect(args.base_db, timeout=30.0)
    base_conn.row_factory = sqlite3.Row
    base_conn.execute("PRAGMA journal_mode=WAL")
    base_conn.execute("PRAGMA busy_timeout=30000")
    batch_conn = sqlite3.connect(f"file:{args.batch_db}?mode=ro", uri=True, timeout=30.0)
    batch_conn.row_factory = sqlite3.Row

    all_updated: List[Dict[str, Any]] = []
    try:
        targets = _find_targets(base_conn, uids_filter=uids_filter, max_coverage=args.max_coverage)
        print(
            f"[INIT] Targets: {len(targets)} reports, missing={sum(int(t['f02_grant'])-int(t['f5_sum']) for t in targets):,}, dry_run={args.dry_run}",
            flush=True,
        )

        # Phase 4A: Zero-OCR Batch Sync
        if not args.phase_b_only:
            stats_4a, upd_4a = run_phase_4a(base_conn, batch_conn, targets, dry_run=args.dry_run, now_iso=now_iso)
            all_updated.extend(upd_4a)
            print(
                f"[4A DONE] checked={stats_4a['checked']} updated={stats_4a['updated']} rows={stats_4a['rows_inserted']} "
                f"yen_before={stats_4a['yen_before']:,} yen_after={stats_4a['yen_after']:,} "
                f"recovered={stats_4a['yen_after'] - stats_4a['yen_before']:,}",
                flush=True,
            )

        # Phase 4B: Multi-Device Local Re-OCR
        if not args.phase_a_only:
            tasks, meta_by_uid = _collect_phase_4b_tasks(base_conn, batch_conn, targets)
            gap_cnt = sum(1 for tk in tasks if tk["is_gap"])
            print(
                f"[4B INIT] reports={len(meta_by_uid)} total_pages={len(tasks)} (gap_pages={gap_cnt}) workers={args.workers}",
                flush=True,
            )
            if tasks:
                ctx = mp.get_context("spawn")
                worker_specs = _parse_workers_spec(args.workers)
                task_q: "mp.Queue[Optional[Dict[str, Any]]]" = ctx.Queue()
                result_q: "mp.Queue[Dict[str, Any]]" = ctx.Queue()
                for tk in tasks:
                    task_q.put(tk)
                for _ in worker_specs:
                    task_q.put(None)

                procs: List[mp.Process] = []
                for wid, (dev, thr) in enumerate(worker_specs):
                    p = ctx.Process(target=_ocr_worker_main, args=(wid, dev, thr, task_q, result_q), daemon=True)
                    p.start()
                    procs.append(p)

                # Group tasks by uid so each report commits as soon as all its pages arrive
                expected_by_uid: Dict[int, int] = {}
                for tk in tasks:
                    expected_by_uid[tk["uid"]] = expected_by_uid.get(tk["uid"], 0) + 1
                results_by_uid: Dict[int, List[Dict[str, Any]]] = {}

                done_workers = 0
                completed_pages = 0
                errors_cnt = 0
                pending_commits = 0
                reports_4b_updated = 0
                yen_4b_recovered = 0
                t_4b = time.time()

                while done_workers < len(procs):
                    try:
                        msg = result_q.get(timeout=5.0)
                    except queue.Empty:
                        if not any(p.is_alive() for p in procs):
                            break
                        continue
                    mtype = msg.get("type")
                    if mtype == "ready":
                        print(f"  [WORKER {msg['worker_id']}:{msg['device']}] READY", flush=True)
                    elif mtype == "fatal":
                        print(f"  [WORKER {msg['worker_id']}:{msg['device']}] FATAL: {msg.get('error')}", flush=True)
                        done_workers += 1
                    elif mtype == "done":
                        done_workers += 1
                    elif mtype in ("result", "error"):
                        completed_pages += 1
                        if mtype == "error":
                            errors_cnt += 1
                            print(
                                f"  [ERR] uid={msg['uid']} p={msg['page_no']} ({msg.get('device')}): {str(msg.get('error',''))[:160]}",
                                flush=True,
                            )
                        uid = int(msg["uid"])
                        results_by_uid.setdefault(uid, []).append(msg)
                        if len(results_by_uid[uid]) == expected_by_uid[uid]:
                            upd = _apply_report_phase_4b(
                                base_conn,
                                meta_by_uid[uid],
                                results_by_uid.pop(uid),
                                dry_run=args.dry_run,
                                now_iso=now_iso,
                            )
                            if upd is not None:
                                all_updated.append(upd)
                                reports_4b_updated += 1
                                yen_4b_recovered += int(upd["new_sum"]) - int(upd["old_sum"])
                                pending_commits += 1
                                if pending_commits >= 50 and not args.dry_run:
                                    base_conn.commit()
                                    pending_commits = 0
                        if completed_pages % 25 == 0 or completed_pages == len(tasks):
                            el = time.time() - t_4b
                            rate = completed_pages / max(0.01, el)
                            print(
                                f"  [4B] {completed_pages}/{len(tasks)} pages ({el:.1f}s, {rate:.2f} p/s) "
                                f"upd_rep={reports_4b_updated} rec={yen_4b_recovered:,} err={errors_cnt}",
                                flush=True,
                            )

                # Flush any remaining partial UIDs
                for uid, p_list in list(results_by_uid.items()):
                    upd = _apply_report_phase_4b(
                        base_conn, meta_by_uid[uid], p_list, dry_run=args.dry_run, now_iso=now_iso
                    )
                    if upd is not None:
                        all_updated.append(upd)
                        reports_4b_updated += 1
                        yen_4b_recovered += int(upd["new_sum"]) - int(upd["old_sum"])
                        pending_commits += 1

                if pending_commits > 0 and not args.dry_run:
                    base_conn.commit()
                for p in procs:
                    p.join(timeout=5.0)
                print(
                    f"[4B DONE] pages={completed_pages}/{len(tasks)} updated={reports_4b_updated} "
                    f"recovered={yen_4b_recovered:,} errors={errors_cnt} elapsed={time.time()-t_4b:.1f}s",
                    flush=True,
                )

        # Pre-Stage-4 Audit
        all_updated.sort(key=lambda x: -(int(x["new_sum"]) - int(x["old_sum"])))
        total_rec = sum(int(x["new_sum"]) - int(x["old_sum"]) for x in all_updated)
        inflated = [x for x in all_updated if int(x["new_sum"]) > int(x["f02"] * 1.035)]
        print(f"\n=== AUDIT (elapsed={time.time()-t_start:.1f}s): updated={len(all_updated)} reports, total_recovered={total_rec:,}, inflated(>103.5%)={len(inflated)} ===")
        for idx, x in enumerate(all_updated[:25], 1):
            pct = (x["new_sum"] / x["f02"] * 100.0) if x["f02"] else 0.0
            print(
                f"  {idx:2d}. [{x['phase']}] uid={x['uid']:5d} {str(x['org'])[:22]:22s} "
                f"f02={x['f02']/1e6:6.1f}M old={x['old_sum']/1e6:5.1f}M -> new={x['new_sum']/1e6:6.1f}M "
                f"({pct:5.1f}%) rows={x['rows']}"
            )
        if inflated:
            print(f"[WARN] Inflated reports (>103.5%): {inflated[:10]}")
            return 2
        return 0
    finally:
        batch_conn.close()
        base_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
