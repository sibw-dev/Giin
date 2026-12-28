# -*- coding: utf-8 -*-
"""
scripts/apply_drop208_verified_fixes.py - Drop 208 Part A ($0):
Apply visually verified >=¥5M row-level & entity-level fixes plus hardened strict auto_hits
atomically into BOTH `entities` and `form_*` detail tables (preventing core_etl boomerang).

Safety guarantees (AGENTS.md §2 & §3):
- Zero guessing: every override in this file was visually verified directly against rendered PDF PNGs.
- Multi-row entities mixing distinct branches (e.g. D000000044728/44753/13653/44716/44747/44967/44780)
  are repaired strictly per `row_id` with `entity_id = NULL` so core_etl re-links each row independently.
- Deleted/superseded page u13089 f7 p6 ('R8.10.6 訂正願により削除', replaced by p7) is archived to JSON
  before deleting those 7 superseded rows so `form_07_donations` CHECK constraint stays intact.
- WAL mode, timeout=30.0, 50-row commits, --dry-run default unless --execute is passed.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from typing import Dict, List, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import clean_name
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.reclean_p5_entities_l1 import _get_existing_detail_tables, sync_form_rows_for_entity_update
from scripts.reocr_p5_unlisted_high_value import match_unique_catalog_org

# 1. Single-row visually verified entity renames (each verified total_rows == 1 except D000000007688 checked separately)
VERIFIED_SINGLE_ENTITY_RENAMES: List[Tuple[str, str]] = [
    ("D000000045024", "自由民主党千葉県第十一選挙区支部"),  # u11710 f15 p30 r1 (Mobara, Chiba 11th!)
    ("D000000043811", "神奈川維新の会"),                    # u9539 f15 p114 r108 lower ¥13.7M
    ("D000000043842", "自由民主党富山県参議院比例区第二十三支部"),  # u9691 f15 p95 ¥10M
    ("D000000043893", "自由民主党東京都参議院比例区第七十五支部"),  # u9691 f15 p25 ¥10M
    ("D000000044202", "自由民主党大阪府参議院比例区第九十七支部"),  # u9691 f16 p29 ¥10M
    ("D000000044203", "自由民主党徳島県参議院比例区第三十一支部"),  # u9691 f16 p33 ¥10M
    ("D000000052958", "自由民主党香川県支部連合会"),        # u22769 f16 p40 r47 ¥9M
    ("D000000044057", "福岡維新の会"),                      # u9539 f16 p133 r396 upper ¥8.22M
    ("D000000017028", "日本12党"),                          # u11811 f7 p16 r3 ¥6M (OCR '覚'->'党')
    ("D000000044081", "東京維新の会"),                      # u9539 f16 p144 r567 upper ¥5.25M
    ("D000000007055", "自由民主党島根県参議院比例区第五十一支部"),  # u5955 f7 p8 r1 ¥5.3M ('広報宣伝車の譲受')
    ("D000000007688", "国民民主党愛知県参議院選挙区第1総支部"),     # u6498 f15 p35 r25 ¥5M
    ("D000000014006", "自由民主党宮城県第一選挙区支部"),    # u9691 f16 p73 r8 ¥5M
    ("D000000014009", "自由民主党山形県第三選挙区支部"),    # u9691 f16 p74 r4 ¥5M
    ("D000000042435", "自由民主党埼玉県第十三選挙区支部"),  # u9691 f15 p31 ¥5M
    ("D000000043897", "自由民主党愛知県第六選挙区支部"),    # u9691 f15 p37 ¥5M
    ("D000000043899", "自由民主党静岡県第三選挙区支部"),    # u9691 f15 p36 ¥5M
    ("D000000043901", "自由民主党石川県第二選挙区支部"),    # u9691 f15 p35 ¥5M
    ("D000000043904", "自由民主党佐賀県第二選挙区支部"),    # u9691 f15 p42 ¥5M
    ("D000000043907", "自由民主党福岡県第四選挙区支部"),    # u9691 f15 p41 ¥5M
    ("D000000043908", "自由民主党高知県参議院比例区第五十九支部"),  # u9691 f15 p49 ¥5M
    ("D000000043909", "自由民主党東京都参議院比例区第四十支部"),    # u9691 f15 p48 r3 ¥5M
    ("D000000043910", "自由民主党東京都参議院比例区第五十二支部"),  # u9691 f15 p48 r4 ¥5M
    ("D000000044235", "自由民主党栃木県第二選挙区支部"),    # u9691 f16 p75 ¥5M
    ("D000000044236", "自由民主党群馬県第四選挙区支部"),    # u9691 f16 p75 ¥5M
    ("D000000044238", "自由民主党長野県第三選挙区支部"),    # u9691 f16 p83 ¥5M
    ("D000000044239", "自由民主党長野県第五選挙区支部"),    # u9691 f16 p83 ¥5M
    ("D000000044240", "自由民主党静岡県第五選挙区支部"),    # u9691 f16 p83 ¥5M
    ("D000000044241", "自由民主党静岡県第八選挙区支部"),    # u9691 f16 p84 ¥5M
    ("D000000044242", "自由民主党愛知県第四選挙区支部"),    # u9691 f16 p84 ¥5M
    ("D000000044243", "自由民主党愛知県第八選挙区支部"),    # u9691 f16 p84 ¥5M
    ("D000000044245", "自由民主党三重県第三選挙区支部"),    # u9691 f16 p85 ¥5M
    ("D000000044246", "自由民主党大阪府第十選挙区支部"),    # u9691 f16 p86 ¥5M
]

# 2. Row-level splits for multi-branch u9691 entities & u22432 f15 p23 6-row fusion: (table, row_id, new_name)
VERIFIED_ROW_SPLITS: List[Tuple[str, int, str]] = [
    # D000000044728 (福島県参議院選: 4支部 + 5支部)
    ("form_15_political_expenses", 386448, "自由民主党福島県参議院選挙区第五支部"),
    ("form_15_political_expenses", 388523, "自由民主党福島県参議院選挙区第四支部"),
    ("form_15_political_expenses", 389020, "自由民主党福島県参議院選挙区第四支部"),
    ("form_15_political_expenses", 385962, "自由民主党福島県参議院選挙区第四支部"),
    ("form_15_political_expenses", 387709, "自由民主党福島県参議院選挙区第四支部"),
    ("form_16_grants_detail", 46134, "自由民主党福島県参議院選挙区第四支部"),
    ("form_16_grants_detail", 47819, "自由民主党福島県参議院選挙区第五支部"),
    # D000000044701 (埼玉県参議院達: 5支部)
    ("form_15_political_expenses", 385715, "自由民主党埼玉県参議院選挙区第五支部"),
    ("form_15_political_expenses", 385966, "自由民主党埼玉県参議院選挙区第五支部"),
    # D000000044753 (千葉県参議院達: 4支部 + 6支部 + 8支部)
    ("form_15_political_expenses", 386460, "自由民主党千葉県参議院選挙区第六支部"),
    ("form_15_political_expenses", 387719, "自由民主党千葉県参議院選挙区第四支部"),
    ("form_15_political_expenses", 389493, "自由民主党千葉県参議院選挙区第四支部"),
    ("form_15_political_expenses", 389495, "自由民主党千葉県参議院選挙区第八支部"),
    ("form_16_grants_detail", 46139, "自由民主党千葉県参議院選挙区第四支部"),
    # D000000013653 (石川県参議院選: 2支部 + 3支部)
    ("form_15_political_expenses", 386872, "自由民主党石川県参議院選挙区第三支部"),
    ("form_15_political_expenses", 389042, "自由民主党石川県参議院選挙区第二支部"),
    ("form_15_political_expenses", 389043, "自由民主党石川県参議院選挙区第三支部"),
    ("form_15_political_expenses", 389506, "自由民主党石川県参議院選挙区第三支部"),
    ("form_16_grants_detail", 47600, "自由民主党石川県参議院選挙区第三支部"),
    # D000000044695 (岩手県参議院選: 2支部)
    ("form_15_political_expenses", 385707, "自由民主党岩手県参議院選挙区第二支部"),
    ("form_15_political_expenses", 387118, "自由民主党岩手県参議院選挙区第二支部"),
    # D000000044716 (愛媛県参議院達: 1支部 + 3支部)
    ("form_15_political_expenses", 385737, "自由民主党愛媛県参議院選挙区第一支部"),
    ("form_15_political_expenses", 389539, "自由民主党愛媛県参議院選挙区第三支部"),
    # D000000044747 (宮城県参議院選: 1支部 + 2支部)
    ("form_15_political_expenses", 386445, "自由民主党宮城県参議院選挙区第一支部"),
    ("form_15_political_expenses", 388521, "自由民主党宮城県参議院選挙区第一支部"),
    ("form_15_political_expenses", 387119, "自由民主党宮城県参議院選挙区第二支部"),
    ("form_16_grants_detail", 48542, "自由民主党宮城県参議院選挙区第一支部"),
    # D000000044967 (佐賀県参議院達: 1支部 + 2支部)
    ("form_15_political_expenses", 389542, "自由民主党佐賀県参議院選挙区第一支部"),
    ("form_16_grants_detail", 46174, "自由民主党佐賀県参議院選挙区第二支部"),
    # D000000044780 (神奈川県第工選: row_index shifted -> 戸塚町3922 = 第五選挙区支部!)
    ("form_15_political_expenses", 386690, "自由民主党神奈川県第五選挙区支部"),
    ("form_16_grants_detail", 49356, "自由民主党神奈川県第五選挙区支部"),
    # D000000052208 (u22432 f15 p23 6-row OCR fusion)
    ("form_15_political_expenses", 575220, "自由民主党群馬県参議院選挙区第二支部"),
    ("form_15_political_expenses", 575221, "自由民主党北海道参議院選挙区第二支部"),
    ("form_15_political_expenses", 575222, "自由民主党島根県第二選挙区支部"),
    ("form_15_political_expenses", 575223, "三浦靖後援会"),
    ("form_15_political_expenses", 575224, "かじの弘和後援会"),
    ("form_15_political_expenses", 575225, "三浦靖後援会"),
]

# 3. Handwritten form_05 exact amount/name/date repairs matching verified core_reports.grant_total:
#    u7860 f5 p4 (R8.10.23 追記: sum = 14,000,000 + 200,000 + 200,000 + 1,000,000 + 800,000 = 16,200,000)
#    u325  f5 p4 (sum = 80,000 + 80,000 + 79,000 + 6,000 = 245,000; row 0 inserted if missing)
VERIFIED_FORM05_REPAIRS: List[Tuple[int, str, int, str]] = [
    # (row_id, new_name, new_amount, new_date_iso)
    (44345, "自由民主党栃木県第五選挙区支部", 200_000, "2025-06-05"),
    (44346, "自由民主党栃木県第五選挙区支部", 200_000, "2025-12-20"),
    (44347, "自由民主党栃木県第五選挙区支部", 1_000_000, "2025-06-10"),
    (44348, "自由民主党沖縄県支部連合会", 800_000, "2025-06-17"),
    (57146, "自由民主党京都府支部連合会", 80_000, "2025-01-31"),
    (57147, "自由民主党京都府第六選挙区支部", 79_000, "2025-06-03"),
    (57148, "自由民主党京都府支部連合会", 6_000, "2025-07-31"),
]

# 4. Deleted/superseded page u13089 f7 p6 ('R8.10.6 訂正願により削除', replaced by p7 sum=19,584,210)
SUPERSEDED_U13089_P6_IDS: Tuple[int, ...] = (930054, 930055, 930056, 930057, 930058, 930059, 930060)

AUTO_HITS_META_PATH = Path(
    r"C:\Users\m03k0\.gemini\antigravity\brain\638e030d-78d7-4554-b5f2-79c107058a71\scratch\drop208_sheets\drop208_partA_meta.json"
)
ARCHIVE_SUPERSEDED_PATH = Path(
    r"D:\local_data\Giin\private\phase1_r7_refresh\drop208_deleted_superseded_u13089_p6.json"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_catalog_maps(conn: sqlite3.Connection) -> Tuple[Dict[str, Set[str]], List[Tuple[str, str, str]]]:
    exact_map: Dict[str, Set[str]] = defaultdict(set)
    prefix_cands: List[Tuple[str, str, str]] = []
    for pc, nm in conn.execute(
        "SELECT pref_code, official_org_name FROM r7_org_catalog WHERE fiscal_year='R7' AND status!='non_report'"
    ).fetchall():
        ns = str(nm or "").strip()
        pcs = str(pc or "00").zfill(2)
        for k in extract_political_org_reconcile_keys(ns):
            exact_map[k].add(ns)
            if len(k) >= 9:
                prefix_cands.append((k, pcs, ns))
    for pc, nm in conn.execute("SELECT pref_code, org_name FROM core_organizations").fetchall():
        ns = str(nm or "").strip()
        pcs = str(pc or "00").zfill(2)
        for k in extract_political_org_reconcile_keys(ns):
            exact_map[k].add(ns)
            if len(k) >= 9:
                prefix_cands.append((k, pcs, ns))
    return exact_map, prefix_cands


def _load_safe_auto_hits(conn: sqlite3.Connection, skip_eids: Set[str]) -> List[Tuple[str, str]]:
    if not AUTO_HITS_META_PATH.exists():
        return []
    meta = json.loads(AUTO_HITS_META_PATH.read_text(encoding="utf-8"))
    exact_map, prefix_cands = _build_catalog_maps(conn)
    out: List[Tuple[str, str]] = []
    for item in meta.get("auto_hits", []):
        eid = str(item.get("entity_id") or "")
        old_nm = str(item.get("old") or "")
        if not eid or eid in skip_eids:
            continue
        # Re-validate using hardened match_unique_catalog_org
        hit = match_unique_catalog_org(old_nm, exact_map, prefix_cands, pref_code="")
        if hit and hit != old_nm:
            out.append((eid, hit))
    return out


def apply_fixes(base_db: Path, *, execute: bool = False) -> dict:
    conn = sqlite3.connect(str(base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        detail_tables = _get_existing_detail_tables(conn)
        verified_eids = {eid for eid, _ in VERIFIED_SINGLE_ENTITY_RENAMES}
        # Also protect multi-row split entities from entity-wide auto-hit overwrite
        split_eids = {
            "D000000044728", "D000000044701", "D000000044753", "D000000013653",
            "D000000044695", "D000000044716", "D000000044747", "D000000044967",
            "D000000044780", "D000000052208",
        }
        safe_auto = _load_safe_auto_hits(conn, verified_eids | split_eids)

        print(f"[DROP208] verified_single={len(VERIFIED_SINGLE_ENTITY_RENAMES)} safe_auto={len(safe_auto)} row_splits={len(VERIFIED_ROW_SPLITS)} form05_repairs={len(VERIFIED_FORM05_REPAIRS)} superseded_u13089={len(SUPERSEDED_U13089_P6_IDS)} execute={execute}")
        for eid, nm in safe_auto:
            old_r = conn.execute("SELECT canonical_name FROM entities WHERE entity_id=?", (eid,)).fetchone()
            print(f"  [SAFE-AUTO] {eid}: {old_r[0] if old_r else None!r} -> {nm!r}")

        # Verify superseded rows exist and archive check
        sup_rows = conn.execute(
            f"SELECT * FROM form_07_donations WHERE id IN ({','.join('?' for _ in SUPERSEDED_U13089_P6_IDS)})",
            SUPERSEDED_U13089_P6_IDS,
        ).fetchall()
        sup_cols = [r[1] for r in conn.execute("PRAGMA table_info(form_07_donations)").fetchall()]
        print(f"  [SUPERSEDED u13089 f7 p6] found={len(sup_rows)} rows")

        # Verify u325 row 0 absence
        u325_has_r0 = conn.execute(
            "SELECT COUNT(*) FROM form_05_grant_income WHERE report_uid=325 AND page_no=4 AND amount=80000 AND date_str IN ('R7/1/14','R7.1.14','2025-01-14')"
        ).fetchone()[0]
        print(f"  [u325 f5 p4 row0 80k] exists={u325_has_r0}")

        if not execute:
            return {
                "verified_single": len(VERIFIED_SINGLE_ENTITY_RENAMES),
                "safe_auto": len(safe_auto),
                "row_splits": len(VERIFIED_ROW_SPLITS),
                "form05_repairs": len(VERIFIED_FORM05_REPAIRS),
                "superseded_found": len(sup_rows),
            }

        now = _utc_now()
        single_applied = 0
        key_collisions = 0
        form_synced = 0
        splits_applied = 0
        f05_applied = 0
        u325_inserted = 0

        # 1. Archive superseded u13089 f7 p6 rows to JSON before deleting
        if sup_rows:
            ARCHIVE_SUPERSEDED_PATH.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                ARCHIVE_SUPERSEDED_PATH,
                {
                    "reason": "u13089 f7 p6 crossed out with handwritten 'R8.10.6 訂正願により削除'; replaced by p7 sum=19,584,210",
                    "archived_at": now,
                    "columns": sup_cols,
                    "rows": [list(r) for r in sup_rows],
                },
            )
            conn.execute(
                f"DELETE FROM form_07_donations WHERE id IN ({','.join('?' for _ in SUPERSEDED_U13089_P6_IDS)})",
                SUPERSEDED_U13089_P6_IDS,
            )
            conn.commit()

        # 2. Single-row entity renames + hardened safe auto_hits (with full form_* sync!)
        all_entity_renames = list(VERIFIED_SINGLE_ENTITY_RENAMES) + safe_auto
        for i in range(0, len(all_entity_renames), 50):
            for eid, new_name in all_entity_renames[i : i + 50]:
                cl = clean_name(new_name)
                try:
                    conn.execute(
                        "UPDATE entities SET canonical_name = ?, entity_key = ?, updated_at = ? WHERE entity_id = ?",
                        (cl.cleaned_text, cl.entity_key, now, eid),
                    )
                except sqlite3.IntegrityError:
                    conn.execute(
                        "UPDATE entities SET canonical_name = ?, updated_at = ? WHERE entity_id = ?",
                        (cl.cleaned_text, now, eid),
                    )
                    key_collisions += 1
                form_synced += sync_form_rows_for_entity_update(
                    conn, eid, cl.cleaned_text, cl.entity_key,
                    reclass_to_corp=False, detail_tables=detail_tables,
                )
                single_applied += 1
            conn.commit()

        # 3. Multi-row splits (update cleaned_name, name_entity_key, entity_id=NULL per row_id so core_etl re-links cleanly)
        for tbl, rid, new_name in VERIFIED_ROW_SPLITS:
            cl = clean_name(new_name)
            cur = conn.execute(
                f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ?, entity_id = NULL WHERE id = ?",
                (cl.cleaned_text, cl.entity_key, rid),
            )
            splits_applied += max(0, int(cur.rowcount or 0))
        conn.commit()

        # 4. Handwritten form_05 exact repairs (u7860 & u325)
        for rid, new_name, new_amt, new_date in VERIFIED_FORM05_REPAIRS:
            cl = clean_name(new_name)
            date_disp = f"R7/{int(new_date[5:7])}/{int(new_date[8:10])}"
            cur = conn.execute(
                "UPDATE form_05_grant_income SET cleaned_name = ?, name_entity_key = ?, amount = ?, date_iso = ?, date_str = ?, entity_id = NULL WHERE id = ?",
                (cl.cleaned_text, cl.entity_key, new_amt, new_date, date_disp, rid),
            )
            f05_applied += max(0, int(cur.rowcount or 0))

        # Insert u325 f5 p4 missing row 0 (80,000 from 自由民主党京都府第六選挙区支部, R7/1/14)
        if not u325_has_r0:
            tpl = conn.execute(
                "SELECT report_uid, file_id, job_id, page_no FROM form_05_grant_income WHERE id = 57146"
            ).fetchone()
            if tpl:
                cl0 = clean_name("自由民主党京都府第六選挙区支部")
                conn.execute(
                    """
                    INSERT INTO form_05_grant_income
                        (report_uid, file_id, job_id, page_no, row_index, confidence, row_kind,
                         grantor_name_raw, amount, date_str, date_iso, office_address_raw,
                         cleaned_name, name_entity_key, entity_id, extracted_at)
                    VALUES (?, ?, ?, ?, 0, 1.0, 'detail', ?, 80000, 'R7/1/14', '2025-01-14', '城陽市平川大将軍88', ?, ?, NULL, ?)
                    """,
                    (tpl[0], tpl[1], tpl[2], tpl[3], cl0.cleaned_text, cl0.cleaned_text, cl0.entity_key, now),
                )
                u325_inserted = 1
        conn.commit()

        # Verify sums on u7860 f5 p4 and u325 f5 p4
        s7860 = conn.execute("SELECT SUM(amount) FROM form_05_grant_income WHERE report_uid=7860 AND row_kind='detail'").fetchone()[0]
        s325 = conn.execute("SELECT SUM(amount) FROM form_05_grant_income WHERE report_uid=325 AND row_kind='detail'").fetchone()[0]
        print(
            f"[DROP208][DONE] entity_renames={single_applied} (key_collisions={key_collisions}) "
            f"form_synced={form_synced} row_splits={splits_applied} f05_repairs={f05_applied} "
            f"u325_inserted={u325_inserted} deleted_superseded={len(sup_rows)} | "
            f"u7860_f5_sum={s7860:,} (expect 16,200,000) u325_f5_sum={s325:,} (expect 245,000)"
        )
        return {
            "entity_renames": single_applied,
            "key_collisions": key_collisions,
            "form_synced": form_synced,
            "row_splits": splits_applied,
            "f05_repairs": f05_applied,
            "u325_inserted": u325_inserted,
            "deleted_superseded": len(sup_rows),
            "u7860_f5_sum": s7860,
            "u325_f5_sum": s325,
        }
    finally:
        conn.close()


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Apply Drop 208 Part A verified fixes atomically.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    apply_fixes(Path(args.base_db), execute=args.execute)


if __name__ == "__main__":
    main()
