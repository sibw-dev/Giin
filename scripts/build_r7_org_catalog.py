# -*- coding: utf-8 -*-
"""
scripts/build_r7_org_catalog.py - 自治体・総務省HTMLページから令和7年 全政治団体カタログを構築

1. data/r7_pages.csv（47都道府県）および総務省 SS20261127 を HostRateLimiter 準拠で再クロールし、
   各 PDF リンクの実際の掲載サブページ情報（page_url / page_title / section_heading / link_text / parent_link_text）
   を収集してローカルキャッシュ r7_html_catalog_cache.json へ保存（OCR ゼロ）。
2. Reports/List/20251231/*.pdf（総務省公表の公式名簿 PDF・テキスト抽出のみ）を補完辞書として併用し、
   Reports/2025 全 PDF・batch.db（is_zero_activity=1）・base.db（データ化済）を名寄せ統合。
3. 複数分冊 PDF（（1/4）〜（4/4）等）をクリーンな自治体テキスト団体名で 1 政治団体へ集約し、
   base.db の `r7_org_catalog` テーブルへ格納する。
4. `--apply-org-names` 指定時、`base_reports.org_name_listed` をクリーンな自治体テキスト団体名へ
   50 件分割コミットで非破壊更新する。
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import glob
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import pypdfium2 as pdfium
import requests
from bs4 import BeautifulSoup

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.base_db import PREF_NAME_TO_CODE
from pipeline.org_matching import clean_listed_org_name
from pipeline.domain import (
    DEFAULT_HEADERS,
    DEFAULT_PAGES_CSV,
    RateLimitOrBlockedError,
    normalize_pdf_filename,
    resolve_pref_code,
    strip_pdf_noise,
)
from pipeline.ingest.build_r7_download_list import (
    DEFAULT_CRAWL_DELAY,
    EXCLUDE_LINK_TEXT_KEYWORDS,
    SOUMU_SS20261127_INDEX,
    HostRateLimiter,
    _is_pdf_anchor,
    collect_subpages_hop1_from_soup,
    fetch_kviewer_pdfs,
    fetch_soup,
    get_search_root,
    is_valid_report_pdf,
    parse_rule,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio

configure_utf8_stdio()

DEFAULT_CACHE_JSON = pf_paths.get_phase1_refresh_dir() / "r7_html_catalog_cache.json"
DEFAULT_REPORTS_2025_DIR = REPO_ROOT / "Reports" / "2025"
DEFAULT_DOWNLOAD_LIST_CSV = REPO_ROOT / "Reports" / "2025_download_list.csv"
DEFAULT_LIST_PDF_DIR = REPO_ROOT / "Reports" / "List" / "20251231"
DEFAULT_LOCAL_ERR_DIR = REPO_ROOT / "Reports" / "err"

_KUMAMOTO_INDEX_URL = "https://www.pref.kumamoto.jp/soshiki/147/282189.html"
_AKITA_HTML_NAME = "令和７年分政治資金収支報告書について（定期公表） _ 美の国あきたネット.html"
_AKITA_BASE_URL = "https://www.pref.akita.lg.jp/pages/archive/100192"
_AKITA_DIR_HEADING_MAP = (
    ("/r7seitou/", "政党の支部"),
    ("/r7sikin/", "資金管理団体"),
    ("/r7kokkaigiin/", "国会議員関係政治団体"),
    ("/r7sonota/", "その他の政治団体"),
)
_EXACT_P_HEADINGS = frozenset(
    {
        "資金管理団体",
        "その他の政治団体",
        "その他政治団体",
        "政党支部",
        "政党の支部",
        "国会議員関係政治団体",
        "政治資金団体",
    }
)

# Major party names for deterministic branch detection
_PARTY_PREFIX_RE = re.compile(
    r"^(自由民主党|自民党|立憲民主党|日本維新の会|公明党|国民民主党|日本共産党|"
    r"参政党|れいわ新選組|社会民主党|社民党|日本保守党|チームみらい|中道改革連合|"
    r"NHKから国民を守る党|みんなでつくる党|政治家女子48党|いのちの党)"
)
_PART_SUFFIX_RE = re.compile(
    r"(?:[\s_　]*[（\(【\[]\s*(?:その\s*\d+|\d+\s*[/／]\s*\d+|part\s*\d+|第\s*\d+\s*分冊)\s*[）\)】\]])+"
    r"(?:\s*[〔\[【].*?[〕\]】])*\s*$",
    re.IGNORECASE,
)
_TRAILING_META_RE = re.compile(
    r"(?:\s*[〔\[【][^〕\]】]*(?:表紙|収支|総括|収入|支出|資産|宣誓|寄附|政治活動|経常|パーティ|その\s*\d)[^〕\]】]*[〕\]】])+\s*$"
)
_GENERIC_LINK_LABELS = frozenset(
    {"pdf", "ダウンロード", "download", "報告書", "収支報告書", "ファイル", "こちら", "全文", "一括"}
)
_NON_REPORT_FILENAME_TOKENS = (
    "2honcho.pdf",
    "3nohubasyo.pdf",
)
_NON_REPORT_KEYWORDS = (
    "こちら",
    "閲覧場所",
    "記載例",
    "手引き",
    "作成要領",
)
_CATALOG_STATUS_RANK = {
    "non_report": 0,
    "zero_excluded": 1,
    "undigitized": 2,
    "digitized": 3,
}


def is_non_report_pdf(fn: str, title: str = "", url: str = "") -> bool:
    """Return True for explicit non-report guidance/location PDFs."""
    fn_low = (fn or "").lower()
    url_low = (url or "").lower()
    for tok in _NON_REPORT_FILENAME_TOKENS:
        if tok in fn_low or tok in url_low:
            return True
    combined = f"{fn or ''} {title or ''}"
    for kw in _NON_REPORT_KEYWORDS:
        if kw in combined:
            return True
    return False

R7_ORG_CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS r7_org_catalog (
    fiscal_year TEXT NOT NULL,
    org_key TEXT NOT NULL,
    pref_code TEXT NOT NULL,
    official_org_name TEXT NOT NULL,
    org_category TEXT NOT NULL,
    is_fund_management_org INTEGER NOT NULL DEFAULT 0,
    is_diet_member_related_org INTEGER NOT NULL DEFAULT 0,
    category_source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,               -- 'digitized' | 'zero_excluded' | 'undigitized' | 'non_report'
    report_uid INTEGER,
    pdf_count INTEGER NOT NULL DEFAULT 0,
    sample_pdf_name TEXT NOT NULL DEFAULT '',
    sample_pdf_url TEXT NOT NULL DEFAULT '',
    sample_page_url TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (fiscal_year, org_key)
);
"""


def clean_official_org_name(raw_text: str) -> str:
    """Clean HTML link text into a canonical organization name (preserving party/branch names)."""
    if not raw_text:
        return ""
    s = unicodedata.normalize("NFKC", str(raw_text))
    s = strip_pdf_noise(s)
    # Remove file-size parentheses e.g. (PDF:1,234KB), (1.2MB), （PDF形式 1,622キロバイト）
    s = re.sub(
        r"[（\(]\s*(?:PDF(?:形式|ファイル)?\s*[:：]?\s*)?\d[\d.,]*\s*(?:KB|MB|GB|kB|キロバイト|メガバイト|bytes?|ページ|枚|P)\s*[）\)]",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s*PDF(?:形式|ファイル)?\s*[:：]?\s*\d[\d.,]*\s*(?:KB|MB|GB|キロバイト|メガバイト)", "", s, flags=re.IGNORECASE)
    s = _TRAILING_META_RE.sub("", s)
    s = _PART_SUFFIX_RE.sub("", s)
    s = re.sub(r"\.pdf$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" \t\r\n・:：_")
    cleaned = clean_listed_org_name(s)
    if not cleaned:
        cleaned = s
    # Reject bare numeric / filename-like tokens
    if not cleaned or cleaned.lower() in _GENERIC_LINK_LABELS:
        return ""
    if re.fullmatch(r"[\d_\-\.]+", cleaned):
        return ""
    return cleaned


def normalize_org_key(name: str) -> str:
    """Normalize an org name for deduplicating multi-part PDFs and matching official lists."""
    s = unicodedata.normalize("NFKC", str(name or "")).lower()
    s = re.sub(r"[\s　・･、,。\.．\-ー―‐_（）\(\)「」『』【】\[\]〔〕]", "", s)
    return s


def _extract_page_title(soup: BeautifulSoup) -> str:
    parts: List[str] = []
    if soup.title and soup.title.string:
        parts.append(" ".join(soup.title.get_text(" ", strip=True).split()))
    h1 = soup.find("h1")
    if h1:
        ht = " ".join(h1.get_text(" ", strip=True).split())
        if ht and ht not in parts:
            parts.append(ht)
    return " / ".join(parts)


def extract_pdfs_with_context(
    soup: BeautifulSoup,
    page_url: str,
    params: Dict[str, str],
) -> List[Dict[str, str]]:
    """Extract PDF links together with page_title and nearest preceding section heading."""
    root = get_search_root(soup, params.get("area"))
    section_filter = params.get("section")
    page_title = _extract_page_title(soup)
    results: List[Dict[str, str]] = []

    current_heading = ""
    stop_collecting = False
    in_range = not (section_filter and ".." in section_filter)
    start_kw, end_kw = (section_filter.split("..", 1) if (section_filter and ".." in section_filter) else ("", ""))

    for elem in root.find_all(["h2", "h3", "h4", "h5", "caption", "dt", "p", "a"]):
        if elem.name == "p":
            # Only treat plain <p> markers (no PDF link inside) as section headings (e.g. Kumamoto 282189.html)
            if elem.find("a", href=lambda h: h and ".pdf" in h.lower()):
                continue
            ptxt = " ".join(elem.get_text(" ", strip=True).split())
            ptxt_norm = unicodedata.normalize("NFKC", ptxt)
            if not ptxt_norm:
                continue
            if ptxt_norm in _EXACT_P_HEADINGS or (
                ptxt_norm.startswith("《") and ptxt_norm.endswith("》") and len(ptxt_norm) <= 40
            ):
                current_heading = ptxt_norm[:160]
            continue
        if elem.name != "a":
            htext = " ".join(elem.get_text(" ", strip=True).split())
            if not htext:
                continue
            current_heading = htext[:160]
            if section_filter == "現存団体":
                if "解散" in htext:
                    stop_collecting = True
                elif "現存" in htext:
                    stop_collecting = False
            elif start_kw:
                if start_kw in htext:
                    in_range = True
                elif end_kw and end_kw in htext and in_range:
                    break
            continue

        if stop_collecting or not in_range or not elem.has_attr("href"):
            continue

        href = str(elem["href"]).strip()
        raw_text = " ".join(elem.get_text(" ", strip=True).split())
        if not _is_pdf_anchor(href, raw_text):
            continue
        abs_url = urllib.parse.urljoin(page_url, href).split("#")[0]
        title = raw_text or Path(urllib.parse.urlparse(abs_url).path).stem
        if not is_valid_report_pdf(title, abs_url):
            continue
        results.append(
            {
                "title": title,
                "pdf_url": abs_url,
                "page_url": page_url,
                "page_title": page_title,
                "section_heading": current_heading,
            }
        )
    return results


def _collect_subpages_with_text(
    soup: BeautifulSoup,
    entry_url: str,
    params: Dict[str, str],
) -> List[Tuple[str, str]]:
    """Collect HOP1 subpage URLs paired with their anchor text on the parent page."""
    urls = collect_subpages_hop1_from_soup(soup, entry_url, params)
    text_by_url: Dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        abs_u = urllib.parse.urljoin(entry_url, str(a["href"]).strip()).split("#")[0]
        txt = " ".join(a.get_text(" ", strip=True).split())
        if txt and abs_u not in text_by_url:
            text_by_url[abs_u] = txt
    return [(u, text_by_url.get(u, "")) for u in urls]


def _collect_soumu_with_context(
    session: requests.Session,
    limiter: HostRateLimiter,
    index_url: str = SOUMU_SS20261127_INDEX,
) -> Tuple[List[Dict[str, str]], List[str]]:
    errors: List[str] = []
    soup = fetch_soup(session, limiter, index_url)
    if soup is None:
        return [], [f"総務省一覧取得失敗: {index_url}"]

    m = re.search(r"/(SS\d{8})/", index_url)
    release_marker = f"/{m.group(1)}/" if m else "/SS20261127/"
    subpages: List[Tuple[str, str]] = []
    seen_pages: Set[str] = set()
    for a in soup.find_all("a", href=True):
        abs_url = urllib.parse.urljoin(index_url, str(a["href"])).split("#")[0]
        if release_marker in abs_url and abs_url.lower().endswith((".html", ".htm")) and abs_url != index_url:
            if abs_url not in seen_pages:
                seen_pages.add(abs_url)
                subpages.append((abs_url, " ".join(a.get_text(" ", strip=True).split())))

    cat_map = {
        "SF": "政党",
        "SL": "政党の支部",
        "SC": "資金管理団体",
        "SS": "政党・政治資金団体",
        "SO": "その他の政治団体",
        "SG": "国会議員関係政治団体",
    }
    entries: List[Dict[str, str]] = []
    for sp_url, parent_text in subpages:
        sp_soup = fetch_soup(session, limiter, sp_url, referer=index_url)
        if sp_soup is None:
            errors.append(f"総務省サブページ取得失敗: {sp_url}")
            continue
        seg = sp_url.split(release_marker, 1)[1].split("/")[0]
        src_cat = cat_map.get(seg, seg)
        for item in extract_pdfs_with_context(sp_soup, sp_url, {}):
            if release_marker in item["pdf_url"]:
                item["source"] = "総務省"
                item["source_category"] = src_cat
                item["parent_text"] = parent_text
                entries.append(item)
    return entries, errors


def _crawl_source_with_context(
    source_name: str,
    rows: List[Dict[str, str]],
    limiter: HostRateLimiter,
) -> Tuple[str, List[Dict[str, str]], List[str]]:
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    if source_name == "総務省":
        entries, errs = _collect_soumu_with_context(session, limiter)
        return source_name, entries, errs

    collected: List[Dict[str, str]] = []
    errors: List[str] = []
    for r in rows:
        src_cat = (r.get("区分") or "").strip()
        url = (r.get("URL") or "").strip()
        rule_str = (r.get("遷移ルール") or "DIRECT").strip()
        mode, params = parse_rule(rule_str)
        if mode == "SKIP" or not url.startswith("http"):
            continue
        try:
            if mode == "KVIEWER":
                pdfs, errs = fetch_kviewer_pdfs(session, limiter, url)
                errors.extend(errs)
                for p in pdfs:
                    collected.append(
                        {
                            "source": source_name,
                            "source_category": src_cat,
                            "parent_text": "",
                            "page_url": url,
                            "page_title": src_cat,
                            "section_heading": src_cat,
                            "title": p["title"],
                            "pdf_url": p["pdf_url"],
                        }
                    )
                continue

            entry_soup = fetch_soup(session, limiter, url)
            if entry_soup is None:
                errors.append(f"{source_name} ({src_cat}) ページ取得失敗: {url}")
                continue

            if mode == "HOP1":
                for p in extract_pdfs_with_context(entry_soup, url, params):
                    p["source"] = source_name
                    p["source_category"] = src_cat
                    p["parent_text"] = ""
                    collected.append(p)
                subpages = _collect_subpages_with_text(entry_soup, url, params)
                for sub_url, sub_text in subpages:
                    sub_soup = fetch_soup(session, limiter, sub_url, referer=url)
                    if sub_soup is None:
                        errors.append(f"{source_name} ({src_cat}) サブページ取得失敗: {sub_url}")
                        continue
                    sub_pdfs = extract_pdfs_with_context(
                        sub_soup,
                        sub_url,
                        {
                            "area": params.get("area"),
                            "section": params.get("section") if params.get("section") == "現存団体" else None,
                        },
                    )
                    if sub_pdfs:
                        for p in sub_pdfs:
                            p["source"] = source_name
                            p["source_category"] = src_cat
                            p["parent_text"] = sub_text
                            collected.append(p)
                    elif "pref.hokkaido.lg.jp" in sub_url:
                        leaf_pages = _collect_subpages_with_text(sub_soup, sub_url, {"area": "main"})
                        for leaf_url, leaf_text in leaf_pages:
                            leaf_soup = fetch_soup(session, limiter, leaf_url, referer=sub_url)
                            if leaf_soup is None:
                                errors.append(f"{source_name} ({src_cat}) 支所ページ取得失敗: {leaf_url}")
                                continue
                            for p in extract_pdfs_with_context(leaf_soup, leaf_url, {"area": "main"}):
                                p["source"] = source_name
                                p["source_category"] = src_cat
                                p["parent_text"] = f"{sub_text} / {leaf_text}"
                                collected.append(p)
            else:
                for p in extract_pdfs_with_context(entry_soup, url, params):
                    p["source"] = source_name
                    p["source_category"] = src_cat
                    p["parent_text"] = ""
                    collected.append(p)
        except RateLimitOrBlockedError as exc:
            errors.append(str(exc))
            break
        except Exception as exc:
            errors.append(f"{source_name} ({src_cat}) 例外: {exc}")
    return source_name, collected, errors


def classify_from_html_context(
    source_name: str,
    page_url: str,
    page_title: str,
    section_heading: str,
    parent_text: str,
    source_category: str,
    org_name: str,
) -> Tuple[str, int, int, str]:
    """Deterministically classify (org_category, is_fund, is_diet, reason) from HTML context.

    Priority order:
      1. Most specific context (section_heading + parent_text + page_url filename)
      2. page_title
      3. source_category (only when not a mixed entrance label like 全4区分)
      4. Deterministic org_name rules (branch suffix)
    """
    is_fund = 0
    is_diet = 0

    url_tail = urllib.parse.urlparse(page_url).path.lower().rsplit("/", 1)[-1]
    src_cat_norm = unicodedata.normalize("NFKC", source_category or "")
    is_mixed_src = any(
        k in src_cat_norm for k in ("全4区分", "全区分", "混在", "入口", "国会議員関係・", "・資金管理")
    )

    # Handle explicit nested category strings first (e.g. Shizuoka: 国会議員関係政治団体（その他の政治団体）,
    # 政党の支部（国会議員関係政治団体を除く。）【公明党】)
    for label_src, txt in (
        ("html_heading", section_heading),
        ("html_parent", parent_text),
        ("html_title", page_title),
    ):
        t = unicodedata.normalize("NFKC", txt or "")
        tc = re.sub(r"\s+", "", t)
        if not tc:
            continue
        if "政党以外" in tc:
            d_flag = 1 if ("国会議員関係" in tc and "除く" not in tc) else 0
            f_flag = 1 if ("資金管理" in tc and "除く" not in tc) else 0
            return "その他の政治団体", f_flag, d_flag, f"{label_src}_non_party"
        if "国会議員関係" in tc and "除く" not in tc:
            if "(その他の政治団体)" in tc or "(その他)" in tc:
                return "その他の政治団体", 0, 1, f"{label_src}_diet_other"
            if "(資金管理団体)" in tc:
                return "その他の政治団体", 1, 1, f"{label_src}_diet_fund"
            if "(政党の支部)" in tc or "(政党支部)" in tc or "(支部)" in tc:
                return "政党の支部", 0, 1, f"{label_src}_diet_branch"
        if "国会議員関係政治団体(政党の支部を除く" in tc:
            return "その他の政治団体", 0, 1, f"{label_src}_diet_non_branch"
        if "政党の支部(国会議員関係" in tc and "除く" in tc:
            return "政党の支部", 0, 0, f"{label_src}_non_diet_branch"
        if "資金管理団体(国会議員関係" in tc and "除く" in tc:
            return "その他の政治団体", 1, 0, f"{label_src}_non_diet_fund"
        if "その他の政治団体(国会議員関係" in tc and "除く" in tc:
            return "その他の政治団体", 0, 0, f"{label_src}_non_diet_other"
        if "資金管理団体以外" in tc:
            return "その他の政治団体", 0, is_diet, f"{label_src}_non_fund"

    # Attribute flags ONLY from non-mixed individual labels or URL filename segments
    for txt in (section_heading, parent_text, page_title):
        tc = re.sub(r"\s+", "", unicodedata.normalize("NFKC", txt or ""))
        if not tc or "除く" in tc or any(m in tc for m in ("全4区分", "全区分", "・資金管理")):
            continue
        if "資金管理団体" in tc and "その他の政治団体" not in tc:
            is_fund = 1
        if "国会議員関係" in tc:
            is_diet = 1
    if "shikin" in url_tail or "/sc/" in page_url.lower():
        is_fund = 1
    if "kokkai" in url_tail or "/sg/" in page_url.lower():
        is_diet = 1
    if not is_mixed_src:
        if "資金管理" in src_cat_norm:
            is_fund = 1
        if "国会議員関係" in src_cat_norm:
            is_diet = 1

    # Soumu deterministic URL segments (/SF/=政党, /SL/=政党の支部, /SO/SC/=その他・資金管理, /SS/=その他/政治資金団体/政党)
    if source_name == "総務省":
        p_low = page_url.lower()
        if "/sf/" in p_low:
            return "政党", is_fund, is_diet, "html_soumu_sf"
        if "/sl/" in p_low:
            return "政党の支部", is_fund, is_diet, "html_soumu_sl"
        if "/so/" in p_low or "/sc/" in p_low:
            return "その他の政治団体", is_fund, is_diet, "html_soumu_so_sc"
        if "/ss/" in p_low:
            if "国民政治協会" in org_name or "国民改革懇話会" in org_name or "政治資金団体" in (section_heading or ""):
                return "政治資金団体", is_fund, is_diet, "html_soumu_ss_fund"
            return "その他の政治団体", is_fund, is_diet, "html_soumu_ss_other"

    # Explicit section/parent/title classification (strongest on prefecture subpages like Osaka)
    for label_src, txt in (
        ("html_heading", section_heading),
        ("html_parent", parent_text),
        ("html_title", page_title),
    ):
        t = unicodedata.normalize("NFKC", txt or "")
        tc = re.sub(r"\s+", "", t)
        if not tc:
            continue
        # Skip mixed titles listing multiple categories together
        hit_count = sum(
            [
                "その他の政治団体" in tc or "その他政治団体" in tc,
                "政党の支部" in tc or "政党支部" in tc or bool(re.search(r"^(自由民主党|立憲民主党|公明党|日本維新の会|国民民主党|日本共産党|参政党|社会民主党|れいわ新選組|日本保守党|チームみらい)", tc)),
                "資金管理団体" in tc,
                "国会議員関係" in tc,
                "政治資金団体" in tc,
            ]
        )
        if hit_count >= 2:
            continue
        if "政治資金団体" in tc and "以外" not in tc:
            return "政治資金団体", is_fund, is_diet, label_src
        if "その他の政治団体" in tc or "その他政治団体" in tc or "その他団体" in tc or ("その他" in tc and "政党" not in tc and "支部" not in tc):
            return "その他の政治団体", is_fund, is_diet, label_src
        if "政党の支部" in tc or "政党支部" in tc or ("支部" in tc and "支所" not in tc and "以外" not in tc):
            return "政党の支部", is_fund, is_diet, label_src
        if "資金管理団体" in tc and "以外" not in tc:
            return "その他の政治団体", 1, is_diet, label_src
        if _PARTY_PREFIX_RE.match(tc) and "以外" not in tc:
            return "政党の支部", is_fund, is_diet, f"{label_src}_party"

    # URL filename clues (e.g. Osaka r7sonota.html / r7shikin.html / r7kokkai.html / jiyuuminnsyu.html)
    if re.search(r"sonota|sonot|other", url_tail):
        return "その他の政治団体", is_fund, is_diet, "html_url_sonota"
    if re.search(r"shikin|sikinkanri|shikin_kanri", url_tail):
        return "その他の政治団体", 1, is_diet, "html_url_shikin"
    if re.search(r"shibu|sibu|seito|seitou|jiyuu|jimin|rikken|rikkenn|komei|koumei|ishin|kokumin|kyousan|kyosan|sansei|syamin|shamin|reiwa|hoshu|hosyu|mirai", url_tail):
        return "政党の支部", is_fund, is_diet, "html_url_branch"

    # Non-mixed source_urls.category fallback
    if not is_mixed_src and src_cat_norm:
        if "政治資金団体" in src_cat_norm:
            return "政治資金団体", is_fund, is_diet, "source_category"
        if "その他の政治団体" in src_cat_norm or "その他政治団体" in src_cat_norm:
            return "その他の政治団体", is_fund, is_diet, "source_category"
        if "政党の支部" in src_cat_norm or "政党支部" in src_cat_norm:
            return "政党の支部", is_fund, is_diet, "source_category"
        if "資金管理団体" in src_cat_norm:
            return "その他の政治団体", 1, is_diet, "source_category"

    # Deterministic org-name branch pattern (never guesses non-branch orgs)
    norm_org = unicodedata.normalize("NFKC", org_name or "")
    if _PARTY_PREFIX_RE.match(norm_org) and ("支部" in norm_org or "委員会" in norm_org):
        return "政党の支部", is_fund, is_diet, "org_name_party_branch"

    # Dedicated diet-member-related page/section (e.g. Akita R7kokkaigiin, Hokkaido, Kanagawa, Saitama)
    if is_diet == 1:
        if _PARTY_PREFIX_RE.match(norm_org):
            return "政党の支部", is_fund, 1, "html_diet_branch"
        return "その他の政治団体", is_fund, 1, "html_diet_other"

    return "未判定", is_fund, is_diet, "unresolved"


def load_official_list_sets(list_dir: Path = DEFAULT_LIST_PDF_DIR) -> Dict[str, Set[str]]:
    """Extract normalized org names from Soumu official list PDFs (text-only via pypdfium2)."""
    sets: Dict[str, Set[str]] = {
        "政党": set(),
        "政治資金団体": set(),
        "政党の支部": set(),
        "資金管理団体": set(),
        "国会議員関係政治団体": set(),
        "その他の政治団体": set(),
    }
    if not list_dir.is_dir():
        return sets

    def _extract_pdf_text(path: Path) -> str:
        chunks: List[str] = []
        doc = pdfium.PdfDocument(str(path))
        try:
            for i in range(len(doc)):
                tp = doc[i].get_textpage()
                try:
                    chunks.append(tp.get_text_bounded())
                finally:
                    tp.close()
        finally:
            doc.close()
        return "\n".join(chunks)

    file_map = {
        "政党.pdf": "政党",
        "政治資金団体.pdf": "政治資金団体",
        "政党の支部.pdf": "政党の支部",
        "資金管理団体.pdf": "資金管理団体",
        "国会議員関係_政治団体（総務省）.pdf": "国会議員関係政治団体",
        "国会議員関係_政治団体（都道府県）.pdf": "国会議員関係政治団体",
        "国会議員関係_資金管理団体.pdf": "国会議員関係政治団体",
        "その他の政治団体.pdf": "その他の政治団体",
    }
    for fn, key in file_map.items():
        fp = list_dir / fn
        if not fp.is_file():
            continue
        raw = _extract_pdf_text(fp)
        for line in raw.splitlines():
            t = unicodedata.normalize("NFKC", line).strip()
            if not t or t.startswith(("■", "※", "【", "名", "氏", "政治団体")):
                continue
            # First whitespace-separated token in Soumu tables is usually org name (or politician name in 資金管理/国会議員)
            toks = re.split(r"\s+", t)
            if key in ("資金管理団体", "国会議員関係政治団体"):
                for tok in toks[1:5]:
                    if len(tok) >= 3 and tok not in ("衆議院議員", "参議院議員", "知事", "市長", "区長"):
                        nk = normalize_org_key(tok)
                        if len(nk) >= 3:
                            sets[key].add(nk)
                            break
            else:
                if toks and len(toks[0]) >= 2:
                    sets[key].add(normalize_org_key(toks[0]))
        if fn == "国会議員関係_資金管理団体.pdf":
            sets["資金管理団体"].update(sets[key])
    return sets


def crawl_all_html_catalog(
    cache_path: Path = DEFAULT_CACHE_JSON,
    pages_csv: Path = Path(DEFAULT_PAGES_CSV),
    delay: float = DEFAULT_CRAWL_DELAY,
    max_workers: int = 8,
    prefs: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Crawl MIC + 47 prefectures (or selected --prefs) HTML pages politely and save JSON cache."""
    groups: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    with open(pages_csv, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            pref = (row.get("都道府県") or "").strip()
            if pref:
                groups[pref].append(row)

    limiter = HostRateLimiter(delay=delay)
    all_entries: List[Dict[str, str]] = []
    all_errors: List[str] = []
    source_stats: Dict[str, int] = {}

    tasks = [("総務省", [])] + sorted(groups.items(), key=lambda kv: kv[0])
    if prefs:
        norm_prefs = {p.strip() for p in prefs if p.strip()}
        tasks = [(n, r) for n, r in tasks if n in norm_prefs]
        if cache_path.is_file():
            existing_cache = json.loads(cache_path.read_text(encoding="utf-8"))
            all_entries = [e for e in (existing_cache.get("entries") or []) if e.get("source") not in norm_prefs]
            all_errors = [
                er for er in (existing_cache.get("errors") or [])
                if not any(er.startswith(f"{p} ") or er.startswith(f"{p}:") for p in norm_prefs)
            ]
            source_stats = {
                k: v for k, v in (existing_cache.get("source_stats") or {}).items()
                if k not in norm_prefs
            }
            print(f"[CRAWL] Incremental mode for prefs={sorted(norm_prefs)} (preserved {len(all_entries):,} existing entries)")
    print(f"[CRAWL] Start crawling {len(tasks)} jurisdictions (delay={delay}s, max_workers={max_workers})...")
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(_crawl_source_with_context, name, rows, limiter): name for name, rows in tasks}
        for idx, fut in enumerate(as_completed(futs), start=1):
            src_name = futs[fut]
            try:
                name, entries, errs = fut.result()
                all_entries.extend(entries)
                all_errors.extend(errs)
                source_stats[name] = len(entries)
                err_tag = f" (errs={len(errs)})" if errs else ""
                print(f"  [{idx:2d}/{len(tasks)}] {name}: {len(entries):5d} PDFs{err_tag}")
            except Exception as exc:
                all_errors.append(f"{src_name}: fatal {exc}")
                print(f"  [{idx:2d}/{len(tasks)}] {src_name}: ERROR {exc}", file=sys.stderr)

    payload = {
        "entry_count": len(all_entries),
        "error_count": len(all_errors),
        "errors": all_errors[:200],
        "source_stats": source_stats,
        "entries": all_entries,
    }
    atomic_write_json(str(cache_path), payload)
    print(f"[CRAWL] Saved cache: {cache_path} (entries={len(all_entries):,}, errors={len(all_errors)})")
    return payload


def parse_akita_local_html(html_path: Path, base_url: str = _AKITA_BASE_URL) -> List[Dict[str, str]]:
    """Parse locally saved Akita HTML page into catalog entries (excluding R7syusi overview PDFs)."""
    soup = BeautifulSoup(html_path.read_bytes(), "html.parser")
    page_title = _extract_page_title(soup)
    entries: List[Dict[str, str]] = []
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        raw_text = " ".join(a.get_text(" ", strip=True).split())
        if not _is_pdf_anchor(href, raw_text):
            continue
        abs_url = urllib.parse.urljoin(base_url, href).split("#")[0]
        low_url = abs_url.lower()
        if "/r7syusi/" in low_url:
            continue
        heading = ""
        for marker, label in _AKITA_DIR_HEADING_MAP:
            if marker in low_url:
                heading = label
                break
        if not heading:
            continue
        title = raw_text or Path(urllib.parse.urlparse(abs_url).path).stem
        if not is_valid_report_pdf(title, abs_url):
            continue
        entries.append(
            {
                "title": title,
                "pdf_url": abs_url,
                "page_url": base_url,
                "page_title": page_title,
                "section_heading": heading,
                "source": "秋田県",
                "source_category": heading,
                "parent_text": "",
            }
        )
    return entries


def parse_tottori_local_html_dir(err_dir: Path) -> List[Dict[str, str]]:
    """Parse locally saved Tottori subpages (330*.htm) into catalog entries."""
    entries: List[Dict[str, str]] = []
    for fp in sorted(err_dir.glob("330*.htm")):
        soup = BeautifulSoup(fp.read_bytes(), "html.parser")
        page_url = f"https://www.pref.tottori.lg.jp/{fp.name}"
        for item in extract_pdfs_with_context(soup, page_url, {}):
            item["source"] = "鳥取県"
            item["source_category"] = item.get("page_title") or ""
            item["parent_text"] = ""
            entries.append(item)
    return entries


def refresh_kumamoto_cache_entries(url: str = _KUMAMOTO_INDEX_URL) -> List[Dict[str, str]]:
    """Fetch the single Kumamoto index page once and re-extract PDFs with <p> section markers."""
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    limiter = HostRateLimiter(delay=DEFAULT_CRAWL_DELAY)
    soup = fetch_soup(session, limiter, url)
    if soup is None:
        raise RuntimeError(f"Failed to fetch Kumamoto page: {url}")
    items = extract_pdfs_with_context(soup, url, {})
    for item in items:
        item["source"] = "熊本県"
        item["source_category"] = "全4区分（政党・国会議員・資金管理・その他）"
        item["parent_text"] = ""
    return items


def ingest_local_err_html(
    cache_path: Path,
    err_dir: Path,
    refresh_kumamoto: bool = False,
) -> Dict[str, Any]:
    """Patch r7_html_catalog_cache.json with local Akita/Tottori HTML (and optional single Kumamoto refresh)."""
    if not cache_path.is_file():
        raise FileNotFoundError(f"HTML catalog cache not found: {cache_path}")
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    entries: List[Dict[str, str]] = list(cache.get("entries") or [])
    errors: List[str] = list(cache.get("errors") or [])
    source_stats: Dict[str, int] = dict(cache.get("source_stats") or {})

    replaced_sources: List[str] = []
    akita_path = err_dir / _AKITA_HTML_NAME
    if akita_path.is_file():
        akita_entries = parse_akita_local_html(akita_path)
        entries = [e for e in entries if e.get("source") != "秋田県"] + akita_entries
        source_stats["秋田県"] = len(akita_entries)
        errors = [er for er in errors if not er.startswith("秋田県 ")]
        replaced_sources.append(f"秋田県={len(akita_entries)}")
        print(f"[LOCAL-ERR] Replaced 秋田県 with {len(akita_entries)} entries from {akita_path.name}")

    tottori_files = sorted(err_dir.glob("330*.htm"))
    if tottori_files:
        tottori_entries = parse_tottori_local_html_dir(err_dir)
        entries = [e for e in entries if e.get("source") != "鳥取県"] + tottori_entries
        source_stats["鳥取県"] = len(tottori_entries)
        errors = [er for er in errors if not er.startswith("鳥取県 ")]
        replaced_sources.append(f"鳥取県={len(tottori_entries)}")
        print(f"[LOCAL-ERR] Replaced 鳥取県 with {len(tottori_entries)} entries from {len(tottori_files)} local .htm files")

    if refresh_kumamoto:
        kuma_entries = refresh_kumamoto_cache_entries()
        entries = [e for e in entries if e.get("source") != "熊本県"] + kuma_entries
        source_stats["熊本県"] = len(kuma_entries)
        errors = [er for er in errors if not er.startswith("熊本県 ")]
        replaced_sources.append(f"熊本県={len(kuma_entries)}")
        print(f"[LOCAL-ERR] Refreshed 熊本県 with {len(kuma_entries)} entries from {_KUMAMOTO_INDEX_URL}")

    payload = {
        "entry_count": len(entries),
        "error_count": len(errors),
        "errors": errors,
        "source_stats": source_stats,
        "entries": entries,
    }
    atomic_write_json(str(cache_path), payload)
    print(f"[LOCAL-ERR] Updated cache: {cache_path} (entries={len(entries):,}, errors={len(errors)}, patched={', '.join(replaced_sources)})")
    return payload


def _pref_code_for_source(src: str) -> str:
    s = (src or "").strip()
    if s == "総務省":
        return "00"
    if s in PREF_NAME_TO_CODE:
        return PREF_NAME_TO_CODE[s]
    return resolve_pref_code(s) or "00"


def _load_batch_cover_categories(batch_conn: sqlite3.Connection) -> Dict[str, Tuple[str, int, int]]:
    """Read resolved page-1 MECE category and orthogonal flags from batch.db page_jobs."""
    out: Dict[str, Tuple[str, int, int]] = {}
    for fp, sj in batch_conn.execute(
        """
        SELECT pf.file_path, pj.structured_json
        FROM pdf_files pf
        JOIN page_jobs pj ON pj.file_id = pf.file_id
        WHERE pj.detected_form_no = 1
          AND pj.structured_json IS NOT NULL
          AND pj.structured_json != ''
        """
    ).fetchall():
        fn = os.path.basename(str(fp or ""))
        if not fn:
            continue
        try:
            obj = json.loads(str(sj))
        except Exception:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("form_01_cover"), dict):
            obj = obj["form_01_cover"]
        elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
            obj = obj[0]
        if not isinstance(obj, dict):
            continue
        cat = ""
        if obj.get("is_cat_party") == 1:
            cat = "政党"
        elif obj.get("is_cat_party_branch") == 1:
            cat = "政党の支部"
        elif obj.get("is_cat_fund_org") == 1:
            cat = "政治資金団体"
        elif obj.get("is_cat_other") == 1 or obj.get("is_cat_other_branch") == 1 or obj.get("is_cat_law18_2") == 1:
            cat = "その他の政治団体"
        if not cat:
            continue
        is_fund = 1 if obj.get("is_fund_mgmt_org") == 1 else 0
        is_diet = 1 if (
            obj.get("is_diet_member_related_org") == 1
            or any(obj.get(k) == 1 for k in ("is_diet_clause_1", "is_diet_clause_2", "is_diet_clause_3", "is_diet_deemed"))
        ) else 0
        out[fn] = (cat, is_fund, is_diet)
    return out


def _load_non_r7_pdf_filenames(conn: sqlite3.Connection) -> Set[str]:
    """Return PDF basenames linked to non-R7 base_reports so prior-year files are skipped."""
    non_r7_fns: Set[str] = set()
    for (nr7_fp,) in conn.execute(
        """
        SELECT pf.file_path
        FROM pdf_files pf
        JOIN base_reports br ON br.report_uid = pf.report_uid
        WHERE br.fiscal_year != 'R7'
        """
    ).fetchall():
        nr7_fn = os.path.basename(str(nr7_fp or ""))
        if nr7_fn:
            non_r7_fns.add(nr7_fn)
    return non_r7_fns


def build_and_save_catalog(
    cache_path: Path = DEFAULT_CACHE_JSON,
    apply_org_names: bool = False,
    prefs: Optional[Set[str]] = None,
    base_db_path: Optional[Path] = None,
    reports_dir: Optional[Path] = None,
    batch_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Combine HTML catalog cache + Reports/2025 + download_list + official lists + batch.db + base.db.

    Always preserves `category_source = 'dissolution_r7'` rows in r7_org_catalog.
    When `prefs` is provided, only rows for those prefectures (excluding dissolution_r7) are rebuilt.
    """
    if not cache_path.is_file():
        raise FileNotFoundError(f"HTML catalog cache not found: {cache_path}. Run with --crawl first.")

    target_pref_codes: Optional[Set[str]] = None
    if prefs:
        target_pref_codes = {_pref_code_for_source(p) for p in prefs if p.strip()}
        print(f"[BUILD] Incremental catalog rebuild for prefs={sorted(prefs)} codes={sorted(target_pref_codes)}")

    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    html_entries: List[Dict[str, str]] = cache.get("entries") or []

    # Index HTML entries by pdf_url AND by (pref_code, normalized_title)
    html_by_url: Dict[str, Dict[str, str]] = {}
    html_by_pref_title: Dict[Tuple[str, str], Dict[str, str]] = {}
    for e in html_entries:
        u = (e.get("pdf_url") or "").strip()
        src = (e.get("source") or "").strip()
        pc = _pref_code_for_source(src)
        if u and u not in html_by_url:
            html_by_url[u] = e
        nt = normalize_org_key(clean_official_org_name(e.get("title") or ""))
        if nt and (pc, nt) not in html_by_pref_title:
            html_by_pref_title[(pc, nt)] = e

    # Index download_list.csv: basename -> (url, source, category, title)
    dl_by_filename: Dict[str, Dict[str, str]] = {}
    if DEFAULT_DOWNLOAD_LIST_CSV.is_file():
        with open(DEFAULT_DOWNLOAD_LIST_CSV, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                fn = (row.get("保存ファイル名") or "").strip()
                if fn:
                    dl_by_filename[fn] = {
                        "url": (row.get("ダウンロードURL") or "").strip(),
                        "source": (row.get("データソース") or "").strip(),
                        "category": (row.get("区分") or "").strip(),
                        "title": (row.get("政治団体名/リンク名") or "").strip(),
                    }

    # Load official list PDFs (text-only)
    official_sets = load_official_list_sets(DEFAULT_LIST_PDF_DIR)

    # Load batch.db pdf_files (basename -> is_zero_activity), page_jobs form coverage stats, and page-1 cover categories
    batch_db = batch_db_path or pf_paths.get_default_batch_db()
    batch_zero_by_fn: Dict[str, int] = {}
    batch_form_stats_by_fn: Dict[str, Tuple[bool, bool]] = {}
    batch_cover_by_fn: Dict[str, Tuple[str, int, int]] = {}
    if Path(batch_db).is_file():
        cb = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
        try:
            for fp, is_z in cb.execute("SELECT file_path, is_zero_activity FROM pdf_files").fetchall():
                fn = os.path.basename(str(fp or ""))
                if fn:
                    batch_zero_by_fn[fn] = int(is_z or 0)
            for fp, form_cnt, total_cnt, not_done_cnt in cb.execute(
                """
                SELECT
                    pf.file_path,
                    SUM(CASE WHEN pj.detected_form_no BETWEEN 1 AND 20 THEN 1 ELSE 0 END) AS form_cnt,
                    COUNT(pj.job_id) AS total_cnt,
                    SUM(CASE WHEN pj.status != 'done' THEN 1 ELSE 0 END) AS not_done_cnt
                FROM pdf_files pf
                JOIN page_jobs pj ON pj.file_id = pf.file_id
                GROUP BY pf.file_id, pf.file_path
                """
            ).fetchall():
                fn = os.path.basename(str(fp or ""))
                if fn:
                    has_report_form = int(form_cnt or 0) > 0
                    all_done = int(total_cnt or 0) > 0 and int(not_done_cnt or 0) == 0
                    batch_form_stats_by_fn[fn] = (has_report_form, all_done)
            batch_cover_by_fn = _load_batch_cover_categories(cb)
        finally:
            cb.close()

    # Load base.db digitized reports + core orgs + pdf_files
    base_db = base_db_path or pf_paths.get_default_base_db()
    cbase = sqlite3.connect(str(base_db), timeout=30.0)
    cbase.row_factory = sqlite3.Row
    try:
        pref_rows = cbase.execute("SELECT pref_code, pref_name FROM core_prefectures").fetchall()
        pref_name_to_code = {str(r["pref_name"]): str(r["pref_code"]) for r in pref_rows}

        base_by_fn: Dict[str, Dict[str, Any]] = {}
        non_r7_fns: Set[str] = _load_non_r7_pdf_filenames(cbase)
        report_meta_by_uid: Dict[int, Dict[str, Any]] = {}
        for r in cbase.execute(
            """
            SELECT
                pf.file_path,
                pf.source_pdf_url,
                br.report_uid,
                br.pref_code,
                br.org_name_listed,
                COALESCE(cr.org_entity_id, br.org_entity_id) AS org_entity_id,
                co.pref_code AS co_pref_code,
                co.org_name,
                co.org_category,
                co.is_fund_management_org,
                co.is_diet_member_related_org,
                cr.income_current_year,
                cr.total_expense,
                cr.dues_amount,
                cr.donation_individual,
                cr.donation_corp,
                cr.donation_political_org,
                cr.donation_anonymous,
                cr.business_income_total,
                cr.loan_income_total,
                cr.grant_income_total,
                cr.other_income_total,
                cr.ordinary_expense_total,
                cr.political_expense_total
            FROM pdf_files pf
            JOIN base_reports br ON br.report_uid = pf.report_uid
            LEFT JOIN core_reports cr ON cr.report_uid = br.report_uid
            LEFT JOIN core_organizations co ON co.entity_id = COALESCE(cr.org_entity_id, br.org_entity_id)
            WHERE br.fiscal_year = 'R7'
            """
        ).fetchall():
            uid = int(r["report_uid"])
            fn = os.path.basename(str(r["file_path"] or ""))
            inc_sum = sum(
                int(r[col] or 0)
                for col in (
                    "dues_amount",
                    "donation_individual",
                    "donation_corp",
                    "donation_political_org",
                    "donation_anonymous",
                    "business_income_total",
                    "loan_income_total",
                    "grant_income_total",
                    "other_income_total",
                )
            )
            exp_sum = int(r["ordinary_expense_total"] or 0) + int(r["political_expense_total"] or 0)
            is_adj = (
                abs(int(r["income_current_year"] or 0) - inc_sum) > 0
                or abs(int(r["total_expense"] or 0) - exp_sum) > 0
            )
            info = {
                "report_uid": uid,
                "pref_code": str(r["pref_code"] or "00").zfill(2),
                "org_name_listed": str(r["org_name_listed"] or "").strip(),
                "org_name": str(r["org_name"] or "").strip(),
                "org_entity_id": str(r["org_entity_id"] or "").strip(),
                "co_pref_code": str(r["co_pref_code"] or r["pref_code"] or "00").zfill(2),
                "org_category": str(r["org_category"] or "").strip() or "その他の政治団体",
                "is_fund": int(r["is_fund_management_org"] or 0),
                "is_diet": int(r["is_diet_member_related_org"] or 0),
                "is_adjusting": is_adj,
                "source_pdf_url": str(r["source_pdf_url"] or "").strip(),
            }
            if fn:
                base_by_fn[fn] = info
            report_meta_by_uid[uid] = info

        # Walk Reports/2025 PDFs and resolve HTML context + status + clean org name
        groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
        report_name_updates: List[Tuple[str, int]] = []
        seen_uids_for_update: Set[int] = set()
        reason_stats: Counter = Counter()

        disk_files: List[Tuple[str, str]] = []
        walk_dir = reports_dir or DEFAULT_REPORTS_2025_DIR
        for dp, _dns, fns in os.walk(walk_dir):
            for fn in sorted(fns):
                if fn.lower().endswith(".pdf"):
                    disk_files.append((fn, os.path.join(dp, fn)))

        for fn, _full_path in disk_files:
            if fn in non_r7_fns:
                reason_stats["skipped_non_r7_fiscal_year"] += 1
                continue
            m_pref = re.match(r"^2025_([^_]+)_(.+)\.pdf$", fn, flags=re.IGNORECASE)
            raw_pref = m_pref.group(1) if m_pref else "総務省"
            raw_fn_org = m_pref.group(2) if m_pref else Path(fn).stem
            pref_code = "00" if raw_pref == "総務省" else pref_name_to_code.get(raw_pref, _pref_code_for_source(raw_pref))
            if target_pref_codes is not None and pref_code not in target_pref_codes:
                continue
            source_name = "総務省" if pref_code == "00" else raw_pref

            dl = dl_by_filename.get(fn) or {}
            pdf_url = dl.get("url") or (base_by_fn.get(fn, {}).get("source_pdf_url") or "")
            html_entry = html_by_url.get(pdf_url) if pdf_url else None
            if html_entry is None:
                nt_fn = normalize_org_key(clean_official_org_name(dl.get("title") or raw_fn_org))
                if nt_fn:
                    html_entry = html_by_pref_title.get((pref_code, nt_fn))

            raw_html_title = (html_entry or {}).get("title") or dl.get("title") or raw_fn_org
            clean_name = clean_official_org_name(raw_html_title) or clean_official_org_name(raw_fn_org) or raw_fn_org
            base_info = base_by_fn.get(fn)

            # Classify via HTML context
            html_cat, html_fund, html_diet, html_reason = classify_from_html_context(
                source_name=source_name,
                page_url=(html_entry or {}).get("page_url") or "",
                page_title=(html_entry or {}).get("page_title") or "",
                section_heading=(html_entry or {}).get("section_heading") or "",
                parent_text=(html_entry or {}).get("parent_text") or "",
                source_category=(html_entry or {}).get("source_category") or dl.get("category") or "",
                org_name=clean_name,
            )

            # Supplement with official Soumu list PDFs (text-only)
            norm_k = normalize_org_key(clean_name)
            if html_cat == "未判定" and norm_k:
                for list_cat in ("政党", "政治資金団体", "政党の支部", "その他の政治団体"):
                    if norm_k in official_sets[list_cat]:
                        html_cat = list_cat
                        html_reason = f"official_list_{list_cat}"
                        break
            if norm_k in official_sets["資金管理団体"]:
                html_fund = 1
            if norm_k in official_sets["国会議員関係政治団体"]:
                html_diet = 1

            # Supplement with batch.db page-1 cover checkbox classification (e.g., zero_excluded orgs)
            cov_info = batch_cover_by_fn.get(fn)
            if cov_info is not None:
                cov_cat, cov_fund, cov_diet = cov_info
                if html_cat == "未判定":
                    html_cat = cov_cat
                    html_reason = "batch_cover_f1"
                html_fund = max(html_fund, cov_fund)
                html_diet = max(html_diet, cov_diet)

            # Determine org grouping key: digitized reports group strictly by canonical core org_entity_id
            if base_info:
                gkey_id = base_info["org_entity_id"] or f"R{base_info['report_uid']}"
                group_key = (base_info["co_pref_code"], f"D:{gkey_id}")
                st_flag = "digitized"
                if (
                    html_entry
                    and clean_name
                    and base_info["report_uid"] not in seen_uids_for_update
                    and clean_name != base_info["org_name_listed"]
                ):
                    seen_uids_for_update.add(base_info["report_uid"])
                    report_name_updates.append((clean_name, base_info["report_uid"]))
            else:
                group_key = (pref_code, f"U:{norm_k or normalize_org_key(fn)}")
                if is_non_report_pdf(fn, raw_html_title, pdf_url):
                    st_flag = "non_report"
                elif batch_zero_by_fn.get(fn) == 1 and batch_form_stats_by_fn.get(fn, (True, False))[0]:
                    st_flag = "zero_excluded"
                elif batch_form_stats_by_fn.get(fn, (False, False)) == (False, True):
                    st_flag = "non_report"
                else:
                    st_flag = "undigitized"

            grp = groups.get(group_key)
            if grp is None:
                eff_cat = base_info["org_category"] if base_info else html_cat
                # For digitized orgs, trust base.db verified flags (never inflate with loose HTML matches)
                eff_fund = base_info["is_fund"] if base_info else html_fund
                eff_diet = base_info["is_diet"] if base_info else html_diet
                eff_reason = "base_db" if base_info else html_reason
                reason_stats[eff_reason] += 1
                grp = {
                    "pref_code": group_key[0],
                    "org_key": f"{group_key[0]}:{group_key[1]}",
                    "official_org_name": (clean_name if html_entry else (base_info["org_name"] if base_info and base_info["org_name"] else clean_name)),
                    "org_category": eff_cat,
                    "is_fund": eff_fund,
                    "is_diet": eff_diet,
                    "category_source": eff_reason,
                    "status": st_flag,
                    "report_uid": base_info["report_uid"] if base_info else None,
                    "pdf_count": 1,
                    "sample_pdf_name": fn,
                    "sample_pdf_url": pdf_url,
                    "sample_page_url": (html_entry or {}).get("page_url") or "",
                }
                groups[group_key] = grp
            else:
                grp["pdf_count"] += 1
                if base_info:
                    grp["status"] = "digitized"
                    grp["org_category"] = base_info["org_category"]
                    grp["is_fund"] = max(grp["is_fund"], base_info["is_fund"])
                    grp["is_diet"] = max(grp["is_diet"], base_info["is_diet"])
                    grp["category_source"] = "base_db"
                else:
                    if grp["org_category"] == "未判定" and html_cat != "未判定":
                        grp["org_category"] = html_cat
                        grp["category_source"] = html_reason
                    grp["is_fund"] = max(grp["is_fund"], html_fund)
                    grp["is_diet"] = max(grp["is_diet"], html_diet)
                    if _CATALOG_STATUS_RANK.get(st_flag, 2) > _CATALOG_STATUS_RANK.get(grp["status"], 2):
                        grp["status"] = st_flag
                if html_entry and not grp["sample_page_url"]:
                    grp["sample_page_url"] = html_entry.get("page_url") or ""

        # Persist r7_org_catalog into base.db (50-row batched commits)
        rows_to_insert = [
            (
                "R7",
                g["org_key"],
                g["pref_code"],
                g["official_org_name"],
                g["org_category"],
                int(g["is_fund"]),
                int(g["is_diet"]),
                g["category_source"],
                g["status"],
                g["report_uid"],
                int(g["pdf_count"]),
                g["sample_pdf_name"],
                g["sample_pdf_url"],
                g["sample_page_url"],
            )
            for g in groups.values()
        ]
        cbase.execute("PRAGMA journal_mode = WAL;")
        with cbase:
            cbase.execute(R7_ORG_CATALOG_DDL)
            if target_pref_codes is not None:
                # Preserve dissolution_r7 rows and all other prefectures
                ph_pc = ",".join("?" for _ in target_pref_codes)
                cbase.execute(
                    f"DELETE FROM r7_org_catalog WHERE fiscal_year = 'R7' "
                    f"AND COALESCE(category_source, '') != 'dissolution_r7' "
                    f"AND pref_code IN ({ph_pc})",
                    sorted(target_pref_codes),
                )
            else:
                # Preserve dissolution_r7 rows during full regular rebuild
                cbase.execute(
                    "DELETE FROM r7_org_catalog WHERE fiscal_year = 'R7' "
                    "AND COALESCE(category_source, '') != 'dissolution_r7'"
                )
        for i in range(0, len(rows_to_insert), 500):
            with cbase:
                cbase.executemany(
                    """
                    INSERT OR IGNORE INTO r7_org_catalog (
                        fiscal_year, org_key, pref_code, official_org_name,
                        org_category, is_fund_management_org, is_diet_member_related_org,
                        category_source, status, report_uid, pdf_count,
                        sample_pdf_name, sample_pdf_url, sample_page_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert[i : i + 500],
                )

        if apply_org_names and report_name_updates:
            print(f"[APPLY] Updating base_reports.org_name_listed for {len(report_name_updates):,} reports (50-row batches)...")
            for i in range(0, len(report_name_updates), 50):
                with cbase:
                    cbase.executemany(
                        "UPDATE base_reports SET org_name_listed = ? WHERE report_uid = ?",
                        report_name_updates[i : i + 50],
                    )
            print("[APPLY] Updated sample (first 10):")
            for new_nm, uid in report_name_updates[:10]:
                print(f"  uid={uid} -> {new_nm}")
    finally:
        cbase.close()

    cat_status = defaultdict(lambda: Counter())
    flag_status = {"資金管理団体": Counter(), "国会議員関係政治団体": Counter()}
    for g in groups.values():
        cat_status[g["org_category"]][g["status"]] += 1
        if g["is_fund"]:
            flag_status["資金管理団体"][g["status"]] += 1
        if g["is_diet"]:
            flag_status["国会議員関係政治団体"][g["status"]] += 1

    print(f"\n[SUMMARY] Logical orgs={len(groups):,} (from {len(disk_files):,} PDFs), org_name updates queued={len(report_name_updates):,}")
    for cat in ("政党", "政治資金団体", "政党の支部", "その他の政治団体", "未判定"):
        cnt = cat_status.get(cat, Counter())
        tot = sum(cnt.values())
        if tot == 0:
            continue
        print(
            f"  {cat:12s}: total={tot:6d}  dig={cnt['digitized']:5d}  zero={cnt['zero_excluded']:4d}  "
            f"undig={cnt['undigitized']:6d}  non={cnt['non_report']:4d}"
        )
    for fl in ("資金管理団体", "国会議員関係政治団体"):
        cnt = flag_status[fl]
        tot = sum(cnt.values())
        print(
            f"  {fl:12s}: total={tot:6d}  dig={cnt['digitized']:5d}  zero={cnt['zero_excluded']:4d}  "
            f"undig={cnt['undigitized']:6d}  non={cnt['non_report']:4d}"
        )
    print("\nTop classification reasons:", reason_stats.most_common(12))
    return {
        "total_orgs": len(groups),
        "total_pdfs": len(disk_files),
        "org_name_updates": len(report_name_updates),
        "cat_status": {k: dict(v) for k, v in cat_status.items()},
        "flag_status": {k: dict(v) for k, v in flag_status.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build R7 municipality HTML org catalog")
    parser.add_argument("--crawl", action="store_true", help="Crawl MIC + 47 prefectures HTML pages")
    parser.add_argument("--build", action="store_true", help="Build r7_org_catalog in base.db from cache")
    parser.add_argument("--apply-org-names", action="store_true", help="Apply clean HTML org names to base_reports.org_name_listed")
    parser.add_argument("--cache", default=str(DEFAULT_CACHE_JSON), help="Path to HTML catalog JSON cache")
    parser.add_argument("--local-err-dir", default="", help="Directory containing locally saved HTML files (e.g. Akita/Tottori)")
    parser.add_argument("--refresh-kumamoto", action="store_true", help="Refresh Kumamoto 282189.html once with <p> heading extraction")
    parser.add_argument("--delay", type=float, default=DEFAULT_CRAWL_DELAY, help="Per-host crawl delay seconds")
    parser.add_argument("--workers", type=int, default=8, help="Cross-host parallel workers")
    parser.add_argument("--prefs", default="", help="Optional comma-separated prefecture filter for incremental crawl/build")
    args = parser.parse_args()

    cache_path = Path(args.cache)
    prefs = {p.strip() for p in args.prefs.split(",") if p.strip()} if args.prefs else None
    if args.crawl:
        crawl_all_html_catalog(cache_path=cache_path, delay=args.delay, max_workers=args.workers, prefs=prefs)
    if args.local_err_dir or args.refresh_kumamoto:
        err_dir = Path(args.local_err_dir) if args.local_err_dir else DEFAULT_LOCAL_ERR_DIR
        ingest_local_err_html(cache_path=cache_path, err_dir=err_dir, refresh_kumamoto=args.refresh_kumamoto)
    if args.build or args.apply_org_names:
        build_and_save_catalog(cache_path=cache_path, apply_org_names=args.apply_org_names, prefs=prefs)
    if not (args.crawl or args.local_err_dir or args.refresh_kumamoto or args.build or args.apply_org_names):
        parser.print_help()


if __name__ == "__main__":
    main()
