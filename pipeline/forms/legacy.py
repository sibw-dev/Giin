# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.legacy` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

from .amount_cells import (
    _EMPTY_MILLION_HDR_RE,
    _JP_CHARS_RE,
    _is_row_index_token,
    extract_row_amount_candidates,
    join_split_amount_cells,
)
from .classifier import (
    FORM_SPECS,
    _DATE_CELL_RE,
    _ORG_CATEGORY_CHOICES,
    _SONO2_KEYWORDS,
)

def parse_son1_cover(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
) -> List[Dict[str, Any]]:
    """Extract organization name and category marks from page 1 (その1 表紙)."""
    all_lines: List[Tuple[str, float]] = []
    for row in recognized_grid:
        non_empty = [(normalize_text(t), c) for t, c in row if normalize_text(t)]
        if non_empty:
            joined = " | ".join(t for t, _ in non_empty if t)
            conf = float(min(c for _, c in non_empty))
            all_lines.append((joined, conf))

    if not all_lines and fallback_text:
        for ln in fallback_text.splitlines():
            nt = normalize_text(ln)
            if nt:
                all_lines.append((nt, 1.0))

    org_name: Optional[str] = None
    org_name_conf = 1.0
    categories: List[str] = []
    cat_conf = 1.0

    for idx, (line, conf) in enumerate(all_lines):
        if "政治団体の名称" in line and org_name is None:
            after = line.split("政治団体の名称", 1)[1].lstrip(" |:：")
            if after and len(after) >= 2 and "ふりがな" not in after:
                org_name = after
                org_name_conf = conf
            elif idx + 1 < len(all_lines):
                cand = all_lines[idx + 1][0]
                if "区分" not in cand and "所在地" not in cand:
                    org_name = cand
                    org_name_conf = all_lines[idx + 1][1]

        for cat in _ORG_CATEGORY_CHOICES:
            if (f"■{cat}" in line or f"■ {cat}" in line or f"☑{cat}" in line or f"●{cat}" in line) and cat not in categories:
                categories.append(cat)
                cat_conf = min(cat_conf, conf)

    out: List[Dict[str, Any]] = []
    section = FORM_SPECS[1]["title"]
    if org_name:
        out.append(
            {
                "section_type": section,
                "item_name": "政治団体の名称",
                "amount_candidates": [],
                "date_str": None,
                "payer_or_payee": org_name,
                "address": None,
                "occupation": None,
                "remarks": None,
                "raw_text": f"政治団体の名称 | {org_name}",
                "confidence": org_name_conf,
            }
        )
    if categories:
        cat_str = "・".join(categories)
        out.append(
            {
                "section_type": section,
                "item_name": "政治団体の区分",
                "amount_candidates": [],
                "date_str": None,
                "payer_or_payee": None,
                "address": None,
                "occupation": None,
                "remarks": cat_str,
                "raw_text": f"政治団体の区分 | {cat_str}",
                "confidence": cat_conf,
            }
        )

    # Fallback: preserve informative lines if structured labels weren't matched
    if not out:
        for line, conf in all_lines[:20]:
            out.append(
                {
                    "section_type": section,
                    "item_name": line[:80],
                    "amount_candidates": [],
                    "date_str": None,
                    "payer_or_payee": None,
                    "address": None,
                    "occupation": None,
                    "remarks": None,
                    "raw_text": line,
                    "confidence": conf,
                }
            )
    return out


_SON13_KEYWORDS = (
    "経常経費",
    "人件費",
    "光熱水費",
    "備品・消耗品費",
    "備品消耗品費",
    "事務所費",
    "政治活動費",
    "組織活動費",
    "選挙関係費",
    "機関紙誌",
    "宣伝事業費",
    "パーティー開催事業費",
    "その他の事業費",
    "調査研究費",
    "寄附・交付金",
    "寄附交付金",
    "その他の経費",
    "支出総額",
    "翌年への繰越額",
)


_SON2_DUAL_RIGHT_MARKERS = (
    "II",
    "Ⅱ",
    "支出総額",
    "支出額",
    "経常経費",
    "人件費",
    "(1)費",
    "光熱水費",
    "(2)水費",
    "備品",
    "事務所費",
    "(4)所費",
    "政治活動費",
    "組織活動費",
    "選挙関係費",
    "機関紙誌の発行事業費",
    "宣伝事業費",
    "政治資金パーティー開催事業費",
    "その他の事業費",
    "調査研究費",
    "寄附・交付金",
    "その他の経費",
    "翌年への繰越額",
)


_KANAGAWA_CODE_RE = re.compile(r"^(?:0[1-9]|1\d|2[0-5])$")


_KANAGAWA_ZERO_CODE_RE = re.compile(r"^0[1-9]$")


_ISHIKAWA_CODE_RE = re.compile(r"^(?:0[1-9]0|1[0-9]0|2[0-5]0|80[01]|900)$")


_OSAKA_SINGLE_CODE_RE = re.compile(r"^(?:0[1-9]00|1[0-9]00|2[0-5]00|80[01]0|9000)$")


_CIRCLED_NUM_RE = re.compile(r"[\u2460-\u2473\u3251-\u325f\u2776-\u277f]+")


_CIRCLED_FORMULA_CELL_RE = re.compile(
    r"^[\s\(（\+\-＋－−×=＝]*[\u2460-\u2473\u3251-\u325f\u2776-\u277f]+[\s\+\-＋－−×=＝\u2460-\u2473\u3251-\u325f\u2776-\u277f\)）]*$"
)


def _strip_circled_symbol_cells(cells: List[Tuple[str, float]]) -> List[Tuple[str, float]]:
    """Strip standalone circled formula/row markers (⑤, ⑫, ⑬, ⑯, ①+②) BEFORE NFKC decomposes them to digits."""
    out: List[Tuple[str, float]] = []
    for raw_txt, conf in cells:
        s = str(raw_txt or "").strip()
        if not s:
            out.append((raw_txt, conf))
            continue
        if _CIRCLED_FORMULA_CELL_RE.fullmatch(s):
            continue
        if _CIRCLED_NUM_RE.search(s) and re.search(r"[\u3040-\u9fff]", s):
            cleaned = _CIRCLED_NUM_RE.sub("", s).strip()
            out.append((cleaned, conf))
        elif _CIRCLED_NUM_RE.search(s) and not re.search(r"[0-9０-９]{2,}", s):
            cleaned = _CIRCLED_NUM_RE.sub("", s).strip()
            if cleaned:
                out.append((cleaned, conf))
        else:
            out.append((raw_txt, conf))
    return out


def _detect_pref_code_layout(recognized_grid: List[List[Tuple[str, float]]]) -> Dict[str, bool]:
    """Detect page-level Kanagawa (01..25), Chiba (0|[1-9]|0), Ishikawa (010..250/800/801/900), or Osaka (4-box / 4-digit) code columns."""
    kanagawa_zero_codes: set = set()
    kanagawa_all_codes: set = set()
    chiba_codes: set = set()
    osaka_codes: set = set()
    osaka_single_codes: set = set()
    ishikawa_codes: set = set()
    for row in recognized_grid or []:
        comps = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", c[0] or "")) for c in row]
        row_joined = "".join(comps)
        has_jp = bool(re.search(r"[\u3040-\u9fff]", row_joined))
        if not has_jp and not any(
            _KANAGAWA_ZERO_CODE_RE.fullmatch(cp) or _ISHIKAWA_CODE_RE.fullmatch(cp) or _OSAKA_SINGLE_CODE_RE.fullmatch(cp)
            for cp in comps
        ):
            continue
        for idx, cp in enumerate(comps):
            if _KANAGAWA_ZERO_CODE_RE.fullmatch(cp) and idx + 1 < len(comps):
                kanagawa_zero_codes.add(cp)
            if _KANAGAWA_CODE_RE.fullmatch(cp) and idx + 1 < len(comps):
                kanagawa_all_codes.add(cp)
            if _ISHIKAWA_CODE_RE.fullmatch(cp) and (idx + 1 < len(comps) or cp in ("800", "801")):
                ishikawa_codes.add(cp)
            if _OSAKA_SINGLE_CODE_RE.fullmatch(cp) and (idx + 1 < len(comps) or cp in ("8000", "8010")):
                osaka_single_codes.add(cp)
        for idx in range(len(comps) - 3):
            c0, c1, c2, c3 = comps[idx], comps[idx + 1], comps[idx + 2], comps[idx + 3]
            if (
                c0 in ("0", "1", "2")
                and len(c1) == 1 and c1.isdigit()
                and c2 == "0"
                and len(c3) == 1 and c3.isdigit()
                and 1 <= int(c0 + c1) <= 25
            ) or (c0 in ("8", "9") and c1 in ("0", "1", "2") and c2 in ("0", "1") and c3 == "0"):
                osaka_codes.add((c0, c1, c2, c3))
                break
        for idx in range(len(comps) - 2):
            c0, c1, c2 = comps[idx], comps[idx + 1], comps[idx + 2]
            if (
                c0 in ("0", "1", "2")
                and len(c1) == 1 and c1.isdigit()
                and c2 == "0"
                and 1 <= int(c0 + c1) <= 25
            ) or (c0 in ("8", "9") and c1 == "0" and c2 in ("0", "1")):
                chiba_codes.add((c0, c1, c2))
                break
    is_osaka4 = len(osaka_codes) >= 4 and len(osaka_codes) >= len(chiba_codes) - 2
    is_osaka_single = len(osaka_single_codes) >= 3 or {"8000", "8010"}.issubset(osaka_single_codes)
    is_ishikawa3 = len(ishikawa_codes) >= 3 or {"800", "801"}.issubset(ishikawa_codes)
    is_kanagawa = len(kanagawa_zero_codes) >= 4 or (len(kanagawa_zero_codes) >= 2 and len(kanagawa_all_codes) >= 4)
    return {
        "osaka4": is_osaka4,
        "osaka_single": is_osaka_single,
        "ishikawa3": is_ishikawa3,
        "kanagawa": is_kanagawa,
        "chiba": (not is_osaka4) and len(chiba_codes) >= 4,
    }


def _strip_pref_code_from_row(
    cells: List[Tuple[str, float]],
    pref_layout: Optional[Dict[str, bool]],
) -> List[Tuple[str, float]]:
    """Strip Kanagawa/Chiba/Ishikawa/Osaka row-code cells while preserving preceding labels and trailing amounts."""
    if not pref_layout or not cells:
        return cells
    comps = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", c[0] or "")) for c in cells]
    if pref_layout.get("osaka4"):
        for idx in range(len(comps) - 3):
            c0, c1, c2, c3 = comps[idx], comps[idx + 1], comps[idx + 2], comps[idx + 3]
            if (
                c0 in ("0", "1", "2")
                and len(c1) == 1 and c1.isdigit()
                and c2 == "0"
                and len(c3) == 1 and c3.isdigit()
                and 1 <= int(c0 + c1) <= 25
            ) or (c0 in ("8", "9") and c1 in ("0", "1", "2") and c2 in ("0", "1") and c3 == "0"):
                kept = [c for c in cells[:idx] if re.search(r"[\u3040-\u9fff]", unicodedata.normalize("NFKC", c[0] or ""))]
                return kept + list(cells[idx + 4 :])
    if pref_layout.get("osaka_single"):
        for idx, cp in enumerate(comps):
            if not _OSAKA_SINGLE_CODE_RE.fullmatch(cp):
                continue
            if idx + 1 >= len(cells) and not re.fullmatch(r"0[1-9]00", cp):
                continue
            if any(("," in (cells[p][0] or "") or "円" in (cells[p][0] or "")) for p in range(idx)):
                break
            kept = [c for c in cells[:idx] if re.search(r"[\u3040-\u9fff]", unicodedata.normalize("NFKC", c[0] or ""))]
            return kept + list(cells[idx + 1 :])
    if pref_layout.get("chiba"):
        for idx in range(len(comps) - 2):
            c0, c1, c2 = comps[idx], comps[idx + 1], comps[idx + 2]
            if (
                c0 in ("0", "1", "2")
                and len(c1) == 1 and c1.isdigit()
                and c2 == "0"
                and 1 <= int(c0 + c1) <= 25
            ) or (c0 in ("8", "9") and c1 == "0" and c2 in ("0", "1")):
                kept = [c for c in cells[:idx] if re.search(r"[\u3040-\u9fff]", unicodedata.normalize("NFKC", c[0] or ""))]
                return kept + list(cells[idx + 3 :])
    if pref_layout.get("ishikawa3"):
        for idx, cp in enumerate(comps):
            if not _ISHIKAWA_CODE_RE.fullmatch(cp):
                continue
            if idx + 1 >= len(cells) and not re.fullmatch(r"0[1-9]0", cp):
                continue
            if any(("," in (cells[p][0] or "") or "円" in (cells[p][0] or "")) for p in range(idx)):
                break
            kept = [c for c in cells[:idx] if re.search(r"[\u3040-\u9fff]", unicodedata.normalize("NFKC", c[0] or ""))]
            return kept + list(cells[idx + 1 :])
    if pref_layout.get("kanagawa"):
        for idx, cp in enumerate(comps):
            if not _KANAGAWA_CODE_RE.fullmatch(cp):
                continue
            # Ensure we do not strip a legitimate 2-digit amount after multi-box money cells already started
            if any(("," in (cells[p][0] or "") or "円" in (cells[p][0] or "") or len(re.sub(r"\D", "", comps[p])) >= 3 and re.search(r"\d\s+\d", unicodedata.normalize("NFKC", cells[p][0] or ""))) for p in range(idx)):
                break
            kept = [c for c in cells[:idx] if re.search(r"[\u3040-\u9fff]", unicodedata.normalize("NFKC", c[0] or ""))]
            return kept + list(cells[idx + 1 :])
    return cells


def _extract_summary_half_row(
    cells: List[Tuple[str, float]],
    section: str,
    keywords: Tuple[str, ...],
    pref_layout: Optional[Dict[str, bool]] = None,
) -> Optional[Dict[str, Any]]:
    raw_row_text = " | ".join(normalize_text(c[0]) or "" for c in cells if normalize_text(c[0]))
    if pref_layout:
        cells = _strip_pref_code_from_row(cells, pref_layout)
    cells = _strip_circled_symbol_cells(cells)
    texts = [normalize_text(c[0]) or "" for c in cells]
    non_empty = [t for t in texts if t]
    if not non_empty:
        return None
    conf = float(min(c[1] for c in cells if normalize_text(c[0])))

    # Pick first descriptive label and accumulate split multi-cell label tokens before amount columns
    label_idx = 0
    label = non_empty[0]
    for i, t in enumerate(texts):
        if not t:
            continue
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", t))
        if re.fullmatch(r"(?:I{1,2}|[ⅠⅡ]|[1-6]|[ア-オ]|\(\d+\))", compact):
            continue
        label_parts = [t]
        amt_start_idx = i + 1
        for j in range(i + 1, len(texts)):
            tj = texts[j]
            if not tj:
                amt_start_idx = j + 1
                continue
            tc = re.sub(r"\s+", "", unicodedata.normalize("NFKC", tj))
            if (
                re.search(r"\d{2,}|\d,\s*\d", tc)
                or re.fullmatch(r"[0-9゜\u309a°〇○|｜]+", tc)
                or bool(re.match(r"^\d+(?:\s|$)", unicodedata.normalize("NFKC", tj).strip()))
                or "円" in tc
                or _EMPTY_MILLION_HDR_RE.match(tc)
                or tc in ("十億", "千", "千億", "千円")
                or (re.search(r"\d", tc) and not re.search(r"[\u3040-\u9fff\)]", tc))
            ):
                break
            label_parts.append(tj)
            amt_start_idx = j + 1
        label = " ".join(label_parts)
        label_idx = amt_start_idx - 1
        break

    amt: Optional[int] = None
    cands_out: List[int] = []
    if label_idx + 1 < len(texts):
        amt = join_split_amount_cells(texts[label_idx + 1 :], allow_zero=True)
        if amt is not None:
            cands_out.append(amt)
        raw_tail_cells = [str(c[0] or "") for c in cells[label_idx + 1 :]]
        if any("⟦STRIKE:" in rc for rc in raw_tail_cells):
            for cv in extract_row_amount_candidates(raw_tail_cells, allow_zero=True, include_summary_trims=True):
                if cv not in cands_out:
                    cands_out.append(cv)
    if amt is None:
        for t in reversed(non_empty):
            t_norm = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", unicodedata.normalize("NFKC", t))
            cands = extract_amount_candidates(t_norm, require_currency_or_hundreds=True)
            if cands:
                amt = cands[-1]
                break
            m_dot = re.search(r"\b(\d{1,3}(?:\.\s*\d{3})+)\b", t_norm)
            if m_dot:
                amt = int(re.sub(r"[\.\s]", "", m_dot.group(1)))
                break
        if amt is None and any(re.fullmatch(r"[\s゜\u309a°〇○]+", unicodedata.normalize("NFKC", t)) for t in texts[label_idx + 1 :]):
            amt = 0

    compact_lbl = re.sub(r"\s+", "", unicodedata.normalize("NFKC", label))
    is_summary_key = any(kw in compact_lbl for kw in keywords)
    if not is_summary_key and amt is None:
        return None

    return {
        "section_type": section,
        "item_name": label,
        "amount_candidates": cands_out if cands_out else ([amt] if amt is not None else []),
        "date_str": None,
        "payer_or_payee": None,
        "address": None,
        "occupation": None,
        "remarks": None,
        "raw_text": raw_row_text or " | ".join(non_empty),
        "cleaned_raw_text": " | ".join(non_empty),
        "confidence": conf,
    }


def _find_dual_column_split(row: List[Tuple[str, float]]) -> Optional[int]:
    """Detect right-side expense start column index in a dual-column その2都 row."""
    seen_left_text = False
    for idx, (raw_txt, _conf) in enumerate(row):
        nt = normalize_text(raw_txt) or ""
        if not nt:
            continue
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", nt))
        if idx >= 2 and seen_left_text:
            if compact in ("II", "Ⅱ") or ("小計" in compact and "(ア" not in compact and "ア)" not in compact) or any(kw in compact for kw in _SON2_DUAL_RIGHT_MARKERS):
                # Include immediately preceding bare right-side section marker (e.g. '1', '2', '(1)')
                for p in range(idx - 1, max(1, idx - 3), -1):
                    pnt = normalize_text(row[p][0]) or ""
                    if not pnt:
                        continue
                    pc = re.sub(r"\s+", "", unicodedata.normalize("NFKC", pnt))
                    if re.fullmatch(r"(?:I{1,2}|[ⅠⅡ]|[1-6]|[ア-オ]|\(\d+\))", pc):
                        return p
                    break
                return idx
        seen_left_text = True
    return None


def parse_son2_summary(
    recognized_grid: List[List[Tuple[str, float]]],
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Extract summary income/expense totals from その2（全国） or dual-column その2都."""
    section = FORM_SPECS[2]["title"]
    rows: List[Dict[str, Any]] = []
    income_total: Optional[int] = None
    all_keywords = _SONO2_KEYWORDS + _SON13_KEYWORDS + ("小計", "合計")
    pref_layout = _detect_pref_code_layout(recognized_grid)

    pending_prev_amount: Optional[int] = None
    for row in recognized_grid:
        split_idx = _find_dual_column_split(row)
        halves = [row[:split_idx], row[split_idx:]] if split_idx is not None else [row]
        if split_idx is None:
            row_for_amt = _strip_circled_symbol_cells(_strip_pref_code_from_row(row, pref_layout))
            texts_only = [normalize_text(c[0]) or "" for c in row_for_amt if normalize_text(c[0])]
            joined_s = " ".join(texts_only)
            if texts_only and not re.search(r"[\u3040-\u9fff]", joined_s):
                cand_amt = join_split_amount_cells(texts_only, allow_zero=True)
                if cand_amt is not None and not any(kw in joined_s for kw in all_keywords):
                    prev_lbl_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(rows[-1].get("item_name") or ""))) if rows else ""
                    if rows and ("前年からの繰越" in prev_lbl_comp or "前年からの" in prev_lbl_comp) and rows[-1].get("amount_candidates"):
                        # Tochigi blank-label 本年の収入額 row right after 前年からの繰越額
                        rows.append({
                            "section_type": section,
                            "item_name": "",
                            "amount_candidates": [cand_amt],
                            "date_str": None,
                            "payer_or_payee": None,
                            "address": None,
                            "occupation": None,
                            "remarks": None,
                            "raw_text": " | ".join(texts_only),
                            "cleaned_raw_text": " | ".join(texts_only),
                            "confidence": float(min(c[1] for c in row_for_amt if normalize_text(c[0]))),
                        })
                        pending_prev_amount = None
                        continue
                    pending_prev_amount = cand_amt
                    continue
        for half in halves:
            rec = _extract_summary_half_row(half, section, all_keywords, pref_layout=pref_layout)
            if rec is None:
                continue
            if not rec["amount_candidates"] and pending_prev_amount is not None:
                rec["amount_candidates"] = [pending_prev_amount]
                pending_prev_amount = None
            else:
                pending_prev_amount = None
            compact_lbl = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec["item_name"] or ""))
            if "収入総額" in compact_lbl and rec["amount_candidates"]:
                income_total = rec["amount_candidates"][0]
            rows.append(rec)
    return rows, income_total


def parse_son13_expense_summary(
    recognized_grid: List[List[Tuple[str, float]]],
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Extract expense summary items and total from その13（支出の総括表）."""
    section = FORM_SPECS[13]["title"]
    rows: List[Dict[str, Any]] = []
    expense_total: Optional[int] = None
    keywords = _SON13_KEYWORDS + ("小計", "合計")
    pref_layout = _detect_pref_code_layout(recognized_grid)

    pending_prev_amount: Optional[int] = None
    for row in recognized_grid:
        row_for_amt = _strip_pref_code_from_row(row, pref_layout)
        texts_only = [normalize_text(c[0]) or "" for c in row_for_amt if normalize_text(c[0])]
        joined_s = " ".join(texts_only)
        if texts_only and not re.search(r"[\u3040-\u9fff]", joined_s):
            cand_amt = join_split_amount_cells(texts_only, allow_zero=True)
            if cand_amt is not None and not any(kw in joined_s for kw in keywords):
                pending_prev_amount = cand_amt
                continue
        rec = _extract_summary_half_row(row, section, keywords, pref_layout=pref_layout)
        if rec is None:
            continue
        if (not rec["amount_candidates"] or rec["amount_candidates"] == [0]) and pending_prev_amount is not None and pending_prev_amount > 0:
            rec["amount_candidates"] = [pending_prev_amount]
            pending_prev_amount = None
        elif not rec["amount_candidates"] and pending_prev_amount is not None:
            rec["amount_candidates"] = [pending_prev_amount]
            pending_prev_amount = None
        else:
            pending_prev_amount = None
        compact_lbl = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec["item_name"] or ""))
        if ("合計" in compact_lbl or "支出総額" in compact_lbl) and rec["amount_candidates"]:
            expense_total = rec["amount_candidates"][0]
        rows.append(rec)
    return rows, expense_total


def parse_style15_no_receipt(
    recognized_grid: List[List[Tuple[str, float]]],
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Parse 15号様式（領収書等を徴し難かった支出の明細書）."""
    section = FORM_SPECS[1015]["title"]
    out: List[Dict[str, Any]] = []

    for row in recognized_grid:
        texts = [normalize_text(c[0]) or "" for c in row]
        non_empty = [t for t in texts if t]
        if not non_empty:
            continue
        joined_compact = "".join(non_empty).replace(" ", "")
        if any(
            h in joined_compact
            for h in ("支出の目的", "領収書等を徴し難かった事情", "政治団体の名称", "会計責任者の氏名", "(注")
        ):
            continue
        if joined_compact in ("項目摘要", "項目金額年月日"):
            continue

        confs = [c[1] for c in row if normalize_text(c[0])]
        conf = float(min(confs)) if confs else 1.0

        date_col: Optional[int] = None
        for idx, t in enumerate(texts):
            if t and _DATE_CELL_RE.search(t):
                date_col = idx
                break

        left_parts: List[str] = []
        amt_cands: List[int] = []
        scan_end = date_col if date_col is not None else len(texts)
        for idx in range(scan_end):
            t = texts[idx]
            if not t:
                continue
            if _is_row_index_token(t) and idx == 0:
                continue
            cands = extract_amount_candidates(t, require_currency_or_hundreds=True)
            t_no_yen = re.sub(r"[円¥￥,\.\s\d]+", "", t)
            if cands and not _JP_CHARS_RE.search(t_no_yen):
                amt_cands = cands
            elif not left_parts or (len(left_parts) == 1 and not amt_cands and not re.fullmatch(r"[\d,\.]+", t)):
                left_parts.append(t)
            else:
                amt_join = join_split_amount_cells(texts[idx:scan_end])
                if amt_join is not None and not amt_cands:
                    amt_cands = [amt_join]
                    break

        if not amt_cands and date_col is not None:
            joined_amt = join_split_amount_cells(texts[1:date_col])
            if joined_amt is not None:
                amt_cands = [joined_amt]

        item_name = " / ".join(left_parts) if left_parts else None
        date_str = texts[date_col] if date_col is not None else None
        remarks = " ".join(t for t in texts[date_col + 1 :] if t) if date_col is not None else None

        if not item_name and not amt_cands and not date_str:
            continue
        out.append(
            {
                "section_type": section,
                "item_name": item_name,
                "amount_candidates": amt_cands,
                "date_str": date_str,
                "payer_or_payee": None,
                "address": None,
                "occupation": None,
                "remarks": remarks or None,
                "raw_text": " | ".join(non_empty),
                "confidence": conf,
            }
        )
    return out, None


def parse_style16_purpose(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Parse 16号様式（振込明細書に係る支出目的書：金額列なし）."""
    section = FORM_SPECS[1016]["title"]
    out: List[Dict[str, Any]] = []

    source_rows = recognized_grid
    if not source_rows and fallback_text:
        source_rows = [[(ln, 1.0)] for ln in fallback_text.splitlines() if ln.strip()]

    for row in source_rows:
        texts = [normalize_text(c[0]) or "" for c in row]
        non_empty = [t for t in texts if t]
        if not non_empty:
            continue
        joined_compact = "".join(non_empty).replace(" ", "")
        if any(
            h in joined_compact
            for h in ("振込明細書に係る支出目的書", "第16号様式", "第１６号様式", "支出の目的", "政治団体の名称", "会計責任者の氏名", "(注")
        ):
            continue
        if joined_compact in ("項目摘要", "項目", "摘要"):
            continue

        confs = [c[1] for c in row if normalize_text(c[0])]
        conf = float(min(confs)) if confs else 1.0
        item_name = non_empty[0]
        remarks = " / ".join(non_empty[1:]) if len(non_empty) > 1 else None
        out.append(
            {
                "section_type": section,
                "item_name": item_name,
                "amount_candidates": [],
                "date_str": None,
                "payer_or_payee": None,
                "address": None,
                "occupation": None,
                "remarks": remarks,
                "raw_text": " | ".join(non_empty),
                "confidence": conf,
            }
        )
    return out, None
