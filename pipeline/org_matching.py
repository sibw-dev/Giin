# -*- coding: utf-8 -*-
"""
pipeline/org_matching.py - 政治団体区分判定・収支検証ステータス・国会議員候補照合・エンティティ補助解決
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata

from giin import member_name_db as mndb

from .cleansing.name import (
    clean_name,
    repair_political_org_ocr_misreads,
    strip_japanese_ocr_spaces,
    strip_ocr_edge_symbols,
)
from .domain import (
    CORP_RECIPIENT_RE,
    PARTY_MATCH_RULES,
    POLITICAL_RECIPIENT_RE,
    PREFECTURE_NAMES,
    REPO_ROOT,
    infer_party_from_text,
    strip_pdf_noise,
)

LOCAL_GOV_KEYWORDS: Tuple[str, ...] = (
    "都道府県知事", "知事", "都道府県議会", "県議会", "府議会", "都議会", "道議会",
    "県議", "府議", "都議", "道議", "市議会", "区議会", "町議会", "村議会",
    "市議", "区議", "町議", "村議", "市長", "区長", "町長", "村長",
)

_PART_SUFFIX_RE = re.compile(
    r"(?:[（(]\s*[０-９\d]+\s*[／/_]\s*[０-９\d]+\s*[）)]"
    r"|[（(]その\s*[０-９\d]+[）)]"
    r"|〔[^〕]*(?:収入|支出|表紙|総括)[^〕]*〕)\s*$"
)
_STAGING_ID_SUFFIX_RE = re.compile(r"__\d+$")
_PREF_PREFIX_SPLIT_RE = re.compile(
    rf"^\d{{4}}_(?:{'|'.join(PREFECTURE_NAMES)}|総務省)_"
)
_LEADING_DISSOLUTION_PREFIX_RE = re.compile(r"^(?:解散_)?(?:SD\d{8}_[A-Za-z0-9\-]+_)?")
_TRAILING_PAGE_COUNT_NOISE_RE = re.compile(r"[\(（]?\d+\s*(?:枚|頁|ページ)[\)）]?\s*$")
_LEADING_MUNI_CODE_RE = re.compile(r"^\d{3,5}_(?=\S)")
_LEADING_LIST_NUM_PARTY_RE = re.compile(
    r"^\d{1,3}\s*(?=(?:自由民主党|立憲民主党|公明党|日本維新の会|国民民主党|日本共産党|社会民主党|参政党|れいわ新選組|日本保守党|チームみらい|おきなわ維新の会|大阪維新の会|東京維新の会|京都維新の会|兵庫維新の会|神奈川維新の会|福岡維新の会))"
)
_DUPLICATE_LATIN_UNDERSCORE_RE = re.compile(r"^([a-zA-Z0-9]+)_\1$")
_TRAILING_PDF_CODE_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(r"_\d+teiki\d+(?:_\d+)?$", re.IGNORECASE),
    re.compile(r"_r\d+-\d+$", re.IGNORECASE),
    re.compile(r"_file_\d+(?:_\d+)?$", re.IGNORECASE),
    re.compile(r"_\d+-r\d+-[0-9a-zA-Z]+$", re.IGNORECASE),
    re.compile(r"_(?=[0-9a-zA-Z]*\d)[0-9a-zA-Z]{4,}(?:_\d+)?$"),
    re.compile(r"_unnamed$", re.IGNORECASE),
    re.compile(r"_\d{1,3}$"),
    re.compile(r"[（(]\d{5,6}[）)]\s*$"),
)
_TRAILING_OITA_MARKER_RE = re.compile(r"[（(]資[）)]\s*$")
_PREFECTURE_STEM_ALT = "|".join(
    sorted(
        {
            p[:-1] if p.endswith(("都", "府", "県")) else p
            for p in PREFECTURE_NAMES
        }
        | set(PREFECTURE_NAMES),
        key=len,
        reverse=True,
    )
)
_KOKUMIN_SEIJI_KYOKAI_RE = re.compile(
    r"^[\s\u3000]*"
    r"(?:(?:一般財団法人|般財団法人|一版財団法人|ギ般財回法人|公益財団法人|一般社団法人|\(一財\)|\(財\)|\(一社\)|（一財）|（財）|（一社）|一財|一社)[\s\u3000]*)?"
    r"(?:国民政治協会|国民政治場会|同同政治協会|国民政治協議会)"
    rf"(?:[\s\u3000]*(?:{_PREFECTURE_STEM_ALT}|支部|支|県|府|都|道|児|島|鹿|配|国民政府|[0-9]{{1,4}}|[。、,\.\-]))*"
    r"[\s\u3000]*$"
)
_ARABIC_ORDINAL_KEY_RE = re.compile(r"第([0-9]{1,3})")


def _int_to_kanji_ordinal(n: int) -> str:
    """Convert 1..999 integer to Japanese kanji ordinal string (e.g., 1->一, 15->十五, 48->四十八)."""
    if n <= 0 or n >= 1000:
        return str(n)
    digits = ("", "一", "二", "三", "四", "五", "六", "七", "八", "九")
    out: List[str] = []
    if n >= 100:
        h = n // 100
        out.append(("" if h == 1 else digits[h]) + "百")
        n %= 100
    if n >= 10:
        t = n // 10
        out.append(("" if t == 1 else digits[t]) + "十")
        n %= 10
    if n > 0:
        out.append(digits[n])
    return "".join(out)
_OLD_KANJI_TRANS = str.maketrans({
    "奧": "奥", "黑": "黒", "靑": "青", "戶": "戸", "齒": "歯",
    "澤": "沢", "濱": "浜", "櫻": "桜", "淺": "浅", "德": "徳",
    "國": "国", "學": "学", "齊": "斉", "齋": "斎", "廣": "広",
    "餘": "余", "吳": "呉", "產": "産", "藏": "蔵", "ヶ": "ケ", "ヵ": "カ",
    "耀": "燿",
    # Drop 234 Wave 10: safe identical-value itaiji & CJK compatibility kanji
    "髙": "高", "﨑": "崎", "橫": "横", "郞": "郎", "繩": "縄",
    "邉": "辺", "邊": "辺", "𠮷": "吉", "塚": "塚", "栁": "柳",
    "眞": "真", "實": "実", "榮": "栄", "增": "増", "寬": "寛", "惠": "恵",
    "隆": "隆", "福": "福", "祥": "祥", "羽": "羽", "諸": "諸", "都": "都",
    "飯": "飯", "飼": "飼", "館": "館", "鶴": "鶴",
})
_KANSUJI_OCR_1_RE = re.compile(r"([二三四五六七八九])一([一二三四五六七八九])")
_KANSUJI_OCR_2_RE = re.compile(r"第一([二三四五六七八九])(?=(?:選挙|区|支|総|比))")
_KANSUJI_OCR_3_RE = re.compile(r"第([二三四五六七八九])([一二三四五六七八九])(?=(?:選挙|区|支|総|比))")
_KANSUJI_OCR_4_RE = re.compile(r"第([二三四五六七八九])一(?=(?:支部|総支部))")
_LEADING_CATALOG_NUM_RE = re.compile(
    r"^(?!21世紀|20世紀|19世紀|100万)\d{2,6}[\-_＿\s]*(?=[^\dA-Za-z年万億日時回番条号%％ヶケ階人代])"
)
_PAREN_ANNOTATION_STRIP_RE = re.compile(
    r"[\(（]\s*(?:注\s*\d+|PDF[^\)）]*|代表者?[:：][^\)）]*|訂正[^\)）]*|略称[:：、][^\)）]*|R\d+[^\)）]*|\d{5,8}|資|[0-9]+\s*(?:KB|MB|頁|ページ))\s*[\)）]",
    re.IGNORECASE,
)
_PAREN_ORG_MARKER_RE = re.compile(r"(?:会|支部|連盟|連合|党|協会|機構|団|塾|会議|センター)")
_PAREN_ALIAS_EXTRACT_RE = re.compile(r"[\(（]([^\)）]{3,40})[\)）]")
_PAREN_ALIAS_SKIP_RE = re.compile(
    r"^(?:注\s*\d+|PDF|代表|訂正|解散|休止|廃止|変更|移動|移転|新設|設立|R\d|\d+|[\d\s/\-\.]+(?:KB|MB|頁|ページ)?$)",
    re.IGNORECASE,
)
_COUNTERPARTY_TRAIL_ADDR_RE = re.compile(
    r"((?:支部連合会|総支部連合会|後援会|総支部|選挙区支部|選挙区支|支部|地区委員会|地区|委員会|協議会|政治連盟|連盟|研究会|懇話会|フォーラム|本部|の会)(?:事務所|事務局)?)"
    r"[\s\u3000]*(?:(?:北海道|東京都|大阪府|京都府|[\u4e00-\u9fff]{2,3}県)?[\u4e00-\u9fff]{1,5}[市区町村郡][^\s]{0,18}\d+[\-－ー丁目番地号][^\s]*)$"
)
_COUNTERPARTY_OFFICE_SUFFIX_RE = re.compile(
    r"((?:後援会|総支部|支部|政治連盟|連盟|研究会|懇話会|政治団体|フォーラム|本部|の会|会))(?:選挙対策|選対|選挙)?(?:事務所|事務局|連絡所|会計)$"
)
_LEADING_DIET_TITLE_RE = re.compile(
    r"^(?:元)?(?:衆議院議員|参議院議員)[\s\u3000]*(?=.{3,}(?:後援会|の会|を育てる会|を励ます会|を支える会|と語る会|事務所|事務局|政経|懇話会|フォーラム))"
)
_PARTY_PREF_FED_ALT_RES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(自由民主党.{2,4}[都道府県])連合会$"), r"\1支部連合会"),
    (re.compile(r"^(立憲民主党.{2,4}[都道府県])連$"), r"\1総支部連合会"),
    (re.compile(r"^(国民民主党.{2,4}[都道府県])連$"), r"\1総支部連合会"),
    (re.compile(r"^(参政党.{2,4}[都道府県])連$"), r"\1支部連合会"),
    (re.compile(r"^維新の会本部$"), "日本維新の会"),
    (re.compile(r"^社会民主党全国連合$"), "社会民主党"),
    (re.compile(r"^日本維新の会沖縄県総支部$"), "おきなわ維新の会"),
    (
        re.compile(
            r"^(日本共産党(?:埼玉|千葉|神奈川|静岡|愛知|京都|大阪|兵庫|福岡|広島|宮城|長野|新潟|岐阜|"
            r"茨城|栃木|群馬|福島|岡山|熊本|鹿児島|山梨|富山|石川|福井|三重|滋賀|奈良|和歌山|鳥取|"
            r"島根|山口|徳島|香川|愛媛|高知|佐賀|長崎|大分|宮崎|沖縄))[都道府県](.+地区委員会)$"
        ),
        r"\1\2",
    ),
)
_RECONCILE_NOISE_RE = re.compile(r"[\s\u3000\u200b\u200c\u200d\ufeff、,\.。・\*「」\)）\(（!\-－ー―‐]+")
_RECONCILE_SENKYOKU_RE = re.compile(r"(?:選挙|連挙|選拳|選局|陸挙)(?=(?:区|支|総))")


def normalize_compact_text(text: str) -> str:
    """NFKC 正規化の上、空白文字を除去した文字列を返す。"""
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", text or ""))


def build_unambiguous_member_tokens(member_db: Dict[str, Any], min_len: int = 3) -> Dict[str, str]:
    """member_name_db.json から曖昧性のない国会議員トークン（氏名・ふりがな・異体字・通称）を構築する。"""
    token_hits: Dict[str, Set[str]] = {}
    for mem in member_db.get("members") or []:
        mid = str(mem.get("id") or "").strip()
        if not mid:
            continue
        candidates = (
            [mem.get("normalized_name", ""), mem.get("official_name", ""), mem.get("normalized_furigana", "")]
            + list(mem.get("aliases") or [])
            + list(mem.get("variant_names") or [])
        )
        for cand in candidates:
            compact = normalize_compact_text(cand)
            if len(compact) >= min_len:
                token_hits.setdefault(compact, set()).add(mid)
    return {tok: next(iter(mids)) for tok, mids in token_hits.items() if len(mids) == 1}


def match_org_name_member_hint(org_name: str, unambig_tokens: Dict[str, str]) -> Optional[Tuple[str, str]]:
    """
    団体名に含まれる最長の一意議員トークン `(token, diet_member_id)` を返す。
    短い表記が別人物フルネームの部分文字列になるケースを避けるため最長一致を優先し、
    直後が一般接尾辞でない 1 文字漢字名連結を抑制する。
    """
    compact_org = normalize_compact_text(org_name)
    if not compact_org:
        return None
    sorted_tokens = sorted(unambig_tokens.items(), key=lambda kv: (-len(kv[0]), kv[0]))
    for tok, mid in sorted_tokens:
        idx = compact_org.find(tok)
        if idx < 0:
            continue
        after_idx = idx + len(tok)
        if len(tok) <= 3 and after_idx < len(compact_org):
            next_ch = compact_org[after_idx]
            if re.match(r"^[\u4e00-\u9fff]$", next_ch):
                tail = compact_org[after_idx + 1 :]
                if any(tail.startswith(sfx) for sfx in ("後援会", "事務所", "応援", "と歩む", "を支える", "君", "先生")):
                    continue
        return tok, mid
    return None


_OVERRIDE_OPTIONAL_BREAKDOWN_COLS: Tuple[str, ...] = (
    "dues_amount",
    "donation_individual",
    "donation_corp",
    "donation_political_org",
    "donation_anonymous",
    "donation_subtotal",
    "donation_total",
    "business_income_total",
    "loan_income_total",
    "grant_income_total",
    "other_income_total",
    "ordinary_expense_total",
    "political_expense_total",
)


def load_seijishikin_overrides_map(overrides_dir: Optional[str] = None) -> Dict[Tuple[str, str], Dict[str, Optional[int]]]:
    """手動確認済みの収支総括 5 項目（＋任意の内訳列）オーバーライドを (fiscal_year_tag, key) で読み込む。"""
    target_dir = Path(overrides_dir) if overrides_dir else REPO_ROOT / "seijishikin_overrides"
    out: Dict[Tuple[str, str], Dict[str, Optional[int]]] = {}
    if not target_dir.exists():
        return out
    for jpath in sorted(target_dir.glob("*.json")):
        try:
            stem_u = jpath.stem.upper()
            fy_tag = "R6" if ("SS2025" in stem_u or stem_u.startswith("R6")) else ("R7" if ("SS2026" in stem_u or stem_u.startswith("R7")) else "")
            obj = json.loads(jpath.read_text(encoding="utf-8"))
            if not isinstance(obj, dict):
                continue
            for pdf_key, entry in obj.items():
                if not isinstance(entry, dict):
                    continue
                if any(
                    entry.get(k) is None
                    for k in ("carried_over_prev", "income_current_year", "income_total", "expenditure_total", "carried_over_next")
                ):
                    continue
                payload: Dict[str, Optional[int]] = {
                    "carry_over_prev": int(entry["carried_over_prev"]),
                    "income_current_year": int(entry["income_current_year"]),
                    "total_income": int(entry["income_total"]),
                    "total_expense": int(entry["expenditure_total"]),
                    "carry_over_next": int(entry["carried_over_next"]),
                }
                for opt_col in _OVERRIDE_OPTIONAL_BREAKDOWN_COLS:
                    if opt_col in entry:
                        payload[opt_col] = int(entry[opt_col]) if entry[opt_col] is not None else 0
                se_flag = bool(entry.get("source_error")) or bool(str(entry.get("source_error_note") or "").strip())
                if se_flag:
                    payload["source_error"] = True  # type: ignore[assignment]
                    payload["source_error_note"] = str(entry.get("source_error_note") or entry.get("note") or "").strip()  # type: ignore[assignment]
                norm_key = Path(str(pdf_key)).name
                out[(fy_tag, norm_key)] = payload
                if entry.get("report_uid") is not None:
                    out[(fy_tag, f"uid:{int(entry['report_uid'])}")] = payload
        except Exception:
            continue
    return out


def strip_benchmark_suffix_filename(pdf_name: Optional[str]) -> str:
    s = Path(str(pdf_name or "")).name
    if not s:
        return ""
    stem = re.sub(r"__\d+$", "", Path(s).stem)
    return f"{stem}{Path(s).suffix}"


_CORRECTION_SUFFIX_RE = re.compile(
    r"[\s\u3000]*[（(【\[〔][^）)】\]〕]*(?:訂正|修正|再提出)[^）)】\]〕]*[）)】\]〕]\s*$"
)


def clean_listed_org_name(raw_name: Optional[str]) -> str:
    """ファイル名接頭辞・自治体連番・末尾PDFコード・分冊/PDF容量表記・訂正注記を除いた正規団体名を返す。"""
    s = unicodedata.normalize("NFKC", str(raw_name or "")).strip()
    if not s:
        return ""
    s = _STAGING_ID_SUFFIX_RE.sub("", s).strip()
    s = _PREF_PREFIX_SPLIT_RE.sub("", s).strip()
    s = _LEADING_DISSOLUTION_PREFIX_RE.sub("", s).strip()
    s = _LEADING_MUNI_CODE_RE.sub("", s).strip()
    s = _LEADING_LIST_NUM_PARTY_RE.sub("", s).strip()
    s = strip_pdf_noise(s)
    dup_m = _DUPLICATE_LATIN_UNDERSCORE_RE.match(s)
    if dup_m:
        s = dup_m.group(1)
    for _ in range(4):
        prev = s
        s = _PART_SUFFIX_RE.sub("", s).strip()
        s = _TRAILING_PAGE_COUNT_NOISE_RE.sub("", s).strip()
        cand_corr = _CORRECTION_SUFFIX_RE.sub("", s).strip()
        if cand_corr:
            s = cand_corr
        for pat in _TRAILING_PDF_CODE_RES:
            cand = pat.sub("", s).strip()
            if cand:
                s = cand
        cand_oita = _TRAILING_OITA_MARKER_RE.sub("", s).strip()
        if cand_oita:
            s = cand_oita
        if s == prev:
            break
    return re.sub(r"\s+", " ", s).strip()


def normalize_political_org_ocr_name(text: Optional[str]) -> str:
    """相手先政治団体名の OCR 空白・誤読文字を共通 SSoT (`pipeline.cleansing.name`) 経由で補正し、国民政治協会表記を統合する。"""
    s = repair_political_org_ocr_misreads(text, collapse_spaces=True)
    if not s:
        return ""
    if (
        "国民政治協会" in s
        or "国民政治場会" in s
        or "同同政治協会" in s
        or "国民政治協議会" in s
    ) and _KOKUMIN_SEIJI_KYOKAI_RE.search(s):
        s = "一般財団法人国民政治協会"
    return s


def _strip_catalog_leading_digits(s: str) -> str:
    """Strip Okinawa/Hokkaido-style leading filing digits while protecting 21世紀/20世紀/100万 etc."""
    t = unicodedata.normalize("NFKC", str(s or "")).strip()
    if not t:
        return ""
    return _LEADING_CATALOG_NUM_RE.sub("", t).strip()


def _strip_counterparty_tail_noise(s: str) -> str:
    """Strip leading diet-member title, trailing concatenated street address, and 事務所/事務局/連絡所/会計."""
    t = _LEADING_DIET_TITLE_RE.sub("", s).strip()
    t = _COUNTERPARTY_TRAIL_ADDR_RE.sub(r"\1", t).strip()
    m_off = _COUNTERPARTY_OFFICE_SUFFIX_RE.search(t)
    if m_off:
        cand = _COUNTERPARTY_OFFICE_SUFFIX_RE.sub(r"\1", t).strip()
        if len(re.sub(r"[\s\u3000]+", "", cand)) >= 4:
            t = cand
    return t


def _build_single_reconcile_key(raw_text: str) -> str:
    t = unicodedata.normalize("NFKC", str(raw_text or "")).strip()
    t = _LEADING_DISSOLUTION_PREFIX_RE.sub("", t).strip()
    t = _TRAILING_PAGE_COUNT_NOISE_RE.sub("", t).strip()
    s = _strip_catalog_leading_digits(t)
    s = _PAREN_ANNOTATION_STRIP_RE.sub("", s).strip()
    s = normalize_political_org_ocr_name(s)
    if not s:
        return ""
    s = _LEADING_DISSOLUTION_PREFIX_RE.sub("", s).strip()
    s = _TRAILING_PAGE_COUNT_NOISE_RE.sub("", s).strip()
    s = _strip_catalog_leading_digits(s)
    s = _PAREN_ANNOTATION_STRIP_RE.sub("", s).strip()
    for _ in range(3):
        cand = _CORRECTION_SUFFIX_RE.sub("", s).strip()
        if not cand or cand == s:
            break
        s = cand
    s = _strip_counterparty_tail_noise(s)
    s = s.translate(_OLD_KANJI_TRANS)
    s = _KANSUJI_OCR_1_RE.sub(r"\1十\2", s)
    s = _KANSUJI_OCR_2_RE.sub(r"第十\1", s)
    s = _KANSUJI_OCR_3_RE.sub(r"第\1十\2", s)
    s = _KANSUJI_OCR_4_RE.sub(r"第\1十", s)
    s = _ARABIC_ORDINAL_KEY_RE.sub(lambda m: "第" + _int_to_kanji_ordinal(int(m.group(1))), s)
    s = re.sub(r"第[ー－‐―─━](?=[選挙区総支部十百\d])", "第一", s)
    s = _RECONCILE_NOISE_RE.sub("", s)
    s = _RECONCILE_SENKYOKU_RE.sub("選挙区", s)
    s = s.replace("選挙区区", "選挙区")
    s = s.replace("参議員", "参議院")
    s = s.replace("総支部連合金", "総支部連合会")
    s = s.replace("支部連合金", "支部連合会")
    s = s.replace("支部連支部連合会", "支部連合会")
    return s


def build_political_org_reconcile_key(text: Optional[str]) -> str:
    """名寄せ照合用に OCR 誤読・先頭管理番号・注記・事務所接尾辞・旧字体・漢数字/算用数字序数を正規化したキーを返す。

    総務省の同名異団体区別用代表者名（例: `地域政策研究会(務台 俊介)`）は保持し、
    注記（`(注1)`/`(代表者:...)`/`(PDF...)`/`(資)`等）および組織マーカーを含む末尾括弧別名（`(日政連北海道支部)`等）のみ除去する。
    """
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return ""
    no_annot = _PAREN_ANNOTATION_STRIP_RE.sub("", raw).strip()

    def _drop_org_alias_paren(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        if inner and _PAREN_ORG_MARKER_RE.search(inner):
            return ""
        return m.group(0)

    target = re.sub(r"[\(（]([^\)）]{2,40})[\)）]\s*$", _drop_org_alias_paren, no_annot).strip()
    if len(re.sub(r"[\s\u3000]+", "", _strip_catalog_leading_digits(target))) < 4:
        target = no_annot
    return _build_single_reconcile_key(target)


def extract_political_org_reconcile_keys(text: Optional[str]) -> Set[str]:
    """主名称キーに加えて、括弧外のベース名（>=4文字）および括弧内組織別名（例: `(日政連北海道支部)`）の照合キー集合を返す。"""
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return set()
    keys: Set[str] = set()
    primary = build_political_org_reconcile_key(raw)
    if primary:
        keys.add(primary)
        for pat, repl in _PARTY_PREF_FED_ALT_RES:
            if pat.match(primary):
                keys.add(pat.sub(repl, primary))
        if primary.startswith("政治団体") and len(primary) >= 8:
            keys.add(primary[4:])
    no_annot = _PAREN_ANNOTATION_STRIP_RE.sub("", raw).strip()
    base_outside = re.sub(r"[\(（][^\)）]*[\)）]", "", no_annot).strip()
    if len(re.sub(r"[\s\u3000]+", "", _strip_catalog_leading_digits(base_outside))) >= 4:
        bk = _build_single_reconcile_key(base_outside)
        if bk and len(bk) >= 4:
            keys.add(bk)
    for m in _PAREN_ALIAS_EXTRACT_RE.finditer(raw):
        inner = m.group(1).strip()
        if not inner or _PAREN_ALIAS_SKIP_RE.search(inner):
            continue
        inner = re.sub(r"^略称[:：、\s]+", "", inner).strip()
        if len(re.sub(r"[\s\u3000]+", "", inner)) < 4:
            continue
        if not _PAREN_ORG_MARKER_RE.search(inner):
            continue
        ak = _build_single_reconcile_key(inner)
        if ak and len(ak) >= 4:
            keys.add(ak)
    return keys


def find_unique_prefix_match(
    truncated_key: str,
    candidates: Sequence[Tuple[str, str, str]],
    *,
    pref_code: str = "",
    min_len: int = 9,
) -> Optional[str]:
    """Strict unique prefix match for right-edge truncated org names.

    Args:
        truncated_key: normalized reconcile key of the truncated name.
        candidates: sequence of `(reconcile_key, pref_code, target_id)`.
        pref_code: optional sender/target prefecture code (`'01'..'47'`).
        min_len: minimum prefix length required (default 9).
    Returns:
        target_id iff strictly one unique target_id matches (preferring same non-'00' pref_code); else None.
    """
    k = str(truncated_key or "").strip()
    if len(k) < min_len:
        return None
    pc = str(pref_code or "").strip().zfill(2) if pref_code else ""
    same_pref_ids: Set[str] = set()
    all_ids: Set[str] = set()
    for cand_key, cand_pref, tid in candidates:
        if not cand_key or not tid:
            continue
        if cand_key == k or cand_key.startswith(k):
            all_ids.add(tid)
            cpc = str(cand_pref or "").strip().zfill(2) if cand_pref else ""
            if pc and pc != "00" and cpc == pc:
                same_pref_ids.add(tid)
    if len(same_pref_ids) == 1:
        return next(iter(same_pref_ids))
    if len(all_ids) == 1:
        return next(iter(all_ids))
    return None


_BRANCH_SUFFIXES: Tuple[str, ...] = ("支部", "総支部", "支部連合会", "都道府県委員会", "地区委員会", "都委員会", "府委員会", "県委員会", "道委員会")

_DIET_CANDIDATE_NOISE_CHARS_RE = re.compile(
    r"^[\s\u3000氏名の比等長考モタ千任署種類公職公員関係政治団体主務依頼現候一―\-・\(\)（）\{\}「」【】、。,.:：ノ人目寺六夕正笑大差支数そよなっ侯各使職幣簿]+$"
)
_DIET_CANDIDATE_NOISE_SUBSTRINGS: Tuple[str, ...] = (
    "名比の", "名氏の", "氏の", "名氏", "名等", "千名", "任名", "公職", "政治団体",
    "関係政治", "種類", "の 等", "名 等", "氏 等", "名モ", "署名", "大体", "差支", "なってい",
    "長名等", "寺名", "寺寺", "名名", "等等", "人目", "人間", "千匁", "千夕", "正夕",
    "氏タ", "の ( 名", "の等", "等氏", "公議員", "主国務", "名傳", "権利益", "氏奉等",
    "氏才コ等", "氏第等", "名玉", "姓)名)", "出費", "名 第二", "によるということである",
)
_LOCAL_OFFICE_KEYWORDS: Tuple[str, ...] = (
    "知事", "市長", "区長", "町長", "村長",
    "都道府県議会", "都議会", "道議会", "府議会", "県議会", "市議会", "区議会", "町議会", "村議会",
)
_FUND_MGMT_NOISE_CHARS_RE = re.compile(
    r"^[\s\u3000氏名の比等者たし有無線圖区亡乙兼白老石都府県市町村受付番号届出指定期間一―\-・\(\)（）\{\}「」【】、。,.:：ノ]+$"
)
_FUND_MGMT_NOISE_SUBSTRINGS: Tuple[str, ...] = (
    "者名", "名氏の者", "名比の者", "名戈の者", "名ちの者", "有の名", "有の比名",
    "首の名", "名の名", "名比", "し者名", "し名", "住所", "受付", "審査", "確認",
    "番号", "管理団体", "等理団体", "均宇", "均定", "選挙区名", "無圖", "区無",
    "亡無", "乙無", "区兼", "老の氏", "白の氏", "氏白", "届出", "公職の種類",
    "指定の有無", "指定の期間", "ノ都",
)


def is_noise_fund_mgmt_notifier_name(name: str) -> bool:
    """表紙『資金管理団体の届出をした者の氏名』欄の印刷文字・罫線誤読ノイズを判定する。"""
    t = unicodedata.normalize("NFKC", name or "").strip()
    if not t:
        return True
    comp = re.sub(r"[\s\u3000]+", "", t)
    if len(comp) <= 1 or comp in PREFECTURE_NAMES:
        return True
    if _FUND_MGMT_NOISE_CHARS_RE.match(t):
        return True
    if any(sub in comp for sub in _FUND_MGMT_NOISE_SUBSTRINGS):
        return True
    return False


def is_noise_diet_candidate_name(name: str) -> bool:
    """表紙『公職の候補者の氏名』欄の空欄印刷文字・罫線誤読ノイズを判定する。"""
    t = unicodedata.normalize("NFKC", name or "").strip()
    if not t:
        return True
    comp = re.sub(r"[\s\u3000]+", "", t)
    if len(comp) <= 1 or comp == "指名":
        return True
    if _DIET_CANDIDATE_NOISE_CHARS_RE.match(t):
        return True
    if any(sub in t for sub in _DIET_CANDIDATE_NOISE_SUBSTRINGS):
        return True
    return False


def _is_explicit_local_public_office(office: str) -> bool:
    """公職の種類に地方公職のみが明示されており国政公職が含まれない場合に True を返す。"""
    t = unicodedata.normalize("NFKC", office or "").strip()
    if not t:
        return False
    if any(k in t for k in ("衆議", "参議", "国会")):
        return False
    return any(k in t for k in _LOCAL_OFFICE_KEYWORDS)


def _has_valid_cover_diet_candidate(cover_row: Optional[Dict[str, Any]]) -> bool:
    """表紙にノイズ除外後かつ明示的地方公職ではない有効な候補者氏名が記入されているかを判定する。"""
    if not cover_row:
        return False
    top_office = str(cover_row.get("diet_public_office") or "")
    if _is_explicit_local_public_office(top_office):
        return False
    top_name = str(cover_row.get("diet_candidate_name") or "").strip()
    if top_name and not is_noise_diet_candidate_name(top_name):
        return True
    raw_json = str(cover_row.get("diet_candidates_json") or "").strip()
    if raw_json:
        try:
            arr = json.loads(raw_json)
        except Exception:
            arr = None
        if isinstance(arr, list):
            for item in arr:
                if isinstance(item, dict):
                    nm = str(item.get("name") or "").strip()
                    off = str(item.get("office") or "").strip()
                else:
                    nm = str(item or "").strip()
                    off = ""
                if nm and not is_noise_diet_candidate_name(nm) and not _is_explicit_local_public_office(off):
                    return True
    return False


def infer_org_classification(
    cover_row: Optional[Dict[str, Any]],
    org_name: str = "",
    has_politician_link: bool = False,
    is_party_hq: bool = False,
    mic_registry: Optional[Dict[str, Any]] = None,
    pref_code: str = "",
) -> Tuple[str, int, int, str]:
    """MECE 4区分 (`org_category`) と直交2属性 (`is_fund_management_org`, `is_diet_member_related_org`, `law_clause`) を判定する。

    総務省公式政治団体名簿 (`mic_registry`) を最優先の正本とし、表紙チェック誤読による
    「政党」「政治資金団体」への誤分類を防止する。
    """
    from .mic_registry import CLAUSE_ORDER, merge_clause_strings, normalize_registry_name

    _ = has_politician_link  # 後方互換引数（国会議員関係政治団体フラグは名簿・表紙根拠のみで判定）
    norm_name = normalize_registry_name(org_name)

    # 1. Clause merge (MIC registry + cover row)
    cover_clauses: List[str] = []
    if cover_row:
        if cover_row.get("is_diet_clause_1") == 1:
            cover_clauses.append("1号")
        if cover_row.get("is_diet_clause_2") == 1:
            cover_clauses.append("2号")
        if cover_row.get("is_diet_clause_3") == 1:
            cover_clauses.append("3号")
        if cover_row.get("is_diet_deemed") == 1:
            cover_clauses.append("みなし1号")

    reg_parties = mic_registry.get("parties", frozenset()) if mic_registry else frozenset()
    reg_fund_orgs = mic_registry.get("political_fund_orgs", frozenset()) if mic_registry else frozenset()
    reg_branches = mic_registry.get("party_branches", frozenset()) if mic_registry else frozenset()
    reg_other_orgs = mic_registry.get("other_orgs", {}) if mic_registry else {}
    reg_fm_orgs = mic_registry.get("fund_mgmt_orgs", frozenset()) if mic_registry else frozenset()
    reg_diet_orgs = mic_registry.get("diet_related_orgs", {}) if mic_registry else {}

    # Prefer jurisdiction-qualified lookup when pref_code is supplied and cache supports it
    pc_norm = str(pref_code or "").strip().zfill(2) if str(pref_code or "").strip() else ""
    pref_key = f"{pc_norm}|{norm_name}" if (pc_norm and norm_name) else ""
    reg_fm_by_pref = mic_registry.get("fund_mgmt_orgs_by_pref") if mic_registry else None
    reg_diet_by_pref = mic_registry.get("diet_related_orgs_by_pref") if mic_registry else None
    use_pref_fm = bool(pref_key and reg_fm_by_pref is not None)
    use_pref_diet = bool(pref_key and reg_diet_by_pref is not None)

    if use_pref_diet:
        mic_clause = str(reg_diet_by_pref.get(pref_key, "") or "") if pref_key in reg_diet_by_pref else ""
    else:
        mic_clause = str(reg_diet_orgs.get(norm_name, "") or "") if norm_name in reg_diet_orgs else ""
    law_clause = merge_clause_strings(mic_clause, "・".join(cover_clauses))

    # 2. MECE 4-way org_category (政党 / 政党の支部 / 政治資金団体 / その他の政治団体)
    # Match reg_parties without stripping parenthetical distinguishers (prevents e.g. 日本保守党(石濱 哲信) -> 政党)
    exact_party_key = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", org_name or ""))
    if is_party_hq or (exact_party_key and exact_party_key in reg_parties):
        org_cat = "政党"
    elif norm_name and norm_name in reg_fund_orgs:
        org_cat = "政治資金団体"
    else:
        in_mic_other = bool(norm_name and norm_name in reg_other_orgs)
        if norm_name and norm_name in reg_branches:
            org_cat = "政党の支部"
        elif not in_mic_other:
            comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", org_name or ""))
            has_party_kw = any(kw in comp for _, kws in PARTY_MATCH_RULES for kw in kws)
            if cover_row and cover_row.get("is_cat_party_branch") == 1:
                org_cat = "政党の支部"
            elif has_party_kw and (comp.endswith(_BRANCH_SUFFIXES) or ("支部" in comp and not comp.endswith(("後援会", "の会")))):
                org_cat = "政党の支部"
            else:
                org_cat = "その他の政治団体"
        else:
            org_cat = "その他の政治団体"

    # 3. Orthogonal attribute: 資金管理団体 (0 or 1)
    # 政治資金規正法第19条第1項により、政党・政党の支部・政治資金団体は資金管理団体に該当しない
    if org_cat in ("政党", "政党の支部", "政治資金団体"):
        is_fm = 0
    else:
        if use_pref_fm:
            in_mic_fm = bool(pref_key in reg_fm_by_pref)
            if not in_mic_fm and pc_norm == "00":
                in_mic_fm = int((reg_other_orgs.get(norm_name) or {}).get("is_fund_mgmt", 0)) == 1
        else:
            in_mic_fm = bool(
                norm_name
                and (
                    norm_name in reg_fm_orgs
                    or int((reg_other_orgs.get(norm_name) or {}).get("is_fund_mgmt", 0)) == 1
                )
            )
        has_valid_notifier = bool(
            cover_row
            and not is_noise_fund_mgmt_notifier_name(str(cover_row.get("fund_mgmt_notifier_name") or ""))
        )
        is_fm = 1 if (in_mic_fm or (cover_row and cover_row.get("is_fund_mgmt_org") == 1) or has_valid_notifier) else 0

    # 4. Orthogonal attribute: 国会議員関係政治団体 (0 or 1)
    # 政党本部・政治資金団体は政治資金規正法第19条の7の国会議員関係政治団体には該当しない
    if org_cat in ("政党", "政治資金団体"):
        return org_cat, is_fm, 0, ""

    has_cover_diet = bool(cover_clauses) or _has_valid_cover_diet_candidate(cover_row)
    in_mic_diet = (pref_key in reg_diet_by_pref) if use_pref_diet else (norm_name in reg_diet_orgs)
    is_diet = 1 if (law_clause or in_mic_diet or has_cover_diet) else 0
    return org_cat, is_fm, is_diet, law_clause


def infer_org_category_and_clause(
    cover_row: Optional[Dict[str, Any]],
    org_name: str = "",
    has_politician_link: bool = False,
    is_party_hq: bool = False,
    mic_registry: Optional[Dict[str, Any]] = None,
    pref_code: str = "",
) -> Tuple[str, Optional[str]]:
    """Backward-compatible wrapper returning (MECE org_category, law_clause or None)."""
    cat, _is_fm, _is_diet, law_clause = infer_org_classification(
        cover_row,
        org_name=org_name,
        has_politician_link=has_politician_link,
        is_party_hq=is_party_hq,
        mic_registry=mic_registry,
        pref_code=pref_code,
    )
    return cat, (law_clause or None)


def compute_report_verified_status(summary_row: Dict[str, Any]) -> str:
    prev_co = summary_row.get("carry_over_prev")
    cur_inc = summary_row.get("income_current_year")
    tot_inc = summary_row.get("total_income")
    tot_exp = summary_row.get("total_expense")
    next_co = summary_row.get("carry_over_next")

    f2_flags = str(summary_row.get("form02_consistency_flags") or "")
    has_bad_flag = any(
        tag in f2_flags
        for tag in ("SUMMARY_INCOME_MISMATCH", "SUMMARY_CARRYOVER_MISMATCH", "SUSPICIOUS_MULTI_ZERO")
    )
    all5_present = all(v is not None for v in (prev_co, cur_inc, tot_inc, tot_exp, next_co))
    if all5_present and not has_bad_flag:
        if int(prev_co) + int(cur_inc) == int(tot_inc) and int(tot_inc) - int(tot_exp) == int(next_co):
            return "exact"
    if any(v is not None for v in (cur_inc, tot_inc, tot_exp)):
        return "partial"
    return "unverified"


def _is_edit_dist_one(a: str, b: str) -> bool:
    """編集距離が厳密に 1 かどうかを配列確保なしで高速判定する。"""
    la, lb = len(a), len(b)
    if la == lb:
        for i in range(la):
            if a[i] != b[i]:
                return a[i + 1 :] == b[i + 1 :]
        return False
    if la == lb + 1:
        for i in range(lb):
            if a[i] != b[i]:
                return a[i + 1 :] == b[i:]
        return True
    if lb == la + 1:
        for i in range(la):
            if b[i] != a[i]:
                return b[i + 1 :] == a[i:]
        return True
    return False


_VARIANT_CHAR_TABLE = str.maketrans({
    "髙": "高",
    "﨑": "崎",
    "濱": "浜",
    "濵": "浜",
    "澤": "沢",
    "邊": "辺",
    "邉": "辺",
    "齋": "斉",
    "齊": "斉",
    "斎": "斉",
    "國": "国",
    "廣": "広",
    "惠": "恵",
    "德": "徳",
    "實": "実",
    "眞": "真",
    "榮": "栄",
    "櫻": "桜",
    "龍": "竜",
    "郞": "郎",
    "條": "条",
    "奧": "奥",
    "萬": "万",
    "學": "学",
    "彌": "弥",
    "澁": "渋",
})

_LOCAL_OFFICE_RE = re.compile(
    r"(?:都道府県|県議|府議|都議|道議|市議|区議|町議|村議|市会|県会|府会|知事|市長|区長|町長|村長)"
)
_DIET_OFFICE_RE = re.compile(
    r"(?:衆議|参議|參議|衆院|参院|衆議完|参議完|衆議員|参議員)"
)


def norm_person_key(s: Optional[str]) -> str:
    t = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(s or "")))
    return t.translate(_VARIANT_CHAR_TABLE)


def _clean_candidate_ocr_noise(cand: Optional[str]) -> List[str]:
    """表紙 OCR の候補氏名末尾の枠線・記号誤読を除いたクリーン候補リストを返す。"""
    raw = unicodedata.normalize("NFKC", str(cand or "")).strip()
    comp = re.sub(r"[\s\u3000]+", "", raw)
    if not comp:
        return []
    out: List[str] = []

    def _add(v: str) -> None:
        v2 = v.strip("_")
        if v2 and len(v2) >= 2 and v2 not in out:
            out.append(v2)

    trimmed = re.sub(r"^[^\w\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff]+", "", comp)
    trimmed = re.sub(r"[^\w\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff]+$", "", trimmed)
    _add(trimmed)

    if re.search(r"[\u4e00-\u9fff][-ー]+$", comp):
        c_ichi = re.sub(r"[-ー]+$", "一", comp)
        c_ichi = re.sub(r"[^\w\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff]+", "", c_ichi)
        _add(c_ichi)

    if len(trimmed) >= 4 and re.search(r"[\u4e00-\u9fff][ノ曰ニ一・]$", trimmed):
        _add(trimmed[:-1])

    stripped = re.sub(r"[^\w\u3040-\u309f\u30a0-\u30ff\u4e00-\u9fff]+", "", comp)
    _add(stripped)
    return out


def _is_local_public_office(office_str: Optional[str]) -> bool:
    s = unicodedata.normalize("NFKC", str(office_str or "")).strip()
    if not s:
        return False
    return bool(_LOCAL_OFFICE_RE.search(s)) and not bool(_DIET_OFFICE_RE.search(s))


def _has_party_conflict(org_name: str, pol_party: str) -> bool:
    """団体名に明示政党が含まれる場合、議員所属政党と矛盾するか判定（立憲/公明->中道のみ互換）。"""
    org_party, _ = infer_party_from_text(org_name or "")
    p_party = str(pol_party or "").strip()
    if not org_party or not p_party:
        return False
    if org_party == p_party:
        return False
    if org_party in ("立憲", "公明") and p_party == "中道":
        return False
    return True


def load_soumu_index_meta_lookup(
    member_db: Optional[Dict[str, Any]],
    by_dmid: Dict[str, int],
    exact_norm_names: set,
    giin_root: Optional[str] = None,
) -> Tuple[Dict[str, Tuple[Optional[int], str]], set]:
    """総務省公式 index_meta.json（Reports/2025, 2024 優先・旧 SS20261127/SS20251128 フォールバック）から公式候補照合テーブル・非現職セットを構築する。"""
    root = giin_root or str(REPO_ROOT)
    r7_candidates = (
        os.path.join(root, "Reports", "2025", "index_meta.json"),
        os.path.join(root, "seijishikin_reports", "SS20261127", "index_meta.json"),
    )
    r6_candidates = (
        os.path.join(root, "Reports", "2024", "index_meta.json"),
        os.path.join(root, "seijishikin_reports", "SS20251128", "index_meta.json"),
    )
    r7_meta_path = next((p for p in r7_candidates if os.path.exists(p)), r7_candidates[0])
    r6_meta_path = next((p for p in r6_candidates if os.path.exists(p)), r6_candidates[0])

    by_pdf: Dict[str, Tuple[Optional[int], str]] = {}
    non_incumbent: set = set()

    for idx_path, is_r7 in ((r7_meta_path, True), (r6_meta_path, False)):
        if not os.path.exists(idx_path):
            continue
        try:
            with open(idx_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            continue
        for e in payload.get("entries") or []:
            if not isinstance(e, dict):
                continue
            fn = str(e.get("pdf_filename") or "").strip()
            ic = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(e.get("index_candidate_name") or ""))).strip()
            off = str(e.get("office_type") or "")
            h = "衆議院" if "衆議院" in off else ("参議院" if "参議院" in off else None)
            pid_resolved: Optional[int] = None
            if ic and member_db is not None:
                hit = mndb.lookup_member(ic, house=h, db=member_db, allow_furigana=False)
                if hit and str(hit.get("id") or "") in by_dmid:
                    pid_resolved = by_dmid[str(hit["id"])]
            if pid_resolved is None and ic:
                nk = norm_person_key(ic)
                if nk and nk not in exact_norm_names:
                    non_incumbent.add(re.sub(r"[\s\u3000]+", "", ic))
                    non_incumbent.add(nk)
            if is_r7:
                val = (pid_resolved, ic)
                if fn:
                    by_pdf.setdefault(fn, val)
                raw_org = str(e.get("org_name") or "").strip()
                if raw_org:
                    by_pdf.setdefault(f"2025_総務省_{raw_org}.pdf", val)
                    clean_org = re.sub(
                        r"[\s\u3000]*[\(（]\s*略字にて表記しています\s*[\)）]\s*$",
                        "",
                        strip_pdf_noise(raw_org),
                    ).strip()
                    if clean_org and clean_org != raw_org:
                        by_pdf.setdefault(f"2025_総務省_{clean_org}.pdf", val)
                src_url = str(e.get("source_url") or "").strip()
                if src_url:
                    url_fn = os.path.basename(src_url.split("?")[0].replace("\\", "/")).strip()
                    if url_fn:
                        by_pdf.setdefault(url_fn, val)

    return by_pdf, non_incumbent


def _synthesize_politician_meta_fallback(
    by_compact_name: Dict[str, Tuple[int, str]],
    kanji_keys: Optional[List[Tuple[str, int, str]]],
) -> Dict[int, Dict[str, Any]]:
    meta: Dict[int, Dict[str, Any]] = {}
    for comp, (pid, orig) in by_compact_name.items():
        nm = unicodedata.normalize("NFKC", orig or comp).strip()
        parts = nm.split()
        ent = meta.setdefault(
            pid,
            {
                "pid": pid,
                "dmid": "",
                "name": nm,
                "furigana": "",
                "house": "",
                "party": "",
                "pref_code": "",
                "surname": parts[0] if parts else "",
                "given": parts[1] if len(parts) >= 2 else "",
                "furi_full": "",
                "furi_surname": "",
                "furi_given": "",
                "aliases": set(),
                "aliases_norm": set(),
            },
        )
        if comp:
            nk_c = norm_person_key(comp)
            ent["aliases"].add(comp)
            ent["aliases"].add(nk_c)
            if nk_c:
                ent["aliases_norm"].add(nk_c)
    for kname, kpid, khouse in kanji_keys or ():
        ent = meta.setdefault(
            kpid,
            {
                "pid": kpid,
                "dmid": "",
                "name": kname,
                "furigana": "",
                "house": khouse or "",
                "party": "",
                "pref_code": "",
                "surname": "",
                "given": "",
                "furi_full": "",
                "furi_surname": "",
                "furi_given": "",
                "aliases": set(),
                "aliases_norm": set(),
            },
        )
        if khouse and not ent["house"]:
            ent["house"] = khouse
        if kname:
            nk_k = norm_person_key(kname)
            ent["aliases"].add(kname)
            ent["aliases"].add(nk_k)
            if nk_k:
                ent["aliases_norm"].add(nk_k)
    return meta


def match_member_candidates_from_cover(
    cover_row: Optional[Dict[str, Any]],
    org_name: str,
    member_db: Optional[Dict[str, Any]],
    by_dmid: Dict[str, int],
    by_compact_name: Dict[str, Tuple[int, str]],
    kanji_keys: Optional[List[Tuple[str, int, str]]] = None,
    *,
    politician_meta: Optional[Dict[int, Dict[str, Any]]] = None,
    non_incumbent_names: Optional[set] = None,
    index_meta_by_pdf: Optional[Dict[str, Tuple[Optional[int], str]]] = None,
    source_pdf_names: Sequence[str] = (),
    report_pref_code: str = "",
    norm_to_pid: Optional[Dict[str, int]] = None,
    kanji_keys_norm: Optional[List[Tuple[str, int, str]]] = None,
) -> List[Tuple[int, str, str]]:
    """
    form_01_cover・公式総務省 index_meta・団体名から関連国会議員候補
    [(politician_id, match_status, candidate_name), ...] を抽出する。
    """
    matches: List[Tuple[int, str, str]] = []
    seen_pids = set()
    pmeta = politician_meta if politician_meta is not None else _synthesize_politician_meta_fallback(by_compact_name, kanji_keys)
    non_inc = non_incumbent_names or set()
    org_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", org_name or ""))
    org_norm = norm_person_key(org_name or "")

    if norm_to_pid is None:
        norm_to_pid = {}
        for pid_k, info_k in pmeta.items():
            for nk in info_k.get("aliases_norm") or ():
                if nk and nk not in norm_to_pid:
                    norm_to_pid[nk] = pid_k
            if not info_k.get("aliases_norm"):
                for a in info_k["aliases"]:
                    nk = norm_person_key(a)
                    if nk and nk not in norm_to_pid:
                        norm_to_pid[nk] = pid_k

    if kanji_keys_norm is None and kanji_keys:
        kanji_keys_norm = [(norm_person_key(kn), kpid, khouse) for kn, kpid, khouse in kanji_keys]

    soumu_official_non_incumbent = False
    if index_meta_by_pdf and source_pdf_names:
        for fn in source_pdf_names:
            bn = os.path.basename(str(fn or "").replace("\\", "/")).strip()
            if not bn or bn not in index_meta_by_pdf:
                continue
            off_pid, ic_name = index_meta_by_pdf[bn]
            if off_pid is not None:
                if off_pid not in seen_pids:
                    seen_pids.add(off_pid)
                    matches.append((off_pid, "index_meta_exact", ic_name))
                return matches
            if ic_name:
                soumu_official_non_incumbent = True

    def _house_from_office(off: Optional[str]) -> Optional[str]:
        s = str(off or "")
        if "衆議院" in s:
            return "衆議院"
        if "参議院" in s:
            return "参議院"
        return None

    cover_field_entries: List[Tuple[str, str, Optional[str], Optional[str]]] = []
    if cover_row:
        dc_json = cover_row.get("diet_candidates_json")
        if dc_json:
            try:
                parsed = json.loads(dc_json)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict) and item.get("name"):
                            cover_field_entries.append(("dc", str(item["name"]), item.get("office"), "cover_diet_candidates_json"))
            except Exception:
                pass
        if cover_row.get("diet_candidate_name"):
            cover_field_entries.append(("dc", str(cover_row["diet_candidate_name"]), cover_row.get("diet_public_office"), "cover_diet_candidate"))
        if cover_row.get("fund_mgmt_notifier_name"):
            cover_field_entries.append(("fm", str(cover_row["fund_mgmt_notifier_name"]), cover_row.get("fund_mgmt_public_office"), "cover_fund_mgmt_notifier"))
        if cover_row.get("representative_name_raw"):
            cover_field_entries.append(("rep", str(cover_row["representative_name_raw"]), None, "cover_representative"))

    def _resolve_exact_only(cand: str, house_hint: Optional[str] = None) -> Optional[int]:
        nm = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", cand or "")).strip()
        if not nm or len(re.sub(r"\s+", "", nm)) < 2:
            return None
        if member_db is not None:
            hit = mndb.lookup_member(nm, house=house_hint, db=member_db, allow_furigana=False)
            if hit and str(hit.get("id") or "") in by_dmid:
                return by_dmid[str(hit["id"])]
        for cc in _clean_candidate_ocr_noise(cand):
            if member_db is not None:
                hit2 = mndb.lookup_member(cc, house=house_hint, db=member_db, allow_furigana=False)
                if hit2 and str(hit2.get("id") or "") in by_dmid:
                    return by_dmid[str(hit2["id"])]
            if cc in by_compact_name:
                return by_compact_name[cc][0]
            nk = norm_person_key(cc)
            if nk in norm_to_pid:
                return norm_to_pid[nk]
        return None

    def _org_contains_member_strong(pid_cand: int) -> bool:
        info = pmeta.get(pid_cand)
        if not info:
            return False
        aliases_norm_set = info.get("aliases_norm") or {norm_person_key(a) for a in info["aliases"]}
        for an in aliases_norm_set:
            if len(an) >= 3 and an in org_norm:
                return True
        ff = info.get("furi_full") or ""
        if len(ff) >= 4 and ff in org_comp:
            return True
        sur = norm_person_key(info.get("surname") or "")
        fg = info.get("furi_given") or ""
        fs = info.get("furi_surname") or ""
        if fg and len(fg) >= 2 and ((sur and sur in org_norm) or (len(fs) >= 2 and fs in org_comp)) and fg in org_comp:
            return True
        return False

    def _is_corroborated_fuzzy_match(
        pid_cand: int,
        field_tag: str,
        field_idx: int,
        cand_clean: str,
        *,
        is_anagram: bool,
    ) -> bool:
        info = pmeta.get(pid_cand)
        if not info:
            return False
        aliases_norm = info.get("aliases_norm") or {norm_person_key(a) for a in info["aliases"] if a}
        cand_norm = norm_person_key(cand_clean)
        org_confirms_strong = _org_contains_member_strong(pid_cand)

        if _has_party_conflict(org_name, info.get("party") or ""):
            return False

        sur_norm_chk = norm_person_key(info.get("surname") or "")
        furi_given_chk = str(info.get("furi_given") or "").strip()
        if sur_norm_chk and len(furi_given_chk) >= 2 and sur_norm_chk in org_norm:
            m_kana_given = re.search(
                re.escape(sur_norm_chk)
                + r"([ぁ-ん]{2,8})(?:後援会|政経|政治|を育てる|と未来|連合会|支部|の会|事務所|フォーラム)",
                org_norm,
            )
            if m_kana_given and m_kana_given.group(1) != furi_given_chk:
                return False

        if soumu_official_non_incumbent:
            return False

        is_dup_char_ocr = (
            len(cand_norm) >= 4
            and any(
                len(cand_norm) == len(a) + 1
                and any(
                    (cand_norm[:i] + cand_norm[i + 1 :]) == a and cand_norm[i] in a
                    for i in range(len(cand_norm))
                )
                for a in aliases_norm
            )
        )
        if field_tag == "rep" and not is_anagram and not org_confirms_strong and not is_dup_char_ocr:
            return False

        if cand_norm.endswith("氏") and len(cand_norm) <= 3:
            return False

        is_missing_char_substring = (
            len(cand_norm) >= 2
            and any(len(a) == len(cand_norm) + 1 and cand_norm in a for a in aliases_norm)
        )

        if (cand_clean in non_inc or cand_norm in non_inc) and cand_norm not in aliases_norm:
            if not (org_confirms_strong and is_missing_char_substring):
                return False

        if len(cand_norm) >= 3 and cand_norm in org_norm and cand_norm not in aliases_norm:
            if not org_confirms_strong:
                return False

        if is_anagram:
            return True

        other_exact_or_ana = False
        other_diff_ocr = False
        other_supplies_missing = False
        same_non_incumbent_count = 0

        for idx_o, (_otag, oval, _ooff, _ostatus) in enumerate(cover_field_entries):
            if idx_o == field_idx:
                continue
            ep = _resolve_exact_only(oval, _house_from_office(_ooff))
            if ep == pid_cand:
                other_exact_or_ana = True
                break
            for oc_raw in _clean_candidate_ocr_noise(oval):
                oc_norm = norm_person_key(oc_raw)
                if not oc_norm:
                    continue
                if any(len(a) >= 4 and len(oc_norm) == len(a) and sorted(oc_norm) == sorted(a) for a in aliases_norm):
                    other_exact_or_ana = True
                    break
                if oc_norm == cand_norm or (len(oc_norm) == len(cand_norm) and sorted(oc_norm) == sorted(cand_norm)):
                    same_non_incumbent_count += 1
                elif len(oc_norm) >= 2 and any(oc_norm in a and oc_norm not in cand_norm for a in aliases_norm):
                    other_supplies_missing = True
                elif 3 <= len(oc_norm) <= 6 and any(abs(len(oc_norm) - len(a)) <= 1 and _is_edit_dist_one(oc_norm, a) for a in aliases_norm):
                    other_diff_ocr = True
            if other_exact_or_ana:
                break

        if same_non_incumbent_count > 0 and not org_confirms_strong and not is_missing_char_substring:
            return False

        if other_exact_or_ana or other_diff_ocr or other_supplies_missing or org_confirms_strong or is_dup_char_ocr:
            return True

        given_norm = norm_person_key(info.get("given") or "")
        if given_norm and len(given_norm) >= 2 and given_norm in org_norm:
            return True

        pol_pref = str(info.get("pref_code") or "").zfill(2) if info.get("pref_code") else ""
        rep_pref = str(report_pref_code or "").zfill(2) if report_pref_code else ""
        if field_tag == "dc" and pol_pref and rep_pref and pol_pref != "00" and rep_pref != "00" and pol_pref == rep_pref:
            sur_norm = norm_person_key(info.get("surname") or "")
            if is_missing_char_substring or (sur_norm and len(sur_norm) >= 2 and (sur_norm in cand_norm or cand_norm in sur_norm)):
                return True
            if given_norm and len(given_norm) >= 2 and given_norm in cand_norm:
                return True

        if field_tag == "dc" and 0 <= field_idx < len(cover_field_entries) and same_non_incumbent_count == 0:
            foff_str = unicodedata.normalize("NFKC", str(cover_field_entries[field_idx][2] or ""))
            if _DIET_OFFICE_RE.search(foff_str) and any(
                re.search(r"[\u3040-\u309f\u30a0-\u30ff]", a) for a in aliases_norm
            ):
                return True

        return False

    def _resolve_name(
        cand: str,
        house_hint: Optional[str] = None,
        *,
        field_tag: str = "dc",
        field_idx: int = -1,
        allow_fuzzy: bool = True,
        allow_anagram: bool = False,
    ) -> Optional[int]:
        exact_pid = _resolve_exact_only(cand, house_hint=house_hint)
        if exact_pid is not None:
            return exact_pid
        if not allow_fuzzy:
            return None

        cleaned_list = _clean_candidate_ocr_noise(cand)
        if not cleaned_list:
            return None
        comp = cleaned_list[0]
        comp_norm = norm_person_key(comp)
        if not (3 <= len(comp_norm) <= 6 and re.search(r"[\u4e00-\u9fff]", comp_norm)):
            return None

        if allow_anagram and len(comp_norm) >= 4 and kanji_keys_norm:
            sorted_c = sorted(comp_norm)
            len_c = len(comp_norm)
            ana_pids = set()
            for kn, kpid, khouse in kanji_keys_norm:
                if len(kn) == len_c and sorted(kn) == sorted_c:
                    if house_hint and khouse and house_hint != khouse:
                        continue
                    ana_pids.add(kpid)
            if len(ana_pids) == 1:
                cand_pid = next(iter(ana_pids))
                if _is_corroborated_fuzzy_match(cand_pid, field_tag, field_idx, comp, is_anagram=True):
                    return cand_pid

        if kanji_keys_norm:
            dist1_pids = set()
            len_c = len(comp_norm)
            for kn, kpid, khouse in kanji_keys_norm:
                if abs(len_c - len(kn)) > 1:
                    continue
                if _is_edit_dist_one(comp_norm, kn):
                    if house_hint and khouse and house_hint != khouse:
                        continue
                    dist1_pids.add(kpid)
            if len(dist1_pids) == 1:
                cand_pid = next(iter(dist1_pids))
                if _is_corroborated_fuzzy_match(cand_pid, field_tag, field_idx, comp, is_anagram=False):
                    return cand_pid

        return None

    for idx_f, (ftag, cname, foff, mstatus) in enumerate(cover_field_entries):
        if ftag in ("dc", "fm") and _is_local_public_office(foff):
            continue
        pid = _resolve_name(
            cname,
            _house_from_office(foff),
            field_tag=ftag,
            field_idx=idx_f,
            allow_fuzzy=True,
            allow_anagram=True,
        )
        if pid is not None and pid not in seen_pids:
            seen_pids.add(pid)
            matches.append((pid, mstatus, cname))

    if not matches and org_name:
        name_hits: List[Tuple[int, int, str]] = []
        seen_hit_pids = set()
        for nk, pid_n in norm_to_pid.items():
            if len(nk) >= 3 and nk in org_norm and pid_n not in seen_hit_pids:
                orig_nm = pmeta[pid_n]["name"] if pid_n in pmeta else nk
                name_hits.append((len(nk), pid_n, orig_nm))
                seen_hit_pids.add(pid_n)
        if not name_hits and kanji_keys_norm:
            for kn_norm, kpid, _khouse in kanji_keys_norm:
                if len(kn_norm) >= 3 and kn_norm in org_norm and kpid not in seen_hit_pids:
                    orig_nm = pmeta[kpid]["name"] if kpid in pmeta else kn_norm
                    name_hits.append((len(kn_norm), kpid, orig_nm))
                    seen_hit_pids.add(kpid)
        if len(name_hits) == 1:
            _, pid, orig_name = name_hits[0]
            if pid not in seen_pids:
                seen_pids.add(pid)
                matches.append((pid, "org_name_member_match", orig_name))

    return matches


def infer_donor_type(raw_cat: Optional[str], entity_id: str, name: str) -> str:
    s = unicodedata.normalize("NFKC", str(raw_cat or "")).strip()
    if "政治団体" in s or "政党" in s:
        return "政治団体"
    if "法人" in s or "その他の団体" in s:
        return "法人その他の団体"
    if "個人" in s:
        base_t = "個人"
    elif entity_id.startswith("D"):
        base_t = "政治団体"
    elif entity_id.startswith("U") or (len(entity_id) == 13 and entity_id.isdigit()):
        base_t = "法人その他の団体"
    elif entity_id.startswith(("P", "M")):
        base_t = "個人"
    else:
        nm_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name or ""))
        if any(k in nm_comp for k in ("株式会社", "有限会社", "合同会社", "一般社団法人", "一般財団法人", "労働組合", "組合", "協議会", "協会", "(株)", "㈱")):
            base_t = "法人その他の団体"
        elif any(k in nm_comp for k in ("後援会", "支部", "政党", "政治連盟", "連盟", "政治団体")):
            base_t = "政治団体"
        else:
            base_t = "個人"

    nm_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name or ""))
    if base_t == "個人":
        if CORP_RECIPIENT_RE.search(nm_comp) or clean_name(nm_comp).extra.get("is_organization"):
            if POLITICAL_RECIPIENT_RE.search(nm_comp) or any(
                k in nm_comp for k in ("後援会", "支部", "政党", "政治団体", "連盟", "研究会", "研究所", "懇話会", "懇和会", "同友会", "部会", "みんなの会")
            ):
                return "政治団体"
            return "法人その他の団体"
        if POLITICAL_RECIPIENT_RE.search(nm_comp):
            return "政治団体"
    return base_t


def normalize_expense_category(exp_group: str, raw_cat: Optional[str]) -> str:
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(raw_cat or "")))
    if exp_group == "経常経費":
        if "人件" in s:
            return "人件費"
        if "光熱" in s or "水費" in s:
            return "光熱水費"
        if "備品" in s or "消耗品" in s:
            return "備品・消耗品費"
        return "事務所費"
    if "選挙" in s:
        return "選挙関係費"
    if "機関紙" in s or "宣伝" in s or "パーティ" in s or "事業費" in s:
        return "機関紙誌の発行その他の事業費"
    if "調査" in s or "研究" in s:
        return "調査研究費"
    if "寄附" in s or "交付金" in s:
        return "寄附・交付金"
    if "その他の経費" in s or "その他経費" in s or "の他の経費" in s:
        return "その他の経費"
    if "組織" in s:
        return "組織活動費"
    return "その他の経費" if not s else "組織活動費"


def load_entity_alias_cache(conn: sqlite3.Connection) -> Dict[str, str]:
    alias_map: Dict[str, str] = {}
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "entity_id_aliases" in tables:
        for r in conn.execute("SELECT old_entity_id, new_entity_id FROM entity_id_aliases").fetchall():
            old_id = str(r[0] or "").strip()
            new_id = str(r[1] or "").strip()
            if old_id and new_id:
                alias_map[old_id] = new_id
    if "entities" in tables:
        for r in conn.execute("SELECT entity_id, merged_into_id FROM entities WHERE COALESCE(merged_into_id, '') != ''").fetchall():
            eid = str(r[0] or "").strip()
            merged = str(r[1] or "").strip()
            if eid and merged and eid not in alias_map:
                alias_map[eid] = merged
    return alias_map


def resolve_entity_id_cached(raw_eid: str, alias_map: Dict[str, str]) -> str:
    cur = str(raw_eid or "").strip()
    if not cur:
        return ""
    seen = {cur}
    for _ in range(16):
        nxt = alias_map.get(cur)
        if not nxt or nxt in seen:
            break
        seen.add(nxt)
        cur = nxt
    return cur


POLITICIAN_4_CATEGORIES: Tuple[str, ...] = ("国会議員", "地方議会議員", "首長", "公職（種別未記載）")

_OFFICE_PAREN_RE = re.compile(r"[（(]([^）)]*)[）)]")
_OFFICE_EDGE_NOISE_RE = re.compile(r"^[\s\u3000/／、,・\.\-―一{}(\[「『<>《》\"'’‘]+|[\s\u3000/／、,・\.\-―一{}(\[」』<>《》\"'’‘]+$")
_LOCAL_CHIEF_OFFICE_RE = re.compile(r"(?:都道府県知事|知事|市長|区長|町長|村長)")
_LOCAL_ASSEMBLY_OFFICE_RE = re.compile(
    r"(?:議会議員|市会議員|区会議員|町会議員|村会議員|都議|道議|府議|県議|市議|区議|町議|村議)"
)
_DIET_HOUSE_LOWER_RE = re.compile(r"(?:衆議院|衆議完|衆議員)")
_DIET_HOUSE_UPPER_RE = re.compile(r"(?:参議院|參議院|参議完|参議員)")
_VALID_PERSON_CHARS_RE = re.compile(r"^[\u4e00-\u9fff\u3005\u30f5\u30f6\u30a1-\u30f4\u3041-\u309f\u30fc\u3006ヶヵ]+$")
_KANJI_KATA_NOISE_MID_RE = re.compile(r"[\u4e00-\u9fff][コロハニエカタチト][\u4e00-\u9fff]")


def classify_public_office(
    office_raw: Optional[str],
    *,
    is_diet_incumbent: bool = False,
    is_diet_related_org: bool = False,
    house_hint: str = "",
) -> Tuple[str, str, str, str]:
    """Return (politician_category, incumbency_status, house, clean_office_type) deterministically."""
    if is_diet_incumbent:
        h = str(house_hint or "").strip()
        if h not in ("衆議院", "参議院"):
            h = ""
        return ("国会議員", "incumbent", h, f"{h}議員" if h else "国会議員")

    raw = unicodedata.normalize("NFKC", str(office_raw or "")).replace("\r", " ").replace("\n", " ").strip()
    explicit_inc = ""
    for m in _OFFICE_PAREN_RE.finditer(raw):
        inside = re.sub(r"[\s\u3000・\.,/／]", "", m.group(1) or "")
        if "現" in inside and "候" in inside:
            explicit_inc = ""
        elif "現職" in inside or "理職" in inside:
            explicit_inc = "incumbent"
        elif "候補" in inside:
            explicit_inc = "candidate"

    no_paren = _OFFICE_PAREN_RE.sub("", raw)
    cleaned = strip_ocr_edge_symbols(no_paren)
    cleaned = _OFFICE_EDGE_NOISE_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"^公\s*職\s*の\s*(?:種\s*)?類\s*", "", cleaned).strip()
    cleaned_comp = re.sub(r"[\s\u3000]+", "", cleaned)

    # Ignore pure header noise words
    if cleaned_comp in ("", "公職種類", "公職の種類", "員", "寺", "一", "―"):
        cleaned = ""
        cleaned_comp = ""

    if _DIET_HOUSE_LOWER_RE.search(cleaned_comp):
        return ("国会議員", "candidate", "衆議院", "衆議院議員")
    if _DIET_HOUSE_UPPER_RE.search(cleaned_comp):
        return ("国会議員", "candidate", "参議院", "参議院議員")

    if cleaned_comp and _LOCAL_CHIEF_OFFICE_RE.search(cleaned_comp) and "議長" not in cleaned_comp:
        return ("首長", explicit_inc or "unknown", "", cleaned)
    if cleaned_comp and _LOCAL_ASSEMBLY_OFFICE_RE.search(cleaned_comp):
        return ("地方議会議員", explicit_inc or "unknown", "", cleaned)

    if is_diet_related_org:
        return ("国会議員", "candidate", "", "国会議員")
    return ("公職（種別未記載）", "unknown", "", "")


def validate_cover_non_incumbent_person(
    raw_name: Optional[str],
    office_raw: Optional[str],
    *,
    org_name: str,
    rep_name: str,
    is_diet_org: bool = False,
    is_fund_mgmt_org: bool = False,
) -> Optional[str]:
    """Strictly validate a Tier-2 cover-extracted non-incumbent politician name. Returns clean display name or None."""
    s_raw = unicodedata.normalize("NFKC", str(raw_name or "")).replace("\r", " ").replace("\n", " ").strip()
    if not s_raw:
        return None
    if is_noise_diet_candidate_name(s_raw) or is_noise_fund_mgmt_notifier_name(s_raw):
        return None

    # Strip edge OCR symbols and normalize internal spaces
    s_clean = re.sub(r"[\s\u3000]+", " ", strip_ocr_edge_symbols(s_raw)).strip()
    parts = [p for p in s_clean.split(" ") if p]
    if not parts:
        return None
    compact = "".join(parts)
    if not (3 <= len(compact) <= 8):
        return None
    if not _VALID_PERSON_CHARS_RE.match(compact):
        return None

    # Guard against typical OCR misreads inserting single katakana between kanji (e.g. 堀コ慎也)
    org_norm = norm_person_key(org_name or "")
    if _KANJI_KATA_NOISE_MID_RE.search(compact) and norm_person_key(compact) not in org_norm:
        return None

    cand_norm = norm_person_key(compact)
    rep_norm = norm_person_key(rep_name or "")

    # Statutory guard (政治資金規正法第19条第1項): 資金管理団体は届出者本人が代表者
    if is_fund_mgmt_org and rep_norm and len(rep_norm) >= 2:
        if cand_norm != rep_norm and not _is_edit_dist_one(cand_norm, rep_norm):
            return None

    pol_cat, _inc, _house, clean_office = classify_public_office(
        office_raw,
        is_diet_incumbent=False,
        is_diet_related_org=is_diet_org,
    )

    corroborated = False
    if rep_norm and cand_norm == rep_norm:
        corroborated = True
    elif len(cand_norm) >= 3 and cand_norm in org_norm:
        corroborated = True
    elif (
        len(parts) == 2
        and 1 <= len(parts[0]) <= 4
        and 1 <= len(parts[1]) <= 4
        and 3 <= len(compact) <= 6
        and pol_cat in ("国会議員", "地方議会議員", "首長")
        and bool(clean_office)
    ):
        corroborated = True

    if not corroborated:
        return None
    return " ".join(parts) if len(parts) == 2 else compact



