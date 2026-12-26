# -*- coding: utf-8 -*-
"""Submodule `pipeline.forms.classifier` split from `pipeline/forms.py` (Drop 99)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

_DEFAULT_FORM_SPECS: Dict[int, Dict[str, Any]] = {
    1: {"title": "その1（表紙）", "role": "cover"},
    2: {"title": "その2（収支の総括表）", "role": "summary"},
    3: {"title": "その3（機関紙誌・事業収入）", "role": "detail", "left": "item_name", "after_date": ["remarks"]},
    4: {"title": "その4（借入金）", "role": "detail", "left": "payer_or_payee", "after_date": ["remarks"]},
    5: {"title": "その5（交付金収入）", "role": "detail", "left": "payer_or_payee", "after_date": ["address", "remarks"]},
    6: {"title": "その6（その他の収入）", "role": "detail", "left": "item_name", "after_date": ["remarks"]},
    7: {"title": "その7（寄附の内訳）", "role": "detail", "left": "payer_or_payee", "after_date": ["address", "occupation", "remarks"]},
    8: {"title": "その8（寄附のあっせん）", "role": "detail", "left": "payer_or_payee", "after_date": ["remarks", "address", "occupation", "remarks"]},
    9: {"title": "その9（政党匿名寄附）", "role": "detail", "left": "address", "after_date": ["remarks"]},
    10: {"title": "その10（特定パーティー収入）", "role": "detail", "left": "item_name", "after_date": ["address", "remarks"]},
    11: {"title": "その11（政治資金パーティー対価）", "role": "detail", "left": "payer_or_payee", "after_date": ["address", "occupation", "remarks"]},
    12: {"title": "その12（パーティー対価あっせん）", "role": "detail", "left": "payer_or_payee", "after_date": ["remarks", "address", "occupation", "remarks"]},
    13: {"title": "その13（支出の総括表）", "role": "summary"},
    14: {"title": "その14（経常経費の内訳）", "role": "detail", "left": "item_name", "after_date": ["payer_or_payee", "address", "remarks"]},
    15: {"title": "その15（政治活動費の内訳）", "role": "detail", "left": "item_name", "after_date": ["payer_or_payee", "address", "remarks"]},
    16: {"title": "その16（交付金支出の内訳）", "role": "detail", "left": "item_name", "after_date": ["payer_or_payee", "address", "remarks"]},
    17: {"title": "その17（資産等の総括表）", "role": "asset"},
    18: {"title": "その18（資産等の項目別内訳）", "role": "asset", "left": "item_name", "after_date": ["remarks"]},
    19: {"title": "その19（不動産の利用の現況）", "role": "asset"},
    20: {"title": "その20（宣誓書・添付書類）", "role": "oath"},
    1015: {"title": "15号様式（領収書等を徴し難かった支出の明細書）", "role": "no_receipt", "left": "item_name", "after_date": ["remarks"]},
    1016: {"title": "16号様式（振込明細書に係る支出目的書）", "role": "purpose_doc", "left": "item_name", "after_date": ["item_name"]},
}


def _load_form_specs() -> Dict[int, Dict[str, Any]]:
    specs: Dict[int, Dict[str, Any]] = {k: dict(v) for k, v in _DEFAULT_FORM_SPECS.items()}
    json_path = Path(__file__).resolve().parents[1] / "form_specs.json"
    if json_path.exists():
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                bundle = json.load(f)
            for k_str, entry in (bundle.get("forms") or {}).items():
                k = int(k_str)
                merged = dict(specs.get(k, {}))
                merged.update(entry)
                specs[k] = merged
        except Exception:
            pass
    return specs


FORM_SPECS: Dict[int, Dict[str, Any]] = _load_form_specs()


_SONO_X_RE = re.compile(r"[\(（]?\s*そ\s*の\s*(20|1[0-9]|[1-9])(?![0-9０-９])\s*[\)）]?")


_STYLE_NO_RE = re.compile(r"第?\s*(15|16)\s*号\s*様\s*式")


_DATE_CELL_RE = re.compile(
    r"(?:"
    r"(?:令和|平成|昭和|[RHS])\s*\d{1,2}\s*[年./\-]\s*\d{1,2}\s*[月./\-]\s*\d{1,2}\s*日?"
    r"|(?:19|20)\d{2}\s*[年./\-]\s*\d{1,2}\s*[月./\-]\s*\d{1,2}\s*日?"
    r"|(?<!\d)(?:202\d)\s*[./]\s*(?:1[0-2]|0?[1-9])(?=\s*$)"
    r"|(?<!\d)\d{1,2}/\d{1,2}/\d{1,2}"
    r")"
)


_ADDRESS_HINT_RE = re.compile(r"(?:北海道|東京都|(?:京都|大阪)府|.{2,3}県|[市区町村].*\d)")


_SUMMARY_ROW_RE = re.compile(r"^(?:合計|小計|ページ計|計|この頁の小計)$")


_ORG_CATEGORY_CHOICES = (
    "国会議員関係政治団体",
    "資金管理団体",
    "政党の支部",
    "政党",
    "政治資金団体",
    "政治資金規正法第18条の2第1項",
    "その他の政治団体",
)


_SONO2_KEYWORDS = (
    "収入総額",
    "前年からの繰越額",
    "本年の収入額",
    "個人の負担する党費",
    "寄附",
    "機関紙誌の発行",
    "借入金",
    "本部又は支部から供与",
    "その他の収入",
    "支出総額",
    "支出額",
    "翌年への繰越額",
)


_CIRCLED_DIGIT_STRIP_RE = re.compile(r"[\u2460-\u2473\u3251-\u325f\u2776-\u277f]+")


def parse_sono_number_from_text(text: Optional[str]) -> Optional[int]:
    """Extract form number (1..20 or 1015/1016 for 15号/16号様式) from normalized text."""
    if not text:
        return None
    # Strip circled sub-numbers BEFORE NFKC so Akita '（その7①）'/'（その7②）' do not become 'その71'/'その72'
    pre_norm = _CIRCLED_DIGIT_STRIP_RE.sub(" ", text)
    norm = unicodedata.normalize("NFKC", pre_norm)
    # Ignore cross-reference remarks like '(その7)に内訳を記載' inside summary tables
    norm = re.sub(r"[\(（]?\s*そ\s*の\s*\d{1,2}\s*[\)）]?\s*に(?:内訳|項目|記載)", "", norm)
    # Normalize OCR confusion 'I'/'l' for leading digit '1' inside '(そのI5)' -> '(その15)'
    norm = re.sub(r"(そ\s*の\s*)[Il](\d?)", r"\g<1>1\2", norm)
    sm = _STYLE_NO_RE.search(norm)
    if sm:
        return 1000 + int(sm.group(1))
    m = _SONO_X_RE.search(norm)
    if m:
        num = int(m.group(1))
        if 1 <= num <= 20:
            return num
    return None


def _match_form_by_title(text: str) -> Optional[int]:
    norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    if not norm:
        return None
    # Check その20 (宣誓書) BEFORE attachment keywords because その20 lists '政治資金監査報告書'/'確認書' in attachments
    if "宣誓書" in norm or ("添付書類" in norm and "領収書等の写し" in norm):
        return 20
    if any(ex in norm for ex in ("政治資金監査報告書", "政治資金監査意見書", "監査意見書", "(別紙)", "別紙1", "別紙2", "別紙3", "確認書")):
        if "別紙" in norm or "監査報告書" in norm or "監査意見書" in norm or ("確認書" in norm and "宣誓書" not in norm):
            return None
    if re.search(r"第16号様式|16号様式|振込明細書に係る支出目的書", norm):
        return 1016
    if re.search(r"第15号様式|15号様式|(?:領|潮|徴)収書等を.{0,6}(?:難|新)かった", norm):
        return 1015
    if "収支報告書" in norm and ("政治団体の区分" in norm or "政治団体の名称" in norm):
        return 1
    if "収支の総括表" in norm or ("収入総額" in norm and "前年からの繰越額" in norm):
        return 2
    if "機関紙誌の発行その他の事業による収入" in norm:
        return 3
    if "借入金" in norm and "資産等" not in norm and "100万円を超える借入金" not in norm and "収入総額" not in norm:
        return 4
    if (
        re.search(r"本部(?:又は|または)?支部から供与された.{0,4}金に係わ?る", norm)
        or "供与された交付金に係" in norm
    ) and "支出" not in norm:
        return 5
    if "その他の収入" in norm and "収入総額" not in norm:
        return 6
    if ("寄附の内訳" in norm or "寄附者の氏名" in norm) and "あっせん" not in norm:
        return 7
    if "あっせんによるものの内訳" in norm and "寄附" in norm:
        return 8
    if "政党匿名寄附" in norm:
        return 9
    if "特定パーティー" in norm:
        return 10
    if "政治資金パーティーの対価" in norm:
        return 12 if "あっせん" in norm else 11
    if ("収支の総括表" not in norm and re.search(r"支出項目別金額の内訳|支.{0,3}の?総.{1,2}表", norm)) or (
        (
            "経常経費" in norm
            or sum(1 for k in ("人件費", "光熱水費", "水費", "備品", "事務所費", "事務費") if k in norm) >= 2
        )
        and any(k in norm for k in ("人件費", "光熱水費", "水費", "備品", "事務所費", "事務費"))
        and any(k in norm for k in ("政治活動費", "政費", "組織活動費", "調査研究費", "小計"))
        and "収入総額" not in norm
        and not any(k in norm for k in ("経常経費の内訳", "政治活動費の内訳", "寄附の内訳", "資産等の項目別内訳"))
        and "16号" not in norm
    ):
        return 13
    if "経常経費の内訳" in norm or ("経常経費" in norm and "内訳" in norm and "支出項目別" not in norm):
        return 14
    if re.search(r"政治活動.{0,2}の内訳", norm):
        return 15
    if "交付金に係る支出の内訳" in norm or "本部又は支部に対して供与した交付金" in norm:
        return 16
    if "資産等の項目別内訳" in norm or "資産の項目別内訳" in norm:
        return 18
    if any(k in norm for k in ("資産等の総括表", "資産の総括表", "資産等の有無", "資産の有無", "資産等の状況", "資産の状況", "資産等の項目別区分")):
        return 17
    if "不動産の利用の現況" in norm:
        return 19
    return None


def detect_form_number(
    page_no: int,
    img_bgr: Optional[np.ndarray],
    page_text: str,
    ocr_engine: Any = None,
) -> Tuple[Optional[int], Optional[str]]:
    """Detect the political funds form number (1..20) for a page.

    - Page 1: always cover (その1) in single/first-part PDF.
    - Page >= 2: OCR/scan top-left ROI and title strip without allowing spurious その1 matches.
    """
    form_no = parse_sono_number_from_text(page_text)
    if page_no > 1 and form_no == 1:
        form_no = None
    if form_no == 16 and page_text:
        pt_norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", page_text))
        if "政治活動費の内訳" in pt_norm:
            form_no = 15
        elif not any(k in pt_norm for k in ("交付金", "本部", "支部", "供与")):
            form_no = _match_form_by_title(page_text) or None
    if form_no is None and page_text:
        form_no = _match_form_by_title(page_text)
    if page_no > 1 and form_no == 1:
        form_no = None

    if form_no is None and img_bgr is not None and ocr_engine is not None:
        h, w = img_bgr.shape[:2]
        roi = img_bgr[0 : max(32, int(h * 0.14)), 0 : max(64, int(w * 0.36))]
        cell_fn = getattr(ocr_engine, "recognize_cell", ocr_engine.recognize_region)
        roi_txt, _ = cell_fn(roi)
        form_no = parse_sono_number_from_text(roi_txt)
        if page_no > 1 and form_no == 1:
            form_no = None
        if form_no is None and roi_txt:
            form_no = _match_form_by_title(roi_txt)

        if form_no is None or (form_no == 16 and not any(k in (roi_txt or "") for k in ("交付金", "本部", "支部"))):
            banner = img_bgr[0 : max(48, int(h * 0.22)), 0 : w]
            b_txt, _ = cell_fn(banner)
            b_norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", b_txt or ""))
            if form_no == 16:
                if "政治活動費の内訳" in b_norm:
                    form_no = 15
                elif not any(k in b_norm for k in ("交付金", "本部", "支部", "供与")):
                    form_no = _match_form_by_title(b_txt) or None
            else:
                form_no = parse_sono_number_from_text(b_txt) or _match_form_by_title(b_txt)
                if page_no > 1 and form_no == 1:
                    form_no = None
                if form_no is None and page_no == 1 and ("政治" in (b_txt or "") or "団体" in (b_txt or "")):
                    form_no = 1
                elif form_no is None and page_no == 2 and ("収支" in (b_txt or "") or "収入" in (b_txt or "")):
                    form_no = 2
                elif form_no is None and b_txt and any(
                    k in b_norm for k in ("資産等の有無", "資産の有無", "資産等の状況", "資産の状況", "資産等の総括表", "資産の総括表")
                ):
                    form_no = 17

    if form_no is not None and form_no in FORM_SPECS:
        return form_no, FORM_SPECS[form_no]["title"]
    return None, None
