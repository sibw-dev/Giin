# -*- coding: utf-8 -*-
"""Phase 2 (L0) multi-device local ndlocr-lite re-OCR for missing expense detail pages (Drop 104).

Uses a single-writer architecture with spawned OpenVINO workers (default: npu:1 gpu:1 cpu:4 = 6 workers)
to avoid SQLite write lock contention. Zero external/paid API usage.

Buckets:
  A: base.db page_jobs with form_no IN (1015, 1016) -> form_1015_no_receipt / form_1016_transfer_purpose
  B: batch.db page_jobs with detected_form_no IN (14, 15) AND is_skipped = 1 -> form_14 / form_15
  C: base.db page_jobs with form_no IN (14, 15, 16) and 0 rows in target table -> form_14 / form_15 / form_16
  D: base.db page_jobs with form_no IS NULL/0 on reports with missing form_14 (diet_rel=1) or form_15 -> header classify + OCR

Also supports ``--enrich-missing`` for Phase 3 L1 differential enrichment (ABR Port 8013 + NTA 5.86M index)
strictly on unenriched form_14/15/16 rows.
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

import numpy as np  # noqa: E402
import pdfplumber  # noqa: E402

from pipeline.base_db.inserters import _insert_detail_row  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso  # noqa: E402
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_batch_db,
    get_private_data_dir,
)
from pipeline.domain import PREF_CODE_TO_NAME, PREF_NAME_TO_CODE  # noqa: E402

configure_utf8_stdio()

TARGET_FORM_NOS = (14, 15, 16, 1015, 1016)
FORM_TO_TABLE: Dict[int, str] = {
    14: "form_14_ordinary_expenses",
    15: "form_15_political_expenses",
    16: "form_16_grants_detail",
    1015: "form_1015_no_receipt",
    1016: "form_1016_transfer_purpose",
}

_BLANK_MARKERS = ("該当なし", "該当事項なし", "該当ありません", "該当事項はありません", "支出なし", "収入・支出ともなし")
_STYLE15_MARKERS = ("領収書等を徴し難かった支出", "第15号様式", "第１５号様式")
_STYLE16_MARKERS = ("振込明細書に係る支出目的書", "第16号様式", "第１６号様式")


def _build_worker_devices(npu: int, gpu: int, cpu: int) -> List[Tuple[str, int]]:
    cpu_cnt = os.cpu_count() or 8
    total = max(1, npu + gpu + cpu)
    thr_accel = max(2, cpu_cnt // total)
    thr_cpu = max(1, min(4, cpu_cnt // total))
    out: List[Tuple[str, int]] = []
    for _ in range(max(0, npu)):
        out.append(("npu", thr_accel))
    for _ in range(max(0, gpu)):
        out.append(("gpu", thr_accel))
    for _ in range(max(0, cpu)):
        out.append(("cpu", thr_cpu))
    return out or [("cpu", thr_cpu)]


def _is_low_ink_page(img_bgr: np.ndarray, margin: int = 40, min_ratio: float = 0.0018) -> bool:
    """Fast check for blank/near-blank scanned pages before running OCR."""
    if img_bgr is None or img_bgr.size == 0:
        return True
    h, w = img_bgr.shape[:2]
    m_y = min(margin, h // 8)
    m_x = min(margin, w // 8)
    crop = img_bgr[m_y : h - m_y, m_x : w - m_x]
    if crop.size == 0:
        return True
    gray = crop[:, :, 0] // 3 + crop[:, :, 1] // 3 + crop[:, :, 2] // 3
    dark = int(np.count_nonzero(gray < 185))
    return (dark / float(gray.size)) < min_ratio


def _is_explicit_blank_text(text: str) -> bool:
    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", text or ""))
    if not comp:
        return False
    if any(m in comp for m in _BLANK_MARKERS):
        # Make sure no real yen amount (>= 1000) is present
        nums = [int(n.replace(",", "")) for n in re.findall(r"\d{1,3}(?:,\d{3})+|\d{4,}", comp)]
        if not any(v >= 1000 for v in nums):
            return True
    return False


def _detect_target_form_from_header(page_no: int, header_text: str) -> Optional[int]:
    from pipeline.forms import detect_form_number

    comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", header_text or ""))
    if any(m in comp for m in _STYLE15_MARKERS):
        return 1015
    if any(m in comp for m in _STYLE16_MARKERS):
        return 1016
    fno, _ = detect_form_number(page_no, None, header_text or "", ocr_engine=None)
    if fno in TARGET_FORM_NOS:
        return int(fno)
    if "経常経費" in comp and ("光熱水費" in comp or "備品" in comp or "事務所費" in comp or "内訳" in comp):
        return 14
    if "政治活動費" in comp and ("組織活動費" in comp or "選挙関係費" in comp or "機関紙誌" in comp or "調査研究費" in comp or "寄附・交付金" in comp or "内訳" in comp):
        return 15
    if "交付金支出" in comp:
        return 16
    return None


def _finalize_parsed_rows(form_no: int, parsed_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    for r in parsed_rows:
        rd = dict(r)
        if rd.get("amount") is None:
            cands = rd.get("amount_candidates") or []
            if cands:
                try:
                    rd["amount"] = int(cands[0])
                except Exception:
                    pass
        if form_no == 1016:
            if not (rd.get("item_name") or rd.get("raw_text") or "").strip():
                continue
        else:
            has_any = bool(
                (rd.get("item_name") or "").strip()
                or (rd.get("payer_or_payee") or "").strip()
                or rd.get("amount") is not None
                or (rd.get("date_str") or "").strip()
            )
            if not has_any:
                continue
        # Ensure JSON/pickle safe values
        rd.pop("amount_candidates", None)
        cleaned.append(rd)
    return cleaned


def _process_single_page(
    task: Tuple[str, int, int, int, str, int, int, str],
    engine: Any,
    dpi: int,
) -> Tuple[str, int, int, int, int, int, Optional[str], List[Dict[str, Any]], str, Optional[str]]:
    """Process one page task on a worker. Returns tuple for parent single-writer DB commit."""
    from pipeline.extractor import (
        _build_2d_text_grid_from_plumber_page,
        _call_cell_ocr,
        _has_interior_dark_ink,
        _looks_like_usable_text,
        build_deim_row_grid,
        detect_table_cells,
        render_page_bgr,
    )
    from pipeline.forms import (
        classify_detail_page_category,
        extract_detail_header_text,
        parse_form_detail_grid,
        parse_style16_purpose,
    )

    bucket, job_id, report_uid, file_id, file_path, page_no, req_form_no, _hint_pref = task
    if not file_path or not os.path.exists(file_path):
        return (bucket, job_id, report_uid, file_id, page_no, req_form_no, None, [], "missing_pdf", file_path)

    eff_form_no = int(req_form_no) if req_form_no in TARGET_FORM_NOS else 0
    page_text = ""
    tables: List[List[List[Optional[str]]]] = []
    grid_text: List[List[Tuple[str, float]]] = []

    try:
        with pdfplumber.open(file_path) as pdoc:
            if 1 <= page_no <= len(pdoc.pages):
                p_page = pdoc.pages[page_no - 1]
                page_text = p_page.extract_text() or ""
                if _looks_like_usable_text(page_text):
                    tables = p_page.extract_tables() or []
                    grid_text = _build_2d_text_grid_from_plumber_page(p_page) or []
                    if not grid_text and tables:
                        for tbl in tables:
                            grid_text.extend([[((c or ""), 1.0) for c in r] for r in tbl])
                    elif not grid_text:
                        lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
                        grid_text = [[(ln, 1.0) for ln in re.split(r"\s{2,}", line)] for line in lines]

        # Fast path: bone-digital PDF with usable text layer
        if _looks_like_usable_text(page_text):
            if eff_form_no == 0:
                det = _detect_target_form_from_header(page_no, page_text[:600])
                if det is None:
                    return (bucket, job_id, report_uid, file_id, page_no, 0, None, [], "skipped_other_form", None)
                eff_form_no = det
            if _is_explicit_blank_text(page_text):
                return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, None, [], "skipped_blank", None)
            rows, _ = parse_form_detail_grid(eff_form_no, grid_text)
            if not rows and eff_form_no == 1016:
                rows, _ = parse_style16_purpose(grid_text, fallback_text=page_text)
            final_rows = _finalize_parsed_rows(eff_form_no, rows)
            header_txt = extract_detail_header_text(grid_text) or page_text[:400]
            page_cat = classify_detail_page_category(eff_form_no, header_txt) if eff_form_no in (14, 15) else None
            if not final_rows:
                return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, page_cat, [], "empty_text_layer", None)
            return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, page_cat, final_rows, "ok_text", None)

        # Scanned PDF path: render image and run local ndlocr-lite
        img_bgr = render_page_bgr(file_path, page_no, dpi=dpi)
        if img_bgr is None or img_bgr.size == 0:
            return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, None, [], "render_failed", None)

        if bucket in ("C", "D") and _is_low_ink_page(img_bgr):
            return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, None, [], "skipped_blank", None)

        header_txt = ""
        if eff_form_no == 0:
            # Bucket D: classify header band (top 26%) first before full-page table OCR
            h_img = img_bgr.shape[0]
            top_crop = img_bgr[: max(120, int(h_img * 0.26)), :]
            hdr_grid, _ = build_deim_row_grid(top_crop, engine)
            header_txt = " ".join(c[0] for r in hdr_grid for c in r if c[0]).strip()
            det = _detect_target_form_from_header(page_no, header_txt)
            if det is None:
                return (bucket, job_id, report_uid, file_id, page_no, 0, None, [], "skipped_other_form", None)
            eff_form_no = det
            if _is_explicit_blank_text(header_txt):
                return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, None, [], "skipped_blank", None)

        # Pass A: OpenCV table cell OCR with blank-cell interior ink skip
        final_rows: List[Dict[str, Any]] = []
        page_cat: Optional[str] = None
        cells_grid = detect_table_cells(img_bgr)
        if cells_grid and eff_form_no != 1016:
            cell_fn = getattr(engine, "recognize_cell", engine.recognize_region)
            ocr_grid_a: List[List[Tuple[str, float]]] = []
            for rboxes in cells_grid:
                row_cells: List[Tuple[str, float]] = []
                for (x1, y1, x2, y2) in rboxes:
                    crop = img_bgr[y1:y2, x1:x2]
                    if not _has_interior_dark_ink(crop):
                        row_cells.append(("", 1.0))
                        continue
                    ch, cw = crop.shape[:2]
                    if ch > 14 and cw > 14:
                        crop = crop[3 : ch - 3, 3 : cw - 3]
                    row_cells.append(_call_cell_ocr(cell_fn, crop, "free"))
                if any(c[0] for c in row_cells):
                    ocr_grid_a.append(row_cells)
            if ocr_grid_a:
                rows_a, _ = parse_form_detail_grid(eff_form_no, ocr_grid_a)
                final_rows = _finalize_parsed_rows(eff_form_no, rows_a)
                h_txt_a = extract_detail_header_text(ocr_grid_a)
                if h_txt_a:
                    header_txt = (header_txt + " " + h_txt_a).strip()

        # Pass B fallback: full-page DEIM text-line row grid (also primary for 1016)
        if not final_rows:
            grid_b, _ = build_deim_row_grid(img_bgr, engine)
            if grid_b:
                all_b_txt = " ".join(c[0] for r in grid_b for c in r if c[0]).strip()
                if bucket in ("C", "D") and _is_explicit_blank_text(all_b_txt):
                    return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, None, [], "skipped_blank", None)
                rows_b, _ = parse_form_detail_grid(eff_form_no, grid_b)
                if not rows_b and eff_form_no == 1016:
                    fallback_lines = "\n".join(" ".join(c[0] for c in r if c[0]) for r in grid_b)
                    rows_b, _ = parse_style16_purpose(grid_b, fallback_text=fallback_lines)
                final_rows = _finalize_parsed_rows(eff_form_no, rows_b)
                h_txt_b = extract_detail_header_text(grid_b)
                if h_txt_b:
                    header_txt = (header_txt + " " + h_txt_b).strip()

        if eff_form_no in (14, 15):
            page_cat = classify_detail_page_category(eff_form_no, header_txt)

        if not final_rows:
            return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, page_cat, [], "empty_ocr", None)
        return (bucket, job_id, report_uid, file_id, page_no, eff_form_no, page_cat, final_rows, "ok_ocr", None)

    except Exception as exc:
        return (
            bucket,
            job_id,
            report_uid,
            file_id,
            page_no,
            eff_form_no,
            None,
            [],
            "error",
            f"{type(exc).__name__}: {exc}",
        )


def _worker_main(
    worker_idx: int,
    device: str,
    intra_threads: int,
    ov_cache_dir: Optional[str],
    dpi: int,
    task_q: Any,
    result_q: Any,
) -> None:
    configure_utf8_stdio()
    if device == "cpu":
        os.environ["OMP_NUM_THREADS"] = str(intra_threads or 1)
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
    from pipeline.extractor import NdlOcrEngine

    try:
        engine = NdlOcrEngine(
            device=device,
            ov_cache_dir=ov_cache_dir,
            intra_threads=intra_threads,
        )
        print(f"[W{worker_idx}] ready device={device} threads={intra_threads}", flush=True)
    except Exception as exc:
        tb = traceback.format_exc()
        result_q.put(("__WORKER_INIT_ERROR__", worker_idx, device, f"{type(exc).__name__}: {exc}\n{tb}"))
        return

    done_cnt = 0
    try:
        while True:
            try:
                item = task_q.get(timeout=5.0)
            except queue.Empty:
                continue
            if item is None:
                break
            res = _process_single_page(item, engine, dpi)
            result_q.put(("__RESULT__", worker_idx, device, res))
            done_cnt += 1
    finally:
        result_q.put(("__WORKER_DONE__", worker_idx, device, done_cnt))


def collect_target_tasks(
    base_db_path: str,
    batch_db_path: str,
    buckets: Set[str],
) -> Tuple[List[Tuple[str, int, int, int, str, int, int, str]], Dict[str, int]]:
    """Collect deduplicated page tasks across requested buckets (A/B/C/D)."""
    seen: Set[Tuple[int, int]] = set()
    tasks: List[Tuple[str, int, int, int, str, int, int, str]] = []
    counts: Dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0}

    c = sqlite3.connect(f"file:{os.path.abspath(base_db_path)}?mode=ro", uri=True, timeout=30.0)
    c.row_factory = sqlite3.Row
    try:
        def _push(bucket: str, job_id: int, report_uid: int, file_id: int, file_path: str, page_no: int, form_no: int, pref_code: str) -> None:
            key = (file_id, page_no)
            if key in seen:
                return
            seen.add(key)
            hint_pref = PREF_CODE_TO_NAME.get(str(pref_code or ""), "")
            tasks.append((bucket, job_id, report_uid, file_id, file_path, page_no, form_no, hint_pref))
            counts[bucket] += 1

        # Bucket A: form_no IN (1015, 1016) with 0 rows
        if "A" in buckets:
            for fno, tbl in ((1015, "form_1015_no_receipt"), (1016, "form_1016_transfer_purpose")):
                rows = c.execute(
                    f"""
                    SELECT pj.job_id, pf.report_uid, pf.file_id, pf.file_path, pj.page_no, pj.form_no, br.pref_code
                      FROM page_jobs pj
                      JOIN pdf_files pf ON pf.file_id = pj.file_id
                      JOIN base_reports br ON br.report_uid = pf.report_uid
                     WHERE br.fiscal_year = 'R7' AND br.is_active = 1
                       AND pj.form_no = ?
                       AND NOT EXISTS (SELECT 1 FROM {tbl} t WHERE t.job_id = pj.job_id)
                     ORDER BY pf.report_uid, pf.file_id, pj.page_no
                    """,
                    (fno,),
                ).fetchall()
                for r in rows:
                    _push("A", int(r["job_id"]), int(r["report_uid"]), int(r["file_id"]), str(r["file_path"] or ""), int(r["page_no"]), int(r["form_no"]), str(r["pref_code"] or ""))

        # Bucket B: batch.db detected_form_no IN (14, 15) AND is_skipped = 1
        if "B" in buckets and os.path.exists(batch_db_path):
            b = sqlite3.connect(f"file:{os.path.abspath(batch_db_path)}?mode=ro", uri=True, timeout=30.0)
            try:
                skipped = b.execute(
                    """
                    SELECT pf.file_hash, pj.page_no, pj.detected_form_no
                      FROM page_jobs pj
                      JOIN pdf_files pf ON pf.file_id = pj.file_id
                     WHERE pj.detected_form_no IN (14, 15) AND pj.is_skipped = 1
                    """
                ).fetchall()
            finally:
                b.close()
            if skipped:
                # Lookup base.db jobs by (file_hash, page_no)
                hash_to_rows: Dict[str, List[sqlite3.Row]] = {}
                for fh in {str(x[0]) for x in skipped if x[0]}:
                    for r in c.execute(
                        """
                        SELECT pj.job_id, pf.report_uid, pf.file_id, pf.file_path, pj.page_no, pf.file_hash, br.pref_code
                          FROM pdf_files pf
                          JOIN page_jobs pj ON pj.file_id = pf.file_id
                          JOIN base_reports br ON br.report_uid = pf.report_uid
                         WHERE pf.file_hash = ? AND br.fiscal_year = 'R7' AND br.is_active = 1
                        """,
                        (fh,),
                    ).fetchall():
                        hash_to_rows.setdefault(str(r["file_hash"]), []).append(r)
                for fh, pno, det_fno in skipped:
                    tbl = FORM_TO_TABLE[int(det_fno)]
                    for r in hash_to_rows.get(str(fh), ()):
                        if int(r["page_no"]) == int(pno):
                            has_row = c.execute(f"SELECT 1 FROM {tbl} WHERE job_id = ? LIMIT 1", (int(r["job_id"]),)).fetchone()
                            if not has_row:
                                _push("B", int(r["job_id"]), int(r["report_uid"]), int(r["file_id"]), str(r["file_path"] or ""), int(r["page_no"]), int(det_fno), str(r["pref_code"] or ""))

        # Bucket C: base.db form_no IN (14, 15, 16) with 0 rows
        if "C" in buckets:
            for fno, tbl in (
                (14, "form_14_ordinary_expenses"),
                (15, "form_15_political_expenses"),
                (16, "form_16_grants_detail"),
            ):
                rows = c.execute(
                    f"""
                    SELECT pj.job_id, pf.report_uid, pf.file_id, pf.file_path, pj.page_no, pj.form_no, br.pref_code
                      FROM page_jobs pj
                      JOIN pdf_files pf ON pf.file_id = pj.file_id
                      JOIN base_reports br ON br.report_uid = pf.report_uid
                     WHERE br.fiscal_year = 'R7' AND br.is_active = 1
                       AND pj.form_no = ?
                       AND NOT EXISTS (SELECT 1 FROM {tbl} t WHERE t.job_id = pj.job_id)
                     ORDER BY pf.report_uid, pf.file_id, pj.page_no
                    """,
                    (fno,),
                ).fetchall()
                for r in rows:
                    _push("C", int(r["job_id"]), int(r["report_uid"]), int(r["file_id"]), str(r["file_path"] or ""), int(r["page_no"]), int(r["form_no"]), str(r["pref_code"] or ""))

        # Bucket D: form_no IS NULL/0 on reports missing form_14 (diet_rel=1) or form_15
        if "D" in buckets:
            rows = c.execute(
                """
                SELECT pj.job_id, pf.report_uid, pf.file_id, pf.file_path, pj.page_no, br.pref_code
                  FROM page_jobs pj
                  JOIN pdf_files pf ON pf.file_id = pj.file_id
                  JOIN base_reports br ON br.report_uid = pf.report_uid
                  JOIN form_13_expense_summary f13 ON f13.report_uid = br.report_uid
                  LEFT JOIN core_organizations co ON co.entity_id = br.org_entity_id
                 WHERE br.fiscal_year = 'R7' AND br.is_active = 1
                   AND (pj.form_no IS NULL OR pj.form_no = 0)
                   AND (
                       (COALESCE(co.is_diet_member_related_org, 0) = 1
                        AND (COALESCE(f13.exp_utility,0) + COALESCE(f13.exp_supplies,0) + COALESCE(f13.exp_office,0)) > 0
                        AND NOT EXISTS (SELECT 1 FROM form_14_ordinary_expenses f14 WHERE f14.report_uid = br.report_uid))
                       OR
                       (COALESCE(f13.political_expense_total, 0) > 0
                        AND NOT EXISTS (SELECT 1 FROM form_15_political_expenses f15 WHERE f15.report_uid = br.report_uid))
                   )
                 ORDER BY pf.report_uid, pf.file_id, pj.page_no
                """
            ).fetchall()
            for r in rows:
                _push("D", int(r["job_id"]), int(r["report_uid"]), int(r["file_id"]), str(r["file_path"] or ""), int(r["page_no"]), 0, str(r["pref_code"] or ""))
    finally:
        c.close()

    return tasks, counts


def run_enrich_missing(base_db_path: str, *, chunk_size: int = 50) -> Dict[str, int]:
    """L1 differential enrichment strictly on unenriched form_14/15/16 rows (ABR Port 8013 + NTA)."""
    from pipeline.cleansing import AbrGeocoderResolver
    from pipeline.cleansing.address import clean_address
    from pipeline.cleansing.name import clean_name
    from pipeline.entity_id import LocalNtaCorporateResolver, register_or_get_entity
    from pipeline.postprocess import _NON_ENTITY_NAMES, _POLITICAL_ORG_KEYWORDS

    stats = {"processed_rows": 0, "updated_rows": 0, "assigned_eids": 0, "skipped_non_entity": 0}
    addr_resolver = AbrGeocoderResolver(mode="rest")
    addr_resolver.preflight_check()
    corp_resolver = LocalNtaCorporateResolver()
    corp_resolver.preflight_check()

    conn = sqlite3.connect(base_db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        specs = (
            ("form_14_ordinary_expenses", "payee_name_raw", "address_raw", 14),
            ("form_15_political_expenses", "payee_name_raw", "address_raw", 15),
            ("form_16_grants_detail", "recipient_name_raw", "office_address_raw", 16),
        )
        for tbl, name_col, addr_col, fno in specs:
            target_uids = [
                int(r[0])
                for r in conn.execute(
                    f"""
                    SELECT DISTINCT report_uid
                      FROM {tbl}
                     WHERE (entity_id IS NULL OR entity_id = '')
                       AND COALESCE(TRIM({name_col}), '') != ''
                       AND COALESCE(row_kind, 'detail') = 'detail'
                     ORDER BY report_uid
                    """
                ).fetchall()
            ]
            if not target_uids:
                print(f"[L1] {tbl}: 0 unenriched reports", flush=True)
                continue
            print(f"[L1] {tbl}: enriching {len(target_uids)} reports ...", flush=True)
            for start in range(0, len(target_uids), max(1, chunk_size)):
                chunk = target_uids[start : start + max(1, chunk_size)]
                ph = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT t.id, t.{name_col} AS nm, t.{addr_col} AS ad, br.pref_code
                      FROM {tbl} t
                      JOIN base_reports br ON br.report_uid = t.report_uid
                     WHERE t.report_uid IN ({ph})
                       AND (t.entity_id IS NULL OR t.entity_id = '')
                       AND COALESCE(TRIM(t.{name_col}), '') != ''
                       AND COALESCE(t.row_kind, 'detail') = 'detail'
                    """,
                    chunk,
                ).fetchall()
                updates: List[Tuple] = []
                for r in rows:
                    stats["processed_rows"] += 1
                    raw_nm = str(r["nm"] or "").strip()
                    raw_ad = str(r["ad"] or "").strip()
                    hint_pref = PREF_CODE_TO_NAME.get(str(r["pref_code"] or ""), "")
                    cn = clean_name(raw_nm)
                    ca = clean_address(raw_ad, resolver=addr_resolver, hint_prefecture=hint_pref) if raw_ad else None
                    cl_nm = cn.cleaned_text or ""
                    nkey = cn.entity_key or ""
                    cl_ad = (ca.cleaned_text or "") if ca else ""
                    akey = (ca.entity_key or "") if ca else ""
                    pcode = str((ca.extra.get("postal_code") if ca else "") or "")
                    pref = str((ca.extra.get("prefecture") if ca else "") or "")
                    eid = ""
                    skip_ent = (
                        not nkey
                        or any(tok in cl_nm for tok in _NON_ENTITY_NAMES)
                        or "□" in raw_nm
                        or "■" in raw_nm
                    )
                    if skip_ent:
                        stats["skipped_non_entity"] += 1
                    else:
                        is_org = bool(cn.extra.get("is_organization")) or (fno == 16)
                        if is_org and (fno == 16 or any(kw in nkey for kw in _POLITICAL_ORG_KEYWORDS)):
                            ent_type = "political_org"
                        elif is_org:
                            ent_type = "corporation"
                        else:
                            ent_type = "individual"
                        eff_pref = pref or hint_pref
                        eff_pcode = PREF_NAME_TO_CODE.get(eff_pref, "00")
                        eid = register_or_get_entity(
                            conn,
                            entity_type=ent_type,
                            canonical_name=cl_nm,
                            entity_key=nkey,
                            prefecture=eff_pref,
                            address=cl_ad,
                            address_key=akey,
                            occupation="",
                            pref_code=eff_pcode,
                            resolver=corp_resolver,
                            is_private=True,
                        )
                        if eid:
                            stats["assigned_eids"] += 1
                    updates.append((cl_nm or None, nkey or None, cl_ad or None, akey or None, pcode or None, pref or None, eid or None, int(r["id"])))
                if updates:
                    conn.executemany(
                        f"""
                        UPDATE {tbl}
                           SET cleaned_name = ?, name_entity_key = ?,
                               cleaned_address = ?, address_entity_key = ?,
                               postal_code = ?, prefecture = ?,
                               entity_id = ?
                         WHERE id = ?
                        """,
                        updates,
                    )
                    conn.commit()
                    stats["updated_rows"] += len(updates)
            print(f"[L1] {tbl}: done updated={stats['updated_rows']} assigned_eids={stats['assigned_eids']}", flush=True)
    finally:
        conn.close()
        addr_resolver.close()
        corp_resolver.close()
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Drop 104 L0 multi-device re-OCR for missing expense details")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--batch-db", default=str(get_default_batch_db()))
    parser.add_argument("--buckets", default="A,B,C,D", help="Comma-separated buckets among A,B,C,D")
    parser.add_argument("--npu", type=int, default=1)
    parser.add_argument("--gpu", type=int, default=1)
    parser.add_argument("--cpu", type=int, default=4)
    parser.add_argument("--dpi", type=int, default=250)
    parser.add_argument("--limit", type=int, default=0, help="Optional max pages (0 = all)")
    parser.add_argument("--chunk-size", type=int, default=50, help="Distinct reports per DB commit")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--enrich-missing", action="store_true", help="Run Phase 3 L1 differential enrichment only")
    args = parser.parse_args()

    if args.enrich_missing:
        st = run_enrich_missing(args.base_db, chunk_size=args.chunk_size)
        print(f"[L1] COMPLETE: {st}", flush=True)
        return 0

    buckets = {b.strip().upper() for b in args.buckets.split(",") if b.strip()}
    tasks, counts = collect_target_tasks(args.base_db, args.batch_db, buckets)
    if args.limit and args.limit > 0:
        tasks = tasks[: args.limit]
    print(f"[L0] Targets by bucket: {counts} | total_dedup={len(tasks)}", flush=True)

    if not args.execute or args.dry_run:
        print("[L0] DRY-RUN complete (pass --execute to run local multi-device OCR).", flush=True)
        return 0

    if not tasks:
        print("[L0] No target pages to process.", flush=True)
        return 0

    worker_devs = _build_worker_devices(args.npu, args.gpu, args.cpu)
    ov_cache_dir = str(get_private_data_dir() / "ov_cache")
    os.makedirs(ov_cache_dir, exist_ok=True)
    print(f"[L0] Starting {len(worker_devs)} workers: {worker_devs} dpi={args.dpi}", flush=True)

    ctx = mp.get_context("spawn")
    task_q = ctx.Queue(maxsize=max(64, len(worker_devs) * 8))
    result_q = ctx.Queue()

    procs: List[Any] = []
    for idx, (dev, thr) in enumerate(worker_devs):
        p = ctx.Process(
            target=_worker_main,
            args=(idx, dev, thr, ov_cache_dir, args.dpi, task_q, result_q),
        )
        p.start()
        procs.append(p)

    # Writer DB connection (single writer in parent process -> zero lock contention)
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")

    t0 = time.perf_counter()
    sent = 0
    received = 0
    active_workers = len(procs)
    init_errors: List[str] = []
    touched_reports: Set[int] = set()
    stats: Dict[str, Any] = {
        "rows_inserted": 0,
        "by_status": {},
        "by_form_rows": {},
        "by_bucket_rows": {},
        "by_device": {},
        "bucket_d_reclassified": 0,
    }
    now_iso = utc_now_iso()

    def _feed_tasks() -> None:
        nonlocal sent
        while sent < len(tasks):
            try:
                task_q.put_nowait(tasks[sent])
                sent += 1
            except queue.Full:
                break

    def _drain_sentinels() -> None:
        for _ in range(len(procs)):
            try:
                task_q.put(None, timeout=2.0)
            except Exception:
                pass

    sentinels_sent = False
    try:
        _feed_tasks()
        if sent >= len(tasks) and not sentinels_sent:
            _drain_sentinels()
            sentinels_sent = True

        while active_workers > 0:
            if sent < len(tasks):
                _feed_tasks()
                if sent >= len(tasks) and not sentinels_sent:
                    _drain_sentinels()
                    sentinels_sent = True
            try:
                msg = result_q.get(timeout=1.0)
            except queue.Empty:
                continue

            kind = msg[0]
            if kind == "__WORKER_INIT_ERROR__":
                _, widx, dev, err = msg
                print(f"[W{widx}:{dev}] INIT_ERROR: {err}", file=sys.stderr, flush=True)
                init_errors.append(f"W{widx}:{dev}: {err}")
                active_workers -= 1
                if active_workers == 0:
                    break
                continue
            if kind == "__WORKER_DONE__":
                _, widx, dev, cnt = msg
                print(f"[W{widx}:{dev}] DONE pages={cnt}", flush=True)
                active_workers -= 1
                continue

            # __RESULT__
            _, widx, dev, res = msg
            bucket, job_id, report_uid, file_id, page_no, eff_fno, page_cat, rows, status, err = res
            received += 1
            stats["by_status"][status] = stats["by_status"].get(status, 0) + 1
            stats["by_device"][dev] = stats["by_device"].get(dev, 0) + 1

            if status == "error":
                print(f"[ERR] b={bucket} uid={report_uid} jid={job_id} p={page_no} f={eff_fno}: {err}", flush=True)
            elif rows and eff_fno in TARGET_FORM_NOS:
                tbl = FORM_TO_TABLE[eff_fno]
                existing = conn.execute(f"SELECT 1 FROM {tbl} WHERE job_id = ? LIMIT 1", (job_id,)).fetchone()
                if existing is None:
                    if bucket == "D":
                        conn.execute(
                            "UPDATE page_jobs SET form_no = ?, updated_at = ? WHERE job_id = ? AND (form_no IS NULL OR form_no = 0)",
                            (eff_fno, now_iso, job_id),
                        )
                        stats["bucket_d_reclassified"] += 1
                    for ridx, rd in enumerate(rows):
                        _insert_detail_row(
                            conn,
                            eff_fno,
                            report_uid,
                            file_id,
                            job_id,
                            page_no,
                            ridx,
                            rd,
                            now_iso,
                            page_category=page_cat,
                        )
                    n_ins = len(rows)
                    stats["rows_inserted"] += n_ins
                    stats["by_form_rows"][eff_fno] = stats["by_form_rows"].get(eff_fno, 0) + n_ins
                    stats["by_bucket_rows"][bucket] = stats["by_bucket_rows"].get(bucket, 0) + n_ins
                    touched_reports.add(report_uid)
                    if len(touched_reports) >= max(1, args.chunk_size):
                        conn.commit()
                        touched_reports.clear()

            if received % 100 == 0 or received == len(tasks):
                elapsed = max(0.01, time.perf_counter() - t0)
                rate = received / elapsed
                print(
                    f"[L0] {received}/{len(tasks)} ({received*100.0/len(tasks):.1f}%) "
                    f"rate={rate:.2f} p/s rows={stats['rows_inserted']} "
                    f"dev={stats['by_device']} st={stats['by_status']}",
                    flush=True,
                )

            if sent < len(tasks):
                _feed_tasks()
                if sent >= len(tasks) and not sentinels_sent:
                    _drain_sentinels()
                    sentinels_sent = True

        conn.commit()
    finally:
        conn.close()
        for p in procs:
            p.join(timeout=10.0)
            if p.is_alive():
                p.terminate()

    elapsed = time.perf_counter() - t0
    print(f"[L0] FINISHED in {elapsed:.1f}s: received={received}/{len(tasks)} stats={stats} init_errors={len(init_errors)}", flush=True)
    if init_errors and received == 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
