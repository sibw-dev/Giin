# -*- coding: utf-8 -*-
"""
pipeline/dining_venues.py - 会合費・懇親会費・飲食費の純粋飲食店集計 & GSI ジオコード

1. core_expense_lines（is_other_aggregate=0）から目的に「会合・懇親・飲食・食事」を含む明細を抽出
   （「政治資金パーティー開催事業費」は除外）。
2. ホテル・旅館・会議室・貸ホール・会館・旅行会社・スーパー・コンビニ・百貨店・
   ケータリング/弁当専用・一般企業・OCRゴミ・実在の個人名を厳格に除外。
3. 法人格・空白・中黒を正規化して同一店舗を安全に集約し、国土地理院（GSI）公式住所検索 API で
   上位店舗へ緯度経度を付与（D:\\local_data\\Giin\\private\\gsi_geocode_cache.json へ永続キャッシュ）。
4. 公開用 political_funds_public.db の `dining_venues` テーブルへ出力する。
"""

from __future__ import annotations

from collections import Counter, defaultdict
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
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from . import keys
from . import paths as pf_paths
from .io_utils import atomic_write_json

DINING_VENUES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS dining_venues (
    fiscal_year TEXT NOT NULL,
    venue_id TEXT NOT NULL,
    venue_name TEXT NOT NULL,
    prefecture TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    lat REAL,
    lng REAL,
    org_count INTEGER NOT NULL DEFAULT 0,
    tx_count INTEGER NOT NULL DEFAULT 0,
    total_amount INTEGER NOT NULL DEFAULT 0,
    avg_amount INTEGER NOT NULL DEFAULT 0,
    top_parties_json TEXT NOT NULL DEFAULT '[]',
    top_orgs_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (fiscal_year, venue_id)
);
"""

_DEFAULT_GSI_CACHE_PATH = pf_paths.get_private_data_dir() / "gsi_geocode_cache.json"
_GSI_API_URL = "https://msearch.gsi.go.jp/address-search/AddressSearch?q="

# Exclude non-restaurant venues strictly
_EXCLUDE_VENUE_KEYWORDS: Tuple[str, ...] = (
    "ホテル", "ホテリエ", "メルパルク", "ニューオータニ", "ニュー・オータニ", "ニュータニ", "オータニ",
    "ハイアット", "リッツ", "ヒルトン", "シェラトン", "マリオット", "コンチネンタル",
    "ペニンシュラ", "アマン", "フォーシーズンズ", "ウェスティン", "プリンス", "オークラ",
    "帝国", "パレス", "キャピトル", "東急イン", "アパ", "東横イン", "ドーミー", "ルートイン",
    "旅館", "リゾート", "温泉", "会館", "ホール", "会議", "貸会議", "フォーラム", "センター",
    "プラザ", "コンベンション", "公民館", "コミュニティ", "商工", "体育館", "市民", "公会堂",
    "ツアーズ", "ツーリスト", "旅行", "観光", "交通", "航空", "鉄道", "タクシー", "バス", "駐車場",
    "スーパー", "コンビニ", "セブン", "ローソン", "ファミリーマート", "イオン", "イトーヨーカドー",
    "百貨店", "デパート", "三越", "伊勢丹", "高島屋", "松坂屋", "大丸", "阪急", "阪神", "そごう", "西武", "東武", "京王", "小田急",
    "生協", "コープ", "ドラッグ", "薬局", "ホームセンター", "amazon", "アマゾン", "楽天", "ヤフー",
    "レパスト", "レバスト", "弁当", "仕出", "ケータリング", "デリバリー", "アウルデリカ", "出前", "宅配",
    "給食", "惣菜", "デリカ", "食品", "フーズ", "フード", "商事", "物産", "卸", "酒販", "酒屋", "酒類",
    "商店", "スーパー", "市場", "農協", "ja", "農業", "漁協", "組合", "協会", "連盟", "連合会", "支部",
    "神社", "寺院", "寺", "教会", "大学", "高校", "学校", "学園", "病院", "クリニック",
    "銀行", "信用金庫", "証券", "保険", "カード", "クレジット", "visa", "jcb", "mastercard", "決済",
    "支出を受けた者", "氏名(又は名称)", "年月日", "合計", "小計", "繰越", "不明", "その他",
    "事務所", "会議室", "クラブ", "ゴルフ", "カントリー", "スタジオ", "レンタル", "スペース",
    "企画", "興業", "エンター", "プロモーション", "広告", "印刷", "出版", "新聞", "放送", "通信",
    "不動産", "建設", "工事", "工業", "電気", "ガス", "水道", "運輸", "運送", "物流", "倉庫",
    "リース", "コンサル", "会計", "税理士", "弁護士", "司法書士", "行政書士", "システム", "ソフトウェア",
)

# Strong positive indicators for restaurants / eateries (required for individual-typed rows and generic corps)
_RESTAURANT_KEYWORDS: Tuple[str, ...] = (
    "割烹", "料亭", "寿司", "鮨", "すし", "鮓", "うなぎ", "鰻", "焼鳥", "焼き鳥", "やきとり",
    "焼肉", "焼き肉", "やきにく", "ステーキ", "鉄板", "すき焼", "しゃぶ", "ふぐ", "河豚", "かに", "蟹",
    "天ぷら", "天麩羅", "天婦羅", "そば", "蕎麦", "うどん", "饂飩", "ラーメン", "らーめん", "拉麺",
    "飯店", "中華", "餃子", "点心", "四川", "広東", "北京", "上海", "飲茶", "小籠包",
    "食堂", "居酒屋", "酒場", "炉端", "小料理", "大衆酒場", "和食", "洋食", "創作", "おでん", "串",
    "レストラン", "ダイニング", "ビストロ", "ブラッスリー", "トラットリア", "オステリア", "リストランテ",
    "ピッツェリア", "バル", "パブ", "カフェ", "珈琲", "コーヒー", "喫茶", "ティールーム", "ベーカリー",
    "懐石", "会席", "茶寮", "料飲", "郷土料理", "日本料理", "フランス料理", "イタリア料理", "中国料理",
    "お好み焼", "たこ焼", "もんじゃ", "とんかつ", "豚カツ", "かつ", "牛たん", "もつ鍋", "水炊き",
    "ビア", "ワイン", "バー ", "バー・", "ステーキ", "グリル", "キッチン", "厨房", "台所",
    "店", "亭", "軒", "楼", "庵", "家", "屋", "園", "蔵", "館", "房",
    "ざくろ", "維新號", "三平", "ふきぬき", "うまや", "春秋", "黒座暁楼", "叙々苑", "過門香", "新橋亭",
    "北大路", "秋本", "久木田", "ラベットラ", "てるなり", "たい家", "きじ", "銀座", "赤坂",
)

# Multi-brand holding companies whose names alone don't indicate a single restaurant
_HOLDING_CORP_EXCLUDE: Tuple[str, ...] = (
    "ラムラ", "ダイヤモンドダイニング", "ddグループ", "すかいらーく", "ゼンショー", "コロワイド",
    "モンテローザ", "ワタミ", "トリドール", "王将フード", "プレジャープラネット", "晃商",
    "ゼットン", "クリエイト・レストランツ", "ダイナック", "サガミ", "ロイヤル", "グリーンハウス",
    "シダックス", "エームサービス", "日清医療", "レオック", "富士産業", "西洋フード",
)

_CORP_SUFFIX_RE = re.compile(r"(株式会社|有限会社|合同会社|合資会社|合名会社|\(株\)|（株）|\(有\)|（有）|㈱|㈲|㈳|㈶)")
_NOISE_HEAD_RE = re.compile(r"^[0-9０-９\-\s・,、\.．\(\)（）\[\]【】「」『』/／]+")
_ADDR_CLEAN_RE = re.compile(r"\s+")
_BLDG_TAIL_RE = re.compile(r"\s+(?:[^\s]*(?:ビル|タワー|プラザ|会館|テラス|ヒルズ|マンション|ハイツ|コーポ|コート|アパート|B?\d+[F階]|地下\d*階).*)$", re.IGNORECASE)
_CHOME_NORMALIZE_RE = re.compile(r"(\d+)\s*丁目\s*(\d+)\s*[-ー―‐]\s*(\d+)")
_PERSON_LIKE_2TOK_RE = re.compile(r"^[\u4e00-\u9fff]{1,3}[\s　]+[\u4e00-\u9fff]{1,3}$")


def _norm_text(raw: Any) -> str:
    return unicodedata.normalize("NFKC", str(raw or "")).strip()


def _clean_venue_display_name(raw: str) -> str:
    s = _norm_text(raw)
    s = _CORP_SUFFIX_RE.sub("", s)
    s = re.sub(r"[\s　]+", " ", s).strip()
    s = _NOISE_HEAD_RE.sub("", s).strip()
    # Strip trailing OCR artifacts like "lF" -> keep readable name
    s = s.strip("・:：、,。")
    return s


def is_pure_restaurant_venue(name: str, entity_type: str = "unidentified_corp") -> bool:
    """Return True strictly for likely pure restaurant/eatery venues (excluding hotels, halls, caterers, and individuals)."""
    disp = _clean_venue_display_name(name)
    if not disp or len(disp) < 2 or len(disp) > 40:
        return False
    # Reject pure ASCII / digits / obvious OCR garbage
    if re.fullmatch(r"[\dA-Za-z\W_]+", disp):
        return False
    if re.search(r"[0-9]{4,}", disp):
        return False
    if any(ch in disp for ch in ("(", ")", "（", "）", "「", "」", "【", "】", "、", "。")):
        # Allow short branch parens like (赤坂店) only if restaurant keyword present
        if "店" not in disp and "亭" not in disp and "本店" not in disp:
            return False

    low = disp.lower()
    if any(kw in low for kw in _EXCLUDE_VENUE_KEYWORDS):
        return False
    if any(kw in low for kw in _HOLDING_CORP_EXCLUDE):
        return False
    # Avoid obvious "赤坂" alone without shop name
    if disp in ("赤坂", "銀座", "新橋", "永田町", "新宿", "渋谷", "六本木", "東京"):
        return False

    has_rest_kw = any(kw in low for kw in _RESTAURANT_KEYWORDS)
    if entity_type == "individual":
        # Strict guard against leaking real individual names
        if _PERSON_LIKE_2TOK_RE.match(disp):
            return False
        # Require explicit restaurant/shop keyword (not just neighborhood like 赤坂/銀座)
        strong_kws = tuple(k for k in _RESTAURANT_KEYWORDS if k not in ("銀座", "赤坂", "家", "園", "館", "蔵", "房"))
        return any(kw in low for kw in strong_kws)

    if entity_type in ("party", "political_org", "politician"):
        return False

    return has_rest_kw


def normalize_venue_group_key(name: str, pref: str = "") -> str:
    """Normalize legal prefixes, spaces, and punctuation for grouping identical restaurant names."""
    s = _clean_venue_display_name(name)
    s = _CORP_SUFFIX_RE.sub("", s)
    s = re.sub(r"[\s　・･\-ー―‐_]+", "", s).lower()
    p = _norm_text(pref)
    return f"{p}::{s}"


def _clean_address_for_gsi(raw_addr: str, pref: str = "") -> str:
    s = _norm_text(raw_addr)
    if not s:
        return ""
    # Fix common OCR typos in prefectures/numbers
    s = s.replace("東洋都", "東京都").replace("千代目区", "千代田区").replace("パ-ク", "パーク").replace("タワ-", "タワー")
    s = re.sub(r"^[〒\s]*\d{3}[-ー‐]\d{4}\s*", "", s)
    s = _BLDG_TAIL_RE.sub("", s)
    s = re.sub(r"\s+\S*階.*$", "", s)
    s = s.replace("l", "1").replace("ll", "11") if re.search(r"丁目\s*l", s) else s
    s = _ADDR_CLEAN_RE.sub(" ", s).strip()
    if pref and pref not in s[:4]:
        s = f"{pref}{s}"
    return s


def _load_gsi_cache(cache_path: Path) -> Dict[str, Any]:
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def geocode_address_gsi(
    address: str,
    cache: Dict[str, Any],
    *,
    delay_sec: float = 0.15,
    timeout_sec: float = 8.0,
) -> Tuple[Optional[float], Optional[float]]:
    """Geocode Japanese address via official GSI AddressSearch API with persistent cache."""
    q = _clean_address_for_gsi(address)
    if not q or len(q) < 4:
        return None, None
    if q in cache:
        rec = cache[q]
        if isinstance(rec, dict) and rec.get("lat") is not None and rec.get("lng") is not None:
            return float(rec["lat"]), float(rec["lng"])
        return None, None

    # Fallback queries: full cleaned address, then trimmed before last hyphen/number
    candidates = [q]
    m = _CHOME_NORMALIZE_RE.search(q)
    if m:
        candidates.append(f"{q[:m.start()]}{m.group(1)}丁目{m.group(2)}-{m.group(3)}")
        candidates.append(f"{q[:m.start()]}{m.group(1)}丁目")

    for cand in candidates:
        url = _GSI_API_URL + urllib.parse.quote(cand)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GiinFundMesh/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if isinstance(payload, list) and payload:
                coords = payload[0].get("geometry", {}).get("coordinates")
                if isinstance(coords, list) and len(coords) >= 2:
                    lng, lat = float(coords[0]), float(coords[1])
                    if 20.0 <= lat <= 46.5 and 122.0 <= lng <= 154.5:
                        cache[q] = {"lat": round(lat, 6), "lng": round(lng, 6), "matched": cand}
                        time.sleep(delay_sec)
                        return round(lat, 6), round(lng, 6)
        except Exception:
            pass
        time.sleep(delay_sec)

    cache[q] = {"lat": None, "lng": None}
    return None, None


def populate_public_dining_venues(
    dst_conn: sqlite3.Connection,
    core_db_path: str,
    fiscal_year: str = "R7",
    *,
    enable_gsi: bool = True,
    max_gsi_venues: Optional[int] = None,
    gsi_cache_path: Optional[Path] = None,
) -> int:
    """Aggregate pure restaurant meeting/dining venues from base.db into public.db dining_venues."""
    fy = keys.fiscal_year_code(fiscal_year)
    with dst_conn:
        dst_conn.execute(DINING_VENUES_TABLE_DDL)
        dst_conn.execute("DELETE FROM dining_venues WHERE fiscal_year = ?", (fy,))

    src = sqlite3.connect(f"file:{os.path.abspath(core_db_path)}?mode=ro", uri=True, timeout=60.0)
    src.row_factory = sqlite3.Row
    try:
        tables = {str(r[0]) for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "core_expense_lines" not in tables or "core_reports" not in tables:
            return 0

        # Canonical org map & party map from dst_conn (public.db) if available
        dst_tables = {str(r[0]) for r in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        report_to_org: Dict[int, Tuple[str, str, str, str]] = {}
        if "reports" in dst_tables and "organizations" in dst_tables:
            party_by_org: Dict[str, str] = {}
            if "org_party_links" in dst_tables and "parties" in dst_tables:
                for oid, pname in dst_conn.execute(
                    """
                    SELECT opl.org_unique_entity_id, p.party_name
                    FROM org_party_links opl
                    JOIN parties p ON p.unique_entity_id = opl.party_unique_entity_id
                    """
                ).fetchall():
                    if oid and pname:
                        party_by_org.setdefault(str(oid), str(pname))
            for r in dst_conn.execute(
                """
                SELECT r.report_uid, r.org_unique_entity_id, o.org_name, COALESCE(r.pdf_url, '') AS pdf_url
                FROM reports r
                JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
                WHERE r.fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                oid = str(r[1])
                report_to_org[int(r[0])] = (oid, str(r[2] or ""), party_by_org.get(oid, "無所属"), str(r[3] or ""))

        # Query meeting/dining expense lines from base.db
        entity_types: Dict[str, str] = {}
        if "entities" in tables:
            for eid, et in src.execute("SELECT entity_id, entity_type FROM entities").fetchall():
                entity_types[str(eid)] = str(et or "")

        groups: Dict[str, Dict[str, Any]] = {}
        rows = src.execute(
            """
            SELECT e.report_uid,
                   e.payee_entity_id,
                   e.payee_name,
                   e.payee_prefecture,
                   e.payee_address,
                   e.office_address,
                   e.amount,
                   e.purpose,
                   e.sub_category
            FROM core_expense_lines e
            JOIN core_reports r ON r.report_uid = e.report_uid
            WHERE r.fiscal_year = ?
              AND e.is_other_aggregate = 0
              AND e.amount > 0
              AND COALESCE(e.sub_category, '') != '政治資金パーティー開催事業費'
              AND (
                  e.purpose LIKE '%会合%' OR e.sub_category LIKE '%会合%'
                  OR e.purpose LIKE '%会食%' OR e.purpose LIKE '%懇親%'
                  OR e.purpose LIKE '%懇談%' OR e.purpose LIKE '%飲食%'
                  OR e.purpose LIKE '%食事%' OR e.purpose LIKE '%昼食%'
                  OR e.purpose LIKE '%夕食%'
              )
            """,
            (fy,),
        ).fetchall()

        for r in rows:
            raw_name = str(r["payee_name"] or "").strip()
            eid = str(r["payee_entity_id"] or "").strip()
            etype = entity_types.get(eid, "unidentified_corp")
            if not is_pure_restaurant_venue(raw_name, etype):
                continue

            disp_name = _clean_venue_display_name(raw_name)
            pref = _norm_text(r["payee_prefecture"])
            addr = _norm_text(r["payee_address"] or r["office_address"])
            if not addr and not pref:
                continue
            gkey = normalize_venue_group_key(disp_name, pref)
            if not gkey or gkey.endswith("::"):
                continue

            uid = int(r["report_uid"])
            amt = int(r["amount"])
            org_id, org_name, party_name, pdf_url = report_to_org.get(uid, (f"R{uid}", "", "無所属", ""))

            g = groups.get(gkey)
            if g is None:
                vid = "V" + hashlib.sha1(gkey.encode("utf-8")).hexdigest()[:10].upper()
                g = {
                    "venue_id": vid,
                    "name_counts": Counter(),
                    "pref": pref,
                    "addr_counts": Counter(),
                    "orgs": {},
                    "parties": Counter(),
                    "tx_count": 0,
                    "total_amount": 0,
                }
                groups[gkey] = g

            g["name_counts"][disp_name] += 1
            if addr:
                g["addr_counts"][addr] += 1
            if not g["pref"] and pref:
                g["pref"] = pref
            g["tx_count"] += 1
            g["total_amount"] += amt
            g["parties"][party_name] += amt

            o_rec = g["orgs"].get(org_id)
            if o_rec is None:
                g["orgs"][org_id] = {
                    "org_id": org_id,
                    "org_name": org_name,
                    "party": party_name,
                    "amount": amt,
                    "tx_count": 1,
                    "pdf_url": pdf_url if pdf_url.startswith(("http://", "https://")) else "",
                }
            else:
                o_rec["amount"] += amt
                o_rec["tx_count"] += 1

        # Rank candidates before geocoding so top venues always get coordinates
        finalized: List[Dict[str, Any]] = []
        for g in groups.values():
            best_name = sorted(g["name_counts"].items(), key=lambda kv: (-kv[1], len(kv[0])))[0][0]
            best_addr = g["addr_counts"].most_common(1)[0][0] if g["addr_counts"] else ""
            org_cnt = len(g["orgs"])
            tot_amt = int(g["total_amount"])
            tx_cnt = int(g["tx_count"])
            avg_amt = round(tot_amt / tx_cnt) if tx_cnt > 0 else 0
            top_parties = [
                {"party": p, "amount": int(a)}
                for p, a in g["parties"].most_common(6)
            ]
            top_orgs = sorted(g["orgs"].values(), key=lambda x: (-x["amount"], -x["tx_count"]))[:15]
            finalized.append(
                {
                    "venue_id": g["venue_id"],
                    "venue_name": best_name,
                    "prefecture": g["pref"],
                    "address": _clean_address_for_gsi(best_addr, g["pref"]) if best_addr else g["pref"],
                    "raw_addr": best_addr,
                    "lat": None,
                    "lng": None,
                    "org_count": org_cnt,
                    "tx_count": tx_cnt,
                    "total_amount": tot_amt,
                    "avg_amount": avg_amt,
                    "top_parties": top_parties,
                    "top_orgs": top_orgs,
                }
            )

        # Geocode all venues when max_gsi_venues is None; otherwise union of top by org_count and total_amount
        if enable_gsi and finalized:
            cache_file = gsi_cache_path or _DEFAULT_GSI_CACHE_PATH
            cache = _load_gsi_cache(cache_file)
            if max_gsi_venues is None:
                targets: Dict[str, Dict[str, Any]] = {
                    item["venue_id"]: item
                    for item in sorted(finalized, key=lambda x: (-x["org_count"], -x["total_amount"]))
                }
            else:
                by_orgs = sorted(finalized, key=lambda x: (-x["org_count"], -x["total_amount"]))[:max_gsi_venues]
                by_amt = sorted(finalized, key=lambda x: (-x["total_amount"], -x["org_count"]))[:max_gsi_venues]
                targets = {}
                for item in by_orgs + by_amt:
                    if len(targets) >= max_gsi_venues:
                        break
                    targets.setdefault(item["venue_id"], item)
            total_targets = len(targets)
            new_fetches = 0
            for idx, item in enumerate(targets.values(), 1):
                addr_q = item["raw_addr"] or item["address"]
                if not addr_q:
                    continue
                cleaned_q = _clean_address_for_gsi(addr_q)
                is_miss = bool(cleaned_q and len(cleaned_q) >= 4 and cleaned_q not in cache)
                lat, lng = geocode_address_gsi(addr_q, cache)
                item["lat"] = lat
                item["lng"] = lng
                if is_miss:
                    new_fetches += 1
                    if new_fetches % 100 == 0:
                        atomic_write_json(str(cache_file), cache)
                        print(
                            f"[dining_venues][GSI] {idx}/{total_targets} processed, {new_fetches} new fetches cached",
                            file=sys.stderr,
                            flush=True,
                        )
            if new_fetches > 0 or not cache_file.is_file():
                atomic_write_json(str(cache_file), cache)

        insert_rows = [
            (
                fy,
                v["venue_id"],
                v["venue_name"],
                v["prefecture"],
                v["address"],
                v["lat"],
                v["lng"],
                v["org_count"],
                v["tx_count"],
                v["total_amount"],
                v["avg_amount"],
                json.dumps(v["top_parties"], ensure_ascii=False, separators=(",", ":")),
                json.dumps(v["top_orgs"], ensure_ascii=False, separators=(",", ":")),
            )
            for v in sorted(finalized, key=lambda x: (-x["org_count"], -x["total_amount"]))
        ]
        with dst_conn:
            dst_conn.executemany(
                """
                INSERT OR REPLACE INTO dining_venues (
                    fiscal_year, venue_id, venue_name, prefecture, address,
                    lat, lng, org_count, tx_count, total_amount, avg_amount,
                    top_parties_json, top_orgs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                insert_rows,
            )
        return len(insert_rows)
    finally:
        src.close()
