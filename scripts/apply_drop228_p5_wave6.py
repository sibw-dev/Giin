# -*- coding: utf-8 -*-
"""Drop 228 (案B): Pillar 1 Shift-Left OCR/non-pol sweep + Pillar 2 HQ branches + Pillar 3 D hotspots + Pillar 4 blowups ($0.00).

Operations (idempotent, --dry-run default, chunked commits of 50, WAL):
  Part A: Pillar 1 systemic sweep on active non-core_organizations `political_org` entities & matching form rows:
          - Clear stale `entity_id` for updated `is_explicit_non_political_corp_name()` (JAROS/21世紀フォーラム, 政治広報システム研究所, etc.)
          - Relink `情報社会研究所` (r8731 id=327396, r1555 id=247242..247248) to verified corporate entity `6020001138501`
          - Repair systemic OCR misreads (`支[都郎]`, `委会員`, `統括本括`, `セミ十一`, `会計課$`, `行政[響書][士土]`, `社会民主主議`, `理学区`, title tails)
          - Explicit: `D000000042358` (`広島統新木氏 -> 広島統括本部`), `D000000005059` (`政治団体正德会 -> 正徳会 / D000000034209`)
  Part B: Pillar 2 visually verified `r9691` (15 pages) + HQ/donor branch links & wrapped-name repairs
  Part C: Pillar 3 visually verified `D` hotspots (`r419`, `r1802`, `r4562`, `r5680`, `r5688`, `r5691`, `r5752`, `r1202`, `r4328`, `r4309`, `r4604`, `r5661`)
  Part D: Pillar 4 visually verified links & blowup replacements (`r11669`, `r1063`, `r9749`, `r8036`, `r11637 p12`, `r10265 p03`, `r8370 p15`, `r8630 p06`)
  Part E: Strict zero-reference active orphan sweep + fail-fast dangling audit
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.loader import load_dictionary
from pipeline.cleansing.name import (
    is_explicit_non_political_corp_name,
    repair_political_org_ocr_misreads,
)
from pipeline.io_utils import configure_utf8_stdio
from scripts.apply_drop226_ocr_feedback_and_horizontal import ALL_REF_TABLES, audit_dangling_form_entity_ids
from scripts.apply_drop227_r4444_and_p5_wave5 import (
    _flush,
    _norm_key,
    _table_cols,
    _table_exists,
    _update_row,
)

FORM_NAME_SPECS: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("form_05_grant_income", "cleaned_name", "grantor_name_raw"),
    ("form_07_donations", "cleaned_name", "donor_name_raw"),
    ("form_15_political_expenses", "cleaned_name", "payee_name_raw"),
    ("form_16_grants_detail", "cleaned_name", "recipient_name_raw"),
)


def _delete_row_if_match(
    conn: sqlite3.Connection,
    tbl: str,
    rid: int,
    *,
    expect_report_uid: Optional[int] = None,
    expect_amount: Optional[int] = None,
    touched_eids: Set[str],
    execute: bool,
    stats: Dict[str, Any],
    stat_key: str,
    sample_label: str = "",
) -> int:
    if not _table_exists(conn, tbl):
        return 0
    cols = _table_cols(conn, tbl)
    sel = ["id", "entity_id"]
    if "report_uid" in cols:
        sel.append("report_uid")
    if "amount" in cols:
        sel.append("amount")
    row = conn.execute(f"SELECT {', '.join(sel)} FROM {tbl} WHERE id=?", (rid,)).fetchone()
    if row is None:
        return 0
    idx = 2
    if "report_uid" in cols:
        if expect_report_uid is not None and int(row[idx] or 0) != expect_report_uid:
            return 0
        idx += 1
    if "amount" in cols:
        if expect_amount is not None and row[idx] != expect_amount:
            return 0
    old_eid = row[1]
    if old_eid:
        touched_eids.add(str(old_eid))
    stats[stat_key] += 1
    if len(stats["samples"]) < 80:
        stats["samples"].append({"part": stat_key, "op": "delete", "table": tbl, "id": rid, "label": sample_label})
    if execute:
        conn.execute(f"DELETE FROM {tbl} WHERE id=?", (rid,))
        return 1
    return 0


def _update_row_date(
    conn: sqlite3.Connection,
    tbl: str,
    rid: int,
    *,
    new_date_str: str,
    new_date_iso: str,
    execute: bool,
    stats: Dict[str, Any],
    stat_key: str,
) -> int:
    if not _table_exists(conn, tbl):
        return 0
    cols = _table_cols(conn, tbl)
    if "date_str" not in cols:
        return 0
    has_iso = "date_iso" in cols
    row = conn.execute(
        f"SELECT date_str{', date_iso' if has_iso else ''} FROM {tbl} WHERE id=?",
        (rid,),
    ).fetchone()
    if row is None:
        return 0
    if str(row[0] or "") == new_date_str and (not has_iso or str(row[1] or "") == new_date_iso):
        return 0
    stats[stat_key] += 1
    if execute:
        if has_iso:
            conn.execute(f"UPDATE {tbl} SET date_str=?, date_iso=? WHERE id=?", (new_date_str, new_date_iso, rid))
        else:
            conn.execute(f"UPDATE {tbl} SET date_str=? WHERE id=?", (new_date_str, rid))
        return 1
    return 0


def _entity_exists(conn: sqlite3.Connection, eid: Optional[str]) -> Optional[str]:
    if not eid:
        return None
    return eid if conn.execute("SELECT 1 FROM entities WHERE entity_id=?", (eid,)).fetchone() else None


def _replace_page_rows(
    conn: sqlite3.Connection,
    tbl: str,
    report_uid: int,
    page_no: int,
    rows_spec: Sequence[Tuple[Any, ...]],
    *,
    kind: str,
    vtrans: Dict[int, int],
    touched_eids: Set[str],
    execute: bool,
    stats: Dict[str, Any],
    stat_key: str,
    sample_label: str,
) -> int:
    """Strictly idempotent page replacement for high-res visually verified pages."""
    if not _table_exists(conn, tbl):
        return 0
    cols = _table_cols(conn, tbl)
    existing = conn.execute(
        f"SELECT id, row_index, cleaned_name, amount, date_str, entity_id FROM {tbl} "
        f"WHERE report_uid=? AND page_no=? ORDER BY row_index, id",
        (report_uid, page_no),
    ).fetchall()
    if not existing:
        return 0

    if kind == "r11637_p12":
        expected_sig = [
            (r[0], r[4], r[2], r[3], _entity_exists(conn, r[10])) for r in rows_spec
        ]
    else:  # r10265_p03
        expected_sig = [
            (r[0], r[1], r[2], r[3], _entity_exists(conn, r[6])) for r in rows_spec
        ]
    actual_sig = [(r[1], r[2], r[3], r[4], r[5]) for r in existing]
    if actual_sig == expected_sig:
        return 0

    for r in existing:
        if r[5]:
            touched_eids.add(str(r[5]))
    stats[stat_key] += len(rows_spec)
    if len(stats["samples"]) < 80:
        stats["samples"].append({
            "part": stat_key, "op": "replace_page", "table": tbl,
            "report_uid": report_uid, "page_no": page_no,
            "old_rows": len(existing), "new_rows": len(rows_spec), "label": sample_label,
        })
    if not execute:
        return 0

    meta = conn.execute(
        f"SELECT file_id, job_id FROM {tbl} WHERE report_uid=? AND page_no=? LIMIT 1",
        (report_uid, page_no),
    ).fetchone() if {"file_id", "job_id"} <= cols else (0, 0)
    file_id_val, job_id_val = int(meta[0] or 0), int(meta[1] or 0)
    conn.execute(f"DELETE FROM {tbl} WHERE report_uid=? AND page_no=?", (report_uid, page_no))
    now_iso = "2026-12-31T08:00:00Z"
    inserted = 0
    if kind == "r11637_p12":
        for row_idx, purp, amt, d_str, cl_nm, d_iso, payee_raw, addr_raw, addr_cl, pref, eid in rows_spec:
            rec: Dict[str, Any] = {
                "report_uid": report_uid, "file_id": file_id_val, "job_id": job_id_val,
                "page_no": page_no, "row_index": row_idx, "confidence": 1.0, "confidence_flags": "[]",
                "raw_text": f"Drop228 200DPI目視確定 | {purp} | {amt} | {d_str} | {payee_raw} | {addr_raw}",
                "extracted_at": now_iso, "row_kind": "detail",
                "item_category": "組織活動費", "sub_category": "渉外費",
                "purpose_raw": purp, "amount": amt, "date_str": d_str, "date_iso": d_iso,
                "payee_name_raw": payee_raw, "address_raw": addr_raw,
                "cleaned_name": cl_nm, "name_entity_key": _norm_key(cl_nm, vtrans),
                "cleaned_address": addr_cl, "address_entity_key": _norm_key(addr_cl, vtrans),
                "prefecture": pref, "entity_id": _entity_exists(conn, eid),
            }
            use_cols = [c for c in rec if c in cols]
            conn.execute(
                f"INSERT INTO {tbl} ({', '.join(use_cols)}) VALUES ({','.join('?' * len(use_cols))})",
                [rec[c] for c in use_cols],
            )
            inserted += 1
    else:  # r10265_p03 form_05_grant_income
        for row_idx, cl_nm, amt, d_str, d_iso, addr_raw, eid in rows_spec:
            rec = {
                "report_uid": report_uid, "file_id": file_id_val, "job_id": job_id_val,
                "page_no": page_no, "row_index": row_idx, "confidence": 1.0, "confidence_flags": "[]",
                "raw_text": f"Drop228 200DPI目視確定 | {cl_nm} | {amt} | {d_str} | {addr_raw}",
                "extracted_at": now_iso, "row_kind": "detail",
                "grantor_name_raw": cl_nm, "amount": amt, "date_str": d_str, "date_iso": d_iso,
                "office_address_raw": addr_raw,
                "cleaned_name": cl_nm, "name_entity_key": _norm_key(cl_nm, vtrans),
                "cleaned_address": addr_raw, "address_entity_key": _norm_key(addr_raw, vtrans),
                "prefecture": "長崎県", "entity_id": _entity_exists(conn, eid),
            }
            use_cols = [c for c in rec if c in cols]
            conn.execute(
                f"INSERT INTO {tbl} ({', '.join(use_cols)}) VALUES ({','.join('?' * len(use_cols))})",
                [rec[c] for c in use_cols],
            )
            inserted += 1
    conn.commit()
    return inserted


def apply_drop228(conn: sqlite3.Connection, *, execute: bool = False) -> Dict[str, Any]:
    """Apply Drop 228 Pillar 1–4 idempotent repairs and return stats."""
    vtrans = str.maketrans(load_dictionary("variant_kanji.json").get("variants", {}))

    existing_tables = {
        str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    has_core = "core_organizations" in existing_tables
    has_clusters = "entity_clusters" in existing_tables

    core_eids: Set[str] = (
        {str(r[0]) for r in conn.execute("SELECT entity_id FROM core_organizations").fetchall() if r[0]}
        if has_core else set()
    )
    touched_eids: Set[str] = set()
    stats: Dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "part_a_non_pol_cleared": 0,
        "part_a_corp_relinked": 0,
        "part_a_ocr_repaired": 0,
        "part_b_r9691_and_hq_fixes": 0,
        "part_c_d_hotspot_fixes": 0,
        "part_d_pillar4_fixes": 0,
        "deleted_zero_ref_entities": 0,
        "samples": [],
    }
    pending = 0

    # ------------------------------------------------------------------
    # Part A: Pillar 1 systemic non-pol clearance + corp relink + OCR misread repairs
    # ------------------------------------------------------------------
    ent_rows = conn.execute(
        "SELECT entity_id, canonical_name FROM entities WHERE status='active' AND entity_type='political_org'"
    ).fetchall()
    non_pol_eids: Set[str] = set()
    ocr_repair_map: Dict[str, str] = {}
    for eid, cname in ent_rows:
        eid_s = str(eid)
        if eid_s in core_eids:
            continue
        cn = str(cname or "")
        if not cn:
            continue
        if is_explicit_non_political_corp_name(cn):
            if "情報社会研究所" in cn:
                continue  # relinked below to 6020001138501
            non_pol_eids.add(eid_s)
            continue
        rep = repair_political_org_ocr_misreads(cn)
        if rep and rep != cn and len(rep) >= 2:
            # Safety guard: avoid stripping distinct trailing sub-branch names (e.g. 連合会桜会支部)
            if cn.endswith("支部") and not rep.endswith("支部") and not cn.endswith(("支部!", "支部！", "支部口", "支部ロ")):
                continue
            ocr_repair_map[eid_s] = rep

    # Clear stale entity_id on non-political entities (excluding 情報社会研究所)
    if non_pol_eids:
        ph = ",".join("?" * len(non_pol_eids))
        eid_list = sorted(non_pol_eids)
        for tbl, name_col, _ in FORM_NAME_SPECS:
            if tbl not in existing_tables:
                continue
            hits = conn.execute(
                f"SELECT id, entity_id FROM {tbl} WHERE entity_id IN ({ph})",
                eid_list,
            ).fetchall()
            for rid, oeid in hits:
                touched_eids.add(str(oeid))
                stats["part_a_non_pol_cleared"] += 1
                if len(stats["samples"]) < 80:
                    stats["samples"].append({"part": "part_a_non_pol_cleared", "table": tbl, "id": rid, "old_eid": oeid})
                if execute:
                    conn.execute(f"UPDATE {tbl} SET entity_id=NULL WHERE id=?", (rid,))
                    pending += 1
                    pending = _flush(conn, pending, execute)

    # Relink r8731 p42 + r1555 p12 株式会社情報社会研究所 -> 6020001138501
    info_corp_eid = _entity_exists(conn, "6020001138501")
    for rid in (327396, 247242, 247243, 247244, 247245, 247246, 247247, 247248):
        pending += _update_row(
            conn, "form_15_political_expenses", rid,
            name_col="cleaned_name", new_name="株式会社情報社会研究所",
            new_entity_id=info_corp_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_a_corp_relinked", sample_label="㈱情報社会研究所 -> 6020001138501",
        )
        pending = _flush(conn, pending, execute)

    # Repair systemic OCR typos in entities + matching form rows
    if ocr_repair_map:
        for eid_s, new_nm in sorted(ocr_repair_map.items()):
            stats["part_a_ocr_repaired"] += 1
            if len(stats["samples"]) < 80:
                stats["samples"].append({"part": "part_a_ocr_repaired", "entity_id": eid_s, "new_name": new_nm})
            if execute:
                conn.execute("UPDATE entities SET canonical_name=? WHERE entity_id=?", (new_nm, eid_s))
                pending += 1
                pending = _flush(conn, pending, execute)
                nkey = _norm_key(new_nm, vtrans)
                for tbl, name_col, _ in FORM_NAME_SPECS:
                    if tbl not in existing_tables:
                        continue
                    cols = _table_cols(conn, tbl)
                    if "name_entity_key" in cols:
                        conn.execute(
                            f"UPDATE {tbl} SET {name_col}=?, name_entity_key=? WHERE entity_id=?",
                            (new_nm, nkey, eid_s),
                        )
                    else:
                        conn.execute(
                            f"UPDATE {tbl} SET {name_col}=? WHERE entity_id=?",
                            (new_nm, eid_s),
                        )
                    pending += 1
                    pending = _flush(conn, pending, execute)

    # Explicit Part A: D000000042358 広島統新木氏 -> 広島統括本部 (keep political_org!)
    r_chu = conn.execute(
        "SELECT canonical_name FROM entities WHERE entity_id='D000000042358'"
    ).fetchone()
    if r_chu and str(r_chu[0] or "") != "中国電力労働組合政治連盟広島統括本部":
        stats["part_a_ocr_repaired"] += 1
        if execute:
            nm = "中国電力労働組合政治連盟広島統括本部"
            nkey = _norm_key(nm, vtrans)
            conn.execute("UPDATE entities SET canonical_name=? WHERE entity_id='D000000042358'", (nm,))
            for tbl, name_col, _ in FORM_NAME_SPECS:
                if tbl in existing_tables:
                    conn.execute(f"UPDATE {tbl} SET {name_col}=?, name_entity_key=? WHERE entity_id='D000000042358'", (nm, nkey))
            pending += 1
            pending = _flush(conn, pending, execute)

    # Explicit Part A: D000000005059 政治団体正德会 -> 正徳会 (D000000034209)
    seitoku_eid = _entity_exists(conn, "D000000034209")
    if seitoku_eid:
        for tbl, name_col, _ in FORM_NAME_SPECS:
            if tbl not in existing_tables:
                continue
            hits = conn.execute(f"SELECT id FROM {tbl} WHERE entity_id='D000000005059'").fetchall()
            for (rid,) in hits:
                pending += _update_row(
                    conn, tbl, rid, name_col=name_col, new_name="正徳会",
                    new_entity_id=seitoku_eid,
                    vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
                    stat_key="part_a_ocr_repaired", sample_label="政治団体正德会 -> 正徳会",
                )
                pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part B: Pillar 2 visually verified r9691 (15 pages) + HQ/donor branch fixes
    # ------------------------------------------------------------------
    r9691_fixes: List[Tuple[int, str, Optional[str]]] = [
        # f9783_p071 (603頁)
        (561819, "自由民主党鹿児島県衆議院支部", None),
        # f9783_p079 (611頁)
        (385757, "自由民主党山梨県参議院比例区第二十四支部", "D000000023682"),
        (385758, "自由民主党大阪府参議院比例区第九十七支部", "D000000052309"),
        (385759, "自由民主党兵庫県参議院比例区第四十六支部", "D000000023672"),
        (385760, "自由民主党熊本県参議院比例区第十六支部", "D000000023715"),
        (385761, "自由民主党沖縄県参議院比例区第四十一支部", "D000000052311"),
        (385762, "自由民主党高知県参議院選挙区第一支部", "D000000052298"),
        # f9784_p031 (667頁)
        (557329, "自由民主党群馬県第五選挙区支部", "D000000014221"),
        (557334, "自由民主党埼玉県第七選挙区支部", "D000000002923"),
        (557338, "自由民主党埼玉県第十一選挙区支部", "D000000026217"),
        (557339, "自由民主党埼玉県第十二選挙区支部", "D000000009609"),
        (557342, "自由民主党埼玉県第十六選挙区支部", "D000000026218"),
        # f9784_p043 (679頁)
        (386837, "自由民主党北海道衆議院比例区第三支部", "D000000029274"),
        (386838, "自由民主党青森県衆議院比例区第一支部", "D000000015237"),
        (386839, "自由民主党宮城県衆議院比例区第一支部", None),
        (386840, "自由民主党新潟県衆議院比例区第二支部", "D000000023695"),
        (386841, "自由民主党滋賀県衆議院比例区第一支部", "D000000023714"),
        # f9784_p044 (680頁)
        (386846, "自由民主党広島県衆議院比例区第二支部", None),
        (386847, "自由民主党広島県衆議院比例区第三支部", None),
        (386849, "自由民主党愛媛県衆議院比例区第一支部", "D000000023692"),
        # f9784_p064 (700頁)
        (557364, "自由民主党宮城県参議院比例区第十七支部", "D000000052327"),
        # f9784_p098 (734頁)
        (387692, "自由民主党広島県衆議院比例区第二支部", None),
        (387693, "自由民主党広島県衆議院比例区第三支部", None),
        (387695, "自由民主党愛媛県衆議院比例区第一支部", "D000000023692"),
        # f9785_p003 (743頁)
        (387826, "自由民主党島根県参議院比例区第五十一支部", "D000000052310"),
        (387828, "自由民主党徳島県参議院比例区第三十一支部", "D000000023690"),
        # f9785_p046 (786頁)
        (388511, "自由民主党愛媛県衆議院比例区第一支部", "D000000023692"),
        (388516, "自由民主党鹿児島県衆議院支部", None),
        # f9785_p052 (792頁)
        (388612, "自由民主党愛知県参議院比例区第十八支部", "D000000023693"),
        (388613, "自由民主党大阪府参議院比例区第十五支部", None),
        # f9785_p053 (793頁)
        (388619, "自由民主党徳島県参議院比例区第三十一支部", "D000000023690"),
        (388620, "自由民主党高知県参議院比例区第五十九支部", "D000000023719"),
        (388621, "自由民主党熊本県参議院比例区第十六支部", "D000000023715"),
        # f9785_p076 (816頁)
        (389000, "自由民主党新潟県衆議院比例区第二支部", "D000000023695"),
        # f9785_p077 (817頁)
        (389006, "自由民主党広島県衆議院比例区第二支部", None),
        (389007, "自由民主党広島県衆議院比例区第三支部", None),
        (389008, "自由民主党山口県衆議院比例区第一支部", "D000000023681"),
        # f9785_p083 (823頁)
        (389111, "自由民主党大阪府参議院比例区第十五支部", None),
        (389112, "自由民主党兵庫県参議院比例区第四十六支部", "D000000023672"),
        # f9785_p084 (824頁)
        (389117, "自由民主党徳島県参議院比例区第三十一支部", "D000000023690"),
        (389119, "自由民主党熊本県参議院比例区第十六支部", "D000000023715"),
    ]
    for rid, nm, target_eid in r9691_fixes:
        eff_eid = _entity_exists(conn, target_eid) if target_eid else "__KEEP__"
        if target_eid is None:
            eff_eid = "__KEEP__"
        pending += _update_row(
            conn, "form_15_political_expenses", rid, name_col="cleaned_name",
            new_name=nm, new_entity_id=eff_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label=f"r9691 -> {nm}",
        )
        pending = _flush(conn, pending, execute)

    # r10566 p07 (滝沢 求 後援会 -> 自由民主党青森県参議院選挙区第二支部 D000000003094; recovers ¥18M)
    r10566_eid = _entity_exists(conn, "D000000003094") or "__KEEP__"
    for rid, amt in (
        (862664, 400000),
        (862665, 10000000),
        (862666, 5000000),
        (862668, 3000000),
        (862671, 1652334),
    ):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="自由民主党青森県参議院選挙区第二支部", new_amount=amt,
            new_entity_id=r10566_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label="r10566 p07 青森県参議院選挙区第二支部",
        )
        pending = _flush(conn, pending, execute)

    # r22361 p12 (れいわ新選組参議院大阪府総支部)
    for rid in (573140, 573141, 573142, 573143, 573144):
        pending += _update_row(
            conn, "form_15_political_expenses", rid, name_col="cleaned_name",
            new_name="れいわ新選組衆議院大阪府第5区総支部",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label="r22361 p12 れいわ大阪5区",
        )
        pending = _flush(conn, pending, execute)
    pending += _update_row(
        conn, "form_15_political_expenses", 573145, name_col="cleaned_name",
        new_name="椛田健吾",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_b_r9691_and_hq_fixes", sample_label="r22361 p12 桃田->椛田",
    )
    pending = _flush(conn, pending, execute)

    # r13649, r12890, r21488, r7526, r9851, r10309, r1653, r7862
    hq_f15_fixes: List[Tuple[int, str, Optional[int], Optional[str]]] = [
        (499454, "自由民主党長崎県参議院選挙区第二支部", None, "D000000002104"),
        (476908, "自由民主党東京都杉並区第二支部", None, "D000000009004"),
        (476910, "公明党杉並総支部", None, "D000000008169"),
        (564838, "自由民主党東京都参議院比例区第五十八支部", None, "D000000023706"),
        (309134, "自由民主党東京都参議院選挙区第七支部", None, "D000000008581"),
        (400329, "自由民主党群馬県北群馬郡第二支部", None, "D000000014318"),
        (400355, "自由民主党群馬県伊勢崎市第九支部", None, "D000000014366"),
        (400443, "自由民主党群馬県伊勢崎市第十支部", None, "D000000014367"),
        (405533, "自由民主党長崎県長崎市第三十支部", None, "D000000024059"),
        (405534, "自由民主党長崎県長崎市第十支部", None, "D000000052116"),
        (405535, "自由民主党長崎県長崎市第八支部", None, "D000000024060"),
        (405536, "自由民主党長崎県長崎市第三十六支部", None, "D000000024057"),
        (405537, "自由民主党長崎県長崎市第七支部", None, "D000000014905"),
        (405538, "自由民主党長崎県佐世保市第三支部", None, "D000000024006"),
        (405539, "自由民主党長崎県佐世保市第六支部", None, "D000000024007"),
        (249297, "立憲民主党埼玉県第3区総支部", 90000, None),
        (249301, "立憲民主党埼玉県第3区総支部", None, None),
        (249304, "立憲民主党埼玉県第8区総支部", None, None),
        (249306, "立憲民主党埼玉県第10区総支部", 10000, None),
        (249307, "立憲民主党埼玉県第12区総支部", 170000, "D000000013527"),
        (249309, "立憲民主党埼玉県第16区総支部", None, "D000000013528"),
        (249311, "立憲民主党埼玉県第8区総支部", None, None),
        (249312, "立憲民主党埼玉県第9区総支部", None, "D000000002868"),
        (314166, "全国保育推進連盟", None, None),
        (314167, "西銘恒三郎政策研究会", None, None),
        (314168, "自由民主党竹富町支部", None, None),
        (314169, "自由民主党南風原町支部", None, None),
        (314170, "自由民主党糸満市支部", None, "D000000022519"),
        (314171, "自由民主党沖縄県参議院選挙区第一支部", None, None),
    ]
    for rid, nm, amt, teid in hq_f15_fixes:
        eff_eid = _entity_exists(conn, teid) if teid else "__KEEP__"
        pending += _update_row(
            conn, "form_15_political_expenses", rid, name_col="cleaned_name",
            new_name=nm, new_amount=amt, new_entity_id=eff_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label=f"hq f15 -> {nm}",
        )
        pending = _flush(conn, pending, execute)
    pending += _delete_row_if_match(
        conn, "form_15_political_expenses", 314172,
        expect_report_uid=7862, expect_amount=2130000,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_b_r9691_and_hq_fixes", sample_label="r7862 p38 subtotal leak 2.13M",
    )
    pending = _flush(conn, pending, execute)

    # r6381 p74/p75 (form_16_grants_detail)
    for rid, nm, teid in (
        (34285, "自由民主党愛媛県新居浜市第三支部", "D000000021702"),
        (34292, "自由民主党愛媛県伊予郡第二支部", "D000000007547"),
        (34293, "自由民主党愛媛県四国中央市第五支部", "D000000007548"),
    ):
        eff_eid = _entity_exists(conn, teid) or "__KEEP__"
        pending += _update_row(
            conn, "form_16_grants_detail", rid, name_col="cleaned_name",
            new_name=nm, new_entity_id=eff_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label=f"r6381 f16 -> {nm}",
        )
        pending = _flush(conn, pending, execute)

    # r18644 p04 (ます晴太郎後援会 -> 自由民主党神奈川県茅ケ崎市第三支部 D000000023105)
    chiga_eid = _entity_exists(conn, "D000000023105") or "__KEEP__"
    for rid in (1036147, 1036148):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="自由民主党神奈川県茅ケ崎市第三支部", new_entity_id=chiga_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_b_r9691_and_hq_fixes", sample_label="r18644 p04 茅ケ崎市第三支部",
        )
        pending = _flush(conn, pending, execute)

    # r22511 id=66640 (自由民主党福井県参議院理学区第三支部 -> 選挙区 D000000013729)
    fukui_eid = _entity_exists(conn, "D000000013729") or "__KEEP__"
    pending += _update_row(
        conn, "form_05_grant_income", 66640, name_col="cleaned_name",
        new_name="自由民主党福井県参議院選挙区第三支部", new_entity_id=fukui_eid,
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_b_r9691_and_hq_fixes", sample_label="r22511 福井県参議院選挙区第三支部",
    )
    pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part C: Pillar 3 visually verified D hotspots & r5661 vertical-line 1 blowup
    # ------------------------------------------------------------------
    pending += _update_row(
        conn, "form_05_grant_income", 57302, name_col="cleaned_name",
        new_name="自由民主党佐賀県第二選挙区支部", new_amount=125300,
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r419 p03 佐賀第二選挙区",
    )
    pending += _update_row(
        conn, "form_05_grant_income", 57303, name_col="cleaned_name",
        new_name="自由民主党佐賀県支部連合会", new_entity_id=_entity_exists(conn, "D000000000497") or "__KEEP__",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r419 p03 佐賀県支部連合会",
    )
    pending += _update_row(
        conn, "form_05_grant_income", 33000, name_col="cleaned_name",
        new_name="自由民主党埼玉県支部連合会", new_amount=537600,
        new_entity_id=_entity_exists(conn, "D000000002619") or "__KEEP__",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r1802 p03 埼玉県支部連合会 537,600",
    )
    pending += _update_row(
        conn, "form_05_grant_income", 35453, name_col="cleaned_name",
        new_name="自由民主党北郷支部", new_amount=597774,
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4562 p03 北郷支部 597,774",
    )
    pending += _update_row(
        conn, "form_05_grant_income", 35454, name_col="cleaned_name",
        new_name="自由民主党南郷支部", new_amount=841165,
        new_entity_id=_entity_exists(conn, "D000000052048") or "__KEEP__",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4562 p03 南郷支部 841,165",
    )
    okayama_eid = _entity_exists(conn, "D000000006677") or "__KEEP__"
    for rid in (38172, 38173, 38179, 38181, 38297):
        pending += _update_row(
            conn, "form_05_grant_income", rid, name_col="cleaned_name",
            new_name="自由民主党岡山県支部連合会", new_entity_id=okayama_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_d_hotspot_fixes", sample_label="岡山県支部連合会",
        )
        pending = _flush(conn, pending, execute)
    dpfp_chiba_eid = _entity_exists(conn, "D000000001960") or "__KEEP__"
    for rid in (518870, 518871):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="国民民主党千葉県総支部連合会", new_entity_id=dpfp_chiba_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_d_hotspot_fixes", sample_label="r1202 p05 国民民主千葉",
        )
        pending = _flush(conn, pending, execute)
    jcp_miyagi_eid = _entity_exists(conn, "D000000005172") or "__KEEP__"
    for rid in range(579348, 579360):
        pending += _update_row(
            conn, "form_15_political_expenses", rid, name_col="cleaned_name",
            new_name="日本共産党宮城県委員会", new_entity_id=jcp_miyagi_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_d_hotspot_fixes", sample_label="r4328 p12 共産党宮城",
        )
        pending = _flush(conn, pending, execute)
    pending += _delete_row_if_match(
        conn, "form_15_political_expenses", 579360,
        expect_report_uid=4328, expect_amount=2775364,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4328 p12 subtotal leak",
    )
    # r4309 p04 (参政党宮城第2支部, 200 DPI verified: 66557+70287+115521 = 252365)
    sansei_miyagi_eid = _entity_exists(conn, "D000000005166") or "__KEEP__"
    for rid in (66818, 66819, 66820):
        owner = conn.execute("SELECT report_uid FROM form_05_grant_income WHERE id=?", (rid,)).fetchone() if "form_05_grant_income" in existing_tables else None
        if owner is None or int(owner[0] or 0) != 4309:
            continue
        pending += _update_row(
            conn, "form_05_grant_income", rid, name_col="cleaned_name",
            new_name="参政党宮城県支部連合会", new_entity_id=sansei_miyagi_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_c_d_hotspot_fixes", sample_label="r4309 p04 参政党宮城",
        )
        pending = _flush(conn, pending, execute)
    pending += _delete_row_if_match(
        conn, "form_05_grant_income", 66817,
        expect_report_uid=4309, expect_amount=252365,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4309 p04 ■ subtotal row",
    )
    pending += _delete_row_if_match(
        conn, "form_05_grant_income", 66821,
        expect_report_uid=4309, expect_amount=252365,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4309 p04 二 の 計",
    )
    # r4604 p15 (個人 荒尾 勇二)
    pending += _update_row(
        conn, "form_07_donations", 592678, name_col="cleaned_name",
        new_name="荒尾勇二", new_entity_id=None, new_donor_type="個人",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r4604 p15 個人 荒尾勇二",
    )
    # r5661 p06 (exact sum = 4,547,298, verified 200 DPI!) + p92 f16 id=33269
    pending += _delete_row_if_match(
        conn, "form_05_grant_income", 38075,
        expect_report_uid=5661, expect_amount=3,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_c_d_hotspot_fixes", sample_label="r5661 p06 header leak (その5)",
    )
    for rid, amt, d_str, d_iso in (
        (38076, 873913, "R7/7/31", "2025-07-31"),
        (38077, 641158, "R7/8/29", "2025-08-29"),
        (38078, 140378, "R7/9/30", "2025-09-30"),
        (38079, 160988, "R7/10/31", "2025-10-31"),
        (38080, 163698, "R7/11/28", "2025-11-28"),
        (38081, 1193333, "R7/12/30", "2025-12-30"),
        (38082, 115746, "R7/1/31", "2025-01-31"),
        (38083, 105072, "R7/2/28", "2025-02-28"),
        (38084, 122836, "R7/3/31", "2025-03-31"),
        (38085, 108484, "R7/4/30", "2025-04-30"),
        (38086, 115430, "R7/5/30", "2025-05-30"),
        (38087, 105115, "R7/6/30", "2025-06-30"),
        (38088, 110072, "R7/7/31", "2025-07-31"),
        (38089, 485388, "R7/8/29", "2025-08-29"),
        (38090, 105687, "R7/9/30", "2025-09-30"),
    ):
        pending += _update_row(
            conn, "form_05_grant_income", rid, name_col="cleaned_name",
            new_amount=amt, vtrans=vtrans, touched_eids=touched_eids, execute=execute,
            stats=stats, stat_key="part_c_d_hotspot_fixes", sample_label=f"r5661 p06 id={rid}->{amt}",
        )
        pending += _update_row_date(
            conn, "form_05_grant_income", rid, new_date_str=d_str, new_date_iso=d_iso,
            execute=execute, stats=stats, stat_key="part_c_d_hotspot_fixes",
        )
        pending = _flush(conn, pending, execute)
    pending += _update_row(
        conn, "form_16_grants_detail", 33269, name_col="cleaned_name",
        new_amount=1127281, vtrans=vtrans, touched_eids=touched_eids, execute=execute,
        stats=stats, stat_key="part_c_d_hotspot_fixes", sample_label="r5661 p92 f16 1,127,281",
    )
    pending = _flush(conn, pending, execute)

    # ------------------------------------------------------------------
    # Part D: Pillar 4 visually verified national links & blowup replacements
    # ------------------------------------------------------------------
    s21_eid = _entity_exists(conn, "D000000023750") or "__KEEP__"
    for rid in (1066450, 1005974):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="21世紀政策研究会", new_entity_id=s21_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_d_pillar4_fixes", sample_label="21世紀政策研究会 -> D000000023750",
        )
        pending = _flush(conn, pending, execute)
    pending += _update_row(
        conn, "form_15_political_expenses", 399231, name_col="cleaned_name",
        new_entity_id=None, vtrans=vtrans, touched_eids=touched_eids, execute=execute,
        stats=stats, stat_key="part_d_pillar4_fixes", sample_label="r9749 JAROS non-pol",
    )
    oooka_eid = _entity_exists(conn, "D000000009816") or "__KEEP__"
    for rid in (726492, 726493):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="大岡敏孝を支える会", new_entity_id=oooka_eid,
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_d_pillar4_fixes", sample_label="r8036 p07 大岡敏孝を支える会",
        )
        pending = _flush(conn, pending, execute)

    # r11637 p12 (政圭会, 200 DPI high-res verified, exact sum = ¥640,000!)
    r11637_spec = [
        (0, "会費", 20000, "R7/2/5", "やまだ賢司後援会", "2025-02-05", "やまだ賢司後援会", "兵庫県西宮市戸田町1-24", "兵庫県西宮市戸田町1-24", "兵庫県", "D000000000943"),
        (1, "会費", 50000, "R7/2/21", "新世紀政策研究会", "2025-02-21", "新世紀政策研究会", "千代田区麹町1-3-5ダイアン麹町ビル401号", "東京都千代田区麹町1-3-5ダイアン麹町ビル401号", "東京都", None),
        (2, "会費", 50000, "R7/3/12", "工藤彰三政経セミナー", "2025-03-12", "工藤彰三政経セミナー", "千代田区永田町2-1-2-218", "東京都千代田区永田町2-1-2-218", "東京都", None),
        (3, "会費", 50000, "R7/4/14", "しげもとまもる君を励ます会", "2025-04-14", "しげもとまもる君を励ます会", "港区新橋6-4-3ル・グラシエルBLDG.7号館5階505号室", "東京都港区新橋6-4-3ル・グラシエルBLDG.7号館5階505号室", "東京都", None),
        (4, "会費", 20000, "R7/4/21", "三原じゅん子政経セミナー", "2025-04-21", "三原じゅん子政経セミナー", "千代田区永田町2-1-1-823", "東京都千代田区永田町2-1-1-823", "東京都", None),
        (5, "会費", 20000, "R7/5/8", "山東昭子の会", "2025-05-08", "山東昭子の会", "千代田区永田町2-1-1-310", "東京都千代田区永田町2-1-1-310", "東京都", None),
        (6, "会費", 20000, "R7/6/10", "ありむら治子後援会", "2025-06-10", "ありむら治子後援会", "千代田区永田町2-1-1-1015", "東京都千代田区永田町2-1-1-1015", "東京都", "D000000016652"),
        (7, "会費", 50000, "R7/6/12", "新世紀政策研究会", "2025-06-12", "新世紀政策研究会", "千代田区麹町1-3-5ダイアン麹町ビル401号", "東京都千代田区麹町1-3-5ダイアン麹町ビル401号", "東京都", None),
        (8, "会費", 20000, "R7/6/16", "衆議院議員山下たかし君を激励する会", "2025-06-16", "衆議院議員山下たかし君を激励する会", "岡山市中区平井6-3-13自由民主党岡山県第二選挙区支部", "岡山県岡山市中区平井6-3-13自由民主党岡山県第二選挙区支部", "岡山県", None),
        (9, "会費", 20000, "R7/9/29", "恭友会", "2025-09-29", "恭友会", "千代田区永田町2-1-2-410", "東京都千代田区永田町2-1-2-410", "東京都", "D000000024695"),
        (10, "会費", 20000, "R7/10/31", "棚橋泰文君と21世紀を拓く会フォーラム事務局", "2025-10-31", "棚橋泰文君と21世紀を拓く会フォーラム事務局", "千代田区永田町2-1-2-713", "東京都千代田区永田町2-1-2-713", "東京都", None),
        (11, "会費", 100000, "R7/11/17", "「新潮流シンポジウム」事務局", "2025-11-17", "「新潮流シンポジウム」事務局", "千代田区永田町2-1-2-614", "東京都千代田区永田町2-1-2-614", "東京都", None),
        (12, "会費", 50000, "R7/11/20", "在職40年中曽根弘文さんと語る会", "2025-11-20", "在職40年中曽根弘文さんと語る会", "千代田区永田町2-1-1-1224", "東京都千代田区永田町2-1-1-1224", "東京都", None),
        (13, "会費", 50000, "R7/11/25", "自由民主党愛知県第十四選挙区支部", "2025-11-25", "自由民主党愛知県第十四選挙区支部", "愛知県豊川市豊川西町64番地", "愛知県豊川市豊川西町64番地", "愛知県", "D000000001340"),
        (14, "会費", 100000, "R7/11/27", "創風会", "2025-11-27", "創風会", "千代田区永田町2-2-1-1207", "東京都千代田区永田町2-2-1-1207", "東京都", None),
    ]
    _replace_page_rows(
        conn, "form_15_political_expenses", 11637, 12, r11637_spec,
        kind="r11637_p12", vtrans=vtrans, touched_eids=touched_eids,
        execute=execute, stats=stats, stat_key="part_d_pillar4_fixes",
        sample_label="r11637 p12 政圭会 15rows=¥640,000",
    )

    # r10265 p03 (自由民主党波佐見支部, 200 DPI verified, exact sum = ¥426,000!)
    r10265_spec = [
        (0, "自由民主党長崎県支部連合会", 200000, "R7/3/18", "2025-03-18", "長崎市江戸町7番3号", "D000000013758"),
        (1, "自由民主党長崎県支部連合会", 50000, "R7/4/1", "2025-04-01", "長崎市江戸町7番3号", "D000000013758"),
        (2, "自由民主党長崎県支部連合会", 76000, "R7/5/1", "2025-05-01", "長崎市江戸町7番3号", "D000000013758"),
        (3, "自由民主党東彼杵郡第二支部", 100000, "R7/5/31", "2025-05-31", "長崎県東彼杵郡川棚町百津郷403-5", None),
    ]
    _replace_page_rows(
        conn, "form_05_grant_income", 10265, 3, r10265_spec,
        kind="r10265_p03", vtrans=vtrans, touched_eids=touched_eids,
        execute=execute, stats=stats, stat_key="part_d_pillar4_fixes",
        sample_label="r10265 p03 自由研究所->長崎県支部連合会 4rows=¥426,000",
    )

    # r8370 p15 (はせ浩金沢市後援会 ¥2,000,000)
    pending += _update_row(
        conn, "form_07_donations", 743420, name_col="cleaned_name",
        new_name="はせ浩金沢市後援会", new_amount=2000000,
        new_entity_id=_entity_exists(conn, "D000000010458") or "__KEEP__",
        vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_d_pillar4_fixes", sample_label="r8370 p15 はせ浩金沢市後援会 ¥2M",
    )
    pending += _update_row_date(
        conn, "form_07_donations", 743420, new_date_str="R7/12/25", new_date_iso="2025-12-25",
        execute=execute, stats=stats, stat_key="part_d_pillar4_fixes",
    )
    # r8630 p06 (大野 りえ 300,000 x 12 = 3,600,000 + delete subtotal leak 761119)
    for rid in range(761107, 761119):
        pending += _update_row(
            conn, "form_07_donations", rid, name_col="cleaned_name",
            new_name="大野 りえ",
            vtrans=vtrans, touched_eids=touched_eids, execute=execute, stats=stats,
            stat_key="part_d_pillar4_fixes", sample_label="r8630 p06 大野 りえ",
        )
        pending = _flush(conn, pending, execute)
    pending += _delete_row_if_match(
        conn, "form_07_donations", 761119,
        expect_report_uid=8630, expect_amount=8600000,
        touched_eids=touched_eids, execute=execute, stats=stats,
        stat_key="part_d_pillar4_fixes", sample_label="r8630 p06 O: CONT subtotal leak",
    )

    if execute and pending > 0:
        conn.commit()
        pending = 0

    # ------------------------------------------------------------------
    # Part E: Strict zero-reference active orphan sweep
    # ------------------------------------------------------------------
    if execute and touched_eids:
        referenced: Set[str] = set()
        for tbl, col in ALL_REF_TABLES:
            if tbl not in existing_tables:
                continue
            for (ref_eid,) in conn.execute(
                f"SELECT DISTINCT {col} FROM {tbl} WHERE {col} IS NOT NULL AND {col} != ''"
            ).fetchall():
                referenced.add(str(ref_eid))
        for eid in sorted(touched_eids - referenced):
            ent_row = conn.execute("SELECT status FROM entities WHERE entity_id=?", (eid,)).fetchone()
            if ent_row is None or ent_row[0] != "active":
                continue
            if has_clusters:
                conn.execute("DELETE FROM entity_clusters WHERE entity_id=? OR unique_entity_id=?", (eid, eid))
            conn.execute("DELETE FROM entities WHERE entity_id=?", (eid,))
            stats["deleted_zero_ref_entities"] += 1
            pending += 1
            pending = _flush(conn, pending, execute)
        if pending > 0:
            conn.commit()

    dangling_after = audit_dangling_form_entity_ids(conn)
    stats["dangling_after"] = dangling_after
    if dangling_after:
        raise RuntimeError(f"[FAIL-FAST] Dangling entity_ids after Drop 228: {dangling_after}")
    return stats


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 228 (案B): Pillar 1–4 idempotent repairs.")
    parser.add_argument("--base-db", type=Path, default=pf_paths.get_phase1_refresh_dir() / "base.db")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True)
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    execute = bool(args.execute)
    db_path = args.base_db
    if not db_path.is_file():
        raise FileNotFoundError(f"base.db not found: {db_path}")

    uri_mode = "" if execute else "?mode=ro"
    conn = sqlite3.connect(f"file:{db_path.as_posix()}{uri_mode}", uri=True, timeout=30.0)
    try:
        if execute:
            conn.execute("PRAGMA journal_mode=WAL")
        stats = apply_drop228(conn, execute=execute)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
