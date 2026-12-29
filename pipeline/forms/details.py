# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.details` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

from ..cleansing.name import (
    DITTO_ONLY_TOKENS as _DITTO_ONLY_TOKENS,
    is_ditto_token,
    is_non_entity_reference_name,
    is_subtotal_leak_name,
    strip_attached_ditto_noise,
)
from .amount_cells import (
    _JP_CHARS_RE,
    _is_row_index_token,
    extract_row_amount_candidates,
    join_split_amount_cells,
)
from .amount_repairs import (
    apply_l05_raw_text_amount_repairs,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_leading_1_spaced_digits_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)
from .classifier import (
    FORM_SPECS,
    _ADDRESS_HINT_RE,
    _DATE_CELL_RE,
)
from .legacy import (
    parse_son13_expense_summary,
    parse_style15_no_receipt,
    parse_style16_purpose,
)

_TAIL_PUNCT_RE = re.compile(r"[\s、,\.\-・〃]+$")


_NAME_TAIL_BORDER_NOISE_RE = re.compile(r"(?<=[\u3040-\u30ff\u4e00-\u9fffA-Za-z\)）])\s+[1Iｌ\|/／\(（]+$")


_UNMATCHED_TAIL_DELIM_RE = re.compile(r"[/／\|｜\(（]+$")


_NOISY_PAREN_NUM_RE = re.compile(r"^[\(（]\d{1,4}[\)）]$")


_ASCII_WORDS_RE = re.compile(r"\b[A-Za-z]{2,}\b")


def _clean_field_tail(val: Optional[str], field_name: Optional[str] = None) -> Optional[str]:
    """Strip trailing OCR punctuation/border/ditto artifacts from extracted text fields."""
    if not val:
        return val
    s = _TAIL_PUNCT_RE.sub("", val.strip()).strip()
    if field_name in ("payer_or_payee", "address"):
        s = _UNMATCHED_TAIL_DELIM_RE.sub("", s).strip()
    if field_name == "payer_or_payee":
        s = strip_attached_ditto_noise(s)
        s = _NAME_TAIL_BORDER_NOISE_RE.sub("", s).strip()
        s = _UNMATCHED_TAIL_DELIM_RE.sub("", s).strip()
    s = _TAIL_PUNCT_RE.sub("", s).strip()
    return s or None


_DITTO_ONLY_RE = re.compile(r"^[〃\"””“″′'’‘〝〞,、・!\?]+$")


def _is_standalone_ditto(val: Optional[str]) -> bool:
    """Return True when a cell value is solely a ditto mark / OCR-garbled repeat token."""
    return is_ditto_token(val)


def _is_noisy_field_value(field: str, val: Optional[str]) -> bool:
    """Return True when an extracted field value is recognizable OCR noise rather than real data."""
    if not val:
        return True
    s = val.strip()
    if not s or _is_standalone_ditto(s):
        return True
    if _NOISY_PAREN_NUM_RE.match(s):
        return True
    if s.count("(1)") >= 2 or s.count("（1）") >= 2:
        return True
    if re.search(r"\$\d*,{2,}", s) or re.search(r",{3,}", s) or re.search(r"(?:一一\s*){2,}", s):
        return True
    if not _JP_CHARS_RE.search(s) and len(_ASCII_WORDS_RE.findall(s)) >= 3:
        return True
    if field == "occupation" and (re.fullmatch(r"\d+", s) or (s.startswith(("(", "（")) and not s.endswith((")", "）")))):
        return True
    return False


def _same_entity_hint(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Heuristic similarity between two rows belonging to the same donor/payee subtotal group."""
    from difflib import SequenceMatcher
    from ..entity_resolution.guards import _extract_municipalities, _extract_prefectures, check_structural_conflict

    name_a = re.sub(r"\s+", "", _clean_field_tail(a.get("payer_or_payee")) or "")
    name_b = re.sub(r"\s+", "", _clean_field_tail(b.get("payer_or_payee")) or "")
    is_num_a = bool(name_a and re.fullmatch(r"[\d\.\*\-,、・]+", name_a))
    is_num_b = bool(name_b and re.fullmatch(r"[\d\.\*\-,、・]+", name_b))
    valid_name_a = bool(name_a and not is_num_a and not _is_standalone_ditto(name_a))
    valid_name_b = bool(name_b and not is_num_b and not _is_standalone_ditto(name_b))

    # Never merge structurally distinct entities (e.g. different prefectures/municipalities/districts/koenkai names)
    if valid_name_a and valid_name_b:
        if check_structural_conflict(name_a, name_b) is not None:
            return False

    addr_a = re.sub(r"\s+", "", _clean_field_tail(a.get("address")) or "")
    addr_b = re.sub(r"\s+", "", _clean_field_tail(b.get("address")) or "")
    if len(addr_a) >= 4 and len(addr_b) >= 4:
        prefs_a = _extract_prefectures(addr_a)
        prefs_b = _extract_prefectures(addr_b)
        if prefs_a and prefs_b and prefs_a != prefs_b:
            return False
        munis_a = _extract_municipalities(addr_a)
        munis_b = _extract_municipalities(addr_b)
        if munis_a and munis_b and munis_a != munis_b:
            return False

    if len(addr_a) >= 6 and len(addr_b) >= 6:
        if addr_a == addr_b or SequenceMatcher(None, addr_a, addr_b).ratio() >= 0.78:
            if not (valid_name_a and valid_name_b):
                return True
            char_overlap = len(set(name_a) & set(name_b)) / max(1, len(set(name_a) | set(name_b)))
            if SequenceMatcher(None, name_a, name_b).ratio() >= 0.55 or char_overlap >= 0.60:
                return True

    if valid_name_a and valid_name_b:
        if name_a == name_b:
            return True
        if SequenceMatcher(None, name_a, name_b).ratio() >= 0.88:
            return True
    return False


def _is_connected_entity_group(rows: List[Dict[str, Any]]) -> bool:
    """Return True if all rows form a single connected component under _same_entity_hint."""
    if len(rows) < 2:
        return True
    visited = {0}
    queue = [0]
    while queue:
        cur = queue.pop()
        for nxt in range(len(rows)):
            if nxt not in visited and _same_entity_hint(rows[cur], rows[nxt]):
                visited.add(nxt)
                queue.append(nxt)
    return len(visited) == len(rows)


def consolidate_subtotal_group(group_rows: List[Dict[str, Any]]) -> None:
    """Unify payer_or_payee, address, and occupation across a subtotal group by confidence-weighted voting."""
    if len(group_rows) < 2:
        return

    for field in ("payer_or_payee", "address", "occupation"):
        stats: Dict[str, Dict[str, Any]] = {}
        for row in group_rows:
            cleaned = _clean_field_tail(row.get(field))
            if _is_noisy_field_value(field, cleaned):
                continue
            assert cleaned is not None
            canon_key = re.sub(r"[\s　〃]+", "", cleaned)
            if not canon_key:
                continue
            if field == "payer_or_payee" and re.fullmatch(r"[\d\.\*\-,、・]+", canon_key):
                continue
            conf = float(row.get("confidence") or 0.0)
            entry = stats.setdefault(canon_key, {"count": 0, "sum_conf": 0.0, "best_val": cleaned, "best_score": (-1.0, -1)})
            entry["count"] += 1
            entry["sum_conf"] += conf
            variant_score = (conf, len(cleaned))
            if variant_score > entry["best_score"]:
                entry["best_score"] = variant_score
                entry["best_val"] = cleaned

        if not stats:
            continue

        winner = max(
            stats.values(),
            key=lambda e: (e["count"], round(e["sum_conf"], 4), len(e["best_val"])),
        )
        canonical_val = winner["best_val"]
        for row in group_rows:
            row[field] = canonical_val


def _first_row_amount(row: Dict[str, Any]) -> Optional[int]:
    if row.get("amount") is not None:
        return int(row["amount"])
    cands = row.get("amount_candidates") or []
    return int(cands[0]) if cands else None


def _expand_merged_detail_rows(
    recognized_grid: List[List[Tuple[str, float]]],
) -> List[List[Tuple[str, float]]]:
    """Expand single super-cells containing multiple stacked dates+amounts into individual grid rows."""
    expanded: List[List[Tuple[str, float]]] = []
    for row in recognized_grid or []:
        date_cidx: Optional[int] = None
        date_matches: List[str] = []
        for idx, (txt, _cf) in enumerate(row):
            nt = unicodedata.normalize("NFKC", strip_strikethrough_tags(txt))
            ms = _DATE_CELL_RE.findall(nt)
            if len(ms) >= 2:
                date_cidx = idx
                date_matches = ms
                break
        if date_cidx is None:
            expanded.append(row)
            continue

        # Locate preceding amount cell(s) containing exactly len(date_matches) comma-formatted numbers
        amt_cidx: Optional[int] = None
        amt_tokens: List[str] = []
        for idx in range(date_cidx - 1, -1, -1):
            nt = unicodedata.normalize("NFKC", strip_strikethrough_tags(row[idx][0]))
            nt = re.sub(r"(\d{1,3},\s*)0{4}(?!\d)", r"\g<1>000", nt)
            nums = re.findall(r"\d{1,3}(?:,\s*\d{3})+", nt)
            if len(nums) == len(date_matches):
                amt_cidx = idx
                amt_tokens = nums
                break
        if amt_cidx is None:
            expanded.append(row)
            continue

        # Also split line-aligned cells if line counts match, otherwise keep shared label text
        n_items = len(date_matches)
        idx_cidx = 0 if date_cidx > 0 else None
        for k in range(n_items):
            syn_row: List[Tuple[str, float]] = []
            for idx, (txt, cf) in enumerate(row):
                if idx == idx_cidx and idx < amt_cidx:
                    nt_idx = unicodedata.normalize("NFKC", txt or "")
                    # Prefer purpose/label text stripped of stacked leading row indices '行番号 1 2 ...'
                    cleaned_lbl = re.sub(r"^(?:行番号|号番号)\s*(?:\d+\s+)+", "", nt_idx).strip()
                    syn_row.append((str(k + 1), cf))
                    if amt_cidx - idx == 1 and cleaned_lbl:
                        syn_row.append((cleaned_lbl, cf))
                elif idx == amt_cidx:
                    syn_row.append((amt_tokens[k], cf))
                elif idx == date_cidx:
                    syn_row.append((date_matches[k], cf))
                else:
                    lines = [ln.strip() for ln in str(txt or "").splitlines() if ln.strip()]
                    if len(lines) == n_items:
                        syn_row.append((lines[k], cf))
                    else:
                        syn_row.append((txt, cf))
            expanded.append(syn_row)
    return expanded


def _is_pure_noise_detail_label(val: Optional[str]) -> bool:
    if not val:
        return True
    s = unicodedata.normalize("NFKC", val).strip()
    if not s or s in ("〃", "円", "し", "f", "「", "△", "Δ"):
        return True
    if re.fullmatch(r"[\d\s\.,\-/|Iｌ'\"()（）・\*]+", s):
        return True
    return False


def extract_detail_header_text(recognized_grid: List[List[Tuple[str, float]]]) -> str:
    """Collect header text strictly above detail column-header/data rows so detail text does not leak."""
    hdr_parts: List[str] = []
    col_header_markers = (
        "行番号",
        "寄附者の氏名",
        "支払をした者の氏名",
        "あっせんをした者の氏名",
        "支出の目的",
        "主たる事務所の所在地",
        "団体にあっては",
        "団体にあつては",
    )
    for row in recognized_grid[:6]:
        row_txts = [str(c[0] or "").strip() for c in row if c and str(c[0] or "").strip()]
        if not row_txts:
            continue
        row_joined = " ".join(row_txts)
        row_comp = re.sub(r"[\s\|｜]+", "", unicodedata.normalize("NFKC", row_joined))
        if any(mk in row_comp for mk in col_header_markers):
            break
        if any(_DATE_CELL_RE.search(t) for t in row_txts):
            break
        if any(re.fullmatch(r"[1-9]\d?", re.sub(r"\s+", "", t)) for t in row_txts[:1]) and len(row_txts) >= 3:
            break
        hdr_parts.append(row_joined)
    if hdr_parts:
        return " ".join(hdr_parts)
    return " ".join(
        str(c[0] or "") for r in recognized_grid[:2] for c in r if c and c[0]
    )


def classify_detail_page_category(form_no: int, text: str) -> Optional[str]:
    """Infer page-level category label from top header text for detail forms (その7/8/11/12/14/15)."""
    if not text:
        return None
    norm = unicodedata.normalize("NFKC", strip_strikethrough_tags(str(text)))
    # Strip anything at or after detail table column headers
    norm_head = re.split(
        r"(?:行番号|寄附者の氏名|支払をした者の氏名|あっせんをした者の氏名|支出の目的|主たる事務所の所在地|職業|備考|[（(][^）)]{0,12}(?:にあって|にあつて|については))",
        norm,
        maxsplit=1,
    )[0]
    if not norm_head.strip():
        norm_head = norm
    cleaned = re.sub(r"[（(][^）)]{0,32}(?:にあって|にあつて|については)[^）)]*[）)]", "", norm_head)
    comp = re.sub(r"[\s\|｜・･,，\.。()（）\[\]]+", "", cleaned)
    if not comp:
        return None

    if form_no in (7, 8, 11, 12):
        target = comp
        for anchor in ("寄附者の区分", "あっせんをした者の区分", "支払をした者の区分", "区分"):
            if anchor in comp:
                idx_a = comp.find(anchor)
                target = comp[idx_a : idx_a + 64]
                break

        has_ind = ("個人" in target and "個人の住所" not in target) or bool(re.search(r"1[\.\s・]*個[ノ人]?", target))
        has_corp = ("法人" in target or "その他の団" in target or bool(re.search(r"2[\.\s・]*法", target)))
        has_pol = (
            "政治団体" in target
            or "政治団" in target
            or "政治国体" in target
            or "政治回体" in target
            or "政治目体" in target
            or "政治巳" in target
            or bool(re.search(r"3[\.\s・]*政", target))
        )

        if (int(has_ind) + int(has_corp) + int(has_pol)) >= 2:
            # Printed template showing multiple choices: only pick when uniquely circled
            m_circ = re.findall(r"[①②③]", norm_head)
            if len(set(m_circ)) == 1:
                return {"①": "個人", "②": "法人その他の団体", "③": "政治団体"}[m_circ[0]]
            circle_hits: List[str] = []
            if re.search(r"[○◯●◎]\s*(?:1[\.\s・]*)?個", norm_head):
                circle_hits.append("個人")
            if re.search(r"[○◯●◎]\s*(?:2[\.\s・]*)?法人", norm_head):
                circle_hits.append("法人その他の団体")
            if re.search(r"[○◯●◎]\s*(?:3[\.\s・]*)?政治", norm_head):
                circle_hits.append("政治団体")
            if len(circle_hits) == 1:
                return circle_hits[0]
            return None

        if has_pol or "政党" in target:
            return "政治団体"
        if has_corp:
            return "法人その他の団体"
        if has_ind:
            return "個人"

        # Single-option full header fallback when '区分' label was truncated
        has_ind_c = ("個人からの" in comp or re.search(r"(?:^|[^\u3040-\u9fff])個人(?:$|[^\u3040-\u9fff])", cleaned) is not None or bool(re.search(r"1[\.\s・]*個[ノ人]?", comp)))
        has_corp_c = ("法人" in comp or "その他の団体" in comp or "その他の団休" in comp or bool(re.search(r"2[\.\s・]*法", comp)))
        has_pol_c = ("政治団体" in comp or "政治巳" in comp or bool(re.search(r"3[\.\s・]*政", comp)))
        if (int(has_ind_c) + int(has_corp_c) + int(has_pol_c)) >= 2:
            return None
        if has_pol_c:
            return "政治団体"
        if has_corp_c:
            return "法人その他の団体"
        if has_ind_c:
            return "個人"
        return None

    if form_no == 14:
        has_util = ("光熱水費" in comp or ("光熱" in comp and "水費" in comp))
        has_sup = ("備品" in comp or "消耗品" in comp)
        has_off = ("事務所費" in comp or re.search(r"[34][\.\s・]*事務所", comp) is not None)
        if (int(has_util) + int(has_sup) + int(has_off)) >= 2:
            m_circ14 = re.findall(r"[①②③]", norm_head)
            if len(set(m_circ14)) == 1:
                c14 = m_circ14[0]
                if c14 == "①" and has_util:
                    return "光熱水費"
                if c14 == "②" and has_sup:
                    return "備品・消耗品費"
                if c14 == "③" and has_off:
                    return "事務所費"
            hits14: List[str] = []
            if re.search(r"[○◯●◎]\s*(?:1[\.\s・]*)?光熱", norm_head):
                hits14.append("光熱水費")
            if re.search(r"[○◯●◎]\s*(?:2[\.\s・]*)?(?:備品|消耗)", norm_head):
                hits14.append("備品・消耗品費")
            if re.search(r"[○◯●◎]\s*(?:3[\.\s・]*)?事務所", norm_head):
                hits14.append("事務所費")
            if len(hits14) == 1:
                return hits14[0]
            return None
        if has_off:
            return "事務所費"
        if has_sup:
            return "備品・消耗品費"
        if has_util:
            return "光熱水費"
        return None

    if form_no == 15:
        target15 = comp
        if "項目別区分" in comp:
            target15 = comp.split("項目別区分", 1)[1][:64]
        elif "項目別" in comp:
            target15 = comp.split("項目別", 1)[1][:64]
        flags15 = {
            "org": ("組織活動" in target15 or ("組織" in target15 and "活動費" in target15)),
            "elec": ("選挙関係" in target15 or ("選挙" in target15 and "関係費" in target15)),
            "res": ("調査研究" in target15 or ("調査" in target15 and "研究費" in target15)),
            "grt": ("寄附" in target15 or "交付金" in target15),
            "oth": ("その他の経費" in target15 or "その他経費" in target15 or "の他の経費" in target15),
            "biz": any(k in target15 for k in ("宣伝", "パーティ", "機関紙", "紙誌", "その他の事業")),
        }
        if sum(1 for v in flags15.values() if v) >= 2:
            return None
        if flags15["org"]:
            return "組織活動費"
        if flags15["elec"]:
            return "選挙関係費"
        if flags15["res"]:
            return "調査研究費"
        if flags15["grt"]:
            return "寄附・交付金"
        if flags15["oth"]:
            return "その他の経費"
        if flags15["biz"] or "事業費" in target15:
            sub = "機関紙誌の発行事業費"
            if "宣伝" in target15:
                sub = "宣伝事業費"
            elif "パーティ" in target15 or "パーテイ" in target15:
                sub = "政治資金パーティー開催事業費"
            elif "その他の事業" in target15 or "その他事業" in target15:
                sub = "その他の事業費"
            return f"機関紙誌の発行その他の事業費|{sub}"
        return None

    return None


_ANNOTATION_FORM_CELL_RE = re.compile(
    r"^(?:そ?の[\.\-ー_\s]*(?:[1-9]\d?|う|E)|0\.6)(?:[\.,'’\"」\s>]|$)"
)
_ANNOTATION_HEADER_RE = re.compile(
    r"(?:様式|式様).{0,12}(?:注釈番号|註釈番号|釈番号|見切れ文字)|(?:注釈番号|註釈番号|見切れ文字列)"
)
_ANNOTATION_DATE_CELL_RE = re.compile(r"(?:R[5-7]|令和[5-7])[/\.年]\s*\d{1,2}[/\.月]\s*\d{1,2}")


def _is_annotation_appendix_grid(
    form_no: int,
    grid: List[List[Tuple[str, float]]],
) -> bool:
    """Return True when a detail grid is a Soumu annotation appendix ('（別紙） 様式 | 注釈番号 | 見切れ文字列')."""
    if form_no not in (15, 16) or not grid:
        return False
    non_empty_rows: List[List[str]] = []
    for row in grid:
        vals = [re.sub(r"[\s\|｜\u3000]+", "", unicodedata.normalize("NFKC", normalize_text(c[0]) or "")) for c in row]
        vals = [v for v in vals if v]
        if vals:
            non_empty_rows.append(vals)
    if not non_empty_rows:
        return False

    # Condition A: explicit annotation appendix header in top rows
    for vals in non_empty_rows[:4]:
        joined = "".join(vals)
        if _ANNOTATION_HEADER_RE.search(joined):
            return True

    # Condition B: continuation annotation page lacking header & real dates
    if any(_ANNOTATION_DATE_CELL_RE.search("".join(vals)) for vals in non_empty_rows):
        return False
    multi_rows = [vals for vals in non_empty_rows if len(vals) >= 2]
    if len(multi_rows) < 3:
        return False
    matched = 0
    for vals in multi_rows:
        first_raw = unicodedata.normalize("NFKC", vals[0])
        second = vals[1].lstrip("*'’\"")
        if _ANNOTATION_FORM_CELL_RE.match(first_raw) and (
            re.fullmatch(r"\d{1,4}", second) or re.match(r"^\*?\d{1,4}$", vals[1])
        ):
            matched += 1
    return matched >= 3 and matched * 2 >= len(multi_rows)


def parse_form_detail_grid(
    form_no: int,
    recognized_grid: List[List[Tuple[str, float]]],
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Parse detail tables (その3〜19) using the form's template column layout."""
    spec = FORM_SPECS.get(form_no, {"title": f"その{form_no}", "role": "detail", "left": "item_name", "after_date": ["remarks"]})
    section = spec["title"]
    if spec.get("role") == "oath":
        return [], None
    if _is_annotation_appendix_grid(form_no, recognized_grid):
        return [], None
    if form_no == 13:
        return parse_son13_expense_summary(recognized_grid)
    if form_no == 1015:
        return parse_style15_no_receipt(recognized_grid)
    if form_no == 1016:
        return parse_style16_purpose(recognized_grid)

    left_field = spec.get("left", "item_name")
    after_fields: List[str] = list(spec.get("after_date", ["remarks"]))

    raw_rows: List[Dict[str, Any]] = []
    page_total: Optional[int] = None
    category_total: Optional[int] = None
    seen_other_agg_on_page = False
    other_agg_indices: List[int] = []
    last_group_boundary = 0
    last_era_year = "7"
    prev_split_ymd_col: Optional[int] = None
    has_row_index_col = False

    work_grid = _expand_merged_detail_rows(recognized_grid)

    for row in work_grid:
        texts = [normalize_text(c[0]) or "" for c in row]
        non_empty = [t for t in texts if t]
        if not non_empty:
            continue

        joined_compact = "".join(non_empty).replace(" ", "")
        clean_all = re.sub(r"[\s\|｜]+", "", unicodedata.normalize("NFKC", joined_compact))
        first_cell_comp = re.sub(r"[\s\|｜]+", "", unicodedata.normalize("NFKC", non_empty[0]))
        skip_date_detection = (
            form_no in (3, 6)
            or first_cell_comp in ("合計", "総計", "小計", "この頁の小計", "この計", "計", "本頁上記の小計", "本頁上記小計", "上記の小計")
            or bool(
                re.search(
                    r"^(?:この.{0,3}の(?:[小ハ八][計言記叶]?|[計言記叶])|この.{0,2}(?:小計|小言|小記|の計|の頁)|(?:この)?(?:ページ|貝)の?(?:[小ハ八][計言記叶]?|[計言記叶])|頁の?(?:[小ハ八][計言記叶]?|[計言記叶])|本[頁ペ]?上記の?(?:[小ハ八][計言記叶]?|[計言記叶])|上記の?(?:小計|小言|小記)|このの計|その他の?[寄支]|そ他[寄支]|の他の?[寄支])",
                    first_cell_comp,
                )
            )
        )
        # Detect date column index first, preferring standalone date cells over prose containing an event date
        date_matches_cols: List[Tuple[int, int, int]] = []
        if not skip_date_detection:
            for idx, t in enumerate(texts):
                if t:
                    md = _DATE_CELL_RE.search(t)
                    if md:
                        rem_len = len(re.sub(r"\s+", "", t[: md.start()] + t[md.end() :]))
                        date_matches_cols.append((0 if rem_len == 0 else 1, rem_len, idx))
            if not date_matches_cols:
                for idx in range(1, len(texts)):
                    t = texts[idx]
                    if t and re.match(r"^\s*/\d{1,2}/\d{1,2}(?:\s|$)", t):
                        date_matches_cols.append((0 if re.fullmatch(r"\s*/\d{1,2}/\d{1,2}\s*", t) else 1, len(t), idx))
        date_col: Optional[int] = min(date_matches_cols)[2] if date_matches_cols else None
        date_end_col: Optional[int] = None
        forced_date_str: Optional[str] = None

        if date_col is None and not skip_date_detection and form_no in (5, 7, 8, 11, 12, 14, 15, 16):
            # Pattern A: single cell with spaced era date (e.g. '7 3 31', '7 4 4', '7 / 31', '令 7 5 14') or missing-year '令 3.31'
            for idx in range(2, len(texts)):
                nt_d = unicodedata.normalize("NFKC", texts[idx] or "").strip()
                if not nt_d:
                    continue
                m_sp = re.fullmatch(
                    r"(?:[R令]\s*)?([567])[\s\.]+(1[0-2]|0?[1-9]|/)[\s\.]+(3[01]|[12]\d|0?[1-9])",
                    nt_d,
                )
                if m_sp:
                    yr_s, mo_s, dy_s = m_sp.group(1), m_sp.group(2), m_sp.group(3)
                    mo_i = 1 if mo_s == "/" else int(mo_s)
                    date_col = idx
                    date_end_col = idx + 1
                    forced_date_str = f"R{yr_s}/{mo_i}/{int(dy_s)}"
                    last_era_year = yr_s
                    break
                m_my = re.fullmatch(r"令\s*(1[0-2]|0?[1-9])\.(3[01]|[12]\d|0?[1-9])", nt_d)
                if m_my:
                    date_col = idx
                    date_end_col = idx + 1
                    forced_date_str = f"R{last_era_year}/{int(m_my.group(1))}/{int(m_my.group(2))}"
                    break
            # Pattern C: 2 consecutive cells (year, 'M D') (e.g. | '7' | '5 14' |)
            if date_col is None:
                for idx in range(2, len(texts) - 1):
                    y_c = re.sub(r"[\s\.]+", "", unicodedata.normalize("NFKC", texts[idx] or ""))
                    md_c = unicodedata.normalize("NFKC", texts[idx + 1] or "").strip()
                    m_y = re.fullmatch(r"(?:[R令])?([567])", y_c)
                    m_md = re.fullmatch(r"(1[0-2]|0?[1-9])[\s\./]+(3[01]|[12]\d|0?[1-9])", md_c)
                    if m_y is not None and m_md is not None:
                        left_joined = " ".join(texts[:idx])
                        if re.search(r"\d{1,3}(?:,\s*\d{3})+|\d{3,}|\b000\b|(?:0\s+){2}0", left_joined):
                            yr_s = m_y.group(1)
                            date_col = idx
                            date_end_col = idx + 2
                            forced_date_str = f"R{yr_s}/{int(m_md.group(1))}/{int(m_md.group(2))}"
                            last_era_year = yr_s
                            break
            # Pattern B: 3 consecutive narrow cells (year, month, day) with optional blank year (e.g. | '' | '2' | '28' |)
            if date_col is None:
                for idx in range(2, len(texts) - 2):
                    y_c = re.sub(r"[\s\.]+", "", unicodedata.normalize("NFKC", texts[idx] or ""))
                    m_c = re.sub(r"[\s\.]+", "", unicodedata.normalize("NFKC", texts[idx + 1] or ""))
                    d_c = re.sub(r"[\s\.]+", "", unicodedata.normalize("NFKC", texts[idx + 2] or ""))
                    m_y = re.fullmatch(r"(?:[R令])?([567])", y_c) if y_c else None
                    m_m = re.fullmatch(r"(1[0-2]|0?[1-9])", m_c)
                    m_d = re.fullmatch(r"(3[01]|[12]\d|0?[1-9])", d_c)
                    if (y_c == "" or m_y is not None) and m_m is not None and m_d is not None:
                        left_joined = " ".join(texts[:idx])
                        has_amt_before = bool(re.search(r"\d{1,3}(?:,\s*\d{3})+|\d{4,}", left_joined))
                        if has_amt_before or (prev_split_ymd_col == idx):
                            yr_s = m_y.group(1) if m_y is not None else last_era_year
                            date_col = idx
                            date_end_col = idx + 3
                            forced_date_str = f"R{yr_s}/{int(m_m.group(1))}/{int(m_d.group(1))}"
                            last_era_year = yr_s
                            prev_split_ymd_col = idx
                            break

        has_date_or_digits = date_col is not None or any(re.search(r"[RSH令和\d０-９]{2,}", t) for t in non_empty)
        if any(k in clean_all for k in ("行番号", "号番号")):
            has_row_index_col = True
        if ("十億" in clean_all or "千億" in clean_all) and any(k in clean_all for k in ("百万", "千", "円")) and not has_date_or_digits:
            continue
        if any(h in clean_all for h in ("寄附者の氏名", "支出の目的", "寄附の内訳", "政治活動費の内", "政治活助", "経常経費の内", "項目別区分", "団体にあっては", "団体にあつては", "主たる事務所の所在地")) and date_col is None:
            continue
        if re.fullmatch(r"[\(（]?その\d{1,2}[\)）]?", clean_all) or clean_all in ("円", "目項", "別区分", "行番号", "号番号"):
            continue
        if date_col is None and any(clean_all.startswith(p) for p in ("(注", "（注", "注1", "注2")) and "その他の" not in clean_all and "合計" not in clean_all:
            continue

        confs = [c[1] for c in row if normalize_text(c[0])]
        row_conf = float(min(confs)) if confs else 1.0
        raw_joined = " | ".join(non_empty)

        clean_head = re.sub(r"[\s\|｜\(\)（）\[\]‘’'\"ヽヾ]+", "", unicodedata.normalize("NFKC", "".join(texts[:6])))
        is_merged_oth_total = (
            date_col is None
            and "計" in clean_all
            and "そ" in clean_all
            and "他" in clean_all
            and "この" not in clean_all
            and (("寄" in clean_all and "附" in clean_all) or ("支" in clean_all and "出" in clean_all))
            and not any(kw in clean_all for kw in ("その他の寄附", "その他の支出", "その寄附", "その支出"))
        )
        if is_merged_oth_total:
            comma_nums = [int(re.sub(r"[^\d]", "", m.group(0))) for m in re.finditer(r"\d{1,3}(?:,\s*\d{3})+", raw_joined)]
            has_zero_mark = bool(re.search(r"[゜\u309a°〇○]|(?<![\d,])0(?![\d,])", unicodedata.normalize("NFKC", raw_joined)))
            has_detail_rows = any(r.get("row_kind", "detail") == "detail" and r.get("amount_candidates") for r in raw_rows)
            if comma_nums:
                category_total = comma_nums[-1]
                last_group_boundary = len(raw_rows)
                if has_zero_mark and len(comma_nums) == 1 and has_detail_rows:
                    oth_lbl = "その他の寄附" if form_no in (7, 8) else "その他の支出"
                    raw_rows.append({
                        "section_type": section,
                        "row_kind": "other_aggregate",
                        "item_name": oth_lbl if form_no not in (7, 8) else None,
                        "amount_candidates": [0],
                        "date_str": None,
                        "payer_or_payee": oth_lbl if form_no in (7, 8) else None,
                        "address": None,
                        "occupation": None,
                        "remarks": None,
                        "raw_text": raw_joined,
                        "confidence": row_conf,
                    })
                    seen_other_agg_on_page = True
                    other_agg_indices.append(len(raw_rows) - 1)
                    last_group_boundary = len(raw_rows)
                elif len(comma_nums) >= 2 or not has_detail_rows:
                    oth_lbl = "その他の寄附" if form_no in (7, 8) else "その他の支出"
                    raw_rows.append({
                        "section_type": section,
                        "row_kind": "other_aggregate",
                        "item_name": oth_lbl if form_no not in (7, 8) else None,
                        "amount_candidates": [comma_nums[0]],
                        "date_str": None,
                        "payer_or_payee": oth_lbl if form_no in (7, 8) else None,
                        "address": None,
                        "occupation": None,
                        "remarks": None,
                        "raw_text": raw_joined,
                        "confidence": row_conf,
                    })
                    seen_other_agg_on_page = True
                    other_agg_indices.append(len(raw_rows) - 1)
                    last_group_boundary = len(raw_rows)
                continue

        # Strip right-hand instruction/footnote text BEFORE checking fused footers or collecting subtotal amounts
        _fn_cut_re = re.compile(
            r"(?:\(?注\s*\d*\)?|円以上の|の支出は|の支土|の支上|未満の支出|一括して|個別に記載|最後の頁|項目別区分|名寄せして|同一の?者|・?支部\s*[\(（]?選管|・?支部\s*[\(（]|への支[出土上])"
        )
        _raw_joined_norm = unicodedata.normalize("NFKC", raw_joined)
        _head_nofn = _fn_cut_re.split(_raw_joined_norm)[0]
        _clean_nofn = re.sub(r"[\s\u3000|｜]+", "", _head_nofn)

        # Fused footer containing both page subtotal ("この計"/"このの計"/"この頁の小計") and other_aggregate ("その他の支出"/"その他の寄附")
        # Check ONLY against footnote-stripped text so normal subtotals with right-hand notes (e.g. UID=9691 p.57) are NOT misclassified!
        is_merged_page_total_and_other = (
            date_col is None
            and any(kw in _clean_nofn for kw in ("この計", "このの計", "この頁の小計", "この頁の計", "この頁のハ計", "このページの計", "頁の小計", "この小計", "この計そ他", "この頁の小計そ他", "本頁上記の小計", "本頁上記小計", "上記の小計"))
            and any(kw in _clean_nofn for kw in ("その他の支出", "その他の寄附", "その他の寄付", "その他支出", "その他寄附", "その他寄付", "そ他支出", "そ他出", "そ他寄附", "そ他寄付"))
        )
        if is_merged_page_total_and_other:
            norm_joined = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", _head_nofn)
            fused_nums = [
                int(re.sub(r"[^\d]", "", m.group(0)))
                for m in re.finditer(r"\d{1,3}(?:,\s*\d{3})+|\d{3,}", norm_joined)
            ]
            # Fallback for spaced-digit fused footers like 'この頁の小計 その他の寄附 | 4200 0 |' or '| 3 0 0 0 0 0 |'
            if len(fused_nums) < 2:
                sp_cells = [c.strip() for c in re.split(r"[\|｜]+", norm_joined)[1:] if c.strip()]
                sp_vals: List[int] = []
                for sc in sp_cells:
                    for ln in sc.splitlines():
                        ln_s = ln.strip()
                        if not re.search(r"\d", ln_s):
                            continue
                        jv = join_split_amount_cells([ln_s], allow_zero=False)
                        if jv is not None and jv > 0:
                            sp_vals.append(jv)
                if sp_vals:
                    if len(sp_vals) >= 2:
                        fused_nums = sp_vals
                    elif not fused_nums:
                        fused_nums = sp_vals
                    elif sp_vals[0] > fused_nums[0] and str(sp_vals[0]).startswith(str(fused_nums[0])):
                        fused_nums = [sp_vals[0]]
            if len(fused_nums) >= 2:
                page_total = fused_nums[0]
                is_don_oth = any(k in _clean_nofn for k in ("寄附", "寄付")) or form_no in (7, 8)
                oth_lbl = "その他の寄附" if is_don_oth else "その他の支出"
                raw_rows.append({
                    "section_type": section,
                    "row_kind": "other_aggregate",
                    "item_name": None if is_don_oth else oth_lbl,
                    "amount_candidates": [fused_nums[1]],
                    "date_str": None,
                    "payer_or_payee": oth_lbl if is_don_oth else None,
                    "address": None,
                    "occupation": None,
                    "remarks": None,
                    "raw_text": raw_joined,
                    "confidence": row_conf,
                })
                seen_other_agg_on_page = True
                other_agg_indices.append(len(raw_rows) - 1)
                last_group_boundary = len(raw_rows)
                continue
            if len(fused_nums) == 1 and fused_nums[0] > 0:
                page_total = fused_nums[0]
                last_group_boundary = len(raw_rows)
                continue

        # Drop pure footnote-only "その他の支ニ | 2 | の支出と合計の欄は..." lines (never treat as page_subtotal=2!)
        if (
            date_col is None
            and bool(re.match(r"^その他の?支[ニ上]?$", clean_head))
            and any(kw in clean_all for kw in ("欄は", "項目", "最後の頁", "の支出", "の支土", "の支上"))
        ):
            last_group_boundary = len(raw_rows)
            continue

        is_other_agg = date_col is None and (
            any(
                kw in _clean_nofn
                for kw in (
                    "その他の寄附", "の他の寄附", "そ他寄附", "その他寄附", "その寄附", "他寄附",
                    "その他の寄付", "の他の寄付", "そ他寄付", "その他寄付", "その寄付", "他寄付",
                    "その他の支出", "の他の支出", "そ他支出", "その他支出", "その支出", "他支出",
                    "1件10万円未満", "1件5万円未満",
                )
            )
            or any(kw in clean_head for kw in ("その寄附", "その寄付", "その支出", "他寄附", "他寄付", "他支出"))
        )
        is_page_total = (not is_other_agg) and date_col is None and (
            any(
                kw in clean_head
                for kw in (
                    "この頁の小計", "この頁計", "この頁の計", "この小計", "この計",
                    "このの計", "このの小計", "このの頁", "の頁の計", "この小叶",
                    "この頁のハ計", "この頁のハ言", "この頁のハ記", "この頁のハ",
                    "この貝のハ計", "この貝の小計", "この貝の計", "この貝のハ",
                    "この頁の小記", "このページの計", "このページの小計",
                    "このページの小言", "このページのハ計", "このの小言",
                    "頁の小計", "頁の計", "頁の小", "頁の小叶", "この頁の小叶", "の頁の小叶",
                    "この頁の小言", "頁の小言",
                    "本頁上記の小計", "本頁上記小計", "本頁上記の計", "上記の小計",
                    "頁計", "ページ計", "の頁の小", "小言十",
                )
            )
            or bool(re.search(r"この.{0,3}の(?:[小ハ八][計言記叶]?|[計言記叶])", clean_head))
            or any(kw in _clean_nofn for kw in ("この頁の小", "この頁のハ", "この貝のハ", "このページの", "の頁の小", "本頁上記の", "上記の小", "小言十"))
            or (clean_head == "計" and not seen_other_agg_on_page)
        )
        is_category_total = (not is_other_agg) and (not is_page_total) and date_col is None and (
            any(kw in clean_head for kw in ("合計", "総計", "合合計", "計合計", "△計", "Δ計"))
            or (
                seen_other_agg_on_page
                and not any(nf in clean_all for nf in ("記載すること", "最後の頁", "寄附した者", "又は政治団体"))
            )
            or (
                len(non_empty) >= 2
                and re.sub(r"\s+", "", unicodedata.normalize("NFKC", non_empty[0])) in ("合計", "合", "△", "Δ")
                and ("計" in clean_head or seen_other_agg_on_page)
            )
        )
        is_group_subtotal = (not is_other_agg) and (not is_page_total) and (not is_category_total) and (
            "小計" in clean_head or "小言十" in clean_head or clean_head in ("この小", "この小計")
        )

        if is_page_total or is_category_total or is_group_subtotal:
            amt_cells_raw = texts[1:] if date_col is None else texts[1:date_col]
            amt_cells: List[str] = []
            for ac in amt_cells_raw:
                ac_norm_raw = unicodedata.normalize("NFKC", ac)
                ac_comp = re.sub(r"\s+", "", ac_norm_raw)
                if _fn_cut_re.search(ac_comp) or any(nf in ac_comp for nf in ("(注", "最後の頁", "項目別区分", "記載", "万円")):
                    # Drop trailing border-noise token like '1 -' / '11 -' / '21 -' / '1 月-' before right-hand note
                    while amt_cells and re.fullmatch(r"\d{1,2}\s*月?\s*[-ー―]+", unicodedata.normalize("NFKC", amt_cells[-1]).strip()):
                        amt_cells.pop()
                    # If the immediately preceding cell is a right-border footnote code (e.g. '1 55'/'1 57'/'1 51')
                    # right after >=2 complete 3-digit currency boxes, drop it!
                    if (
                        len(amt_cells) >= 3
                        and re.fullmatch(r"1\s?\d{2}", re.sub(r"\s+", " ", amt_cells[-1]).strip())
                        and sum(1 for c in amt_cells[:-1] if re.fullmatch(r"\d{3}", re.sub(r"[\s,]", "", c))) >= 1
                        and re.fullmatch(r"\d{3}", re.sub(r"[\s,]", "", amt_cells[-2]))
                    ):
                        amt_cells.pop()
                    break
                # Normalize OCR period-as-comma thousands separators (e.g. '4,937.181' -> '4,937,181')
                ac_norm = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", ac_norm_raw)
                amt_cells.append(ac_norm)
            # Strip leading unit-header noise '1,00' when followed by complete 3-digit currency groups
            if len(amt_cells) >= 3 and re.fullmatch(r"1,00", re.sub(r"\s+", "", amt_cells[0])):
                amt_cells = amt_cells[1:]
            tot_val = join_split_amount_cells(amt_cells, allow_zero=True)
            if tot_val is None:
                # Prefer leftmost valid amount inside the footnote-stripped head (e.g. 'このの計 | 824600 | 31 1 |' -> 824600)
                for t in (amt_cells or non_empty):
                    cands = extract_amount_candidates(t, require_currency_or_hundreds=True)
                    if cands:
                        tot_val = cands[0]
                        break

            if is_category_total:
                if tot_val is not None:
                    category_total = tot_val
                last_group_boundary = len(raw_rows)
            elif is_page_total:
                if tot_val is not None:
                    tot_val = repair_comma_extra_zero_amount_from_raw_text(raw_joined, tot_val)
                    tot_val = repair_unit_100_prefix_amount_from_raw_text(raw_joined, tot_val)
                    tot_val = repair_leading_1_spaced_digits_from_raw_text(raw_joined, tot_val)
                    tot_val = repair_vertical_rule_amount_from_raw_text(raw_joined, tot_val)
                    page_total = tot_val
                last_group_boundary = len(raw_rows)
            else:
                matched_group: Optional[List[Dict[str, Any]]] = None
                summed_from_zero = False
                if tot_val is not None and len(raw_rows) - last_group_boundary >= 2:
                    running_sum = 0
                    for start_idx in range(len(raw_rows) - 1, last_group_boundary - 1, -1):
                        row_amt = _first_row_amount(raw_rows[start_idx])
                        if row_amt is None:
                            break
                        running_sum += row_amt
                        if running_sum == tot_val:
                            if len(raw_rows) - start_idx >= 2:
                                candidate = raw_rows[start_idx:]
                                if _is_connected_entity_group(candidate):
                                    matched_group = candidate
                            if start_idx == 0:
                                summed_from_zero = True
                            break
                        if running_sum > tot_val:
                            break

                if matched_group is None and len(raw_rows) - last_group_boundary >= 2:
                    # Cross-page split subtotal fallback: collect trailing contiguous same-entity rows via BFS
                    sub_pool = raw_rows[last_group_boundary:]
                    n = len(sub_pool)
                    visited = {n - 1}
                    queue = [n - 1]
                    while queue:
                        cur = queue.pop()
                        for nxt in range(n):
                            if nxt not in visited and _same_entity_hint(sub_pool[cur], sub_pool[nxt]):
                                visited.add(nxt)
                                queue.append(nxt)
                    min_idx = min(visited)
                    if visited == set(range(min_idx, n)) and (n - min_idx) >= 2:
                        if tot_val is None or min_idx > 0 or last_group_boundary == 0:
                            if not summed_from_zero:
                                matched_group = sub_pool[min_idx:]

                if matched_group is not None:
                    consolidate_subtotal_group(matched_group)
                elif summed_from_zero and page_total is None and tot_val is not None:
                    # Sheet subtotal spanning different entities from row 0 acts as page_total
                    page_total = tot_val
                last_group_boundary = len(raw_rows)
            continue

        # Identify left label (skipping optional leading Osaka 4-box row code or row number cell)
        start_c = 0
        if len(texts) >= 6:
            c4 = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", x or "")) for x in texts[:4]]
            if (
                c4[0] in ("0", "1", "2", "8", "9")
                and len(c4[1]) == 1 and c4[1].isdigit()
                and c4[2] in ("0", "1")
                and c4[3] == "0"
                and re.search(r"[\u3040-\u9fff]", texts[4] or "")
            ):
                start_c = 4
        if not raw_rows and form_no == 5 and re.fullmatch(r"\s*1\.?\s*", unicodedata.normalize("NFKC", texts[0] or "")):
            has_row_index_col = True
        is_f5_leading_ditto_11 = (
            form_no == 5
            and not has_row_index_col
            and bool(raw_rows)
            and bool(re.fullmatch(r"\s*11\s*", unicodedata.normalize("NFKC", texts[0] or "")))
        )
        if start_c == 0 and _is_row_index_token(texts[0]) and len(texts) > 1 and not is_f5_leading_ditto_11:
            start_c = 1
        left_val = None
        left_col = start_c
        max_left_col = date_col if date_col is not None else len(texts)
        if is_other_agg:
            left_val = (
                "その他の寄附"
                if form_no in (7, 8)
                else ("その他の収入" if form_no in (3, 4, 5, 6, 10, 11, 12) else "その他の支出")
            )
            # Advance left_col past label fragments (starting after any Osaka 4-box code) ONLY before amounts or '(注...' notes
            for idx in range(start_c, len(texts)):
                ct = texts[idx]
                ct_c = re.sub(r"\s+", "", unicodedata.normalize("NFKC", ct))
                if not ct_c:
                    continue
                if re.search(r"1件\d*万?円?未満", ct_c) or (
                    any(k in ct_c for k in ("寄附", "支出", "収入", "その他", "の他", "附", "未満", "もの", "そ", "の", "他"))
                    and not re.search(r"\d{1,3}(?:,\d{3})+|\d{3,}", ct_c)
                ):
                    left_col = idx
                    continue
                if re.search(r"\d", ct_c) or any(nf in ct_c for nf in ("(注", "（注", "記載", "最後の頁", "万円")):
                    break
        else:
            for idx in range(start_c, max_left_col):
                cand = (texts[idx] or "").strip()
                if not cand:
                    continue
                if re.fullmatch(r"[¥￥\s円]*\d{1,3}(?:,\s*\d{3})+[¥￥\s円]*", unicodedata.normalize("NFKC", cand)):
                    break
                if (
                    left_field == "payer_or_payee"
                    and _is_row_index_token(cand)
                    and idx + 1 < max_left_col
                    and not (is_f5_leading_ditto_11 and idx == 0)
                ):
                    continue
                if left_field == "payer_or_payee":
                    if form_no == 5 and re.fullmatch(r"\s*(?:11|//|''|\"\"|〃)\s*", unicodedata.normalize("NFKC", cand)):
                        cand = "〃"
                    else:
                        cand = re.sub(r"^\d{1,4}[\.\*・\s]+(?=[^\d\s\.\*\-,、・])", "", unicodedata.normalize("NFKC", cand)).strip()
                        if re.fullmatch(r"[\d\.\*\-,、・]+", cand.replace(" ", "")):
                            cand = ""
                if cand:
                    left_val = cand
                    left_col = idx
                    break

        record: Dict[str, Any] = {
            "section_type": section,
            "item_name": None,
            "amount_candidates": [],
            "date_str": None,
            "payer_or_payee": None,
            "address": None,
            "occupation": None,
            "remarks": None,
            "raw_text": raw_joined,
            "confidence": row_conf,
        }
        if is_other_agg:
            record["row_kind"] = "other_aggregate"
        if left_val:
            record[left_field] = (
                _clean_field_tail(left_val, field_name=left_field)
                if left_field in ("payer_or_payee", "address", "occupation")
                else left_val
            )

        if is_other_agg:
            # Extract amount ONLY from cells before trailing '(注1)...' instruction notes
            raw_after = texts[left_col + 1 :]
            amt_slice_oth: List[str] = []
            for ac in raw_after:
                ac_norm = unicodedata.normalize("NFKC", ac).strip()
                ac_c = re.sub(r"\s+", "", ac_norm)
                if any(
                    nf in ac_c
                    for nf in (
                        "(注", "（注", "1万円", "5万円", "10万円", "記載", "最後の頁",
                        "区分ごと", "他の寄附", "他の支出", "政治団体の", "名寄せ",
                    )
                ):
                    break
                # Ignore garbled '(注3)' / '(注4)' note-number cells like '13. 1 34 -', but keep '2. 5 7' first non-empty amount box
                if not re.search(r"[,，円千百万]", ac_norm) and (
                    ac_norm.endswith("-") or (any(x.strip() for x in amt_slice_oth) and re.search(r"\d+\.\s+\d", ac_norm))
                ):
                    break
                amt_slice_oth.append(ac)
            oth_cands = extract_row_amount_candidates(amt_slice_oth, allow_zero=True, include_summary_trims=False)
            if oth_cands:
                # If raw cell is spaced identical single digits ('4 4 4', '1 1 1') or '1 1 0' without commas/units, keep 0 candidate
                amt_raw_join = " ".join(amt_slice_oth).strip()
                if not re.search(r"[,，円千百万]", amt_raw_join):
                    if re.fullmatch(r"[\s\|Iｌ]*(\d)(?:\s+\1){1,2}[\s\|]*", amt_raw_join) or re.fullmatch(r"[\s\|Iｌ]*1\s+1\s+0[\s\|]*", amt_raw_join):
                        if 0 not in oth_cands:
                            oth_cands.append(0)
                record["amount_candidates"] = [oth_cands[0]] if len(oth_cands) == 1 else oth_cands
            seen_other_agg_on_page = True
            other_agg_indices.append(len(raw_rows))
            raw_rows.append(record)
            last_group_boundary = len(raw_rows)
            continue

        amt_start = (left_col + 1) if (left_val is not None or is_other_agg) else start_c
        if date_col is not None:
            if forced_date_str is not None:
                date_prefix = ""
                matched_date = forced_date_str
                date_suffix = ""
            else:
                m_date = _DATE_CELL_RE.search(texts[date_col]) or re.match(r"^\s*(/\d{1,2}/\d{1,2})(?:\s|$)", texts[date_col])
                date_prefix = texts[date_col][: m_date.start()].strip() if m_date else ""
                matched_date = m_date.group(1 if m_date.lastindex else 0).strip() if m_date else texts[date_col]
                date_suffix = texts[date_col][m_date.end() :].strip() if m_date else ""
                m_yr_upd = re.search(r"(?:令和|R)\s*([567])\b", unicodedata.normalize("NFKC", matched_date))
                if m_yr_upd:
                    last_era_year = m_yr_upd.group(1)

            record["date_str"] = matched_date
            amt_slice = list(texts[amt_start : date_col])
            is_western_century_split = (
                date_prefix in ("19", "20")
                and bool(re.match(r"^[0129]\d[./\-]", matched_date))
            )
            if date_prefix and re.search(r"\d", date_prefix) and not is_western_century_split:
                amt_slice.append(date_prefix)
            row_cands = extract_row_amount_candidates(amt_slice, allow_zero=False, include_summary_trims=False)
            if row_cands:
                record["amount_candidates"] = row_cands
            else:
                for t in amt_slice:
                    cands = extract_amount_candidates(t, require_currency_or_hundreds=True)
                    if cands:
                        record["amount_candidates"] = cands
                        break

            # Map columns after date positionally so empty occupation cells do not pull remarks left
            tail_raw = list(texts[date_end_col if date_end_col is not None else (date_col + 1) :])
            if date_suffix:
                suf_body = re.sub(r"[\s\|｜/／'\"`’‘.,、。()（）\[\]\-+*0-9]+", "", unicodedata.normalize("NFKC", date_suffix))
                if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]|[A-Za-z]{2,}", suf_body):
                    tail_raw = [date_suffix] + tail_raw
            while tail_raw and re.fullmatch(
                r"[\s\|｜/／1Iｌ'\"`’‘.,、。()（）\[\]\-+*]*",
                unicodedata.normalize("NFKC", tail_raw[0] or ""),
            ):
                if form_no == 5 and re.fullmatch(r"\s*(?:11|//|''|\"\"|〃)\s*", unicodedata.normalize("NFKC", tail_raw[0] or "")):
                    break
                tail_raw.pop(0)
            for f_idx, fname in enumerate(after_fields):
                if f_idx < len(tail_raw):
                    raw_val = tail_raw[f_idx]
                    if not raw_val:
                        continue
                    if fname in ("payer_or_payee", "address", "occupation"):
                        is_f5_addr_ditto = (
                            form_no == 5
                            and fname == "address"
                            and bool(re.fullmatch(r"\s*(?:11|//|''|\"\"|〃|\"|“|”|″|′)\s*", unicodedata.normalize("NFKC", raw_val)))
                        )
                        if _is_standalone_ditto(raw_val) or is_f5_addr_ditto:
                            prev_val = next(
                                (
                                    r.get(fname)
                                    for r in reversed(raw_rows)
                                    if r.get(fname) and not _is_standalone_ditto(str(r.get(fname)))
                                ),
                                None,
                            )
                            if prev_val:
                                record[fname] = prev_val
                        else:
                            cleaned_val = _clean_field_tail(raw_val, field_name=fname)
                            if fname == "occupation" and _is_noisy_field_value("occupation", cleaned_val):
                                cleaned_val = None
                            record[fname] = cleaned_val
                    else:
                        record[fname] = raw_val
            if after_fields == ["payer_or_payee", "address", "remarks"]:
                addr_v = record.get("address") or ""
                rem_v = record.get("remarks") or ""
                if rem_v and not _ADDRESS_HINT_RE.search(addr_v) and _ADDRESS_HINT_RE.search(str(rem_v)):
                    p_cur = record.get("payer_or_payee") or ""
                    combined_p = f"{p_cur} {addr_v}".strip() if addr_v else p_cur
                    record["payer_or_payee"] = _clean_field_tail(combined_p, field_name="payer_or_payee")
                    record["address"] = _clean_field_tail(str(rem_v), field_name="address")
                    record["remarks"] = None
                p_cur2 = record.get("payer_or_payee") or ""
                if (
                    p_cur2
                    and not record.get("address")
                    and _ADDRESS_HINT_RE.search(p_cur2)
                    and re.search(r"(?:\d+[-‐ー－]\d+|\d+丁目|\d+番地|無番地)", p_cur2)
                    and not any(k in p_cur2 for k in ("株式会社", "有限会社", "合同会社", "支部", "後援会", "ホテル", "研究所", "協会", "会"))
                ):
                    record["address"] = _clean_field_tail(p_cur2, field_name="address")
                    record["payer_or_payee"] = None
            elif "address" in after_fields and "occupation" in after_fields and "remarks" in after_fields:
                addr_v = str(record.get("address") or "").strip()
                occ_v = str(record.get("occupation") or "").strip()
                rem_v = str(record.get("remarks") or "").strip()
                if addr_v and occ_v and rem_v:
                    from ..cleansing.occupation import is_address_like_occupation

                    rem_norm = unicodedata.normalize("NFKC", rem_v).strip()
                    is_non_occ_rem = bool(
                        re.search(
                            r"(?:無償提供|無償貸与|寄附|滞在費|調査研究広報|領収書|按分|振込|現金|小切手|備考|注\d|[※＊])",
                            rem_norm,
                        )
                        or re.fullmatch(r"[\d,.\-/\s]+", rem_norm)
                    )
                    if (
                        is_address_like_occupation(occ_v, address_raw=addr_v)
                        and not is_non_occ_rem
                        and not is_address_like_occupation(rem_norm)
                    ):
                        combined_addr = addr_v if occ_v in addr_v else f"{addr_v}{occ_v}"
                        record["address"] = _clean_field_tail(combined_addr, field_name="address")
                        cleaned_occ = _clean_field_tail(rem_norm, field_name="occupation")
                        if cleaned_occ and _is_noisy_field_value("occupation", cleaned_occ):
                            cleaned_occ = None
                        record["occupation"] = cleaned_occ
                        record["remarks"] = None
        else:
            # No date column (e.g. その3/4/6/17/18): merge numeric cells after left_col (or start_c if label missing)
            amt_slice = texts[amt_start :]
            row_cands = extract_row_amount_candidates(amt_slice, allow_zero=False, include_summary_trims=False)
            if row_cands:
                record["amount_candidates"] = row_cands
            for t in amt_slice:
                if _ADDRESS_HINT_RE.search(t) and record["address"] is None:
                    record["address"] = _clean_field_tail(t)

            # Drop empty/border-noise/header/subcategory/subtotal-leak lines that have neither date nor valid item/address
            lbl_chk_val = str(record.get("payer_or_payee") or record.get("item_name") or "")
            lbl_chk_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", lbl_chk_val))
            if lbl_chk_comp and is_subtotal_leak_name(lbl_chk_val) and form_no in (5, 7, 8, 9, 10, 11, 12, 14, 15, 16):
                if lbl_chk_comp in ("このいな", "小言十") and page_total is None and record["amount_candidates"]:
                    page_total = record["amount_candidates"][0]
                last_group_boundary = len(raw_rows)
                continue
            if form_no in (5, 7, 8, 11, 12, 14, 15, 16) and (
                re.fullmatch(r"(?:そ)?の1[456]", lbl_chk_comp)
                or (not record["amount_candidates"] and re.match(r"^\(\d+\)(?:寄附|寄付|支出|収入)の内訳", lbl_chk_comp))
            ):
                continue
            if not record["amount_candidates"] and record["address"] is None and lbl_chk_comp and is_non_entity_reference_name(lbl_chk_val):
                if form_no in (5, 7, 8, 9, 10, 11, 12, 14, 15, 16):
                    continue
            can_ditto_left = bool(
                left_val
                and _is_standalone_ditto(left_val)
                and any(r.get(left_field) and not _is_standalone_ditto(str(r.get(left_field))) for r in raw_rows)
            )
            if record["address"] is None and not (can_ditto_left and record["amount_candidates"]):
                if _is_pure_noise_detail_label(left_val):
                    continue
                if re.fullmatch(r"[1一Iｌ\|\s,\.\"'\"()（）\[\]]+", clean_all):
                    continue
                if "no." in clean_all.lower() and not re.search(r"[,，円]", raw_joined):
                    continue
                if any(hdr in clean_all for hdr in ("組織活動費", "選挙関係費", "調査研究費", "寄附・交付金", "その他の経費", "大会費", "渉外費", "行事・会議費", "旅費交通費", "交際費")) and not record["amount_candidates"]:
                    continue
                if form_no in (5, 7, 8, 9, 10, 11, 12, 14, 15, 16) and (
                    not record["amount_candidates"]
                    or (len(re.sub(r"\s+", "", str(left_val or ""))) <= 2 and not can_ditto_left)
                    or (
                        form_no in (7, 14, 15)
                        and (
                            record["amount_candidates"][0] < 100
                            or any(tok in clean_all for tok in ("HMEN", "久山口", "山山", "項目", "区分", "寄附金"))
                        )
                    )
                ):
                    continue

        # Carry forward standalone ditto left label when any previous row had a valid value
        if left_val and _is_standalone_ditto(left_val):
            prev_left = next(
                (
                    r.get(left_field)
                    for r in reversed(raw_rows)
                    if r.get(left_field) and not _is_standalone_ditto(str(r.get(left_field)))
                ),
                None,
            )
            if prev_left:
                record[left_field] = prev_left

        raw_rows.append(record)

    # Post-loop L0.5 deterministic raw_text amount/date repairs (before L1 entity-ID enrichment)
    for r in raw_rows:
        if r.get("row_kind", "detail") != "detail":
            continue
        cands_r = r.get("amount_candidates") or []
        if not cands_r:
            continue
        fixed_amt, fixed_dstr = apply_l05_raw_text_amount_repairs(
            form_no,
            r.get("raw_text"),
            int(cands_r[0]),
            r.get("date_str"),
        )
        if fixed_amt is not None and fixed_amt != int(cands_r[0]):
            r["amount_candidates"] = [fixed_amt] + [c for c in cands_r if c != fixed_amt]
        if not r.get("date_str") and fixed_dstr:
            r["date_str"] = fixed_dstr

    # Post-loop same-page unique-address ditto fallback (resolves top-of-page / out-of-order dittos before L1)
    addr_to_names: Dict[str, set[str]] = {}
    for r in raw_rows:
        if r.get("row_kind", "detail") != "detail":
            continue
        nm_r = str(r.get("payer_or_payee") or "").strip()
        ad_k = re.sub(r"[\s\u3000\-－ー]+", "", unicodedata.normalize("NFKC", str(r.get("address") or "")))
        if nm_r and ad_k and len(ad_k) >= 4 and not _is_standalone_ditto(nm_r):
            addr_to_names.setdefault(ad_k, set()).add(nm_r)
    for r in raw_rows:
        if r.get("row_kind", "detail") != "detail":
            continue
        nm_r = str(r.get("payer_or_payee") or "").strip()
        first_rt = str(r.get("raw_text") or "").split("|")[0].strip() if left_field == "payer_or_payee" else ""
        is_unresolved_ditto = (bool(nm_r) and _is_standalone_ditto(nm_r)) or (
            not nm_r and bool(first_rt) and _is_standalone_ditto(first_rt)
        )
        if is_unresolved_ditto:
            ad_k = re.sub(r"[\s\u3000\-－ー]+", "", unicodedata.normalize("NFKC", str(r.get("address") or "")))
            matches = addr_to_names.get(ad_k)
            if matches and len(matches) == 1:
                r["payer_or_payee"] = next(iter(matches))

    # Post-loop reconciliation using category_total ('合計') on the same sheet
    if category_total is not None and other_agg_indices:
        oth_idx = other_agg_indices[-1]
        oth_rec = raw_rows[oth_idx]
        detail_only_rows = [r for i, r in enumerate(raw_rows) if i != oth_idx and r.get("row_kind", "detail") == "detail"]
        if not detail_only_rows and not oth_rec["amount_candidates"] and category_total > 0 and page_total is None:
            oth_rec["amount_candidates"] = [category_total]
        elif detail_only_rows and 0 in oth_rec["amount_candidates"]:
            det_sum = sum(_first_row_amount(r) or 0 for r in detail_only_rows)
            if det_sum == category_total and oth_rec["amount_candidates"][0] != 0:
                oth_rec["amount_candidates"] = [0] + [c for c in oth_rec["amount_candidates"] if c != 0]

    if page_total is None and category_total is not None:
        detail_only_rows = [r for r in raw_rows if r.get("row_kind", "detail") == "detail"]
        oth_sum = sum(_first_row_amount(raw_rows[i]) or 0 for i in other_agg_indices)
        if detail_only_rows and all(r.get("amount_candidates") for r in detail_only_rows) and category_total >= oth_sum:
            if any(len(r["amount_candidates"]) > 1 for r in detail_only_rows):
                page_total = category_total - oth_sum

    # Without page_total/category_total, keep primary candidate on detail rows so validator won't NULL ambiguous cells
    if page_total is None:
        for r in raw_rows:
            if r.get("row_kind", "detail") == "detail" and len(r.get("amount_candidates") or []) > 1:
                r["amount_candidates"] = [r["amount_candidates"][0]]
    for idx_o in other_agg_indices:
        oc = raw_rows[idx_o].get("amount_candidates") or []
        if len(oc) > 1:
            raw_rows[idx_o]["amount_candidates"] = [oc[0]]

    header_preview = extract_detail_header_text(recognized_grid)
    page_cat = classify_detail_page_category(form_no, header_preview)
    if page_cat:
        for r in raw_rows:
            if not r.get("page_category"):
                r["page_category"] = page_cat

    return raw_rows, page_total
