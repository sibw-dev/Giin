# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.summary` split from `pipeline/forms.py` (Drop 99)."""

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
    _split_multi_number_cell_candidates,
    extract_row_amount_candidates,
    is_suspicious_multi_zero_cells,
    join_split_amount_cells,
)
from .amount_repairs import extract_form13_exp_grants_from_raw_text
from .legacy import (
    _CIRCLED_FORMULA_CELL_RE,
    _CIRCLED_NUM_RE,
    _detect_pref_code_layout,
    _find_dual_column_split,
    _strip_circled_symbol_cells,
    _strip_pref_code_from_row,
    parse_son13_expense_summary,
    parse_son2_summary,
)

_CORE5_ROW_CODES: Dict[str, str] = {
    "total_income": "1",
    "carry_over_prev": "2",
    "income_current_year": "3",
    "total_expense": "4",
    "carry_over_next": "5",
}


def _strip_core5_row_code_cells(cells: Sequence[str], expected_digit: str) -> Tuple[List[str], bool]:
    """Strip prefecture numbered row-code token ('1'..'5') before amount cells on その2 top-5 rows.

    Handles patterns such as:
    - `['(C)', ')+(D)', '1', '十億', '百万', '千', '円', '0']` -> `['十億', '百万', '千', '円', '0']`
    - `['3', '0']` -> `['0']`
    - `['ーーーーー 4', '0']` -> `['0']`
    - `['ー4)5', '0']` -> `['0']`
    """
    norm_cells = [unicodedata.normalize("NFKC", str(c or "")).strip() for c in cells]
    for idx in range(min(4, len(norm_cells))):
        tok = norm_cells[idx]
        if not tok:
            continue
        rem = norm_cells[idx + 1 :]
        has_digit_after = any(re.search(r"\d", rc) for rc in rem)
        if not has_digit_after:
            continue
        tok_comp = re.sub(r"\s+", "", tok)
        if tok_comp == expected_digit:
            return rem, True
        if re.fullmatch(rf"[ー\-―—_=~.・()（）A-Za-z+]*{expected_digit}", tok_comp):
            return rem, True
        if expected_digit == "5" and re.fullmatch(r"[ー\-―—_~=()（）\d]*[)）]5", tok_comp):
            return rem, True
        if re.fullmatch(r"[ー\-―—_~=+.・()（）A-Za-z\s]+", tok):
            continue
        break
    return list(cells), False


def parse_son2_summary_structured(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
    *,
    cell_topk_map: Optional[Dict[Tuple[int, int], List[Tuple[str, float]]]] = None,
) -> Dict[str, Any]:
    """Parse その2 into structured form_02_summary columns, preserving detected 0 vs undetected NULL."""
    rows, _inc = parse_son2_summary(recognized_grid)
    out: Dict[str, Any] = {
        "total_income": None,
        "carry_over_prev": None,
        "income_current_year": None,
        "total_expense": None,
        "carry_over_next": None,
        "dues_amount": None,
        "dues_member_count": None,
        "donation_individual": None,
        "donation_specified": None,
        "donation_corp": None,
        "donation_political_org": None,
        "donation_subtotal": None,
        "donation_mediated": None,
        "donation_anonymous": None,
        "donation_total": None,
        "donation_remarks": None,
        "business_income_total": None,
        "specified_party_income": None,
        "party_over200k_income": None,
        "party_mediated_income": None,
        "loan_income_total": None,
        "grant_income_total": None,
        "other_income_total": None,
        "other_income_under100k": None,
        "other_income_over100k": None,
        "ordinary_expense_total": None,
        "exp_personnel": None,
        "exp_utility": None,
        "exp_supplies": None,
        "exp_office": None,
        "political_expense_total": None,
        "exp_org_activity": None,
        "exp_election": None,
        "exp_business_total": None,
        "exp_business_media": None,
        "exp_business_pr": None,
        "exp_business_party": None,
        "exp_business_other": None,
        "exp_research": None,
        "exp_grants": None,
        "exp_other": None,
        "expense_remarks": None,
        "confidence": None,
        "raw_text": None,
    }

    label_to_col = (
        ("収入総額", "total_income"),
        ("入総額", "total_income"),
        ("前年からの繰越額", "carry_over_prev"),
        ("前年からの", "carry_over_prev"),
        ("本年の収入額", "income_current_year"),
        ("本年の収入", "income_current_year"),
        ("本年収入", "income_current_year"),
        ("支出総額", "total_expense"),
        ("出総額", "total_expense"),
        ("支総額", "total_expense"),
        ("支出額", "total_expense"),
        ("翌年への繰越額", "carry_over_next"),
        ("具年への繰越額", "carry_over_next"),
        ("年への繰越額", "carry_over_next"),
        ("年の額", "carry_over_next"),
        ("個人の負担する党費又は会費", "dues_amount"),
        ("党費又は会費", "dues_amount"),
        ("うち特定寄附", "donation_specified"),
        ("うちあっせんに係るもの", "donation_mediated"),
        ("寄附のあっせんによるもの", "donation_mediated"),
        ("政党匿名寄附", "donation_anonymous"),
        ("政治団体からの寄附", "donation_political_org"),
        ("政治団体からの寄付", "donation_political_org"),
        ("政治寸体からの寄附", "donation_political_org"),
        ("政治団仁からの寄附", "donation_political_org"),
        ("政治団仁からの", "donation_political_org"),
        ("(ウ)政治", "donation_political_org"),
        ("法人その他の団体からの寄附", "donation_corp"),
        ("法人その他の団体からの寄付", "donation_corp"),
        ("法人その他の寸体からの寄付", "donation_corp"),
        ("法人その他の主体からの寄附", "donation_corp"),
        ("法人その他の主体からの", "donation_corp"),
        ("(イ)法人", "donation_corp"),
        ("個人からの寄附", "donation_individual"),
        ("個人が寄附", "donation_individual"),
        ("個人か寄附", "donation_individual"),
        ("(ア)個人からの", "donation_individual"),
        ("寄附の合計", "donation_total"),
        ("寄附合計", "donation_total"),
        ("合計(ア", "donation_total"),
        ("計(ア+", "donation_total"),
        ("計(ア十", "donation_total"),
        ("(ア+イ", "donation_total"),
        ("(ア十イ", "donation_total"),
        ("合(ア", "donation_total"),
        ("合(アイ", "donation_total"),
        ("合(アーイ", "donation_total"),
        ("寄附小計", "donation_subtotal"),
        ("小計(ア", "donation_subtotal"),
        ("小記(ア", "donation_subtotal"),
        ("小((ア)", "donation_subtotal"),
        ("(ア)+(イ)", "donation_subtotal"),
        ("(ア)十(イ)", "donation_subtotal"),
        (")ア(+", "donation_subtotal"),
        ("小計(イ)+(ウ)", "donation_subtotal"),
        ("特定パーティー", "specified_party_income"),
        ("機関紙誌の発行その他の事業による収入", "business_income_total"),
        ("借入金", "loan_income_total"),
        ("本部又は支部から供与された交付金に係る収入", "grant_income_total"),
        ("その他の収入", "other_income_total"),
        ("経常経費の合計", "ordinary_expense_total"),
        ("経常経費", "ordinary_expense_total"),
        ("人件費", "exp_personnel"),
        ("(1)費", "exp_personnel"),
        ("光熱水費", "exp_utility"),
        ("(2)水費", "exp_utility"),
        ("備品・消耗品費", "exp_supplies"),
        ("備品消耗品費", "exp_supplies"),
        ("事務所費", "exp_office"),
        ("(4)所費", "exp_office"),
        ("政治活動費の合計", "political_expense_total"),
        ("政治活動費", "political_expense_total"),
        ("組織活動費", "exp_org_activity"),
        ("選挙関係費", "exp_election"),
        ("機関紙誌の発行その他の事業費", "exp_business_total"),
        ("機関紙誌の発行事業費", "exp_business_media"),
        ("宣伝事業費", "exp_business_pr"),
        ("政治資金パーティー開催事業費", "exp_business_party"),
        ("その他の事業費", "exp_business_other"),
        ("調査研究費", "exp_research"),
        ("寄附・交付金", "exp_grants"),
        ("その他の経費", "exp_other"),
    )

    def _row_zero_marker(raw_row: List[Tuple[str, float]]) -> bool:
        comps = [re.sub(r"[\s\.・¥￥円,]+", "", unicodedata.normalize("NFKC", txt or "")) for txt, _ in raw_row[1:]]
        digit_only = [c for c in comps if c.isdigit()]
        if digit_only:
            joined = "".join(digit_only)
            return joined == "0"
        # Single zero/deg marker when no real positive digits appear in the row
        non_empty_c = [c for c in comps if c]
        if len(non_empty_c) >= 1 and all(c in ("〇", "○", "゜", "\u309a", "°") for c in non_empty_c):
            return True
        return any(c in ("〇", "○", "゜", "\u309a", "°") for c in comps) and not any(re.search(r"[1-9]", c) for c in comps)

    multi_zero_flags: List[str] = []
    confs: List[float] = []
    raw_lines: List[str] = []
    cands_by_col: Dict[str, List[int]] = {}

    def _add_col_cands(col_name: str, vals: Sequence[int]) -> None:
        bucket = cands_by_col.setdefault(col_name, [])
        for v in vals:
            if v is not None and int(v) not in bucket:
                bucket.append(int(v))

    prev_carry_idx: Optional[int] = None
    dues_from_explicit_kingaku = False
    seen_donation_lbl = False
    for idx_r, rec in enumerate(rows):
        if rec.get("confidence") is not None:
            confs.append(float(rec["confidence"]))
        if rec.get("raw_text"):
            raw_lines.append(str(rec["raw_text"]))
        lbl = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec.get("item_name") or ""))
        if ("寄附" in lbl and ("区分" in lbl or "除く" in lbl)) or "(2)寄附" in lbl or "2)寄附" in lbl:
            seen_donation_lbl = True
        cands = list(rec.get("amount_candidates") or [])
        cand_src = rec.get("cleaned_raw_text") or rec.get("raw_text")
        if cand_src:
            raw_parts = str(cand_src).split(" | ")[1:]
            for cv in extract_row_amount_candidates(raw_parts or [str(cand_src)], allow_zero=True):
                if cv not in cands:
                    cands.append(cv)
        amt = int(cands[0]) if cands else None
        if amt is None and re.search(r"[|｜]\s*[〇○]\s*$", unicodedata.normalize("NFKC", rec.get("raw_text") or "")):
            amt = 0
            cands.insert(0, 0)
        for kw, col in label_to_col:
            if kw in lbl:
                if col == "dues_amount" and (
                    ("員数" in lbl or "納入した人の" in lbl or "人数" in lbl or "三数" in lbl)
                    and "金額" not in lbl
                ):
                    continue
                if col == "dues_amount" and "金額" not in lbl and amt is not None and 0 < amt <= 10:
                    continue
                if col == "carry_over_prev":
                    prev_carry_idx = idx_r
                _add_col_cands(col, cands)
                if col == "dues_amount" and "金額" in lbl and amt is not None:
                    if out[col] is None or not dues_from_explicit_kingaku:
                        out[col] = amt
                        dues_from_explicit_kingaku = True
                elif out[col] is None and amt is not None:
                    out[col] = amt
                break
        # Merged `金額 員数 | 1,023,754 円 1,162 人` row before `(2)寄附` (even when `党費` was on prior line)
        if not seen_donation_lbl and "金額" in lbl and "員数" in lbl:
            raw_t_m = unicodedata.normalize("NFKC", rec.get("raw_text") or "")
            m_yen_nin = re.search(r"(\d[\d,]*)\s*円.*?(\d[\d,]*)\s*人", raw_t_m)
            if m_yen_nin:
                yv = int(m_yen_nin.group(1).replace(",", ""))
                nv = int(m_yen_nin.group(2).replace(",", ""))
                if out["dues_amount"] is None or not dues_from_explicit_kingaku:
                    out["dues_amount"] = yv
                    dues_from_explicit_kingaku = True
                _add_col_cands("dues_amount", [yv])
                if out["dues_member_count"] is None:
                    out["dues_member_count"] = nv
            elif len(cands) >= 2:
                if out["dues_amount"] is None:
                    out["dues_amount"] = int(cands[0])
                if out["dues_member_count"] is None:
                    out["dues_member_count"] = int(cands[1])
        if ("党費" in lbl or "会費" in lbl or "員数" in lbl) and out["dues_member_count"] is None:
            raw_t = unicodedata.normalize("NFKC", rec.get("raw_text") or "")
            m_cnt = re.search(r"(\d[0-9,]*)\s*人", raw_t)
            if m_cnt:
                out["dues_member_count"] = int(m_cnt.group(1).replace(",", ""))
            elif "員数" in lbl and "金額" not in lbl and cands:
                out["dues_member_count"] = int(cands[0])
        if idx_r > 0 and ("員数" in lbl or "納入した人の" in lbl or "人数" in lbl or "三数" in lbl) and out["dues_amount"] is None:
            prev_rec = rows[idx_r - 1]
            prev_lbl = re.sub(r"[\s\.・:：|｜]+", "", unicodedata.normalize("NFKC", prev_rec.get("item_name") or ""))
            if re.match(r"^金[額類頼領頭顔]", prev_lbl) and "寄附" not in prev_lbl and "区分" not in prev_lbl:
                prev_cands = list(prev_rec.get("amount_candidates") or [])
                prev_src = prev_rec.get("cleaned_raw_text") or prev_rec.get("raw_text")
                if prev_src:
                    for cv in extract_row_amount_candidates(str(prev_src).split(" | ")[1:] or [str(prev_src)], allow_zero=True):
                        if cv not in prev_cands:
                            prev_cands.append(cv)
                if prev_cands:
                    _add_col_cands("dues_amount", prev_cands)
                    out["dues_amount"] = int(prev_cands[0])

    # Positional top-5 anchoring around (前年からの繰越額) when garbled OCR damaged '収入総額'/'支出総額'
    # or Tochigi left '本年の収入額' label cell blank.
    if prev_carry_idx is not None:
        for offset, col_name in ((-1, "total_income"), (1, "income_current_year"), (2, "total_expense"), (3, "carry_over_next")):
            pos = prev_carry_idx + offset
            if 0 <= pos < len(rows):
                c_pos = list(rows[pos].get("amount_candidates") or [])
                if rows[pos].get("raw_text"):
                    pos_src = str(rows[pos]["raw_text"])
                    pos_parts = pos_src.split(" | ")[1:] if str(rows[pos].get("item_name") or "").strip() else pos_src.split(" | ")
                    for cv in extract_row_amount_candidates(pos_parts, allow_zero=True):
                        if cv not in c_pos:
                            c_pos.append(cv)
                if c_pos:
                    _add_col_cands(col_name, c_pos)
                    if out[col_name] is None:
                        out[col_name] = int(c_pos[0])

    # Rule L2-1 (Drop 142 / Drop 184): Detect prefecture numbered row-code template ('1'..'5' column before amount)
    # on その2 top-5 summary rows, including leading section boxes (`ニ | 翌年への繰越額 | 5 | , 0 | 円`)
    # and dotted-zero fillers (`2 | . . 0 | 円`).
    _CORE5_LEAD_MARKERS = frozenset({"1", "2", "I", "II", "Ⅰ", "Ⅱ", "イ", "ロ", "ニ", "一", "二"})
    row_code_override_cells: Dict[int, List[Tuple[str, float]]] = {}
    row_code_cols_by_row: Dict[int, str] = {}
    core5_code_hits: set[str] = set()
    explicit_single_zero_code = False
    for r_idx_rc, gr_rc in enumerate(recognized_grid or []):
        rt_rc = [normalize_text(c[0]) or "" for c in gr_rc]
        if not rt_rc:
            continue
        lbl_idx_rc = 0
        first_tok = re.sub(r"[\s\.・:：()（）]+", "", unicodedata.normalize("NFKC", rt_rc[0] or ""))
        if (not first_tok or first_tok in _CORE5_LEAD_MARKERS) and len(rt_rc) >= 3:
            lbl_idx_rc = 1
        rc_comp = re.sub(r"[\s\.・:：()（）]+", "", unicodedata.normalize("NFKC", rt_rc[lbl_idx_rc] if lbl_idx_rc < len(rt_rc) else ""))
        if not rc_comp:
            continue
        for kw_rc, col_rc in label_to_col:
            if col_rc not in _CORE5_ROW_CODES or kw_rc not in rc_comp:
                continue
            exp_dig = _CORE5_ROW_CODES[col_rc]
            stripped_vals, matched_rc = _strip_core5_row_code_cells(rt_rc[lbl_idx_rc + 1 :], exp_dig)
            if matched_rc:
                core5_code_hits.add(col_rc)
                row_code_cols_by_row[r_idx_rc] = col_rc
                tail_n = len(stripped_vals)
                if tail_n > 0:
                    row_code_override_cells[r_idx_rc] = list(gr_rc[len(gr_rc) - tail_n :])
                    digit_tails = [sv for sv in stripped_vals if re.search(r"\d", sv)]
                    if exp_dig in ("2", "3", "4", "5") and len(digit_tails) == 1 and re.sub(r"[\s円¥￥,\.・]+", "", unicodedata.normalize("NFKC", digit_tails[0])) == "0":
                        explicit_single_zero_code = True
            break
    numbered_template_detected = len(core5_code_hits) >= 2 or explicit_single_zero_code
    if numbered_template_detected:
        for r_idx_rc, tail_cells in row_code_override_cells.items():
            col_rc = row_code_cols_by_row.get(r_idx_rc)
            if not col_rc:
                continue
            tail_texts = [str(c[0] or "") for c in tail_cells]
            tail_digit_cells = [re.sub(r"[\s円¥￥,\.・]+", "", unicodedata.normalize("NFKC", t)) for t in tail_texts if re.search(r"\d", t)]
            if tail_digit_cells == ["0"]:
                out[col_rc] = 0
                _add_col_cands(col_rc, [0])
            else:
                rc_clean = extract_row_amount_candidates(tail_texts, allow_zero=True)
                if rc_clean:
                    out[col_rc] = rc_clean[0]
                    _add_col_cands(col_rc, rc_clean)

    # Collect scored Top-K candidates per summary column when L0 provides PARSeq Top-K alternatives
    scored_cands_by_col: Dict[str, List[Tuple[int, float]]] = {}
    if cell_topk_map:
        for r_idx_tk, gr_tk in enumerate(recognized_grid or []):
            rt_tk = [re.sub(r"[\s\.・:：()（）]+", "", unicodedata.normalize("NFKC", normalize_text(c[0]) or "")) for c in gr_tk]
            if not rt_tk:
                continue
            lbl_src = rt_tk[0]
            if lbl_src in _CORE5_LEAD_MARKERS and len(rt_tk) >= 3:
                lbl_src = rt_tk[1]
            matched_col_tk: Optional[str] = None
            for kw_tk, col_tk in label_to_col:
                if kw_tk in lbl_src:
                    matched_col_tk = col_tk
                    break
            if not matched_col_tk:
                continue
            for c_idx_tk in range(1, len(gr_tk)):
                topk_list = cell_topk_map.get((r_idx_tk, c_idx_tk))
                if not topk_list:
                    continue
                for alt_txt, alt_prob in topk_list:
                    for iv in extract_row_amount_candidates([alt_txt], allow_zero=True):
                        scored_cands_by_col.setdefault(matched_col_tk, []).append((int(iv), float(alt_prob)))
                        _add_col_cands(matched_col_tk, [int(iv)])

    # Scan raw recognized_grid (split dual-column halves and strip pref code cols first)
    in_dues_block = False
    in_donation_block = False
    seen_core5_end = False
    exp_section: Optional[str] = None
    core5_set = {"carry_over_prev", "income_current_year", "total_income", "total_expense", "carry_over_next"}
    pref_layout2 = _detect_pref_code_layout(recognized_grid)
    for r_idx, orig_grid_row in enumerate(recognized_grid or []):
        split_idx = _find_dual_column_split(orig_grid_row)
        grid_halves = [orig_grid_row[:split_idx], orig_grid_row[split_idx:]] if split_idx is not None else [orig_grid_row]
        for half_idx, raw_grid_row in enumerate(grid_halves):
            grid_row = _strip_pref_code_from_row(raw_grid_row, pref_layout2)
            row_texts = [normalize_text(c[0]) or "" for c in grid_row]
            row_text = " ".join(t for t in row_texts if t)
            row_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", row_text))
            if not row_comp:
                continue
            if "経常経費" in row_comp or any(k in row_comp for k in ("人件費", "光熱水費", "備品", "事務所費")):
                exp_section = "ordinary"
            elif "政治活動費" in row_comp or any(k in row_comp for k in ("組織活動費", "選挙関係費", "調査研究費", "寄附・交付金", "その他の経費")):
                exp_section = "political"
            if any(k in row_comp for k in ("翌年への繰越額", "翌年への繰越", "繰越額")) and "前年" not in row_comp:
                seen_core5_end = True
            if ("寄附" in row_comp and ("区分" in row_comp or "除く" in row_comp)) or "(2)寄附" in row_comp or "2)寄附" in row_comp:
                in_dues_block = False
                in_donation_block = True
            if ("党費" in row_comp or "会費" in row_comp) and "員数" not in row_comp:
                in_dues_block = True
                if _row_zero_marker(grid_row) and out["dues_amount"] is None:
                    out["dues_amount"] = 0
                elif out["dues_amount"] is None and is_suspicious_multi_zero_cells(row_texts[1:]):
                    multi_zero_flags.append("SUSPICIOUS_MULTI_ZERO_AMOUNT:dues_amount")
                window_rows = recognized_grid[r_idx : min(len(recognized_grid), r_idx + 3)]
                window_txt = " ".join(normalize_text(c[0]) or "" for r in window_rows for c in r)
                if out["dues_member_count"] is None:
                    m_cnt = re.search(r"(\d[0-9,]*)\s*人", unicodedata.normalize("NFKC", window_txt))
                    if m_cnt:
                        out["dues_member_count"] = int(m_cnt.group(1).replace(",", ""))
            elif (
                in_dues_block
                or (
                    not in_donation_block
                    and seen_core5_end
                    and re.match(r"^(?:金[額類頼領頭顔]|[・\.]*金額)", row_comp)
                    and "区分" not in row_comp
                    and "備考" not in row_comp
                )
                or re.fullmatch(r"金[額類頼領頭顔]", re.sub(r"\s+", "", unicodedata.normalize("NFKC", row_texts[0] if row_texts else "")))
            ) and half_idx == 0:
                in_dues_block = True
                if (
                    re.match(r"^(?:金[額類頼領頭顔]|[・\.]*金額|[類頼領頭]・)", row_comp)
                    or (row_comp.startswith("金") and "・" in row_comp)
                ) and (out["dues_amount"] is None or not dues_from_explicit_kingaku):
                    # Guard unit-header misread (`1.6 | 山方 | 千 | o`) before zero marker on dues row
                    _dues_tail_norm = unicodedata.normalize("NFKC", " ".join(row_texts[1:]))
                    _has_unit_hdr_zero = (
                        any(uh in _dues_tail_norm for uh in ("山方", "百万", "十億"))
                        and bool(re.search(r"(?:^|[\s|｜])[0oO〇○](?:$|[\s|｜\"”])", _dues_tail_norm))
                        and not re.search(r"\d{3,}|\d,\d{3}", _dues_tail_norm)
                    )
                    if _row_zero_marker(grid_row) or _has_unit_hdr_zero:
                        out["dues_amount"] = 0
                        dues_from_explicit_kingaku = True
                    elif is_suspicious_multi_zero_cells(row_texts[1:]):
                        multi_zero_flags.append("SUSPICIOUS_MULTI_ZERO_AMOUNT:dues_amount")
                    else:
                        amt_d = join_split_amount_cells(row_texts[1:], allow_zero=True)
                        dues_rc = extract_row_amount_candidates([str(c[0] or "") for c in grid_row[1:]], allow_zero=True)
                        if amt_d is not None:
                            _add_col_cands("dues_amount", [amt_d])
                        if dues_rc:
                            _add_col_cands("dues_amount", dues_rc)
                        if amt_d is not None:
                            out["dues_amount"] = amt_d
                            dues_from_explicit_kingaku = True
                        elif dues_rc:
                            out["dues_amount"] = dues_rc[0]
                            dues_from_explicit_kingaku = True
                        if "員数" in row_comp and out["dues_member_count"] is None and len(dues_rc) >= 2:
                            out["dues_member_count"] = dues_rc[1]
                elif ("員数" in row_comp or re.match(r"^[員長貝三]数", row_comp)) and out["dues_member_count"] is None:
                    if _row_zero_marker(grid_row):
                        out["dues_member_count"] = 0
                    else:
                        for ct in row_texts[1:]:
                            nc = re.sub(r"[\s\.・人()（）,]+", "", unicodedata.normalize("NFKC", ct))
                            if nc.isdigit():
                                out["dues_member_count"] = int(nc)
                                break

            if in_donation_block and half_idx == 0 and out["donation_individual"] is None:
                first_c_comp = re.sub(r"[\s\.・:：()（）]+", "", unicodedata.normalize("NFKC", row_texts[0] if row_texts else ""))
                if first_c_comp and not any(
                    bad in first_c_comp for bad in ("寄附の区分", "除く", "特定", "法人", "政治団体", "小計", "あっせん", "匿名", "合計", "区分")
                ):
                    lookahead_txt = "".join(
                        re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(c[0] or "")))
                        for lr in (recognized_grid or [])[r_idx + 1 : min(len(recognized_grid or []), r_idx + 5)]
                        for c in lr
                    )
                    is_a_prefix = bool(re.match(r"^(?:[\(（]?ア[\)）]|ア)", re.sub(r"\s+", "", unicodedata.normalize("NFKC", row_texts[0] if row_texts else ""))))
                    is_ind_by_lookahead = (
                        ("特定寄附" in lookahead_txt or "特定寄付" in lookahead_txt)
                        or (
                            any(k in lookahead_txt for k in ("(イ)", "法人その他の", "政治団体", "小計"))
                            and (is_a_prefix or any(ch in first_c_comp for ch in ("人", "寄", "附")))
                        )
                    )
                    if is_a_prefix or is_ind_by_lookahead:
                        if _row_zero_marker(grid_row):
                            _add_col_cands("donation_individual", [0])
                            out["donation_individual"] = 0
                        elif not is_suspicious_multi_zero_cells(row_texts[1:]):
                            rc_ind = [
                                int(v)
                                for v in extract_row_amount_candidates([str(c[0] or "") for c in grid_row[1:]], allow_zero=True)
                                if 0 <= int(v) < 100_000_000_000
                            ]
                            if rc_ind:
                                _add_col_cands("donation_individual", rc_ind)
                                out["donation_individual"] = rc_ind[0]

            if ("小計" in row_comp or row_comp == "計") and "(ア" not in row_comp and "ア)" not in row_comp and (half_idx == 1 or exp_section in ("ordinary", "political")):
                sub_col = "ordinary_expense_total" if exp_section == "ordinary" else "political_expense_total"
                if _row_zero_marker(grid_row):
                    _add_col_cands(sub_col, [0])
                    if out[sub_col] is None:
                        out[sub_col] = 0
                elif is_suspicious_multi_zero_cells(row_texts[1:]):
                    flag = f"SUSPICIOUS_MULTI_ZERO_AMOUNT:{sub_col}"
                    if flag not in multi_zero_flags:
                        multi_zero_flags.append(flag)
                else:
                    rc = extract_row_amount_candidates([str(c[0] or "") for c in grid_row[1:]], allow_zero=True)
                    if rc:
                        _add_col_cands(sub_col, rc)
                        if out[sub_col] is None:
                            out[sub_col] = rc[0]

            matched_cols_in_row: List[str] = []
            for kw, col in label_to_col:
                if kw not in row_comp:
                    continue
                if col == "dues_amount" and (
                    ("員数" in row_comp or "納入した人の" in row_comp or "人数" in row_comp or "三数" in row_comp)
                    and "金額" not in row_comp
                ):
                    continue
                if col == "dues_amount" and "金額" not in row_comp and not _row_zero_marker(grid_row):
                    rc_chk_d = extract_row_amount_candidates([str(c[0] or "") for c in grid_row[1:]], allow_zero=True)
                    if rc_chk_d and 0 < rc_chk_d[0] <= 10:
                        continue
                if col in matched_cols_in_row:
                    continue
                if _row_zero_marker(grid_row):
                    _add_col_cands(col, [0])
                    if out[col] is None:
                        out[col] = 0
                elif numbered_template_detected and r_idx in row_code_override_cells and col in _CORE5_ROW_CODES:
                    pass
                elif is_suspicious_multi_zero_cells(row_texts[1:]):
                    flag = f"SUSPICIOUS_MULTI_ZERO_AMOUNT:{col}"
                    if flag not in multi_zero_flags:
                        multi_zero_flags.append(flag)
                else:
                    row_cands = extract_row_amount_candidates([str(c[0] or "") for c in grid_row[1:]], allow_zero=True)
                    if row_cands:
                        _add_col_cands(col, row_cands)
                        if out[col] is None:
                            pick_idx = min(len(matched_cols_in_row), len(row_cands) - 1) if len(row_cands) > len(matched_cols_in_row) else 0
                            out[col] = row_cands[pick_idx]
                matched_cols_in_row.append(col)
                if col not in core5_set:
                    break

    # Safe fallback from fallback_text ONLY for explicit single-0 / 〇 / ゜ or multi-digit formatted amounts
    fb_lines = [unicodedata.normalize("NFKC", ln).strip() for ln in (fallback_text or "").splitlines() if ln and ln.strip()]
    prev_fb_cands: List[int] = []
    in_dues_fb = False
    in_donation_fb = False
    seen_core5_end_fb = False
    for fb_idx, ln in enumerate(fb_lines):
        ln_norm = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", ln)
        comp = re.sub(r"\s+", "", ln_norm)
        if any(k in comp for k in ("翌年への繰越額", "翌年への繰越")) and "前年" not in comp:
            seen_core5_end_fb = True
        if ("寄附" in comp and ("区分" in comp or "除く" in comp)) or "(2)寄附" in comp or "2)寄附" in comp:
            in_dues_fb = False
            in_donation_fb = True
        if ("党費又は会費" in comp or "個人の負担する党費" in comp) and "員数" not in comp:
            in_dues_fb = True
        elif (in_dues_fb or (not in_donation_fb and seen_core5_end_fb)) and re.match(r"^(?:金[|｜\s・\.]*[額類頼領頭顔]|金額)", comp) and "区分" not in comp and "備考" not in comp and (out["dues_amount"] is None or not dues_from_explicit_kingaku):
            in_dues_fb = True
            tail_d = re.sub(r"^金[|｜\s・\.]*[額類頼領頭顔]?", "", comp)
            if re.match(r"^(?:[・\.\|｜:：]*0(?:[円|｜]|$)(?!0)|[・\.\|｜:：]*[〇○゜\u309a°])", tail_d):
                _add_col_cands("dues_amount", [0])
                out["dues_amount"] = 0
                dues_from_explicit_kingaku = True
            else:
                cells_d = [c.strip() for c in ln_norm.split("|") if c.strip()]
                amt_dj = join_split_amount_cells(cells_d[1:], allow_zero=True) if len(cells_d) > 1 else None
                dues_rc_fb = extract_row_amount_candidates(cells_d[1:], allow_zero=True) if len(cells_d) > 1 else []
                if dues_rc_fb:
                    _add_col_cands("dues_amount", dues_rc_fb)
                dues_c = [amt_dj] if amt_dj is not None else extract_amount_candidates(tail_d, require_currency_or_hundreds=True)
                if dues_c:
                    _add_col_cands("dues_amount", [int(dues_c[-1])])
                    out["dues_amount"] = int(dues_c[-1])
                    dues_from_explicit_kingaku = True
        if in_donation_fb and out["donation_individual"] is None:
            cells_fb = [c.strip() for c in ln_norm.split("|") if c.strip()]
            first_fb_comp = re.sub(r"[\s\.・:：()（）]+", "", cells_fb[0]) if cells_fb else ""
            if (
                first_fb_comp
                and len(cells_fb) >= 2
                and not any(
                    bad in first_fb_comp for bad in ("寄附の区分", "除く", "特定", "法人", "政治団体", "小計", "あっせん", "匿名", "合計", "区分")
                )
            ):
                la_fb = "".join(re.sub(r"\s+", "", x) for x in fb_lines[fb_idx + 1 : min(len(fb_lines), fb_idx + 5)])
                is_a_fb = bool(re.match(r"^(?:[\(（]?ア[\)）]|ア)", re.sub(r"\s+", "", cells_fb[0])))
                if is_a_fb or "特定寄附" in la_fb or "特定寄付" in la_fb or (
                    any(k in la_fb for k in ("(イ)", "法人その他の", "政治団体", "小計"))
                    and any(ch in first_fb_comp for ch in ("人", "寄", "附"))
                ):
                    rc_fb_ind = [
                        int(v)
                        for v in extract_row_amount_candidates(cells_fb[1:], allow_zero=True)
                        if 0 <= int(v) < 100_000_000_000
                    ]
                    if rc_fb_ind:
                        _add_col_cands("donation_individual", rc_fb_ind)
                        out["donation_individual"] = rc_fb_ind[0]
        if ("党費" in comp or "会費" in comp or "納入員数" in comp or "員数" in comp) and out["dues_member_count"] is None:
            m_cnt = re.search(r"(\d[0-9,]*)\s*人", ln_norm)
            if m_cnt:
                out["dues_member_count"] = int(m_cnt.group(1).replace(",", ""))
        if not re.search(r"[\u3040-\u9fff]", ln_norm):
            pc = extract_amount_candidates(ln_norm, require_currency_or_hundreds=True)
            if pc:
                prev_fb_cands = pc
                continue
        matched_fb = False
        for kw, col in label_to_col:
            if kw in comp:
                if col == "dues_amount" and ("員数" in comp or "納入した人の" in comp) and "金額" not in comp:
                    continue
                matched_fb = True
                m_kw = re.search(re.escape(kw), comp)
                tail = comp[m_kw.end() :] if m_kw else ""
                if tail and re.match(r"^(?:[|｜:：()（）人]*0(?:[人円(]|$)(?!0)|[〇○゜\u309a°])", tail) and not prev_fb_cands:
                    _add_col_cands(col, [0])
                    if out[col] is None:
                        out[col] = 0
                elif tail and re.match(r"^[|｜:：]*0{2,}(?:[円|｜]|$)", tail):
                    flag = f"SUSPICIOUS_MULTI_ZERO_AMOUNT:{col}"
                    if flag not in multi_zero_flags:
                        multi_zero_flags.append(flag)
                elif tail and re.search(r"\d", tail):
                    cands = extract_amount_candidates(tail, require_currency_or_hundreds=True)
                    if cands:
                        _add_col_cands(col, [int(c) for c in cands])
                        if out[col] is None:
                            out[col] = int(cands[-1])
                elif prev_fb_cands:
                    _add_col_cands(col, [int(c) for c in prev_fb_cands])
                    if out[col] is None:
                        out[col] = int(prev_fb_cands[-1])
                break
        prev_fb_cands = [] if matched_fb else []

    # Add sub-income category sum candidates (e.g. donation_total + dues + business + loan + grant + other)
    don_cands: List[int] = []
    for dk in ("donation_total", "donation_subtotal"):
        dv0 = out.get(dk)
        if dv0 is not None and int(dv0) not in don_cands:
            don_cands.append(int(dv0))
        for dv in cands_by_col.get(dk) or []:
            if int(dv) not in don_cands:
                don_cands.append(int(dv))
    if not don_cands:
        don_cands = [0]
    other_cats = sum(
        int(out.get(k) or 0)
        for k in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
    )
    for dv in don_cands:
        sub_inc = int(dv) + other_cats
        if sub_inc > 0:
            _add_col_cands("income_current_year", [sub_inc])

    reconcile_son2_with_identities(out, cands_by_col)

    # Repair dues_amount inflated by leading stray border box when core5 income_current_year is confirmed
    ic_solved = out.get("income_current_year")
    dues_cur = out.get("dues_amount")
    if ic_solved is not None and int(ic_solved) > 0 and dues_cur is not None and int(dues_cur) > int(ic_solved):
        don_used = out.get("donation_total")
        if don_used is None:
            don_used = out.get("donation_subtotal")
        other_inc = sum(
            int(v or 0)
            for v in (
                don_used,
                out.get("business_income_total"),
                out.get("loan_income_total"),
                out.get("grant_income_total"),
                out.get("other_income_total"),
            )
        )
        dues_cands = [int(c) for c in (cands_by_col.get("dues_amount") or []) if 0 <= int(c) <= int(ic_solved)]
        dues_target = int(ic_solved) - other_inc
        if other_inc <= int(ic_solved) and dues_target in dues_cands:
            out["dues_amount"] = dues_target
        elif dues_cands:
            suffix_cands = [c for c in dues_cands if str(int(dues_cur)).endswith(str(c))]
            if other_inc <= int(ic_solved):
                fit = [c for c in (suffix_cands or dues_cands) if c <= dues_target]
                if fit:
                    out["dues_amount"] = max(fit)
            elif suffix_cands:
                out["dues_amount"] = max(suffix_cands)

    # Deterministic donation & zero propagation on その2
    don_keys = ("donation_individual", "donation_corp", "donation_political_org", "donation_subtotal", "donation_anonymous", "donation_total")
    if out["income_current_year"] == 0 and all(out.get(k) in (None, 0) for k in don_keys):
        out["donation_subtotal"] = 0
        out["donation_total"] = 0
    if out["total_expense"] == 0 and out.get("ordinary_expense_total") in (None, 0) and out.get("political_expense_total") in (None, 0):
        out["ordinary_expense_total"] = 0
        out["political_expense_total"] = 0

    d_ind, d_corp, d_pol = out.get("donation_individual"), out.get("donation_corp"), out.get("donation_political_org")
    d_anon = out.get("donation_anonymous")
    if any(v is not None for v in (d_ind, d_corp, d_pol)):
        calc_sub = int(d_ind or 0) + int(d_corp or 0) + int(d_pol or 0)
        has_don_mz = any("donation_" in f for f in multi_zero_flags)
        cur_sub = out.get("donation_subtotal")
        cur_tot = out.get("donation_total")
        if cur_sub is None and (not has_don_mz) and (
            all(v is not None for v in (d_ind, d_corp, d_pol))
            or (cur_tot is not None and calc_sub + int(d_anon or 0) == int(cur_tot))
            or (out.get("income_current_year") is not None and calc_sub <= int(out["income_current_year"]))
        ):
            out["donation_subtotal"] = calc_sub
            # Oita rule: when donation_subtotal & donation_total are both blank but dues + calc_sub + other_known == income_current_year, set donation_total too
            if cur_tot is None and d_anon in (None, 0) and out.get("income_current_year") is not None:
                _other_inc_nd = sum(
                    int(out.get(k) or 0)
                    for k in ("dues_amount", "business_income_total", "loan_income_total", "grant_income_total", "other_income_total")
                )
                if calc_sub > 0 and _other_inc_nd + calc_sub == int(out["income_current_year"]):
                    out["donation_total"] = calc_sub
        elif (
            cur_sub is not None
            and calc_sub > 0
            and calc_sub > int(cur_sub)
            and (
                str(calc_sub).startswith(str(cur_sub))
                or (calc_sub in (cands_by_col.get("donation_subtotal") or []) and str(calc_sub).endswith(str(cur_sub)))
            )
            and (out.get("income_current_year") is None or calc_sub <= int(out["income_current_year"]))
        ):
            out["donation_subtotal"] = calc_sub
        cur_sub2 = out.get("donation_subtotal")
        if cur_sub2 is not None and d_anon in (None, 0) and not has_don_mz:
            is_tail_clipped_tot = (
                cur_tot is not None
                and cur_tot > 0
                and int(cur_sub2) > int(cur_tot)
                and (
                    str(cur_sub2).startswith(str(cur_tot))
                    or (int(cur_sub2) in (cands_by_col.get("donation_total") or []) and str(cur_sub2).endswith(str(cur_tot)))
                    or (int(cur_tot) * 10 <= int(cur_sub2) < int(cur_tot) * 10 + 10)
                    or (int(cur_tot) == int(cur_sub2) // 10)
                    or (int(cur_tot) % 10 == 0 and int(cur_tot) // 10 == int(cur_sub2) // 10)
                )
            )
            if cur_tot is None or is_tail_clipped_tot:
                out["donation_total"] = int(cur_sub2)
            elif (
                cur_tot is not None
                and calc_sub > 0
                and cur_tot > 0
                and calc_sub > int(cur_tot)
                and calc_sub == int(cur_sub2)
                and (str(calc_sub).startswith(str(cur_tot)) or str(calc_sub).endswith(str(cur_tot)))
            ):
                out["donation_total"] = calc_sub
    if (
        out.get("donation_subtotal") is not None
        and out.get("donation_total") is not None
        and int(out["donation_subtotal"]) == int(out["donation_total"]) > 0
        and int(out.get("donation_corp") or 0) == 0
        and int(out.get("donation_political_org") or 0) == 0
        and out.get("donation_individual") is not None
        and int(out["donation_individual"]) > int(out["donation_subtotal"])
        and str(int(out["donation_individual"])).endswith(str(int(out["donation_subtotal"])))
    ):
        out["donation_individual"] = int(out["donation_subtotal"])
    elif out.get("donation_subtotal") is not None and d_anon in (None, 0):
        cur_sub2 = int(out["donation_subtotal"])
        cur_tot = out.get("donation_total")
        if cur_tot is None or (
            cur_tot > 0
            and cur_sub2 > int(cur_tot)
            and (
                str(cur_sub2).startswith(str(cur_tot))
                or (int(cur_tot) % 10 == 0 and int(cur_tot) // 10 == int(cur_sub2) // 10)
            )
        ):
            out["donation_total"] = cur_sub2
    elif out.get("donation_total") is not None and d_anon in (None, 0) and out.get("donation_subtotal") is None:
        out["donation_subtotal"] = int(out["donation_total"])

    # Repair single OCR-inflated donation component when donation_subtotal == donation_total is confirmed
    if (
        out.get("donation_subtotal") is not None
        and out.get("donation_total") is not None
        and int(out["donation_subtotal"]) == int(out["donation_total"]) > 0
        and out.get("donation_anonymous") in (None, 0)
    ):
        sub_v = int(out["donation_subtotal"])
        don_cat_cols = ("donation_individual", "donation_corp", "donation_political_org")
        cur_sum_3 = sum(int(out.get(k) or 0) for k in don_cat_cols)
        if cur_sum_3 != sub_v:
            rep_cands: List[Tuple[str, int]] = []
            for k in don_cat_cols:
                others = [out.get(o) for o in don_cat_cols if o != k]
                if any(o is None for o in others):
                    continue
                other_s = sum(int(o) for o in others if o is not None)
                rem = sub_v - other_s
                if rem < 0:
                    continue
                kv = out.get(k)
                if kv is not None and int(kv) > rem:
                    kvs, rs = str(int(kv)), str(rem)
                    if (
                        (rem == 0 and int(kv) < 1000)
                        or rem in (cands_by_col.get(k) or [])
                        or (rem > 0 and len(rs) >= 4 and (kvs.endswith(rs[-4:]) or kvs.startswith(rs[:4]) or rs in kvs))
                    ):
                        rep_cands.append((k, rem))
            if len(rep_cands) == 1:
                out[rep_cands[0][0]] = rep_cands[0][1]

    # Deterministic 2-of-3 donation category solver when donation_subtotal (or donation_total w/o anonymous) is positive
    sub_solve = out.get("donation_subtotal")
    if sub_solve is None and out.get("donation_total") is not None and out.get("donation_anonymous") in (None, 0):
        sub_solve = out.get("donation_total")
    if (
        sub_solve is not None
        and int(sub_solve) > 0
        and out.get("donation_anonymous") in (None, 0)
        and (out.get("income_current_year") is None or int(sub_solve) <= int(out["income_current_year"]))
    ):
        don_cat_cols = ("donation_individual", "donation_corp", "donation_political_org")
        missing_don_cols = [k for k in don_cat_cols if out.get(k) is None]
        if len(missing_don_cols) == 1:
            known_sum = sum(int(out[k]) for k in don_cat_cols if out.get(k) is not None)
            rem_don = int(sub_solve) - known_sum
            if rem_don >= 0:
                out[missing_don_cols[0]] = rem_don
                if out.get("donation_subtotal") is None:
                    out["donation_subtotal"] = int(sub_solve)
                if out.get("donation_total") is None:
                    out["donation_total"] = int(sub_solve)

    # If その2都 already confirmed total_expense and ordinary_expense_total, infer political_expense_total when unambiguous
    if out.get("total_expense") is not None:
        te = int(out["total_expense"])
        oe = out.get("ordinary_expense_total")
        pe = out.get("political_expense_total")
        if oe is not None and pe is None and 0 <= int(oe) <= te:
            out["political_expense_total"] = te - int(oe)
        elif pe is not None and oe is None and 0 <= int(pe) <= te:
            out["ordinary_expense_total"] = te - int(pe)

    # Uniqueness-guarded 6-identity solver over L0 PARSeq Top-K candidates (only adopts status == "unique_solved")
    _db_to_solver_key = {
        "carry_over_prev": "carried_over_prev",
        "income_current_year": "income_current_year",
        "total_income": "income_total",
        "total_expense": "expenditure_total",
        "carry_over_next": "carried_over_next",
        "dues_amount": "dues_amount",
        "donation_individual": "donation_individual",
        "donation_corp": "donation_corp",
        "donation_political_org": "donation_political_org",
        "donation_subtotal": "donation_subtotal",
        "donation_anonymous": "donation_anonymous",
        "donation_total": "donation_total",
        "business_income_total": "business_income_total",
        "loan_income_total": "loan_income_total",
        "grant_income_total": "grant_income_total",
        "other_income_total": "other_income_total",
        "ordinary_expense_total": "ordinary_expense_total",
        "political_expense_total": "political_expense_total",
    }
    _solver_to_db_key = {v: k for k, v in _db_to_solver_key.items()}
    _core5_ready = all(
        out.get(k) is not None
        for k in ("carry_over_prev", "income_current_year", "total_income", "total_expense", "carry_over_next")
    )
    if _core5_ready and (scored_cands_by_col or any(len(v) > 1 for v in cands_by_col.values())):
        from ..identity_solver import solve_summary_identities_from_candidates, validate_accounting_identities

        solver_base = {s_key: int(out[d_key] or 0) for d_key, s_key in _db_to_solver_key.items()}
        if validate_accounting_identities(solver_base):
            field_cands: Dict[str, List[Tuple[int, float]]] = {}
            for d_key, s_key in _db_to_solver_key.items():
                if d_key not in scored_cands_by_col and len(cands_by_col.get(d_key) or []) <= 1:
                    continue
                bucket_s: List[Tuple[int, float]] = []
                if out.get(d_key) is not None:
                    bucket_s.append((int(out[d_key]), 0.92))
                for val_s, prob_s in scored_cands_by_col.get(d_key) or []:
                    bucket_s.append((int(val_s), float(prob_s)))
                for idx_c, val_c in enumerate(cands_by_col.get(d_key) or []):
                    bucket_s.append((int(val_c), max(0.50, 0.80 - 0.05 * idx_c)))
                if bucket_s:
                    field_cands[s_key] = bucket_s
            if field_cands:
                solver_res = solve_summary_identities_from_candidates(solver_base, field_cands)
                if solver_res.status == "unique_solved" and solver_res.edits and solver_res.resolved_values is not None:
                    for edit in solver_res.edits:
                        s_fld = str(edit["field"])
                        d_fld = _solver_to_db_key[s_fld]
                        out[d_fld] = int(solver_res.resolved_values[s_fld])
                    out["_identity_solver_repairs"] = list(solver_res.edits)

    out["confidence"] = float(min(confs)) if confs else None
    out["raw_text"] = "\n".join(raw_lines) if raw_lines else (fallback_text.strip() or None)
    if cands_by_col:
        out["_cands_by_col"] = cands_by_col
    if multi_zero_flags:
        out["_multi_zero_flags"] = multi_zero_flags
    return out


def reconcile_son2_with_identities(
    out: Dict[str, Any],
    cands_by_col: Dict[str, List[int]],
) -> None:
    """Reconcile the 5 core summary totals on その2 using exact arithmetic equations and OCR candidate lists."""
    core_cols = ("carry_over_prev", "income_current_year", "total_income", "total_expense", "carry_over_next")
    present_cnt = sum(1 for col in core_cols if out.get(col) is not None or bool(cands_by_col.get(col)))
    if present_cnt < 3:
        return

    p0 = out.get("carry_over_prev")
    c0 = out.get("income_current_year")
    i0 = out.get("total_income")
    e0 = out.get("total_expense")
    n0 = out.get("carry_over_next")
    if (
        p0 is not None and c0 is not None and i0 is not None and e0 is not None and n0 is not None
        and int(p0) + int(c0) == int(i0) and int(i0) - int(e0) == int(n0)
    ):
        return

    # Pass A: Search over OCR candidate combinations for exact satisfaction of BOTH identities
    opts: Dict[str, List[Tuple[int, int, int]]] = {}  # (val, is_primary, rank_penalty)
    for col in core_cols:
        prim = out.get(col)
        col_cands: List[int] = []
        if prim is not None:
            col_cands.append(int(prim))
        for cv in cands_by_col.get(col) or []:
            if int(cv) not in col_cands and len(col_cands) < 6:
                col_cands.append(int(cv))
        opts[col] = [
            (val, 1 if (prim is not None and val == int(prim) and idx == 0) else 0, idx)
            for idx, val in enumerate(col_cands)
        ]

    if all(opts[col] for col in core_cols):
        # Quick lookup map for total_income and carry_over_next to keep search O(N^3) ~ <500 checks
        i_map = {v: (is_p, rk) for v, is_p, rk in opts["total_income"]}
        n_map = {v: (is_p, rk) for v, is_p, rk in opts["carry_over_next"]}
        best_score: Optional[Tuple[int, int]] = None
        best_tuple: Optional[Tuple[int, int, int, int, int]] = None
        tie = False
        for vp, pp, rp in opts["carry_over_prev"]:
            for vc, pc, rc in opts["income_current_year"]:
                vi = vp + vc
                if vi not in i_map:
                    continue
                pi, ri = i_map[vi]
                for ve, pe, re_ in opts["total_expense"]:
                    vn = vi - ve
                    if vn < 0 or vn not in n_map:
                        continue
                    pn, rn = n_map[vn]
                    prim_hits = pp + pc + pi + pe + pn
                    if prim_hits < 2:
                        continue
                    if vi == 0 and prim_hits < 3:
                        continue
                    score = (prim_hits, -(rp + rc + ri + re_ + rn))
                    if best_score is None or score > best_score:
                        best_score = score
                        best_tuple = (vp, vc, vi, ve, vn)
                        tie = False
                    elif score == best_score and best_tuple != (vp, vc, vi, ve, vn):
                        tie = True
        if best_tuple is not None and not tie:
            for col, val in zip(core_cols, best_tuple):
                out[col] = val
            return

    # Pass B: Check if 4 of 5 fields satisfy identities; first fill a single missing (None) field,
    # then safely repair a single corrupted non-zero field (never overwrite explicit 0 or break ties arbitrarily).
    def _solve_single_field(only_missing: bool) -> Optional[Tuple[int, int, int, int, int]]:
        best_sc: Optional[Tuple[int, int, int]] = None
        best_res: Optional[Tuple[int, int, int, int, int]] = None
        tie = False

        def _consider(
            target_col: str,
            solved_val: int,
            ph: int,
            rank_sum: int,
            cand_tuple: Tuple[int, int, int, int, int],
        ) -> None:
            nonlocal best_sc, best_res, tie
            cur_v = out.get(target_col)
            if only_missing:
                if cur_v is not None or ph < 2:
                    return
                suffix_match = 0
            else:
                if cur_v is None or int(cur_v) == 0:
                    return
                cur_s = str(int(cur_v))
                sol_s = str(int(solved_val))
                min_len = min(len(cur_s), len(sol_s))
                suffix_match = (
                    1
                    if (
                        int(cur_v) > 0
                        and solved_val > 0
                        and min_len >= 3
                        and (
                            sol_s.endswith(cur_s)
                            or cur_s.endswith(sol_s)
                            or sol_s.startswith(cur_s)
                            or cur_s.startswith(sol_s)
                            or (len(cur_s) >= 4 and len(sol_s) >= len(cur_s) and cur_s[0] == sol_s[0] and sol_s.endswith(cur_s[-3:]))
                            or (len(sol_s) >= 4 and len(cur_s) >= len(sol_s) and sol_s[0] == cur_s[0] and cur_s.endswith(sol_s[-3:]))
                        )
                    )
                    else 0
                )
                if not (ph >= 3 or (ph >= 2 and suffix_match == 1)):
                    return
            sc = (ph, suffix_match, -rank_sum)
            if best_sc is None or sc > best_sc:
                best_sc = sc
                best_res = cand_tuple
                tie = False
            elif sc == best_sc and best_res != cand_tuple:
                tie = True

        # Case 1: total_income = p + c, matching e + n
        if opts["carry_over_prev"] and opts["income_current_year"] and opts["total_expense"] and opts["carry_over_next"]:
            e_plus_n: Dict[int, Tuple[int, int, int, int]] = {}
            for ve, pe, re_ in opts["total_expense"]:
                for vn, pn, rn in opts["carry_over_next"]:
                    s_en = ve + vn
                    sc_en = (pe + pn, -(re_ + rn))
                    if s_en not in e_plus_n or sc_en > (e_plus_n[s_en][2], -e_plus_n[s_en][3]):
                        e_plus_n[s_en] = (ve, vn, pe + pn, re_ + rn)
            for vp, pp, rp in opts["carry_over_prev"]:
                for vc, pc, rc in opts["income_current_year"]:
                    vi = vp + vc
                    if vi > 0 and vi in e_plus_n:
                        ve, vn, pen, ren = e_plus_n[vi]
                        _consider("total_income", vi, pp + pc + pen, rp + rc + ren, (vp, vc, vi, ve, vn))
        # Case 2: carry_over_prev = i - c, with i - e == n
        if opts["total_income"] and opts["total_expense"] and opts["carry_over_next"] and opts["income_current_year"]:
            for vi, pi, ri in opts["total_income"]:
                if vi <= 0:
                    continue
                for ve, pe, re_ in opts["total_expense"]:
                    vn = vi - ve
                    for vn2, pn, rn in opts["carry_over_next"]:
                        if vn != vn2:
                            continue
                        for vc, pc, rc in opts["income_current_year"]:
                            if 0 <= vc <= vi:
                                vp = vi - vc
                                _consider("carry_over_prev", vp, pi + pe + pn + pc, ri + re_ + rn + rc, (vp, vc, vi, ve, vn))
        # Case 3: income_current_year = i - p, with i - e == n
        if opts["total_income"] and opts["total_expense"] and opts["carry_over_next"] and opts["carry_over_prev"]:
            for vi, pi, ri in opts["total_income"]:
                if vi <= 0:
                    continue
                for ve, pe, re_ in opts["total_expense"]:
                    vn = vi - ve
                    for vn2, pn, rn in opts["carry_over_next"]:
                        if vn != vn2:
                            continue
                        for vp, pp, rp in opts["carry_over_prev"]:
                            if 0 <= vp <= vi:
                                vc = vi - vp
                                _consider("income_current_year", vc, pi + pe + pn + pp, ri + re_ + rn + rp, (vp, vc, vi, ve, vn))
        # Case 4: total_expense = i - n, with p + c == i
        if opts["carry_over_prev"] and opts["income_current_year"] and opts["total_income"] and opts["carry_over_next"]:
            i_set = {vi: (pi, ri) for vi, pi, ri in opts["total_income"] if vi > 0}
            for vp, pp, rp in opts["carry_over_prev"]:
                for vc, pc, rc in opts["income_current_year"]:
                    vi = vp + vc
                    if vi not in i_set:
                        continue
                    pi, ri = i_set[vi]
                    for vn, pn, rn in opts["carry_over_next"]:
                        if 0 <= vn <= vi:
                            ve = vi - vn
                            _consider("total_expense", ve, pp + pc + pi + pn, rp + rc + ri + rn, (vp, vc, vi, ve, vn))
        # Case 5: carry_over_next = i - e, with p + c == i
        if opts["carry_over_prev"] and opts["income_current_year"] and opts["total_income"] and opts["total_expense"]:
            i_set = {vi: (pi, ri) for vi, pi, ri in opts["total_income"] if vi > 0}
            for vp, pp, rp in opts["carry_over_prev"]:
                for vc, pc, rc in opts["income_current_year"]:
                    vi = vp + vc
                    if vi not in i_set:
                        continue
                    pi, ri = i_set[vi]
                    for ve, pe, re_ in opts["total_expense"]:
                        if 0 <= ve <= vi:
                            vn = vi - ve
                            _consider("carry_over_next", vn, pp + pc + pi + pe, rp + rc + ri + re_, (vp, vc, vi, ve, vn))
        return best_res if (best_res is not None and not tie) else None

    solved = _solve_single_field(only_missing=True)
    if solved is None:
        solved = _solve_single_field(only_missing=False)
    if solved is not None:
        for col, val in zip(core_cols, solved):
            out[col] = val
        return

    # Pass C: Strong dual-equation recovery for income_current_year when carry-over subtraction
    # (total_income - total_expense == carry_over_next) holds exactly and 0 <= carry_over_prev <= total_income,
    # ONLY when income_current_year is missing, zero, corroborated by breakdown sum, or heavily truncated (>= 50% diff).
    if (
        p0 is not None
        and i0 is not None
        and e0 is not None
        and n0 is not None
        and int(i0) > 0
        and int(e0) >= 0
        and int(n0) >= 0
        and (int(i0) - int(e0) == int(n0))
        and 0 <= int(p0) <= int(i0)
        and (c0 is None or int(p0) + int(c0) != int(i0))
    ):
        solved_c = int(i0) - int(p0)
        if (
            c0 is None
            or int(c0) == 0
            or solved_c in (cands_by_col.get("income_current_year") or [])
            or abs(solved_c - int(c0)) >= max(solved_c // 2, 100_000)
        ):
            out["income_current_year"] = solved_c


_SON13_KEY_MAP: Tuple[Tuple[str, str], ...] = (
    ("経常経費", "ordinary_expense_total"),
    ("人件費", "exp_personnel"),
    ("光熱水費", "exp_utility"),
    ("水費", "exp_utility"),
    ("備品・消耗品費", "exp_supplies"),
    ("備品消耗品費", "exp_supplies"),
    ("備晶消耗品費", "exp_supplies"),
    ("備品。消耗品費", "exp_supplies"),
    ("(3)品費", "exp_supplies"),
    ("政治活動費", "political_expense_total"),
    ("事務所費", "exp_office"),
    ("組織活動費", "exp_org_activity"),
    ("組繊活動費", "exp_org_activity"),
    ("選挙関係費", "exp_election"),
    ("挙関係費", "exp_election"),
    ("機関紙誌の発行その他の事業費", "exp_business_total"),
    ("機関紙誌の発行事業費", "exp_business_media"),
    ("宣伝事業費", "exp_business_pr"),
    ("政治資金パーティー開催事業費", "exp_business_party"),
    ("その他の事業費", "exp_business_other"),
    ("調査研究費", "exp_research"),
    ("寄附・交付金", "exp_grants"),
    ("寄附交付金", "exp_grants"),
    ("(5)金", "exp_grants"),
    ("その他の経費", "exp_other"),
    ("合計", "expense_grand_total"),
    ("合言", "expense_grand_total"),
    ("支出総額", "expense_grand_total"),
)


def parse_son13_expense_summary_structured(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
) -> Dict[str, Any]:
    """Parse その13 into a single form_13_expense_summary dict preserving 0 vs NULL."""
    rows, _tot = parse_son13_expense_summary(recognized_grid)
    out: Dict[str, Any] = {col: None for _kw, col in _SON13_KEY_MAP}
    out["remarks_json"] = "{}"
    out["confidence"] = None
    out["raw_text"] = None

    confs: List[float] = []
    raw_lines: List[str] = []
    cands13: Dict[str, List[int]] = {}

    def _add13(col_name: str, vals: Sequence[int]) -> None:
        b = cands13.setdefault(col_name, [])
        for v in vals:
            if v is not None and int(v) not in b:
                b.append(int(v))

    def _norm_dot_thousands(cell: str) -> str:
        s_c = unicodedata.normalize("NFKC", cell or "").strip()
        if not s_c:
            return s_c
        return re.sub(
            r"(?<!\d)(\d{1,3}(?:[,\.]\s*\d{3})+)(?!\d)",
            lambda m: re.sub(r"\s+", "", m.group(1)).replace(".", ","),
            s_c,
        )

    def _split_son13_label_and_value_cells(raw_line: str) -> Tuple[str, List[str]]:
        pre_ln = _CIRCLED_NUM_RE.sub(" ", raw_line or "")
        norm_ln = unicodedata.normalize("NFKC", pre_ln).strip()
        if not norm_ln:
            return ("", [])
        parts = [p.strip() for p in re.split(r"[|｜]", norm_ln) if p.strip()]
        lbl_parts: List[str] = []
        val_parts: List[str] = []
        in_vals = False
        for idx_p, pt in enumerate(parts):
            if not in_vals:
                pt_norm = _norm_dot_thousands(pt)
                pt_comp = re.sub(r"\s+", "", pt_norm)
                has_kanji_or_kana = bool(re.search(r"[\u3040-\u9fff]", pt_comp))
                is_amt_cell = (
                    idx_p >= 1
                    and not has_kanji_or_kana
                    and (
                        bool(re.search(r"\d{1,3}(?:,\d{3})+", pt_comp))
                        or bool(re.fullmatch(r"\d{2,}", pt_comp))
                        or bool(re.fullmatch(r"[0〇○゜\u309a°]", pt_comp))
                        or bool(re.fullmatch(r"\d+", pt_comp) and idx_p >= 2)
                    )
                )
                if is_amt_cell:
                    in_vals = True
                    val_parts.append(pt_norm)
                else:
                    lbl_parts.append(pt_comp)
            else:
                val_parts.append(_norm_dot_thousands(pt))
        return ("".join(lbl_parts), val_parts)

    def _extract_after_kei_cells(raw_line: str) -> List[str]:
        pre_ln = _CIRCLED_NUM_RE.sub(" ", raw_line or "")
        norm_ln = unicodedata.normalize("NFKC", pre_ln).strip()
        parts = [p.strip() for p in re.split(r"[|｜]", norm_ln) if p.strip()]
        for idx_p, pt in enumerate(parts):
            pt_comp = re.sub(r"\s+", "", pt)
            if "計" in pt_comp or "言" in pt_comp:
                return [_norm_dot_thousands(x) for x in parts[idx_p + 1 :]]
        return [_norm_dot_thousands(x) for x in parts[1:]]

    def _is_son13_grandtotal_row(lbl_joined: str, raw_line: str = "") -> bool:
        lc = re.sub(r"[\s|｜]+", "", unicodedata.normalize("NFKC", lbl_joined or ""))
        if not lc:
            return False
        if any(k in lc for k in ("この頁", "頁の小", "小計")):
            return False
        if "合計" in lc or "合言" in lc or "支出総額" in lc:
            return True
        if re.fullmatch(r"[ハ△合口ロ人]{1,3}計", lc):
            return True
        if raw_line:
            rn = unicodedata.normalize("NFKC", raw_line.strip())
            if re.match(r"^[ハ△合口ロ人\s]{1,5}[|｜]\s*計(?:\s*[|｜]|$)", rn):
                return True
        return False

    util_idx: Optional[int] = None
    row_lbl_joined: List[str] = []
    for idx_r, rec in enumerate(rows):
        if rec.get("confidence") is not None:
            confs.append(float(rec["confidence"]))
        if rec.get("raw_text"):
            raw_lines.append(str(rec["raw_text"]))
        lbl_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec.get("item_name") or ""))
        cand_src13 = rec.get("cleaned_raw_text") or rec.get("raw_text")
        lbl_joined, val_cells_13 = _split_son13_label_and_value_cells(str(cand_src13 or ""))
        row_lbl_joined.append(lbl_joined)
        cands = list(rec.get("amount_candidates") or [])
        if cand_src13:
            for cv in extract_row_amount_candidates([_norm_dot_thousands(x) for x in str(cand_src13).split(" | ")[1:]], allow_zero=True):
                if cv not in cands:
                    cands.append(cv)
            if val_cells_13:
                for cv in extract_row_amount_candidates(val_cells_13, allow_zero=True):
                    if cv not in cands:
                        cands.insert(0, cv) if cv not in (rec.get("amount_candidates") or []) else None
        amt = int(cands[0]) if cands else None
        if amt is None and re.search(r"[|｜]\s*[〇○゜\u309a°]\s*$", unicodedata.normalize("NFKC", rec.get("raw_text") or "")):
            amt = 0
            cands.insert(0, 0)
        lbl_candidates = (lbl_comp, lbl_joined) if (lbl_joined and lbl_joined != lbl_comp) else (lbl_comp,)
        matched_row = False
        for lbl_try in lbl_candidates:
            if matched_row:
                break
            for pat, col in _SON13_KEY_MAP:
                if pat not in lbl_try:
                    continue
                # Do not let section header rows shared with sub-item labels lock 経常経費/政治活動費 totals
                if pat == "経常経費":
                    if any(k in lbl_try for k in ("人件費", "光熱水費", "水費", "備品", "備晶", "事務所費", "事務費")):
                        continue
                    if any(k in lbl_try for k in ("(1)", "(I)", "1)")):
                        col = "exp_personnel"
                if pat == "政治活動費":
                    if any(k in lbl_try for k in ("組織活動費", "組繊活動費", "選挙関係費", "機関紙誌", "宣伝", "パーティー", "調査研究費", "寄附", "その他の経費")):
                        continue
                    if any(k in lbl_try for k in ("(1)", "(I)", "1)")):
                        col = "exp_org_activity"
                if col == "exp_utility":
                    util_idx = idx_r
                _add13(col, cands)
                if out[col] is None and amt is not None:
                    out[col] = amt
                matched_row = True
                break
        if not matched_row and _is_son13_grandtotal_row(lbl_joined, str(cand_src13 or "")):
            gt_cells = _extract_after_kei_cells(str(cand_src13 or ""))
            gt_cands = extract_row_amount_candidates(gt_cells, allow_zero=True) if gt_cells else cands
            if gt_cands:
                _add13("expense_grand_total", gt_cands)
                if out["expense_grand_total"] is None:
                    out["expense_grand_total"] = int(gt_cands[0])

    # Positional fallback for (1) 人件費 right before (2) 光熱水費
    if util_idx is not None and util_idx - 1 >= 0:
        c_pers = list(rows[util_idx - 1].get("amount_candidates") or [])
        if c_pers:
            _add13("exp_personnel", c_pers)
            if out["exp_personnel"] is None:
                out["exp_personnel"] = int(c_pers[0])

    # Positional fallback for 経常経費小計 (before political section) and 政治活動費小計 (after political section)
    pol_start_idx: Optional[int] = None
    for idx_r, rec in enumerate(rows):
        lbl_r = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rec.get("item_name") or ""))
        lbl_jr = row_lbl_joined[idx_r] if idx_r < len(row_lbl_joined) else ""
        lbl_chk = f"{lbl_r} {lbl_jr}"
        if any(k in lbl_chk for k in ("政治活動費", "組織活動費", "組繊活動費", "選挙関係費", "挙関係費", "その他の事業費", "機関紙誌の発行", "調査研究費", "寄附・交付金", "寄附交付金", "その他の経費")):
            pol_start_idx = idx_r
            break

    ord_start = util_idx + 1 if util_idx is not None else 0
    ord_end = pol_start_idx if pol_start_idx is not None and pol_start_idx >= ord_start else len(rows)

    def _is_son13_subtotal_row(lbl_comp: str, raw_line: str = "") -> bool:
        lc_norm = re.sub(r"[\s|｜]+", "", unicodedata.normalize("NFKC", lbl_comp or ""))
        if any(k in lc_norm for k in ("この頁", "頁の小", "その他の支出", "合計", "合言")):
            return False
        if re.fullmatch(r"[ハ△合口ロ人]{1,3}計", lc_norm):
            return False
        if (
            "小計" in lc_norm
            or ("小" in lc_norm and "計" in lc_norm)
            or "ノ計" in lc_norm
            or "ノ言" in lc_norm
            or "ノ」、計" in lc_norm
            or "ノJヽ計" in lc_norm
            or lc_norm == "小"
            or bool(re.match(r"^(?:小|ノ)[、」Jヽ,\.\s・]*(?:[|｜])?(?:計|言|1|\(1\)|[（(]1[)）])", lc_norm))
            or bool(re.match(r"^[/′'ノ小ア][よJlｌヽ、」,\.\s・]{0,4}計$", lc_norm))
        ):
            return True
        if raw_line:
            rn = unicodedata.normalize("NFKC", raw_line.strip())
            if re.match(r"^(?:ノ|小)[、」Jヽ,\.\s・]*(?:[|｜]\s*)?(?:計|言|1)\b", rn):
                return True
            if re.match(r"^[/′'ノ小アよJlｌヽ、」,\.\s・]{1,6}[|｜]\s*計(?:\s*[|｜]|$)", rn):
                return True
        return False

    for j in range(ord_start, ord_end):
        lbl_j = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rows[j].get("item_name") or ""))
        lbl_jj = row_lbl_joined[j] if j < len(row_lbl_joined) else ""
        src_j = rows[j].get("cleaned_raw_text") or rows[j].get("raw_text") or ""
        if _is_son13_subtotal_row(lbl_jj or lbl_j, str(src_j)) or _is_son13_subtotal_row(lbl_j, str(src_j)):
            cj = list(rows[j].get("amount_candidates") or [])
            if src_j:
                after_kei_j = _extract_after_kei_cells(str(src_j))
                if after_kei_j:
                    for cv in extract_row_amount_candidates(after_kei_j, allow_zero=True):
                        if cv not in cj:
                            cj.insert(0, cv) if not rows[j].get("amount_candidates") else cj.append(cv)
                parts_j = [_norm_dot_thousands(p) for p in str(src_j).split(" | ")]
                for pslice in (parts_j[1:], parts_j[2:]):
                    if pslice:
                        for cv in extract_row_amount_candidates(pslice, allow_zero=True):
                            if cv not in cj:
                                cj.append(cv)
            if cj:
                _add13("ordinary_expense_total", cj)
                has_item_kw_j = any(k in (lbl_j + lbl_jj) for k in ("事務所費", "所費", "人件費", "光熱", "水費", "備品", "備晶"))
                multi_sub_j = _split_multi_number_cell_candidates(" ".join(str(src_j or "").split(" | ")[1:])) if has_item_kw_j else []
                if len(multi_sub_j) >= 2:
                    pick_j = multi_sub_j[-1]
                elif has_item_kw_j and len(cj) >= 2 and cj[0] < cj[1] <= 999_999_999_999:
                    pick_j = cj[1]
                else:
                    pick_j = cj[0]
                out["ordinary_expense_total"] = int(pick_j)
            if j + 1 < len(rows) and out["exp_org_activity"] is None and rows[j + 1].get("amount_candidates"):
                out["exp_org_activity"] = int(rows[j + 1]["amount_candidates"][0])
            break

    pol_search_start = pol_start_idx if pol_start_idx is not None else ord_start
    for j in range(len(rows) - 1, pol_search_start - 1, -1):
        lbl_j = re.sub(r"\s+", "", unicodedata.normalize("NFKC", rows[j].get("item_name") or ""))
        lbl_jj = row_lbl_joined[j] if j < len(row_lbl_joined) else ""
        src_j = rows[j].get("cleaned_raw_text") or rows[j].get("raw_text") or ""
        if _is_son13_subtotal_row(lbl_jj or lbl_j, str(src_j)) or _is_son13_subtotal_row(lbl_j, str(src_j)):
            cj = list(rows[j].get("amount_candidates") or [])
            if src_j:
                after_kei_j = _extract_after_kei_cells(str(src_j))
                if after_kei_j:
                    for cv in extract_row_amount_candidates(after_kei_j, allow_zero=True):
                        if cv not in cj:
                            cj.insert(0, cv) if not rows[j].get("amount_candidates") else cj.append(cv)
                parts_j = [_norm_dot_thousands(p) for p in str(src_j).split(" | ")]
                for pslice in (parts_j[1:], parts_j[2:]):
                    if pslice:
                        for cv in extract_row_amount_candidates(pslice, allow_zero=True):
                            if cv not in cj:
                                cj.append(cv)
            if cj:
                _add13("political_expense_total", cj)
                has_item_kw_j = any(k in (lbl_j + lbl_jj) for k in ("その他の経費", "調査研究費", "寄附", "選挙", "組織", "組繊", "事業費"))
                multi_sub_j = _split_multi_number_cell_candidates(" ".join(str(src_j or "").split(" | ")[1:])) if has_item_kw_j else []
                if len(multi_sub_j) >= 2:
                    pick_j = multi_sub_j[-1]
                elif has_item_kw_j and len(cj) >= 2 and cj[0] < cj[1] <= 999_999_999_999:
                    pick_j = cj[1]
                else:
                    pick_j = cj[0]
                out["political_expense_total"] = int(pick_j)
            break

    multi_zero_flags: List[str] = []
    prev_fb13: List[int] = []
    fb13_sec: Optional[str] = None
    for ln in (fallback_text or "").splitlines():
        pre_ln_fb = _CIRCLED_NUM_RE.sub(" ", ln)
        norm = re.sub(r"(\d)\)\s*(\d{3})", r"\1,\2", unicodedata.normalize("NFKC", pre_ln_fb).strip())
        if not norm:
            continue
        comp = re.sub(r"\s+", "", norm)
        lbl_no_pipe, fb_val_cells = _split_son13_label_and_value_cells(norm)
        chk_lbl = lbl_no_pipe or comp
        if "経常経費" in chk_lbl or any(k in chk_lbl for k in ("人件費", "光熱水費", "備品", "備晶", "事務所費")):
            fb13_sec = "ordinary"
        elif "政治活動費" in chk_lbl or any(k in chk_lbl for k in ("組織活動費", "組繊活動費", "選挙関係費", "調査研究費", "その他の経費")):
            fb13_sec = "political"
        if not re.search(r"[\u3040-\u9fff]", norm):
            pc = extract_amount_candidates(_norm_dot_thousands(norm), require_currency_or_hundreds=True)
            if pc:
                prev_fb13 = pc
                continue
        matched13 = False
        if _is_son13_grandtotal_row(lbl_no_pipe, norm):
            matched13 = True
            gt_cells_fb = _extract_after_kei_cells(norm)
            gt_cands_fb = extract_row_amount_candidates(gt_cells_fb, allow_zero=True) if gt_cells_fb else []
            if prev_fb13:
                _add13("expense_grand_total", [int(c) for c in prev_fb13])
                if out["expense_grand_total"] is None:
                    out["expense_grand_total"] = int(prev_fb13[-1])
            elif gt_cands_fb:
                _add13("expense_grand_total", [int(c) for c in gt_cands_fb])
                if out["expense_grand_total"] is None:
                    out["expense_grand_total"] = int(gt_cands_fb[0])
        elif _is_son13_subtotal_row(lbl_no_pipe or comp, norm) and fb13_sec in ("ordinary", "political"):
            sub_col13 = "ordinary_expense_total" if fb13_sec == "ordinary" else "political_expense_total"
            matched13 = True
            after_kei_fb = _extract_after_kei_cells(norm)
            sub_cands = extract_row_amount_candidates(after_kei_fb, allow_zero=True) if after_kei_fb else []
            if not sub_cands:
                tail_sub = re.split(r"[|｜]", norm, maxsplit=1)[1] if "|" in norm or "｜" in norm else ""
                sub_cands = extract_amount_candidates(_norm_dot_thousands(tail_sub), require_currency_or_hundreds=True) if tail_sub else []
            if prev_fb13:
                _add13(sub_col13, [int(c) for c in prev_fb13])
                if out[sub_col13] is None or out[sub_col13] == 0:
                    out[sub_col13] = int(prev_fb13[-1])
            elif sub_cands:
                _add13(sub_col13, [int(c) for c in sub_cands])
                if out[sub_col13] is None or out[sub_col13] == 0:
                    out[sub_col13] = int(sub_cands[0])
            elif re.search(r"0|[〇○゜\u309a°]", comp):
                _add13(sub_col13, [0])
                if out[sub_col13] is None:
                    out[sub_col13] = 0
        for pat, col in _SON13_KEY_MAP:
            if matched13:
                break
            if pat not in chk_lbl:
                continue
            if pat == "経常経費":
                if any(k in chk_lbl for k in ("人件費", "光熱水費", "水費", "備品", "備晶", "事務所費", "事務費")):
                    continue
                if any(k in chk_lbl for k in ("(1)", "(I)", "1)")):
                    col = "exp_personnel"
            if pat == "政治活動費":
                if any(k in chk_lbl for k in ("組織活動費", "組繊活動費", "選挙関係費", "機関紙誌", "宣伝", "パーティー", "調査研究費", "寄附", "その他の経費")):
                    continue
                if any(k in chk_lbl for k in ("(1)", "(I)", "1)")):
                    col = "exp_org_activity"
            matched13 = True
            val_cands_fb = extract_row_amount_candidates(fb_val_cells, allow_zero=True) if fb_val_cells else []
            m_kw = re.search(re.escape(pat), comp)
            tail = comp[m_kw.end() :] if m_kw else ""
            if val_cands_fb:
                _add13(col, [int(c) for c in val_cands_fb])
                if out[col] is None:
                    out[col] = int(val_cands_fb[0])
            elif tail and re.match(r"^(?:[|｜:：]*0(?:円|$)(?!0)|[〇○゜\u309a°])", tail) and not prev_fb13:
                _add13(col, [0])
                if out[col] is None:
                    out[col] = 0
            elif tail and re.match(r"^[|｜:：]*0{2,}(?:[円|｜]|$)", tail):
                flag = f"SUSPICIOUS_MULTI_ZERO_AMOUNT:{col}"
                if flag not in multi_zero_flags:
                    multi_zero_flags.append(flag)
            elif tail and re.search(r"\d", tail):
                cands = extract_amount_candidates(_norm_dot_thousands(tail), require_currency_or_hundreds=True)
                if not cands:
                    m_dot = re.search(r"(\d{1,3}(?:\.\s*\d{3})+)", tail)
                    if m_dot:
                        cands = [int(re.sub(r"[\.\s]", "", m_dot.group(1)))]
                if cands:
                    _add13(col, [int(c) for c in cands])
                    if out[col] is None:
                        out[col] = int(cands[-1])
            elif prev_fb13:
                _add13(col, [int(c) for c in prev_fb13])
                if out[col] is None or (col == "expense_grand_total" and int(out[col]) not in prev_fb13):
                    out[col] = int(prev_fb13[-1])
            break
        if matched13 or prev_fb13:
            prev_fb13 = []

    # Deterministic L0.5 recovery for form_13 (5)寄附・交付金 from pipe-delimited raw_text
    raw_txt_13 = "\n".join(raw_lines) if raw_lines else (fallback_text.strip() or "")
    if out.get("exp_grants") is None and (out.get("political_expense_total") or 0) > 0 and raw_txt_13:
        rec_g13 = extract_form13_exp_grants_from_raw_text(raw_txt_13, out.get("political_expense_total"))
        if rec_g13 is not None:
            out["exp_grants"] = rec_g13
            _add13("exp_grants", [rec_g13])

    # Internal equation reconciliation: ordinary_expense_total + political_expense_total == expense_grand_total
    reconcile_son13_with_summary2(out, None, cands13)

    out["confidence"] = float(min(confs)) if confs else None
    out["raw_text"] = "\n".join(raw_lines) if raw_lines else (fallback_text.strip() or None)
    if cands13:
        out["_cands"] = cands13
    if multi_zero_flags:
        out["_multi_zero_flags"] = multi_zero_flags
    return out


def reconcile_son13_with_summary2(
    out: Dict[str, Any],
    s2_total_expense: Optional[int],
    cands13: Optional[Dict[str, List[int]]] = None,
) -> None:
    """Reconcile その13 subtotals and grand total against internal sums and その2 total_expense."""
    prim_map = out.setdefault(
        "_prim",
        {
            "ordinary_expense_total": out.get("ordinary_expense_total"),
            "political_expense_total": out.get("political_expense_total"),
            "expense_grand_total": out.get("expense_grand_total"),
        },
    )
    for k_p, v_p in prim_map.items():
        out[k_p] = v_p

    cands = cands13 if cands13 is not None else (out.get("_cands") or {})

    ord_parts = [out.get(c) for c in ("exp_personnel", "exp_utility", "exp_supplies", "exp_office")]
    calc_ord = sum(int(v or 0) for v in ord_parts) if any(v is not None for v in ord_parts) else None
    pol_parts = [
        out.get(c)
        for c in ("exp_org_activity", "exp_election", "exp_business_total", "exp_research", "exp_grants", "exp_other")
    ]
    calc_pol = sum(int(v or 0) for v in pol_parts) if any(v is not None for v in pol_parts) else None

    def _opts(col: str, extra: Optional[int] = None) -> List[int]:
        res: List[int] = []
        if out.get(col) is not None:
            res.append(int(out[col]))
        for v in cands.get(col) or []:
            if int(v) not in res and len(res) < 6:
                res.append(int(v))
        if extra is not None and extra > 0 and extra not in res and len(res) < 6:
            res.append(int(extra))
        return res

    o_opts = _opts("ordinary_expense_total", calc_ord)
    p_opts = _opts("political_expense_total", calc_pol)
    g_opts = _opts("expense_grand_total")

    o_cur = prim_map["ordinary_expense_total"]
    p_cur = prim_map["political_expense_total"]
    g_cur = prim_map["expense_grand_total"]

    if s2_total_expense is not None:
        exp_target = int(s2_total_expense)
        # Drop 122: noise-zeroing when grand == s2_total_expense, one part == s2_total_expense,
        # and the other part is tiny (<1000) border noise with all its sub-items empty/zero.
        if (
            exp_target > 0
            and g_cur is not None
            and int(g_cur) == exp_target
        ):
            ord_sub_empty = all(out.get(c) in (None, 0) for c in ("exp_personnel", "exp_utility", "exp_supplies", "exp_office"))
            pol_sub_empty = all(
                out.get(c) in (None, 0)
                for c in ("exp_org_activity", "exp_election", "exp_business_total", "exp_research", "exp_grants", "exp_other")
            )
            if p_cur is not None and int(p_cur) == exp_target and o_cur is not None and 0 < int(o_cur) < 1000 and ord_sub_empty:
                out["ordinary_expense_total"] = 0
                out["political_expense_total"] = exp_target
                out["expense_grand_total"] = exp_target
                return
            if o_cur is not None and int(o_cur) == exp_target and p_cur is not None and 0 < int(p_cur) < 1000 and pol_sub_empty:
                out["ordinary_expense_total"] = exp_target
                out["political_expense_total"] = 0
                out["expense_grand_total"] = exp_target
                return
        # Drop 122: unique single-part candidate match from cands13 when ord+pol != exp_target
        if exp_target > 0 and (int(o_cur or 0) + int(p_cur or 0) != exp_target) and cands:
            ord_hits: List[int] = []
            pol_hits: List[int] = []
            if p_cur is not None:
                o_tgt = exp_target - int(p_cur)
                if o_tgt >= 0 and (int(p_cur) > 0 or o_tgt == exp_target) and o_tgt in (cands.get("ordinary_expense_total") or []):
                    ord_hits.append(o_tgt)
            if o_cur is not None:
                p_tgt = exp_target - int(o_cur)
                if p_tgt >= 0 and (int(o_cur) > 0 or p_tgt == exp_target) and p_tgt in (cands.get("political_expense_total") or []):
                    pol_hits.append(p_tgt)
            if len(ord_hits) == 1 and not pol_hits:
                out["ordinary_expense_total"] = ord_hits[0]
                out["political_expense_total"] = int(p_cur)
                out["expense_grand_total"] = exp_target
                return
            if len(pol_hits) == 1 and not ord_hits:
                out["ordinary_expense_total"] = int(o_cur)
                out["political_expense_total"] = pol_hits[0]
                out["expense_grand_total"] = exp_target
                return
        if o_cur is not None and p_cur is not None:
            f13_sum = int(o_cur) + int(p_cur)
            if 0 < f13_sum < 1_000_000_000 and exp_target >= 1_000_000_000 and str(exp_target).endswith(str(f13_sum)):
                out["expense_grand_total"] = f13_sum
                return
        if exp_target == 0 and g_cur is None and (o_cur in (None, 0)) and (p_cur in (None, 0)):
            out["expense_grand_total"] = 0
            return
        # Guard against synthesizing phantom >=500M その13 totals from an unanchored corrupted その2 total_expense
        f13_known_vals = [
            int(v)
            for v in (o_cur, p_cur, g_cur, calc_ord, calc_pol)
            if v is not None and 0 < int(v) < 500_000_000
        ]
        max_f13_known = max(f13_known_vals) if f13_known_vals else 0
        s2_anchored_on_f13 = (
            (exp_target in g_opts)
            or ((o_cur is not None or p_cur is not None) and int(o_cur or 0) + int(p_cur or 0) == exp_target)
            or any(ov + pv == exp_target for ov in o_opts for pv in p_opts)
        )
        if (
            exp_target >= 500_000_000
            and not s2_anchored_on_f13
            and (max_f13_known == 0 or exp_target >= 10 * max_f13_known)
        ):
            return
        anchored = (
            (exp_target in g_opts)
            or ((o_cur is not None or p_cur is not None) and int(o_cur or 0) + int(p_cur or 0) == exp_target)
            or (exp_target in o_opts and p_cur in (None, 0))
            or (exp_target in p_opts and o_cur in (None, 0))
            or any(ov + pv == exp_target for ov in o_opts for pv in p_opts)
        )
        def _is_digits_clipped_or_suffix(corrupt_v: Optional[int], target_v: int) -> bool:
            if corrupt_v is None or int(corrupt_v) == 0:
                return False
            cs = str(int(corrupt_v))
            ts = str(int(target_v))
            return (
                (len(cs) >= 2 and (ts.startswith(cs) or ts.endswith(cs)))
                or (len(cs) >= 3 and len(ts) >= len(cs) and cs[0] == ts[0] and ts.endswith(cs[-2:]))
            )

        if anchored:
            out["expense_grand_total"] = exp_target
            o_search = o_opts if o_opts else ([0] if o_cur is None else [])
            p_search = p_opts if p_opts else ([0] if p_cur is None else [])
            best_pair_sc: Optional[Tuple[int, int]] = None
            best_pair: Optional[Tuple[int, int]] = None
            pair_tie = False
            for idx_o, ov in enumerate(o_search):
                for idx_p, pv in enumerate(p_search):
                    if ov + pv == exp_target:
                        sc = (
                            int(idx_o == 0 and o_cur is not None) + int(idx_p == 0 and p_cur is not None),
                            -(idx_o + idx_p),
                        )
                        if best_pair_sc is None or sc > best_pair_sc:
                            best_pair_sc = sc
                            best_pair = (ov, pv)
                            pair_tie = False
                        elif sc == best_pair_sc and best_pair != (ov, pv):
                            pair_tie = True
            if best_pair is not None and not pair_tie:
                if o_opts or o_cur is not None or best_pair[0] > 0:
                    out["ordinary_expense_total"] = best_pair[0]
                if p_opts or p_cur is not None or best_pair[1] > 0:
                    out["political_expense_total"] = best_pair[1]
                return
            elif o_cur is not None and p_cur is None and 0 <= int(o_cur) <= exp_target:
                out["political_expense_total"] = exp_target - int(o_cur)
                return
            elif p_cur is not None and o_cur is None and 0 <= int(p_cur) <= exp_target:
                out["ordinary_expense_total"] = exp_target - int(p_cur)
                return
            # Inside anchored: allow repairing missing/clipped/impossible political_expense_total without disturbing ordinary_expense_total
            if (
                o_cur is not None
                and 0 <= int(o_cur) <= exp_target
                and (
                    p_cur is None
                    or (
                        int(o_cur) + int(p_cur) != exp_target
                        and (
                            _is_digits_clipped_or_suffix(p_cur, exp_target - int(o_cur))
                            or (calc_pol is not None and calc_pol == exp_target - int(o_cur))
                            or (calc_ord is not None and calc_ord == int(o_cur) and calc_pol is not None and int(p_cur) < calc_pol <= exp_target - int(o_cur))
                            or (
                                int(p_cur) > exp_target
                                and (
                                    str(exp_target - int(o_cur)) in str(int(p_cur))
                                    or int(p_cur) >= 10 * max(exp_target, 1)
                                    or (calc_ord is not None and calc_ord == int(o_cur))
                                )
                            )
                        )
                    )
                )
            ):
                out["ordinary_expense_total"] = int(o_cur)
                out["political_expense_total"] = exp_target - int(o_cur)
                return
            if (
                p_cur is not None
                and 0 <= int(p_cur) <= exp_target
                and o_cur is not None
                and (
                    (calc_pol is not None and calc_pol == int(p_cur) and calc_ord is not None and int(o_cur) < calc_ord <= exp_target - int(p_cur))
                    or (
                        int(o_cur) > exp_target
                        and (
                            str(exp_target - int(p_cur)) in str(int(o_cur))
                            or int(o_cur) >= 10 * max(exp_target, 1)
                            or (calc_pol is not None and calc_pol == int(p_cur))
                        )
                    )
                )
            ):
                out["ordinary_expense_total"] = exp_target - int(p_cur)
                out["political_expense_total"] = int(p_cur)
                return
            return
        # Recover missing/mismatched/impossible political_expense_total when その2 total_expense & ordinary_expense_total are both valid

        if (
            o_cur is not None
            and 0 <= int(o_cur) <= exp_target
            and (
                p_cur is None
                or (int(p_cur) == 0 and int(o_cur) < exp_target and (g_cur is None or int(g_cur) != exp_target))
                or (
                    int(o_cur) + int(p_cur) != exp_target
                    and (
                        _is_digits_clipped_or_suffix(p_cur, exp_target - int(o_cur))
                        or (calc_pol is not None and calc_pol == exp_target - int(o_cur))
                        or (calc_ord is not None and calc_ord == int(o_cur) and calc_pol is not None and int(p_cur) < calc_pol <= exp_target - int(o_cur))
                        or (
                            int(p_cur) > exp_target
                            and (
                                str(exp_target - int(o_cur)) in str(int(p_cur))
                                or int(p_cur) >= 10 * max(exp_target, 1)
                                or (calc_ord is not None and calc_ord == int(o_cur))
                            )
                        )
                    )
                )
            )
        ):
            out["ordinary_expense_total"] = int(o_cur)
            out["political_expense_total"] = exp_target - int(o_cur)
            out["expense_grand_total"] = exp_target
            return
        # Mirror recovery when その2 total_expense & political_expense_total are valid but ordinary_expense_total was clipped/impossible
        if (
            p_cur is not None
            and 0 <= int(p_cur) <= exp_target
            and o_cur is not None
            and int(o_cur) + int(p_cur) != exp_target
            and (
                _is_digits_clipped_or_suffix(o_cur, exp_target - int(p_cur))
                or (calc_ord is not None and calc_ord == exp_target - int(p_cur))
                or (calc_pol is not None and calc_pol == int(p_cur) and calc_ord is not None and int(o_cur) < calc_ord <= exp_target - int(p_cur))
                or (
                    int(o_cur) > exp_target
                    and (
                        str(exp_target - int(p_cur)) in str(int(o_cur))
                        or int(o_cur) >= 10 * max(exp_target, 1)
                        or (calc_pol is not None and calc_pol == int(p_cur))
                    )
                )
            )
        ):
            out["ordinary_expense_total"] = exp_target - int(p_cur)
            out["political_expense_total"] = int(p_cur)
            out["expense_grand_total"] = exp_target
            return

    if o_cur is not None and p_cur is not None and g_cur is not None and int(o_cur) + int(p_cur) == int(g_cur):
        return

    if o_opts and p_opts and g_opts:
        g_set = {gv: idx for idx, gv in enumerate(g_opts)}
        best_sc: Optional[Tuple[int, int]] = None
        best_tri: Optional[Tuple[int, int, int]] = None
        tri_tie = False
        for idx_o, ov in enumerate(o_opts):
            for idx_p, pv in enumerate(p_opts):
                gv = ov + pv
                if gv in g_set:
                    if gv == 0 and (o_cur not in (None, 0) or p_cur not in (None, 0)):
                        continue
                    prim_hits = (
                        int(idx_o == 0 and o_cur is not None)
                        + int(idx_p == 0 and p_cur is not None)
                        + int(g_set[gv] == 0 and g_cur is not None)
                    )
                    if prim_hits < 2:
                        continue
                    sc = (prim_hits, -(idx_o + idx_p + g_set[gv]))
                    if best_sc is None or sc > best_sc:
                        best_sc = sc
                        best_tri = (ov, pv, gv)
                        tri_tie = False
                    elif sc == best_sc and best_tri != (ov, pv, gv):
                        tri_tie = True
        if best_tri is not None and not tri_tie:
            out["ordinary_expense_total"], out["political_expense_total"], out["expense_grand_total"] = best_tri
            return

    # Cross-infer single missing total when 2 of 3 primary values exist
    if g_cur is not None and g_cur > 0:
        if o_cur is not None and p_cur is None and 0 <= int(o_cur) <= int(g_cur):
            out["political_expense_total"] = int(g_cur) - int(o_cur)
        elif p_cur is not None and o_cur is None and 0 <= int(p_cur) <= int(g_cur):
            out["ordinary_expense_total"] = int(g_cur) - int(p_cur)

    # 10-subitem exact-sum reconciliation when known sub-items sum 1-yen-exact to target total_expense
    exp_exact_target = int(s2_total_expense) if (s2_total_expense is not None and int(s2_total_expense) > 0) else (
        int(g_cur) if (g_cur is not None and int(g_cur) > 0) else None
    )
    if (
        exp_exact_target is not None
        and (calc_ord is not None or calc_pol is not None)
        and (int(calc_ord or 0) + int(calc_pol or 0) == exp_exact_target)
        and (int(out.get("ordinary_expense_total") or 0) + int(out.get("political_expense_total") or 0) != exp_exact_target)
    ):
        out["ordinary_expense_total"] = int(calc_ord or 0)
        out["political_expense_total"] = int(calc_pol or 0)
        out["expense_grand_total"] = exp_exact_target
        return

    # Fix clipped/single-char OCR drop on expense_grand_total when ord + pol differs by edit distance <= 1 (e.g. 144721023 vs 14472023)
    if (
        s2_total_expense is None
        and o_cur is not None
        and p_cur is not None
        and g_cur is not None
        and int(o_cur) + int(p_cur) != int(g_cur)
    ):
        sum_op = int(o_cur) + int(p_cur)
        s_sum = str(sum_op)
        s_g = str(int(g_cur))
        is_dist1 = False
        if abs(len(s_sum) - len(s_g)) == 1 and min(len(s_sum), len(s_g)) >= 5:
            longer, shorter = (s_sum, s_g) if len(s_sum) > len(s_g) else (s_g, s_sum)
            for k in range(len(longer)):
                if longer[:k] + longer[k + 1 :] == shorter:
                    is_dist1 = True
                    break
        if is_dist1:
            out["expense_grand_total"] = sum_op
