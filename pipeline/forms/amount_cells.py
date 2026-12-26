# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.amount_cells` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

_EMPTY_MILLION_HDR_RE = re.compile(
    r"^(?:百万|万百|百百|白万|白白|億十億|日力|日\)|自力|白力|白カ|白人|白!|白石|西天|日方|日乃|自分|日本|西|百|Bor)$"
)

_UNIT_HDR_STRIP_RE = re.compile(
    r"(?:千億|十億|十例|億十億|百万|万百|百百|白万|白白|日力|日\)|自力|白力|白カ|白人|白!|白石|西天|日方|日乃|自分|日本|Bor|[百千万干チ円])"
)


_CELL_HEADER_NOISE_RE = re.compile(r"(?:行番号|号番号|金額|年月日|単位|\^)|(?<![一-龥])[金額](?![一-龥])")


_TRAILING_LABEL_OR_REMARK_RE = re.compile(r"(?:[費計頁備考員数うち支出収入+＋~〜=＝]|^\s*[(（])")


_MULTI_NUM_TOKEN_RE = re.compile(
    r"\d{4,7}(?:,\s*\d{3})+|\d{1,3}(?:[,\.]\s*\d{3})+?(?=[,\.]\s+\d{1,3}[,\.]\d{3}|\s|$)|\d{1,3}-\d{3}(?:-\d{3})*|\d{4,}"
)


def _split_jammed_or_noisy_two_numbers(norm_no_unit: str) -> List[int]:
    """Split two formatted/plain numbers fused without delimiter in one OCR cell (e.g. '497.20406,700', '564855542,055')."""
    s = (norm_no_unit or "").strip()
    if not s:
        return []
    if "/" in s and re.search(r"\d{1,3}[,\.]\s*\d{3}", s):
        s_slash = re.sub(r"\b(\d{1,3})/(\d{3})\b", r"\1,\2", s)
        toks_sl = _MULTI_NUM_TOKEN_RE.findall(s_slash)
        if len(toks_sl) >= 2:
            vals = [int(re.sub(r"[^\d]", "", tk)) for tk in toks_sl if re.sub(r"[^\d]", "", tk).isdigit()]
            return [v for v in vals if 0 < v <= 999_999_999_999]
    m_jam = re.search(r"(?<!\d)(\d{1,3}(?:[,\.]\d{3})*[,\.])(\d{5,6})([,\.]\d{3}(?:[,\.]\d{3})*)(?!\d)", s)
    if m_jam:
        head_d = re.sub(r"[^\d]", "", m_jam.group(1))
        mid = m_jam.group(2)
        tail_d = re.sub(r"[^\d]", "", m_jam.group(3))
        if len(mid) == 6:
            v1, v2 = int(head_d + mid[:3]), int(mid[3:] + tail_d)
        else:
            v1, v2 = int(head_d + mid[:2]) * 10, int(mid[2:] + tail_d)
        return [v for v in (v1, v2) if 0 < v <= 999_999_999_999]
    m_jam2 = re.fullmatch(r"(\d{5,6})(\d{3}[,\.]\d{3})", s)
    if m_jam2:
        v1 = int(m_jam2.group(1))
        v2 = int(re.sub(r"[^\d]", "", m_jam2.group(2)))
        return [v for v in (v1, v2) if 0 < v <= 999_999_999_999]
    return []


def _is_trailing_remark_or_label_cell(raw_str: str) -> bool:
    s = unicodedata.normalize("NFKC", raw_str or "").strip()
    if not s:
        return False
    comp = re.sub(r"[\s\|｜'\"]+", "", s)
    if comp in ("円", "千円", "千", "万", "万円", "百万", "十億", "千億"):
        return False
    if _TRAILING_LABEL_OR_REMARK_RE.search(s):
        return True
    s_no_unit = re.sub(r"(?:千億|十億|百万|万円|[百千万千億円一])", "", comp)
    if re.search(r"[\u3040-\u9fff]{2,}", s_no_unit) and not re.search(r"^\d[\d,.\s]*$", s_no_unit):
        return True
    return False


def _split_multi_number_cell_candidates(raw: str) -> List[int]:
    """Extract individual non-concatenated numbers when a single cell packs multiple numbers."""
    raw_str = unicodedata.normalize("NFKC", strip_strikethrough_tags(raw or "")).strip()
    if not raw_str:
        return []
    out: List[int] = []
    for line in raw_str.splitlines():
        norm = unicodedata.normalize("NFKC", line or "").strip()
        if not norm:
            continue
        norm = _CELL_HEADER_NOISE_RE.sub(" ", norm)
        norm = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", norm)
        norm = re.sub(r"(\d{1,3},\s*)0{4}(?!\d)", r"\g<1>000", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3})+)\.00(?!\d)", r"\1", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3}){2,}),\s*00(?!\d)", r"\1", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3})+),\s*00,\s*00(?!\d)", r"\g<1>,000", norm)
        norm_no_unit = _UNIT_HDR_STRIP_RE.sub(" ", norm)
        for jv in _split_jammed_or_noisy_two_numbers(norm_no_unit):
            if jv not in out:
                out.append(jv)
        m_sp = re.match(r"^((?:\d{1,2}\s+){2,}\d{1,2})\s+(\d{5,})\s*$", norm_no_unit.strip())
        if m_sp:
            for g in (m_sp.group(1), m_sp.group(2)):
                dg = re.sub(r"[^\d]", "", g)
                if dg.isdigit() and 0 < int(dg) <= 999_999_999_999 and int(dg) not in out:
                    out.append(int(dg))
            continue
        toks = _MULTI_NUM_TOKEN_RE.findall(norm_no_unit)
        if len(toks) >= 2:
            comma_toks: List[int] = []
            for tk in toks:
                dg = re.sub(r"[^\d]", "", tk)
                if dg.isdigit() and 0 < int(dg) <= 999_999_999_999:
                    val_tk = int(dg)
                    if val_tk not in out:
                        out.append(val_tk)
                    if "," in tk:
                        comma_toks.append(val_tk)
            if len(comma_toks) >= 2 and len(set(comma_toks)) >= 2 and sum(comma_toks) <= 999_999_999_999:
                if sum(comma_toks) not in out:
                    out.append(sum(comma_toks))
    return out


def _extract_digits_from_cell(raw: str, strip_units: bool = True) -> Optional[str]:
    raw_str = unicodedata.normalize("NFKC", strip_strikethrough_tags(raw)).strip()
    if not raw_str:
        return None
    cell_digits_parts: List[str] = []
    for line in raw_str.splitlines():
        norm = unicodedata.normalize("NFKC", line or "")
        if (
            re.fullmatch(r"\s*\d+\.\d{2,}\s*", norm)
            or re.fullmatch(r"\s*\(\d{2,4}\)\s*", norm)
            or re.fullmatch(r"\s*(?:0|1|10),\s*00\s*|\s*0,\s*|\s*\$+\d[,\.]\d{2,4},?\s*", norm)
            or re.fullmatch(r"\s*1\s+001\s+0\s+00\.00\s*", norm)
            or re.search(r"(?:^|\s)[01]\s+00\.00\s*$", norm)
            or (re.fullmatch(r"\s*[1Il|｜/\s]+\s*", norm) and (norm.count("/") + norm.count("|") + norm.count("｜")) >= 3)
            or (
                "円" not in norm
                and "¥" not in norm
                and "￥" not in norm
                and (len(re.findall(r"[A-Za-z]{3,}", norm)) >= 2 or re.search(r"[A-Za-z]{6,}", norm))
            )
            or re.search(r"\d\s*[+＋~〜=＝]\s*\d|-{3,}|\){3,}", norm)
            or re.fullmatch(r"\s*\d{1,2}(?:\s*[+\-＋]\s*\d{1,2})+\s*", norm)
        ):
            continue
        # Truncate trailing member-count after '円' (e.g. '388,000 円 127 人' or '196,0000 円 270 人')
        norm = re.sub(r"^([^\n]*?\d[\d,\.\s]*\s*円)\s+\d[\d,\.\s]*\s*人.*$", r"\1", norm)
        # Drop trailing member count after 4-zero typo (e.g. '94, 5000 226' -> '94, 5000')
        norm = re.sub(r"^\s*(\d{1,3},\s*0{4}|\d{1,3},\s*\d0{3})\s+\d{1,4}\s*$", r"\1", norm)
        # Fix common scanner typos inside numbers: 35)608 -> 35,608; 10,0000,000 -> 10,000,000; 8,000,00000 -> 8,000,000; 211, 200,0000 -> 211,200,000
        norm = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", norm)
        norm = re.sub(r"(?<=\d)\s*,\s*(?=\d)", ",", norm)
        norm = re.sub(r"(\d{1,3},\s*)0{4,5}(?=\s*,\s*\d{3})", r"\g<1>000", norm)
        norm = re.sub(r"((?:\d{1,3},\s*)+)0{4,5}(?!\d)", r"\g<1>000", norm)
        norm = re.sub(r"(\d,\s*)(\d)\2{3}(?=\s*,\s*\d{3})", r"\g<1>\2\2\2", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3})+)\.00(?!\d)", r"\1", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3}){2,}),\s*00(?!\d)", r"\1", norm)
        norm = re.sub(r"(\d{1,3}(?:,\s*\d{3})+),\s*00,\s*00(?!\d)", r"\g<1>,000", norm)
        norm = re.sub(r"^\s*(?:\$?[01][,\.]00|\d{1,3},\s*00)\s+(?=\d{1,3}[,\.]\d{3}|\d{4,})", "", norm)
        norm_clean = _CELL_HEADER_NOISE_RE.sub(" ", norm) if strip_units else norm
        norm_clean = _UNIT_HDR_STRIP_RE.sub(" ", norm_clean) if strip_units else norm_clean
        # Never concatenate multiple comma/dot/dash-grouped or multi-digit numbers on the same line
        jam_vals = _split_jammed_or_noisy_two_numbers(norm_clean)
        if jam_vals:
            cell_digits_parts.append(str(jam_vals[0]))
            continue
        m_sh = re.match(r"^\s*(\d{4,})\s*[-/]+\s*(\d[\d,\.\s/-]*)\s*$", norm_clean)
        if m_sh:
            cell_digits_parts.append(m_sh.group(1))
            continue
        m_sp3 = re.match(r"^\s*(\d{4,})\s+(\d{1,2})\s+(\d{2,3})\s*$", norm_clean)
        if m_sp3:
            cell_digits_parts.append(m_sp3.group(1))
            continue
        multi_toks = _MULTI_NUM_TOKEN_RE.findall(norm_clean)
        if len(multi_toks) >= 2:
            cell_digits_parts.append(re.sub(r"[^\d]", "", multi_toks[0]))
            continue
        m_fmt_trailing = re.search(r"(\d{1,3}(?:[,\.]\s*\d{3})+)(?:\s+\d+(?:\s+\d+)*\s*$)", norm_clean)
        if m_fmt_trailing:
            cell_digits_parts.append(re.sub(r"[^\d]", "", m_fmt_trailing.group(1)))
            continue
        m_sp_multi = re.match(r"^((?:\d{1,2}\s+){2,}\d{1,2})\s+(\d{5,})\s*$", norm_clean.strip())
        if m_sp_multi:
            cell_digits_parts.append(re.sub(r"[^\d]", "", m_sp_multi.group(1)))
            continue
        if strip_units:
            norm = _CELL_HEADER_NOISE_RE.sub(" ", norm)
            norm = _UNIT_HDR_STRIP_RE.sub("", norm)
            norm = re.sub(r"^(?:[HTf日白])\s+(?=\d)", "", norm.strip())
            norm = re.sub(r"^\(\d\)\s+(?=\d)", "", norm.strip())
        # Only map box-line OCR I/l -> 1 when real digits exist on the same line
        cleaned = norm.replace("I", "1").replace("l", "1") if re.search(r"\d", norm) else norm
        cleaned = re.sub(r"[\s\.,\-ー―_¥￥円/|｜\[\]\(\)\{\}'’\"`]+", "", cleaned)
        if not cleaned:
            continue
        if cleaned.isdigit():
            cell_digits_parts.append(cleaned)
        else:
            digits_only = re.sub(r"[^\d]", "", cleaned)
            if digits_only and len(digits_only) >= len(cleaned) * 0.7:
                cell_digits_parts.append(digits_only)
    if (
        len(cell_digits_parts) >= 2
        and "," not in raw_str
        and len(cell_digits_parts[0]) == 3
        and sum(len(p) for p in cell_digits_parts) > 3
    ):
        return cell_digits_parts[0]
    return "".join(cell_digits_parts) if cell_digits_parts else None


def join_split_amount_cells(cells: List[str], allow_zero: bool = False) -> Optional[int]:
    """Combine split digit boxes (e.g. ['- 1 0', '0 0 0'] -> 10000, ['千\\n1 0', '円\\n0 0 0'] -> 10000)."""
    joined_digits: List[str] = []
    seen_yen_box = False
    raw_cells_kept: List[str] = []
    clean_cells = [unicodedata.normalize("NFKC", strip_strikethrough_tags(r)).strip() for r in cells]
    for idx_c, raw_str in enumerate(clean_cells):
        if seen_yen_box:
            break
        if not raw_str:
            continue
        if joined_digits and _is_trailing_remark_or_label_cell(raw_str):
            break
        # Stop before right-margin remark amounts like '600,000円' / '4.261,000円', bare trailing comma-grouped
        # remark amounts after 4+ split digit boxes (e.g. その13 '4|5|9|7|7|6|2|9|33,189,504'), or box-corner noise
        if (
            not any("," in rc for rc in raw_cells_kept)
            and (
                (
                    (len(joined_digits) >= 2 or (len(joined_digits) == 1 and len(joined_digits[0]) >= 4 and "円" not in raw_cells_kept[0]))
                    and re.fullmatch(r"[¥￥\s]*\d{1,3}(?:[,\.]\s*\d{3})+\s*円\s*", raw_str)
                )
                or (
                    (len(joined_digits) >= 4 or (len(joined_digits) >= 2 and sum(len(x) for x in joined_digits) >= 4))
                    and re.fullmatch(r"[¥￥\s]*\d{1,3}(?:,\s*\d{3})+\s*円?\s*", raw_str)
                )
            )
        ):
            break
        if not joined_digits and re.fullmatch(r"(?:0|1|10),\s*00|10\.00", raw_str):
            continue
        if joined_digits and re.fullmatch(r"(?:0|1|10),\s*00", raw_str):
            break
        if allow_zero and not joined_digits and re.fullmatch(r"[\s゜\u309a°〇○|｜]+", raw_str) and (
            raw_str.count("゜") + raw_str.count("\u309a") + raw_str.count("°") + raw_str.count("〇") + raw_str.count("○") == 1
        ):
            return 0
        d_str = _extract_digits_from_cell(raw_str, strip_units=True)
        # Do not let header/border noise '1円' in an empty 百万 box stop reading right-side digit boxes
        if not joined_digits and re.fullmatch(r"1\s*円", raw_str.strip()):
            continue
        if "円" in raw_str and (
            len(joined_digits) >= 1
            or "," in raw_str
            or (d_str is not None and len(d_str) >= 3)
            or (re.search(r"\d\s*円", raw_str) and not re.fullmatch(r"1\s*円", raw_str.strip()))
        ):
            seen_yen_box = True
        # An empty 百万/unit-header cell clears spurious border digits leaked from the left 十億 box
        hdr_comp = re.sub(r"[\s\|｜\(\)（）'\"]+", "", raw_str)
        if not d_str and _EMPTY_MILLION_HDR_RE.match(hdr_comp):
            joined_digits.clear()
            raw_cells_kept.clear()
            continue
        if not d_str and any(int(x) > 0 for x in joined_digits if x.isdigit()):
            # Map trailing '○ ○ ○' / '〇〇〇' in 3-digit low box only after a non-zero higher box
            maru_cnt = raw_str.count("○") + raw_str.count("〇")
            if maru_cnt in (2, 3) and re.fullmatch(r"[\s○〇|｜]+", raw_str):
                d_str = "0" * maru_cnt
        if d_str:
            # 3-digit subcolumn stop rules:
            # 1) Standalone '0' is never followed by right-margin footnote digits ('0 | 1 2' -> 0)
            if joined_digits == ["0"]:
                break
            # 2) Allow split low-order 3-digit box (e.g. '00'+'0'='000', or split '9 5' | '8' = '958'), else stop at <3-digit note noise
            if (
                len(joined_digits) >= 2
                and any(len(x) == 3 and set(x) != {"1"} for x in joined_digits[:-1])
                and len(joined_digits[-1]) in (1, 2)
                and len(d_str) == 3 - len(joined_digits[-1])
                and "," not in raw_str
            ):
                joined_digits[-1] = joined_digits[-1] + d_str
                raw_cells_kept[-1] = f"{raw_cells_kept[-1]} {raw_str}"
                if "円" in raw_str:
                    seen_yen_box = True
                continue
            if (
                len(joined_digits) >= 2
                and any(len(x) == 3 for x in joined_digits)
                and len(joined_digits[-1]) == 3
                and len(d_str) < 3
                and "," not in raw_str
                and "円" not in raw_str
                and not all(
                    x in ("100", "111", "196", "197", "198", "199", "200", "202") and not re.search(r"\d\s+\d", rc)
                    for x, rc in zip(joined_digits, raw_cells_kept)
                )
            ):
                if set(d_str) == {"0"} and len(d_str) == 2 and seen_yen_box is False:
                    joined_digits.append(d_str)
                    raw_cells_kept.append(raw_str)
                    continue
                if seen_yen_box is False and len(d_str) in (1, 2):
                    nxt_raw = next((c for c in clean_cells[idx_c + 1 :] if c), None)
                    if nxt_raw and re.fullmatch(r"[\d\s\|Iｌ円]+", nxt_raw) and not _EMPTY_MILLION_HDR_RE.match(re.sub(r"\s+", "", nxt_raw)):
                        nxt_d = _extract_digits_from_cell(nxt_raw, strip_units=True)
                        if nxt_d and len(d_str) + len(nxt_d) == 3:
                            joined_digits.append(d_str)
                            raw_cells_kept.append(raw_str)
                            continue
                break
            if (
                len(joined_digits) >= 2
                and len(joined_digits[-1]) == 3
                and d_str == "0000"
                and "," not in raw_str
            ):
                break
            joined_digits.append(d_str)
            raw_cells_kept.append(raw_str)
            if d_str == "0" and len(joined_digits) == 1:
                break

    if not joined_digits:
        return None
    # A cell containing a comma-grouped integer (e.g. '161,429' or border-tainted '2,938,2098') is a complete amount
    for d, raw_c in zip(joined_digits, raw_cells_kept):
        raw_c_clean = _CELL_HEADER_NOISE_RE.sub(" ", raw_c.strip())
        if re.search(r"-{3,}|\){3,}", raw_c_clean):
            continue
        raw_c_clean = re.sub(r"^([^\n]*?\d[\d,\.\s]*\s*円)\s+\d[\d,\.\s]*\s*人.*$", r"\1", raw_c_clean)
        raw_c_clean = re.sub(r"^\s*(\d{1,3},\s*(?:0{4}|\d0{3}))\s+\d{1,4}\s*$", r"\1", raw_c_clean)
        raw_c_clean = re.sub(r"(?<=\d)\s*,\s*(?=\d)", ",", raw_c_clean)
        raw_c_clean = re.sub(r"(\d{1,3},)0{4,5}(?=,\d{3})", r"\g<1>000", raw_c_clean)
        raw_c_clean = re.sub(r"((?:\d{1,3},)+)0{4,5}(?!\d)", r"\g<1>000", raw_c_clean)
        raw_c_clean = re.sub(r"(\d{1,3}(?:,\s*\d{3})+)\.00(?!\d)", r"\1", raw_c_clean)
        raw_c_clean = re.sub(r"(\d{1,3}(?:,\s*\d{3}){2,}),\s*00(?!\d)", r"\1", raw_c_clean)
        m_rep3_2 = re.fullmatch(r"[¥￥□\s]*(\d{3}),\s*(\d{3}),\s*(\d{2})[)\]\s円]*", raw_c_clean)
        if m_rep3_2 and m_rep3_2.group(1) == m_rep3_2.group(2) and m_rep3_2.group(1) != "000":
            return int(m_rep3_2.group(1) + m_rep3_2.group(3) + "0")
        m_rep4 = re.fullmatch(
            r"[¥￥□\s]*(\d{1,3}),\s*(\d{3}),\s*(\d{3}),\s*(\d{3})[)\]\s円]*",
            raw_c_clean,
        )
        if m_rep4:
            g0, g1, g2, g3 = m_rep4.groups()
            if g1 == g2 and g1 != "000":
                return int(g0 + g1 + g3)
            if g2 == g3 and g2 != "000":
                return int(g0 + g1 + g2)
        m_tail4_single = re.fullmatch(r"[¥￥\s円]*(\d{1,3}),\s*0{4}[¥￥\s円]*", raw_c_clean)
        if m_tail4_single and len(joined_digits) == 1:
            return int(m_tail4_single.group(1) + "000")
        m_trim = re.search(r"(\d{1,3}(?:,\s*\d{3})*),\s*(\d{3})\d+$", raw_c_clean)
        if m_trim:
            val_trim = int((m_trim.group(1) + m_trim.group(2)).replace(",", "").replace(" ", ""))
            if 0 < val_trim <= 999_999_999_999:
                return val_trim
        # Clipped rightmost digit after comma (e.g. '61,60' -> 61,600) ONLY for standalone 1-cell amounts
        if len(joined_digits) == 1:
            m_clip = re.fullmatch(r"[¥￥\s円]*(\d{1,3}(?:,\s*\d{3})*,\s*\d{2})\s*", raw_c_clean)
            if m_clip:
                v_clip = int(re.sub(r"[^\d]", "", m_clip.group(1)))
                if 0 < v_clip * 10 <= 999_999_999_999:
                    return v_clip * 10
        if (
            len(joined_digits) >= 2
            and not (raw_c_clean.strip() == "1,000" and len(joined_digits) >= 3 and len(joined_digits[-1]) == 3)
            and re.search(r"\d{1,3}(?:,\s*\d{3})+", raw_c_clean)
            and d.isdigit()
            and 0 < int(d) <= 999_999_999_999
        ):
            return int(d)
    # Filter box-border artifacts in empty high-order boxes (e.g. '1 1 1', '100', '196'..'199', or >3-digit noise)
    if len(joined_digits) >= 2:
        cleaned_boxes: List[str] = []
        cleaned_raw_kept: List[str] = []
        for idx, (d, raw_c) in enumerate(zip(joined_digits, raw_cells_kept)):
            if len(d) > 3:
                norm_rc = unicodedata.normalize("NFKC", raw_c)
                if idx > 0 and d.startswith("000"):
                    d = "000"
                elif (
                    len(d) == 4
                    and idx == len(joined_digits) - 1
                    and bool(cleaned_boxes)
                    and re.fullmatch(r"[\s\|]*\d{3}\s+[1Iｌ][\s\|]*", norm_rc)
                ):
                    d = d[:3]
                elif (
                    idx < len(joined_digits) - 1
                    and bool(cleaned_boxes)
                    and not re.fullmatch(r"\s*\d{1,2}\.\d{2}\s*", norm_rc)
                ):
                    # Preserve middle 3-digit box corrupted by vertical divider '1' (prevents ÷1000 collapse!)
                    if len(d) == 4 and "1" in d:
                        if d[0] == "1":
                            d = d[1:]
                        elif d[-1] == "1":
                            d = d[:3]
                        elif "10" in d:
                            d = d.replace("10", "0", 1)
                        else:
                            d = d.replace("1", "", 1)
                    elif len(d) == 5 and d.count("1") >= 2:
                        d_mid = d[1:-1] if (d[0] == "1" and d[-1] == "1") else d
                        while len(d_mid) > 3 and "1" in d_mid:
                            if d_mid[0] == "1":
                                d_mid = d_mid[1:]
                            elif d_mid[-1] == "1":
                                d_mid = d_mid[:-1]
                            elif "10" in d_mid:
                                d_mid = d_mid.replace("10", "0", 1)
                            else:
                                d_mid = d_mid.replace("1", "", 1)
                        if len(d_mid) <= 3:
                            d = d_mid
                        else:
                            continue
                    else:
                        continue
                elif idx == len(joined_digits) - 2 and len(joined_digits[-1]) == 3 and not cleaned_boxes:
                    m_tail_sp = re.search(
                        r"\d+[,\.]\d\s+([1-9](?:\s+\d){0,2})\s*$",
                        norm_rc,
                    )
                    if m_tail_sp:
                        d = re.sub(r"\s+", "", m_tail_sp.group(1))
                    elif (
                        len(d) == 5
                        and re.fullmatch(r"[\s\|]*[1Iｌ]\s+1\d\s+\d\s+[1Iｌ][\s\|]*", norm_rc)
                    ):
                        # e.g. '1 12 0 1' | '0 0 0' -> '20' (20,000)
                        d = d[2:-1]
                    elif (
                        len(d) == 5
                        and d[0] == "1"
                        and d[-1] == "1"
                        and re.fullmatch(r"[\s\|]*[1Iｌ]\s+\d[\d\s]*[1Iｌ][\s\|]*", norm_rc)
                    ):
                        # e.g. '1 110 1' | '0 0 0' -> '110' (110,000)
                        d = d[1:-1]
                    elif (
                        len(d) == 4
                        and d[0] == "1"
                        and d[-1] == "1"
                        and d != "1111"
                        and re.fullmatch(r"[\s\|]*[1Iｌ](?:\s*\d){2}\s+[1Iｌ][\s\|]*", norm_rc)
                    ):
                        # e.g. '1 8 0 1' / '13 5 1' / '11 3 1' | '0 0 0' -> '80' / '35' / '13'
                        d = d[1:-1]
                    elif (
                        len(d) == 4
                        and d[0] not in ("1", "4")
                        and re.fullmatch(r"[\s\|]*\d[\d\s]*\s+[1Iｌ][\s\|]*", norm_rc)
                    ):
                        # e.g. '213 1' | '9 4 7' -> '213' (213,947)
                        d = d[:3]
                    elif (
                        len(d) == 4
                        and d[0] in ("1", "4")
                        and set(d) != {"1"}
                    ):
                        # Wait: if '179 1' (3-digit chunk + space + 1), strip right border '1' instead of left '1'
                        if re.fullmatch(r"[\s\|]*\d{3}\s+[1Iｌ][\s\|]*", norm_rc):
                            d = d[:3]
                        else:
                            d = d[1:]
                    elif (
                        len(d) in (4, 5)
                        and set(d) != {"1"}
                        and re.fullmatch(r"[\s\|]*[1-9](?:\s+\d){3,4}[\s\|]*", norm_rc)
                    ):
                        # Fused multi-box '百万 + 千' without '|', e.g. '2 0 6 9' | '3 7 3' -> 2,069,373
                        cleaned_boxes.extend([d[:-3], d[-3:]])
                        cleaned_raw_kept.extend([raw_c, raw_c])
                        continue
                    else:
                        continue
                elif (
                    len(d) == 4
                    and d[0] in ("1", "4")
                    and set(d) != {"1"}
                    and idx == len(joined_digits) - 1
                    and bool(cleaned_boxes)
                ):
                    d = d[1:]
                elif (
                    len(d) == 6
                    and idx == len(joined_digits) - 1
                    and bool(cleaned_boxes)
                    and not (set(d) <= {"0"})
                    and "," not in raw_c
                    and "." not in raw_c
                ):
                    cleaned_boxes.append(d[:3])
                    cleaned_raw_kept.append(raw_c)
                    cleaned_boxes.append(d[3:])
                    cleaned_raw_kept.append(raw_c)
                    continue
                elif (
                    4 <= len(d) <= 12
                    and set(d) != {"1"}
                    and idx == len(joined_digits) - 1
                    and "\n" not in raw_c
                    and all(x in ("1", "11", "111") for x in joined_digits[:idx])
                ):
                    cleaned_boxes = [d]
                    cleaned_raw_kept = [raw_c]
                    continue
                else:
                    continue
            is_3_ones = bool(re.fullmatch(r"[\s\|Iｌ]*1(?:\s+1){2,}[\s\|]*", raw_c.replace("\n", " ")))
            is_2_ones = bool(re.fullmatch(r"[\s\|Iｌ]*1\s+1[\s\|]*", raw_c.replace("\n", " ")))
            if is_3_ones and idx < len(joined_digits) - 1 and not cleaned_boxes:
                continue
            if is_2_ones and idx < len(joined_digits) - 1 and not cleaned_boxes and (
                idx <= len(joined_digits) - 3 or len(joined_digits[idx + 1]) < 3
            ):
                continue
            if (
                d in {"11", "111"}
                and idx < len(joined_digits) - 1
                and len(joined_digits[idx + 1]) < 3
                and not cleaned_boxes
            ):
                continue
            cleaned_boxes.append(d)
            cleaned_raw_kept.append(raw_c)
        # Drop leading comma noise '1,000' on 3+ split-box rows (e.g. '1,000 | 5 | 407 | 476')
        if (
            len(cleaned_boxes) >= 3
            and cleaned_raw_kept[0].strip() == "1,000"
            and len(cleaned_boxes[-1]) == 3
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        # Drop leading single-cell border '1'/'11'/'111' on 5+ box sums (e.g. '1 | 10 | 402 | 987 | 543')
        if (
            len(cleaned_boxes) >= 5
            and cleaned_boxes[0] in ("1", "11", "111")
            and all(len(x) == 3 for x in cleaned_boxes[-3:])
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        # Reject rows composed solely of unspaced empty-box noise ('10', '100', '196'..'199')
        if len(cleaned_boxes) >= 2 and all(
            b in ("10", "100", "196", "197", "198", "199") and not re.search(r"\d\s+\d", rc)
            for b, rc in zip(cleaned_boxes, cleaned_raw_kept)
        ):
            return None
        # Drop leading '10 | 10' empty-box noise before 2+ spaced 3-digit money boxes (e.g. '10 | 10 | 9 2 6 | 6 5 4')
        if (
            len(cleaned_boxes) >= 4
            and cleaned_boxes[0] == "10"
            and cleaned_boxes[1] == "10"
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and not re.search(r"\d\s+\d", cleaned_raw_kept[1])
            and all(len(x) == 3 and bool(re.search(r"\d\s+\d", rc)) for x, rc in zip(cleaned_boxes[2:], cleaned_raw_kept[2:]))
        ):
            cleaned_boxes = cleaned_boxes[2:]
            cleaned_raw_kept = cleaned_raw_kept[2:]
        # Drop leading short decimal cell before 2+ 3-digit boxes (e.g. '11.5 | 1 0 2 | 0 0 0')
        if (
            len(cleaned_boxes) >= 3
            and re.fullmatch(r"\d{1,2}\.\d", cleaned_raw_kept[0].strip())
            and all(len(x) == 3 for x in cleaned_boxes[1:])
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        # Drop leading '111' unspaced box noise before 2+ spaced/clean boxes on 3+ box rows (e.g. '111 | 170 | 0 | 00')
        if (
            len(cleaned_boxes) == 3
            and cleaned_boxes[0] == "111"
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and all(len(x) == 3 for x in cleaned_boxes[1:])
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        # Drop leading unspaced empty-box OCR noise '100'/'196'..'199' (and leading '10' before it) at high-order 4+ box positions
        popped_hi_noise = False
        if (
            len(cleaned_boxes) >= 4
            and cleaned_boxes[0] == "10"
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and cleaned_boxes[1] in ("100", "196", "197", "198", "199")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[1])
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
            popped_hi_noise = True
        while (
            len(cleaned_boxes) >= 4
            and cleaned_boxes[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and set("".join(cleaned_boxes[1:])) != {"0"}
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
            popped_hi_noise = True
        if (
            popped_hi_noise
            and len(cleaned_boxes) >= 3
            and cleaned_boxes[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and set("".join(cleaned_boxes[1:])) != {"0"}
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        if (
            len(cleaned_boxes) == 3
            and cleaned_boxes[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and cleaned_boxes[1] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and not re.search(r"\d\s+\d", cleaned_raw_kept[1])
        ):
            cleaned_boxes = cleaned_boxes[2:]
            cleaned_raw_kept = cleaned_raw_kept[2:]
        elif (
            len(cleaned_boxes) == 3
            and cleaned_boxes[0] in ("196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[0])
            and any(len(b) == 3 and bool(re.search(r"\d\s+\d", rc)) for b, rc in zip(cleaned_boxes[1:], cleaned_raw_kept[1:]))
        ):
            cleaned_boxes.pop(0)
            cleaned_raw_kept.pop(0)
        # Drop trailing unspaced '100'/'111'/'196'..'199' right-margin box hallucination after spaced 3-digit money boxes
        if (
            len(cleaned_boxes) >= 3
            and cleaned_boxes[-1] in ("100", "111", "196", "197", "198", "199")
            and not re.search(r"\d\s+\d", cleaned_raw_kept[-1])
            and any(len(b) == 3 and bool(re.search(r"\d\s+\d", rc)) for b, rc in zip(cleaned_boxes[:-1], cleaned_raw_kept[:-1]))
        ):
            cleaned_boxes.pop()
            cleaned_raw_kept.pop()
        # Pad 3-digit low box missing one zero when preceded by a 3-digit middle box (e.g. '20 | 000 | 0 0' -> '20000000')
        if (
            len(cleaned_boxes) >= 3
            and len(cleaned_boxes[-2]) == 3
            and cleaned_boxes[-1] == "00"
            and all(len(x) <= 3 for x in cleaned_boxes[1:-1])
            and re.fullmatch(r"[\s\|]*0\s+0[\s\|円]*", unicodedata.normalize("NFKC", cleaned_raw_kept[-1]).strip())
        ):
            cleaned_boxes[-1] = "000"
        joined_digits = cleaned_boxes
    if not joined_digits:
        return None
    raw_joined = "".join(joined_digits)
    full_num = raw_joined.lstrip("0")
    if not full_num:
        # Only a single '0' is a valid zero amount; '00'/'000'/multi-box zeros are suspicious and rejected
        return 0 if (allow_zero and raw_joined == "0") else None
    if len(full_num) > 12:
        return None
    val = int(full_num)
    if 0 < val <= 999_999_999_999:
        return val
    return None


def extract_row_amount_candidates(
    cells: Sequence[str],
    allow_zero: bool = True,
    include_summary_trims: bool = True,
) -> List[int]:
    """Generate ordered unique amount candidates for equation-constrained reconciliation."""
    cands: List[int] = []

    def _add(val: Optional[int]) -> None:
        if val is None or val < 0 or val > 999_999_999_999:
            return
        if val == 0 and not allow_zero:
            return
        if val not in cands:
            cands.append(val)

    raw_cell_list = list(cells)
    cell_list = [strip_strikethrough_tags(c) for c in raw_cell_list]
    _add(join_split_amount_cells(cell_list, allow_zero=allow_zero))

    # Collect formatted amounts within each cell (handles double-strikethrough multi-value and clipped/typo comma cells)
    clean_cell_list: List[str] = []
    for raw in cell_list:
        for mv in _split_multi_number_cell_candidates(raw):
            _add(mv)
        raw_s = unicodedata.normalize("NFKC", raw or "").strip()
        if not raw_s:
            continue
        if clean_cell_list and _is_trailing_remark_or_label_cell(raw_s):
            break
        hdr_comp = re.sub(r"[\s\|｜\(\)（）'\"]+", "", raw_s)
        if _EMPTY_MILLION_HDR_RE.match(hdr_comp):
            clean_cell_list.clear()
        clean_cell_list.append(raw_s)
        # Skip right-margin remark '○○○円' / '4.261,000円' cell if previous cells already formed split boxes
        if (
            (len(clean_cell_list) >= 3 or (len(clean_cell_list) == 2 and len(re.sub(r"[^\d]", "", clean_cell_list[0])) >= 4))
            and re.fullmatch(r"[¥￥\s]*\d{1,3}(?:[,\.]\s*\d{3})+\s*円\s*", raw_s)
        ):
            continue
        raw_s = _CELL_HEADER_NOISE_RE.sub(" ", raw_s)
        raw_s = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", raw_s)
        raw_s = re.sub(r"(?<=\d)\s*,\s*(?=\d)", ",", raw_s)
        # Handle mid-number 4..5-zero / 4-repeated-digit comma typo (e.g. '3,0000, 000' -> 3,000,000; '8,000,00000' -> 8,000,000)
        if re.search(r",\s*0{4,5}\s*(?:,|$)", raw_s):
            fixed_mid = re.sub(r"(\d{1,3},\s*)0{4,5}(?=\s*,\s*\d{3})", r"\g<1>000", raw_s)
            fixed_mid = re.sub(r"((?:\d{1,3},\s*)+)0{4,5}(?!\d)", r"\g<1>000", fixed_mid)
            if not include_summary_trims:
                raw_s = fixed_mid
            else:
                d_fm = re.sub(r"[^\d]", "", fixed_mid)
                if d_fm.isdigit():
                    _add(int(d_fm))
        if re.search(r"(\d),\s*(\d)\2{3}\s*,\s*\d{3}", raw_s):
            fixed_rep = re.sub(r"(\d,\s*)(\d)\2{3}(?=\s*,\s*\d{3})", r"\g<1>\2\2\2", raw_s)
            if not include_summary_trims:
                raw_s = fixed_rep
            else:
                d_fr = re.sub(r"[^\d]", "", fixed_rep)
                if d_fr.isdigit():
                    _add(int(d_fr))
        if re.search(r"(?:^|\s)\d{1,3}(?:\s+\d{3})*\s+(\d)\1{3}(?=\s|$)", raw_s):
            fixed_sp_rep = re.sub(r"(\d{1,3}(?:\s+\d{3})*\s+)(\d)\2{3}(?=\s|$)", r"\g<1>\2\2\2", raw_s)
            d_fsr = re.sub(r"[^\d]", "", fixed_sp_rep)
            if d_fsr.isdigit():
                _add(int(d_fsr))
        # Handle clipped rightmost digit after comma (e.g. '61,60' -> 61600, 6160)
        for mc in re.finditer(r"(?<!\d)(\d{1,3}(?:,\s*\d{3})*,\s*\d{2})(?!\d)", raw_s):
            vc = int(re.sub(r"[^\d]", "", mc.group(1)))
            _add(vc * 10)
            _add(vc)
        # Handle ungrouped 4..7-digit prefix before ',ddd' (e.g. '42599,136' -> 42599136, '4954,379' -> 4954379)
        for mu in re.finditer(r"(?<!\d)(\d{4,7},\s*\d{3}(?:,\s*\d{3})*)(?!\d)", raw_s):
            _add(int(re.sub(r"[,\s]", "", mu.group(1))))
        # Handle 4-digit middle comma group with doubled/tripled stutter digit (e.g. '37,6444,757' -> 37644757)
        for ms in re.finditer(r"(?<!\d)(\d{1,3}),\s*(\d{4}),\s*(\d{3}(?:,\s*\d{3})*)(?!\d)", raw_s):
            g_mid = ms.group(2)
            for idx_d in range(3):
                if g_mid[idx_d] == g_mid[idx_d + 1]:
                    fixed_mid3 = g_mid[:idx_d] + g_mid[idx_d + 1 :]
                    _add(int(ms.group(1) + fixed_mid3 + re.sub(r"[,\s]", "", ms.group(3))))
        comma_vals: List[int] = []
        for m in re.finditer(r"(\d{1,3}(?:[,\.]\s*\d{3})+?(?=[,\.]\s+\d{1,3}[,\.]\d{3}|\s|$))(?:(\d+))?", raw_s):
            base_val = int(re.sub(r"[,\.\s]", "", m.group(1)))
            _add(base_val)
            comma_vals.append(base_val)
            parts_c = [re.sub(r"\s+", "", p) for p in re.split(r"[,\.]", m.group(1)) if re.sub(r"\s+", "", p)]
            if len(parts_c) == 3 and all(p.isdigit() for p in parts_c):
                g0, g1, g2 = parts_c
                if g0 == g1 and g0 != "000":
                    if len(g2) == 2:
                        _add(int(g0 + g2 + "0"))
                    _add(int(g0 + g2))
                if g1 == g2 and g1 != "000":
                    _add(int(g0 + g1))
            if len(parts_c) == 4 and all(p.isdigit() for p in parts_c):
                g0, g1, g2, g3 = parts_c
                if g1 == g2 and g1 != "000":
                    _add(int(g0 + g1 + g3))
                    _add(int(g1 + g3))
                if g2 == g3 and g2 != "000":
                    _add(int(g0 + g1 + g2))
            if m.group(2) and not _split_multi_number_cell_candidates(raw_s):
                _add(int(re.sub(r"[,\.\s]", "", m.group(0))))
        if len(comma_vals) >= 2 and len(set(comma_vals)) >= 2:
            _add(sum(comma_vals))
        if re.search(r"0{4,5}", raw_s):
            fixed_zero = re.sub(r"0{4,5}", "000", raw_s)
            d_fz = re.sub(r"[^\d]", "", fixed_zero)
            if d_fz.isdigit():
                _add(int(d_fz))
            m_tail4 = re.fullmatch(r"[¥￥\s円]*(\d{1,3}),\s*0{4}(?!0)[¥￥\s円]*", raw_s.strip())
            if m_tail4:
                _add(int(m_tail4.group(1) + "0000"))
                _add(int(m_tail4.group(1) + "000000"))

    # Alternate split-box joins: with leading box kept (e.g. '11' in 11,031,361) and without leading '1'/'11'/'111'
    boxes: List[str] = []
    box_raws: List[str] = []
    seen_yen = False
    for raw in clean_cell_list:
        if seen_yen:
            break
        rs = unicodedata.normalize("NFKC", raw or "").strip()
        if len(boxes) >= 2 and re.fullmatch(r"[¥￥\s]*\d{1,3}(?:,\s*\d{3})+\s*円\s*", rs):
            break
        if boxes and re.fullmatch(r"(?:0|1|10),\s*00", rs):
            break
        d = _extract_digits_from_cell(rs, strip_units=True)
        if not boxes and re.fullmatch(r"1\s*円", rs):
            continue
        if "円" in rs and (
            len(boxes) >= 1
            or "," in rs
            or (d is not None and len(d) >= 3)
            or (re.search(r"\d\s*円", rs) and not re.fullmatch(r"1\s*円", rs))
        ):
            seen_yen = True
        if not d and any(int(x) > 0 for x in boxes if x.isdigit()):
            mc = rs.count("○") + rs.count("〇")
            if mc in (2, 3) and re.fullmatch(r"[\s○〇|｜]+", rs):
                d = "0" * mc
        if d:
            if (
                len(boxes) >= 2
                and len(boxes[-1]) in (1, 2)
                and len(d) == 3 - len(boxes[-1])
                and "," not in rs
            ):
                boxes[-1] = boxes[-1] + d
                box_raws[-1] = f"{box_raws[-1]} {rs}"
                seen_yen = True
                continue
            if (
                len(boxes) >= 2
                and any(len(x) == 3 for x in boxes)
                and len(boxes[-1]) == 3
                and len(d) < 3
                and "," not in rs
                and "円" not in rs
                and not all(
                    x in ("100", "111", "196", "197", "198", "199", "200", "202") and not re.search(r"\d\s+\d", rc)
                    for x, rc in zip(boxes, box_raws)
                )
            ):
                if set(d) == {"0"} and len(d) == 2:
                    boxes.append(d)
                    box_raws.append(rs)
                    continue
                boxes_nxt = None
                cur_pos = clean_cell_list.index(raw) if raw in clean_cell_list else -1
                if cur_pos >= 0:
                    for c_after in clean_cell_list[cur_pos + 1 :]:
                        cn = unicodedata.normalize("NFKC", c_after or "").strip()
                        if cn:
                            boxes_nxt = cn
                            break
                if (
                    boxes_nxt
                    and re.fullmatch(r"[\d\s\|Iｌ円]+", boxes_nxt)
                    and not _EMPTY_MILLION_HDR_RE.match(re.sub(r"\s+", "", boxes_nxt))
                ):
                    nxt_d2 = _extract_digits_from_cell(boxes_nxt, strip_units=True)
                    if nxt_d2 and len(d) + len(nxt_d2) == 3:
                        boxes.append(d)
                        box_raws.append(rs)
                        continue
                break
            if (
                len(boxes) >= 2
                and len(boxes[-1]) == 3
                and d == "0000"
                and "," not in rs
            ):
                break
            boxes.append(d)
            box_raws.append(rs)
    if len(boxes) >= 2 and all(len(b) <= 3 for b in boxes):
        joined_boxes = "".join(boxes).lstrip("0")
        if joined_boxes:
            _add(int(joined_boxes))
        if any("百万" in r and re.search(r"百万\s*1(?:\s|$)", r) for r in box_raws):
            alt_boxes = [b for b, r in zip(boxes, box_raws) if not ("百万" in r and b == "1")]
            if alt_boxes:
                rem_u = "".join(alt_boxes).lstrip("0")
                if rem_u:
                    _add(int(rem_u))
        if box_raws and re.fullmatch(r"百\d", box_raws[0].strip()):
            rem_hyaku = "".join(boxes[1:]).lstrip("0")
            if rem_hyaku:
                _add(int(rem_hyaku))
        for drop_k in (1, 2):
            is_border_box0 = (
                boxes[0] == "111"
                or (boxes[0] == "11" and (include_summary_trims or len(boxes) >= 3 or len(boxes[1]) < 3))
                or (
                    drop_k == 1
                    and len(boxes) >= 3
                    and len(boxes[-1]) == 3
                    and len(boxes[-2]) == 3
                    and len(boxes[0]) <= 2
                    and boxes[0].startswith(("1", "4"))
                )
                or (include_summary_trims and set(boxes[0]) == {"1"})
            )
            if len(boxes) > drop_k and is_border_box0:
                rem = "".join(boxes[drop_k:]).lstrip("0")
                if rem:
                    _add(int(rem))
        if len(boxes) >= 4:
            left_main = "".join(boxes[:-2]).lstrip("0")
            if left_main:
                _add(int(left_main))
        if len(boxes) >= 3 and boxes[-1] in ("100", "111", "196", "197", "198", "199") and not re.search(r"\d\s+\d", box_raws[-1]):
            trim_r = "".join(boxes[:-1]).lstrip("0")
            if trim_r:
                _add(int(trim_r))
        b_hi, br_hi = list(boxes), list(box_raws)
        popped_hi = False
        while (
            len(b_hi) >= 3
            and b_hi[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", br_hi[0])
            and set("".join(b_hi[1:])) != {"0"}
        ):
            b_hi.pop(0)
            br_hi.pop(0)
            popped_hi = True
            rem_hi = "".join(b_hi).lstrip("0")
            if rem_hi:
                _add(int(rem_hi))
            if len(b_hi) >= 3 and b_hi[-1] in ("100", "111", "196", "197", "198", "199") and not re.search(r"\d\s+\d", br_hi[-1]):
                rem_hi2 = "".join(b_hi[:-1]).lstrip("0")
                if rem_hi2:
                    _add(int(rem_hi2))
        if (
            popped_hi
            and len(b_hi) >= 3
            and b_hi[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", br_hi[0])
            and set("".join(b_hi[1:])) != {"0"}
        ):
            b_hi.pop(0)
            br_hi.pop(0)
            rem_hi3 = "".join(b_hi).lstrip("0")
            if rem_hi3:
                _add(int(rem_hi3))
        if (
            len(boxes) >= 3
            and boxes[0] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and boxes[1] in ("100", "111", "196", "197", "198", "199", "200", "202")
            and not re.search(r"\d\s+\d", box_raws[0])
            and not re.search(r"\d\s+\d", box_raws[1])
            and set("".join(boxes[2:])) != {"0"}
        ):
            rem_hi4 = "".join(boxes[2:]).lstrip("0")
            if rem_hi4:
                _add(int(rem_hi4))
        if include_summary_trims:
            if len(boxes[0]) >= 2 and boxes[0].startswith(("1", "4")):
                alt_first = boxes[0][1:]
                rem = (alt_first + "".join(boxes[1:])).lstrip("0")
                if rem:
                    _add(int(rem))
    elif len(boxes) >= 2 and len(boxes[0]) in (4, 5) and len(boxes[1]) == 3 and set(boxes[0]) != {"1"}:
        b0 = boxes[0]
        tail_b = "".join(boxes[1:])
        for cand_hi in (
            b0[1:-1] if (b0.startswith("1") and b0.endswith("1") and len(b0) >= 4) else "",
            b0[2:-1] if (b0.startswith("11") and b0.endswith("1") and len(b0) == 5) else "",
            (b0[1] + b0[3]) if (len(b0) == 5 and b0.startswith("1") and b0.endswith("1") and b0[2] == "1") else "",
            b0[1:] if b0.startswith(("1", "4")) else "",
            b0[:3] if (len(b0) == 4 and b0.endswith("1")) else "",
            b0,
        ):
            if cand_hi:
                rem_hi_cand = (cand_hi + tail_b).lstrip("0")
                if rem_hi_cand:
                    _add(int(rem_hi_cand))
    elif (
        include_summary_trims
        and len(boxes) >= 2
        and len(boxes[-1]) in (4, 5)
        and "1" in boxes[-1]
        and all(len(b) <= 3 for b in boxes[:-1])
    ):
        last_b = boxes[-1]
        ones_pos = [idx_1 for idx_1, ch_1 in enumerate(last_b) if ch_1 == "1"]
        drop_cnt = len(last_b) - 3
        if len(ones_pos) >= drop_cnt:
            for idxs in itertools.combinations(ones_pos, drop_cnt):
                idx_set = set(idxs)
                alt3 = "".join(ch_c for idx_c, ch_c in enumerate(last_b) if idx_c not in idx_set)
                rem_mid1 = ("".join(boxes[:-1]) + alt3).lstrip("0")
                if rem_mid1:
                    _add(int(rem_mid1))
                if len(boxes) >= 3 and set(boxes[0]) == {"1"}:
                    rem_trim0 = ("".join(boxes[1:-1]) + alt3).lstrip("0")
                    if rem_trim0:
                        _add(int(rem_trim0))

    if (
        include_summary_trims
        and len(boxes) >= 3
        and all(len(b) <= 3 for b in boxes[:-1])
        and len(boxes[-2]) == 3
        and len(boxes[-1]) >= 4
    ):
        trim_r4 = "".join(boxes[:-1]).lstrip("0")
        if trim_r4:
            _add(int(trim_r4))

    if include_summary_trims:
        for base_v in list(cands):
            if base_v >= 100:
                _add(base_v // 10)
        if any("⟦STRIKE:" in str(rc or "") for rc in raw_cell_list):
            alt_struck_cells: List[str] = []
            for rc in raw_cell_list:
                unst, st = split_unstruck_and_struck(str(rc or ""))
                alt_struck_cells.append(st if st.strip() else unst)
            _add(join_split_amount_cells(alt_struck_cells, allow_zero=allow_zero))
    return cands


def is_suspicious_multi_zero_cells(cells: Sequence[str]) -> bool:
    """Return True if split/single amount cells contain 2+ zeros with no non-zero digit ('00', '000', '00|00|0')."""
    digit_chunks: List[str] = []
    seen_yen = False
    for raw in cells:
        if seen_yen:
            break
        raw_str = unicodedata.normalize("NFKC", raw or "").strip()
        if "円" in raw_str:
            seen_yen = True
        for line in raw_str.splitlines():
            norm = unicodedata.normalize("NFKC", line or "")
            cleaned = re.sub(r"[\s\.,\-ー―_¥￥円/|｜\[\]\(\)\{\}'’\"`]+", "", norm)
            if cleaned.isdigit():
                digit_chunks.append(cleaned)
    joined = "".join(digit_chunks)
    return len(joined) >= 2 and set(joined) == {"0"}


def _is_row_index_token(tok: str) -> bool:
    s = unicodedata.normalize("NFKC", tok or "").strip()
    s_clean = re.sub(r"[.\*・,、。]+$", "", s)
    if s_clean.isdigit() and len(s_clean) <= 5:
        return True
    parts = [re.sub(r"[.\*・,、。]+$", "", p) for p in s.split()]
    return bool(parts) and all(p.isdigit() and len(p) <= 4 for p in parts)


_JP_CHARS_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
