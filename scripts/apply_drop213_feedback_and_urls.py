# -*- coding: utf-8 -*-
"""Drop 213: Backfill missing pdf_files.source_pdf_url from r7_org_catalog,
reclassify garbled その他の寄附 / boilerplate leak rows, and apply visually
verified ocr_feedback (#88..#162) fixes to base.db (WAL, 50-row commits).

Usage:
    python scripts/apply_drop213_feedback_and_urls.py --dry-run
    python scripts/apply_drop213_feedback_and_urls.py --apply
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import _GARBLED_SONOTA_KIFU_RE
from pipeline.io_utils import configure_utf8_stdio

configure_utf8_stdio()

CHUNK = 50


def _chunks(items: Sequence[Any], size: int = CHUNK) -> Iterable[Sequence[Any]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _compact(s: Optional[str]) -> str:
    return re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", s or ""))


def _is_garbled_sonota_kifu(raw: Optional[str]) -> bool:
    comp = _compact(raw)
    if not comp:
        return False
    return bool(_GARBLED_SONOTA_KIFU_RE.fullmatch(comp) and ("寄" in comp or "附" in comp or "害" in comp))


def _update_row_name(
    cur: sqlite3.Cursor,
    table: str,
    raw_col: str,
    row_id: int,
    new_raw: str,
    new_clean: Optional[str] = None,
    *,
    entity_id: Optional[str] = None,
    name_entity_key: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
    apply: bool = False,
) -> int:
    clean_val = new_clean if new_clean is not None else _compact(new_raw)
    sets = [f"{raw_col} = ?", "cleaned_name = ?", "entity_id = ?", "name_entity_key = ?"]
    vals: List[Any] = [new_raw, clean_val, entity_id, name_entity_key]
    if extra:
        for k, v in extra.items():
            sets.append(f"{k} = ?")
            vals.append(v)
    vals.append(row_id)
    if apply:
        cur.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE id = ?", tuple(vals))
    return 1


def _clone_template_row(conn: sqlite3.Connection, table: str, template_id: int) -> Dict[str, Any]:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (template_id,)).fetchone()
    if row is None:
        raise RuntimeError(f"Template row not found: {table}.id={template_id}")
    return dict(row)


def _insert_row(conn: sqlite3.Connection, table: str, data: Dict[str, Any]) -> None:
    d = {k: v for k, v in data.items() if k != "id"}
    cols = list(d.keys())
    ph = ",".join("?" for _ in cols)
    conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({ph})", tuple(d[c] for c in cols))


def _replace_page_detail_rows(
    conn: sqlite3.Connection,
    table: str,
    report_uid: int,
    page_no: int,
    existing_ids: Sequence[int],
    rows_spec: Sequence[Dict[str, Any]],
    *,
    template_id: int,
    apply: bool,
) -> Tuple[int, int]:
    """Update existing_ids in-place and insert any additional rows using template_id metadata."""
    updated = 0
    inserted = 0
    tpl = _clone_template_row(conn, table, template_id)
    for idx, spec in enumerate(rows_spec):
        if idx < len(existing_ids):
            rid = existing_ids[idx]
            if apply:
                sets = [f"{k} = ?" for k in spec.keys()]
                vals = list(spec.values()) + [rid]
                conn.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE id = ?", tuple(vals))
            updated += 1
        else:
            if apply:
                new_row = dict(tpl)
                new_row["report_uid"] = report_uid
                new_row["page_no"] = page_no
                new_row["row_index"] = idx
                new_row["row_kind"] = "detail"
                new_row["entity_id"] = None
                new_row["name_entity_key"] = None
                new_row["confidence"] = 1.0
                new_row["confidence_flags"] = "[]"
                for k, v in spec.items():
                    new_row[k] = v
                _insert_row(conn, table, new_row)
            inserted += 1
    return updated, inserted


def run(base_db: Path, *, apply: bool) -> Dict[str, Any]:
    conn = sqlite3.connect(str(base_db), timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")

    stats: Dict[str, Any] = {
        "mode": "apply" if apply else "dry-run",
        "url_backfill_rows": 0,
        "url_backfill_uids": 0,
        "u22752_url": "",
        "garbled_sonota_kifu_other_agg": 0,
        "garbled_sonota_kifu_non_detail": 0,
        "boilerplate_non_detail": 0,
        "row_updates": 0,
        "row_inserts": 0,
    }

    try:
        # 1. PDF URL Backfill from r7_org_catalog.sample_pdf_url
        bf_rows = conn.execute(
            """
            SELECT pf.file_id, pf.report_uid, MIN(rc.sample_pdf_url) AS new_url
            FROM pdf_files pf
            JOIN r7_org_catalog rc ON rc.report_uid = pf.report_uid
            WHERE (pf.source_pdf_url IS NULL OR TRIM(pf.source_pdf_url) = '' OR pf.source_pdf_url NOT LIKE 'http%')
              AND rc.sample_pdf_url LIKE 'http%'
            GROUP BY pf.file_id, pf.report_uid
            ORDER BY pf.file_id
            """
        ).fetchall()
        url_updates = [(str(r["new_url"]).strip(), int(r["file_id"])) for r in bf_rows]
        stats["url_backfill_rows"] = len(url_updates)
        stats["url_backfill_uids"] = len({int(r["report_uid"]) for r in bf_rows})
        for r in bf_rows:
            if int(r["report_uid"]) == 22752:
                stats["u22752_url"] = str(r["new_url"]).strip()
        if apply and url_updates:
            for ch in _chunks(url_updates):
                with conn:
                    conn.executemany("UPDATE pdf_files SET source_pdf_url = ? WHERE file_id = ?", ch)
        if not stats["u22752_url"]:
            cur_u = conn.execute("SELECT source_pdf_url FROM pdf_files WHERE report_uid=22752 LIMIT 1").fetchone()
            stats["u22752_url"] = str(cur_u["source_pdf_url"] or "") if cur_u else ""

        # 2. Nationwide garbled その他の寄附 detail rows
        existing_oth_pages = {
            (int(r["report_uid"]), int(r["page_no"]))
            for r in conn.execute(
                """
                SELECT DISTINCT report_uid, page_no FROM form_07_donations
                WHERE row_kind = 'other_aggregate' AND COALESCE(amount, 0) > 0
                """
            ).fetchall()
        }
        garb_updates: List[Tuple[str, int]] = []
        for r in conn.execute("SELECT id, report_uid, page_no, donor_name_raw FROM form_07_donations WHERE row_kind='detail'").fetchall():
            if _is_garbled_sonota_kifu(r["donor_name_raw"]):
                key = (int(r["report_uid"]), int(r["page_no"]))
                new_kind = "page_subtotal" if key in existing_oth_pages else "other_aggregate"
                if new_kind == "other_aggregate":
                    existing_oth_pages.add(key)
                    stats["garbled_sonota_kifu_other_agg"] += 1
                else:
                    stats["garbled_sonota_kifu_non_detail"] += 1
                garb_updates.append((new_kind, int(r["id"])))
        if apply and garb_updates:
            for ch in _chunks(garb_updates):
                with conn:
                    conn.executemany(
                        "UPDATE form_07_donations SET row_kind = ?, entity_id = NULL, name_entity_key = NULL WHERE id = ?",
                        ch,
                    )

        # 3. Boilerplate / header / footnote rows -> non_detail
        boilerplate_targets: List[Tuple[str, List[int]]] = [
            ("form_05_grant_income", [34446, 38907, 47567, 60829, 61267, 64049]),
            (
                "form_11_party_payments",
                [
                    int(r[0])
                    for r in conn.execute(
                        "SELECT id FROM form_11_party_payments WHERE row_kind='detail' AND payer_name_raw LIKE '%対価の支払をした者の区分%'"
                    ).fetchall()
                ],
            ),
            (
                "form_04_loans",
                [
                    int(r[0])
                    for r in conn.execute(
                        "SELECT id FROM form_04_loans WHERE report_uid=2868 AND page_no=2 AND id BETWEEN 217 AND 229"
                    ).fetchall()
                ],
            ),
            ("form_15_political_expenses", [278338, 464976, 256098]),
            ("form_14_ordinary_expenses", [243669]),
            (
                "form_07_donations",
                [
                    562392, 562393, 562394, 562395,  # u2375 p.2 summary leaks
                    757872, 757874, 757916, 757918, 758011, 758051, 758053,  # u8545 footnotes
                    761403, 761404,  # u8630 p.27 garbage
                    602476, 602477, 602478, 602479, 602480, 602481, 602482,  # u5280 p.4 garbage
                ],
            ),
        ]
        for tbl, ids in boilerplate_targets:
            stats["boilerplate_non_detail"] += len(ids)
            if apply and ids:
                for ch in _chunks([(i,) for i in ids]):
                    with conn:
                        conn.executemany(
                            f"UPDATE {tbl} SET row_kind='page_subtotal', entity_id=NULL, name_entity_key=NULL WHERE id = ?",
                            ch,
                        )

        # 4. Visually verified row-level fixes (#88..#162)
        if apply:
            conn.execute("BEGIN")
        cur = conn.cursor()

        # #88 u9350 p.3 form_05
        stats["row_updates"] += _update_row_name(
            cur, "form_05_grant_income", "grantor_name_raw", 48449,
            "自由民主党秋田県第三選挙区支部", "自由民主党秋田県第三選挙区支部",
            entity_id="D000000012215", name_entity_key="自由民主党秋田県第三選挙区支部",
            extra={"office_address_raw": "大仙市大曲田町20-32", "date_iso": "2024-10-07"},
            apply=apply,
        )

        # #89 u9406 p.8/9 form_07
        for rid in (788462, 788494):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "松本 大", "松本大",
                extra={"address_raw": "東京都新宿区大京町28-1", "occupation_raw": "会社役員"},
                apply=apply,
            )

        # #90 u11892 p.41 form_15
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 464980,
            "株式会社ニュー・オータニ", "株式会社ニュー・オータニ",
            entity_id="8010001013240", name_entity_key="株式会社ニュー・オータニ",
            apply=apply,
        )
        # Note: u11892 p.41 PNG row 1 is 35,200 (matches existing 35200? Keep plan note checked!)
        # Wait: verify subtotal of u11892 p.41 PNG: 35,200 + 100,000 + 425,040 + 1,825,540 = 2,385,780 vs printed 2,702,580!
        # 352,000 + 100,000 + 425,040 + 1,825,540 = 2,702,580 EXACT!! Plan was RIGHT: 352000!
        if apply:
            cur.execute("UPDATE form_15_political_expenses SET amount = 352000 WHERE id = 464977")
        stats["row_updates"] += 1

        # #93 u11641 p.7 form_14
        stats["row_updates"] += _update_row_name(
            cur, "form_14_ordinary_expenses", "payee_name_raw", 221696,
            "GMOインターネット株式会社", "GMOインターネット株式会社",
            entity_id="1011001032872", name_entity_key="GMOインターネット株式会社",
            apply=apply,
        )

        # #103 u13654 p.3 form_05 (15 rows = 6,046,420 exact)
        f05_13654_rows = [
            (117060, "2025-02-27"), (50480, "2025-02-27"), (3000, "2025-02-27"),
            (144000, "2025-02-27"), (28800, "2025-02-27"), (16000, "2025-03-31"),
            (45000, "2025-03-31"), (240750, "2025-03-31"), (819830, "2025-03-31"),
            (33000, "2025-03-31"), (122500, "2025-07-25"), (8000, "2025-07-25"),
            (2118000, "2025-07-25"), (300000, "2025-07-25"), (2000000, "2025-07-25"),
        ]
        assert sum(a for a, _ in f05_13654_rows) == 6046420
        u, ins = _replace_page_detail_rows(
            conn, "form_05_grant_income", 13654, 3, [64050, 64051, 64052],
            [
                {
                    "grantor_name_raw": "日本看護連盟", "cleaned_name": "日本看護連盟",
                    "amount": a, "date_iso": dt, "office_address_raw": "東京都渋谷区神宮前5-8-2",
                    "entity_id": None, "name_entity_key": None,
                }
                for a, dt in f05_13654_rows
            ],
            template_id=64050, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #104 u2460 p.250 form_15 (15 rows = 7,931,084 exact)
        u2460_p250_spec = [
            (494648, "2025-06-23", "エクスモバイル(株)", "東京都新宿区新宿2-12-8 ACN新宿ビル9F", "事務所諸経費"),
            (75530, "2025-07-03", "大阪エムケイ(株)", "大阪市西成区北津守2-1-21", "事務所諸経費"),
            (77550, "2025-07-19", "大阪エムケイ(株)", "兵庫県芦屋市大原町2-6", "事務所諸経費"),
            (770000, "2025-07-22", "(株)イイダコーポレーション", "大東市中垣内6-7-19", "宣伝カー運行諸経費"),
            (178200, "2025-07-22", "(株)イイダコーポレーション", "大東市中垣内6-7-19", "宣伝カー運行諸経費"),
            (78100, "2025-07-25", "(有)アドセンターナカニシ", "摂津市鳥飼上3-20-9", "宣伝カー運行諸経費"),
            (770550, "2025-07-25", "大毎広告(株)", "大阪市北区梅田3-4-5 毎日新聞ビル", "広告代"),
            (742500, "2025-07-25", "(株)産経アドス", "大阪市浪速区湊町2-1-57 難波サンケイビル9F", "広告代"),
            (963600, "2025-07-25", "(株)東弘", "東京都千代田区平河町1-4-12 平河町センタービル2階", "広告代"),
            (1100000, "2025-07-25", "(株)ARSmile", "兵庫県神戸市中央区元町通6-7-9 秋毎ビル2F", "事務所諸経費"),
            (969705, "2025-08-08", "(株)讀賣連合広告社", "大阪市北区野崎町5-9 読売大阪ビル", "広告代"),
            (87832, "2025-08-08", "ダスキンレントオール大阪南港イベントセンター", "大阪市住之江区緑木2-5-53", "事務所諸経費"),
            (50820, "2025-08-08", "(株)ユニマットライフ 西大阪営業所", "大阪府大阪市浪速区稲荷1-9-14", "事務所諸経費"),
            (1499449, "2025-08-13", "日本図書輸送(株)", "東京都江東区新木場1-18-10", "宣伝カー運行諸経費"),
            (72600, "2025-08-13", "日本図書輸送(株)", "東京都江東区新木場1-18-10", "宣伝カー運行諸経費"),
        ]
        assert sum(r[0] for r in u2460_p250_spec) == 7931084
        u, ins = _replace_page_detail_rows(
            conn, "form_15_political_expenses", 2460, 250,
            list(range(256088, 256098)),  # 10 existing rows
            [
                {
                    "amount": a, "date_iso": dt, "payee_name_raw": nm,
                    "cleaned_name": _compact(nm.replace("(株)", "株式会社").replace("(有)", "有限会社")),
                    "address_raw": ad, "purpose_raw": pu,
                    "entity_id": None, "name_entity_key": None,
                }
                for a, dt, nm, ad, pu in u2460_p250_spec
            ],
            template_id=256089, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #113 u2460 p.251 form_15 (13 rows = 8,980,485 exact)
        u2460_p251_spec = [
            (119720, "2025-08-13", "日本図書輸送(株)", "東京都江東区新木場1-18-10", "宣伝カー運行諸経費"),
            (677531, "2025-08-13", "日本図書輸送(株)", "東京都江東区新木場1-18-10", "宣伝カー運行諸経費"),
            (948750, "2025-08-15", "(株)アド電通大阪", "大阪市北区堂島2-4-27 新藤田ビル", "広告代"),
            (116060, "2025-08-27", "(株)トヨタレンタリース大阪", "大阪市西区阿波座1-13-17", "事務所諸経費"),
            (5479424, "2025-08-28", "(株)アド電通大阪", "大阪市北区堂島2-4-27 新藤田ビル", "広告代"),
            (275000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "宣伝カー運行諸経費"),
            (110000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "宣伝カー運行諸経費"),
            (374000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "広告代"),
            (275000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "事務所諸経費"),
            (275000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "宣伝カー運行諸経費"),
            (110000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "デザイン代"),
            (110000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "デザイン代"),
            (110000, "2025-08-28", "クールビジョン", "大阪市西成区岸里2-11-11", "デザイン代"),
        ]
        assert sum(r[0] for r in u2460_p251_spec) == 8980485
        u, ins = _replace_page_detail_rows(
            conn, "form_15_political_expenses", 2460, 251,
            [256099, 256100],
            [
                {
                    "amount": a, "date_iso": dt, "payee_name_raw": nm,
                    "cleaned_name": _compact(nm.replace("(株)", "株式会社")),
                    "address_raw": ad, "purpose_raw": pu,
                    "entity_id": None, "name_entity_key": None,
                }
                for a, dt, nm, ad, pu in u2460_p251_spec
            ],
            template_id=256100, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #105 u11527 p.11 form_15 (15 rows = 351,803 exact)
        u11527_spec = [
            (11500, "2025-07-20", "(株)ジェイアール東海ツアーズ", "東京都中央区京橋1-5-8 三栄ビル2階", "乗車券代"),
            (16290, "2025-07-25", "和蔵", "姫路市豊沢町173", "会合飲食代"),
            (35420, "2025-07-25", "全日本空輸(株)", "東京都港区東新橋1-5-2 汐留シティセンター", "航空券代"),
            (24760, "2025-07-25", "(株)JTB国会内支店", "東京都千代田区永田町2-2-1 衆議院第一議員会館内地下4階", "乗車券代"),
            (27170, "2025-07-31", "鳥久", "東京都新宿区四谷1-7-27", "会合飲食代"),
            (19580, "2025-08-18", "(株)SIZEN", "東京都港区赤坂3-15-12-3F", "会合飲食代"),
            (15400, "2025-08-29", "かつら", "港区赤坂2-10-16", "会合飲食代"),
            (20600, "2025-09-05", "赤坂ゆうが", "東京都港区赤坂2-14-8 山口建設第一ビル1F", "会合飲食代"),
            (13500, "2025-09-05", "明石ニューワールド", "東京都港区新橋2-16-1 ニュー新橋ビル地下1階", "会合飲食代"),
            (15620, "2025-09-18", "かつら", "港区赤坂2-10-16", "会合飲食代"),
            (25200, "2025-09-27", "鉄板焼DANTE", "東京都港区赤坂2-14-9", "会合飲食代"),
            (35180, "2025-10-28", "串バーあ・うん", "東京都中央区月島3-4-5", "会合飲食代"),
            (47600, "2025-11-06", "(株)ダイヤモンドダイニング", "東京都港区芝4-1-23三田NNビル18階", "会合飲食代"),
            (24370, "2025-11-07", "まうまう四ツ谷", "東京都新宿区四谷1-10-2", "会合飲食代"),
            (19613, "2025-11-13", "千里香新宿店", "東京都新宿区歌舞伎町1-6-2 T-wingビル7F", "会合飲食代"),
        ]
        assert sum(r[0] for r in u11527_spec) == 351803
        u, ins = _replace_page_detail_rows(
            conn, "form_15_political_expenses", 11527, 11,
            list(range(425105, 425112)),  # 7 existing detail rows
            [
                {
                    "amount": a, "date_iso": dt, "payee_name_raw": nm,
                    "cleaned_name": _compact(nm.replace("(株)", "株式会社")),
                    "address_raw": ad, "purpose_raw": pu,
                    "entity_id": None, "name_entity_key": None,
                }
                for a, dt, nm, ad, pu in u11527_spec
            ],
            template_id=425109, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #107 u3198 p.79 form_15
        for rid in range(259808, 259820):
            ex: Dict[str, Any] = {"purpose_raw": "納付金", "address_raw": "大阪市天王寺区空堀町2-3"}
            if rid == 259817:
                ex["date_iso"] = "2025-10-31"
            elif rid == 259819:
                ex["date_iso"] = "2025-12-30"
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "日本共産党大阪府委員会", "日本共産党大阪府委員会", extra=ex, apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_15_political_expenses SET row_kind='page_subtotal' WHERE id=259820")
        stats["row_updates"] += 1

        # #108 u3859 p.29 / p.36 form_15
        for rid in (557806, 557807, 557809, 557810):
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "合同会社シュイ・コーポレーション", "合同会社シュイ・コーポレーション", apply=apply,
            )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 557808,
            "自由民主党箕面支部", "自由民主党箕面支部", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 263620,
            "自由民主党大阪府支部連合会", "自由民主党大阪府支部連合会",
            extra={"address_raw": "大阪市中央区平野町1-7-1", "purpose_raw": "自民党青年会会費"},
            apply=apply,
        )

        # #112 u7850 p.42 form_15
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 313531,
            "株式会社TETOTE", "株式会社TETOTE",
            entity_id="2360001029604", name_entity_key="株式会社TETOTE",
            extra={"amount": 11990000}, apply=apply,
        )
        if apply:
            cur.execute("UPDATE form_15_political_expenses SET date_iso='2025-08-08' WHERE id=313532")
        stats["row_updates"] += 1
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 313533,
            "株式会社近代美術", "株式会社近代美術", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 313534,
            "株式会社電通沖縄", "株式会社電通沖縄", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 313536,
            "株式会社ゼンコーポレーション", "株式会社ゼンコーポレーション",
            entity_id="4360001027531", name_entity_key="株式会社ゼンコーポレーション",
            apply=apply,
        )

        # #114/#115 u13160 p.23 form_15
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 480764,
            "都市センターホテル", "都市センターホテル",
            extra={"address_raw": "東京都千代田区平河町2-4-1", "purpose_raw": "会合費"}, apply=apply,
        )

        # #116 u13160 p.25 form_15
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 480786,
            "共同ピーアール株式会社", "共同ピーアール株式会社",
            entity_id="4010001041427", name_entity_key="共同ピーアール株式会社", apply=apply,
        )

        # #117-#122 イチニ株式会社 1010001169130
        for rid in (247660, 327983, 263866, 263869, 263870, 263871, 263873, 302779, 302780, 308392):
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "イチニ株式会社", "イチニ株式会社",
                entity_id="1010001169130", name_entity_key="イチニ株式会社", apply=apply,
            )
        for rid in (243679, 243682, 243686, 243688, 243692, 243693, 243698):
            stats["row_updates"] += _update_row_name(
                cur, "form_14_ordinary_expenses", "payee_name_raw", rid,
                "イチニ株式会社", "イチニ株式会社",
                entity_id="1010001169130", name_entity_key="イチニ株式会社", apply=apply,
            )
        # Companion cleanups on u3865 p.28, u1582 p.10, u7520 p.27
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 263868,
            "オノ・プランニング・オフィス株式会社", "オノ・プランニング・オフィス株式会社",
            extra={"date_iso": "2025-09-04"}, apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 263872,
            "富士広告株式会社", "富士広告株式会社", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 247662,
            "ISM株式会社", "ISM株式会社",
            entity_id="9240001035632", name_entity_key="ISM株式会社", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 247669,
            "埼玉県人会", "埼玉県人会", apply=apply,
        )
        for rid in (308384, 308393, 308395):
            ex = {"amount": 38890} if rid == 308395 else None
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "東京カラー印刷(株)", "東京カラー印刷株式会社",
                entity_id="9011801023948", name_entity_key="東京カラー印刷株式会社",
                extra=ex, apply=apply,
            )
        stats["row_updates"] += _update_row_name(
            cur, "form_15_political_expenses", "payee_name_raw", 308385,
            "(株)コーエー", "株式会社コーエー",
            entity_id="8050001027889", name_entity_key="株式会社コーエー", apply=apply,
        )
        for rid in (308386, 308390):
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "(株)シネマチック", "株式会社シネマチック", apply=apply,
            )

        # #125 u8271 p.23 form_15
        if apply:
            cur.execute("UPDATE form_15_political_expenses SET amount = 65280 WHERE id = 318868")
        stats["row_updates"] += 1

        # #126 u11790 p.37/48/49 form_15 (leave 458774 p.33 untouched!)
        for rid in (458832, 458890, 458892):
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                "株式会社ジェイアール西日本ホテル開発", "株式会社ジェイアール西日本ホテル開発", apply=apply,
            )

        # #127 u11685 p.4 form_07
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 9139707 WHERE id = 887777")
        stats["row_updates"] += 1

        # #128 u14438 p.5 form_07
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 1017671,
            "立憲民主党神奈川県参議院選挙区第4総支部", "立憲民主党神奈川県参議院選挙区第4総支部", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 1017672,
            "国民改革協議会", "国民改革協議会", apply=apply,
        )

        # #130/#133/#134 u8545 p.45/48/55/58 form_07
        for rid in range(757860, 757872):
            amt = 19000 if rid == 757866 else 23000
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "首藤 天信", "首藤天信",
                extra={"amount": amt, "address_raw": "横浜市都筑区仲町台2-14-5プリサイドビル仲町台2C", "occupation_raw": "県議会議員"},
                apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 272000 WHERE id = 757873")
        stats["row_updates"] += 1
        for rid in range(757904, 757916):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "高田 修平", "高田修平",
                extra={"address_raw": "横浜市南区宮元町2-39-1-1002", "occupation_raw": "横浜市議会議員"},
                apply=apply,
            )
        for rid in range(757998, 758010):
            ex = {"address_raw": "横浜市緑区鴨居5丁目28-6", "occupation_raw": "横浜市議会議員"}
            if rid == 758007:
                ex["amount"] = 23000
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "越久田 記子", "越久田記子", extra=ex, apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 272000 WHERE id = 758010")
        stats["row_updates"] += 1
        for rid in range(758039, 758051):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "田中 優希", "田中優希",
                extra={"address_raw": "横浜市中区南仲通1丁目13 アール・ケープラザ横浜関内223", "occupation_raw": "横浜市議会議員"},
                apply=apply,
            )

        # #132 u448 p.33 form_15
        u448_map = {
            507259: ("(株)グリーンオート", "株式会社グリーンオート", "神奈川県足柄上郡大井町上大井262-4"),
            507260: ("有限会社ハシモト石油", "有限会社ハシモト石油", "明石市大久保町大窪寒田渕867-1"),
            507261: ("有限会社フラット", "有限会社フラット", "明石市魚住町住吉2-11-1"),
            507263: ("坊勢渡船(有)", "有限会社坊勢渡船", "姫路市家島町坊勢488番地"),
            507264: ("有限会社フラット", "有限会社フラット", "明石市魚住町住吉2-11-1"),
            507265: ("有限会社ハシモト石油", "有限会社ハシモト石油", "明石市大久保町大窪寒田渕867-1"),
            507266: ("有限会社ハシモト石油", "有限会社ハシモト石油", "明石市大久保町大窪寒田渕867-1"),
            507267: ("有限会社フラット", "有限会社フラット", "明石市魚住町住吉2-11-1"),
            507269: ("イシモトコウイチ(スタジアス)", "イシモトコウイチ(スタジアス)", "神戸市西区櫨谷町菅野1355"),
            507270: ("有限会社フラット", "有限会社フラット", "明石市魚住町住吉2-11-1"),
            507271: ("有限会社フラット", "有限会社フラット", "明石市魚住町住吉2-11-1"),
            507272: ("中日本高速道路(株)", "中日本高速道路株式会社", "愛知県名古屋市中区錦2丁目18-19"),
            507273: ("有限会社ハシモト石油", "有限会社ハシモト石油", "明石市大久保町大窪寒田渕867-1"),
        }
        for rid, (raw_nm, cln_nm, addr) in u448_map.items():
            stats["row_updates"] += _update_row_name(
                cur, "form_15_political_expenses", "payee_name_raw", rid,
                raw_nm, cln_nm, extra={"address_raw": addr}, apply=apply,
            )

        # #142 u10284 p.5 form_07 (15 rows = 2,010,000 exact)
        u10284_spec = [
            (30000, "2025-01-10"), (200000, "2025-01-28"), (30000, "2025-02-10"),
            (350000, "2025-02-27"), (30000, "2025-03-10"), (350000, "2025-03-25"),
            (200000, "2025-03-31"), (30000, "2025-04-10"), (30000, "2025-05-12"),
            (30000, "2025-06-10"), (200000, "2025-06-16"), (100000, "2025-06-21"),
            (30000, "2025-07-10"), (200000, "2025-07-28"), (200000, "2025-07-28"),
        ]
        assert sum(a for a, _ in u10284_spec) == 2010000
        u, ins = _replace_page_detail_rows(
            conn, "form_07_donations", 10284, 5,
            [853491, 853492, 853493, 853494],
            [
                {
                    "donor_name_raw": "田中 愛国", "cleaned_name": "田中愛国",
                    "amount": a, "date_iso": dt, "address_raw": "佐世保市指方町3557",
                    "occupation_raw": "県議会議員", "entity_id": None, "name_entity_key": None,
                }
                for a, dt in u10284_spec
            ],
            template_id=853491, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #143 u14315 p.6 form_07
        u14315_map = {
            1016453: ("河上 森", "河上森", "富山市堀川町15-1"),
            1016460: ("串田 伸男", "串田伸男", "射水市小杉白石567-2"),
            1016461: ("土居 憲俊", "土居憲俊", "南砺市松木185"),
            1016462: ("上原 敏雄", "上原敏雄", "富山市星井町1-7-4"),
            1016463: ("高橋 佐多史", "高橋佐多史", "小矢部市芹川111"),
            1016464: ("砂原 大人", "砂原大人", "富山市高木西147"),
            1016465: ("黒澤 敏", "黒澤敏", "富山市綾田町3-12-26"),
        }
        for rid, (raw_nm, cln_nm, addr) in u14315_map.items():
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                raw_nm, cln_nm, extra={"address_raw": addr, "occupation_raw": "会社役員"}, apply=apply,
            )

        # #144 u8984 p.13 form_07 (9×拓進建設 + 6×辰巳開発 = 150,000 exact)
        u8984_p13_spec = [
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-04-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-05-26", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-06-30", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-07-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-08-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-09-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-10-27", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-11-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("拓進建設(株)", "拓進建設株式会社", 10000, "2025-12-25", "北九州市八幡西区竹末2-2-9", "村上茂樹"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-01-27", "北九州市八幡西区幸神4-7-636", "今村重記"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-02-25", "北九州市八幡西区幸神4-7-636", "今村重記"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-03-25", "北九州市八幡西区幸神4-7-636", "今村重記"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-04-25", "北九州市八幡西区幸神4-7-636", "今村重記"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-05-26", "北九州市八幡西区幸神4-7-636", "今村重記"),
            ("辰巳開発(株)", "辰巳開発株式会社", 10000, "2025-06-25", "北九州市八幡西区幸神4-7-636", "今村重記"),
        ]
        assert sum(r[2] for r in u8984_p13_spec) == 150000
        u, ins = _replace_page_detail_rows(
            conn, "form_07_donations", 8984, 13,
            list(range(769977, 769988)),  # 11 existing rows
            [
                {
                    "donor_name_raw": raw_nm, "cleaned_name": cln_nm, "amount": a,
                    "date_iso": dt, "address_raw": ad, "occupation_raw": oc,
                    "entity_id": None, "name_entity_key": None,
                }
                for raw_nm, cln_nm, a, dt, ad, oc in u8984_p13_spec
            ],
            template_id=769977, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 0 WHERE id = 769988")
        stats["row_updates"] += 1

        # #148 u8984 p.27 form_07 (3×アームズ + 8×川本建設工業 + 4×後藤組 = 110,000 exact)
        u8984_p27_spec = [
            ("(株)アームズ", "株式会社アームズ", 10000, "2025-10-27", "北九州市八幡西区本城学研台1-17-10", "久保嘉一"),
            ("(株)アームズ", "株式会社アームズ", 10000, "2025-11-25", "北九州市八幡西区本城学研台1-17-10", "久保嘉一"),
            ("(株)アームズ", "株式会社アームズ", 10000, "2025-12-25", "北九州市八幡西区本城学研台1-17-10", "久保嘉一"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-01-27", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-02-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-03-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-04-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-05-26", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-06-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-07-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("川本建設工業(株)", "川本建設工業株式会社", 5000, "2025-09-25", "北九州市八幡西区東筑2-4-8", "川本安子"),
            ("(有)後藤組", "有限会社後藤組", 10000, "2025-01-27", "中間市扇ヶ浦3-14-7", "後藤竜"),
            ("(有)後藤組", "有限会社後藤組", 10000, "2025-02-25", "中間市扇ヶ浦3-14-7", "後藤竜"),
            ("(有)後藤組", "有限会社後藤組", 10000, "2025-03-25", "中間市扇ヶ浦3-14-7", "後藤竜"),
            ("(有)後藤組", "有限会社後藤組", 10000, "2025-04-25", "中間市扇ヶ浦3-14-7", "後藤竜"),
        ]
        assert sum(r[2] for r in u8984_p27_spec) == 110000
        u, ins = _replace_page_detail_rows(
            conn, "form_07_donations", 8984, 27,
            list(range(770131, 770144)),  # 13 existing rows
            [
                {
                    "donor_name_raw": raw_nm, "cleaned_name": cln_nm, "amount": a,
                    "date_iso": dt, "address_raw": ad, "occupation_raw": oc,
                    "entity_id": None, "name_entity_key": None,
                }
                for raw_nm, cln_nm, a, dt, ad, oc in u8984_p27_spec
            ],
            template_id=770132, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #145/#158 u8630 p.27 form_07 id=761402
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 761402,
            "株式会社ベンハウス", "株式会社ベンハウス",
            entity_id="5020001015957", name_entity_key="株式会社ベンハウス",
            extra={"address_raw": "横浜市西区楠町10-1", "date_iso": "2025-12-26"}, apply=apply,
        )

        # #146 u8731 p.5 form_07
        for rid, nm, cln, ex in [
            (763455, "門脇 裕子", "門脇裕子", None),
            (763449, "齋藤 理帆", "斉藤理帆", None),
            (763454, "大野 典明", "大野典明", None),
            (763461, "久我 寛", "久我寛", None),
        ]:
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid, nm, cln, extra=ex, apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 310000 WHERE id = 763451")
            cur.execute("UPDATE form_07_donations SET amount = 50000 WHERE id = 763459")
        stats["row_updates"] += 2

        # #147/#151/#161/#162 u14290 all trailing ノ / 巴.高志 / 鈴木 產
        u14290_rows = cur.execute(
            """
            SELECT id, donor_name_raw, cleaned_name FROM form_07_donations
            WHERE report_uid = 14290
              AND (donor_name_raw LIKE '%ノ' OR cleaned_name LIKE '%ノ' OR id IN (1016210, 1016252))
            """
        ).fetchall()
        for r in u14290_rows:
            rid = int(r["id"])
            if rid == 1016210:
                new_raw, new_cln = "巴 高志", "巴高志"
            elif rid == 1016252:
                new_raw, new_cln = "鈴木 遼", "鈴木遼"
            else:
                new_raw = re.sub(r"[\s\u3000]*ノ+$", "", str(r["donor_name_raw"] or "")).strip()
                new_cln = _compact(new_raw)
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid, new_raw, new_cln, apply=apply,
            )

        # #149 u5280 p.4 form_07
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 100000, date_iso = '2025-03-10' WHERE id = 602474")
            cur.execute("UPDATE form_07_donations SET amount = 300000, date_iso = '2025-06-15' WHERE id = 602475")
        stats["row_updates"] += 2

        # #150 u11813 p.5 form_07
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 916507, "吉川 公章", "吉川公章", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 916503, "北 滋", "北滋", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 916505, "原子 修司", "原子修司", apply=apply,
        )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 20000 WHERE id = 916493")
        stats["row_updates"] += 1

        # #152 u1334 p.37 form_07
        for rid in (525309, 525313, 525314, 525317):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "宮田 一成", "宮田一成",
                entity_id="P000000016909", name_entity_key="宮田一成", apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 10000 WHERE id = 525310")
        stats["row_updates"] += 1

        # #153 u5744 p.24 form_07 (15 rows = 145,000 exact)
        u5744_spec = [
            ("三洋汽船(株)", "三洋汽船株式会社", 5000, "2025-12-08", "岡山県笠岡市美の浜9-64", "天野 雄二郎"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-01-07", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-02-06", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-03-06", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-04-08", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-05-08", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-06-06", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-07-08", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-08-06", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-09-08", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-10-07", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-11-06", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("天野産業(株)", "天野産業株式会社", 10000, "2025-12-08", "岡山県笠岡市七番町1-76", "天野 和彦"),
            ("片岡工業(株)", "片岡工業株式会社", 10000, "2025-01-07", "岡山県新見市新見325番地", "片岡 精一"),
            ("片岡工業(株)", "片岡工業株式会社", 10000, "2025-02-06", "岡山県新見市新見325番地", "片岡 精一"),
        ]
        assert sum(r[2] for r in u5744_spec) == 145000
        u, ins = _replace_page_detail_rows(
            conn, "form_07_donations", 5744, 24,
            [621003],
            [
                {
                    "donor_name_raw": raw_nm, "cleaned_name": cln_nm, "amount": a,
                    "date_iso": dt, "address_raw": ad, "occupation_raw": oc,
                    "entity_id": None, "name_entity_key": None,
                }
                for raw_nm, cln_nm, a, dt, ad, oc in u5744_spec
            ],
            template_id=621003, apply=apply,
        )
        stats["row_updates"] += u
        stats["row_inserts"] += ins

        # #154 u8492 p.31 form_11 (KEEP AMOUNTS UNCHANGED: 300k, 1M, 1M, 1M = 3.3M!)
        stats["row_updates"] += _update_row_name(
            cur, "form_11_party_payments", "payer_name_raw", 1503,
            "(株)ニトリ", "株式会社ニトリ", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_11_party_payments", "payer_name_raw", 1505,
            "(株)サン・オフィス", "株式会社サン・オフィス", apply=apply,
        )

        # #155 u9524 p.137 form_07 (KEEP AMOUNTS UNCHANGED: 1k, 1k, 6k -> subtotal 488k!)
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 805490,
            "林 美予子", "林美予子", extra={"occupation_raw": "無職"}, apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 805483,
            "今村 寧", "今村寧", apply=apply,
        )

        # #156 u8585 p.8 form_07 (12 rows コーケン住宅販売 = 240,000 exact)
        for rid in range(759135, 759147):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "コーケン住宅販売(株)", "コーケン住宅販売株式会社",
                extra={"address_raw": "川崎市高津区梶ヶ谷2-8-23", "occupation_raw": "井出 敏子"}, apply=apply,
            )
        if apply:
            cur.execute("UPDATE form_07_donations SET amount = 0 WHERE id = 759148")
        stats["row_updates"] += 1

        # #157 u1334 p.55 & p.56 form_07 (12 rows -> 株式会社アイ・ティ・スカイ 4010001089945)
        for rid in list(range(525579, 525586)) + list(range(525587, 525592)):
            stats["row_updates"] += _update_row_name(
                cur, "form_07_donations", "donor_name_raw", rid,
                "株式会社アイ・ティ・スカイ", "株式会社アイ・ティ・スカイ",
                entity_id="4010001089945", name_entity_key="株式会社アイ・ティ・スカイ", apply=apply,
            )

        # #159 u637 p.3 form_07
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 972745, "森口 一也", "森口一也", apply=apply,
        )
        stats["row_updates"] += _update_row_name(
            cur, "form_07_donations", "donor_name_raw", 972742, "山川 徹", "山川徹", apply=apply,
        )

        if apply:
            conn.commit()
    except Exception:
        if apply and conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply Drop 213 ocr_feedback fixes and PDF URL backfill.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--dry-run", action="store_true")
    grp.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    res = run(Path(args.base_db), apply=bool(args.apply))
    import json
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
