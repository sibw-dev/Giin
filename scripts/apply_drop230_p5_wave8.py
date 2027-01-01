# -*- coding: utf-8 -*-
"""Drop 230: Surgical idempotent repairs for P5 Wave 8 visually verified rows (200 DPI).

Default mode is --dry-run (read-only counts). Pass --execute to write atomically.
Run twice against any DB to verify Run 2 reports strict 0 across all counters.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso

configure_utf8_stdio()

# Verified row updates:
# (table, id, report_uid, name_col, addr_col_or_None, target_name, target_addr_or_None, target_amount_or_None, target_date_or_None, target_eid)
ROW_UPDATES: Tuple[
    Tuple[str, int, int, str, Optional[str], str, Optional[str], Optional[int], Optional[str], str], ...
] = (
    # A2: D000000055316 公明党長崎県木都 -> 公明党長崎県本部 (r10136 p12, ¥2,025,000)
    ("form_15_political_expenses", 589466, 10136, "payee_name_raw", "address_raw", "公明党長崎県本部", "長崎市中町5-5", 2025000, None, "D000000014740"),

    # B3: D000000055039 石塚慶地域活性化研究会 山形県鶴岡市新形町II-19 -> split name/addr (r5050 p9)
    ("form_15_political_expenses", 586340, 5050, "payee_name_raw", "address_raw", "石塚慶地域活性化研究会", "山形県鶴岡市新形町11-19", None, None, "D000000028093"),
    ("form_15_political_expenses", 586342, 5050, "payee_name_raw", "address_raw", "石塚慶地域活性化研究会", "山形県鶴岡市新形町11-19", None, None, "D000000028093"),

    # B3: D000000010171 全国賃貸住宅経営者政治連盟2025 年令曹 (r8145 p8, ¥420,000)
    ("form_15_political_expenses", 316958, 8145, "payee_name_raw", "address_raw", "全国賃貸住宅経営者政治連盟", "東京都中央八重洲1-3-7-19F", 420000, None, "D000000028300"),

    # A2 + page sweep: r4862 p24 (自由民主党山口県参議院選挙区第一支部, 200 DPI verified all 9 truncated/corrupt rows + 清流会)
    ("form_15_political_expenses", 584939, 4862, "payee_name_raw", "address_raw", "自由民主党北海道参議院選挙区第二支部", "札幌市中央区大通西3-8-1桂和大通ビル51-10F", 100000, None, "D000000029416"),
    ("form_15_political_expenses", 584940, 4862, "payee_name_raw", "address_raw", "自由民主党北海道参議院選挙区第五支部", "札幌市中央区大通西10丁目南大通ビル4F", 100000, None, "D000000029414"),
    ("form_15_political_expenses", 584941, 4862, "payee_name_raw", "address_raw", "自由民主党栃木県参議院選挙区第二支部", "栃木県塩谷郡高根沢町光陽台1-1-2サンヒルシティ内", 100000, None, "D000000009400"),
    ("form_15_political_expenses", 584942, 4862, "payee_name_raw", "address_raw", "清流会", "東京都千代田区永田町2-1-1参議院議員会館1124号室", 100000, None, "D000000023603"),
    ("form_15_political_expenses", 584944, 4862, "payee_name_raw", "address_raw", "自由民主党千葉県参議院選挙区第四支部", "千葉県千葉市中央区場町2-13千葉自由民主会館301号", 100000, None, "D000000002069"),
    ("form_15_political_expenses", 584946, 4862, "payee_name_raw", "address_raw", "自由民主党大分県参議院選挙区第二支部", "大分県大分市寿町5-24カーサP4-101", 100000, None, "D000000052965"),
    ("form_15_political_expenses", 584947, 4862, "payee_name_raw", "address_raw", "自由民主党石川県参議院選挙区第三支部", "石川県金沢市鞍月3-127AXIS鞍月1-B", 100000, None, "D000000006418"),
    ("form_15_political_expenses", 584951, 4862, "payee_name_raw", "address_raw", "自由民主党愛知県参議院選挙区第五支部", "刈谷市一ッ木町8丁目11-2", 100000, None, "D000000007905"),
    ("form_15_political_expenses", 584953, 4862, "payee_name_raw", "address_raw", "自由民主党熊本県参議院選挙区第二支部", "熊本県熊本市東区小山6-2-2", 100000, None, "D000000000354"),
    ("form_15_political_expenses", 584957, 4862, "payee_name_raw", "address_raw", "自由民主党宮崎県参議院選挙区第二支部", "宮崎県都城市妻ケ丘町48-12", 100000, None, "D000000052049"),

    # A2: D000000055253 自由民主党秋田県参議院選挙区第 -> 第二支部 (r9359 p35, ¥100,000)
    ("form_15_political_expenses", 589120, 9359, "payee_name_raw", "address_raw", "自由民主党秋田県参議院選挙区第二支部", "秋田市山王3-1-7", 100000, None, "D000000052083"),

    # A2 + page sweep: r9199 p4 & p5 (自由民主党福島県参議院選挙区第四支部, 200 DPI verified)
    ("form_05_grant_income", 68329, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 8920, None, "D000000011968"),
    ("form_05_grant_income", 68330, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 8830, None, "D000000011968"),
    ("form_05_grant_income", 68331, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 8040, None, "D000000011968"),
    ("form_05_grant_income", 68332, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 9850, None, "D000000011968"),
    ("form_05_grant_income", 68333, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 56868, None, "D000000011968"),
    ("form_05_grant_income", 68334, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 11670, None, "D000000011968"),
    ("form_05_grant_income", 68335, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 7170, None, "D000000011968"),
    ("form_05_grant_income", 68336, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 27670, None, "D000000011968"),
    ("form_05_grant_income", 68337, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 21900, None, "D000000011968"),
    ("form_05_grant_income", 68338, 9199, "grantor_name_raw", "office_address_raw", "自由民主党福島県参議院選挙区第五支部", "福島県郡山市富久山町久保田字久保田227番地1", 8140, None, "D000000011968"),
    ("form_05_grant_income", 68340, 9199, "grantor_name_raw", "office_address_raw", "自由民主党神奈川県第十一選挙区支部", "神奈川県横須賀市小川町13 宇野ビル3階", 20000, None, "D000000001662"),
    ("form_05_grant_income", 68341, 9199, "grantor_name_raw", "office_address_raw", "自由民主党東京都参議院比例区第三十八支部", "東京都港区新橋3-5-2 新橋OWKビル6階", 20000, None, "D000000023698"),
    ("form_05_grant_income", 68342, 9199, "grantor_name_raw", "office_address_raw", "自由民主党埼玉県参議院選挙区第五支部", "埼玉県さいたま市浦和区高砂3-12-24 小峰ビル3", 20000, None, "D000000002879"),

    # D: r1055 p6 (武部新後援会総連合, rows 2..10 = 自由民主党北海道第十二選挙区支部, ¥15,000,000)
    ("form_07_donations", 1086861, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/1/5", "D000000029336"),
    ("form_07_donations", 1086862, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/2/3", "D000000029336"),
    ("form_07_donations", 1086863, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/3/3", "D000000029336"),
    ("form_07_donations", 1086864, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/4/1", "D000000029336"),
    ("form_07_donations", 1086865, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 1000000, "R7/5/1", "D000000029336"),
    ("form_07_donations", 1086866, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 1000000, "R7/6/2", "D000000029336"),
    ("form_07_donations", 1086867, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/7/1", "D000000029336"),
    ("form_07_donations", 1086868, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 1000000, "R7/11/3", "D000000029336"),
    ("form_07_donations", 1086869, 1055, "donor_name_raw", "address_raw", "自由民主党北海道第十二選挙区支部", "北海道北見市とん田東町603番地1", 2000000, "R7/12/1", "D000000029336"),

    # D: r2698 p4 (大晃会, rease ¥10,011,000 -> あべ俊子政策研究会 ¥200,000 x2)
    ("form_07_donations", 1089237, 2698, "donor_name_raw", "address_raw", "あべ俊子政策研究会", "東京都千代田区永田町2-2-1 衆議院第一議員会館514号室", 200000, "R7/5/28", "D000000007088"),
    ("form_07_donations", 1089238, 2698, "donor_name_raw", "address_raw", "あべ俊子政策研究会", "東京都千代田区永田町2-2-1 衆議院第一議員会館514号室", 200000, "R7/10/20", "D000000007088"),

    # D: r9000 p8 清流 1月1111 -> 清流会 (松山政司, D000000023603, ¥5,000,000)
    ("form_07_donations", 1094382, 9000, "donor_name_raw", "address_raw", "清流会", "東京都千代田区永田町2-1-1-1124", 5000000, "R7/5/30", "D000000023603"),

    # D: r16367 p7 自由民主党宮城県参議院選挙区第二支部会計責任者畠山耕 -> strip title/person
    ("form_15_political_expenses", 592601, 16367, "payee_name_raw", "address_raw", "自由民主党宮城県参議院選挙区第二支部", "宮城県仙台市宮城野区宮城野1-12-15", 4570000, None, "D000000031981"),

    # D: r89 p48 自由民主党三重県参議院選挙区第士博一文部 -> 第一支部
    ("form_15_political_expenses", 580274, 89, "payee_name_raw", "address_raw", "自由民主党三重県参議院選挙区第一支部", "四日市市久保田2-8-1-103", 3000000, None, "D000000013655"),

    # D: r14467 p5 (しずか後援会, 志△エス/志△スエ/一半△スエ -> 一麦会 ¥2.6M x3)
    ("form_07_donations", 1101115, 14467, "donor_name_raw", "address_raw", "一麦会", "秋田県秋田市御野場1-1-9", 2600000, "R7/4/1", "D000000052081"),
    ("form_07_donations", 1101116, 14467, "donor_name_raw", "address_raw", "一麦会", "秋田県秋田市御野場1-1-9", 2600000, "R7/8/6", "D000000052081"),
    ("form_07_donations", 1101117, 14467, "donor_name_raw", "address_raw", "一麦会", "秋田県秋田市御野場1-1-9", 2600000, "R7/12/1", "D000000052081"),

    # D: r10513 p27 自由民主党長野県参議院選挙区 -> 第一支部 (¥2,500,000)
    ("form_15_political_expenses", 589875, 10513, "payee_name_raw", "address_raw", "自由民主党長野県参議院選挙区第一支部", "長野市南県町1001-3ロワール丸ビル401", 2500000, None, "D000000014062"),

    # D: r9261 p4 (参政党秋田県支部連合会, A TL N. Lart & garbled rows -> 参政党本部 D000000028465)
    ("form_05_grant_income", 68368, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 1500000, "R7/3/31", "D000000028465"),
    ("form_05_grant_income", 68370, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 2500000, "R7/6/13", "D000000028465"),
    ("form_05_grant_income", 68372, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 3000000, "R7/6/20", "D000000028465"),
    ("form_05_grant_income", 68373, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 95000, "R7/7/31", "D000000028465"),
    ("form_05_grant_income", 68374, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 18000, "R7/8/29", "D000000028465"),
    ("form_05_grant_income", 68375, 9261, "grantor_name_raw", "office_address_raw", "参政党本部", "東京都港区赤坂3丁目4-3 5階", 155500, "R7/10/31", "D000000028465"),

    # D: r5899 p3 (参政党島根県支部連合会, 9 garbled 参政党 rows -> 参政党 D000000028465)
    ("form_05_grant_income", 68188, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 118000, "R7/1/31", "D000000028465"),
    ("form_05_grant_income", 68189, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 500000, "R7/2/7", "D000000028465"),
    ("form_05_grant_income", 68190, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 1000000, "R7/3/31", "D000000028465"),
    ("form_05_grant_income", 68191, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 109000, "R7/4/30", "D000000028465"),
    ("form_05_grant_income", 68192, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 2500000, "R7/6/13", "D000000028465"),
    ("form_05_grant_income", 68193, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 3000000, "R7/6/20", "D000000028465"),
    ("form_05_grant_income", 68194, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 128000, "R7/7/31", "D000000028465"),
    ("form_05_grant_income", 68199, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 159500, "R7/10/31", "D000000028465"),
    ("form_05_grant_income", 68200, 5899, "grantor_name_raw", "office_address_raw", "参政党", "東京都港区赤坂三丁目4番3号", 500000, "R7/11/28", "D000000028465"),

    # D: r9271 p4 (日本共産党雄平地区委員会, 日本兵庫田本兵庫 & '%' -> 日本共産党秋田県委員会 D000000012172)
    ("form_05_grant_income", 68531, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 517675, "2025.1.31", "D000000012172"),
    ("form_05_grant_income", 68532, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 483710, "2025.2.28", "D000000012172"),
    ("form_05_grant_income", 68533, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 669213, "2025.3.31", "D000000012172"),
    ("form_05_grant_income", 68534, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 483854, "2025.5.30", "D000000012172"),
    ("form_05_grant_income", 68535, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 483220, "2025.6.30", "D000000012172"),
    ("form_05_grant_income", 68536, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 481870, "2025.7.31", "D000000012172"),
    ("form_05_grant_income", 68537, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 475675, "2025.8.29", "D000000012172"),
    ("form_05_grant_income", 68538, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 475595, "2025.9.30", "D000000012172"),
    ("form_05_grant_income", 68539, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 473360, "2025.10.31", "D000000012172"),
    ("form_05_grant_income", 68540, 9271, "grantor_name_raw", "office_address_raw", "日本共産党秋田県委員会", "秋田市中通1丁目5-19", 513792, "2025.11.28", "D000000012172"),

    # D: r14371 p4 (イーグル会, null ditto rows -> 越鷲会 D000000032334)
    ("form_07_donations", 1101072, 14371, "donor_name_raw", "address_raw", "越鷲会", "長岡市大島本町4丁目104-23", 700000, "R7/12/3", "D000000032334"),
    ("form_07_donations", 1101073, 14371, "donor_name_raw", "address_raw", "越鷲会", "長岡市大島本町4丁目104-23", 850000, "R7/12/8", "D000000032334"),
    ("form_07_donations", 1101074, 14371, "donor_name_raw", "address_raw", "越鷲会", "長岡市大島本町4丁目104-23", 300000, "R7/12/22", "D000000032334"),
)

# Confirmed bogus merged/subtotal rows to DELETE: (table, id, report_uid)
ROW_DELETES: Tuple[Tuple[str, int, int], ...] = (
    ("form_07_donations", 1089239, 2698),   # その他の番附{ (¥400,000 footer leak)
    ("form_05_grant_income", 68371, 9261),  # A TL N. Lart (¥4,000,000 merged duplicate of rows 3+5)
    ("form_07_donations", 1101075, 14371),  # 科 pl (¥4,600,000 subtotal 計 line)
    ("form_07_donations", 1101076, 14371),  # その他の寄附 (footer leak)
)

# Stale orphan entities to remove ONLY if zero references remain across all tables
ORPHAN_CANDIDATES: Tuple[str, ...] = (
    "D000000055316", "D000000054943", "D000000054944", "D000000054945",
    "D000000054946", "D000000054947", "D000000054948", "D000000054950",
    "D000000055253", "D000000055111", "D000000055107", "D000000055108",
    "D000000055109", "D000000055110", "D000000055112", "D000000055113",
    "D000000055114", "D000000055115", "D000000055116", "D000000055117",
    "D000000055118", "D000000055119", "D000000055039", "D000000010171",
    "D000000054793", "D000000054794", "D000000054795", "D000000054886",
    "D000000054887", "D000000055090", "D000000054941", "D000000054639",
    "D000000055129", "D000000055130", "D000000055131", "D000000055338",
    "D000000055147", "D000000055148", "D000000055150", "D000000055050",
    "D000000055051", "D000000055052", "D000000055053", "D000000055054",
    "D000000055055", "D000000055056", "D000000055058", "D000000055059",
    "D000000055168", "D000000056102", "D000000056130",
)


def _all_entity_ref_columns(conn: sqlite3.Connection) -> List[Tuple[str, str]]:
    refs: List[Tuple[str, str]] = []
    for (tbl,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        if tbl in ("entities", "entity_clusters", "entity_sequences") or tbl.startswith("core_"):
            continue
        for c in conn.execute(f"PRAGMA table_info({tbl})").fetchall():
            if c[1] in ("entity_id", "org_entity_id"):
                refs.append((tbl, c[1]))
    return refs


def _table_cols(conn: sqlite3.Connection, tbl: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}


def _check_dangling(conn: sqlite3.Connection, ref_cols: List[Tuple[str, str]]) -> Dict[str, int]:
    dangling: Dict[str, int] = {}
    for tbl, col in ref_cols:
        cnt = conn.execute(
            f"SELECT COUNT(*) FROM {tbl} t WHERE t.{col} IS NOT NULL AND t.{col} != '' "
            f"AND NOT EXISTS (SELECT 1 FROM entities e WHERE e.entity_id = t.{col})"
        ).fetchone()[0]
        if cnt:
            dangling[f"{tbl}.{col}"] = int(cnt)
    return dangling


def apply_drop230_wave8(base_db_path: Path, execute: bool = False) -> Dict[str, Any]:
    if execute:
        conn = sqlite3.connect(str(base_db_path), timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
    else:
        conn = sqlite3.connect(f"file:{base_db_path.resolve()}?mode=ro", uri=True, timeout=60.0)
        conn.execute("PRAGMA busy_timeout=60000")

    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry_run",
        "row_updates": 0,
        "row_deletes": 0,
        "entity_renames": 0,
        "deleted_zero_ref_entities": 0,
        "dangling_after": {},
    }
    try:
        existing_tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        col_cache = {t: _table_cols(conn, t) for t in existing_tables}
        touched_eids: set[str] = set(ORPHAN_CANDIDATES)
        now = utc_now_iso()

        # 1. Row updates
        for tbl, rid, uid, name_col, addr_col, tgt_name, tgt_addr, tgt_amt, tgt_date, tgt_eid in ROW_UPDATES:
            if tbl not in existing_tables:
                continue
            cols = col_cache[tbl]
            if name_col not in cols:
                continue
            # Ensure target entity exists before linking (safety guard on partial fixtures)
            tgt_exists = conn.execute("SELECT 1 FROM entities WHERE entity_id = ?", (tgt_eid,)).fetchone() is not None
            sel = [name_col, "entity_id"]
            if addr_col and addr_col in cols:
                sel.append(addr_col)
            if tgt_amt is not None and "amount" in cols:
                sel.append("amount")
            if tgt_date is not None and "date_str" in cols:
                sel.append("date_str")
            row = conn.execute(
                f"SELECT {', '.join(sel)} FROM {tbl} WHERE id = ? AND report_uid = ?",
                (rid, uid),
            ).fetchone()
            if row is None:
                continue
            idx = 0
            cur_name = row[idx]; idx += 1
            cur_eid = row[idx]; idx += 1
            cur_addr = row[idx] if (addr_col and addr_col in cols) else None
            if addr_col and addr_col in cols:
                idx += 1
            cur_amt = row[idx] if (tgt_amt is not None and "amount" in cols) else None
            if tgt_amt is not None and "amount" in cols:
                idx += 1
            cur_date = row[idx] if (tgt_date is not None and "date_str" in cols) else None

            eff_eid = tgt_eid if tgt_exists else cur_eid
            needs_update = (
                (cur_name or "") != tgt_name
                or (eff_eid or "") != (cur_eid or "")
                or (tgt_addr is not None and addr_col and addr_col in cols and (cur_addr or "") != tgt_addr)
                or (tgt_amt is not None and "amount" in cols and cur_amt != tgt_amt)
                or (tgt_date is not None and "date_str" in cols and (cur_date or "") != tgt_date)
            )
            if not needs_update:
                continue
            stats["row_updates"] += 1
            if cur_eid:
                touched_eids.add(str(cur_eid))
            if execute:
                sets = [f"{name_col} = ?"]
                params: List[Any] = [tgt_name]
                if tgt_exists:
                    sets.append("entity_id = ?")
                    params.append(tgt_eid)
                if "cleaned_name" in cols:
                    sets.append("cleaned_name = ?")
                    params.append(tgt_name)
                if "name_entity_key" in cols:
                    sets.append("name_entity_key = ?")
                    params.append(tgt_name.replace(" ", "").replace("\u3000", ""))
                if tgt_addr is not None and addr_col and addr_col in cols:
                    sets.append(f"{addr_col} = ?")
                    params.append(tgt_addr)
                if tgt_amt is not None and "amount" in cols:
                    sets.append("amount = ?")
                    params.append(int(tgt_amt))
                if tgt_date is not None and "date_str" in cols:
                    sets.append("date_str = ?")
                    params.append(tgt_date)
                params.extend([rid, uid])
                conn.execute(
                    f"UPDATE {tbl} SET {', '.join(sets)} WHERE id = ? AND report_uid = ?",
                    tuple(params),
                )

        # 2. Bogus merged/subtotal row deletes
        for tbl, rid, uid in ROW_DELETES:
            if tbl not in existing_tables:
                continue
            row = conn.execute(f"SELECT entity_id FROM {tbl} WHERE id = ? AND report_uid = ?", (rid, uid)).fetchone()
            if row is None:
                continue
            stats["row_deletes"] += 1
            if row[0]:
                touched_eids.add(str(row[0]))
            if execute:
                conn.execute(f"DELETE FROM {tbl} WHERE id = ? AND report_uid = ?", (rid, uid))

        # 3. Clean up strictly zero-ref orphan entities (batched IN-clause per table/col)
        ref_cols = _all_entity_ref_columns(conn)
        orphan_check_ids = sorted(
            eid for eid in touched_eids if eid.startswith("D") and eid in ORPHAN_CANDIDATES
        )
        if orphan_check_ids:
            ph = ",".join("?" for _ in orphan_check_ids)
            existing_orphans = {
                str(r[0])
                for r in conn.execute(
                    f"SELECT entity_id FROM entities WHERE entity_id IN ({ph})",
                    tuple(orphan_check_ids),
                ).fetchall()
            }
        else:
            existing_orphans = set()
        if existing_orphans:
            eo_list = sorted(existing_orphans)
            eo_ph = ",".join("?" for _ in eo_list)
            ref_counts: Dict[str, int] = {eid: 0 for eid in eo_list}
            for tbl, col in ref_cols:
                for eid_val, cnt in conn.execute(
                    f"SELECT {col}, COUNT(*) FROM {tbl} WHERE {col} IN ({eo_ph}) GROUP BY {col}",
                    tuple(eo_list),
                ).fetchall():
                    if eid_val is not None:
                        ref_counts[str(eid_val)] = ref_counts.get(str(eid_val), 0) + int(cnt)
            for eid in eo_list:
                if ref_counts.get(eid, 0) == 0:
                    stats["deleted_zero_ref_entities"] += 1
                    if execute:
                        if "entity_clusters" in existing_tables:
                            conn.execute("DELETE FROM entity_clusters WHERE entity_id = ?", (eid,))
                        conn.execute("DELETE FROM entities WHERE entity_id = ?", (eid,))
                        _ = now

        if execute:
            conn.commit()
        stats["dangling_after"] = _check_dangling(conn, ref_cols)
    finally:
        conn.close()
    return stats


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Drop 230 P5 Wave 8 idempotent base.db fixer.")
    ap.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args(argv)
    res = apply_drop230_wave8(Path(args.base_db), execute=bool(args.execute))
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
    if res["dangling_after"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
