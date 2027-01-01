# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.metadata` split from `pipeline/base_db.py` (Drop 99)."""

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

def _clean_val(val: Any) -> Any:
    """Return None when empty/undetected, while preserving numeric 0 cleanly."""
    if val is None:
        return None
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float)):
        return val
    s = str(val).strip()
    return s if s else None


def _parse_era_to_iso(date_str: Optional[str]) -> Optional[str]:
    if not date_str:
        return None
    s = unicodedata.normalize("NFKC", str(date_str)).strip()
    m = re.match(r"R\s*(\d{1,2})/(\d{1,2})/(\d{1,2})", s)
    if m:
        yr = 2018 + int(m.group(1))
        return f"{yr:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"S\s*(\d{1,2})/(\d{1,2})/(\d{1,2})", s)
    if m:
        yr = 1925 + int(m.group(1))
        return f"{yr:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"H\s*(\d{1,2})/(\d{1,2})/(\d{1,2})", s)
    if m:
        yr = 1988 + int(m.group(1))
        return f"{yr:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"令和\s*(\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", s)
    if m:
        yr = 2018 + int(m.group(1))
        return f"{yr:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def _strip_pdf_part_annotations(org_part: str) -> str:
    s = unicodedata.normalize("NFKC", org_part or "").strip()
    s = re.sub(r"__\d+$", "", s).strip()
    s = re.sub(r"〔.*?〕", "", s).strip()
    s = re.sub(r"【[^】]*訂正[^】]*】", "", s).strip()
    s = strip_pdf_noise(s)
    return s


_SOUMU_INDEX_META_CACHE: Optional[Dict[str, Dict[str, Any]]] = None


def _get_soumu_index_meta_by_filename() -> Dict[str, Dict[str, Any]]:
    """Lazily load Reports/{2025,2024}/index_meta.json (fallback seijishikin_reports/*/index_meta.json)."""
    global _SOUMU_INDEX_META_CACHE
    if _SOUMU_INDEX_META_CACHE is not None:
        return _SOUMU_INDEX_META_CACHE
    mapping: Dict[str, Dict[str, Any]] = {}
    repo_root = Path(__file__).resolve().parents[2]
    candidate_paths: List[Path] = []
    for sub in ("Reports", "seijishikin_reports"):
        base = repo_root / sub
        if base.exists():
            candidate_paths.extend(sorted(base.glob("*/index_meta.json")))
    for meta_path in candidate_paths:
        try:
            obj = json.loads(meta_path.read_text(encoding="utf-8"))
            release_id = str(obj.get("release_id") or meta_path.parent.name)
            year_prefix = "2024" if "SS2025" in release_id or meta_path.parent.name == "2024" else "2025"
            for entry in obj.get("entries") or []:
                fname = str(entry.get("pdf_filename") or "").strip()
                if not fname:
                    continue
                item = dict(entry)
                item.setdefault("release_id", release_id)
                mapping.setdefault(fname, item)
                org_raw = str(entry.get("org_name") or "").strip()
                if org_raw:
                    mapping.setdefault(f"{year_prefix}_総務省_{org_raw}.pdf", item)
                    org_clean = re.sub(
                        r"[\s\u3000]*[\(（]\s*略字にて表記しています\s*[\)）]\s*$",
                        "",
                        strip_pdf_noise(org_raw),
                    ).strip()
                    if org_clean and org_clean != org_raw:
                        mapping.setdefault(f"{year_prefix}_総務省_{org_clean}.pdf", item)
        except Exception:
            continue
    _SOUMU_INDEX_META_CACHE = mapping
    return mapping


_DOWNLOAD_LIST_URL_CACHE: Optional[Dict[str, str]] = None


def _get_download_list_url_by_filename(reports_dir: Optional[Path] = None) -> Dict[str, str]:
    """Lazily load Reports/*_download_list.csv keyed by filename / basename(save_path) -> download URL."""
    global _DOWNLOAD_LIST_URL_CACHE
    use_cache = reports_dir is None
    if use_cache and _DOWNLOAD_LIST_URL_CACHE is not None:
        return _DOWNLOAD_LIST_URL_CACHE

    target_dir = reports_dir if reports_dir is not None else (Path(__file__).resolve().parents[2] / "Reports")
    mapping: Dict[str, str] = {}
    if target_dir.exists():
        for csv_path in sorted(target_dir.glob("*_download_list.csv")):
            try:
                with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        url = str(row.get("ダウンロードURL") or "").strip()
                        if not url.startswith(("http://", "https://")):
                            continue
                        saved_name = str(row.get("保存ファイル名") or "").strip()
                        if saved_name:
                            mapping.setdefault(saved_name, url)
                        saved_path = str(row.get("保存先パス") or "").strip()
                        if saved_path:
                            base_name = ntpath.basename(saved_path)
                            if base_name:
                                mapping.setdefault(base_name, url)
            except Exception:
                continue

    if use_cache:
        _DOWNLOAD_LIST_URL_CACHE = mapping
    return mapping


def lookup_download_list_url(file_name: str, reports_dir: Optional[Path] = None) -> str:
    """Resolve an official HTTP(S) PDF URL from Reports/*_download_list.csv by filename."""
    raw = str(file_name or "").strip()
    if not raw:
        return ""
    mapping = _get_download_list_url_by_filename(reports_dir=reports_dir)
    base = ntpath.basename(raw)
    if base in mapping:
        return mapping[base]
    p = Path(base)
    clean_stem = re.sub(r"__\d+$", "", p.stem)
    stripped = f"{clean_stem}{p.suffix}"
    if stripped in mapping:
        return mapping[stripped]
    return ""


def infer_fiscal_year_from_url(url: str) -> Optional[str]:
    """Infer explicit fiscal_year code from unambiguous prefectural PDF URL tokens."""
    u = str(url or "").strip().lower()
    if not u:
        return None
    # Yamanashi: .../<id>teiki02.pdf -> R2, teiki03/teili03 -> R3, ..., teiki07 -> R7, r6kaisan -> R6
    m_ym = re.search(r"tei[kl]i0?([2-9])(?:\.pdf|_|\b)", u)
    if m_ym and "yamanashi.jp" in u:
        return f"R{int(m_ym.group(1))}"
    if "yamanashi.jp" in u:
        m_ym_k = re.search(r"r0?([2-9])kaisan", u)
        if m_ym_k:
            return f"R{int(m_ym_k.group(1))}"
    # Osaka R8 dissolution bucket: .../documents/141859/08*.pdf
    if "pref.osaka.lg.jp/documents/141859/08" in u:
        return "R8"
    # Fukuoka R8 dissolution bucket: .../6-r81127-1r8*.pdf
    if "pref.fukuoka.lg.jp/" in u and "1r8seitou" in u:
        return "R8"
    return None


def _parse_pdf_metadata(
    file_name: str,
    sibling_stems: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Infer fiscal_year, jurisdiction_type, pref_code, org_name_listed, part_no/total_parts."""
    raw_name = Path(file_name).name
    raw_stem = re.sub(r"__\d+$", "", Path(file_name).stem)
    norm = unicodedata.normalize("NFKC", raw_stem)
    fiscal_year = "R7"
    jurisdiction_type = "national"
    pref_code = "00"
    org_part = raw_stem
    has_org_in_filename = False
    extra_meta: Dict[str, Any] = {}

    soumu_entry = _get_soumu_index_meta_by_filename().get(f"{raw_stem}{Path(raw_name).suffix}")
    is_soumu_numeric = bool(re.match(r"^\d{6}_\d{4}$", raw_stem))
    if soumu_entry is not None:
        has_org_in_filename = True
        rel_id = str(soumu_entry.get("release_id") or "")
        fiscal_year = "R6" if "SS2025" in rel_id else "R7"
        org_part = strip_pdf_noise(str(soumu_entry.get("org_name") or raw_stem))
        extra_meta = {
            "source_url": soumu_entry.get("source_url"),
            "index_candidate_name": soumu_entry.get("index_candidate_name"),
            "index_office_type": soumu_entry.get("office_type"),
            "index_org_category": soumu_entry.get("org_category"),
        }
    else:
        dl_url = lookup_download_list_url(raw_name)
        if dl_url:
            extra_meta["source_url"] = dl_url

    m_name = None if soumu_entry is not None else re.match(r"^(\d{4}|令和\d+年)_([^_]+)_(.+)$", raw_stem)
    if m_name:
        has_org_in_filename = True
        yr_tok, authority_tok, org_part = m_name.group(1), m_name.group(2), m_name.group(3)
        yr_norm = unicodedata.normalize("NFKC", yr_tok)
        auth_norm = unicodedata.normalize("NFKC", authority_tok)
        try:
            fiscal_year = keys.fiscal_year_code(yr_norm)
        except ValueError:
            fiscal_year = yr_norm
        if auth_norm in PREF_NAME_TO_CODE:
            pref_code = PREF_NAME_TO_CODE[auth_norm]
            jurisdiction_type = "national" if pref_code == "00" else "prefecture"
        else:
            for pname, pcode in PREF_NAME_TO_CODE.items():
                if pname in auth_norm:
                    pref_code = pcode
                    jurisdiction_type = "national" if pcode == "00" else "prefecture"
                    break

    # Clean part annotations & PDF size suffixes while preserving original non-ASCII variants where present
    org_part_clean = strip_pdf_noise(re.sub(r"【[^】]*訂正[^】]*】", "", re.sub(r"〔.*?〕", "", org_part)).strip())
    filing_type = "regular"
    if re.search(r"訂正", unicodedata.normalize("NFKC", raw_stem)):
        filing_type = "amendment"
    elif re.match(r"^解散[_\s]", unicodedata.normalize("NFKC", org_part_clean)):
        filing_type = "dissolution"

    url_fy = infer_fiscal_year_from_url(str(extra_meta.get("source_url") or ""))
    if url_fy and soumu_entry is None:
        fiscal_year = url_fy

    part_no = 1
    total_parts = 1
    part_label: Optional[str] = None

    # Handle both slash and underscore-sanitized split markers: (1/2), （１／２）, (1_2), (2_3)
    m_slash = (
        None
        if is_soumu_numeric
        else re.search(r"[（(]\s*([0-9０-９]{1,2})\s*[/／_]\s*([0-9０-９]{1,2})\s*[）)]", org_part_clean)
    )
    m_sono_part = (
        None
        if is_soumu_numeric
        else re.search(r"[（(]\s*(?:その|分冊|分割|第)\s*([0-9０-９]{1,2})\s*(?:分冊)?\s*[）)]", org_part_clean)
    )
    if m_slash:
        cand_p = int(unicodedata.normalize("NFKC", m_slash.group(1)))
        cand_t = int(unicodedata.normalize("NFKC", m_slash.group(2)))
        if 1 <= cand_p <= cand_t <= 20:
            part_no = cand_p
            total_parts = cand_t
            part_label = f"{part_no}/{total_parts}"
            org_part_clean = (org_part_clean[: m_slash.start()] + org_part_clean[m_slash.end() :]).strip()
    elif m_sono_part:
        part_no = int(unicodedata.normalize("NFKC", m_sono_part.group(1)))
        part_label = f"part{part_no}"
        org_part_clean = (org_part_clean[: m_sono_part.start()] + org_part_clean[m_sono_part.end() :]).strip()
    elif sibling_stems and not is_soumu_numeric:
        m_tail = re.match(r"^(.+?)[_\-]([0-9０-９]{1,2})$", org_part_clean)
        if m_tail:
            cand_prefix = m_tail.group(1)
            cand_num = int(unicodedata.normalize("NFKC", m_tail.group(2)))
            if 1 <= cand_num <= 20:
                norm_siblings = set()
                for sib in sibling_stems:
                    s_clean = _strip_pdf_part_annotations(re.sub(r"^(?:\d{4}|令和\d+年)_[^_]+_", "", unicodedata.normalize("NFKC", sib)))
                    m_sib = re.match(r"^(.+?)[_\-](\d{1,2})$", s_clean)
                    if m_sib and unicodedata.normalize("NFKC", m_sib.group(1)) == unicodedata.normalize("NFKC", cand_prefix) and int(m_sib.group(2)) != cand_num:
                        norm_siblings.add(int(m_sib.group(2)))
                if norm_siblings:
                    part_no = cand_num
                    total_parts = max(norm_siblings | {cand_num})
                    part_label = f"{part_no}/{total_parts}"
                    org_part_clean = cand_prefix.strip()

    org_clean = strip_pdf_noise(org_part_clean)
    org_clean = re.sub(r"[（(]\s*(?:その[0-9０-９]+|PDF[:：].*?)\s*[）)]", "", org_clean).strip()
    org_clean = re.sub(r"[\s　]+", " ", org_clean).strip()
    org_key = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", org_clean))
    group_key = f"{fiscal_year}|{pref_code}|{org_key}|regular|0"
    res = {
        "fiscal_year": fiscal_year,
        "pref_code": pref_code,
        "jurisdiction_type": jurisdiction_type,
        "filing_type": filing_type,
        "org_name_listed": org_clean or raw_stem,
        "has_org_in_filename": has_org_in_filename,
        "report_group_key": group_key,
        "part_no": part_no,
        "total_parts": total_parts,
        "part_label": part_label,
    }
    res.update(extra_meta)
    return res


def _form_to_ordinal(form_no: Optional[int]) -> Optional[int]:
    if form_no is None:
        return None
    if 1 <= form_no <= 20:
        return form_no
    if form_no == 1015:
        return 21
    if form_no == 1016:
        return 22
    return None


def _ordinal_to_form(ordinal: Optional[int]) -> Optional[int]:
    if ordinal is None:
        return None
    if ordinal == 0:
        return 0
    if 1 <= ordinal <= 20:
        return ordinal
    if ordinal == 21:
        return 1015
    if ordinal == 22:
        return 1016
    return None


def resolve_report_page_forms(pages_info: Sequence[Dict[str, Any]]) -> List[Optional[int]]:
    """Resolve form numbers across all pages (and multi-part files) of one logical report.

    Enforces:
      - First page of part 1 is always form 1 (その1).
      - No page after (part 1, page 1) can overwrite form_01_cover (その1).
      - Confirmed forms follow monotonic non-decreasing order その1..その20 (-> 15/16号様式),
        with OCR digit recovery (e.g. 7 -> 17 after 15) and forward propagation for continuation pages.
      - Verified non-form attachments receive 0 (excluded from unclassified NULL counts).
    """
    n = len(pages_info)
    if n == 0:
        return []

    resolved: List[Optional[int]] = [None] * n
    candidates: List[Optional[Tuple[int, int]]] = [None] * n  # (ordinal, weight)
    has_rows_list: List[bool] = [bool(p.get("has_rows")) for p in pages_info]
    is_attach_list: List[bool] = [bool(p.get("is_attachment")) for p in pages_info]
    raw_hints: List[str] = [
        re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(p.get("raw_text_hint") or "")))
        for p in pages_info
    ]

    for i, p in enumerate(pages_info):
        part_no = int(p.get("part_no") or 1)
        page_no = int(p.get("page_no") or 1)
        is_first_cover = (i == 0 and part_no == 1 and page_no == 1)
        if is_first_cover:
            resolved[i] = 1
            continue

        det_fn = p.get("detected_form_no")
        row_fn = p.get("row_form_no")
        hint = raw_hints[i]
        if is_attach_list[i]:
            if (
                det_fn in (20, 1015, 1016)
                or row_fn in (20, 1015, 1016)
                or (det_fn in (2, 13) and bool(p.get("has_structured_json")))
                or any(k in hint for k in ("宣誓書", "真実に相違ありません", "政治資金規正法に従", "領収書等を徴し", "潮収書等を", "支出の目的書"))
            ):
                is_attach_list[i] = False
            else:
                resolved[i] = 0
                continue

        # Reject erroneous その1 detections on subsequent pages / subsequent parts, and detect duplicate attached report parts
        if part_no >= 2 and page_no == 1 and "収支報告書" in hint and "政治団体の区分" in hint:
            resolved[i] = 0
            is_attach_list[i] = True
            continue
        has_second_cover = (
            page_no >= 5
            and "収支報告書" in hint
            and "政治団体の区分" in hint
            and ("政治団体の名称" in hint or "資金管理団体の指定" in hint)
            and any((candidates[k] is not None and candidates[k][0] >= 13) for k in range(i))
        )
        if has_second_cover:
            # Entire trailing duplicate/amended sub-report attached in one PDF -> mark remaining pages non-form attachment
            for k in range(i, n):
                resolved[k] = 0
                is_attach_list[k] = True
                candidates[k] = None
            break
        # Address-redacted supplement sheets (e.g. 'その7 1.個人 | 1 | 東京都...----') must not become form_15 rows
        if ("その7" in hint or "寄附の内訳" in hint) and "---" in hint and hint.count("-") >= 15:
            resolved[i] = 0
            is_attach_list[i] = True
            continue
        if det_fn == 1:
            det_fn = 17 if any(k in hint for k in ("資産等の有無", "資産の有無", "資産等の総括", "資産の総括", "資産等の状況", "資産の状況")) else None
        if row_fn == 1:
            row_fn = 17 if any(k in hint for k in ("資産等の有無", "資産の有無", "資産等の総括", "資産の総括", "資産等の状況", "資産の状況")) else None

        chosen_fn = det_fn if det_fn is not None else row_fn
        weight = 2 if det_fn is not None else 1
        # Prevent genuine その7 pages from being swallowed as その14/その15 continuation pages
        if chosen_fn in (14, 15, None) and (
            ("寄附者の区分" in hint and "寄附の内訳" in hint)
            or ("その他の寄附" in hint and ("1.個人" in hint or "2.法人" in hint or "3.政治団体" in hint))
        ):
            chosen_fn = 7
            weight = 2
        # Guard against その16 false promotion on その15 continuation pages lacking grant/branch wording
        if chosen_fn == 16:
            if "政治活動費の内訳" in hint:
                chosen_fn = 15
            elif hint and not any(k in hint for k in ("交付金", "本部", "供与", "16号")):
                has_later_15_or_16 = any(
                    pages_info[k].get("detected_form_no") in (15, 16)
                    for k in range(i + 1, n)
                )
                if has_later_15_or_16 or (i > 0 and any(k in raw_hints[i - 1] for k in ("政治活動費", "その他の支出"))):
                    chosen_fn = None
        # Guard against その17 false assignment on income/expense detail pages lacking asset summary markers
        if chosen_fn == 17:
            has_detail_marker = any(
                k in hint for k in ("寄附", "その他の寄附", "寄附者の区分", "支出を受けた者", "政治活動費の内訳", "経常経費の内訳")
            )
            has_asset_marker = any(
                k in hint for k in ("資産等の", "資産の", "土地", "建物", "預金", "金銭信託", "敷金", "施設の利用権", "借入金")
            )
            if has_detail_marker and not has_asset_marker:
                chosen_fn = None
        ord_val = _form_to_ordinal(chosen_fn)
        if ord_val == 1:
            ord_val = None
        if ord_val is not None:
            if ord_val == 20 and ("宣誓書" in hint or det_fn == 20):
                weight += 1
            candidates[i] = (ord_val, weight)

    # Longest Non-Decreasing Subsequence (DP) over i > 0 valid candidates (2..22)
    # NOTE: Do NOT mutate single-digit candidates (e.g. 7 -> 17) before DP; a single
    # false form=10 page early in a multi-part report would cascade 7->17 across
    # hundreds of genuine その7 pages and clamp the entire rest of the report.
    valid_indices = [i for i in range(1, n) if resolved[i] is None and candidates[i] is not None]
    if valid_indices:
        m = len(valid_indices)
        dp = [candidates[idx][1] for idx in valid_indices]
        prev_idx = [-1] * m
        for a in range(m):
            ia = valid_indices[a]
            oa, wa = candidates[ia]  # type: ignore[misc]
            for b in range(a):
                ib = valid_indices[b]
                ob, _wb = candidates[ib]  # type: ignore[misc]
                if ob <= oa and dp[b] + wa >= dp[a]:
                    # Keep only the first occurrence of singleton summary/oath forms unless contiguous
                    if oa in (2, 13, 20) and ob == oa and ia != ib + 1:
                        continue
                    dp[a] = dp[b] + wa
                    prev_idx[a] = b
        best_pos = max(range(m), key=lambda k: (dp[k], k))
        kept_indices = set()
        cur = best_pos
        while cur != -1:
            kept_indices.add(valid_indices[cur])
            cur = prev_idx[cur]
        for idx in kept_indices:
            resolved[idx] = candidates[idx][0]  # type: ignore[index]

    # Precompute next confirmed ordinal (>=1) for gap-filling & continuation propagation
    next_ord_arr: List[int] = [22] * n
    cur_next = 22
    for i in range(n - 1, -1, -1):
        next_ord_arr[i] = cur_next
        if resolved[i] is not None and resolved[i] >= 1:
            cur_next = resolved[i]

    prev_ord = 1
    repeatable_detail = set(range(3, 13)) | {14, 15, 16, 18, 19, 21, 22}
    for i in range(1, n):
        rv = resolved[i]
        if rv is not None:
            if rv >= 1:
                prev_ord = rv
            continue
        if is_attach_list[i]:
            resolved[i] = 0
            continue
        p = pages_info[i]
        part_no = int(p.get("part_no") or 1)
        page_no = int(p.get("page_no") or 1)
        nxt = next_ord_arr[i]

        # Post-DP isolated single-digit recovery (e.g. 8->18, 9->19, 7->17 only with asset vocab)
        orig_cand = candidates[i][0] if candidates[i] is not None else None
        if (
            orig_cand is not None
            and 2 <= orig_cand <= 9
            and prev_ord >= 13
            and prev_ord <= (10 + orig_cand) <= nxt
        ):
            promoted = 10 + orig_cand
            is_detail_hint = any(k in raw_hints[i] for k in ("寄附", "その他の寄附", "支出を受けた者", "政治活動費", "経常経費"))
            if promoted != 17 or (
                not is_detail_hint
                and (prev_ord == 17 or any(k in raw_hints[i] for k in ("資産", "土地", "建物", "預金", "借入金", "有無")))
            ):
                resolved[i] = promoted
                prev_ord = promoted
                continue

        if part_no == 1 and page_no == 2 and (has_rows_list[i] or "収支" in raw_hints[i] or "繰越" in raw_hints[i]) and nxt >= 2:
            resolved[i] = 2
            prev_ord = 2
        elif prev_ord == nxt and 2 <= prev_ord <= 22:
            resolved[i] = prev_ord
        elif has_rows_list[i] and prev_ord in repeatable_detail and prev_ord <= nxt:
            resolved[i] = prev_ord

    # Classify trailing blank/note/attachment sheets after その17 / その20 as 0 (non-form) rather than NULL
    cur_ord_tail = 1
    for i in range(1, n):
        rv = resolved[i]
        if rv is not None:
            if rv >= 1:
                cur_ord_tail = rv
            continue
        if (not has_rows_list[i]) or cur_ord_tail >= 17:
            resolved[i] = 0

    return [_ordinal_to_form(v) for v in resolved]


def _infer_form_no_from_section(section_type: Optional[str]) -> Optional[int]:
    if not section_type:
        return None
    s = unicodedata.normalize("NFKC", str(section_type))
    if "15号様式" in s:
        return 1015
    if "16号様式" in s:
        return 1016
    m = re.search(r"その(\d+)", s)
    if m:
        return int(m.group(1))
    return None


_SUBTOTAL_FOOTER_DETAIL_RE = re.compile(
    r"(?:この[頁ページ]{0,3}の[ハ小合]?[計記言音]|このの計|本頁上記の?[小ハ]?[計記言]|上記の小計|最後の頁に記載|5万[円コ1]?未満|すべて個別に記載|二の糸|からの年間5万円を超える寄附|団体は1万円を超える|万円以上の\(国会議員関係|^(?:小計|合計|計|頁計|ページ計|本頁上記の小計|上記の小計|別紙明細|別紙明細書)$)"
)


def _classify_row_kind(row: Dict[str, Any], allowed: Sequence[str] = ("detail", "page_subtotal", "other_aggregate", "total")) -> str:
    from ..cleansing.name import is_subtotal_leak_name

    txt = unicodedata.normalize("NFKC", " ".join(
        str(row.get(k) or "") for k in ("item_name", "payer_or_payee", "remarks", "raw_text")
    ))
    comp = re.sub(r"[\s\|｜]+", "", txt)
    nm_raw = str(row.get("payer_or_payee") or row.get("item_name") or "")
    nm_comp = re.sub(r"[\s\|｜]+", "", unicodedata.normalize("NFKC", str(row.get("payer_or_payee") or "")))
    if (
        "page_subtotal" in allowed
        and (
            _SUBTOTAL_FOOTER_DETAIL_RE.search(nm_comp)
            or _SUBTOTAL_FOOTER_DETAIL_RE.search(comp)
            or (not row.get("date_str") and re.fullmatch(r"(?:そ)?の1[456]", nm_comp))
            or (not row.get("date_str") and is_subtotal_leak_name(nm_raw))
        )
    ):
        return "page_subtotal"
    explicit = row.get("row_kind")
    if explicit in allowed:
        return str(explicit)
    if (
        any(k in comp for k in ("この頁の小計", "この頁計", "この小計", "この計", "頁の小計", "本頁上記の小計", "本頁上記小計", "上記の小計", "(小計)", "小言十"))
        or comp in ("小計", "このいな")
        or (comp.startswith(("この頁", "の頁")) and any(k in comp for k in ("ハ計", "ハ詳", "小筆", "小量", "い計", "頁の一", "小言", "この")))
    ):
        return "page_subtotal" if "page_subtotal" in allowed else "detail"
    if any(k in comp for k in ("その他の寄附", "の他の寄附", "そ他寄附", "その他寄附", "その他の支出", "の他の支出", "そ他支出", "その他支出", "1件10万円未満", "1件5万円未満")) and not row.get("date_str"):
        return "other_aggregate" if "other_aggregate" in allowed else "detail"
    if ("合計" in comp or "総計" in comp or "△計" in comp or "合合計" in comp or "計合計" in comp) and not row.get("date_str") and any(
        k in str(row.get("item_name") or row.get("payer_or_payee") or "") for k in ("合計", "総計", "計", "合")
    ):
        return "total" if "total" in allowed else "detail"
    return "detail"
