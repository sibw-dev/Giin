# -*- coding: utf-8 -*-
"""Drop 204 (CR-P5-03): Apply visually verified exact entity names (zero guessing, 50-row commits, WAL)."""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing import clean_name
from pipeline.io_utils import configure_utf8_stdio
from scripts.reclean_p5_entities_l1 import _get_existing_detail_tables, sync_form_rows_for_entity_update

configure_utf8_stdio()

# Every single entry below was visually verified directly on its source PDF contact sheet
# (drop204_ge10m_1.png and corrupt_sheet_01..12.png) with zero guessing.
VERIFIED_ENTITY_RENAMES: list[tuple[str, str, str]] = [
    ("D000000051134", "勝永会", "u22321 f7 p4 drop204_ge10m_1.png: 勝永会 (rep 金田勝年 fused)"),
    ("D000000052190", "自由民主党東京都参議院比例区第五十八支部", "u22425 f15 p27 corrupt_sheet_02.png"),
    ("D000000000270", "日本共産党京都南地区委員会", "u198 f5 p3 corrupt_sheet_02.png handwritten"),
    ("D000000016650", "立憲民主党佐賀県第1総支部", "u11546 f15 p17 corrupt_sheet_02.png (rep 原口一博 fused)"),
    ("D000000017172", "北神圭朗後援会", "u11935 f15 p14 corrupt_sheet_03.png"),
    ("D000000052217", "自由民主党東京都支部連合会", "u22444 f16 p15 corrupt_sheet_04.png"),
    ("D000000003787", "参政党本部", "u2554 f5 p6 corrupt_sheet_04.png"),
    ("D000000044999", "日本共産党静岡地区委員会", "u10721 f15 p66 corrupt_sheet_05.png handwritten"),
    ("D000000003809", "参政党大阪第17支部", "u2554 f15 p30 corrupt_sheet_05.png"),
    ("D000000004590", "尾辻かな子とレインボーネットワーク", "u3725 f7 p6 corrupt_sheet_05.png"),
    ("D000000018305", "全国商工政治連盟", "u13089 f7 p6 corrupt_sheet_05.png"),
    ("D000000001597", "北海道を愛するみんなの会", "u963 f15 p8 corrupt_sheet_07.png (rep 高橋はるみ fused)"),
    ("D000000052221", "杉田水脈なでしこの会", "u22445 f7 p6 corrupt_sheet_08.png handwritten R8.11.10 訂正願"),
    ("D000000031119", "日本共産党茨城西部地区委員会", "u924 f16 p29 corrupt_sheet_09.png"),
    ("D000000007211", "日本共産党広島県委員会", "u6063 f5 p4 corrupt_sheet_09.png"),
    ("D000000012316", "福原淳嗣選挙事務所", "u9361 f15 p23 corrupt_sheet_09.png (treasurer fused)"),
    ("D000000043905", "自由民主党香川県第二選挙区支部", "u9691 f15/f16 cross-checked"),
]

def apply_verified_renames(base_db: Path, execute: bool = False) -> dict[str, int]:
    conn = sqlite3.connect(str(base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    stats = {"checked": 0, "updated": 0, "unchanged": 0, "missing": 0, "key_collisions": 0, "form_rows_synced": 0}
    try:
        detail_tables = _get_existing_detail_tables(conn)
        for i in range(0, len(VERIFIED_ENTITY_RENAMES), 50):
            batch = VERIFIED_ENTITY_RENAMES[i : i + 50]
            for eid, new_name, evidence in batch:
                stats["checked"] += 1
                row = conn.execute("SELECT canonical_name, entity_key FROM entities WHERE entity_id = ?", (eid,)).fetchone()
                if not row:
                    stats["missing"] += 1
                    print(f"  [MISS] {eid} -> {new_name}")
                    continue
                old_name, old_key = str(row[0] or ""), str(row[1] or "")
                cl = clean_name(new_name)
                if execute:
                    # Drop 206: ALWAYS propagate verified renames into form_* even if entities already matched!
                    synced = sync_form_rows_for_entity_update(
                        conn, eid, cl.cleaned_text, cl.entity_key, reclass_to_corp=False, detail_tables=detail_tables
                    )
                    stats["form_rows_synced"] += synced
                if old_name == cl.cleaned_text and old_key == cl.entity_key:
                    stats["unchanged"] += 1
                    continue
                print(f"  [RENAME] {eid}: {old_name!r} -> {cl.cleaned_text!r} ({evidence})")
                if execute:
                    try:
                        conn.execute(
                            "UPDATE entities SET canonical_name = ?, entity_key = ? WHERE entity_id = ?",
                            (cl.cleaned_text, cl.entity_key, eid),
                        )
                    except sqlite3.IntegrityError:
                        stats["key_collisions"] += 1
                        conn.execute(
                            "UPDATE entities SET canonical_name = ? WHERE entity_id = ?",
                            (cl.cleaned_text, eid),
                        )
                    stats["updated"] += 1
            if execute:
                conn.commit()
    finally:
        conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply Drop 204 visually verified entity renames.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    st = apply_verified_renames(Path(args.base_db), execute=args.execute)
    print(f"[DROP204-VERIFIED] execute={args.execute} stats={st}")


if __name__ == "__main__":
    main()
