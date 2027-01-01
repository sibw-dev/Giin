# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.sync` split from `pipeline/base_db.py` (Drop 99)."""

from __future__ import annotations

import csv
import json
import ntpath
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata
from .. import keys
from ..cleansing.address import clean_address
from ..cleansing.name import clean_name
from ..cleansing.occupation import clean_occupation, is_address_like_occupation
from ..diet_members_db import init_diet_members_schema
from ..domain import PREF_NAME_TO_CODE, strip_pdf_noise
from ..entity_id.registry import init_entity_schema, register_or_get_entity
from ..extractor import OcrEngineProtocol, _is_non_form_attachment, _looks_like_usable_text, extract_structured_form_page
from ..forms import (
    _DATE_CELL_RE,
    _match_form_by_title,
    classify_detail_page_category,
    detect_form_number,
    extract_row_amount_candidates,
)
from ..io_utils import safe_replace, utc_now_iso as _utc_now
from ..validator import resolve_amounts_subset_sum

from .inserters import (
    _copy_entities_to_base,
    _insert_cover_row,
    _insert_detail_row,
    _insert_expense_summary13_row,
    _insert_summary2_row,
)
from .metadata import (
    _clean_val,
    _infer_form_no_from_section,
    _parse_era_to_iso,
    _parse_pdf_metadata,
    resolve_report_page_forms,
)
from .reconcile_cross_form import (
    load_politician_name_map,
)
from .schema import (
    BASE_FORM_TABLES,
    FORM_NO_TO_TABLE,
    PREF_CODE_TO_NAME,
    connect_base_db,
    init_base_db_schema,
)

import pipeline.base_db as _pkg

def sync_batch_db_to_base_db(
    batch_db_path: str,
    base_db_path: str,
    ocr_engine: Optional[OcrEngineProtocol] = None,
    dpi: int = 300,
    address_resolver: Optional[Any] = None,
    forms_mode: str = "all",
    skip_zero_activity: bool = False,
    commit_batch_size: int = 50,
    only_forms: Optional[Sequence[int]] = None,
    only_file_ids: Optional[Sequence[int]] = None,
    allow_pdf_fallback: bool = False,
) -> Dict[str, Any]:
    """Populate/update normalized Base DB (all 22 form tables + v_base_report_summary) from batch DB."""
    commit_batch_size = int(commit_batch_size)
    if commit_batch_size < 1:
        raise ValueError(f"commit_batch_size must be >= 1, got {commit_batch_size}")

    is_fundmesh_mode = (forms_mode or "all").strip().lower() == "fundmesh"
    only_forms_set: Optional[Set[int]] = {int(x) for x in only_forms} if only_forms is not None else None
    only_file_ids_set: Optional[Set[int]] = {int(x) for x in only_file_ids} if only_file_ids is not None else None
    target_tables: Tuple[str, ...] = (
        tuple(FORM_NO_TO_TABLE[fn] for fn in sorted(only_forms_set) if fn in FORM_NO_TO_TABLE)
        if only_forms_set is not None
        else BASE_FORM_TABLES
    )
    b_conn = sqlite3.connect(batch_db_path, timeout=30.0)
    b_conn.row_factory = sqlite3.Row
    t_conn = connect_base_db(base_db_path)
    init_base_db_schema(t_conn)
    now = _utc_now()

    stats: Dict[str, Any] = {
        "reports": 0,
        "files": 0,
        "pages": 0,
        "fixed_forms": 0,
        "detail_rows": 0,
        "skipped_zero_files": 0,
        "commits": 0,
    }
    try:
        def _commit_batch() -> None:
            t_conn.commit()
            stats["commits"] += 1

        politician_map = load_politician_name_map(t_conn)
        entity_id_remap = _copy_entities_to_base(b_conn, t_conn)
        stats["entity_id_remapped"] = len(entity_id_remap)
        _commit_batch()
        pdf_rows_all = [dict(r) for r in b_conn.execute("SELECT * FROM pdf_files ORDER BY file_id").fetchall()]
        pdf_rows = []
        non_zero_stems: List[str] = []
        for pf in pdf_rows_all:
            is_z = skip_zero_activity and int(pf.get("is_zero_activity") or 0) == 1
            if not is_z:
                non_zero_stems.append(Path(pf["file_path"]).stem)
            if only_file_ids_set is not None and int(pf["file_id"]) not in only_file_ids_set:
                continue
            if is_z:
                stats["skipped_zero_files"] += 1
                continue
            pdf_rows.append(pf)
        sibling_stems = non_zero_stems

        # Group batch files by logical report_uid (supporting multi-part PDFs ordered by part_no, file_id)
        existing_reports_by_key = {
            str(r[0]): int(r[1])
            for r in t_conn.execute("SELECT report_group_key, report_uid FROM base_reports").fetchall()
        }
        existing_pfs_by_path = {
            str(r[0]): int(r[1])
            for r in t_conn.execute("SELECT file_path, file_id FROM pdf_files").fetchall()
        }
        existing_pfs_by_report_hash: Dict[Tuple[int, str], int] = {}
        for r_uid_val, f_hash_val, f_id_val in t_conn.execute(
            "SELECT report_uid, file_hash, file_id FROM pdf_files WHERE COALESCE(file_hash, '') <> '' ORDER BY file_id ASC"
        ).fetchall():
            existing_pfs_by_report_hash[(int(r_uid_val), str(f_hash_val).strip())] = int(f_id_val)
        grouped_files: Dict[int, Tuple[Dict[str, Any], List[Tuple[Dict[str, Any], Dict[str, Any]]]]] = {}
        for p_idx, pf in enumerate(pdf_rows, start=1):
            fname = pf.get("file_name") or Path(pf["file_path"]).name
            meta = _parse_pdf_metadata(fname, sibling_stems=sibling_stems)
            report_uid = existing_reports_by_key.get(meta["report_group_key"])
            if report_uid is not None:
                if only_forms_set is None:
                    t_conn.execute(
                        "UPDATE base_reports SET updated_at = ? WHERE report_uid = ?",
                        (now, report_uid),
                    )
            else:
                cur = t_conn.execute(
                    """
                    INSERT INTO base_reports(
                        fiscal_year, pref_code, jurisdiction_type, report_group_key,
                        org_name_listed, org_entity_id, filing_type, revision_no, is_active,
                        published_batch_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, 'regular', 0, 1, NULL, ?, ?)
                    """,
                    (
                        meta["fiscal_year"], meta["pref_code"], meta["jurisdiction_type"],
                        meta["report_group_key"], meta["org_name_listed"], now, now,
                    ),
                )
                report_uid = int(cur.lastrowid)
                existing_reports_by_key[meta["report_group_key"]] = report_uid
                stats["reports"] += 1

            pf_hash = str(pf.get("file_hash") or "").strip()
            base_file_id = existing_pfs_by_path.get(pf["file_path"])
            if base_file_id is None and pf_hash:
                base_file_id = existing_pfs_by_report_hash.get((report_uid, pf_hash))
            src_url = meta.get("source_url")
            if base_file_id is not None:
                if only_forms_set is None:
                    t_conn.execute(
                        "UPDATE pdf_files SET part_no = ?, total_parts = ?, part_label = ?, file_hash = ?, total_pages = ?, source_pdf_url = COALESCE(?, source_pdf_url) WHERE file_id = ?",
                        (meta["part_no"], meta["total_parts"], meta["part_label"], pf["file_hash"], int(pf["total_pages"]), src_url, base_file_id),
                    )
            else:
                if int(meta["part_no"]) == 1:
                    existing_p1 = t_conn.execute(
                        "SELECT file_id, file_path FROM pdf_files WHERE report_uid = ? AND part_no = 1 LIMIT 1",
                        (report_uid,),
                    ).fetchone()
                    if existing_p1 is not None:
                        print(
                            f"[SYNC-WARN] Duplicate part_no=1 pdf attached to report_uid={report_uid}: "
                            f"existing={existing_p1[0]} ({existing_p1[1]}) new=({pf['file_path']})"
                        )
                cur_pf = t_conn.execute(
                    """
                    INSERT INTO pdf_files(
                        report_uid, part_no, total_parts, part_label, file_path, file_hash, total_pages, source_pdf_url, registered_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        report_uid, meta["part_no"], meta["total_parts"], meta["part_label"],
                        pf["file_path"], pf["file_hash"], int(pf["total_pages"]), src_url, pf.get("registered_at") or now,
                    ),
                )
                base_file_id = int(cur_pf.lastrowid)
                existing_pfs_by_path[pf["file_path"]] = base_file_id
                if pf_hash:
                    existing_pfs_by_report_hash[(report_uid, pf_hash)] = base_file_id
            stats["files"] += 1
            pf_entry = dict(pf)
            pf_entry["_base_file_id"] = base_file_id
            grouped_files.setdefault(report_uid, (meta, []))[1].append((meta, pf_entry))
            if p_idx % commit_batch_size == 0:
                _commit_batch()
        if len(pdf_rows) % commit_batch_size != 0:
            _commit_batch()

        from .. import forms as _forms_mod
        import time as _time_mod

        total_reports_sync = len(grouped_files)
        t_base_sync = _time_mod.perf_counter()
        log_interval = max(commit_batch_size, 50)
        for r_idx, report_uid in enumerate(sorted(grouped_files.keys()), start=1):
            if total_reports_sync >= log_interval and (r_idx % log_interval == 0 or r_idx == total_reports_sync):
                el_b = max(0.01, _time_mod.perf_counter() - t_base_sync)
                eta_b = ((total_reports_sync - r_idx) / (r_idx / el_b)) if r_idx > 0 else 0.0
                print(
                    f"[BASE_DB] {r_idx:,}/{total_reports_sync:,} ({r_idx * 100.0 / total_reports_sync:.1f}%) "
                    f"reports={stats['reports']:,} detail_rows={stats['detail_rows']:,} "
                    f"commits={stats['commits']:,} elapsed={el_b:.1f}s eta={eta_b:.1f}s",
                    flush=True,
                )
            _rep_meta, file_pairs = grouped_files[report_uid]
            file_pairs.sort(key=lambda pair: (int(pair[0]["part_no"]), int(pair[1]["file_id"])))

            flat_pages: List[Dict[str, Any]] = []
            for f_meta, pf in file_pairs:
                batch_file_id = int(pf["file_id"])
                base_file_id = int(pf["_base_file_id"])
                jobs = [
                    dict(j) for j in b_conn.execute(
                        "SELECT * FROM page_jobs WHERE file_id = ? ORDER BY page_no",
                        (batch_file_id,),
                    ).fetchall()
                ]
                if only_forms_set is not None:
                    need_rows_for_file = any(
                        jb.get("detected_form_no") is None or int(jb["detected_form_no"]) in only_forms_set
                        for jb in jobs
                    )
                else:
                    need_rows_for_file = True
                rows_by_page: Dict[int, List[Dict[str, Any]]] = {}
                if need_rows_for_file:
                    for er in b_conn.execute(
                        "SELECT * FROM extracted_rows WHERE file_id = ? ORDER BY page_no, row_id",
                        (batch_file_id,),
                    ).fetchall():
                        d = dict(er)
                        rows_by_page.setdefault(int(d["page_no"]), []).append(d)

                pdf_exists = bool(allow_pdf_fallback) and os.path.exists(pf["file_path"])
                plumber_doc = None
                pdfium_doc = None
                try:
                    for jb in jobs:
                        pno = int(jb["page_no"])
                        p_rows = rows_by_page.get(pno, [])
                        det_fn = jb.get("detected_form_no")
                        is_att = bool(jb.get("is_attachment") or 0)
                        row_fn: Optional[int] = None
                        for pr in p_rows:
                            fn = _infer_form_no_from_section(pr.get("section_type"))
                            if fn is not None:
                                row_fn = fn
                                break
                        hint_parts = [str(pr.get("section_type") or "") + " " + str(pr.get("raw_text") or "") for pr in p_rows[:25]]
                        raw_hint = " ".join(hint_parts)
                        if det_fn is None and row_fn is None and not is_att and raw_hint:
                            det_fn = _match_form_by_title(raw_hint)

                        # Inspect 0-row / unclassified non-cover pages so その17 / その20 / attachments resolve reliably
                        if not is_fundmesh_mode and pdf_exists and not (f_meta["part_no"] == 1 and pno == 1) and det_fn is None and row_fn is None and not is_att:
                            try:
                                import pdfplumber as _pdfplumber
                                import pypdfium2 as _pdfium
                                import numpy as _np

                                if plumber_doc is None:
                                    plumber_doc = _pdfplumber.open(pf["file_path"])
                                p_txt = plumber_doc.pages[pno - 1].extract_text() or "" if 1 <= pno <= len(plumber_doc.pages) else ""
                                if p_txt.strip():
                                    raw_hint = f"{raw_hint} {p_txt[:600]}".strip()
                                    if _is_non_form_attachment(p_txt):
                                        is_att = True
                                    else:
                                        det_fn, _ = detect_form_number(pno, None, p_txt, ocr_engine=None)
                                elif ocr_engine is not None:
                                    if pdfium_doc is None:
                                        pdfium_doc = _pdfium.PdfDocument(pf["file_path"])
                                    if 1 <= pno <= len(pdfium_doc):
                                        bmp = pdfium_doc[pno - 1].render(scale=min(dpi, 200) / 72.0)
                                        img_bgr = _np.ascontiguousarray(_np.array(bmp.to_pil().convert("RGB"))[:, :, ::-1])
                                        det_fn, _ = detect_form_number(pno, img_bgr, page_text="", ocr_engine=ocr_engine)
                                        if det_fn is None and not p_rows:
                                            ih, iw = img_bgr.shape[:2]
                                            mid_txt, _ = ocr_engine.recognize_region(img_bgr[int(ih * 0.12) : int(ih * 0.65), 0 : iw])
                                            if mid_txt:
                                                raw_hint = f"{raw_hint} {mid_txt[:400]}".strip()
                                                if _is_non_form_attachment(mid_txt):
                                                    is_att = True
                                                else:
                                                    det_fn = _match_form_by_title(mid_txt) or detect_form_number(pno, None, mid_txt, ocr_engine=None)[0]
                            except Exception:
                                pass

                        flat_pages.append(
                            {
                                "meta": f_meta,
                                "pf": pf,
                                "base_file_id": base_file_id,
                                "pdf_exists": pdf_exists,
                                "jb": jb,
                                "part_no": f_meta["part_no"],
                                "page_no": pno,
                                "p_rows": p_rows,
                                "detected_form_no": det_fn,
                                "row_form_no": row_fn,
                                "is_attachment": 1 if is_att else 0,
                                "has_rows": bool(p_rows),
                                "has_structured_json": bool(
                                    isinstance(jb.get("structured_json"), str)
                                    and jb.get("structured_json").strip() not in ("", "{}")
                                ),
                                "raw_text_hint": raw_hint,
                            }
                        )
                finally:
                    if plumber_doc is not None:
                        try:
                            plumber_doc.close()
                        except Exception:
                            pass
                    if pdfium_doc is not None:
                        try:
                            pdfium_doc.close()
                        except Exception:
                            pass

            resolved_forms = resolve_report_page_forms(flat_pages)
            s2_total_expense_for_report: Optional[int] = None

            cached_f01: Optional[Dict[str, Any]] = None
            cached_f02: Optional[Dict[str, Any]] = None
            cached_f13: Optional[Dict[str, Any]] = None
            if ocr_engine is None and only_forms_set is None:
                _r01 = t_conn.execute("SELECT * FROM form_01_cover WHERE report_uid = ?", (report_uid,)).fetchone()
                if _r01 is not None:
                    cached_f01 = dict(_r01)
                _r02 = t_conn.execute("SELECT * FROM form_02_summary WHERE report_uid = ?", (report_uid,)).fetchone()
                if _r02 is not None:
                    cached_f02 = dict(_r02)
                _r13 = t_conn.execute("SELECT * FROM form_13_expense_summary WHERE report_uid = ?", (report_uid,)).fetchone()
                if _r13 is not None:
                    cached_f13 = dict(_r13)

            if only_forms_set is not None:
                if 2 not in only_forms_set:
                    for page_entry, form_no in zip(flat_pages, resolved_forms):
                        if form_no == 2 and page_entry["jb"].get("structured_json"):
                            try:
                                sj2 = json.loads(page_entry["jb"]["structured_json"])
                                if isinstance(sj2, dict) and sj2.get("dues_amount") is not None:
                                    t_conn.execute(
                                        "UPDATE form_02_summary SET dues_amount = COALESCE(dues_amount, ?), dues_member_count = COALESCE(dues_member_count, ?) WHERE report_uid = ?",
                                        (int(sj2["dues_amount"]), _clean_val(sj2.get("dues_member_count")), report_uid),
                                    )
                            except Exception:
                                pass
                pages_to_sync = [
                    (pe, fn) for pe, fn in zip(flat_pages, resolved_forms)
                    if fn is not None and int(fn) in only_forms_set
                ]
                if pages_to_sync:
                    for tbl in target_tables:
                        t_conn.execute(f"DELETE FROM {tbl} WHERE report_uid = ?", (report_uid,))
            else:
                for tbl in BASE_FORM_TABLES:
                    t_conn.execute(f"DELETE FROM {tbl} WHERE report_uid = ?", (report_uid,))
                pages_to_sync = list(zip(flat_pages, resolved_forms))

            for page_entry, form_no in pages_to_sync:
                meta = page_entry["meta"]
                pf = page_entry["pf"]
                base_file_id = page_entry["base_file_id"]
                pdf_exists = page_entry["pdf_exists"]
                jb = page_entry["jb"]
                pno = page_entry["page_no"]
                p_rows = page_entry["p_rows"]

                layout_var = "dual_column" if (form_no == 2 and meta["jurisdiction_type"] == "prefecture") else "standard"
                t_conn.execute(
                    """
                    INSERT INTO page_jobs(file_id, page_no, form_no, layout_variant, status, retry_count, needs_review, error_message, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id, page_no) DO UPDATE SET
                        form_no=CASE
                            WHEN excluded.form_no IS NOT NULL
                                 AND NOT (page_jobs.page_no = 1 AND page_jobs.form_no = 1 AND excluded.form_no IN (0, 15))
                            THEN excluded.form_no
                            ELSE COALESCE(NULLIF(page_jobs.form_no, 0), excluded.form_no)
                        END,
                        layout_variant=excluded.layout_variant,
                        status=excluded.status,
                        retry_count=excluded.retry_count,
                        needs_review=excluded.needs_review,
                        error_message=excluded.error_message,
                        updated_at=excluded.updated_at
                    """,
                    (
                        base_file_id, pno, form_no, layout_var, jb.get("status") or "done",
                        int(jb.get("retry_count") or 0), int(jb.get("needs_review") or 0),
                        _clean_val(jb.get("error_message")), jb.get("updated_at") or now,
                    ),
                )
                base_job_id = int(
                    t_conn.execute(
                        "SELECT job_id FROM page_jobs WHERE file_id = ? AND page_no = ?",
                        (base_file_id, pno),
                    ).fetchone()["job_id"]
                )
                stats["pages"] += 1

                jb_struct: Dict[str, Any] = {}
                raw_sj = jb.get("structured_json")
                if isinstance(raw_sj, str) and raw_sj.strip():
                    try:
                        parsed_sj = json.loads(raw_sj)
                        if isinstance(parsed_sj, dict):
                            jb_struct = parsed_sj
                    except Exception:
                        jb_struct = {}

                if form_no == 1 and meta["part_no"] == 1 and pno == 1:
                    cover_data: Dict[str, Any] = dict(jb_struct) if jb_struct else {}
                    if not cover_data and pdf_exists:
                        try:
                            cover_data = extract_structured_form_page(
                                pf["file_path"], pno, 1, ocr_engine=ocr_engine, dpi=dpi
                            ).get("data") or {}
                        except Exception:
                            cover_data = {}
                    if not cover_data:
                        for pr in p_rows:
                            it = str(pr.get("item_name") or "")
                            if it == "政治団体の名称":
                                cover_data["org_name_raw"] = pr.get("payer_or_payee")
                                cover_data["office_address_raw"] = pr.get("address")
                                cover_data["phone_number_raw"] = pr.get("remarks")
                            elif it == "代表者の氏名":
                                cover_data["representative_name_raw"] = pr.get("payer_or_payee")
                            elif it == "会計責任者の氏名":
                                cover_data["treasurer_name_raw"] = pr.get("payer_or_payee")
                            elif it == "事務担当者の氏名":
                                cover_data["clerk_name_raw"] = pr.get("payer_or_payee")
                    if meta.get("has_org_in_filename") and meta.get("org_name_listed"):
                        cover_data["org_name_raw"] = meta["org_name_listed"]
                    if meta.get("index_candidate_name") and not cover_data.get("diet_candidate_name"):
                        cover_data["diet_candidate_name"] = meta["index_candidate_name"]
                    if meta.get("index_office_type") and not cover_data.get("diet_public_office"):
                        cover_data["diet_public_office"] = meta["index_office_type"]
                    idx_cat = unicodedata.normalize("NFKC", str(meta.get("index_org_category") or ""))
                    if idx_cat:
                        if "1" in idx_cat and cover_data.get("is_diet_clause_1") is None:
                            cover_data["is_diet_clause_1"] = 1
                        if "2" in idx_cat and cover_data.get("is_diet_clause_2") is None:
                            cover_data["is_diet_clause_2"] = 1
                        if "3" in idx_cat and cover_data.get("is_diet_clause_3") is None:
                            cover_data["is_diet_clause_3"] = 1
                        if "みなし" in idx_cat and cover_data.get("is_diet_deemed") is None:
                            cover_data["is_diet_deemed"] = 1
                    if not cover_data.get("fiscal_year"):
                        cover_data["fiscal_year"] = meta["fiscal_year"]
                    if not cover_data.get("org_entity_id"):
                        org_nm_clean = re.sub(r"__\d+$", "", str(cover_data.get("org_name_raw") or meta.get("org_name_listed") or "").strip())
                        if org_nm_clean:
                            cl_org = clean_name(org_nm_clean)
                            org_eid = register_or_get_entity(
                                t_conn,
                                entity_type="political_org",
                                canonical_name=cl_org.cleaned_text or org_nm_clean,
                                entity_key=cl_org.entity_key or org_nm_clean,
                                prefecture=str(cover_data.get("office_prefecture") or ""),
                                pref_code=meta["pref_code"],
                                is_private=True,
                            )
                            cover_data["org_entity_id"] = org_eid
                            t_conn.execute(
                                "UPDATE base_reports SET org_entity_id = ? WHERE report_uid = ? AND COALESCE(org_entity_id, '') = ''",
                                (org_eid, report_uid),
                            )
                    if cached_f01 is not None and ocr_engine is None and not jb_struct:
                        if not cover_data.get("representative_name_raw") and cached_f01.get("representative_name_raw"):
                            cover_data = dict(cached_f01)
                    _insert_cover_row(t_conn, report_uid, base_file_id, base_job_id, pno, cover_data, now)
                    stats["fixed_forms"] += 1

                elif form_no == 2:
                    s2_data: Dict[str, Any] = dict(jb_struct) if jb_struct else {}
                    if not s2_data and pdf_exists:
                        try:
                            s2_data = extract_structured_form_page(
                                pf["file_path"], pno, 2, ocr_engine=ocr_engine, dpi=dpi
                            ).get("data") or {}
                        except Exception:
                            s2_data = {}
                    if not s2_data:
                        from ..forms import parse_son2_summary_structured
                        synth_grid = [
                            [(str(pr.get("item_name") or ""), float(pr.get("confidence") or 1.0)),
                             (str(pr.get("amount")) if pr.get("amount") is not None else "", float(pr.get("confidence") or 1.0))]
                            for pr in p_rows
                        ]
                        fb_txt = "\n".join(str(pr.get("raw_text") or "") for pr in p_rows if pr.get("raw_text"))
                        s2_data = parse_son2_summary_structured(synth_grid, fallback_text=fb_txt)
                    if cached_f02 is not None and ocr_engine is None and not jb_struct:
                        _new_ok = bool(s2_data.get("total_income") is not None and not _pkg.validate_form02_consistency(s2_data))
                        _old_ok = bool(cached_f02.get("total_income") is not None and not _pkg.validate_form02_consistency(cached_f02))
                        if (_old_ok and not _new_ok) or (cached_f02.get("total_income") is not None and s2_data.get("total_income") is None):
                            s2_data = dict(cached_f02)
                    if s2_data.get("total_expense") is not None:
                        s2_total_expense_for_report = int(s2_data["total_expense"])
                    lv = "prefecture" if meta["jurisdiction_type"] == "prefecture" else "national"
                    s2_flags = _insert_summary2_row(t_conn, report_uid, base_file_id, base_job_id, pno, lv, s2_data, now)
                    if s2_flags:
                        t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (base_job_id,))
                    stats["fixed_forms"] += 1

                elif form_no == 13:
                    s13_data: Dict[str, Any] = dict(jb_struct) if jb_struct else {}
                    if not s13_data and pdf_exists:
                        try:
                            s13_data = extract_structured_form_page(
                                pf["file_path"], pno, 13, ocr_engine=ocr_engine, dpi=dpi
                            ).get("data") or {}
                        except Exception:
                            s13_data = {}
                    if not s13_data:
                        from ..forms import parse_son13_expense_summary_structured
                        synth_grid = [
                            [(str(pr.get("item_name") or ""), float(pr.get("confidence") or 1.0)),
                             (str(pr.get("amount")) if pr.get("amount") is not None else "", float(pr.get("confidence") or 1.0))]
                            for pr in p_rows
                        ]
                        fb_txt = "\n".join(str(pr.get("raw_text") or "") for pr in p_rows if pr.get("raw_text"))
                        s13_data = parse_son13_expense_summary_structured(synth_grid, fallback_text=fb_txt)
                    if hasattr(_forms_mod, "reconcile_son13_with_summary2"):
                        _forms_mod.reconcile_son13_with_summary2(s13_data, s2_total_expense_for_report)
                    if cached_f13 is not None and ocr_engine is None and not jb_struct:
                        _n13_ok = bool(s13_data.get("expense_grand_total") is not None and not _pkg.validate_form13_consistency(s13_data))
                        _o13_ok = bool(cached_f13.get("expense_grand_total") is not None and not _pkg.validate_form13_consistency(cached_f13))
                        if (_o13_ok and not _n13_ok) or (cached_f13.get("expense_grand_total") is not None and s13_data.get("expense_grand_total") is None):
                            s13_data = dict(cached_f13)
                    s13_flags = _insert_expense_summary13_row(t_conn, report_uid, base_file_id, base_job_id, pno, s13_data, now)
                    if s13_flags:
                        t_conn.execute("UPDATE page_jobs SET needs_review = 1 WHERE job_id = ?", (base_job_id,))
                    stats["fixed_forms"] += 1

                elif form_no == 17 and not is_fundmesh_mode:
                    rows17: List[Dict[str, Any]] = list(jb_struct.get("rows") or []) if isinstance(jb_struct, dict) else []
                    if not rows17 and allow_pdf_fallback and pdf_exists:
                        try:
                            rows17 = extract_structured_form_page(
                                pf["file_path"], pno, 17, ocr_engine=ocr_engine, dpi=dpi
                            ).get("data") or []
                        except Exception:
                            rows17 = []
                    if not rows17:
                        for pr in p_rows:
                            ik = pr.get("item_name")
                            if ik and len(str(ik)) == 1 and str(ik) in "アイウエオカキクケコサシ":
                                rem_s = str(pr.get("remarks") or "")
                                ha = 1 if "有" in rem_s else 0 if "無" in rem_s else None
                                rows17.append({
                                    "item_key": ik,
                                    "item_name": rem_s or ik,
                                    "has_asset": ha,
                                    "remarks": rem_s,
                                    "raw_text": pr.get("raw_text"),
                                    "confidence": pr.get("confidence"),
                                })
                    for r_idx, r17 in enumerate(rows17):
                        t_conn.execute(
                            """
                            INSERT OR REPLACE INTO form_17_asset_summary(
                                report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at,
                                asset_code, asset_category_name, has_asset, remarks
                            ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                report_uid, base_file_id, base_job_id, pno, r_idx,
                                _clean_val(r17.get("confidence")), _clean_val(r17.get("raw_text")), now,
                                r17["item_key"], _clean_val(r17.get("item_name")),
                                _clean_val(r17.get("has_asset")), _clean_val(r17.get("remarks")),
                            ),
                        )
                    stats["fixed_forms"] += 1

                elif form_no == 20 and not is_fundmesh_mode:
                    s20_data: Dict[str, Any] = dict(jb_struct) if isinstance(jb_struct, dict) else {}
                    if not s20_data and allow_pdf_fallback and pdf_exists:
                        try:
                            s20_data = extract_structured_form_page(
                                pf["file_path"], pno, 20, ocr_engine=ocr_engine, dpi=dpi
                            ).get("data") or {}
                        except Exception:
                            s20_data = {}
                    dstr20 = _clean_val(s20_data.get("oath_date_str")) or (
                        _clean_val(p_rows[0].get("date_str")) if p_rows else None
                    )
                    tname20 = _clean_val(s20_data.get("treasurer_name_raw")) or (
                        _clean_val(p_rows[0].get("payer_or_payee")) if p_rows else None
                    )
                    t_conn.execute(
                        """
                        INSERT OR REPLACE INTO form_20_oath(
                            report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags, raw_text, extracted_at,
                            attach_receipts, attach_audit_opinion, attach_political_audit_report, attach_confirmation_doc,
                            oath_date_str, oath_date_iso, org_name_raw, treasurer_name_raw, has_treasurer_seal,
                            representative_name_raw, has_representative_seal
                        ) VALUES (?, ?, ?, ?, 0, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            report_uid, base_file_id, base_job_id, pno,
                            _clean_val(s20_data.get("confidence")), _clean_val(s20_data.get("raw_text")), now,
                            _clean_val(s20_data.get("attach_receipts")),
                            _clean_val(s20_data.get("attach_audit_opinion")),
                            _clean_val(s20_data.get("attach_political_audit_report")),
                            _clean_val(s20_data.get("attach_confirmation_doc")),
                            dstr20, _parse_era_to_iso(dstr20),
                            _clean_val(s20_data.get("org_name_raw")),
                            tname20, _clean_val(s20_data.get("has_treasurer_seal")),
                            _clean_val(s20_data.get("representative_name_raw")),
                            _clean_val(s20_data.get("has_representative_seal")),
                        ),
                    )
                    stats["fixed_forms"] += 1

                elif form_no is not None and form_no > 0 and p_rows and (not is_fundmesh_mode or form_no in (3, 4, 5, 6, 7, 11, 12, 14, 15, 16)):
                    page_cat = next((str(pr.get("page_category") or "").strip() for pr in p_rows if pr.get("page_category")), None)
                    if not page_cat and form_no in (7, 8, 11, 12, 14, 15) and allow_pdf_fallback and pdf_exists:
                        try:
                            import pdfplumber as _pdfplumber_cat
                            import pypdfium2 as _pdfium_cat
                            import numpy as _np_cat

                            with _pdfplumber_cat.open(pf["file_path"]) as _pdoc_c:
                                if 1 <= pno <= len(_pdoc_c.pages):
                                    _pp = _pdoc_c.pages[pno - 1]
                                    _top_txt = _pp.crop((0, 0, _pp.width, _pp.height * 0.28)).extract_text() or ""
                                    if _top_txt.strip() and _looks_like_usable_text(_top_txt):
                                        page_cat = classify_detail_page_category(form_no, _top_txt)
                            if not page_cat and ocr_engine is not None:
                                _pdf_c = _pdfium_cat.PdfDocument(pf["file_path"])
                                try:
                                    if 1 <= pno <= len(_pdf_c):
                                        _bmp = _pdf_c[pno - 1].render(scale=min(dpi, 220) / 72.0)
                                        _img = _np_cat.ascontiguousarray(_np_cat.array(_bmp.to_pil().convert("RGB"))[:, :, ::-1])
                                        _ih, _iw = _img.shape[:2]
                                        _hdr_txt, _ = ocr_engine.recognize_region(_img[int(_ih * 0.04) : int(_ih * 0.25), int(_iw * 0.35) : _iw])
                                        if _hdr_txt:
                                            page_cat = classify_detail_page_category(form_no, _hdr_txt)
                                finally:
                                    _pdf_c.close()
                        except Exception:
                            pass
                    _hint_pref = PREF_CODE_TO_NAME.get(str(meta.get("pref_code") or "").zfill(2), "")
                    for r_idx, pr in enumerate(p_rows):
                        _insert_detail_row(
                            t_conn, form_no, report_uid, base_file_id, base_job_id, pno, r_idx, pr, now,
                            page_category=page_cat, hint_prefecture=_hint_pref,
                            address_resolver=address_resolver, entity_id_remap=entity_id_remap,
                        )
                        stats["detail_rows"] += 1

            # Restore cached summaries if ocr_engine=None re-sync did not re-emit them
            if ocr_engine is None and only_forms_set is None:
                for _tbl_c, _row_c in (
                    ("form_01_cover", cached_f01),
                    ("form_02_summary", cached_f02),
                    ("form_13_expense_summary", cached_f13),
                ):
                    if _row_c is not None:
                        _cnt_c = t_conn.execute(f"SELECT COUNT(*) FROM {_tbl_c} WHERE report_uid = ?", (report_uid,)).fetchone()[0]
                        if _cnt_c == 0:
                            _cols_c = list(_row_c.keys())
                            _ph_c = ",".join("?" for _ in _cols_c)
                            t_conn.execute(
                                f"INSERT OR REPLACE INTO {_tbl_c}({','.join(_cols_c)}) VALUES ({_ph_c})",
                                tuple(_row_c[k] for k in _cols_c),
                            )

            _pkg._reconcile_report_cross_forms(t_conn, report_uid, politician_map=politician_map)
            if r_idx % commit_batch_size == 0:
                _commit_batch()

        if total_reports_sync % commit_batch_size != 0:
            _commit_batch()
    except Exception:
        t_conn.rollback()
        raise
    finally:
        b_conn.close()
        t_conn.close()
    return stats
