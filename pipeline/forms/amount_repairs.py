# -*- coding: utf-8 -*-
"""Deterministic L0.5 raw_text amount/date repair helpers (single SSoT for forms & legacy batch.db sync).

Extracted from `pipeline/base_db/inserters.py` (Drop 184) so newly OCR'd rows are repaired
during L0.5 form parsing (`pipeline/forms/details.py`, `pipeline/forms/summary.py`) BEFORE
L1 entity-ID enrichment, avoiding downstream `_stale_ent` entity-ID invalidation.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple
import unicodedata

from .classifier import _DATE_CELL_RE

_VERTICAL_RULE_4GRP_RE = re.compile(
    r"\|\s*([0-9](?:\s*[0-9]){0,4})\s*\|\s*([0-9](?:\s*[0-9]){0,3})\s*\|\s*([0-9](?:\s*[0-9]){1,2})\s*\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8][1lI]?\s*[./年\-\s]\s*\d{1,2})"
)
_VERTICAL_RULE_3GRP_RE = re.compile(
    r"\|\s*([0-9](?:\s*[0-9]){3,})\s*\|\s*([0-9](?:\s*[0-9]){0,2})\s*\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8][1lI]?\s*[./年\-\s]\s*\d{1,2})"
)
_VERTICAL_RULE_3GRP_111_SHORT_RE = re.compile(
    r"\|\s*(1(?:\s*1){2})\s*\|\s*([0-9](?:\s*[0-9]){0,1})\s*\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8][1lI]?\s*[./年\-\s]\s*\d{1,2})"
)
_VERTICAL_RULE_3GRP_11X_RE = re.compile(
    r"\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*([0-9](?:\s*[0-9]){2})\s*\|\s*(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8][1lI]?\s*[./年\-\s]\s*\d{1,2})"
)
_VR_CELL_UNIT_PREFIX_RE = re.compile(
    r"^(?:十億|千億|百万|万百|白万|百百|白力|日力|自力|日万|白方|日方|十倍|十餘|十歳|\+T|千円|千|円|万|億|干|チ)\s*"
)
_GLUED_DATE_CELL_RE = re.compile(r"^(?:R\s*|0)?([5-8])[\s/\.\-]+(\d{1,2})[\s/\.\-]+(\d{1,2})$", re.IGNORECASE)
_GLUED_DATE_MISREAD_3_RE = re.compile(r"^([145-8])[\s/\.\-]+(\d{1,2})[\s/\.\-]+(\d{1,2})$")
_GLUED_DATE_MD_2_RE = re.compile(r"^([1-9]|1[0-2])\s+([1-9]|[12]\d|3[01])$")
_GLUED_DATE_NEXT_CLUE_RE = re.compile(r"(?:県|都|道|府|市|区|町|村|党|支部|会|事務所|株|〃)")
_ANY_LATER_DATE_CELL_RE = re.compile(
    r"(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|(?:0)?[5-8][\s/\.\-]+\d{1,2}[\s/\.\-]+\d{1,2})",
    re.IGNORECASE,
)
_PURE_3DIG_BOX_RE = re.compile(r"^\d\s*\d\s*\d$")
_FORM13_COMPACT_LABEL_RE = re.compile(r"(?:寄附|寄付|調寄査附|\([5５]\)附金|5附金|附交付金)")
_FORM13_LABEL_CELL_RE = re.compile(r"[寄附付交付金調査研究費]")
_FORM13_COMMA_AMT_RE = re.compile(r"^(\d{1,3}(?:,\s*\d{3})+|\d{1,12})$")
_FORM13_UNIT_PREFIX_RE = re.compile(
    r"^(?:十億|千億|百万|万百|白万|百百|白力|日力|自力|日万|白方|日方|千円|千|円|万|億|十|\+|干|チ)\s*"
)
_FORM13_TRAILING_NOISE_RE = re.compile(r"[円゚゜\s]+$")
_VR_SPACED_11D_RE = re.compile(r"(?:1\s+1\s*[2-9]|11\s+[2-9])")
_VR_SPACED_1D1_RE = re.compile(r"(?:1\s*([2-9])\s+1|1\s+([2-9])\s*1)")
_COMMA_EXTRA_ZERO_TOKEN_RE = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+0)(?![\d,])")
_COMMA_DOUBLE_EXTRA_ZERO_RE = re.compile(r"(?<![\d,])(\d{1,3},\s*0000,\s*0000)(?![\d,])")
_DOT_EXTRA_ZERO_TOKEN_RE = re.compile(r"(?<![\d\.])(\d{1,3}(?:\.\d{3})*\.0000)(?![\d\.])")
_COMMA_MID_EXTRA_ZERO_RE = re.compile(r"(?<![\d,])(\d{1,3},\s*\d{3}0,\s*000)(?![\d,])")
_DOT_MID_EXTRA_ZERO_RE = re.compile(r"(?<![\d\.])(\d{1,3}\.\s*\d{3}0\.\s*000)(?![\d\.])")
_DOT_THOUSANDS_YMD_RE = re.compile(
    r"(?:^|\|)\s*(\d{1,3}(?:\.\d{3})+)\s*\|\s*(?:R\s*|0)?([5-8])\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})\s*\|",
    re.IGNORECASE,
)
_MID_BOX_UNIT_PREFIX_RE = re.compile(
    r"^(?:十億|千億|百万|万百|白万|百百|日力|日万|自力|十倍|十餘|十歳|\+T|千円|千|円|万|億|干|チ)\s*"
)
_MID_BOX_CORRUPT_RE = re.compile(r"^1\s+(\d)[1lI](\d)\s+(\d)(?:\s+1)?$")
_MID_BOX_ZERO_CORRUPT_RE = re.compile(r"^1\s+0[,\.\s]?0\s+0(?:\s+1)?$")
_UNIT_100_PREFIX_RE = re.compile(
    r"\|\s*1[,\.]?00\s*\|\s*(?:[A-Za-z百千万億十]{1,4}\s*\|\s*)?([^\d|]{0,3}[0-9][0-9\s,\.]{0,5})\s*\|\s*([^\d|]{0,3}[0-9][0-9\s,\.]{0,5})\s*\|"
)
_LEAKED_YEAR_INLINE_RE = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+)\s+R?\s*([5-8])(?:\s*\||\s|$)")
_LEAKED_YEAR_SPLIT_BOX_RE = re.compile(
    r"\|\s*0([5-8])\s*\|\s*(?:[ァ-ヶA-Za-z]\s*)?(\d{1,2})\s*(?:\||\s)\s*(?:[ァ-ヶA-Za-z]\s*)?(\d{1,2})\s*\|"
)
_VR_LEADING_1_SPACED_RE = re.compile(r"(?:^|\|)\s*1\s+(\d{6,8})\s*\|")


def parse_compact_reiwa_date(cell: str) -> Optional[str]:
    """Parse compact Reiwa or Western date tokens like '7 6 26', '752', '71215', '7.12.9', '07.04.21', '2025.06.25', 'R7.5.15'."""
    s = unicodedata.normalize("NFKC", cell or "").strip()
    if not s:
        return None
    s_trim = s.strip(" /.,")
    if not s_trim:
        return None
    m_w = re.fullmatch(r"(202[3-6])[\s/\.\-]+(\d{1,2})[\s/\.\-]+(\d{1,2})", s_trim)
    if m_w:
        ry, mo, dy = int(m_w.group(1)) - 2018, int(m_w.group(2)), int(m_w.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{ry}/{mo}/{dy}"
    m_r = re.fullmatch(r"(?:R\s*|0)([5-8])[\s/\.\-]+(\d{1,2})[\s/\.\-]+(\d{1,2})", s_trim, re.IGNORECASE)
    if m_r:
        mo, dy = int(m_r.group(2)), int(m_r.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_r.group(1)}/{mo}/{dy}"
    m_vr_m = re.fullmatch(
        r"(?:R\s*|0)?([5-8])[\s/\.\-]+(1[0-2]|[1-9])[1lI][\s/\.\-]+(\d{1,2})",
        s_trim,
        re.IGNORECASE,
    )
    if m_vr_m:
        mo, dy = int(m_vr_m.group(2)), int(m_vr_m.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_vr_m.group(1)}/{mo}/{dy}"
    m_vr_d = re.fullmatch(
        r"(?:R\s*|0)?([5-8])[\s/\.\-]+(\d{1,2})[\s/\.\-]+[1lI]([12]\d|3[01]|0?[1-9])",
        s_trim,
        re.IGNORECASE,
    )
    if m_vr_d:
        mo, dy = int(m_vr_d.group(2)), int(m_vr_d.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_vr_d.group(1)}/{mo}/{dy}"
    m_rei = re.fullmatch(r"令\s*和?\s*([5-8])\s*[\./\-\s]\s*(\d{1,2})\s*[\./\-\s]\s*(\d{1,2})", s_trim)
    if m_rei:
        mo, dy = int(m_rei.group(2)), int(m_rei.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_rei.group(1)}/{mo}/{dy}"
    m_yr_bar = re.fullmatch(r"([5-8])[1lI]\s+(\d{1,2})\s+(\d{1,2})", s_trim)
    if m_yr_bar:
        mo, dy = int(m_yr_bar.group(2)), int(m_yr_bar.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_yr_bar.group(1)}/{mo}/{dy}"
    m_jp = re.fullmatch(
        r"(?:(?:令和|R)\s*)?(?:([5-8])\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日",
        s_trim,
        re.IGNORECASE,
    )
    if m_jp:
        ry = m_jp.group(1) or "7"
        mo, dy = int(m_jp.group(2)), int(m_jp.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{ry}/{mo}/{dy}"
    if not re.fullmatch(r"[\d\s/\.]+", s_trim):
        return None
    m_sp = re.fullmatch(r"([5-8])[\s/\.]+(\d{1,2})[\s/\.]+(\d{1,2})", s_trim)
    if m_sp:
        mo, dy = int(m_sp.group(2)), int(m_sp.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_sp.group(1)}/{mo}/{dy}"
    m_2 = re.fullmatch(r"([5-8])[\s/\.]?(\d{1,2})[\s/\.]+(\d{1,2})", s_trim)
    if m_2:
        mo, dy = int(m_2.group(2)), int(m_2.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"R{m_2.group(1)}/{mo}/{dy}"
    m_2b = re.fullmatch(r"([5-8])[\s/\.]+(\d{3})", s_trim)
    if m_2b:
        digs = m_2b.group(2)
        for split_i in (1, 2):
            mo, dy = int(digs[:split_i]), int(digs[split_i:])
            if 1 <= mo <= 12 and 1 <= dy <= 31:
                return f"R{m_2b.group(1)}/{mo}/{dy}"
    digs_only = re.sub(r"\D", "", s_trim)
    if len(digs_only) in (3, 4, 5) and digs_only[0] in ("5", "6", "7", "8"):
        yr = digs_only[0]
        rest = digs_only[1:]
        if len(rest) == 2:
            mo, dy = int(rest[0]), int(rest[1])
            if 1 <= mo <= 9 and 1 <= dy <= 9:
                return f"R{yr}/{mo}/{dy}"
        elif len(rest) == 4:
            mo, dy = int(rest[:2]), int(rest[2:])
            if 10 <= mo <= 12 and 1 <= dy <= 31:
                return f"R{yr}/{mo}/{dy}"
        elif len(rest) == 3:
            cands_md = []
            m1, d1 = int(rest[:1]), int(rest[1:])
            if 1 <= m1 <= 9 and 10 <= d1 <= 31:
                cands_md.append((m1, d1))
            m2, d2 = int(rest[:2]), int(rest[2:])
            if 10 <= m2 <= 12 and 1 <= d2 <= 9:
                cands_md.append((m2, d2))
            if cands_md:
                return f"R{yr}/{cands_md[0][0]}/{cands_md[0][1]}"
    return None


_parse_compact_reiwa_date = parse_compact_reiwa_date


def repair_leading_1_spaced_digits_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Optional[int]:
    """Strip vertical-rule leading '1' fused before a 6-8 digit amount cell (e.g. '| 1 18640000 |' -> 18,640,000)."""
    if not raw_text or cur_amt is None or int(cur_amt) < 10_000_000 or "|" not in str(raw_text):
        return cur_amt
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    target = int(cur_amt)
    for m in _VR_LEADING_1_SPACED_RE.finditer(norm_rt):
        tail_s = m.group(1)
        if int("1" + tail_s) == target:
            tail_v = int(tail_s)
            if tail_v > 0:
                return tail_v
    return cur_amt


def repair_comma_extra_zero_amount_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Optional[int]:
    """Repair comma/dot extra-zero OCR typos ('14,037,0000' -> 14,037,000, '10,0000,0000' -> 10M, '10.000.0000' -> 10M)."""
    if not raw_text or cur_amt is None or cur_amt < 100_000:
        return cur_amt
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    target = int(cur_amt)
    for m in _COMMA_DOUBLE_EXTRA_ZERO_RE.finditer(norm_rt):
        raw_v = int(re.sub(r"[^\d]", "", m.group(1)))
        if raw_v == target:
            return target // 100
        if raw_v == target * 10:
            return target // 10
    for m in _DOT_EXTRA_ZERO_TOKEN_RE.finditer(norm_rt):
        tok = m.group(1)
        if int(tok.replace(".", "")) == target:
            return target // 10
    for m in _COMMA_EXTRA_ZERO_TOKEN_RE.finditer(norm_rt):
        tok = m.group(1)
        if tok.endswith("0000") and int(tok.replace(",", "")) == target:
            return target // 10
    for m in _DOT_MID_EXTRA_ZERO_RE.finditer(norm_rt):
        tok = re.sub(r"[\s\.]+", "", m.group(1))
        if tok.isdigit() and int(tok) == target:
            return target // 10
    for m in _COMMA_MID_EXTRA_ZERO_RE.finditer(norm_rt):
        tok = re.sub(r"\s+", "", m.group(1))
        if int(tok.replace(",", "")) == target:
            return target // 10
    return cur_amt


def repair_dot_thousands_ymd_concat_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Tuple[Optional[int], Optional[str]]:
    """Repair dot-thousands amount skipped and replaced by Y+M+D(+house_no) concatenation."""
    if not raw_text or cur_amt is None or cur_amt <= 0:
        return cur_amt, None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    target = int(cur_amt)
    target_s = str(target)
    for m in _DOT_THOUSANDS_YMD_RE.finditer(norm_rt):
        true_amt = int(m.group(1).replace(".", ""))
        yr, mo, dy = int(m.group(2)), int(m.group(3)), int(m.group(4))
        if true_amt <= 0 or not (1 <= mo <= 12 and 1 <= dy <= 31):
            continue
        if target != true_amt and (
            target_s.startswith(f"{yr}{mo}{dy}") or target_s.startswith(f"{yr}{mo:02d}{dy:02d}")
        ):
            return true_amt, f"R{yr}/{mo}/{dy}"
    return cur_amt, None


def _is_standalone_later_date_cell(cell: str) -> bool:
    """Return True only when cell itself is a standalone date (never matching street hyphens like 姫島5-1-1)."""
    s = unicodedata.normalize("NFKC", cell or "").strip()
    if not s:
        return False
    if _DATE_CELL_RE.fullmatch(s):
        return True
    return parse_compact_reiwa_date(s) is not None


_VR_EMPTY_UPPER_TOKENS = frozenset({"1", "1 1", "1 1 1", "1. 1", "1.1", "10", "15"})
_VR_DITTO_QUOTE_PREFIX_RE = re.compile(r'^["\'”’〃]+\s*')
_VR_CELL_PLUS_F_PREFIX_RE = re.compile(r"^[+＋FfＦｆ]\s*")
_VR_UNIT_SUFFIX_STRIP_RE = re.compile(r"\s*(?:十億|千億|百万|千円|円)$")
_VR_SPACED_1_D_0_RE = re.compile(r"^1\s+([1-9])\s*([0-9])$")
_VR_INSIDE_BOX_11D01_RE = re.compile(r"^1\s+1([1-9])\s+([0-9])\s+1$")
_VR_INSIDE_BOX_1D010_RE = re.compile(r"^1\s+([1-9])\s+010$")


def repair_glued_date_amount_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
    existing_date_str: Optional[str] = None,
) -> Tuple[Optional[int], Optional[str]]:
    """Repair amount polluted by trailing glued date digits (e.g. '25|000|7.8.4' -> 25,000, '256|000|7 5 2' -> 256,000)."""
    if not raw_text or cur_amt is None or cur_amt < 1_000_000 or "|" not in str(raw_text):
        return cur_amt, None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    if len(cells) < 3:
        return cur_amt, None
    s_amt = str(int(cur_amt))
    ex_d_raw = unicodedata.normalize("NFKC", str(existing_date_str or "")).strip()
    ex_d_norm = parse_compact_reiwa_date(ex_d_raw) if ex_d_raw else None

    for i in range(2, len(cells)):
        c = cells[i]
        m = _GLUED_DATE_CELL_RE.fullmatch(c)
        parsed_d_vr: Optional[str] = None
        if m:
            yr, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if not (1 <= mo <= 12 and 0 <= dy <= 31):
                continue
            parsed_d = f"R{yr}/{mo}/{dy}" if dy >= 1 else None
        elif re.fullmatch(r"(?:R\s*|0)?[5-8][\s/\.\-]+\d{1,3}[\s/\.\-]+\d{1,3}", c, re.IGNORECASE):
            parsed_d_vr = parse_compact_reiwa_date(c)
            if not parsed_d_vr:
                continue
            parsed_d = parsed_d_vr
        else:
            continue
        if any(_is_standalone_later_date_cell(x) for x in cells[i + 1 :]):
            continue
        if i + 1 < len(cells):
            nxt = cells[i + 1].strip()
            if nxt == "/" or _PURE_3DIG_BOX_RE.fullmatch(nxt):
                continue
        digs = re.sub(r"\D", "", c)
        if not digs or len(s_amt) <= len(digs) or not s_amt.endswith(digs):
            continue
        has_sep = any(sep in c for sep in (".", "/", "-"))
        if ex_d_raw and not has_sep and ex_d_norm is not None and parsed_d is not None and ex_d_norm != parsed_d:
            continue
        base_s = s_amt[: -len(digs)]
        if not base_s.isdigit():
            continue
        if parsed_d_vr is None and not (base_s.endswith("00") or base_s.endswith("000")):
            continue
        base_val = int(base_s)
        if base_val < 1_000:
            continue
        left_parts: List[str] = []
        for j in range(i - 1, -1, -1):
            lc = _VR_CELL_UNIT_PREFIX_RE.sub("", cells[j]).strip()
            if not lc:
                continue
            if re.fullmatch(r"[\d\s,\.]+", lc):
                left_parts.append(re.sub(r"\D", "", lc))
            else:
                break
        left_parts.reverse()
        left_s = "".join(left_parts).lstrip("0")
        if left_s and left_s == base_s.lstrip("0"):
            return base_val, (parsed_d if not ex_d_raw else None)
        if (
            len(left_parts) >= 3
            and left_parts[0] == "1"
            and "".join(left_parts[1:]).lstrip("0") == base_s.lstrip("0")
        ):
            return base_val, (parsed_d if not ex_d_raw else None)

    for i in range(2, len(cells) - 1):
        c = cells[i]
        nxt = cells[i + 1].strip()
        if not _GLUED_DATE_NEXT_CLUE_RE.search(nxt):
            continue
        if any(_is_standalone_later_date_cell(x) for x in cells[i + 1 :]):
            continue
        digs_candidates: List[Tuple[str, Optional[str]]] = []
        m3 = _GLUED_DATE_MISREAD_3_RE.fullmatch(c)
        if m3:
            yr_c, mo_c, dy_c = int(m3.group(1)), int(m3.group(2)), int(m3.group(3))
            if 1 <= mo_c <= 12 and 1 <= dy_c <= 31:
                full_d = re.sub(r"\D", "", c)
                pd = f"R{yr_c}/{mo_c}/{dy_c}" if 5 <= yr_c <= 8 else None
                digs_candidates.append((full_d, pd))
                if full_d.startswith("1") and len(full_d) >= 3:
                    digs_candidates.append((full_d[1:], None))
        else:
            m2 = _GLUED_DATE_MD_2_RE.fullmatch(c)
            if m2:
                digs_candidates.append((re.sub(r"\D", "", c), None))
        if not digs_candidates:
            continue
        left_parts2: List[str] = []
        for j in range(i - 1, -1, -1):
            lc = _VR_CELL_UNIT_PREFIX_RE.sub("", cells[j]).strip()
            if not lc:
                continue
            if re.fullmatch(r"[\d\s,\.]+", lc):
                left_parts2.append(re.sub(r"\D", "", lc))
            else:
                break
        left_parts2.reverse()
        left_s2 = "".join(left_parts2).lstrip("0")
        if not left_s2:
            continue
        for digs, pd in digs_candidates:
            if not digs or len(s_amt) <= len(digs) or not s_amt.endswith(digs):
                continue
            base_s = s_amt[: -len(digs)]
            if not base_s.endswith("000") or not base_s.isdigit():
                continue
            base_val = int(base_s)
            if base_val >= 1_000 and left_s2 == base_s.lstrip("0"):
                return base_val, (pd if not ex_d_raw else None)

    # Pass 3: 3-cell split date '| 7 | 12 | 2 |' partially/fully concatenated onto amount (e.g. 20,000,712 -> 20,000)
    for i in range(2, len(cells) - 2):
        c0, c1, c2 = cells[i], cells[i + 1], cells[i + 2]
        if not (re.fullmatch(r"[5-8]", c0) and re.fullmatch(r"\d{1,2}", c1) and re.fullmatch(r"\d{1,2}", c2)):
            continue
        yr3, mo3, dy3 = int(c0), int(c1), int(c2)
        if not (1 <= mo3 <= 12 and 1 <= dy3 <= 31):
            continue
        if any(_is_standalone_later_date_cell(x) for x in cells[i + 3 :]):
            continue
        parsed_d3 = f"R{yr3}/{mo3}/{dy3}"
        left_parts3: List[str] = []
        for j in range(i - 1, -1, -1):
            lc = _VR_DITTO_QUOTE_PREFIX_RE.sub("", _VR_CELL_UNIT_PREFIX_RE.sub("", cells[j]).strip()).strip()
            if not lc:
                continue
            if re.fullmatch(r"[\d\s,\.]+", lc):
                left_parts3.append(re.sub(r"\D", "", lc))
            else:
                break
        left_parts3.reverse()
        left_s3 = "".join(left_parts3).lstrip("0")
        if not left_s3:
            continue
        for digs3 in (c0 + c1 + c2, c0 + c1):
            if len(s_amt) <= len(digs3) or not s_amt.endswith(digs3):
                continue
            base_s3 = s_amt[: -len(digs3)]
            if not base_s3.isdigit() or not (base_s3.endswith("00") or base_s3.endswith("000")):
                continue
            base_val3 = int(base_s3)
            if base_val3 >= 1_000 and left_s3 == base_s3.lstrip("0"):
                return base_val3, (parsed_d3 if not ex_d_raw else None)
    return cur_amt, None


def extract_form13_exp_grants_from_raw_text(
    raw_text: Optional[str],
    political_expense_total: Optional[int],
) -> Optional[int]:
    """Deterministically extract form_13 (5)寄附・交付金 amount from existing pipe-delimited raw_text."""
    if not raw_text or political_expense_total is None:
        return None
    pol_tot = int(political_expense_total)
    if pol_tot <= 0:
        return None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    for line in norm_rt.splitlines():
        if "|" not in line:
            continue
        comp_line = re.sub(r"[\s\u3000|]+", "", line)
        if not _FORM13_COMPACT_LABEL_RE.search(comp_line):
            continue
        cells = [c.strip() for c in line.split("|")]
        last_label_idx = -1
        for idx, c in enumerate(cells):
            cc = re.sub(r"[\s\u3000]+", "", c)
            if not cc:
                continue
            if _FORM13_LABEL_CELL_RE.search(cc) and not re.fullmatch(r"[\d,\.\s円゚゜]+", cc):
                last_label_idx = idx
            elif last_label_idx >= 0:
                break
        if last_label_idx < 0:
            continue
        tail = [c.strip() for c in cells[last_label_idx + 1 :] if c.strip()]
        if not tail:
            return None
        if len(tail) >= 2 and all(re.fullmatch(r"1[,\.]?00", _FORM13_TRAILING_NOISE_RE.sub("", t)) for t in tail[:2]):
            return None
        first_c = _FORM13_TRAILING_NOISE_RE.sub("", _FORM13_UNIT_PREFIX_RE.sub("", tail[0]).strip()).strip()
        if first_c in ("0", "O", "o", "〇", "○"):
            return 0
        m_first = _FORM13_COMMA_AMT_RE.fullmatch(first_c.replace(" ", ""))
        if m_first and "," in first_c and len(re.sub(r"\D", "", first_c)) >= 4:
            val = int(re.sub(r"\D", "", first_c))
            return val if 0 <= val <= pol_tot else None
        box_parts: List[str] = []
        for idx_t, raw_t in enumerate(tail):
            tc = _FORM13_TRAILING_NOISE_RE.sub("", _FORM13_UNIT_PREFIX_RE.sub("", raw_t).strip()).strip()
            if not tc:
                continue
            if idx_t >= 1 and "," in tc and len(re.sub(r"\D", "", tc)) >= 4:
                break
            if re.fullmatch(r"[\d\s]+", tc.replace("o", "0").replace("O", "0")):
                d = re.sub(r"\s+", "", tc.replace("o", "0").replace("O", "0"))
                if d:
                    box_parts.append(d)
            else:
                break
        if not box_parts:
            return None
        if len(box_parts) == 1:
            p0 = box_parts[0]
            if p0 == "0":
                return 0
            if len(p0) < 3:
                return None
            val = int(p0)
            return val if 0 <= val <= pol_tot else None
        if any(len(bp) != 3 for bp in box_parts[1:]):
            if all(len(bp) == 1 for bp in box_parts):
                val = int("".join(box_parts))
                return val if 0 <= val <= pol_tot else None
            return None
        val = int("".join(box_parts))
        return val if 0 <= val <= pol_tot else None
    return None


def repair_middle_box_vertical_rule_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Optional[int]:
    """Recover middle 3-digit amount box dropped due to vertical-rule '1's (e.g. 6 2 | 1 510 0 1 | 0 0 0 -> 62,500,000)."""
    if not raw_text or cur_amt is None or cur_amt <= 0:
        return cur_amt
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    if len(cells) < 4:
        return cur_amt
    target = int(cur_amt)
    for dt_idx in range(3, len(cells)):
        dt_cell = cells[dt_idx]
        if not (parse_compact_reiwa_date(dt_cell) or _DATE_CELL_RE.fullmatch(dt_cell)):
            continue
        g1_raw = _MID_BOX_UNIT_PREFIX_RE.sub("", cells[dt_idx - 3]).strip()
        g2_raw = _MID_BOX_UNIT_PREFIX_RE.sub("", cells[dt_idx - 2]).strip()
        g3_raw = _MID_BOX_UNIT_PREFIX_RE.sub("", cells[dt_idx - 1]).strip()
        if not re.fullmatch(r"\d(?:\s*\d)?", g1_raw):
            continue
        if not re.fullmatch(r"\d\s*\d\s*\d", g3_raw):
            continue
        g1_d = re.sub(r"\D", "", g1_raw)
        g3_d = re.sub(r"\D", "", g3_raw)
        if g1_d in ("0", "00", "10", "11") or re.fullmatch(r"7\s+1", g1_raw) or len(g3_d) != 3:
            continue
        if target != int(g1_d + g3_d):
            continue
        m_mid = _MID_BOX_CORRUPT_RE.fullmatch(g2_raw)
        if m_mid:
            mid3 = m_mid.group(1) + m_mid.group(2) + m_mid.group(3)
            return int(g1_d + mid3 + g3_d)
        if _MID_BOX_ZERO_CORRUPT_RE.fullmatch(g2_raw):
            return int(g1_d + "000" + g3_d)
    return cur_amt


def repair_unit_100_prefix_amount_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Optional[int]:
    """Repair '| 100 |' ('百' unit box misread as 100) prepended onto <1M amounts (e.g. 100,199,000 -> 199,000)."""
    if not raw_text or cur_amt is None:
        return cur_amt
    target = int(cur_amt)
    if not (100_000_000 < target <= 100_999_999):
        return cur_amt
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    if re.search(r"100[,\.]\s*000", norm_rt):
        return cur_amt
    expected_tail = target - 100_000_000
    for m in _UNIT_100_PREFIX_RE.finditer(norm_rt):
        d2 = re.sub(r"\D", "", m.group(1))
        d3 = re.sub(r"\D", "", m.group(2))
        if d2 and d3 and len(d2) <= 3 and len(d3) == 3:
            tail_val = int(d2 + d3)
            if 0 < tail_val < 1_000_000 and tail_val == expected_tail:
                return tail_val
    return cur_amt


def repair_leaked_reiwa_year_amount_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Tuple[Optional[int], Optional[str]]:
    """Repair amount corrupted by trailing Reiwa year digit(s) (e.g. '150,000 R7' -> 150,000, '| 07 | 04 18 |')."""
    if not raw_text or cur_amt is None or cur_amt < 100_000:
        return cur_amt, None
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    target = int(cur_amt)

    for m in _LEAKED_YEAR_INLINE_RE.finditer(norm_rt):
        base_v = int(m.group(1).replace(",", ""))
        yr = int(m.group(2))
        if base_v > 0 and base_v * 10 + yr == target:
            return base_v, None

    for m in _LEAKED_YEAR_SPLIT_BOX_RE.finditer(norm_rt):
        yr, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= dy <= 31 and target % 100 == yr):
            continue
        prefix_cells = [p.strip() for p in norm_rt[: m.start()].split("|") if p.strip()]
        num_parts: List[str] = []
        for raw_c in reversed(prefix_cells):
            c = _VR_CELL_UNIT_PREFIX_RE.sub("", raw_c).strip()
            if not c:
                continue
            if re.fullmatch(r"[\d\s,\.]+", c):
                num_parts.append(re.sub(r"\D", "", c))
            else:
                break
        num_parts.reverse()
        left_digs = "".join(num_parts)
        if left_digs.isdigit() and int(left_digs) > 0 and int(left_digs) == target // 100:
            return int(left_digs), f"R{yr}/{mo}/{dy}"

    return cur_amt, None


def repair_vertical_rule_amount_from_raw_text(
    raw_text: Optional[str],
    cur_amt: Optional[int],
) -> Optional[int]:
    """Repair amount corruption caused by dashed vertical rules parsed as leading '1'/'11'/'111'/'1111' or empty-box tokens."""
    if not raw_text or cur_amt is None or cur_amt < 1_000_000:
        return cur_amt
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))
    cur_s = str(int(cur_amt))

    norm_cells: List[str] = []
    for raw_c in norm_rt.split("|"):
        c = _VR_CELL_UNIT_PREFIX_RE.sub("", raw_c.strip()).strip()
        c = _VR_UNIT_SUFFIX_STRIP_RE.sub("", c).strip()
        c = _VR_CELL_PLUS_F_PREFIX_RE.sub("", c).strip()
        if c and re.search(r"\d", c) and re.fullmatch(r"[\d\s,\.]+", c):
            c = re.sub(r"\s+", " ", c.replace(".", " ").replace(",", " ")).strip()
        norm_cells.append(c)
    clean_rt = " | ".join(norm_cells)

    if cur_amt >= 10_000_000:
        m4 = _VERTICAL_RULE_4GRP_RE.search(clean_rt)
        if m4:
            g1 = re.sub(r"\s+", "", m4.group(1))
            g2 = re.sub(r"\s+", "", m4.group(2))
            g3 = re.sub(r"\s+", "", m4.group(3))
            g4 = re.sub(r"\s+", "", m4.group(4))
            if cur_amt >= 100_000_000 and re.fullmatch(r"1{1,4}", g1) and re.fullmatch(r"1{2,3}", g2) and cur_s.startswith(g1 + g2):
                val = int(g3 + g4)
                if 0 < val < cur_amt:
                    return val
            if re.fullmatch(r"1{2,4}", g1) and cur_s.startswith(g1):
                val = int(g2 + g3 + g4)
                if 0 < val < cur_amt:
                    return val

        m3 = _VERTICAL_RULE_3GRP_RE.search(clean_rt)
        if m3:
            g1 = re.sub(r"\s+", "", m3.group(1))
            g2 = re.sub(r"\s+", "", m3.group(2))
            g3 = re.sub(r"\s+", "", m3.group(3))
            if re.fullmatch(r"1{4,}", g1) and g2 != "111" and cur_s.startswith(g1):
                val = int(g2 + g3)
                if 0 < val < cur_amt:
                    return val

        m3s = _VERTICAL_RULE_3GRP_111_SHORT_RE.search(clean_rt)
        if m3s and cur_s.startswith("111"):
            g2 = re.sub(r"\s+", "", m3s.group(2))
            g3 = re.sub(r"\s+", "", m3s.group(3))
            val = int(g2 + g3)
            if 0 < val < cur_amt:
                return val

    if cur_amt >= 100_000_000 and len(cur_s) == 9:
        m3x = _VERTICAL_RULE_3GRP_11X_RE.search(clean_rt)
        if m3x:
            raw_g1 = m3x.group(1).strip()
            g1 = re.sub(r"\s+", "", raw_g1)
            g2 = re.sub(r"\s+", "", m3x.group(2))
            g3 = re.sub(r"\s+", "", m3x.group(3))
            if g1 == "111" and cur_s.startswith("111"):
                tail_val = int(g2 + g3)
                val = tail_val if tail_val > 0 else 1_000_000
                if 0 < val < cur_amt:
                    return val
            if g1.startswith("11") and g1[2] in "23456789" and cur_s.startswith(g1):
                if _VR_SPACED_11D_RE.fullmatch(raw_g1):
                    val = int(g1[2] + g2 + g3)
                    if 0 < val < cur_amt:
                        return val
            m_1d1 = _VR_SPACED_1D1_RE.fullmatch(raw_g1)
            if m_1d1 and cur_s.startswith(g1):
                d_ch = m_1d1.group(1) or m_1d1.group(2)
                val = int(d_ch + g2 + g3)
                if 0 < val < cur_amt:
                    return val

    # Drop 189 deterministic rules immediately before a standalone date cell (protecting real 3-digit 千 boxes like 1,152,000)
    nz_cells = [c for c in norm_cells if c]
    for dt_idx in range(2, len(nz_cells)):
        if not _is_standalone_later_date_cell(nz_cells[dt_idx]):
            continue
        yen_c = nz_cells[dt_idx - 1]
        th_c = nz_cells[dt_idx - 2]
        if not re.fullmatch(r"\d\s*\d\s*\d", yen_c):
            continue
        d_yen = re.sub(r"\D", "", yen_c)
        if len(d_yen) != 3:
            continue
        # (c) Inside-box vertical rule: '1 12 0 1 | 0 0 0' -> 20,000 ; '1 5 010 | 0 0 0' -> 500,000
        m_c1 = _VR_INSIDE_BOX_11D01_RE.fullmatch(th_c)
        if m_c1:
            d_th_clean = m_c1.group(1) + m_c1.group(2)
            raw_th_d = re.sub(r"\D", "", th_c)
            if cur_s == raw_th_d + d_yen:
                val = int(d_th_clean + d_yen)
                if 0 < val < cur_amt:
                    return val
        m_c2 = _VR_INSIDE_BOX_1D010_RE.fullmatch(th_c)
        if m_c2:
            d_th_clean = m_c2.group(1) + "00"
            raw_th_d = re.sub(r"\D", "", th_c)
            if cur_s == raw_th_d + d_yen:
                val = int(d_th_clean + d_yen)
                if 0 < val < cur_amt:
                    return val
        if dt_idx < 3:
            continue
        hi_c = nz_cells[dt_idx - 3]
        if hi_c not in _VR_EMPTY_UPPER_TOKENS:
            continue
        upper_digs: List[str] = []
        for uj in range(dt_idx - 3, -1, -1):
            uc = nz_cells[uj]
            if uc in _VR_EMPTY_UPPER_TOKENS:
                upper_digs.append(re.sub(r"\D", "", uc))
            else:
                break
        upper_digs.reverse()
        hi_d = "".join(upper_digs)
        # (b) Spaced '1 1 | 1 d 0 | 0 0 0' -> keep full 3-digit 千 box '1d0' (e.g. 120,000 / 150,000 / 100,000)
        if hi_c == "1 1" and cur_amt >= 10_000_000:
            m_b = _VR_SPACED_1_D_0_RE.fullmatch(th_c)
            if m_b:
                d_th_b = "1" + m_b.group(1) + m_b.group(2)
                if cur_s == hi_d + d_th_b + d_yen:
                    val = int(d_th_b + d_yen)
                    if 0 < val < cur_amt:
                        return val
        # (a) Empty upper box(es) + 1..2 digit 千 box + 3-digit 円 box
        if re.fullmatch(r"\d(?:\s*\d)?", th_c):
            d_th = re.sub(r"\D", "", th_c)
            if 1 <= len(d_th) <= 2 and (cur_s == hi_d + d_th + d_yen or cur_s == hi_d + d_yen):
                val = int(d_th + d_yen)
                if 0 < val < cur_amt:
                    return val
    return cur_amt


def apply_l05_raw_text_amount_repairs(
    form_no: Optional[int],
    raw_text: Optional[str],
    cur_amt: Optional[int],
    date_str: Optional[str] = None,
) -> Tuple[Optional[int], Optional[str]]:
    """Run deterministic L0.5 raw_text amount/date repairs on a single detail row.

    Returns `(repaired_amount, recovered_date_str_or_none)`.
    """
    amt = cur_amt
    rec_dstr: Optional[str] = None
    if not raw_text or amt is None:
        return amt, rec_dstr
    norm_rt = unicodedata.normalize("NFKC", str(raw_text))

    cz_amt = repair_comma_extra_zero_amount_from_raw_text(norm_rt, amt)
    if cz_amt is not None and cz_amt != amt:
        amt = cz_amt
    dt_amt, dt_dstr = repair_dot_thousands_ymd_concat_from_raw_text(norm_rt, amt)
    if dt_amt is not None and dt_amt != amt:
        amt = dt_amt
    if not date_str and dt_dstr:
        rec_dstr = dt_dstr
    mb_amt = repair_middle_box_vertical_rule_from_raw_text(norm_rt, amt)
    if mb_amt is not None and mb_amt != amt:
        amt = mb_amt
    u100_amt = repair_unit_100_prefix_amount_from_raw_text(norm_rt, amt)
    if u100_amt is not None and u100_amt != amt:
        amt = u100_amt
    yr_amt, yr_dstr = repair_leaked_reiwa_year_amount_from_raw_text(norm_rt, amt)
    if yr_amt is not None and yr_amt != amt:
        amt = yr_amt
    if not date_str and not rec_dstr and yr_dstr:
        rec_dstr = yr_dstr
    gd_amt, gd_dstr = repair_glued_date_amount_from_raw_text(norm_rt, amt, existing_date_str=date_str or rec_dstr)
    if gd_amt is not None and gd_amt != amt:
        amt = gd_amt
    if not date_str and not rec_dstr and gd_dstr:
        rec_dstr = gd_dstr
    l1_amt = repair_leading_1_spaced_digits_from_raw_text(norm_rt, amt)
    if l1_amt is not None and l1_amt != amt:
        amt = l1_amt
    if form_no in (14, 15, 16, None):
        vr_amt = repair_vertical_rule_amount_from_raw_text(norm_rt, amt)
        if vr_amt is not None and vr_amt != amt:
            amt = vr_amt
    return amt, rec_dstr
