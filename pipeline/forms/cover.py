# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.cover` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

_CHECKED_GLYPHS = ("■", "☑", "✔", "✓", "●", "◆", "◉", "⬛", "☒", "回", "図", "◇", "四")


_UNCHECKED_GLYPHS = ("□", "☐", "○", "◯")


_CHECKBOX_STRIP_CHARS = "回図◇四□■☑☒✔✓●◆◉⬛☐○◯口ロ 　:：|｜"


def _clean_cover_person_name(raw: Optional[str]) -> Optional[str]:
    """Clean a person name from form_01_cover, stripping leaked checkbox glyphs and placeholders."""
    if not raw:
        return None
    s = unicodedata.normalize("NFKC", raw).strip()
    s = re.split(r"\s+(?:2以上の|入\s*2|資金管)", s)[0]
    s = re.sub(r"[（(]\s*(?:姓|名|ふりがな|フリガナ|現職|候補者|現職・候補者の別)\s*[）)]", " ", s)
    s = re.sub(r"^\s*(?:\([1-3１-３]人目\)|[（(][^）)]{1,4}[）)])\s*", "", s)
    s = re.sub(r"^[回図◇四□■☑☒✔✓●◆◉⬛☐○◯口ロ]+\s*", "", s)
    s = re.sub(r"\s+[回図◇四□■☑☒✔✓●◆◉⬛☐○◯口ロ]+$", "", s)
    s = re.sub(r"[回図◇四□■☑☒✔✓●◆◉⬛☐○◯]+$", "", s)
    s = re.sub(r"\s+", " ", s).strip(_CHECKBOX_STRIP_CHARS + "[]【】")
    comp_n = re.sub(r"\s+", "", s)
    if not comp_n or re.fullmatch(r"[\d\.\-、。,()（）\[\]\|｜]+", comp_n):
        return None
    if re.search(r"[\dA-Za-z]", comp_n) or len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", comp_n)) < 2:
        return None
    if re.search(r"(?:をし|した|出を|者の|この)", comp_n):
        return None
    if any(lbl in comp_n for lbl in ("資金管理団体", "公職の種類", "候補者", "現職", "指定の期間", "届出", "氏名", "団体名", "以下")):
        return None
    # Strip garbled prefix '寺' standing in for '等' before a full 3+ kanji name (e.g. '寺大森江里子')
    s = re.sub(r"^寺(?=[\u4e00-\u9fff]{3,5}$)", "", s).strip()
    return s or None


def _clean_cover_value(raw: Optional[str]) -> Optional[str]:
    """Normalize cover field text and return None if empty or pure boilerplate."""
    if not raw:
        return None
    s = unicodedata.normalize("NFKC", raw).strip()
    s = re.sub(r"[（(]\s*(?:姓|名|ふりがな|フリガナ)\s*[）)]", " ", s)
    s = re.sub(r"^(?:ふりがな|団体コード)\s*[:：]?\s*", "", s)
    s = re.sub(r"\s+", " ", s).strip(" 　:：|｜[]【】")
    if re.fullmatch(r"[\(（\)）\]\[、。,.\-]+", s):
        return None
    return s or None


def _extract_value_after_label(lines: List[str], label_patterns: Tuple[str, ...], stop_patterns: Tuple[str, ...] = ()) -> Optional[str]:
    """Find label in sequential lines and return inline value or subsequent value line(s)."""
    for i, raw_line in enumerate(lines):
        norm = unicodedata.normalize("NFKC", raw_line or "").strip()
        compact = re.sub(r"\s+", "", norm)
        matched_pat = None
        for pat in label_patterns:
            if re.search(pat, compact):
                matched_pat = pat
                break
        if not matched_pat:
            continue
        # Try inline text after label (allow loose spaces inside label)
        inline = ""
        if not any(ch in matched_pat for ch in r".*+?[](){}|\^$"):
            cand_inline = re.sub(r"^.*?" + r"\s*".join(list(matched_pat)) + r"[\)）]*", "", norm).strip(" 　:：")
            if cand_inline != norm.strip(" 　:："):
                inline = cand_inline
        # Inline fallback for OCR-garbled labels
        if not inline:
            for alt_kw in (
                r"団\s*体\s*の\s*名\s*称",
                r"事\s*務\s*所\s*の\s*所\s*在\s*地",
                r"代\s*表\s*者[^\s\d()（）]{0,2}\s*の\s*氏\s*名",
                r"責\s*任\s*者\s*の\s*氏\s*名",
                r"担\s*当\s*者\s*の\s*氏\s*名",
            ):
                m_tail = re.search(alt_kw, norm)
                if m_tail:
                    cand_in = norm[m_tail.end() :].strip(" 　:：")
                    if cand_in:
                        inline = cand_in
                        break
        if not inline:
            m_tail = re.search(matched_pat, norm)
            if not m_tail and "氏名" in matched_pat:
                m_tail = re.search(r"氏\s*名[\s\}\{]*", norm)
            if m_tail:
                cand_in = norm[m_tail.end() :].strip(" 　:：")
                if cand_in:
                    inline = cand_in
        if not inline:
            for kw in ("政治団体の名称", "団体の名称", "主たる事務所の所在地", "代表者の氏名", "会計責任者の氏名", "責任者の氏名", "事務担当者の氏名", "電話番号", "電話", "指定年月日", "公職の種類", "公職の候補者の氏名", "団体コード"):
                pos = compact.find(kw)
                if pos >= 0 and len(compact) > pos + len(kw):
                    stripped = re.sub(r"^(?:.*?(?:" + kw + r"))[\s:：]*", "", norm.strip())
                    if stripped:
                        inline = stripped
                        break
        if inline and not any(re.search(sp, re.sub(r"\s+", "", inline)) for sp in stop_patterns):
            cleaned = _clean_cover_value(inline)
            if cleaned and not re.fullmatch(r"(?:[（(]?[姓氏北名楚][）)]?\s*)+", re.sub(r"\s+", "", cleaned)):
                return cleaned
        # Otherwise check next 1-3 lines until a stop label appears
        for j in range(i + 1, min(i + 4, len(lines))):
            nxt = unicodedata.normalize("NFKC", lines[j] or "").strip()
            nxt_compact = re.sub(r"\s+", "", nxt)
            if not nxt_compact:
                continue
            if any(re.search(sp, nxt_compact) for sp in stop_patterns):
                break
            if any(re.search(lp, nxt_compact) for lp in label_patterns):
                continue
            # Skip standalone name-placeholder lines like "(北) (名)", "(姓) 名)", "名)"
            if re.fullmatch(r"(?:[（(]?[姓氏北名楚][）)]?\s*)+", nxt_compact) or re.fullmatch(r"(?:[（(][^）)]{1,4}[）)]\s*)+", nxt_compact):
                continue
            cleaned = _clean_cover_value(nxt)
            if cleaned and not re.fullmatch(r"(?:[（(]?[姓氏北名楚][）)]?\s*)+", re.sub(r"\s+", "", cleaned)):
                return cleaned
    return None


def _detect_checkbox_in_texts(
    texts: List[str],
    target_regex: str,
    exclude_regex: Optional[str] = None,
    checkbox_hints: Optional[Dict[str, int]] = None,
    hint_key: Optional[str] = None,
) -> Optional[int]:
    """Return 1 (checked), 0 (unchecked), or None (undetected) using pixel hints or mark-before-label."""
    if checkbox_hints and hint_key and checkbox_hints.get(hint_key) in (0, 1):
        return int(checkbox_hints[hint_key])

    pat = re.compile(target_regex)
    ex_pat = re.compile(exclude_regex) if exclude_regex else None
    found_state: Optional[int] = None

    # Expand multi-line cells into individual lines first so neighboring lines do not bleed into prefix
    expanded_texts: List[str] = []
    for raw in texts:
        if raw and "\n" in raw:
            expanded_texts.extend(ln for ln in raw.splitlines() if ln and ln.strip())
        if raw:
            expanded_texts.append(raw)

    for raw in expanded_texts:
        norm = unicodedata.normalize("NFKC", raw or "")
        compact = re.sub(r"\s+", "", norm)
        for m in pat.finditer(compact):
            if ex_pat and ex_pat.search(compact[max(0, m.start() - 12) : m.end() + 4]):
                continue
            prefix = compact[max(0, m.start() - 24) : m.start()]
            # Truncate prefix right after any previous completed option label so prior box does not bleed
            for end_tok in ("団体", "区域等", "区域内", "政党", "支部"):
                pos_t = prefix.rfind(end_tok)
                if pos_t >= 0:
                    prefix = prefix[pos_t + len(end_tok) :]
            has_checked = any(g in prefix for g in _CHECKED_GLYPHS) or ("▽" in prefix)
            has_unchecked = any(g in prefix for g in _UNCHECKED_GLYPHS)
            if not has_unchecked and re.search(r"(?:^|[|\s\(（\d\.])(?:口|ロ)(?=[^\u3040-\u9fff]|政|そ|第|有|無|2|同)", prefix + compact[m.start() : m.start() + 1]):
                has_unchecked = True
            # OCR sometimes outputs '☑'/'■' on left as '区' on "区一の都道府県の区域内" or 'レ'
            if not has_checked and not has_unchecked and re.search(r"(?:^|[\s|｜])レ$", prefix):
                has_checked = True
            if has_checked and not has_unchecked:
                return 1
            if has_checked and has_unchecked:
                all_c_idxs = [prefix.rfind(g) for g in _CHECKED_GLYPHS + ("▽",)]
                all_u_idxs = [prefix.rfind(g) for g in _UNCHECKED_GLYPHS + ("口", "ロ")]
                last_c = max(all_c_idxs, default=-1)
                last_u = max(all_u_idxs, default=-1)
                return 1 if last_c > last_u else 0
            if has_unchecked:
                found_state = 0
    return found_state


def parse_son1_cover_structured(
    recognized_grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
    left_lines: Optional[List[str]] = None,
    checkbox_hints: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Parse その1 (cover sheet) into structured form_01_cover columns with 0/1/NULL semantics."""
    flat_grid_texts: List[str] = []
    confs: List[float] = []
    for row in recognized_grid or []:
        row_parts: List[str] = []
        for txt, conf in row:
            if txt and "\n" in str(txt):
                for raw_ln in str(txt).splitlines():
                    nln = normalize_text(raw_ln)
                    if nln:
                        flat_grid_texts.append(nln)
            nt = normalize_text(txt)
            if nt:
                flat_grid_texts.append(nt)
                row_parts.append(nt)
                confs.append(float(conf))
        if row_parts:
            flat_grid_texts.append(" ".join(row_parts))

    fb_lines = [unicodedata.normalize("NFKC", ln).strip() for ln in (fallback_text or "").splitlines() if ln and ln.strip()]
    # Prefer clean left-half OCR lines over horizontally interleaved fallback_text
    left_seq: List[str] = list(left_lines or []) if left_lines else fb_lines
    if not left_seq:
        left_seq = list(flat_grid_texts)
    seq_lines: List[str] = list(left_lines or []) + fb_lines
    if not seq_lines:
        seq_lines = list(flat_grid_texts)

    # Prefer well-segmented right-grid cells; fall back to fb_lines only if grid empty
    all_option_texts = flat_grid_texts + (fb_lines if not flat_grid_texts else [])

    stop_labels = (
        "政治団体の名称", r"政.{0,2}団体の名称", "主たる事務所", "たる事務所", "代表者の氏名", r"代表者.{0,2}の氏名", "会計責任者の氏名", r"会.?責任者の氏名",
        "事務担当者の氏名", r"事務担\s*当", "務担当者の氏名", "電話番号", "電話", "政治団体の区分", "活動区域", "資金管理団体", "国会議員関係",
        "令和", "総務大臣", "選挙管理委員会",
    )

    org_name_raw = _extract_value_after_label(
        left_seq,
        (
            "政治団体の名称",
            r"政.{0,2}団体の名称",
            "団体の名称",
            r"^1?\s*政治(?:団体)?(?:の)?(?:名[称、,]|主\s*称|科|種)",
            r"政治の名称",
        ),
        stop_labels,
    )
    if org_name_raw:
        org_name_raw = re.sub(r"^(?:1\s*)?政.{0,8}?(?:名\s*[称、,]?|主\s*称|科|種)\s*", "", org_name_raw).strip(" 　:：") or None
    org_name_kana = _extract_value_after_label(left_seq, ("ふりがな", "フリガナ"), ("政治団体の名称", r"政.{0,2}団体の名称", "主たる事務所", "たる事務所"))
    if not org_name_kana and left_seq:
        for ln in left_seq:
            c_ln = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", ln))
            if re.fullmatch(r"[ぁ-んー]{4,}", c_ln):
                org_name_kana = _clean_cover_value(ln)
                break
    # Positional anchor fallback right after ふりがな and before 主たる事務所
    if not org_name_raw and left_seq:
        furi_idx = None
        for idx_l, ln in enumerate(left_seq):
            if "ふりがな" in re.sub(r"\s+", "", unicodedata.normalize("NFKC", ln)):
                furi_idx = idx_l
                break
        if furi_idx is not None:
            for ln in left_seq[furi_idx + 1 : furi_idx + 3]:
                cand_org = unicodedata.normalize("NFKC", ln).strip()
                comp_org = re.sub(r"\s+", "", cand_org)
                if any(st in comp_org for st in ("主たる事務所", "たる事務所", "代表者", "所在地")):
                    break
                cand_org = re.sub(r"^(?:1\s*)?(?:政\s*治\s*(?:団\s*体\s*)?(?:の\s*)?(?:名\s*[称、,]?|主\s*称|科|種)|団\s*体\s*の\s*名\s*[称、,]?)\s*", "", cand_org).strip(" 　:：")
                cand_clean = _clean_cover_value(cand_org)
                if cand_clean and len(cand_clean) >= 2 and cand_clean != org_name_kana:
                    org_name_raw = cand_clean
                    break
    # Strip right-column checkbox fragments / trailing punctuation and fix kana-confirmed prefix omissions
    if org_name_raw:
        org_name_raw = re.split(r"\s+(?:[X□■☑☒口ロ](?:\s|$)|政\s*党\s*の\s*支\s*部)", org_name_raw)[0]
        org_name_raw = re.sub(r"[,\.\-、。]+$", "", org_name_raw).strip() or None
    if org_name_raw and org_name_kana:
        kana_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", org_name_kana))
        if kana_comp.startswith(("ぜいりしによる", "いりしによる")):
            org_name_raw = re.sub(
                r"^(?:理士|理二|理土|胎理士|税理二|税理土)による",
                "税理士による",
                org_name_raw,
            )
    # Remove any leaked kana prefix from org_name_raw if identical
    if org_name_raw and org_name_raw == org_name_kana:
        org_name_raw = None

    org_code = _extract_value_after_label(seq_lines, ("団体コード",), stop_labels)
    if org_code and not re.search(r"\d", org_code):
        org_code = None

    office_address_raw = _extract_value_after_label(
        left_seq,
        ("主たる事務所の所在地", "事務所の所在地"),
        ("代表者の氏名", r"代表者.{0,2}の氏名", "会計責任者の氏名", r"会.?責任者の氏名", "事務担当者の氏名", "務担当者の氏名", "政治団体の区分", "活動区域"),
    )
    if office_address_raw:
        office_address_raw = re.split(r"(?:電話番号|電話\s*0\d|TEL)", office_address_raw)[0].strip() or None
        if office_address_raw and re.fullmatch(r"[（(]?\s*(?:都道府県|市区町村).*?[）)]?", office_address_raw):
            office_address_raw = None

    representative_name_raw = _extract_value_after_label(
        left_seq,
        ("代表者の氏名", r"代表者.{0,2}の氏名", r"代.{0,2}表.{0,2}者.{0,2}の.{0,2}氏.{0,2}名"),
        ("会計責任者の氏名", r"会.?責任者の氏名", "事務担当者の氏名", "務担当者の氏名", "電話番号", "活動区域", "資金管理団体"),
    )
    representative_name_raw = _clean_cover_person_name(representative_name_raw) if representative_name_raw else None
    treasurer_name_raw = _extract_value_after_label(
        left_seq,
        (
            "会計責任者の氏名",
            r"会.{0,5}任.{0,5}の.{0,2}氏名",
            r"4[^\d\n]{0,10}任.{0,5}の氏名",
            r"4[^\n]{0,10}者の氏名",
        ),
        ("事務担当者の氏名", r"事務担\s*当", "務担当者の氏名", "電話番号", "電話", "資金管理団体", "国会議員関係"),
    )
    if treasurer_name_raw:
        treasurer_name_raw = re.split(r"\s+(?:資金管|2以上の|有\s*$)", treasurer_name_raw)[0].strip(" 　{}") or None

    staff_name_raw = _extract_value_after_label(
        left_seq,
        ("事務担当者の氏名", r"事務担\s*当\s*者の氏名", "務担当者の氏名", "事務担当者"),
        ("資金管理団体", "国会議員関係", "活動区域"),
    )
    office_phone: Optional[str] = None
    for ln in left_seq:
        norm = unicodedata.normalize("NFKC", ln)
        m_tel = re.search(r"(?:電話(?:番号)?|電舌|TEL)?\s*(0\d{1,4}[-‐ー－]\d{1,4}[-‐ー－]\d{3,4}|0\d{9,10})", norm)
        if m_tel:
            office_phone = re.sub(r"[‐ー－]", "-", m_tel.group(1))
            break
    if staff_name_raw:
        staff_name_raw = re.sub(r"(?:電話(?:番号)?|TEL)?\s*0\d{1,4}[-‐ー－]?\d{1,4}[-‐ー－]?\d{3,4}", "", staff_name_raw).strip()
        staff_name_raw = re.sub(r"\s+", " ", staff_name_raw).strip(" 　:：") or None

    # Checkboxes: template wording (0 / 1 / None)
    is_cat_party = _detect_checkbox_in_texts(all_option_texts, r"政党$", r"政党の支部", checkbox_hints, "is_cat_party")
    is_cat_party_branch = _detect_checkbox_in_texts(all_option_texts, r"(?:政党の)?支部", r"その他の政治団体の支部", checkbox_hints, "is_cat_party_branch")
    is_cat_fund_org = _detect_checkbox_in_texts(all_option_texts, r"政治資金団体", None, checkbox_hints, "is_cat_fund_org")
    is_cat_law18_2 = _detect_checkbox_in_texts(all_option_texts, r"第18条の2第1項", None, checkbox_hints, "is_cat_law18_2")
    is_cat_other_branch = _detect_checkbox_in_texts(all_option_texts, r"その他の政治団体の支部", None, checkbox_hints, "is_cat_other_branch")
    is_cat_other = _detect_checkbox_in_texts(all_option_texts, r"その他の政治団体(?!の支部)", r"その他の政治団体の支部", checkbox_hints, "is_cat_other")

    is_area_multi_pref = _detect_checkbox_in_texts(all_option_texts, r"2以上の都道府県の区域等", None, checkbox_hints, "is_area_multi_pref")
    is_area_single_pref = _detect_checkbox_in_texts(all_option_texts, r"(?:同一の|一の|司一の)?都道府県の区域内", r"2以上", checkbox_hints, "is_area_single_pref")
    if is_area_single_pref is None and any(re.search(r"[▽区図レ✓✔回]\s*(?:同一の|一の|司一の)?都道府県の区域内", re.sub(r"\s+", "", t)) for t in all_option_texts):
        is_area_single_pref = 1
    if is_area_multi_pref == 1 and is_area_single_pref is None and any("都道府県の区域内" in re.sub(r"\s+", "", t) for t in all_option_texts):
        is_area_single_pref = 0
    if is_area_single_pref == 1 and is_area_multi_pref is None and any("2以上の都道府県" in re.sub(r"\s+", "", t) for t in all_option_texts):
        is_area_multi_pref = 0

    fund_yes = _detect_checkbox_in_texts(all_option_texts, r"(?<!の)有(?=$|[□■☑☐口ロ|｜日])", None, checkbox_hints, "fund_yes")
    fund_no = _detect_checkbox_in_texts(all_option_texts, r"(?<!の)無(?=$|[□■☑☐口ロ|｜])", None, checkbox_hints, "fund_no")
    if checkbox_hints and checkbox_hints.get("is_fund_mgmt_org") in (0, 1):
        is_fund_mgmt_org: Optional[int] = int(checkbox_hints["is_fund_mgmt_org"])
    elif fund_yes == 1 and fund_no != 1:
        is_fund_mgmt_org = 1
    elif fund_no == 1 and fund_yes != 1:
        is_fund_mgmt_org = 0
    else:
        is_fund_mgmt_org = None

    is_diet_clause_1 = _detect_checkbox_in_texts(all_option_texts, r"(?:第19条の7第1項)?第1号に係る国会議員関係政治団体", None, checkbox_hints, "is_diet_clause_1")
    is_diet_clause_2 = _detect_checkbox_in_texts(all_option_texts, r"(?:第19条の7第1項)?第2号に係る国会議員関係政治団体", None, checkbox_hints, "is_diet_clause_2")
    is_diet_clause_3 = _detect_checkbox_in_texts(all_option_texts, r"(?:第19条の7第1項)?第3号に係る国会議員関係政治団体", None, checkbox_hints, "is_diet_clause_3")
    is_diet_deemed = _detect_checkbox_in_texts(all_option_texts, r"みなし国会議員関係政治団体|第19条の7第2項|第19条の16の3", None, checkbox_hints, "is_diet_deemed")

    # Fallback: OCR often splits checkbox line and clause-number line across 2 lines
    joined_all = "\n".join(unicodedata.normalize("NFKC", t) for t in all_option_texts)
    _chk_cls = r"[■☑✔✓●◆◉⬛☒回図◇四]"
    if is_diet_clause_1 is None and any(
        re.search(rf"{_chk_cls}\s*(?:政治資金規正)?法第19条の7第1項$", re.sub(r"\s+", "", unicodedata.normalize("NFKC", t)))
        for t in all_option_texts
    ):
        is_diet_clause_1 = 1
    if is_diet_clause_1 is None and re.search(rf"{_chk_cls}\s*(?:政治資金規正)?法第19条の7第1項[\s\n]*第1号", joined_all):
        is_diet_clause_1 = 1
    if is_diet_clause_2 is None and re.search(rf"{_chk_cls}\s*(?:政治資金規正)?法第19条の7第1項[\s\n]*第2号", joined_all):
        is_diet_clause_2 = 1

    # Fund-mgmt & Diet candidate metadata: build clean column-separated streams when grid has >=2 cols
    fund_mgmt_office_type: Optional[str] = None
    fund_mgmt_notifier_name: Optional[str] = None
    fund_mgmt_designation_date: Optional[str] = None
    diet_candidates: List[Dict[str, Optional[str]]] = []

    desig_val = _extract_value_after_label(all_option_texts, ("指定年月日",), ("国会議員関係", "公職の種類"))
    if desig_val and re.search(r"[令和平成昭和\d]", desig_val):
        fund_mgmt_designation_date = desig_val

    left_col_lines: List[str] = []
    right_col_lines: List[str] = []
    for row in recognized_grid or []:
        raw_non_e = [str(c[0] or "") for c in row if normalize_text(c[0])]
        if not raw_non_e:
            continue
        if len(raw_non_e) >= 2:
            for ln_raw in raw_non_e[0].splitlines():
                nt_ln = normalize_text(ln_raw)
                if nt_ln:
                    left_col_lines.append(nt_ln)
            for cell_r in raw_non_e[1:]:
                for ln_raw in cell_r.splitlines():
                    nt_ln = normalize_text(ln_raw)
                    if nt_ln:
                        right_col_lines.append(nt_ln)
        elif len(row) >= 2 and not normalize_text(row[0][0]):
            for ln_raw in raw_non_e[0].splitlines():
                nt_ln = normalize_text(ln_raw)
                if nt_ln:
                    right_col_lines.append(nt_ln)
        else:
            for ln_raw in raw_non_e[0].splitlines():
                nt_ln = normalize_text(ln_raw)
                if nt_ln:
                    left_col_lines.append(nt_ln)
                    right_col_lines.append(nt_ln)

    # 1) Extract fund_mgmt_notifier_name & fund_mgmt_public_office from left column stream (fallback: all_option_texts)
    fund_stream = left_col_lines or [
        ln.strip() for t in all_option_texts for ln in str(t).splitlines() if ln and ln.strip()
    ]
    pending_notifier_lbl = False
    for ln in fund_stream:
        nt = unicodedata.normalize("NFKC", ln).strip()
        comp = re.sub(r"\s+", "", nt)
        if "候補者" in comp and "公職の種類" in comp:
            continue
        if fund_mgmt_office_type is None and (
            "公職の種類" in comp or re.search(r"公\s*職.?(?:の\s*種)?\s*類", comp)
        ):
            val_off = _clean_cover_value(re.sub(r"^.*?公\s*職(?:\s*の\s*種)?\s*類\s*(?:等)?", "", nt))
            if val_off and not any(bad in re.sub(r"\s+", "", val_off) for bad in ("候補者", "資金管理団体", "届出", "氏名", "該当なし", "現職・候補")):
                fund_mgmt_office_type = val_off
        if (
            "資金管理団体の届" in comp
            or "届出をした" in comp
            or "した者の氏名" in comp
            or "した者の比名" in comp
            or (
                re.search(r"^者\s*の\s*(?:氏\s*名|比\s*名)", nt) is not None
                and not any(k in comp for k in ("代表者", "責任者", "担当者", "会計", "事務", "候補者"))
            )
        ):
            if "候補者" in comp:
                continue
            m_noti = re.search(r"(?:した者の\s*(?:氏名|比名)|届出をした者の\s*(?:氏名|比名)|者\s*の\s*(?:氏\s*名|比\s*名))\s*(.*)$", nt)
            tail_n = _clean_cover_person_name(re.split(r"\s*(?:資金管理|公\s*職|[\(（]現職)", m_noti.group(1))[0]) if m_noti else None
            if tail_n and len(re.sub(r"\s+", "", tail_n)) >= 2:
                if fund_mgmt_notifier_name is None:
                    fund_mgmt_notifier_name = tail_n
                pending_notifier_lbl = False
            else:
                pending_notifier_lbl = True
            continue
        if pending_notifier_lbl:
            if any(st in comp for st in ("資金管理団体の指定", "指定の期間", "国会議員関係", "から", "まで", "電話", "現職")):
                pending_notifier_lbl = False
            elif re.fullmatch(r"(?:[（(]?[姓氏北名楚史挺][）)]?\s*)+", comp):
                continue
            else:
                tail_n = _clean_cover_person_name(re.split(r"\s*(?:資金管理|公\s*職|[\(（]現職)", nt)[0])
                if tail_n and len(re.sub(r"\s+", "", tail_n)) >= 2 and fund_mgmt_notifier_name is None:
                    fund_mgmt_notifier_name = tail_n
                pending_notifier_lbl = False

    if is_fund_mgmt_org is None and fund_no != 1 and (
        fund_mgmt_office_type or fund_mgmt_notifier_name or fund_mgmt_designation_date
    ):
        is_fund_mgmt_org = 1

    # 2) Extract diet_candidates (supports multi-line split '公職の候補者' / 'の氏名等(1人目)氏名' / '等氏名')
    cand_stream = right_col_lines or [
        ln.strip() for t in all_option_texts for ln in str(t).splitlines() if ln and ln.strip()
    ]
    expecting_cand_line = False
    pending_cand_idx: Optional[int] = None
    for ln in cand_stream:
        nt = unicodedata.normalize("NFKC", ln).strip()
        comp = re.sub(r"\s+", "", nt)
        if not comp:
            continue
        if "資金管理団体の" in comp and "候補者" not in comp and "国会議員" not in comp:
            continue
        if "国会議員関係政治団体" in comp or "特例の適用期間" in comp or "指定の期間" in comp:
            expecting_cand_line = False
            if "特例の適用期間" in comp:
                break
        if "公職の候補者" in comp:
            expecting_cand_line = True
            m_inline_c = re.search(r"候補者の?(?:氏\s*名|比\s*名|名)?\s*等?\s*(?:[\(（]\s*[1-3１-３]人目\s*[\)）])?\s*(.*)$", nt)
            tail_c = re.split(r"\s*(?:公\s*職\s*(?:の\s*種)?\s*類|[\(（]現職|[\(（]19)", m_inline_c.group(1))[0] if m_inline_c else ""
            if re.search(r"[（(]\s*[23２３]人目\s*[）)]", comp) and not _clean_cover_person_name(re.sub(r"^.*?[23２３]人目[）)]", "", nt)):
                continue
            cleaned_c = _clean_cover_person_name(tail_c)
            if cleaned_c and len(re.sub(r"\s+", "", cleaned_c)) >= 2 and not re.search(r"公職の種類|国会議員|選挙区|比例|現職", cleaned_c):
                if not any(c.get("name") == cleaned_c for c in diet_candidates):
                    diet_candidates.append({"name": cleaned_c, "office": None})
                    pending_cand_idx = len(diet_candidates) - 1
                expecting_cand_line = False
            continue

        # Multi-line candidate name line: 'の氏名等(1人目)阿部俊子', 'の氏名等坂井学', 'の 名本田 太郞', '等平沢 勝栄'
        m_name_ln = re.search(
            r"^(?:の\s*(?:氏\s*名|比\s*名|名)\s*等?|等)\s*(?:[\(（]\s*[1-3１-３]人目\s*[\)）])?\s*(.*)$",
            nt,
        )
        if m_name_ln and (expecting_cand_line or "の氏名" in comp or "1人目" in comp):
            if re.search(r"[23２３]人目", comp):
                after_num = re.sub(r"^.*?[23２３]人目[）)]\s*", "", nt)
                tail_m = re.split(r"\s*(?:公\s*職\s*(?:の\s*種)?\s*類|[\(（]現職|[\(（]19)", after_num)[0]
                cleaned_c = _clean_cover_person_name(tail_m)
            else:
                tail_m = re.split(r"\s*(?:公\s*職\s*(?:の\s*種)?\s*類|[\(（]現職|[\(（]19)", m_name_ln.group(1))[0]
                cleaned_c = _clean_cover_person_name(tail_m)
            if cleaned_c and len(re.sub(r"\s+", "", cleaned_c)) >= 2 and not re.search(r"公職の種類|国会議員|選挙区|比例|現職", cleaned_c):
                if not any(c.get("name") == cleaned_c for c in diet_candidates):
                    diet_candidates.append({"name": cleaned_c, "office": None})
                    pending_cand_idx = len(diet_candidates) - 1
            expecting_cand_line = False
            continue

        if ("公職の種類" in comp or re.search(r"公\s*職(?:\s*の\s*種)?\s*類", comp)) and pending_cand_idx is not None:
            val_off = _clean_cover_value(re.sub(r"^.*?公\s*職(?:\s*の\s*種)?\s*類\s*(?:等)?", "", nt))
            if val_off and not any(bad in re.sub(r"\s+", "", val_off) for bad in ("候補者", "資金管理団体", "届出", "氏名", "該当なし")):
                if not diet_candidates[pending_cand_idx].get("office"):
                    diet_candidates[pending_cand_idx]["office"] = val_off
                pending_cand_idx = None

    diet_candidates_json = json.dumps(diet_candidates, ensure_ascii=False) if diet_candidates else None
    postal_code: Optional[str] = None
    if office_address_raw:
        m_zip = re.search(r"〒?\s*(\d{3}-\d{4})", office_address_raw)
        if m_zip:
            postal_code = m_zip.group(1)

    fiscal_year_era: Optional[str] = None
    m_era = re.search(r"((?:令和|平成|昭和)\s*\d{1,2}\s*年)\s*分", joined_all)
    if m_era:
        fiscal_year_era = re.sub(r"\s+", "", m_era.group(1))

    return {
        "org_name_raw": org_name_raw,
        "org_name_furigana": org_name_kana,
        "postal_code": postal_code,
        "office_address_raw": office_address_raw,
        "representative_name_raw": representative_name_raw,
        "treasurer_name_raw": treasurer_name_raw,
        "fiscal_year_era": fiscal_year_era,
        "fiscal_year": None,
        "org_code": org_code,
        "carry_over_prev_cover": None,
        "clerk_name_raw": staff_name_raw,
        "phone_number_raw": office_phone,
        "is_cat_party": is_cat_party,
        "is_cat_party_branch": is_cat_party_branch,
        "is_cat_fund_org": is_cat_fund_org,
        "is_cat_law18_2": is_cat_law18_2,
        "is_cat_other": is_cat_other,
        "is_cat_other_branch": is_cat_other_branch,
        "is_area_multi_pref": is_area_multi_pref,
        "is_area_single_pref": is_area_single_pref,
        "is_fund_mgmt_org": is_fund_mgmt_org,
        "fund_mgmt_public_office": fund_mgmt_office_type,
        "fund_mgmt_office_status": None,
        "fund_mgmt_notifier_name": fund_mgmt_notifier_name,
        "fund_mgmt_period_start": fund_mgmt_designation_date,
        "fund_mgmt_period_end": None,
        "is_diet_clause_1": is_diet_clause_1,
        "is_diet_clause_2": is_diet_clause_2,
        "is_diet_clause_3": is_diet_clause_3,
        "is_diet_deemed": is_diet_deemed,
        "diet_candidate_name": diet_candidates[0].get("name") if diet_candidates else None,
        "diet_public_office": diet_candidates[0].get("office") if diet_candidates else None,
        "diet_office_status": None,
        "diet_candidates_json": diet_candidates_json,
        "diet_special_period_start": None,
        "diet_special_period_end": None,
        "admin_stamps_json": None,
        "confidence": float(min(confs)) if confs else None,
        "raw_text": "\n".join(seq_lines) if seq_lines else None,
    }
