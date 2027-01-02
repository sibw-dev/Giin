# -*- coding: utf-8 -*-
"""
scripts/collect_r7_dissolution_reports.py - Phase 3.5 (Q1=案B): 令和7年 解散分収支報告書 追加収集ツール

総務省および 47 都道府県選管の公式ページから、定期公表外の「令和7年 解散分収支報告書」
（令和7年・令和8年公表の解散分・第17条関係）を HostRateLimiter 準拠で探索・ダウンロードし、
r7_org_catalog 登録および P1〜P7 / P5 該当分のローカル OCR（$0）を行う。

遵守規約:
- web-scraping-and-api: 同一ホスト直列化 + 最小 0.45s 間隔、DEFAULT_HEADERS、403/429 即時中断、CAPTCHA 非回避
- Windows UTF-8 / アトミック書込 / 2行ヘッダ UTF-8 BOM CSV (AGENTS.md §5)
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.parse
from typing import Any, Dict, List, Optional, Set, Tuple

from bs4 import BeautifulSoup
import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.domain import (
    DEFAULT_HEADERS,
    DEFAULT_PAGES_CSV,
    RateLimitOrBlockedError,
    normalize_pdf_filename,
    strip_pdf_noise,
)
from pipeline.ingest.build_r7_download_list import (
    EXCLUDE_PDF_KEYWORDS,
    HostRateLimiter,
    _is_pdf_anchor,
    fetch_soup,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio, write_two_row_csv
from pipeline.org_matching import (
    build_political_org_reconcile_key,
    clean_listed_org_name,
    extract_political_org_reconcile_keys,
    find_unique_prefix_match,
)
from scripts.build_r7_org_catalog import DEFAULT_DOWNLOAD_LIST_CSV, _pref_code_for_source, normalize_org_key

configure_utf8_stdio()

SOUMU_PORTAL_URL = "https://www.soumu.go.jp/senkyo/seiji_s/seijishikin/index.html"
DEFAULT_OUT_DIR = REPO_ROOT / "Reports" / "2025"  # Consolidated by year (Drop 236)
DEFAULT_MANIFEST_JSON = pf_paths.get_phase1_refresh_dir() / "r7_dissolution_manifest.json"
DEFAULT_SUMMARY_CSV = pf_paths.get_phase1_refresh_dir() / "r7_dissolution_summary.csv"

_EXCLUDED_REGULAR_SOUMU = ("SS20251128", "SS20261127")
_EXCLUDED_NON_R7_PREF_DISS_SUBSTRS = (
    "20251020syuusi6k.html",
    "20250331syuusir6k.html",
    "0702272.html",
    "0701282.html",
    "seijishikin-kaisan20251030",
)
_PRIOR_YEAR_PAT = re.compile(
    r"(?:令和\s*[1-6一二三四五六元]\s*年|R0?[1-6](?:[^\d]|$)|(?:^|[^0-9])20(?:19|20|21|22|23|24)(?:[^\d]|$)|SS20(?:19|20|21|22|23|24))",
    re.IGNORECASE,
)
_TARGET_YEAR_PAT = re.compile(
    r"(?:令和\s*[78七八]\s*年|R0?[78](?:[^\d]|$)|202[56]|SS202[56])",
    re.IGNORECASE,
)
_DISSOLUTION_KW_PAT = re.compile(r"(?:解散|kaisan|17条|十七条|廃止)", re.IGNORECASE)
_DISALLOWED_PDF_KW_PAT = re.compile(
    r"(?:" + "|".join(re.escape(k) for k in EXCLUDE_PDF_KEYWORDS + ["届出", "異動", "設立", "変更届", "閲覧場所"]) + r")",
    re.IGNORECASE,
)
_PARTY_WORDS = (
    "自由民主党", "立憲民主党", "公明党", "日本共産党", "国民民主党",
    "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "日本保守党",
    "チームみらい", "中道改革連合",
)
_EXTRA_KNOWN_SEEDS: Dict[str, List[str]] = {
    "総務省": [SOUMU_PORTAL_URL],
    "北海道": [
        "https://www.pref.hokkaido.lg.jp/hs/seijishikinkouhyou/273338.html",
        "https://www.pref.hokkaido.lg.jp/hs/seijishikinkouhyou/273341.html",
    ],
    "島根県": [
        "https://www.pref.shimane.lg.jp/admin/commission/senkyo/shimane_senkyo/sikin/R7teiki/R07_kaisan.html",
    ],
    "福井県": [
        "https://www.pref.fukui.lg.jp/doc/senkan/r7shuushi/kaisan-shibu.html",
        "https://www.pref.fukui.lg.jp/doc/senkan/r7shuushi/kaisan-sonota.html",
    ],
    "大阪府": [
        "https://www.pref.osaka.lg.jp/o190010/senkan/syuushikouhyou/r7teiki/r8kaisann.html",
    ],
    "埼玉県": [
        "https://www.pref.saitama.lg.jp/e1701/seijishikin/seijidantai.html",
        "https://www.pref.saitama.lg.jp/e1701/seijishikin/shushi/r7/shushi07-top.html",
    ],
    "福岡県": [
        "https://www.pref.fukuoka.lg.jp/contents/seizishikinkouhyou.html",
        "https://www.pref.fukuoka.lg.jp/contents/seizishikinkouhyou-r81127.html",
        "https://www.pref.fukuoka.lg.jp/contents/seizishikinkouhyou-r80327.html",
        "https://www.pref.fukuoka.lg.jp/contents/seizishikinkouhyou-r71128.html",
        "https://www.pref.fukuoka.lg.jp/contents/seizishikinkouhyou-r70327.html",
    ],
    "佐賀県": [
        "https://www.pref.saga.lg.jp/list00717.html",
    ],
    "長野県": [
        "https://www.pref.nagano.lg.jp/senkan/seizishikin/seizishikinetsuran.html",
        "https://www.pref.nagano.lg.jp/senkan/syuushihoukoku/r07/kaisan.html",
    ],
    "愛媛県": [
        "https://www.pref.ehime.jp/page/151973.html",
        "https://www.pref.ehime.jp/page/148757.html",
        "https://www.pref.ehime.jp/page/143770.html",
        "https://www.pref.ehime.jp/page/141077.html",
        "https://www.pref.ehime.jp/page/133495.html",
    ],
    "大分県": [
        "https://www.pref.oita.jp/site/senkyo/shuusihoukoku-gaiyouyousi.html",
    ],
    "宮城県": [
        "https://www.pref.miyagi.jp/soshiki/senkyo/syusi-houkoku-kohyo.html",
    ],
    "京都府": [
        "https://www.pref.kyoto.jp/senkan/shushihoukokukouhyo.html",
    ],
    "静岡県": [
        "https://www.pref.shizuoka.jp/kensei/senkyo/seijishikinshushi/1086357/1086450/index.html",
        "https://www.pref.shizuoka.jp/kensei/senkyo/seijishikinshushi/1086357/1086450/1086451.html",
    ],
    "神奈川県": [
        "https://www.pref.kanagawa.jp/docs/em7/cnt/f5/202609kokuji.html",
        "https://www.pref.kanagawa.jp/docs/em7/cnt/f5/documents/7k20260311.html",
    ],
    "滋賀県": [
        "https://www.pref.shiga.lg.jp/senkyo/26996.html",
    ],
    "福島県": [
        "https://www.pref.fukushima.lg.jp/sec/62010a/syushihoukokusyo-kaisan20260224.html",
    ],
    "和歌山県": [
        "https://www.pref.wakayama.lg.jp/prefg/010600/wsenkan/kouhyou/d00223263.html",
        "https://www.pref.wakayama.lg.jp/prefg/010600/wsenkan/kouhyou/d00222735.html",
    ],
    "愛知県": [
        "https://www.pref.aichi.jp/soshiki/senkyo/0000051542.html",
    ],
    "青森県": [
        "https://www.pref.aomori.lg.jp/soshiki/senkan/sesikin_syusihokoku_kokai.html",
    ],
    "香川県": [
        "https://www.pref.kagawa.lg.jp/kensei/senkyo/1019140/1019164/index.html",
    ],
    "千葉県": [
        "https://www.pref.chiba.lg.jp/senkan/seijidantai/kouhyou/mokuji/index.html",
        "https://www.pref.chiba.lg.jp/senkan/seijidantai/kouhyou/mokuji/r08.html",
    ],
    "広島県": [
        "https://www.pref.hiroshima.lg.jp/site/sennkyokannriiinkai/shushihoukokusho.html",
    ],
    "沖縄県": [
        "https://www.pref.okinawa.jp/kensei/senkyo/1004929/1004936.html",
    ],
    "岡山県": [
        "https://www.pref.okayama.lg.jp/page/350095.html",
    ],
}


def is_party_branch_entry(title: str) -> bool:
    """Return True if entry title looks like a major party branch/general branch/committee."""
    t = _norm_text(title)
    if not t:
        return False
    return any(pw in t for pw in _PARTY_WORDS) and any(k in t for k in ("支部", "総支部", "委員会"))


def _norm_text(s: str) -> str:
    return re.sub(r"[\s\u3000]+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def _is_prior_year_only(text: str, url: str = "") -> bool:
    combined = f"{_norm_text(text)} {url}"
    has_prior = bool(_PRIOR_YEAR_PAT.search(combined))
    has_target = bool(_TARGET_YEAR_PAT.search(combined))
    return has_prior and not has_target


def _build_pref_seeds(pages_csv: Path) -> Dict[str, List[str]]:
    seeds: Dict[str, List[str]] = defaultdict(list)
    seen: Dict[str, Set[str]] = defaultdict(set)

    def _add(pref: str, url: str) -> None:
        u = url.strip()
        if not u or not u.startswith(("http://", "https://")):
            return
        if "viewer.kintoneapp.com" in u:
            return
        if u not in seen[pref]:
            seen[pref].add(u)
            seeds[pref].append(u)

    for pref, urls in _EXTRA_KNOWN_SEEDS.items():
        for u in urls:
            _add(pref, u)

    if pages_csv.is_file():
        with open(pages_csv, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                pref = str(row.get("都道府県") or "").strip()
                url = str(row.get("URL") or "").strip()
                rule = str(row.get("遷移ルール") or "").strip()
                if not pref or not url:
                    continue
                if "HOP1" in rule or "exclude_text:解散" in rule or "exclude_url:" in rule or len(seeds[pref]) == 0:
                    _add(pref, url)
    return dict(seeds)


_REGULAR_PATH_PAT = re.compile(r"(?:teiki|SS202[56]|regular|現存団体)", re.IGNORECASE)


def _load_existing_regular_urls(download_list_csv: Path) -> Set[str]:
    urls: Set[str] = set()
    if download_list_csv.is_file():
        with open(download_list_csv, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                u = (row.get("ダウンロードURL") or "").strip().split("#", 1)[0]
                if u:
                    urls.add(u)
    return urls


def _discover_for_pref(
    pref: str,
    seed_urls: List[str],
    limiter: HostRateLimiter,
    existing_regular_urls: Set[str],
    max_subpages: int = 120,
    max_depth: int = 3,
) -> Dict[str, Any]:
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    visited: Set[str] = set()
    queue: List[Tuple[str, int, bool]] = [(u, 0, False) for u in seed_urls]
    pdf_entries: List[Dict[str, str]] = []
    seen_pdfs: Set[str] = set()
    errors: List[str] = []
    blocked = False
    dissolution_pages: List[str] = []

    allowed_hosts = {urllib.parse.urlparse(u).netloc.lower() for u in seed_urls}

    while queue and len(visited) < max_subpages:
        url, depth, is_diss_ctx = queue.pop(0)
        url_clean = url.split("#", 1)[0]
        if url_clean in visited:
            continue
        parsed = urllib.parse.urlparse(url_clean)
        if parsed.netloc.lower() not in allowed_hosts:
            continue
        if pref == "総務省" and any(ex in url_clean for ex in _EXCLUDED_REGULAR_SOUMU):
            continue
        if any(ex in url_clean for ex in _EXCLUDED_NON_R7_PREF_DISS_SUBSTRS):
            continue
        visited.add(url_clean)
        try:
            soup = fetch_soup(session, limiter, url_clean)
        except RateLimitOrBlockedError as exc:
            blocked = True
            errors.append(str(exc))
            break
        except Exception as exc:
            errors.append(f"{url_clean}: {exc}")
            continue
        if soup is None:
            continue

        page_title = _norm_text(soup.title.get_text(" ") if soup.title else "")
        h1_text = _norm_text(" ".join(h.get_text(" ") for h in soup.find_all("h1")[:2]))
        page_is_diss = (
            bool(_DISSOLUTION_KW_PAT.search(page_title) or _DISSOLUTION_KW_PAT.search(h1_text) or _DISSOLUTION_KW_PAT.search(url_clean))
            or (is_diss_ctx and not _REGULAR_PATH_PAT.search(f"{page_title} {h1_text} {url_clean}"))
        )
        # Never treat a regular-publication page (unless URL explicitly says kaisan/SD202) as a full dissolution page
        if re.search(r"(?:teiki|SS202[56])", url_clean, re.I) and not re.search(r"(?:kaisan|SD202)", url_clean, re.I):
            page_is_diss = False
        if page_is_diss:
            if _is_prior_year_only(f"{page_title} {h1_text}", url_clean):
                continue
            dissolution_pages.append(url_clean)

        # Track section headings for mixed pages
        in_diss_section = page_is_diss
        for el in soup.find_all(["h1", "h2", "h3", "h4", "a"]):
            tag = el.name
            if tag in ("h1", "h2", "h3", "h4"):
                htxt = _norm_text(el.get_text(" "))
                if _DISSOLUTION_KW_PAT.search(htxt) and not _is_prior_year_only(htxt):
                    in_diss_section = True
                elif page_is_diss:
                    in_diss_section = not _is_prior_year_only(htxt)
                elif any(k in htxt for k in ("定期公表", "定期分", "現存団体")) and not _DISSOLUTION_KW_PAT.search(htxt):
                    in_diss_section = False
                continue

            href = (el.get("href") or "").strip()
            if not href or href.startswith(("javascript:", "mailto:", "tel:")):
                continue
            abs_url = urllib.parse.urljoin(url_clean, href).split("#", 1)[0]
            ltxt = _norm_text(el.get_text(" "))

            if pref == "総務省" and any(ex in abs_url for ex in _EXCLUDED_REGULAR_SOUMU):
                continue

            if _is_pdf_anchor(abs_url, ltxt):
                if abs_url in existing_regular_urls:
                    continue
                if not in_diss_section and not _DISSOLUTION_KW_PAT.search(f"{ltxt} {abs_url}"):
                    continue
                if _is_prior_year_only(f"{page_title} {ltxt}", abs_url):
                    continue
                if _DISALLOWED_PDF_KW_PAT.search(ltxt) or _DISALLOWED_PDF_KW_PAT.search(os.path.basename(urllib.parse.urlparse(abs_url).path)):
                    continue
                # On 総務省, exclude /SK202, /KSS-, SD20261127, and prior-year SD2025* BEFORE manifest/download
                if pref == "総務省":
                    if _EXCLUDED_NON_R7_SOUMU_DISS_PAT.search(f"{page_title} {ltxt} {abs_url}"):
                        continue
                    if not re.search(r"SD202[56]", abs_url, re.I) and not _TARGET_YEAR_PAT.search(f"{page_title} {ltxt} {abs_url}"):
                        continue
                if abs_url in seen_pdfs:
                    continue
                seen_pdfs.add(abs_url)
                raw_name = strip_pdf_noise(ltxt) or Path(urllib.parse.unquote(urllib.parse.urlparse(abs_url).path)).stem
                org_clean = clean_listed_org_name(raw_name) or raw_name
                pdf_entries.append(
                    {
                        "pref": pref,
                        "pref_code": _pref_code_for_source(pref),
                        "title": org_clean,
                        "link_text": ltxt,
                        "pdf_url": abs_url,
                        "page_url": url_clean,
                        "page_title": page_title,
                    }
                )
            else:
                # Follow dissolution / real HTML portal breadcrumb subpages up to max_depth (no guessed URLs)
                if depth >= max_depth:
                    continue
                ap = urllib.parse.urlparse(abs_url)
                if ap.netloc.lower() not in allowed_hosts:
                    continue
                if ap.path.lower().endswith((".xlsx", ".xls", ".csv", ".doc", ".docx", ".zip", ".png", ".jpg")):
                    continue
                if pref == "総務省" and _EXCLUDED_NON_R7_SOUMU_DISS_PAT.search(f"{ltxt} {abs_url}"):
                    continue
                combined_link = f"{ltxt} {abs_url}"
                is_cand_diss = bool(_DISSOLUTION_KW_PAT.search(combined_link))
                is_portal_index = bool(
                    depth <= 1
                    and any(k in ltxt for k in ("政治資金収支報告書", "収支報告書", "政治資金", "令和7年分収支報告書", "令和8年", "令和7年"))
                    and not _is_prior_year_only(ltxt, abs_url)
                    and not any(k in ltxt for k in ("定期", "記載", "手引", "様式", "届出", "概要", "要旨", "訂正", "閲覧"))
                )
                is_soumu_rel = pref == "総務省" and "seijishikin" in abs_url and (
                    bool(re.search(r"SD202[56]", abs_url, re.I))
                    or ("解散" in ltxt and bool(_TARGET_YEAR_PAT.search(combined_link)))
                )
                is_child_of_diss = page_is_diss and not _REGULAR_PATH_PAT.search(combined_link) and (
                    urllib.parse.urlparse(url_clean).path.rsplit("/", 1)[0] in ap.path
                )
                if not (is_cand_diss or is_portal_index or is_soumu_rel or is_child_of_diss):
                    continue
                if _is_prior_year_only(ltxt, abs_url):
                    continue
                if abs_url not in visited:
                    queue.append((abs_url, depth + 1, is_cand_diss or is_soumu_rel or (page_is_diss and not _REGULAR_PATH_PAT.search(combined_link))))

    return {
        "pref": pref,
        "pref_code": _pref_code_for_source(pref),
        "visited_pages": len(visited),
        "dissolution_pages": dissolution_pages,
        "pdfs": pdf_entries,
        "blocked": blocked,
        "errors": errors[:10],
    }


def _download_pdfs(
    entries: List[Dict[str, str]],
    out_dir: Path,
    limiter: HostRateLimiter,
    max_workers: int = 4,
    overwrite_existing: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    downloaded: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    seen_sha: Set[str] = set()

    # Load existing files' SHA-256 to deduplicate idempotently (skip when overwrite_existing)
    if not overwrite_existing:
        for p in out_dir.glob("*.pdf"):
            try:
                if p.stat().st_size >= 1024:
                    seen_sha.add(hashlib.sha256(p.read_bytes()).hexdigest())
            except OSError:
                pass

    def _dl_one(entry: Dict[str, str]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, str]]]:
        sess = requests.Session()
        sess.headers.update(DEFAULT_HEADERS)
        url = entry["pdf_url"]
        pref = entry["pref"]
        title = entry["title"] or "unknown"
        # Include Soumu release directory + stem when present so SD202* never collides with SK202* or another release
        m_sd = re.search(r"/(SD\d{8})/([^/?#]+)\.pdf$", url, re.I)
        if pref == "総務省" and m_sd:
            fname = normalize_pdf_filename(f"2025_{pref}_解散_{m_sd.group(1)}_{m_sd.group(2)}_{title}.pdf")
        else:
            fname = normalize_pdf_filename(f"2025_{pref}_解散_{title}.pdf")
        dst = out_dir / fname
        try:
            resp = limiter.fetch(sess, url, timeout=40, referer=entry.get("page_url"))
            if resp is None:
                return None, {"url": url, "pref": pref, "error": "HTTP 404"}
            data = resp.content
            if len(data) < 1024 or not data.startswith(b"%PDF-"):
                return None, {"url": url, "pref": pref, "error": f"Not valid PDF (len={len(data)})"}
            sha = hashlib.sha256(data).hexdigest()
            tmp = dst.with_name(f".{dst.name}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
            return {**entry, "filename": dst.name, "file_path": str(dst.resolve()), "size_bytes": len(data), "sha256": sha}, None
        except Exception as exc:
            return None, {"url": url, "pref": pref, "error": str(exc)}

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as ex:
        futs = [ex.submit(_dl_one, e) for e in entries]
        for fut in as_completed(futs):
            ok, err = fut.result()
            if ok is not None:
                if ok["sha256"] in seen_sha and not Path(ok["file_path"]).exists():
                    continue
                seen_sha.add(ok["sha256"])
                downloaded.append(ok)
            elif err is not None:
                failed.append(err)

    return downloaded, failed


def _register_in_catalog(base_db: Path, downloaded: List[Dict[str, Any]], fiscal_year: str = "R7") -> Dict[str, int]:
    if not downloaded:
        return {"inserted": 0, "skipped_existing": 0}
    conn = sqlite3.connect(str(base_db), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    stats = {"inserted": 0, "skipped_existing": 0}
    try:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(r7_org_catalog)").fetchall()}
        existing_keys = {
            (str(pc).zfill(2), str(ok))
            for pc, ok in conn.execute(
                "SELECT pref_code, org_key FROM r7_org_catalog WHERE fiscal_year = ?",
                (fiscal_year,),
            ).fetchall()
        }
        existing_fns = {
            str(fn)
            for (fn,) in conn.execute(
                "SELECT sample_pdf_name FROM r7_org_catalog WHERE fiscal_year = ? AND COALESCE(sample_pdf_name, '') != ''",
                (fiscal_year,),
            ).fetchall()
        }
        rows_to_insert: List[Dict[str, Any]] = []
        for d in downloaded:
            fn = d["filename"]
            if fn in existing_fns:
                stats["skipped_existing"] += 1
                continue
            pc = str(d["pref_code"] or "00").zfill(2)
            org_nm = clean_listed_org_name(d["title"]) or d["title"]
            nk = normalize_org_key(org_nm)
            if not nk:
                continue
            okey = f"{pc}:DISS:{nk}"
            # Also skip if regular catalog already has digitized/zero_excluded entry for same key
            if (pc, okey) in existing_keys or (pc, f"{pc}:U:{nk}") in existing_keys:
                stats["skipped_existing"] += 1
                continue
            cat = "政党の支部" if ("支部" in org_nm and any(p in org_nm for p in ("自由民主党", "立憲民主党", "公明党", "日本共産党", "国民民主党", "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "日本保守党"))) else "その他の政治団体"
            rows_to_insert.append(
                {
                    "fiscal_year": fiscal_year,
                    "org_key": okey,
                    "pref_code": pc,
                    "official_org_name": org_nm,
                    "org_category": cat,
                    "is_fund_management_org": 0,
                    "is_diet_member_related_org": 0,
                    "category_source": "dissolution_r7",
                    "status": "undigitized",
                    "report_uid": None,
                    "pdf_count": 1,
                    "sample_pdf_name": fn,
                    "sample_pdf_url": d["pdf_url"],
                    "sample_page_url": d.get("page_url", ""),
                }
            )
            existing_keys.add((pc, okey))
            existing_fns.add(fn)

        if rows_to_insert:
            use_cols = [c for c in rows_to_insert[0].keys() if c in cols]
            ph = ",".join("?" for _ in use_cols)
            sql = f"INSERT OR IGNORE INTO r7_org_catalog ({','.join(use_cols)}) VALUES ({ph})"
            for i in range(0, len(rows_to_insert), 50):
                chunk = [tuple(r[c] for c in use_cols) for r in rows_to_insert[i : i + 50]]
                with conn:
                    cur = conn.executemany(sql, chunk)
                    stats["inserted"] += int(cur.rowcount or 0)
        return stats
    finally:
        conn.close()


_BAD_TITLE_PAT = re.compile(
    r"(?:^(?:PDF|収支報告書|こちら|ファイル|詳細|ダウンロード)$|様式|記載例|要旨|概要|手引|一覧|名簿|届出|変更届|設立|異動|政党交付金使途等報告書)",
    re.IGNORECASE,
)
_BAD_FN_PAT = re.compile(r"(?:yousi|yousiki|tebiki|kisai|ichiran|meibo|gaiyo|yoshi|sample)", re.IGNORECASE)
_EXCLUDED_NON_R7_SOUMU_DISS_PAT = re.compile(
    r"(?:/SK202|/KSS-|SD20261127|SD20251114|SD20250829|SD20250530|SD20250228|政党交付金使途等報告書)",
    re.IGNORECASE,
)
_PRIOR_FN_PAT = re.compile(
    r"(?:令和\s*[1-6一二三四五六元]\s*年分|(?<![a-z0-9])r0?[1-6][\-_a-z]|(?<![0-9])20(?:19|20|21|22|23|24)(?:[^0-9]|$)|^6-\d{6})",
    re.IGNORECASE,
)
_R8_ONLY_PAT = re.compile(r"(?:令和\s*8\s*年分|\(R8\)|08kaisan|kaisan08)", re.IGNORECASE)


def _filter_valid_dissolution_entries(entries: List[Dict[str, str]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen_urls: Set[str] = set()
    for d in entries:
        u = str(d.get("pdf_url") or "").strip()
        if not u or u in seen_urls:
            continue
        t = str(d.get("title") or "").strip()
        pt = str(d.get("page_title") or "").strip()
        fn = u.rsplit("/", 1)[-1]
        if _BAD_TITLE_PAT.search(t) or _BAD_FN_PAT.search(fn):
            continue
        if _EXCLUDED_NON_R7_SOUMU_DISS_PAT.search(f"{u} {pt}"):
            continue
        if any(ex in f"{u} {str(d.get('page_url') or '')}" for ex in _EXCLUDED_NON_R7_PREF_DISS_SUBSTRS):
            continue
        if _PRIOR_FN_PAT.search(t) or _PRIOR_FN_PAT.search(fn):
            continue
        if _R8_ONLY_PAT.search(f"{u} {t} {pt}") and not re.search(r"令和\s*7\s*年|R0?7|07kaisan", f"{u} {t} {pt}"):
            continue
        seen_urls.add(u)
        out.append(d)
    return out


def _load_priority_counterparty_keys(base_db: Path, fiscal_year: str = "R7") -> Tuple[Set[str], List[Tuple[str, str, str]]]:
    """Load reconcile keys and (key, pref_code, uid) tuples for unlinked P5 counterparties (transacting with P1-P4)."""
    conn = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=30.0)
    try:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')").fetchall()}
        keys: Set[str] = set()
        pref_tuples: List[Tuple[str, str, str]] = []
        ent_pref: Dict[str, str] = {}
        if "entities" in tables and "entity_clusters" in tables:
            for u_raw, pc_raw in conn.execute(
                "SELECT ec.unique_entity_id, COALESCE(e.pref_code,'00') FROM entity_clusters ec JOIN entities e ON e.entity_id=ec.entity_id"
            ).fetchall():
                if u_raw:
                    ent_pref.setdefault(str(u_raw), str(pc_raw or "00").zfill(2))
        if "core_inter_org_reconciliation" in tables and "v_public_organizations" in tables:
            pub_orgs = {
                str(oid): (str(cat or ""), int(dm or 0))
                for oid, cat, dm in conn.execute(
                    "SELECT unique_entity_id, org_category, COALESCE(is_diet_member_related_org,0) FROM v_public_organizations"
                ).fetchall()
                if oid is not None
            }
            p14 = {oid for oid, (cat, dm) in pub_orgs.items() if cat in ("政党", "政治資金団体", "政党の支部") or dm == 1}
            for s, r, sn, rn in conn.execute(
                "SELECT sender_unique_entity_id, receiver_unique_entity_id, sender_name, receiver_name FROM core_inter_org_reconciliation WHERE fiscal_year=?",
                (fiscal_year,),
            ).fetchall():
                su, ru = str(s or ""), str(r or "")
                if su in p14 and ru and ru not in p14 and ru not in pub_orgs:
                    ks = extract_political_org_reconcile_keys(str(rn or ""))
                    keys.update(ks)
                    for k in ks:
                        pref_tuples.append((k, ent_pref.get(ru, "00"), ru))
                if ru in p14 and su and su not in p14 and su not in pub_orgs:
                    ks = extract_political_org_reconcile_keys(str(sn or ""))
                    keys.update(ks)
                    for k in ks:
                        pref_tuples.append((k, ent_pref.get(su, "00"), su))
        return keys, pref_tuples
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect outside-regular R7 dissolution PDFs (Q1=Option B).")
    parser.add_argument("--pages-csv", default=str(DEFAULT_PAGES_CSV))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--manifest-json", default=str(DEFAULT_MANIFEST_JSON))
    parser.add_argument("--summary-csv", default=str(DEFAULT_SUMMARY_CSV))
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--delay", type=float, default=0.45)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--prefs", default="", help="Optional comma-separated prefecture filter")
    parser.add_argument("--from-manifest", action="store_true", help="Load discovered entries from --manifest-json instead of re-crawling")
    parser.add_argument("--match-p5-only", action="store_true", help="Download/register only dissolution PDFs matching P5 unlinked counterparties")
    parser.add_argument("--match-p5-or-branches", action="store_true", help="Download/register dissolution PDFs matching P5 counterparties OR major party branches")
    parser.add_argument("--overwrite-existing", action="store_true", help="Re-download and overwrite existing files (e.g. Soumu SD replacing clobbered SK)")
    parser.add_argument("--discover-only", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--register-catalog", action="store_true")
    args = parser.parse_args()

    limiter = HostRateLimiter(delay=max(0.35, float(args.delay)))
    results: List[Dict[str, Any]] = []
    if args.from_manifest and Path(args.manifest_json).is_file():
        existing_m = json.loads(Path(args.manifest_json).read_text(encoding="utf-8"))
        raw_pdfs: List[Dict[str, str]] = list(existing_m.get("discovered") or [])
        all_pdfs = _filter_valid_dissolution_entries(raw_pdfs)
        blocked_prefs = list(existing_m.get("blocked_jurisdictions") or [])
        print(f"[DISS-FROM-MANIFEST] raw={len(raw_pdfs)} filtered={len(all_pdfs)}", flush=True)
    else:
        pref_seeds = _build_pref_seeds(Path(args.pages_csv))
        if args.prefs:
            allow = {p.strip() for p in args.prefs.split(",") if p.strip()}
            pref_seeds = {k: v for k, v in pref_seeds.items() if k in allow}

        existing_regular_urls = _load_existing_regular_urls(DEFAULT_DOWNLOAD_LIST_CSV)
        print(f"[DISS-DISCOVER] jurisdictions={len(pref_seeds)} regular_urls_excl={len(existing_regular_urls)} delay={limiter.delay}s workers={args.workers}", flush=True)
        with ThreadPoolExecutor(max_workers=max(1, int(args.workers))) as ex:
            futs = {ex.submit(_discover_for_pref, pref, urls, limiter, existing_regular_urls): pref for pref, urls in pref_seeds.items()}
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                if res["pdfs"] or res["blocked"]:
                    print(
                        f"  [{res['pref_code']}] {res['pref']}: visited={res['visited_pages']} "
                        f"diss_pages={len(res['dissolution_pages'])} pdfs={len(res['pdfs'])} blocked={res['blocked']}",
                        flush=True,
                    )

        results.sort(key=lambda r: r["pref_code"])
        all_pdfs = _filter_valid_dissolution_entries([p for r in results for p in r["pdfs"]])
        blocked_prefs = [r["pref"] for r in results if r["blocked"]]
        print(f"[DISS-TOTAL] jurisdictions={len(results)} filtered_pdf_links={len(all_pdfs)} blocked={blocked_prefs}", flush=True)

    target_pdfs = all_pdfs
    if args.match_p5_only or args.match_p5_or_branches:
        p5_keys, _p5_tuples = _load_priority_counterparty_keys(Path(args.base_db))
        # Build candidate tuples from dissolution PDFs for strict unique >=9-char prefix matching
        diss_cands: List[Tuple[str, str, str]] = []
        for idx_d, d in enumerate(all_pdfs):
            dpc = str(d.get("pref_code") or "00").zfill(2)
            for ak in extract_political_org_reconcile_keys(str(d.get("title") or "")):
                diss_cands.append((ak, dpc, str(idx_d)))
        matched_idx: Set[int] = set()
        for idx_d, d in enumerate(all_pdfs):
            title_s = str(d.get("title") or "")
            if extract_political_org_reconcile_keys(title_s) & p5_keys:
                matched_idx.add(idx_d)
            elif args.match_p5_or_branches and is_party_branch_entry(title_s):
                matched_idx.add(idx_d)
        # Also allow strict unique >=9-char prefix hits from truncated P5 counterparty keys
        for pk in p5_keys:
            if len(pk) < 9:
                continue
            hit = find_unique_prefix_match(pk, diss_cands, min_len=9)
            if hit is not None:
                matched_idx.add(int(hit))
        target_pdfs = [all_pdfs[i] for i in sorted(matched_idx)]
        mode_tag = "P5+BRANCH" if args.match_p5_or_branches else "P5"
        print(f"[DISS-{mode_tag}-MATCH] matched={len(target_pdfs)} / {len(all_pdfs)} (p5_keys={len(p5_keys)})", flush=True)

    downloaded: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    if args.download and not args.discover_only and target_pdfs:
        print(f"[DISS-DOWNLOAD] Downloading {len(target_pdfs)} PDFs -> {args.out_dir} (overwrite={args.overwrite_existing})", flush=True)
        downloaded, failed = _download_pdfs(
            target_pdfs,
            Path(args.out_dir),
            limiter,
            max_workers=4,
            overwrite_existing=bool(args.overwrite_existing),
        )
        print(f"[DISS-DOWNLOAD] downloaded={len(downloaded)} failed={len(failed)}", flush=True)

    reg_stats: Dict[str, int] = {}
    if args.register_catalog and downloaded:
        reg_stats = _register_in_catalog(Path(args.base_db), downloaded)
        print(f"[DISS-CATALOG] {reg_stats}", flush=True)

    if args.from_manifest:
        manifest = json.loads(Path(args.manifest_json).read_text(encoding="utf-8"))
        manifest["filtered_pdf_links"] = len(all_pdfs)
        manifest["target_matched_count"] = len(target_pdfs)
        manifest["downloaded_count"] = len(downloaded)
        manifest["failed_count"] = len(failed)
        manifest["catalog_registration"] = reg_stats
        manifest["downloaded"] = downloaded
        manifest["failed"] = failed[:100]
        atomic_write_json(str(args.manifest_json), manifest)
        print(f"[DISS-UPDATED] manifest={args.manifest_json}", flush=True)
        return

    manifest = {
        "total_jurisdictions": len(results),
        "total_pdf_links": len(all_pdfs),
        "blocked_jurisdictions": blocked_prefs,
        "downloaded_count": len(downloaded),
        "failed_count": len(failed),
        "catalog_registration": reg_stats,
        "by_pref": [
            {
                "pref_code": r["pref_code"],
                "pref": r["pref"],
                "visited_pages": r["visited_pages"],
                "dissolution_pages": len(r["dissolution_pages"]),
                "pdf_links": len(r["pdfs"]),
                "blocked": r["blocked"],
                "errors": r["errors"],
            }
            for r in results
        ],
        "downloaded": downloaded,
        "failed": failed[:100],
        "discovered": all_pdfs,
    }
    atomic_write_json(str(args.manifest_json), manifest)
    # 2-row header UTF-8 BOM summary CSV (AGENTS.md §5)
    csv_columns = [
        ("pref_code", "都道府県コード"),
        ("pref_name", "都道府県名"),
        ("visited_pages", "訪問頁数"),
        ("dissolution_pages", "解散関連頁数"),
        ("pdf_links", "PDFリンク数"),
        ("blocked", "ブロック有無"),
    ]
    csv_rows = [
        [r["pref_code"], r["pref"], r["visited_pages"], len(r["dissolution_pages"]), len(r["pdfs"]), int(r["blocked"])]
        for r in results
    ]
    write_two_row_csv(str(args.summary_csv), csv_columns, csv_rows)
    print(f"[DISS-SAVED] manifest={args.manifest_json} csv={args.summary_csv}", flush=True)


if __name__ == "__main__":
    main()
