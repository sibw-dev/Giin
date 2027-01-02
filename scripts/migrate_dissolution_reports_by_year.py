# -*- coding: utf-8 -*-
"""
scripts/migrate_dissolution_reports_by_year.py

Migrate PDF files from:
  - Reports/2025_dissolution
  - Reports/2025_dissolution_drop202
  - Reports/2025_drop228_b1
into:
  - Reports/{YYYY}/          (政治資金収支報告書)
  - Reports/shito/{YYYY}/    (政党交付金使途等報告書)

where YYYY = 2018 + N for 令和N年分, renaming the leading `^\d{4}_` prefix to `{YYYY}_`.
Reuses scoring/cleanup helpers from scripts/consolidate_pdf_storage.py and IO helpers
from pipeline/io_utils.py.

Safety:
- Defaults to --dry-run (non-destructive); pass --apply to execute moves & DB remaps.
- Deterministic-First classification (NO guessing from multi-year titles/URLs).
- Fails fast on unresolved/conflicting years (unless --allow-partial) and on
  same-filename / different-SHA-256 collisions.
- WAL mode, timeout=30.0, 50-row batched commits, and post-apply DB + filesystem audits.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.io_utils import (
    atomic_write_json,
    configure_utf8_stdio,
    sha256_file,
    table_exists,
    write_two_row_csv,
)
from pipeline.paths import (
    get_default_base_db,
    get_default_batch_db,
    get_phase1_refresh_dir,
)
from scripts.consolidate_pdf_storage import (
    _base_row_score,
    _batch_row_score,
    _delete_base_loser_report,
    _norm_key,
    _table_has_column,
)

configure_utf8_stdio()

DEFAULT_SOURCE_DIRS: Tuple[str, ...] = (
    "2025_dissolution",
    "2025_dissolution_drop202",
    "2025_drop228_b1",
)
DEFAULT_EXTRA_BATCH_DB_NAMES: Tuple[str, ...] = (
    "batch_dissolution_r7_drop202.db",
    "batch_drop205_dissolution.db",
    "drop228_b1_batch.db",
)

PLAN_CSV_COLUMNS: List[Tuple[str, str]] = [
    ("source_dir", "元フォルダ"),
    ("old_name", "元ファイル名"),
    ("old_path", "元パス"),
    ("sha256", "SHA256"),
    ("doc_kind", "種別(shushi/shito)"),
    ("reiwa_year", "令和年"),
    ("yyyy", "西暦フォルダ"),
    ("year_source", "判定根拠"),
    ("action", "処理区分"),
    ("new_name", "新ファイル名"),
    ("dst_path", "移動先パス"),
    ("survivor_path", "重複代表パス"),
    ("needs_review", "要確認"),
    ("review_reason", "要確認理由"),
    ("cover_snippet", "表紙テキスト抜粋"),
]

_KANJI_DIGIT_MAP: Dict[str, int] = {
    "元": 1,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "１": 1,
    "２": 2,
    "３": 3,
    "４": 4,
    "５": 5,
    "６": 6,
    "７": 7,
    "８": 8,
    "９": 9,
}

_REIWA_NEN_BUN_RE = re.compile(r"令\s*和\s*([元1-9１-９一二三四五六七八九])\s*年\s*分")
_REIWA_DISS_DATE_RE = re.compile(
    r"令\s*和\s*([元1-9１-９一二三四五六七八九])\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*(?:解散|廃止)"
)
_REIWA_COVER_LOOSE_RE = re.compile(r"令\s*和\s*([元1-9１-９一二三四五六七八九])\s*年\s*[\(（]?\s*分")
_REIWA_FY_CODE_RE = re.compile(r"^(?:R0?([1-9])|令\s*和\s*([元1-9１-９一二三四五六七八九])\s*年(?:分)?)$", re.IGNORECASE)
_SHITO_META_RE = re.compile(r"(?:/SK202|/KSS-|政党交付金使途)", re.IGNORECASE)
_SHITO_COVER_RE = re.compile(r"(?:第\s*[8８]\s*号\s*[様樣]\s*式|政党交付金使途|使途等報告書)")
_LEADING_YEAR_RE = re.compile(r"^\d{4}_")
_SD_PREFIX_RE = re.compile(r"_SD\d{8}_\d+_", re.IGNORECASE)
_SURPLUS_SUFFIX_RE = re.compile(r"(?:_unnamed|_\d+|_r\d+-\d+|_\d+_\d+)$")


def _reiwa_token_to_int(tok: str) -> Optional[int]:
    t = tok.strip()
    if t.isdigit():
        val = int(t)
        return val if 1 <= val <= 9 else None
    return _KANJI_DIGIT_MAP.get(t)


def parse_reiwa_from_cover_text(text: str) -> Optional[int]:
    """Extract explicit Reiwa fiscal year (1..9) from cover OCR / embedded text.

    Rejects garbled noise such as `その R 1.` or `第17条`.
    """
    if not text:
        return None
    normalized = text.replace("\u3000", " ")
    for pat in (_REIWA_NEN_BUN_RE, _REIWA_COVER_LOOSE_RE, _REIWA_DISS_DATE_RE):
        matches = {_reiwa_token_to_int(m.group(1)) for m in pat.finditer(normalized)}
        matches.discard(None)
        if len(matches) == 1:
            return next(iter(matches))
        if len(matches) > 1:
            # Prefer explicit 令和N年分 when multiple dates appear
            if pat is _REIWA_NEN_BUN_RE:
                return None
    # Also accept `令和N年` ONLY when accompanied by `収支報告書` or `政治資金` in same snippet
    if re.search(r"(?:収支報告書|使途等報告書|政治資金)", normalized):
        m_all = {
            _reiwa_token_to_int(m.group(1))
            for m in re.finditer(r"令\s*和\s*([元1-9１-９一二三四五六七八九])\s*年(?!\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*(?:提出|公表|受付))", normalized)
        }
        m_all.discard(None)
        if len(m_all) == 1:
            return next(iter(m_all))
    return None


def parse_reiwa_from_fy_code(fy_val: Any) -> Optional[int]:
    """Parse structured form_01_cover.fiscal_year value (e.g. 'R7', '令和7年')."""
    if fy_val is None:
        return None
    s = str(fy_val).strip()
    if not s:
        return None
    m = _REIWA_FY_CODE_RE.fullmatch(s)
    if not m:
        return None
    if m.group(1):
        val = int(m.group(1))
        return val if 1 <= val <= 9 else None
    if m.group(2):
        return _reiwa_token_to_int(m.group(2))
    return None


def parse_single_reiwa_from_manifest(page_title: str, link_text: str) -> Optional[int]:
    """Return Reiwa year ONLY when manifest title/link_text unambiguously states one 令和N年分."""
    combined = f"{page_title or ''} {link_text or ''}"
    yrs = {_reiwa_token_to_int(m.group(1)) for m in _REIWA_NEN_BUN_RE.finditer(combined)}
    yrs.discard(None)
    if len(yrs) == 1:
        return next(iter(yrs))
    return None


def detect_doc_kind(cover_text: str, page_title: str, pdf_url: str, link_text: str = "") -> str:
    """Return 'shito' for 政党交付金使途等報告書 (第8号様式 / SK*), else 'shushi'."""
    if _SHITO_META_RE.search(f"{page_title or ''} {pdf_url or ''} {link_text or ''}"):
        return "shito"
    if _SHITO_COVER_RE.search(cover_text or ""):
        return "shito"
    return "shushi"


def rename_with_year(old_name: str, yyyy: int) -> str:
    """Replace leading YYYY_ prefix with target `{yyyy}_`."""
    if _LEADING_YEAR_RE.match(old_name):
        return _LEADING_YEAR_RE.sub(f"{yyyy}_", old_name, count=1)
    return f"{yyyy}_{old_name}"


def destination_path_for(reports_root: Path, old_name: str, reiwa_year: int, doc_kind: str) -> Path:
    yyyy = 2018 + int(reiwa_year)
    new_name = rename_with_year(old_name, yyyy)
    if doc_kind == "shito":
        return reports_root / "shito" / str(yyyy) / new_name
    return reports_root / str(yyyy) / new_name


def _pick_migration_survivor(
    group: Sequence[Dict[str, Any]],
    *,
    base_norms: Set[str],
    batch_norms: Set[str],
) -> Dict[str, Any]:
    """Choose 1 survivor among identical-SHA-256 records.

    Priority:
      0. Already residing under Reports/{YYYY}/ or Reports/shito/{YYYY}/ (external)
      1. Referenced in base.db
      2. Referenced in batch.db
      3. No SDxxxxxxxx_NN_ prefix
      4. No surplus suffix
      5. Shorter filename, then lexical path
    """
    def _rank(rec: Dict[str, Any]) -> Tuple[int, int, int, int, int, int, str]:
        nk = rec["old_norm"]
        nm = rec["old_name"]
        return (
            0 if rec.get("is_external") else 1,
            0 if nk in base_norms else 1,
            0 if nk in batch_norms else 1,
            1 if _SD_PREFIX_RE.search(nm) else 0,
            1 if _SURPLUS_SUFFIX_RE.search(Path(nm).stem) else 0,
            len(nm),
            str(rec["old_path"]),
        )

    return sorted(group, key=_rank)[0]


def _load_manifests(phase1_dir: Path) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    by_norm: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}
    if not phase1_dir.is_dir():
        return by_norm, by_name
    for mf in sorted(phase1_dir.glob("*dissolution*.json")):
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = data.get("downloaded") if isinstance(data, dict) else None
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            for pk in ("local_path", "saved_path", "file_path", "pdf_path", "dest_path"):
                val = it.get(pk)
                if val:
                    sval = str(val)
                    by_norm[_norm_key(sval)] = it
                    by_name[os.path.basename(sval)] = it
            for fk in ("filename", "local_filename", "file_name"):
                val = it.get(fk)
                if val:
                    by_name[str(val)] = it
    return by_norm, by_name


def _load_base_info(
    base_db: Path,
    source_dir_names: Sequence[str],
    all_hashes: Set[str],
) -> Tuple[Dict[str, Dict[str, Any]], Set[str], Dict[str, List[str]]]:
    """Return (info_by_norm, base_norms, existing_paths_by_hash)."""
    info_by_norm: Dict[str, Dict[str, Any]] = {}
    base_norms: Set[str] = set()
    external_by_hash: Dict[str, List[str]] = defaultdict(list)
    if not base_db.exists():
        return info_by_norm, base_norms, external_by_hash

    conn = sqlite3.connect(f"file:{base_db.resolve()}?mode=ro", uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        where_sql = " OR ".join("pf.file_path LIKE ?" for _ in source_dir_names)
        like_args = [f"%{d}%" for d in source_dir_names]
        has_f1 = table_exists(conn, "form_01_cover")
        has_cr = _table_has_column(conn, "core_reports", "fiscal_year")
        f1_join = "LEFT JOIN form_01_cover f1 ON f1.file_id = pf.file_id" if has_f1 else ""
        cr_join = "LEFT JOIN core_reports cr ON cr.report_uid = pf.report_uid" if has_cr else ""
        f1_cols = (
            "f1.fiscal_year AS f1_fy, f1.raw_text AS f1_raw"
            if has_f1
            else "NULL AS f1_fy, NULL AS f1_raw"
        )
        cr_cols = "cr.fiscal_year AS cr_fy" if has_cr else "NULL AS cr_fy"
        sql = f"""
            SELECT pf.file_id, pf.report_uid, pf.file_path, pf.file_hash, pf.source_pdf_url,
                   {f1_cols}, {cr_cols}
            FROM pdf_files pf
            {f1_join}
            {cr_join}
            WHERE {where_sql}
        """
        for r in conn.execute(sql, like_args).fetchall():
            fp = str(r["file_path"] or "")
            if not fp:
                continue
            nk = _norm_key(fp)
            base_norms.add(nk)
            info_by_norm[nk] = dict(r)

        hash_list = sorted(all_hashes)
        for i in range(0, len(hash_list), 400):
            chunk = hash_list[i : i + 400]
            ph = ",".join("?" for _ in chunk)
            for r in conn.execute(
                f"SELECT file_path, file_hash FROM pdf_files WHERE file_hash IN ({ph})",
                chunk,
            ).fetchall():
                fp = str(r["file_path"] or "")
                fh = str(r["file_hash"] or "")
                if not fp or not fh:
                    continue
                if any(d in fp for d in source_dir_names):
                    continue
                if Path(fp).is_file():
                    external_by_hash[fh].append(fp)
    finally:
        conn.close()
    return info_by_norm, base_norms, external_by_hash


def _load_batch_cover_info(
    batch_dbs: Sequence[Path],
    source_dir_names: Sequence[str],
    all_hashes: Set[str],
) -> Tuple[Dict[str, Dict[str, Any]], Set[str], Dict[str, List[str]]]:
    """Return (cover_by_norm, primary_batch_norms, external_paths_by_hash)."""
    cover_by_norm: Dict[str, Dict[str, Any]] = {}
    batch_norms: Set[str] = set()
    external_by_hash: Dict[str, List[str]] = defaultdict(list)

    where_sql = " OR ".join("pf.file_path LIKE ?" for _ in source_dir_names)
    like_args = [f"%{d}%" for d in source_dir_names]

    for idx, bdb in enumerate(batch_dbs):
        if not bdb.exists():
            continue
        conn = sqlite3.connect(f"file:{bdb.resolve()}?mode=ro", uri=True, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            if not table_exists(conn, "pdf_files"):
                continue
            has_pj = table_exists(conn, "page_jobs")
            if has_pj:
                sql = f"""
                    SELECT pf.file_id, pf.file_path, pj.structured_json
                    FROM pdf_files pf
                    LEFT JOIN page_jobs pj ON pj.file_id = pf.file_id AND pj.page_no = 1
                    WHERE {where_sql}
                """
            else:
                sql = f"""
                    SELECT pf.file_id, pf.file_path, '' AS structured_json
                    FROM pdf_files pf
                    WHERE {where_sql}
                """
            for r in conn.execute(sql, like_args).fetchall():
                fp = str(r["file_path"] or "")
                if not fp:
                    continue
                nk = _norm_key(fp)
                if idx == 0:
                    batch_norms.add(nk)
                sj = str(r["structured_json"] or "")
                if nk not in cover_by_norm or (not cover_by_norm[nk].get("structured_json") and sj):
                    cover_by_norm[nk] = {"db": bdb.name, "file_id": r["file_id"], "structured_json": sj}

            if idx == 0 and _table_has_column(conn, "pdf_files", "file_hash"):
                hash_list = sorted(all_hashes)
                for i in range(0, len(hash_list), 400):
                    chunk = hash_list[i : i + 400]
                    ph = ",".join("?" for _ in chunk)
                    for r in conn.execute(
                        f"SELECT file_path, file_hash FROM pdf_files WHERE file_hash IN ({ph})",
                        chunk,
                    ).fetchall():
                        fp = str(r["file_path"] or "")
                        fh = str(r["file_hash"] or "")
                        if not fp or not fh:
                            continue
                        if any(d in fp for d in source_dir_names):
                            continue
                        if Path(fp).is_file():
                            external_by_hash[fh].append(fp)
        finally:
            conn.close()
    return cover_by_norm, batch_norms, external_by_hash


def _extract_embedded_p1_text(pdf_path: Path) -> str:
    try:
        import pypdf

        reader = pypdf.PdfReader(str(pdf_path))
        if not reader.pages:
            return ""
        return str(reader.pages[0].extract_text() or "")
    except Exception:
        return ""


def _extract_cover_text_from_ocr(pdf_path: Path, engine: Any) -> str:
    """Render page 1 via pypdfium2 (150 DPI) and OCR top 40% header, falling back to full page."""
    import cv2
    import numpy as np
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        if len(doc) == 0:
            return ""
        page = doc[0]
        bmp = page.render(scale=150.0 / 72.0)
        pil_img = bmp.to_pil().convert("RGB")
    finally:
        doc.close()

    img_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    h = img_bgr.shape[0]
    header = img_bgr[: max(1, int(h * 0.40)), :]
    txt_hdr, _ = engine.recognize_region(header)
    if parse_reiwa_from_cover_text(txt_hdr) is not None or _SHITO_COVER_RE.search(txt_hdr):
        return txt_hdr
    txt_full, _ = engine.recognize_region(img_bgr)
    return f"{txt_hdr}\n{txt_full}".strip() if txt_full else txt_hdr


def _extract_structured_cover_text(structured_json: str) -> str:
    if not structured_json:
        return ""
    try:
        d = json.loads(structured_json)
    except Exception:
        return ""
    if not isinstance(d, dict):
        return ""
    return " ".join(str(d.get(k) or "") for k in ("raw_text", "fiscal_year_label", "title")).strip()


def _load_json_dict(path: Optional[Path]) -> Dict[str, Any]:
    if not path or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def classify_pdf(
    *,
    rel_key: str,
    pdf_path: Path,
    sha256: str,
    base_rec: Optional[Dict[str, Any]],
    batch_rec: Optional[Dict[str, Any]],
    manifest_rec: Optional[Dict[str, Any]],
    overrides: Dict[str, Any],
    ocr_cache: Dict[str, str],
    ocr_engine_holder: Dict[str, Any],
    ocr_missing: bool,
) -> Dict[str, Any]:
    """Deterministically determine (doc_kind, reiwa_year, year_source, needs_review, review_reason, cover_snippet)."""
    # 1. Explicit human-verified override (highest priority)
    ov = overrides.get(rel_key)
    if isinstance(ov, dict) and ov.get("reiwa_year") is not None:
        ry = int(ov["reiwa_year"])
        dk = str(ov.get("doc_kind") or "shushi")
        return {
            "doc_kind": dk,
            "reiwa_year": ry,
            "year_source": "verified_override",
            "needs_review": False,
            "review_reason": "",
            "cover_snippet": str(ov.get("note") or "")[:120],
        }

    pt = str((manifest_rec or {}).get("page_title") or "")
    pu = str((manifest_rec or {}).get("pdf_url") or (base_rec or {}).get("source_pdf_url") or "")
    lt = str((manifest_rec or {}).get("link_text") or "")

    cover_text = _extract_structured_cover_text((batch_rec or {}).get("structured_json") or "")
    if not cover_text and base_rec and base_rec.get("f1_raw"):
        cover_text = str(base_rec["f1_raw"])

    reiwa_year: Optional[int] = None
    year_source = ""

    # 2. Existing cover OCR / base.db form_01_cover (auto-accept 5..8 only to avoid R1 garble)
    r_cov = parse_reiwa_from_cover_text(cover_text)
    if r_cov is not None and 5 <= r_cov <= 8:
        reiwa_year, year_source = r_cov, "cover_ocr"

    if reiwa_year is None and base_rec:
        r_bfy = parse_reiwa_from_fy_code(base_rec.get("f1_fy"))
        if r_bfy is not None and 5 <= r_bfy <= 8:
            reiwa_year, year_source = r_bfy, "base_f1_fy"

    # 3. Manifest single-year check
    r_manifest = parse_single_reiwa_from_manifest(pt, lt)

    # 4. Try embedded PDF text or local page-1 OCR when unresolved (or garbled R1..R4)
    extra_txt = ""
    if reiwa_year is None:
        if sha256 in ocr_cache:
            extra_txt = ocr_cache[sha256]
            r_ext = parse_reiwa_from_cover_text(extra_txt)
            if r_ext is not None:
                reiwa_year, year_source = r_ext, "p1_ocr_cache"
        else:
            emb = _extract_embedded_p1_text(pdf_path)
            r_emb = parse_reiwa_from_cover_text(emb)
            if r_emb is not None:
                extra_txt = emb
                ocr_cache[sha256] = emb[:2000]
                reiwa_year, year_source = r_emb, "pypdf_p1"
            elif ocr_missing:
                if "engine" not in ocr_engine_holder:
                    from pipeline.extractor import NdlOcrEngine

                    ocr_engine_holder["engine"] = NdlOcrEngine(device="auto")
                eng = ocr_engine_holder["engine"]
                extra_txt = _extract_cover_text_from_ocr(pdf_path, eng)
                ocr_cache[sha256] = extra_txt[:2000]
                r_ocr = parse_reiwa_from_cover_text(extra_txt)
                if r_ocr is not None:
                    reiwa_year, year_source = r_ocr, "p1_ocr_local"

    combined_cover = f"{cover_text}\n{extra_txt}".strip()
    doc_kind = detect_doc_kind(combined_cover, pt, pu, lt)

    # Fallback for shito only when manifest unambiguously names a single 令和N年分
    if reiwa_year is None and doc_kind == "shito" and r_manifest is not None:
        reiwa_year, year_source = r_manifest, "manifest_shito_exact"

    # Cross-check conflict between cover OCR and single-year manifest
    needs_review = False
    review_reason = ""
    if reiwa_year is None:
        needs_review = True
        review_reason = "unresolved_year"
    elif r_manifest is not None and reiwa_year != r_manifest:
        needs_review = True
        review_reason = f"conflict_cover_R{reiwa_year}_vs_manifest_R{r_manifest}"

    snippet = re.sub(r"\s+", " ", combined_cover).strip()[:120]
    return {
        "doc_kind": doc_kind,
        "reiwa_year": reiwa_year,
        "year_source": year_source or "UNRESOLVED",
        "needs_review": needs_review,
        "review_reason": review_reason,
        "cover_snippet": snippet,
    }


def _scan_small_existing_year_hashes(
    reports_root: Path,
    year_dirs: Sequence[str],
    target_hashes: Set[str],
) -> Dict[str, List[str]]:
    hits: Dict[str, List[str]] = defaultdict(list)
    if not target_hashes:
        return hits
    for yd in year_dirs:
        dp = reports_root / yd
        if not dp.is_dir():
            continue
        for f in dp.glob("*.pdf"):
            try:
                fh = sha256_file(f)
            except OSError:
                continue
            if fh in target_hashes:
                hits[fh].append(str(f))
    return hits


def build_migration_plan(
    *,
    reports_root: Path,
    source_dir_names: Sequence[str],
    base_db: Path,
    batch_dbs: Sequence[Path],
    phase1_dir: Path,
    overrides_json: Optional[Path] = None,
    ocr_cache_path: Optional[Path] = None,
    ocr_missing: bool = True,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    overrides = _load_json_dict(overrides_json)
    ocr_cache: Dict[str, str] = {
        str(k): str(v) for k, v in _load_json_dict(ocr_cache_path).items()
    }
    cache_len_before = len(ocr_cache)

    source_records: List[Dict[str, Any]] = []
    all_hashes: Set[str] = set()
    for d in source_dir_names:
        dp = reports_root / d
        if not dp.is_dir():
            continue
        for f in sorted(dp.rglob("*.pdf")):
            if not f.is_file():
                continue
            fh = sha256_file(f)
            all_hashes.add(fh)
            source_records.append(
                {
                    "source_dir": d,
                    "old_name": f.name,
                    "old_path": f,
                    "old_norm": _norm_key(str(f)),
                    "rel_key": f"{d}/{f.relative_to(dp).as_posix()}",
                    "sha256": fh,
                    "is_external": False,
                }
            )

    manifest_by_norm, manifest_by_name = _load_manifests(phase1_dir)
    base_info, base_norms, base_ext_hashes = _load_base_info(base_db, source_dir_names, all_hashes)
    batch_cover, batch_norms, batch_ext_hashes = _load_batch_cover_info(batch_dbs, source_dir_names, all_hashes)

    # Also hash existing Reports/{2023,2024,2026} (small folders) for completeness
    small_ext_hashes = _scan_small_existing_year_hashes(
        reports_root, ("2023", "2024", "2026"), all_hashes
    )

    ext_paths_by_hash: Dict[str, List[str]] = defaultdict(list)
    seen_ext: Set[str] = set()
    for src_map in (base_ext_hashes, batch_ext_hashes, small_ext_hashes):
        for fh, paths in src_map.items():
            for p in paths:
                nk = _norm_key(p)
                if nk not in seen_ext:
                    seen_ext.add(nk)
                    ext_paths_by_hash[fh].append(p)

    # Classify each source PDF
    ocr_engine_holder: Dict[str, Any] = {}
    for rec in source_records:
        nk = rec["old_norm"]
        mrec = manifest_by_norm.get(nk) or manifest_by_name.get(rec["old_name"])
        cls = classify_pdf(
            rel_key=rec["rel_key"],
            pdf_path=rec["old_path"],
            sha256=rec["sha256"],
            base_rec=base_info.get(nk),
            batch_rec=batch_cover.get(nk),
            manifest_rec=mrec,
            overrides=overrides,
            ocr_cache=ocr_cache,
            ocr_engine_holder=ocr_engine_holder,
            ocr_missing=ocr_missing,
        )
        rec.update(cls)
        if cls["reiwa_year"] is not None:
            yyyy = 2018 + int(cls["reiwa_year"])
            dst = destination_path_for(reports_root, rec["old_name"], int(cls["reiwa_year"]), cls["doc_kind"])
            rec["yyyy"] = yyyy
            rec["new_name"] = dst.name
            rec["dst_path"] = dst
        else:
            rec["yyyy"] = None
            rec["new_name"] = None
            rec["dst_path"] = None

    if ocr_cache_path and len(ocr_cache) != cache_len_before:
        atomic_write_json(ocr_cache_path, ocr_cache)

    # Group by SHA-256 to resolve duplicates (internal + external)
    by_hash: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in source_records:
        by_hash[rec["sha256"]].append(rec)

    for fh, group in by_hash.items():
        ext_list = [
            {
                "old_name": Path(p).name,
                "old_path": Path(p),
                "old_norm": _norm_key(p),
                "dst_path": Path(p),
                "is_external": True,
            }
            for p in ext_paths_by_hash.get(fh, [])
        ]
        survivor = _pick_migration_survivor(
            ext_list + group,
            base_norms=base_norms,
            batch_norms=batch_norms,
        )
        if survivor.get("is_external"):
            surv_dst = survivor["old_path"]
            for rec in group:
                rec["action"] = "delete_dup"
                rec["survivor_path"] = surv_dst
                rec["dst_path"] = surv_dst
                rec["new_name"] = surv_dst.name
                rec["needs_review"] = False
                rec["review_reason"] = ""
        else:
            surv_dst = survivor.get("dst_path")
            for rec in group:
                if rec is survivor:
                    rec["action"] = "hold_review" if rec["needs_review"] else "move"
                    rec["survivor_path"] = surv_dst
                else:
                    rec["action"] = "delete_dup"
                    rec["survivor_path"] = surv_dst
                    rec["dst_path"] = surv_dst
                    rec["new_name"] = surv_dst.name if surv_dst is not None else None
                    rec["needs_review"] = bool(survivor["needs_review"])
                    rec["review_reason"] = survivor["review_reason"]

    # Check destination collisions (same path, different SHA-256)
    planned_dst_hash: Dict[str, Tuple[str, Path]] = {}
    collisions: List[str] = []
    for rec in source_records:
        if rec["action"] != "move" or rec["dst_path"] is None:
            continue
        dst: Path = rec["dst_path"]
        dk = _norm_key(str(dst))
        if dk in planned_dst_hash:
            prev_h, prev_src = planned_dst_hash[dk]
            if prev_h != rec["sha256"]:
                collisions.append(f"INTERNAL_COLLISION: {dst} <- {prev_src} vs {rec['old_path']}")
        else:
            planned_dst_hash[dk] = (rec["sha256"], rec["old_path"])

        if dst.exists():
            dst_hash = sha256_file(dst)
            if dst_hash == rec["sha256"]:
                rec["action"] = "delete_dup"
                rec["survivor_path"] = dst
            else:
                collisions.append(f"EXTERNAL_COLLISION: {dst} (existing hash != {rec['old_path']})")

    if collisions:
        raise RuntimeError("[FAIL-FAST] Destination filename collision(s):\n" + "\n".join(collisions[:20]))

    summary_counts = Counter(
        (r["doc_kind"], r["yyyy"], r["action"]) for r in source_records
    )
    review_cnt = sum(1 for r in source_records if r["needs_review"])
    summary = {
        "total_source_files": len(source_records),
        "unique_hashes": len(by_hash),
        "move_count": sum(1 for r in source_records if r["action"] == "move"),
        "delete_dup_count": sum(1 for r in source_records if r["action"] == "delete_dup"),
        "needs_review_count": review_cnt,
        "breakdown": {
            f"{dk}/{yy if yy is not None else 'UNKNOWN'}/{act}": cnt
            for (dk, yy, act), cnt in sorted(
                summary_counts.items(),
                key=lambda kv: (str(kv[0][0]), str(kv[0][1] if kv[0][1] is not None else ""), str(kv[0][2])),
            )
        },
        "year_sources": dict(Counter(r["year_source"] for r in source_records)),
    }
    return source_records, summary


def _remap_batch_db_safe(
    db_path: Path,
    remap: Dict[str, str],
    source_dir_names: Sequence[str],
    *,
    commit_batch_size: int = 50,
) -> Dict[str, int]:
    stats = {"updated": 0, "merged_deleted": 0, "old_remaining": 0, "missing_paths": 0}
    if not db_path.exists():
        return stats
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        if not table_exists(conn, "pdf_files"):
            return stats
        has_zero = _table_has_column(conn, "pdf_files", "is_zero_activity")
        has_enr = _table_has_column(conn, "pdf_files", "is_enriched")
        sel_zero = "is_zero_activity" if has_zero else "0"
        sel_enr = "is_enriched" if has_enr else "0"
        rows = conn.execute(
            f"SELECT file_id, file_path, {sel_zero}, {sel_enr} FROM pdf_files ORDER BY file_id"
        ).fetchall()
        existing_by_norm: Dict[str, Tuple[int, int, int]] = {
            _norm_key(fp): (int(fid), int(iz or 0), int(ie or 0))
            for fid, fp, iz, ie in rows
            if fp
        }
        to_process = [
            (int(fid), str(fp), int(iz or 0), int(ie or 0))
            for fid, fp, iz, ie in rows
            if fp and _norm_key(str(fp)) in remap
        ]
        pending_ops = 0
        for old_fid, old_fp, old_iz, old_ie in to_process:
            old_key = _norm_key(old_fp)
            target_fp = remap[old_key]
            target_key = _norm_key(target_fp)
            if old_key == target_key:
                continue
            target_info = existing_by_norm.get(target_key)
            if target_info is None:
                stats["updated"] += 1
                conn.execute("UPDATE pdf_files SET file_path = ? WHERE file_id = ?", (target_fp, old_fid))
                existing_by_norm.pop(old_key, None)
                existing_by_norm[target_key] = (old_fid, old_iz, old_ie)
            else:
                target_fid, t_iz, t_ie = target_info
                if target_fid == old_fid:
                    continue
                old_score = _batch_row_score(conn, old_fid, old_ie, old_iz) if (has_zero and has_enr) else (0, 0, 0, -old_fid)
                target_score = _batch_row_score(conn, target_fid, t_ie, t_iz) if (has_zero and has_enr) else (0, 0, 0, -target_fid)
                stats["merged_deleted"] += 1
                if target_score >= old_score:
                    conn.execute("DELETE FROM pdf_files WHERE file_id = ?", (old_fid,))
                    existing_by_norm.pop(old_key, None)
                else:
                    conn.execute("DELETE FROM pdf_files WHERE file_id = ?", (target_fid,))
                    conn.execute("UPDATE pdf_files SET file_path = ? WHERE file_id = ?", (target_fp, old_fid))
                    existing_by_norm.pop(old_key, None)
                    existing_by_norm[target_key] = (old_fid, old_iz, old_ie)
            pending_ops += 1
            if pending_ops >= commit_batch_size:
                conn.commit()
                pending_ops = 0
        if pending_ops:
            conn.commit()

        where_sql = " OR ".join("file_path LIKE ?" for _ in source_dir_names)
        like_args = [f"%{d}%" for d in source_dir_names]
        stats["old_remaining"] = int(
            conn.execute(f"SELECT COUNT(*) FROM pdf_files WHERE {where_sql}", like_args).fetchone()[0]
        )
        stats["missing_paths"] = sum(
            1
            for target_fp in set(remap.values())
            if not Path(target_fp).is_file()
        )
        return stats
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _remap_base_db_safe(
    db_path: Path,
    remap: Dict[str, str],
    basename_remap: Dict[str, str],
    source_dir_names: Sequence[str],
    *,
    commit_batch_size: int = 50,
) -> Dict[str, int]:
    stats = {
        "updated": 0,
        "merged_deleted": 0,
        "core_reports_updated": 0,
        "source_pdf_name_updated": 0,
        "catalog_sample_updated": 0,
        "old_remaining": 0,
        "core_old_remaining": 0,
        "missing_paths": 0,
    }
    if not db_path.exists():
        return stats
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        has_core = _table_has_column(conn, "core_reports", "local_pdf_path")
        has_core_spn = _table_has_column(conn, "core_reports", "source_pdf_name")
        has_catalog = _table_has_column(conn, "r7_org_catalog", "sample_pdf_name")

        rows = conn.execute("SELECT file_id, report_uid, file_path FROM pdf_files ORDER BY file_id").fetchall()
        existing_by_norm: Dict[str, Tuple[int, int]] = {
            _norm_key(str(fp)): (int(fid), int(ruid))
            for fid, ruid, fp in rows
            if fp
        }
        to_process = [
            (int(fid), int(ruid), str(fp))
            for fid, ruid, fp in rows
            if fp and _norm_key(str(fp)) in remap
        ]
        remapped_ruids: Set[int] = set()
        pending_ops = 0
        for old_fid, old_ruid, old_fp in to_process:
            old_key = _norm_key(old_fp)
            target_fp = remap[old_key]
            target_key = _norm_key(target_fp)
            if old_key == target_key:
                continue
            remapped_ruids.add(old_ruid)
            target_info = existing_by_norm.get(target_key)
            if target_info is None:
                stats["updated"] += 1
                conn.execute("UPDATE pdf_files SET file_path = ? WHERE file_id = ?", (target_fp, old_fid))
                existing_by_norm.pop(old_key, None)
                existing_by_norm[target_key] = (old_fid, old_ruid)
            else:
                target_fid, target_ruid = target_info
                if target_fid == old_fid:
                    continue
                remapped_ruids.add(target_ruid)
                old_score = _base_row_score(conn, old_fid, old_ruid, has_core)
                target_score = _base_row_score(conn, target_fid, target_ruid, has_core)
                stats["merged_deleted"] += 1
                if target_score >= old_score:
                    if old_ruid == target_ruid:
                        conn.execute("DELETE FROM pdf_files WHERE file_id = ?", (old_fid,))
                    else:
                        _delete_base_loser_report(conn, old_fid, old_ruid)
                    existing_by_norm.pop(old_key, None)
                else:
                    if old_ruid == target_ruid:
                        conn.execute("DELETE FROM pdf_files WHERE file_id = ?", (target_fid,))
                    else:
                        _delete_base_loser_report(conn, target_fid, target_ruid)
                    conn.execute("UPDATE pdf_files SET file_path = ? WHERE file_id = ?", (target_fp, old_fid))
                    existing_by_norm.pop(old_key, None)
                    existing_by_norm[target_key] = (old_fid, old_ruid)
            pending_ops += 1
            if pending_ops >= commit_batch_size:
                conn.commit()
                pending_ops = 0
        if pending_ops:
            conn.commit()

        if has_core:
            core_rows = conn.execute(
                "SELECT report_uid, local_pdf_path"
                + (", source_pdf_name" if has_core_spn else ", ''")
                + " FROM core_reports WHERE COALESCE(local_pdf_path, '') != ''"
            ).fetchall()
            pending_ops = 0
            for ruid, lpath, spn in core_rows:
                nk = _norm_key(str(lpath))
                if nk in remap and _norm_key(remap[nk]) != nk:
                    new_lp = remap[nk]
                    old_bn = Path(str(lpath)).name
                    new_bn = Path(new_lp).name
                    stats["core_reports_updated"] += 1
                    if has_core_spn and str(spn or "") in (old_bn, basename_remap.get(str(spn or ""), None)) and old_bn != new_bn:
                        conn.execute(
                            "UPDATE core_reports SET local_pdf_path = ?, source_pdf_name = ? WHERE report_uid = ?",
                            (new_lp, new_bn, int(ruid)),
                        )
                        stats["source_pdf_name_updated"] += 1
                    else:
                        conn.execute(
                            "UPDATE core_reports SET local_pdf_path = ? WHERE report_uid = ?",
                            (new_lp, int(ruid)),
                        )
                    pending_ops += 1
                    if pending_ops >= commit_batch_size:
                        conn.commit()
                        pending_ops = 0
            if pending_ops:
                conn.commit()

        if has_catalog and basename_remap:
            cat_rows = conn.execute(
                "SELECT org_key, report_uid, sample_pdf_name FROM r7_org_catalog WHERE COALESCE(sample_pdf_name, '') != ''"
            ).fetchall()
            pending_ops = 0
            for okey, ruid, spn in cat_rows:
                spn_s = str(spn)
                if spn_s in basename_remap and (ruid is not None and int(ruid) in remapped_ruids):
                    conn.execute(
                        "UPDATE r7_org_catalog SET sample_pdf_name = ? WHERE org_key = ?",
                        (basename_remap[spn_s], okey),
                    )
                    stats["catalog_sample_updated"] += 1
                    pending_ops += 1
                    if pending_ops >= commit_batch_size:
                        conn.commit()
                        pending_ops = 0
            if pending_ops:
                conn.commit()

        where_pf = " OR ".join("file_path LIKE ?" for _ in source_dir_names)
        like_args = [f"%{d}%" for d in source_dir_names]
        stats["old_remaining"] = int(
            conn.execute(f"SELECT COUNT(*) FROM pdf_files WHERE {where_pf}", like_args).fetchone()[0]
        )
        if has_core:
            where_cr = " OR ".join("local_pdf_path LIKE ?" for _ in source_dir_names)
            stats["core_old_remaining"] = int(
                conn.execute(f"SELECT COUNT(*) FROM core_reports WHERE {where_cr}", like_args).fetchone()[0]
            )
        stats["missing_paths"] = sum(
            1 for target_fp in set(remap.values()) if not Path(target_fp).is_file()
        )
        return stats
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def apply_migration_plan(
    *,
    plan_records: Sequence[Dict[str, Any]],
    reports_root: Path,
    source_dir_names: Sequence[str],
    base_db: Path,
    batch_dbs: Sequence[Path],
    allow_partial: bool = False,
) -> Dict[str, Any]:
    needs_review = [r for r in plan_records if r["needs_review"]]
    if needs_review and not allow_partial:
        raise RuntimeError(
            f"[FAIL-FAST] {len(needs_review)} file(s) still need review; refusing --apply."
        )

    # 1. Move survivor files
    moved_count = 0
    for rec in plan_records:
        if rec["action"] != "move":
            continue
        src: Path = rec["old_path"]
        dst: Path = rec["dst_path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        if not dst.is_file():
            raise RuntimeError(f"[FAIL-FAST] Move failed; destination missing: {dst}")
        moved_count += 1

    # 2. Build remap & basename_remap for moved + duplicate files
    remap: Dict[str, str] = {}
    basename_remap: Dict[str, str] = {}
    for rec in plan_records:
        if rec["action"] not in ("move", "delete_dup"):
            continue
        dst = rec.get("survivor_path") if rec["action"] == "delete_dup" else rec.get("dst_path")
        if dst is None:
            continue
        remap[rec["old_norm"]] = str(Path(dst).resolve())
        if rec["old_name"] != Path(dst).name:
            basename_remap[rec["old_name"]] = Path(dst).name

    # 3. Verify all targets exist before DB remap
    missing_targets = [p for p in set(remap.values()) if not Path(p).is_file()]
    if missing_targets:
        raise RuntimeError(
            f"[FAIL-FAST] Missing destination file(s) before DB remap: {missing_targets[:5]}"
        )

    # 4. Remap base.db & all batch*.db
    base_stats = _remap_base_db_safe(base_db, remap, basename_remap, source_dir_names)
    batch_stats_map: Dict[str, Dict[str, int]] = {}
    for bdb in batch_dbs:
        if bdb.exists():
            batch_stats_map[bdb.name] = _remap_batch_db_safe(bdb, remap, source_dir_names)

    # 5. Post-remap Fail-Fast checks (only strict 0-remaining when not allow_partial)
    if not allow_partial:
        if base_stats["old_remaining"] > 0 or base_stats["core_old_remaining"] > 0:
            raise RuntimeError(f"[FAIL-FAST] Remaining old refs in base.db: {base_stats}")
        for name, bs in batch_stats_map.items():
            if bs["old_remaining"] > 0:
                raise RuntimeError(f"[FAIL-FAST] Remaining old refs in {name}: {bs}")
    if base_stats["missing_paths"] > 0 or any(bs["missing_paths"] > 0 for bs in batch_stats_map.values()):
        raise RuntimeError("[FAIL-FAST] Remapped target path missing on disk!")

    # 6. Safely delete duplicate source files
    deleted_dups = 0
    for rec in plan_records:
        if rec["action"] != "delete_dup":
            continue
        src: Path = rec["old_path"]
        surv = rec.get("survivor_path")
        if surv is None or not Path(surv).is_file():
            raise RuntimeError(f"[FAIL-FAST] Refusing to delete dup {src}; survivor missing: {surv}")
        if src.exists() and _norm_key(str(src)) != _norm_key(str(surv)):
            src.unlink()
            deleted_dups += 1

    # 7. Remove emptied source directories (clear ReadOnly on Windows if needed)
    removed_dirs: List[str] = []
    for d in source_dir_names:
        dp = reports_root / d
        if dp.is_dir() and not any(dp.iterdir()):
            for attempt in range(5):
                try:
                    os.chmod(dp, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
                    dp.rmdir()
                    removed_dirs.append(d)
                    break
                except OSError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1 * (attempt + 1))

    return {
        "moved_files": moved_count,
        "deleted_dups": deleted_dups,
        "removed_dirs": removed_dirs,
        "base_db": base_stats,
        "batch_dbs": batch_stats_map,
    }


def _plan_rows_for_csv(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for r in records:
        rows.append(
            {
                "source_dir": r["source_dir"],
                "old_name": r["old_name"],
                "old_path": str(r["old_path"]),
                "sha256": r["sha256"],
                "doc_kind": r["doc_kind"],
                "reiwa_year": r["reiwa_year"],
                "yyyy": r["yyyy"],
                "year_source": r["year_source"],
                "action": r["action"],
                "new_name": r["new_name"],
                "dst_path": str(r["dst_path"]) if r["dst_path"] else None,
                "survivor_path": str(r["survivor_path"]) if r["survivor_path"] else None,
                "needs_review": 1 if r["needs_review"] else 0,
                "review_reason": r["review_reason"] or None,
                "cover_snippet": r["cover_snippet"] or None,
            }
        )
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Organize dissolution/supplemental Reports folders into Reports/{YYYY} (and Reports/shito/{YYYY})."
    )
    parser.add_argument("--reports-root", type=Path, default=_REPO_ROOT / "Reports")
    parser.add_argument("--source-dirs", nargs="+", default=list(DEFAULT_SOURCE_DIRS))
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=get_default_batch_db())
    parser.add_argument("--phase1-dir", type=Path, default=get_phase1_refresh_dir())
    parser.add_argument("--overrides-json", type=Path, default=None)
    parser.add_argument("--ocr-cache", type=Path, default=None)
    parser.add_argument("--no-ocr", action="store_true", help="Disable local page-1 OCR for unresolved files")
    parser.add_argument("--plan-csv", type=Path, default=None)
    parser.add_argument("--apply", action="store_true", help="Execute file moves, DB remaps, dedup deletes, and empty dir removal")
    parser.add_argument("--allow-partial", action="store_true", help="Allow --apply even if needs_review > 0")
    args = parser.parse_args(argv)

    t0 = time.time()
    batch_dbs: List[Path] = [args.batch_db]
    for extra in DEFAULT_EXTRA_BATCH_DB_NAMES:
        cand = args.phase1_dir / extra
        if cand.exists() and _norm_key(str(cand)) != _norm_key(str(args.batch_db)):
            batch_dbs.append(cand)

    records, summary = build_migration_plan(
        reports_root=args.reports_root,
        source_dir_names=args.source_dirs,
        base_db=args.base_db,
        batch_dbs=batch_dbs,
        phase1_dir=args.phase1_dir,
        overrides_json=args.overrides_json,
        ocr_cache_path=args.ocr_cache,
        ocr_missing=not args.no_ocr,
    )

    if args.plan_csv:
        written = write_two_row_csv(args.plan_csv, PLAN_CSV_COLUMNS, _plan_rows_for_csv(records))
        print(f"[PLAN CSV] Wrote {written} rows -> {args.plan_csv}")

    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "elapsed_s": round(time.time() - t0, 2), "summary": summary}, ensure_ascii=False, indent=2))

    if args.apply:
        result = apply_migration_plan(
            plan_records=records,
            reports_root=args.reports_root,
            source_dir_names=args.source_dirs,
            base_db=args.base_db,
            batch_dbs=batch_dbs,
            allow_partial=args.allow_partial,
        )
        print(json.dumps({"apply_result": result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
