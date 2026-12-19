# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.exports` split from `pipeline/base_db.py` (Drop 99)."""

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

from .schema import (
    ALL_BASE_EXPORT_OBJECTS,
    COLUMN_LOGICAL_NAMES,
)

def _atomic_write_csv(target_path: str, headers_phys: List[str], headers_log: List[str], rows: List[Tuple[Any, ...]]) -> str:
    """Write 2-row header CSV with UTF-8 BOM and literal 'NULL' for SQL NULL."""
    tmp_path = f"{target_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers_phys)
        writer.writerow(headers_log)
        for row in rows:
            writer.writerow(["NULL" if v is None else str(v) for v in row])

    try:
        safe_replace(tmp_path, target_path, retries=3)
        return target_path
    except PermissionError:
        stem, ext = os.path.splitext(target_path)
        fallback = f"{stem}_2row{ext}"
        safe_replace(tmp_path, fallback, retries=3)
        return fallback


def export_base_db_to_csv(base_db_path: str, out_dir: str) -> Dict[str, str]:
    """Export all 28 tables + v_base_report_summary to 2-row header CSVs per AGENTS.md §6."""
    os.makedirs(out_dir, exist_ok=True)
    conn = sqlite3.connect(base_db_path, timeout=30.0)
    exported: Dict[str, str] = {}
    try:
        cur = conn.cursor()
        db_objects = {
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        ordered_names = [n for n in ALL_BASE_EXPORT_OBJECTS if n in db_objects] + sorted(
            n for n in db_objects if n not in ALL_BASE_EXPORT_OBJECTS
        )
        for name in ordered_names:
            cols_info = cur.execute(f'PRAGMA table_info("{name}")').fetchall()
            headers_phys = [c[1] for c in cols_info]
            headers_log = [COLUMN_LOGICAL_NAMES.get(c, c) for c in headers_phys]
            rows = cur.execute(f'SELECT * FROM "{name}"').fetchall()
            target_path = os.path.join(out_dir, f"{name}.csv")
            final_path = _atomic_write_csv(target_path, headers_phys, headers_log, rows)
            exported[name] = final_path
    finally:
        conn.close()
    return exported


def deduplicate_pdf_files(
    conn: sqlite3.Connection,
    *,
    dry_run: bool = False,
    commit_batch_size: int = 50,
) -> Dict[str, int]:
    """
    同一 (report_uid, file_hash) の重複 pdf_files レコードを検出し、
    done 頁数と file_id が最大の行を残して旧行をカスケード削除する。
    """
    conn.execute("PRAGMA foreign_keys = ON")
    rows = conn.execute(
        """
        SELECT pf.report_uid,
               pf.file_hash,
               pf.file_id,
               COALESCE(pf.source_pdf_url, '') AS source_pdf_url,
               (SELECT COUNT(*) FROM page_jobs pj WHERE pj.file_id = pf.file_id AND pj.status = 'done') AS done_pages
        FROM pdf_files pf
        WHERE (pf.report_uid, pf.file_hash) IN (
            SELECT report_uid, file_hash
            FROM pdf_files
            WHERE COALESCE(file_hash, '') <> ''
            GROUP BY report_uid, file_hash
            HAVING COUNT(*) > 1
        )
        ORDER BY pf.report_uid ASC, pf.file_hash ASC, done_pages ASC, pf.file_id ASC
        """
    ).fetchall()

    groups: Dict[Tuple[int, str], List[Tuple[int, str, int]]] = {}
    for r_uid, f_hash, f_id, src_url, done_pages in rows:
        groups.setdefault((int(r_uid), str(f_hash)), []).append(
            (int(f_id), str(src_url or "").strip(), int(done_pages))
        )

    dup_groups = len(groups)
    drop_ids: List[int] = []
    url_updates: List[Tuple[str, int]] = []

    for items in groups.values():
        keep_id, keep_url, _ = items[-1]
        drops = items[:-1]
        if not keep_url.startswith(("http://", "https://")):
            for _d_id, d_url, _ in reversed(drops):
                if d_url.startswith(("http://", "https://")):
                    url_updates.append((d_url, keep_id))
                    break
        for d_id, _d_url, _ in drops:
            drop_ids.append(d_id)

    stats: Dict[str, int] = {
        "dup_groups": dup_groups,
        "deleted_files": len(drop_ids) if not dry_run else 0,
        "candidate_delete_files": len(drop_ids),
        "urls_preserved": len(url_updates),
        "index_created": 0,
    }
    if dry_run:
        return stats

    batch_size = max(1, int(commit_batch_size))
    for d_url, keep_id in url_updates:
        conn.execute(
            "UPDATE pdf_files SET source_pdf_url = ? WHERE file_id = ?",
            (d_url, keep_id),
        )
    if url_updates:
        conn.commit()

    for idx, drop_id in enumerate(drop_ids, start=1):
        conn.execute("DELETE FROM pdf_files WHERE file_id = ?", (drop_id,))
        if idx % batch_size == 0:
            conn.commit()
    if len(drop_ids) % batch_size != 0:
        conn.commit()

    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_pdf_files_report_hash_unique
        ON pdf_files(report_uid, file_hash)
        WHERE COALESCE(file_hash, '') <> ''
        """
    )
    conn.commit()
    stats["index_created"] = 1
    return stats


_REMARKS_NON_OCCUPATION_RE = re.compile(
    r"(?:無償提供|無償貸与|寄附|滞在費|調査研究広報|領収書|按分|振込|現金|小切手|備考|注\d|[※＊])"
)


def _merge_split_address(base_addr: Optional[str], suffix_addr: Optional[str]) -> Optional[str]:
    """Concatenate a municipality prefix and leaked street suffix without duplicating overlapping text."""
    base = str(base_addr or "").strip()
    sfx = str(suffix_addr or "").strip()
    if not sfx:
        return base or None
    if not base:
        return sfx
    base_comp = re.sub(r"[\s　]+", "", base)
    sfx_comp = re.sub(r"[\s　]+", "", sfx)
    if sfx_comp in base_comp:
        return base
    return f"{base}{sfx}"


def _is_valid_recovered_occupation(
    raw_cand: str,
    *,
    is_individual: bool,
) -> Tuple[bool, Optional[str]]:
    """Validate whether a candidate string moved from remarks/raw_text is a genuine occupation."""
    s = unicodedata.normalize("NFKC", str(raw_cand or "")).strip()
    if not s or len(s) > 40:
        return False, None
    if _REMARKS_NON_OCCUPATION_RE.search(s):
        return False, None
    if _DATE_CELL_RE.search(s) or re.fullmatch(r"[\d,.\-/\s¥￥円]+", s):
        return False, None
    if is_address_like_occupation(s):
        return False, None
    if is_individual:
        cf = clean_occupation(s)
        if not cf.cleaned_text:
            return False, None
        return True, cf.cleaned_text
    return True, None


def repair_split_address_occupation(
    conn: sqlite3.Connection,
    *,
    commit_batch_size: int = 500,
) -> Dict[str, int]:
    """Repair split-address column shifts in occupation columns across form_07/08/11/12 and sync entities.occupation."""
    conn.row_factory = sqlite3.Row
    stats: Dict[str, int] = {
        "rows_scanned": 0,
        "repaired_from_remarks": 0,
        "repaired_from_raw_text": 0,
        "cleared_address_leaks": 0,
        "entities_updated": 0,
        "entities_cleared": 0,
    }
    existing_tables = {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    target_tables: Tuple[Tuple[str, str], ...] = (
        ("form_07_donations", "donor_category"),
        ("form_08_donation_mediation", "mediator_category"),
        ("form_11_party_payments", "payer_category"),
        ("form_12_party_mediation", "mediator_category"),
    )
    batch_size = max(1, int(commit_batch_size))
    affected_entity_ids: Set[str] = set()

    for tbl, cat_col in target_tables:
        if tbl not in existing_tables:
            continue
        rows = conn.execute(
            f"""
            SELECT id, {cat_col} AS cat_val, address_raw, cleaned_address,
                   occupation_raw, cleaned_occupation, remarks, raw_text, entity_id
            FROM {tbl}
            WHERE COALESCE(occupation_raw, '') <> ''
               OR COALESCE(cleaned_occupation, '') <> ''
            """
        ).fetchall()

        pending_updates: List[Tuple[Any, ...]] = []
        for r in rows:
            stats["rows_scanned"] += 1
            addr_raw = str(r["address_raw"] or "").strip()
            cleaned_addr = str(r["cleaned_address"] or "").strip()
            occ_raw = str(r["occupation_raw"] or "").strip()
            cleaned_occ = str(r["cleaned_occupation"] or "").strip()
            probe_occ = occ_raw or cleaned_occ
            if not is_address_like_occupation(probe_occ, address_raw=addr_raw):
                continue

            eid = str(r["entity_id"] or "").strip()
            if eid:
                affected_entity_ids.add(eid)

            cat_val = str(r["cat_val"] or "").strip()
            is_indiv = cat_val == "個人"
            rem = str(r["remarks"] or "").strip()
            raw_txt = str(r["raw_text"] or "").strip()

            new_addr_raw: Optional[str] = r["address_raw"]
            new_cleaned_addr: Optional[str] = r["cleaned_address"]
            new_occ_raw: Optional[str] = None
            new_cleaned_occ: Optional[str] = None
            new_remarks: Optional[str] = r["remarks"]

            # Case 1: True occupation shifted into remarks
            ok_rem, norm_rem = _is_valid_recovered_occupation(rem, is_individual=is_indiv)
            if ok_rem:
                new_addr_raw = _merge_split_address(addr_raw, occ_raw or cleaned_occ)
                if cleaned_addr:
                    new_cleaned_addr = _merge_split_address(cleaned_addr, occ_raw or cleaned_occ)
                new_occ_raw = unicodedata.normalize("NFKC", rem).strip()
                new_cleaned_occ = norm_rem if is_indiv else None
                new_remarks = None
                stats["repaired_from_remarks"] += 1
            else:
                # Case 2: True occupation present in trailing pipe cell of raw_text
                recovered_tail = False
                if raw_txt:
                    parts = [p.strip() for p in raw_txt.split("|") if p.strip()]
                    if len(parts) >= 6:
                        tail = parts[-1]
                        if tail != occ_raw and tail != cleaned_occ:
                            ok_tail, norm_tail = _is_valid_recovered_occupation(tail, is_individual=is_indiv)
                            if ok_tail:
                                new_addr_raw = _merge_split_address(addr_raw, occ_raw or cleaned_occ)
                                if cleaned_addr:
                                    new_cleaned_addr = _merge_split_address(cleaned_addr, occ_raw or cleaned_occ)
                                new_occ_raw = unicodedata.normalize("NFKC", tail).strip()
                                new_cleaned_occ = norm_tail if is_indiv else None
                                recovered_tail = True
                                stats["repaired_from_raw_text"] += 1
                # Case 3: Unrecoverable address leak -> merge into address if helpful and clear occupation
                if not recovered_tail:
                    if addr_raw and not re.search(r"[0-9０-９]", addr_raw):
                        new_addr_raw = _merge_split_address(addr_raw, occ_raw or cleaned_occ)
                        if cleaned_addr:
                            new_cleaned_addr = _merge_split_address(cleaned_addr, occ_raw or cleaned_occ)
                    new_occ_raw = None
                    new_cleaned_occ = None
                    stats["cleared_address_leaks"] += 1

            pending_updates.append(
                (new_addr_raw, new_cleaned_addr, new_occ_raw, new_cleaned_occ, new_remarks, int(r["id"]))
            )
            if len(pending_updates) >= batch_size:
                conn.executemany(
                    f"""
                    UPDATE {tbl}
                    SET address_raw = ?,
                        cleaned_address = ?,
                        occupation_raw = ?,
                        cleaned_occupation = ?,
                        remarks = ?
                    WHERE id = ?
                    """,
                    pending_updates,
                )
                conn.commit()
                pending_updates.clear()

        if pending_updates:
            conn.executemany(
                f"""
                UPDATE {tbl}
                SET address_raw = ?,
                    cleaned_address = ?,
                    occupation_raw = ?,
                    cleaned_occupation = ?,
                    remarks = ?
                WHERE id = ?
                """,
                pending_updates,
            )
            conn.commit()

    # Sync entities.occupation for affected entities and any entity still holding an address-like occupation
    if "entities" in existing_tables:
        ent_rows = conn.execute(
            "SELECT entity_id, occupation FROM entities WHERE COALESCE(occupation, '') <> ''"
        ).fetchall()
        cur_ent_occ: Dict[str, str] = {}
        sync_ids: Set[str] = set(affected_entity_ids)
        for er in ent_rows:
            eid = str(er["entity_id"] or "").strip()
            eocc = str(er["occupation"] or "").strip()
            cur_ent_occ[eid] = eocc
            if is_address_like_occupation(eocc):
                sync_ids.add(eid)

        if sync_ids:
            occ_counts: Dict[str, Dict[str, int]] = {}
            for tbl, _cat_col in target_tables:
                if tbl not in existing_tables:
                    continue
                for qr in conn.execute(
                    f"""
                    SELECT entity_id, cleaned_occupation, COUNT(*) AS cnt
                    FROM {tbl}
                    WHERE COALESCE(entity_id, '') <> ''
                      AND COALESCE(cleaned_occupation, '') <> ''
                    GROUP BY entity_id, cleaned_occupation
                    """
                ).fetchall():
                    qeid = str(qr["entity_id"] or "").strip()
                    if qeid not in sync_ids:
                        continue
                    qocc = str(qr["cleaned_occupation"] or "").strip()
                    if not qocc or is_address_like_occupation(qocc):
                        continue
                    bucket = occ_counts.setdefault(qeid, {})
                    bucket[qocc] = bucket.get(qocc, 0) + int(qr["cnt"] or 0)

            ent_updates: List[Tuple[str, str]] = []
            for eid in sorted(sync_ids):
                bucket = occ_counts.get(eid)
                if bucket:
                    best_occ = max(bucket.items(), key=lambda kv: (kv[1], len(kv[0]), kv[0]))[0]
                    if cur_ent_occ.get(eid, "") != best_occ:
                        ent_updates.append((best_occ, eid))
                        stats["entities_updated"] += 1
                elif eid in cur_ent_occ and is_address_like_occupation(cur_ent_occ[eid]):
                    ent_updates.append(("", eid))
                    stats["entities_cleared"] += 1

            for idx in range(0, len(ent_updates), batch_size):
                conn.executemany(
                    "UPDATE entities SET occupation = ? WHERE entity_id = ?",
                    ent_updates[idx : idx + batch_size],
                )
                conn.commit()

    return stats
