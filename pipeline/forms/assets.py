# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.assets` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

from .classifier import (
    FORM_SPECS,
)
from .cover import (
    _CHECKED_GLYPHS,
    _clean_cover_value,
    _detect_checkbox_in_texts,
)

_SON17_TEMPLATE_ITEMS: Tuple[Tuple[str, str, str], ...] = (
    ("ア", "土地", r"土地(?!の賃借権)"),
    ("イ", "建物", r"建物(?!の所有)"),
    ("ウ", "建物の所有を目的とする地上権又は土地の賃借権", r"地上権|賃借権"),
    ("エ", "取得の価額が100万円を超える動産", r"動産|^[工エ]取"),
    ("オ", "預金又は貯金", r"預金|貯金|普通預金|当金|^[オォす]損?預?金"),
    ("カ", "金銭信託", r"金銭信託|金.*信託|[カ力]金"),
    ("キ", "証券会社等に預託している有価証券", r"有価証券|証\s*券|証\s*巻"),
    ("ク", "出資による権利", r"出資による権利|出.*権利"),
    ("ケ", "貸付先ごとの残高が100万円を超える貸付金", r"貸付金"),
    ("コ", "支払われた金額が100万円を超える敷金", r"敷金"),
    ("サ", "取得の価額が100万円を超える施設の利用に関する権利", r"施設の利用|利用に関する[権程]|政科の価値"),
    ("シ", "借入先ごとの残高が100万円を超える借入金", r"借入金"),
)


_SON17_EMPTY_BOX_TOKENS = frozenset({"", "□", "☐", "ロ", "口", ".", "・", "-"})


_SON17_MARKED_BOX_OCR_TOKENS = frozenset({
    "■", "☑", "☒", "✓", "✔", "●", "◆", "レ",
    "囚", "図", "回", "四", "同", "困", "固", "目",
    "51", "15", "5", "IZ", "Z", "IV", "V",
})


def parse_son17_asset_summary(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
    asset_hints: Optional[Dict[str, int]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Parse その17（資産等の状況）checklist (ア〜シ) without mistaking 有/無 checkboxes for yen amounts."""
    section = FORM_SPECS[17]["title"]
    rows: List[Dict[str, Any]] = []
    seen = set()

    # Locate 有 / 無 column indices from table header row (or infer columns 1/2 when square marks present)
    col_yes: Optional[int] = None
    col_no: Optional[int] = None
    for grid_row in recognized_grid or []:
        texts = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", c[0] or "")) for c in grid_row]
        if "有" in texts and "無" in texts:
            col_yes = texts.index("有")
            col_no = texts.index("無")
            break
    if col_yes is None:
        box_tokens = _SON17_EMPTY_BOX_TOKENS | _SON17_MARKED_BOX_OCR_TOKENS
        for grid_row in recognized_grid or []:
            if len(grid_row) >= 3:
                c0 = re.sub(r"\s+", "", unicodedata.normalize("NFKC", grid_row[0][0] or ""))
                c1 = re.sub(r"\s+", "", unicodedata.normalize("NFKC", grid_row[1][0] or ""))
                c2 = re.sub(r"\s+", "", unicodedata.normalize("NFKC", grid_row[2][0] or ""))
                if (c0.startswith(("ア", "イ", "ウ")) or "土地" in c0) and (c1 in box_tokens and c2 in box_tokens) and (c1 != "" or c2 != ""):
                    col_yes, col_no = 1, 2
                    break

    def _scan_line(texts_in_row: List[str], conf: Optional[float]) -> None:
        raw_joined = " | ".join(t for t in texts_in_row if t)
        comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw_joined))
        if not comp:
            return
        for ikey, iname, pat in _SON17_TEMPLATE_ITEMS:
            if ikey in seen:
                continue
            if re.match(rf"^(?:\({ikey}\)|{ikey}[.\s　])", comp) or re.search(pat, comp):
                has_asset: Optional[int] = None
                if col_yes is not None and col_no is not None and max(col_yes, col_no) < len(texts_in_row):
                    y_tok = re.sub(r"\s+", "", unicodedata.normalize("NFKC", texts_in_row[col_yes] or ""))
                    n_tok = re.sub(r"\s+", "", unicodedata.normalize("NFKC", texts_in_row[col_no] or ""))
                    y_checked = any(g in y_tok for g in _CHECKED_GLYPHS)
                    n_checked = any(g in n_tok for g in _CHECKED_GLYPHS)
                    if y_checked and not n_checked:
                        has_asset = 1
                    elif n_checked and not y_checked:
                        has_asset = 0
                    elif y_tok in _SON17_EMPTY_BOX_TOKENS and n_tok in _SON17_MARKED_BOX_OCR_TOKENS:
                        has_asset = 0
                    elif n_tok in _SON17_EMPTY_BOX_TOKENS and y_tok in _SON17_MARKED_BOX_OCR_TOKENS:
                        has_asset = 1
                else:
                    if re.search(r"[■☑✔✓●◆]\s*有", comp):
                        has_asset = 1
                    elif re.search(r"[■☑✔✓●◆]\s*無", comp):
                        has_asset = 0
                if has_asset is None and asset_hints and asset_hints.get(ikey) in (0, 1):
                    has_asset = int(asset_hints[ikey])
                seen.add(ikey)
                rows.append({
                    "section_type": section,
                    "item_key": ikey,
                    "item_name": iname,
                    "has_asset": has_asset,
                    "amount_candidates": [],
                    "date_str": None,
                    "payer_or_payee": None,
                    "address": None,
                    "occupation": None,
                    "remarks": f"{ikey} {iname}: " + ("有" if has_asset == 1 else "無" if has_asset == 0 else "未判定"),
                    "raw_text": raw_joined,
                    "confidence": conf,
                })
                break

    for grid_row in recognized_grid or []:
        texts = [normalize_text(c[0]) or "" for c in grid_row]
        confs = [float(c[1]) for c in grid_row if normalize_text(c[0])]
        _scan_line(texts, float(min(confs)) if confs else None)

    for ln in (fallback_text or "").splitlines():
        nt = normalize_text(ln)
        if nt:
            _scan_line([nt], None)

    return rows, None


def parse_son20_oath(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Parse その20（宣誓書）metadata into both extracted_rows format and structured fields."""
    section = FORM_SPECS[20]["title"]
    lines: List[str] = []
    confs: List[float] = []
    for r in recognized_grid or []:
        parts = []
        for txt, cf in r:
            nt = normalize_text(txt)
            if nt:
                parts.append(nt)
                confs.append(float(cf))
        if parts:
            lines.append(" ".join(parts))
    for ln in (fallback_text or "").splitlines():
        nt = normalize_text(ln)
        if nt and nt not in lines:
            lines.append(nt)

    joined = "\n".join(lines)
    norm_all = unicodedata.normalize("NFKC", joined)
    submission_date_raw: Optional[str] = None
    treasurer_name_raw: Optional[str] = None
    authority_name_raw: Optional[str] = None
    oath_statement: Optional[str] = None

    m_date = re.search(r"((?:令和|平成|昭和)?\s*\d{1,2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)", norm_all)
    if m_date:
        submission_date_raw = re.sub(r"\s+", "", m_date.group(1))
    m_auth = re.search(r"([^\s\n]+(?:総務大臣|選挙管理委員会))", norm_all)
    if m_auth:
        authority_name_raw = m_auth.group(1).strip()
    m_treas = re.search(r"会計責任者(?:の氏名)?\s*[:：]?\s*([^\n]+)", norm_all)
    if m_treas:
        treasurer_name_raw = _clean_cover_value(m_treas.group(1))
    attach_receipts = _detect_checkbox_in_texts(lines, r"領収書等の写し")
    attach_audit_opinion = _detect_checkbox_in_texts(lines, r"監査意見書")
    attach_political_audit_report = _detect_checkbox_in_texts(lines, r"政治資金監査報告書")
    attach_confirmation_doc = _detect_checkbox_in_texts(lines, r"確認書")

    m_org = re.search(r"政治団体の名称\s*[:：]?\s*([^\n]+)", norm_all)
    org_name_raw = _clean_cover_value(m_org.group(1)) if m_org else None
    m_rep = re.search(r"代表者(?:の氏名)?\s*[:：]?\s*([^\n]+)", norm_all)
    representative_name_raw = _clean_cover_value(m_rep.group(1)) if m_rep else None

    conf_val = float(min(confs)) if confs else None
    summary_row = {
        "section_type": section,
        "item_name": "宣誓書",
        "amount_candidates": [],
        "date_str": submission_date_raw,
        "payer_or_payee": treasurer_name_raw,
        "address": None,
        "occupation": None,
        "remarks": authority_name_raw,
        "raw_text": joined or None,
        "confidence": conf_val,
        "_structured_son20": {
            "attach_receipts": attach_receipts,
            "attach_audit_opinion": attach_audit_opinion,
            "attach_political_audit_report": attach_political_audit_report,
            "attach_confirmation_doc": attach_confirmation_doc,
            "oath_date_str": submission_date_raw,
            "oath_date_iso": None,
            "org_name_raw": org_name_raw,
            "treasurer_name_raw": treasurer_name_raw,
            "has_treasurer_seal": None,
            "representative_name_raw": representative_name_raw,
            "has_representative_seal": None,
            "confidence": conf_val,
            "raw_text": joined or None,
        },
    }
    return ([summary_row] if (joined or submission_date_raw or treasurer_name_raw or authority_name_raw) else []), None
