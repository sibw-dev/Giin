# -*- coding: utf-8 -*-
"""
scripts/relocate_non_r7_reports.py

Relocate non-R7 (non-2025) political fund report PDFs out of `Reports\\2025\\`
into `Reports\\<YYYY>\\` (optionally renaming leading `2025_` -> `<YYYY>_`, Plan B),
and synchronize `base.db` (`pdf_files`, `base_reports`, `form_01_cover`,
`r7_org_catalog`, detached `file_id` rows) and `batch.db` (`pdf_files`).

Default mode is `--dry-run`. Pass `--execute` to apply changes, or
`--rollback <manifest.json>` to revert a completed run.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.paths import get_default_base_db, get_phase1_refresh_dir

ERA_TO_YEAR: Dict[str, str] = {
    "R1": "2019",
    "R2": "2020",
    "R3": "2021",
    "R4": "2022",
    "R5": "2023",
    "R6": "2024",
    "R8": "2026",
}

COMMIT_BATCH_SIZE = 50
_YEAR_PREFIX_RE = re.compile(r"^2025_")
_NTFS_RETRY_DELAYS = (0.1, 0.3, 0.8, 1.5)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _clear_readonly(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _unlink_with_retry(path: Path) -> None:
    last_err: Optional[Exception] = None
    for delay in (0.0, *_NTFS_RETRY_DELAYS):
        if delay:
            time.sleep(delay)
        try:
            _clear_readonly(path)
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError as exc:
            last_err = exc
    if last_err is not None:
        raise last_err


def _move_with_retry(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_err: Optional[Exception] = None
    for delay in (0.0, *_NTFS_RETRY_DELAYS):
        if delay:
            time.sleep(delay)
        try:
            _clear_readonly(src)
            shutil.move(str(src), str(dst))
            return
        except PermissionError as exc:
            last_err = exc
        except OSError as exc:
            if getattr(exc, "winerror", None) in (5, 32):
                last_err = exc
            else:
                raise
    # Fallback: copy2 + unlink
    shutil.copy2(str(src), str(dst))
    _unlink_with_retry(src)


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp.write_text(text, encoding="utf-8")
    last_err: Optional[Exception] = None
    for delay in (0.0, *_NTFS_RETRY_DELAYS):
        if delay:
            time.sleep(delay)
        try:
            if path.exists():
                _clear_readonly(path)
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last_err = exc
    if last_err is not None:
        raise last_err


def _is_under_2025_dir(file_path: str, reports_2025: Path) -> bool:
    norm = file_path.replace("/", "\\").lower()
    target = str(reports_2025).replace("/", "\\").rstrip("\\").lower() + "\\"
    return norm.startswith(target)


def compute_destination_path(
    src_path: Path,
    fiscal_year: str,
    reports_root: Path,
    rename_prefix: bool,
) -> Path:
    if fiscal_year not in ERA_TO_YEAR:
        raise ValueError(f"Unsupported non-R7 fiscal_year: {fiscal_year!r}")
    yyyy = ERA_TO_YEAR[fiscal_year]
    new_name = _YEAR_PREFIX_RE.sub(f"{yyyy}_", src_path.name) if rename_prefix else src_path.name
    return reports_root / yyyy / new_name


def _open_sqlite(db_path: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30.0)
    else:
        conn = sqlite3.connect(str(db_path), timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> List[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]


def _file_id_tables_for_detach(conn: sqlite3.Connection) -> List[Tuple[str, bool]]:
    """Return list of (table_name, has_report_uid) for tables holding file_id rows to detach."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    result: List[Tuple[str, bool]] = []
    for (name,) in rows:
        if name == "pdf_files":
            continue
        if name.startswith("core_"):
            # Stage 4 rebuilds core_* tables; skip here
            continue
        cols = set(_table_columns(conn, name))
        if "file_id" in cols:
            result.append((name, "report_uid" in cols))
    return result


def collect_plan_items(
    *,
    reports_root: Path,
    base_db: Path,
    detached_json: Optional[Path],
    extra_manifest: Optional[Path],
    rename_prefix: bool,
) -> List[Dict[str, Any]]:
    reports_2025 = reports_root / "2025"
    items_by_src: Dict[str, Dict[str, Any]] = {}

    bconn = _open_sqlite(base_db, readonly=True)
    try:
        # Bucket 1: already non-R7 in base.db
        b1_rows = bconn.execute(
            """
            SELECT br.report_uid, br.fiscal_year, pf.file_id, pf.file_path
            FROM pdf_files pf
            JOIN base_reports br ON br.report_uid = pf.report_uid
            WHERE br.fiscal_year != 'R7'
            ORDER BY br.fiscal_year, pf.file_id
            """
        ).fetchall()
        for uid, fy, fid, fpath in b1_rows:
            if not _is_under_2025_dir(fpath, reports_2025):
                continue
            if fy not in ERA_TO_YEAR:
                continue
            src = Path(fpath)
            dst = compute_destination_path(src, fy, reports_root, rename_prefix)
            key = str(src).replace("/", "\\").lower()
            items_by_src[key] = {
                "bucket": "bucket1_base_non_r7",
                "mode": "move_only",
                "report_uid": int(uid),
                "file_id": int(fid),
                "fiscal_year": str(fy),
                "old_fiscal_year": str(fy),
                "src_path": str(src),
                "dst_path": str(dst),
                "old_name": src.name,
                "new_name": dst.name,
                "reason": "base_reports.fiscal_year!=R7",
            }

        # Bucket 3: explicit visual-verified overrides (reclassify or detach_file)
        if extra_manifest is not None and extra_manifest.exists():
            extras = json.loads(extra_manifest.read_text(encoding="utf-8"))
            for entry in extras:
                uid = int(entry["report_uid"])
                fid = int(entry["file_id"])
                fy = str(entry["fiscal_year"]).strip()
                mode = str(entry.get("mode", "reclassify")).strip()
                if mode not in ("reclassify", "detach_file"):
                    raise ValueError(f"Unsupported extra-manifest mode: {mode!r}")
                if fy not in ERA_TO_YEAR:
                    raise ValueError(f"Unsupported extra-manifest fiscal_year: {fy!r}")
                row = bconn.execute(
                    """
                    SELECT br.fiscal_year, pf.file_path
                    FROM pdf_files pf
                    JOIN base_reports br ON br.report_uid = pf.report_uid
                    WHERE pf.report_uid = ? AND pf.file_id = ?
                    """,
                    (uid, fid),
                ).fetchone()
                if row is None:
                    continue
                old_fy, fpath = row
                if not _is_under_2025_dir(fpath, reports_2025):
                    continue
                src = Path(fpath)
                dst = compute_destination_path(src, fy, reports_root, rename_prefix)
                key = str(src).replace("/", "\\").lower()
                item: Dict[str, Any] = {
                    "bucket": "bucket3_extra_verified",
                    "mode": mode,
                    "report_uid": uid,
                    "file_id": fid,
                    "fiscal_year": fy,
                    "old_fiscal_year": str(old_fy),
                    "src_path": str(src),
                    "dst_path": str(dst),
                    "old_name": src.name,
                    "new_name": dst.name,
                    "reason": str(entry.get("reason", "extra_manifest")),
                }
                if "catalog_sample_pdf_name" in entry:
                    item["catalog_sample_pdf_name"] = str(entry["catalog_sample_pdf_name"])
                if "catalog_pdf_count" in entry:
                    item["catalog_pdf_count"] = int(entry["catalog_pdf_count"])
                items_by_src[key] = item
    finally:
        bconn.close()

    # Bucket 2: Drop 224 detached cross-year files still sitting on disk in Reports\2025\
    if detached_json is not None and detached_json.exists():
        detached = json.loads(detached_json.read_text(encoding="utf-8"))
        for entry in detached:
            fpath = str(entry.get("file_path") or "")
            fy = str(entry.get("printed_year") or "").strip()
            if not fpath or fy not in ERA_TO_YEAR:
                continue
            if not _is_under_2025_dir(fpath, reports_2025):
                continue
            src = Path(fpath)
            if not src.exists():
                continue
            key = str(src).replace("/", "\\").lower()
            if key in items_by_src:
                continue
            dst = compute_destination_path(src, fy, reports_root, rename_prefix)
            items_by_src[key] = {
                "bucket": "bucket2_detached_cross_year",
                "mode": "detached_move_only",
                "report_uid": int(entry["report_uid"]) if entry.get("report_uid") is not None else None,
                "file_id": int(entry["file_id"]) if entry.get("file_id") is not None else None,
                "fiscal_year": fy,
                "old_fiscal_year": fy,
                "src_path": str(src),
                "dst_path": str(dst),
                "old_name": src.name,
                "new_name": dst.name,
                "reason": str(entry.get("decision") or "detached_cross_year"),
            }

    return list(items_by_src.values())


def _inspect_collisions(
    items: List[Dict[str, Any]],
    base_db: Path,
    batch_db: Optional[Path],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    stats = Counter()
    dst_targets_seen: Dict[str, str] = {}
    planned_src_keys = {i["src_path"].replace("/", "\\").lower() for i in items}

    existing_base_paths: set[str] = set()
    bconn = _open_sqlite(base_db, readonly=True)
    try:
        for (fp,) in bconn.execute("SELECT file_path FROM pdf_files").fetchall():
            k = fp.replace("/", "\\").lower()
            if k not in planned_src_keys:
                existing_base_paths.add(k)
    finally:
        bconn.close()

    existing_batch_paths: set[str] = set()
    if batch_db is not None and batch_db.exists():
        cconn = _open_sqlite(batch_db, readonly=True)
        try:
            if _table_exists(cconn, "pdf_files"):
                for (fp,) in cconn.execute("SELECT file_path FROM pdf_files").fetchall():
                    k = fp.replace("/", "\\").lower()
                    if k not in planned_src_keys:
                        existing_batch_paths.add(k)
        finally:
            cconn.close()

    evaluated: List[Dict[str, Any]] = []
    for item in items:
        rec = dict(item)
        src = Path(rec["src_path"])
        dst = Path(rec["dst_path"])
        dst_key = str(dst).replace("/", "\\").lower()

        if not src.exists():
            rec["status"] = "missing_src"
            stats["missing_src"] += 1
            evaluated.append(rec)
            continue

        if dst_key in dst_targets_seen:
            rec["status"] = "skip_batch_dup_dst"
            rec["conflict_with"] = dst_targets_seen[dst_key]
            stats["skip_batch_dup_dst"] += 1
            evaluated.append(rec)
            continue

        if dst_key in existing_base_paths or dst_key in existing_batch_paths:
            rec["status"] = "skip_db_unique_collision"
            stats["skip_db_unique_collision"] += 1
            evaluated.append(rec)
            continue

        if dst.exists():
            src_hash = sha256_file(src)
            dst_hash = sha256_file(dst)
            rec["src_sha256"] = src_hash
            rec["dst_sha256"] = dst_hash
            if src_hash == dst_hash:
                rec["status"] = "dedup_delete_src"
                stats["dedup_delete_src"] += 1
                dst_targets_seen[dst_key] = rec["src_path"]
            else:
                rec["status"] = "skip_disk_collision"
                stats["skip_disk_collision"] += 1
        else:
            rec["status"] = "move"
            stats["move"] += 1
            dst_targets_seen[dst_key] = rec["src_path"]

        evaluated.append(rec)
    return evaluated, dict(stats)


def execute_relocation(
    *,
    reports_root: Path,
    base_db: Path,
    batch_db: Optional[Path],
    detached_json: Optional[Path],
    extra_manifest: Optional[Path],
    rename_prefix: bool,
    execute: bool,
    manifest_dir: Path,
) -> Dict[str, Any]:
    raw_items = collect_plan_items(
        reports_root=reports_root,
        base_db=base_db,
        detached_json=detached_json,
        extra_manifest=extra_manifest,
        rename_prefix=rename_prefix,
    )
    items, collision_stats = _inspect_collisions(raw_items, base_db, batch_db)

    by_bucket = Counter(i["bucket"] for i in items)
    by_year = Counter(i["fiscal_year"] for i in items)
    by_mode = Counter(i["mode"] for i in items)

    summary: Dict[str, Any] = {
        "execute": execute,
        "rename_prefix": rename_prefix,
        "total_items": len(items),
        "by_bucket": dict(sorted(by_bucket.items())),
        "by_year": dict(sorted(by_year.items())),
        "by_mode": dict(sorted(by_mode.items())),
        "collision_stats": collision_stats,
        "moved_count": 0,
        "dedup_count": 0,
        "skipped_count": 0,
        "base_pdf_updated": 0,
        "base_reports_reclassified": 0,
        "form_01_cover_reclassified": 0,
        "detached_files_count": 0,
        "catalog_rows_updated": 0,
        "batch_pdf_updated": 0,
        "manifest_path": None,
    }

    actionable = [i for i in items if i["status"] in ("move", "dedup_delete_src")]
    skipped = [i for i in items if i["status"] not in ("move", "dedup_delete_src")]
    summary["skipped_count"] = len(skipped)

    if not execute:
        return summary

    # 1. Execute filesystem operations first, recording exact hashes and completed moves
    completed: List[Dict[str, Any]] = []
    for item in actionable:
        rec = dict(item)
        src = Path(rec["src_path"])
        dst = Path(rec["dst_path"])
        if rec["status"] == "move":
            rec["sha256"] = sha256_file(src)
            _move_with_retry(src, dst)
            summary["moved_count"] += 1
        elif rec["status"] == "dedup_delete_src":
            rec["sha256"] = rec.get("src_sha256") or sha256_file(src)
            _unlink_with_retry(src)
            summary["dedup_count"] += 1
        completed.append(rec)

    manifest: Dict[str, Any] = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "reports_root": str(reports_root),
        "base_db": str(base_db),
        "batch_db": str(batch_db) if batch_db is not None else None,
        "rename_prefix": rename_prefix,
        "files": completed,
        "skipped": skipped,
        "base_db_changes": {
            "pdf_files_updated": [],
            "base_reports_updated": [],
            "form_01_cover_updated": [],
            "detached_rows": [],
            "r7_org_catalog_updated": [],
        },
        "batch_db_changes": {
            "pdf_files_updated": [],
        },
    }

    # 2. Update base.db in 50-row chunks (WAL mode)
    bconn = _open_sqlite(base_db, readonly=False)
    try:
        detach_tables = _file_id_tables_for_detach(bconn)
        has_catalog = _table_exists(bconn, "r7_org_catalog")
        has_form01 = _table_exists(bconn, "form_01_cover")

        for start in range(0, len(completed), COMMIT_BATCH_SIZE):
            chunk = completed[start : start + COMMIT_BATCH_SIZE]
            bconn.execute("BEGIN")
            try:
                for rec in chunk:
                    mode = rec["mode"]
                    uid = rec.get("report_uid")
                    fid = rec.get("file_id")
                    old_path = rec["src_path"]
                    new_path = rec["dst_path"]
                    old_name = rec["old_name"]
                    new_name = rec["new_name"]
                    new_fy = rec["fiscal_year"]

                    if mode in ("move_only", "reclassify"):
                        cur = bconn.execute(
                            "SELECT file_id, file_path FROM pdf_files WHERE file_id = ?",
                            (fid,),
                        ).fetchone()
                        if cur is not None and cur[1] != new_path:
                            bconn.execute(
                                "UPDATE pdf_files SET file_path = ? WHERE file_id = ?",
                                (new_path, fid),
                            )
                            manifest["base_db_changes"]["pdf_files_updated"].append(
                                {"file_id": cur[0], "old_path": cur[1], "new_path": new_path}
                            )
                            summary["base_pdf_updated"] += 1

                    if mode == "reclassify":
                        br_cur = bconn.execute(
                            "SELECT fiscal_year FROM base_reports WHERE report_uid = ?",
                            (uid,),
                        ).fetchone()
                        if br_cur is not None and br_cur[0] != new_fy:
                            bconn.execute(
                                "UPDATE base_reports SET fiscal_year = ? WHERE report_uid = ?",
                                (new_fy, uid),
                            )
                            manifest["base_db_changes"]["base_reports_updated"].append(
                                {"report_uid": uid, "old_fiscal_year": br_cur[0], "new_fiscal_year": new_fy}
                            )
                            summary["base_reports_reclassified"] += 1

                        if has_form01:
                            f1_rows = bconn.execute(
                                "SELECT id, fiscal_year FROM form_01_cover WHERE report_uid = ?",
                                (uid,),
                            ).fetchall()
                            for f1_id, f1_old_fy in f1_rows:
                                if f1_old_fy != new_fy:
                                    bconn.execute(
                                        "UPDATE form_01_cover SET fiscal_year = ? WHERE id = ?",
                                        (new_fy, f1_id),
                                    )
                                    manifest["base_db_changes"]["form_01_cover_updated"].append(
                                        {"id": f1_id, "old_fiscal_year": f1_old_fy, "new_fiscal_year": new_fy}
                                    )
                                    summary["form_01_cover_reclassified"] += 1

                    if mode == "detach_file":
                        detached_entry: Dict[str, Any] = {
                            "report_uid": uid,
                            "file_id": fid,
                            "tables": {},
                        }
                        for tbl, has_uid in detach_tables:
                            cols = _table_columns(bconn, tbl)
                            col_list = ", ".join(f'"{c}"' for c in cols)
                            if has_uid:
                                rows = bconn.execute(
                                    f'SELECT {col_list} FROM "{tbl}" WHERE report_uid = ? AND file_id = ?',
                                    (uid, fid),
                                ).fetchall()
                                if rows:
                                    bconn.execute(
                                        f'DELETE FROM "{tbl}" WHERE report_uid = ? AND file_id = ?',
                                        (uid, fid),
                                    )
                            else:
                                rows = bconn.execute(
                                    f'SELECT {col_list} FROM "{tbl}" WHERE file_id = ?',
                                    (fid,),
                                ).fetchall()
                                if rows:
                                    bconn.execute(
                                        f'DELETE FROM "{tbl}" WHERE file_id = ?',
                                        (fid,),
                                    )
                            if rows:
                                detached_entry["tables"][tbl] = {
                                    "columns": cols,
                                    "rows": [list(r) for r in rows],
                                }

                        pf_cols = _table_columns(bconn, "pdf_files")
                        pf_col_list = ", ".join(f'"{c}"' for c in pf_cols)
                        pf_rows = bconn.execute(
                            f'SELECT {pf_col_list} FROM pdf_files WHERE report_uid = ? AND file_id = ?',
                            (uid, fid),
                        ).fetchall()
                        if pf_rows:
                            bconn.execute(
                                "DELETE FROM pdf_files WHERE report_uid = ? AND file_id = ?",
                                (uid, fid),
                            )
                            detached_entry["tables"]["pdf_files"] = {
                                "columns": pf_cols,
                                "rows": [list(r) for r in pf_rows],
                            }
                        manifest["base_db_changes"]["detached_rows"].append(detached_entry)
                        summary["detached_files_count"] += 1

                    # Sync r7_org_catalog
                    if has_catalog:
                        if "catalog_sample_pdf_name" in rec or "catalog_pdf_count" in rec:
                            cat_rows = bconn.execute(
                                """
                                SELECT fiscal_year, org_key, sample_pdf_name, pdf_count
                                FROM r7_org_catalog
                                WHERE report_uid = ?
                                """,
                                (uid,),
                            ).fetchall()
                            for c_fy, c_key, c_name, c_cnt in cat_rows:
                                target_name = rec.get("catalog_sample_pdf_name", c_name)
                                target_cnt = rec.get("catalog_pdf_count", c_cnt)
                                if target_name != c_name or target_cnt != c_cnt:
                                    bconn.execute(
                                        """
                                        UPDATE r7_org_catalog
                                        SET sample_pdf_name = ?, pdf_count = ?
                                        WHERE fiscal_year = ? AND org_key = ?
                                        """,
                                        (target_name, target_cnt, c_fy, c_key),
                                    )
                                    manifest["base_db_changes"]["r7_org_catalog_updated"].append(
                                        {
                                            "fiscal_year": c_fy,
                                            "org_key": c_key,
                                            "old_sample_pdf_name": c_name,
                                            "new_sample_pdf_name": target_name,
                                            "old_pdf_count": c_cnt,
                                            "new_pdf_count": target_cnt,
                                        }
                                    )
                                    summary["catalog_rows_updated"] += 1
                        elif rename_prefix and old_name != new_name:
                            cat_rows = bconn.execute(
                                """
                                SELECT fiscal_year, org_key, sample_pdf_name, pdf_count
                                FROM r7_org_catalog
                                WHERE LOWER(sample_pdf_name) = LOWER(?)
                                """,
                                (old_name,),
                            ).fetchall()
                            for c_fy, c_key, c_name, c_cnt in cat_rows:
                                bconn.execute(
                                    """
                                    UPDATE r7_org_catalog
                                    SET sample_pdf_name = ?
                                    WHERE fiscal_year = ? AND org_key = ?
                                    """,
                                    (new_name, c_fy, c_key),
                                )
                                manifest["base_db_changes"]["r7_org_catalog_updated"].append(
                                    {
                                        "fiscal_year": c_fy,
                                        "org_key": c_key,
                                        "old_sample_pdf_name": c_name,
                                        "new_sample_pdf_name": new_name,
                                        "old_pdf_count": c_cnt,
                                        "new_pdf_count": c_cnt,
                                    }
                                )
                                summary["catalog_rows_updated"] += 1
                bconn.commit()
            except Exception:
                bconn.rollback()
                raise
    finally:
        bconn.close()

    # 3. Update batch.db.pdf_files in 50-row chunks (WAL mode)
    if batch_db is not None and batch_db.exists():
        cconn = _open_sqlite(batch_db, readonly=False)
        try:
            if _table_exists(cconn, "pdf_files"):
                for start in range(0, len(completed), COMMIT_BATCH_SIZE):
                    chunk = completed[start : start + COMMIT_BATCH_SIZE]
                    cconn.execute("BEGIN")
                    try:
                        for rec in chunk:
                            old_path = rec["src_path"]
                            new_path = rec["dst_path"]
                            matches = cconn.execute(
                                "SELECT file_id, file_path FROM pdf_files WHERE LOWER(REPLACE(file_path, '/', '\\')) = LOWER(REPLACE(?, '/', '\\'))",
                                (old_path,),
                            ).fetchall()
                            for m_fid, m_old in matches:
                                if m_old != new_path:
                                    cconn.execute(
                                        "UPDATE pdf_files SET file_path = ? WHERE file_id = ?",
                                        (new_path, m_fid),
                                    )
                                    manifest["batch_db_changes"]["pdf_files_updated"].append(
                                        {"file_id": m_fid, "old_path": m_old, "new_path": new_path}
                                    )
                                    summary["batch_pdf_updated"] += 1
                        cconn.commit()
                    except Exception:
                        cconn.rollback()
                        raise
        finally:
            cconn.close()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    manifest_path = manifest_dir / f"relocate_non_r7_manifest_{ts}.json"
    _atomic_write_json(manifest_path, manifest)
    summary["manifest_path"] = str(manifest_path)
    return summary


def rollback_relocation(manifest_path: Path) -> Dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_db = Path(manifest["base_db"])
    batch_db_str = manifest.get("batch_db")
    batch_db = Path(batch_db_str) if batch_db_str else None

    stats = {
        "files_restored": 0,
        "base_pdf_restored": 0,
        "base_reports_restored": 0,
        "form_01_cover_restored": 0,
        "detached_rows_restored": 0,
        "catalog_rows_restored": 0,
        "batch_pdf_restored": 0,
    }

    # 1. Restore files in reverse order
    for rec in reversed(manifest.get("files", [])):
        src = Path(rec["src_path"])
        dst = Path(rec["dst_path"])
        if rec["status"] == "move":
            if dst.exists() and not src.exists():
                _move_with_retry(dst, src)
                stats["files_restored"] += 1
        elif rec["status"] == "dedup_delete_src":
            if dst.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(dst), str(src))
                stats["files_restored"] += 1

    # 2. Restore base.db
    changes = manifest.get("base_db_changes", {})
    bconn = _open_sqlite(base_db, readonly=False)
    try:
        bconn.execute("BEGIN")
        try:
            for row in reversed(changes.get("r7_org_catalog_updated", [])):
                bconn.execute(
                    """
                    UPDATE r7_org_catalog
                    SET sample_pdf_name = ?, pdf_count = ?
                    WHERE fiscal_year = ? AND org_key = ?
                    """,
                    (
                        row["old_sample_pdf_name"],
                        row["old_pdf_count"],
                        row["fiscal_year"],
                        row["org_key"],
                    ),
                )
                stats["catalog_rows_restored"] += 1

            for entry in reversed(changes.get("detached_rows", [])):
                # Restore pdf_files first to satisfy FK constraints if enabled
                tbl_map = dict(entry.get("tables", {}))
                ordered = (["pdf_files"] if "pdf_files" in tbl_map else []) + [
                    k for k in tbl_map.keys() if k != "pdf_files"
                ]
                for tbl in ordered:
                    payload = tbl_map[tbl]
                    cols = payload["columns"]
                    col_list = ", ".join(f'"{c}"' for c in cols)
                    placeholders = ", ".join(["?"] * len(cols))
                    for vals in payload["rows"]:
                        bconn.execute(
                            f'INSERT OR REPLACE INTO "{tbl}" ({col_list}) VALUES ({placeholders})',
                            vals,
                        )
                        stats["detached_rows_restored"] += 1

            for row in reversed(changes.get("form_01_cover_updated", [])):
                bconn.execute(
                    "UPDATE form_01_cover SET fiscal_year = ? WHERE id = ?",
                    (row["old_fiscal_year"], row["id"]),
                )
                stats["form_01_cover_restored"] += 1

            for row in reversed(changes.get("base_reports_updated", [])):
                bconn.execute(
                    "UPDATE base_reports SET fiscal_year = ? WHERE report_uid = ?",
                    (row["old_fiscal_year"], row["report_uid"]),
                )
                stats["base_reports_restored"] += 1

            for row in reversed(changes.get("pdf_files_updated", [])):
                bconn.execute(
                    "UPDATE pdf_files SET file_path = ? WHERE file_id = ?",
                    (row["old_path"], row["file_id"]),
                )
                stats["base_pdf_restored"] += 1

            bconn.commit()
        except Exception:
            bconn.rollback()
            raise
    finally:
        bconn.close()

    # 3. Restore batch.db
    if batch_db is not None and batch_db.exists():
        bchanges = manifest.get("batch_db_changes", {})
        cconn = _open_sqlite(batch_db, readonly=False)
        try:
            cconn.execute("BEGIN")
            try:
                for row in reversed(bchanges.get("pdf_files_updated", [])):
                    cconn.execute(
                        "UPDATE pdf_files SET file_path = ? WHERE file_id = ?",
                        (row["old_path"], row["file_id"]),
                    )
                    stats["batch_pdf_restored"] += 1
                cconn.commit()
            except Exception:
                cconn.rollback()
                raise
        finally:
            cconn.close()

    return stats


def _build_parser() -> argparse.ArgumentParser:
    pdir = get_phase1_refresh_dir()
    parser = argparse.ArgumentParser(
        description="Relocate non-R7 PDFs from Reports\\2025 to Reports\\YYYY and sync base.db/batch.db."
    )
    parser.add_argument("--reports-root", type=Path, default=REPO_ROOT / "Reports")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=pdir / "batch.db")
    parser.add_argument(
        "--detached-json",
        type=Path,
        default=pdir / "drop224_visual" / "detached_cross_year_files.json",
    )
    parser.add_argument("--extra-manifest", type=Path, default=None)
    parser.add_argument("--manifest-dir", type=Path, default=pdir)
    parser.add_argument(
        "--no-rename-prefix",
        action="store_true",
        help="Keep original filename prefix (2025_...) instead of renaming to YYYY_...",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually move files and update DBs (default is dry-run).",
    )
    parser.add_argument(
        "--rollback",
        type=Path,
        default=None,
        help="Rollback changes recorded in the specified manifest JSON.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.rollback is not None:
        stats = rollback_relocation(args.rollback)
        print(json.dumps({"mode": "rollback", "stats": stats}, ensure_ascii=False, indent=2))
        return 0

    summary = execute_relocation(
        reports_root=args.reports_root,
        base_db=args.base_db,
        batch_db=args.batch_db,
        detached_json=args.detached_json,
        extra_manifest=args.extra_manifest,
        rename_prefix=not args.no_rename_prefix,
        execute=args.execute,
        manifest_dir=args.manifest_dir,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
