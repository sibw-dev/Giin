# -*- coding: utf-8 -*-
"""Drop 188: Deterministic L2/L1 repair for A-2 patterns and u9691 DROP187_REOCR_ amount spikes ($0.00).

Passes:
  - Pass 1 (L2 raw_text glued-date spikes & page_subtotal trailing 3-digit inflation):
      - Repairs form_05/07/14/15/16 page_subtotal rows >= 1,000,000,000 where amount // 1000 matches
        SUM(detail.amount) on the same (file_id, page_no) (including trailing 3-digit OCR noise like 155/151/115/211/113).
      - Repairs form_05/07/14/15/16 detail rows >= 10,000,000 using apply_l05_raw_text_amount_repairs
        (plus safe handling of 2-token glued Reiwa dates like '7 30', '7 77', '71 11 31', '198 8' when verified
        against raw_text left boxes and/or page_subtotal).
      - For rows with a leading standalone vertical-rule '1' cell (e.g. '1 | 2 0 3 | 0 0 0 | 7 111 28'),
        disambiguates 203,000 vs 1,203,000 using page_subtotal diff when available, falling back to stripping
        the standalone vertical-rule '1' cell only when 3-digit+3-digit boxes follow directly.
  - Pass 2 (form_07_donations section continuation donor_category='政治団体' & header/subtotal leak cleanup):
      - Cleans u9691 file_id=9781 page_no >= 12 form-header leak rows with amount IS NULL (e.g. '(7)寄付の内訳').
      - Reclassifies u9691 file_id=9781 page_no >= 12 real detail rows from donor_category='個人' to '政治団体'
        (section starts at p.12 after p.1-10 individual and p.11 corp), re-cleansing with entity_type_hint='political_org'
        and registering/linking D... entity_ids (NEVER altering form_02_summary / form_13_expense_summary).
      - Globally reclassifies form_07_donations detail rows where donor_category='個人' AND (entity_id LIKE 'D%'
        OR (occupation_raw IS NULL AND clear political org name)).
  - Pass 3 (L1 OCR 'E 本維新の会...' fix, form_05/07 truncated branch resolution, parenthesized-rep match, 日本保守党 HQ fix):
      - Re-cleanses form_05/07/15/16 rows matching [三ヨ口目曰EＥ]本維新の会 / leading 本維新の会.
      - Applies strict Drop 187 Pass 3c unique-prefix / 1:1 exact-amount anchor resolution to form_05/07/15/16
        (len >= 9, same party/pref/house/branch number) and populates missing entity_id on form_05_grant_income.
      - Links unambiguous org names X to unique digitized org X(代表者名) when pref non-contradicting and opposite-side
        amount matches 1:1 (e.g. '新政策研究会' -> '新政策研究会(西村 明宏)' ¥5,540,000).
      - Reassigns u7054 '日本保守党' rows (HQ address 麹町2-2-31) from 0-yen Tokyo org D000000022100 to HQ D000000028470.

Safety invariants:
  - Cost $0.00 (no paid API, no OCR).
  - NEVER modifies form_02_summary or form_13_expense_summary.
  - WAL mode, timeout=30.0, chunked commits every 50 items.
  - Drop 179 bidirectional sync_entity_sequences(base_conn, batch_conn) before and after.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.base_db.metadata import _parse_era_to_iso
from pipeline.cleansing import AbrGeocoderResolver, clean_address, clean_name
from pipeline.cleansing.name import is_ditto_token, is_non_entity_reference_name, is_subtotal_leak_name
from pipeline.entity_id import LocalNtaCorporateResolver, register_or_get_entity, sync_entity_sequences
from pipeline.entity_id.registry import sync_clusters_from_entities
from pipeline.forms.amount_repairs import apply_l05_raw_text_amount_repairs, parse_compact_reiwa_date
from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_batch_db

PARTY_PREFIXES: Tuple[str, ...] = (
    "自由民主党", "立憲民主党", "公明党", "日本維新の会", "国民民主党",
    "日本共産党", "参政党", "れいわ新選組", "いのちの党", "社会民主党",
    "日本保守党", "チームみらい", "みんなでつくる党",
)

PREF_TO_JIS: Dict[str, str] = {
    "北海道": "01", "青森県": "02", "岩手県": "03", "宮城県": "04", "秋田県": "05",
    "山形県": "06", "福島県": "07", "茨城県": "08", "栃木県": "09", "群馬県": "10",
    "埼玉県": "11", "千葉県": "12", "東京都": "13", "神奈川県": "14", "新潟県": "15",
    "富山県": "16", "石川県": "17", "福井県": "18", "山梨県": "19", "長野県": "20",
    "岐阜県": "21", "静岡県": "22", "愛知県": "23", "三重県": "24", "滋賀県": "25",
    "京都府": "26", "大阪府": "27", "兵庫県": "28", "奈良県": "29", "和歌山県": "30",
    "鳥取県": "31", "島根県": "32", "岡山県": "33", "広島県": "34", "山口県": "35",
    "徳島県": "36", "香川県": "37", "愛媛県": "38", "高知県": "39", "福岡県": "40",
    "佐賀県": "41", "長崎県": "42", "熊本県": "43", "大分県": "44", "宮崎県": "45",
    "鹿児島県": "46", "沖縄県": "47",
}

TABLES: Dict[int, Dict[str, str]] = {
    5: {"table": "form_05_grant_income", "name": "grantor_name_raw", "addr": "office_address_raw", "occ": "", "item": ""},
    7: {"table": "form_07_donations", "name": "donor_name_raw", "addr": "address_raw", "occ": "occupation_raw", "item": "donor_category"},
    14: {"table": "form_14_ordinary_expenses", "name": "payee_name_raw", "addr": "address_raw", "occ": "", "item": "item_category"},
    15: {"table": "form_15_political_expenses", "name": "payee_name_raw", "addr": "address_raw", "occ": "", "item": "item_category"},
    16: {"table": "form_16_grants_detail", "name": "recipient_name_raw", "addr": "office_address_raw", "occ": "", "item": "expense_item_raw"},
}

_FORM07_HDR_LEAK_RE = re.compile(r"^\(\d+\)\s*(?:寄付|寄附|寄府|支出|収入)")
_CLEAR_POL_ORG_KW_RE = re.compile(
    r"(?:後援会|政策研究会|政治連盟|選挙区支部|総支部連合会|支部連合会|総支部|支部|政経フォーラム|政経研究会|政治経済研究所|維新の会)"
)
_PREF_RE = re.compile(
    r"(北海道|東京都|大阪府|京都府|(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県)"
)
_KANJI_MP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "〇": 0, "零": 0}
_KANJI_MULT = {"十": 10, "百": 100}
_VR_SHORT_DATE_TAIL_RE = re.compile(r"^(?:7[\s/\.]+(?:30|77)|71[\s/\.]+11[\s/\.]+31|198[\s/\.]+8)$")
_VR_CELL_UNIT_RE = re.compile(r"^(?:十億|千億|百万|万百|白万|百百|白力|日力|自力|日万|白方|日方|十倍|十餘|十歳|\+T|千円|千|円|万|億|干|チ)\s*")
_ISHIN_SEARCH_RE = re.compile(r"(?:[三ヨ口目曰EＥ]\s*本維新の会|^本維新の会)")
_SUBTOTAL_TRAIL_3_KNOWN = frozenset({155, 151, 115, 551, 215, 211, 113, 121, 157, 144, 177})
_GENERIC_DONOR_NOISE_RE = re.compile(r"^(?:株式会社|有限会社|合同会社|合資会社|合名会社)")


def _kanji_num_to_arabic(s: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        t = m.group(0)
        if not any(c in _KANJI_MULT for c in t):
            return "".join(str(_KANJI_MP[c]) for c in t)
        val = 0
        cur = 0
        for c in t:
            if c in _KANJI_MP:
                cur = _KANJI_MP[c]
            elif c in _KANJI_MULT:
                val += (cur if cur else 1) * _KANJI_MULT[c]
                cur = 0
        return str(val + cur)

    return re.sub(r"[〇零一二三四五六七八九十百]+", _repl, s)


def _canon_branch_key(name: str) -> str:
    s = unicodedata.normalize("NFKC", name or "")
    s = re.sub(r"\(代表者[:：][^)]+\)|（代表者[:：][^）]+）", "", s)
    s = re.sub(r"\(旧[・･][^)]+\)|（旧[・･][^）]+）", "", s)
    s = re.sub(r"[\s\u3000・･\-ー―‐.．,、()（）「」『』]", "", s)
    return _kanji_num_to_arabic(s)


def _extract_party(name: str) -> str:
    n = unicodedata.normalize("NFKC", name or "").replace(" ", "").replace("　", "")
    if n.startswith("れいわ新選組") or n.startswith("いのちの党"):
        return "いのちの党"
    for p in PARTY_PREFIXES:
        if n.startswith(p):
            return p
    return ""


def _extract_pref(name: str) -> str:
    m = _PREF_RE.search(name or "")
    return m.group(1) if m else ""


def _extract_house(name: str) -> str:
    if "参議院比例" in name:
        return "参比例"
    if "衆議院比例" in name:
        return "衆比例"
    if "参議院" in name:
        return "参選挙"
    if "衆議院" in name:
        return "衆選挙"
    if "選挙区" in name or "選挙" in name:
        return "選挙"
    return ""


def _extract_branch_num(name: str) -> str:
    s = _kanji_num_to_arabic(unicodedata.normalize("NFKC", name or ""))
    m = re.search(r"第(\d+)", s)
    return m.group(1) if m else ""


def _try_repair_extra_glued_vr_detail(raw_text: str, cur_amt: int, page_subtotal_clean: Optional[int], other_sum: int) -> Tuple[int, Optional[str]]:
    """Handle leftover glued VR date patterns like '7 30', '7 77', '71 11 31', '198 8' strictly when digits match left boxes."""
    norm_rt = unicodedata.normalize("NFKC", raw_text or "")
    cells = [c.strip() for c in norm_rt.split("|") if c.strip()]
    s_amt = str(cur_amt)
    for i in range(2, len(cells)):
        c = cells[i]
        if not _VR_SHORT_DATE_TAIL_RE.fullmatch(c):
            continue
        digs = re.sub(r"\D", "", c)
        if not digs or len(s_amt) <= len(digs) or not s_amt.endswith(digs):
            continue
        base_s = s_amt[: -len(digs)]
        if not base_s.isdigit():
            continue
        base_val = int(base_s)
        if base_val <= 0:
            continue
        left_parts: List[str] = []
        for j in range(i - 1, -1, -1):
            lc = _VR_CELL_UNIT_RE.sub("", cells[j]).strip()
            if not lc:
                continue
            if re.fullmatch(r"[\d\s,\.]+", lc):
                left_parts.append(re.sub(r"\D", "", lc))
            else:
                break
        left_parts.reverse()
        if not left_parts:
            continue
        left_s = "".join(left_parts).lstrip("0")
        if left_s == base_s.lstrip("0") or (
            len(left_parts) >= 3 and left_parts[0] == "1" and "".join(left_parts[1:]).lstrip("0") == base_s.lstrip("0")
        ):
            rec_d = "R7/7/7" if c == "7 77" else ("R7/11/31" if "11 31" in c else None)
            if rec_d == "R7/11/31":
                rec_d = None
            return base_val, rec_d
    # Disambiguate leading standalone '1' cell if page_subtotal is known
    if cur_amt >= 1_000_000 and str(cur_amt).startswith("1"):
        for i in range(2, len(cells)):
            if cells[i] != "1":
                continue
            if i + 2 < len(cells) and re.fullmatch(r"\d\s*\d\s*\d", cells[i + 1]) and re.fullmatch(r"\d\s*\d\s*\d", cells[i + 2]):
                alt_s = str(cur_amt)[1:]
                if alt_s.isdigit():
                    alt_v = int(alt_s)
                    if page_subtotal_clean is not None and (other_sum + alt_v) == page_subtotal_clean:
                        return alt_v, None
    return cur_amt, None


def _build_existing_pol_org_index(
    conn: sqlite3.Connection,
) -> Tuple[Dict[str, List[Tuple[str, str, str, str]]], Dict[str, List[Tuple[str, str, str, str]]]]:
    """Build (core_orgs_by_key, all_pol_entities_by_key) mapping canon_key -> [(unique_eid, name, pref_code, org_cat)]."""
    core_by_key: Dict[str, List[Tuple[str, str, str, str]]] = defaultdict(list)
    seen_core: Set[Tuple[str, str]] = set()
    for ueid, oname, pcode, ocat in conn.execute(
        """
        SELECT ec.unique_entity_id, o.org_name, COALESCE(o.pref_code, '00'), COALESCE(o.org_category, '')
          FROM core_organizations o
          JOIN entity_clusters ec ON ec.entity_id = o.entity_id
         WHERE o.org_name IS NOT NULL AND o.org_name != ''
        """
    ).fetchall():
        ck = _canon_branch_key(str(oname))
        ueid_s = str(ueid)
        if ck and (ck, ueid_s) not in seen_core:
            seen_core.add((ck, ueid_s))
            core_by_key[ck].append((ueid_s, str(oname), str(pcode or "00").zfill(2), str(ocat or "")))

    ent_by_key: Dict[str, List[Tuple[str, str, str, str]]] = defaultdict(list)
    seen_ent: Set[Tuple[str, str]] = set()
    for ueid, cname, pcode, etype in conn.execute(
        """
        SELECT ec.unique_entity_id, e.canonical_name, COALESCE(e.pref_code, '00'), COALESCE(e.entity_type, '')
          FROM entities e
          JOIN entity_clusters ec ON ec.entity_id = e.entity_id
         WHERE e.status = 'active' AND e.entity_type IN ('political_org', 'party')
           AND e.canonical_name IS NOT NULL AND e.canonical_name != ''
        """
    ).fetchall():
        ck = _canon_branch_key(str(cname))
        ueid_s = str(ueid)
        if ck and (ck, ueid_s) not in seen_ent:
            seen_ent.add((ck, ueid_s))
            ent_by_key[ck].append((ueid_s, str(cname), str(pcode or "00").zfill(2), str(etype or "")))
    return core_by_key, ent_by_key


def _resolve_or_register_pol_org(
    conn: sqlite3.Connection,
    nm_final: str,
    ekey: str,
    addr_v: str,
    pref_v: str,
    core_by_key: Dict[str, List[Tuple[str, str, str, str]]],
    ent_by_key: Dict[str, List[Tuple[str, str, str, str]]],
) -> str:
    """Resolve against existing political_org clusters first (pref-conflict guarded), else register with resolver=None."""
    eff_pref = pref_v or ""
    if not eff_pref and addr_v:
        m_a = _PREF_RE.match(unicodedata.normalize("NFKC", str(addr_v)).strip())
        if m_a:
            eff_pref = m_a.group(1)
    if not eff_pref:
        eff_pref = _extract_pref(nm_final)
    row_pcode = PREF_TO_JIS.get(eff_pref, "")
    ck = _canon_branch_key(nm_final)

    for idx_map, is_core in ((core_by_key, True), (ent_by_key, False)):
        cands = idx_map.get(ck, [])
        if not cands:
            continue
        # Deduplicate by unique_entity_id
        uniq: Dict[str, Tuple[str, str, str, str]] = {}
        for c in cands:
            uniq.setdefault(c[0], c)
        u_list = list(uniq.values())
        if len(u_list) == 1:
            cand_eid, _cnm, cand_pc, _cat = u_list[0]
            if not row_pcode or cand_pc in ("00", row_pcode) or row_pcode == "00":
                return cand_eid
            # If prefecture explicitly conflicts between two non-'00' codes, DO NOT merge homonyms!
            continue
        if is_core:
            party_hq = [c for c in u_list if c[3] == "政党" and c[2] == "00"]
            if len(party_hq) == 1 and (not row_pcode or row_pcode == "00"):
                return party_hq[0][0]
        if row_pcode and row_pcode != "00":
            pf_hits = [c for c in u_list if c[2] == row_pcode]
            if len(pf_hits) == 1:
                return pf_hits[0][0]

    new_eid = register_or_get_entity(
        conn,
        entity_type="political_org",
        canonical_name=nm_final,
        entity_key=ekey,
        prefecture=eff_pref,
        pref_code=row_pcode or "00",
        address=addr_v,
        resolver=None,
    )
    if ck:
        ent_by_key[ck].append((new_eid, nm_final, row_pcode or "00", "political_org"))
    return new_eid


def run_pass1_amount_repairs(conn: sqlite3.Connection, *, dry_run: bool) -> Dict[str, int]:
    stats: Dict[str, int] = defaultdict(int)
    detail_updates: List[Tuple[str, int, Optional[str], Optional[str], int]] = []
    sub_updates: List[Tuple[str, int, int]] = []

    for fno in (5, 7, 14, 15, 16):
        tbl = TABLES[fno]["table"]
        # 1a. Repair detail rows >= 10,000,000 using L0.5 apply_l05_raw_text_amount_repairs (+ targeted extra VR patterns)
        rows = conn.execute(
            f"""
            SELECT id, file_id, page_no, amount, date_str, raw_text
              FROM {tbl}
             WHERE row_kind = 'detail' AND amount >= 10000000 AND raw_text IS NOT NULL
            """
        ).fetchall()
        page_cache: Dict[Tuple[int, int], Tuple[Optional[int], int]] = {}

        def _get_page_sub_info(fid: int, pno: int, cur_val: int) -> Tuple[Optional[int], int]:
            key = (fid, pno)
            if key not in page_cache:
                sub_r = conn.execute(
                    f"SELECT amount FROM {tbl} WHERE file_id=? AND page_no=? AND row_kind='page_subtotal' ORDER BY id DESC LIMIT 1",
                    (fid, pno),
                ).fetchone()
                sub_amt = int(sub_r[0]) if sub_r and sub_r[0] is not None else None
                if sub_amt is not None and sub_amt >= 1_000_000_000 and (sub_amt % 1000) in _SUBTOTAL_TRAIL_3_KNOWN:
                    sub_amt = sub_amt // 1000
                det_sum = conn.execute(
                    f"SELECT COALESCE(SUM(amount), 0) FROM {tbl} WHERE file_id=? AND page_no=? AND row_kind='detail'",
                    (fid, pno),
                ).fetchone()[0]
                page_cache[key] = (sub_amt, int(det_sum or 0))
            sub_amt, tot_sum = page_cache[key]
            return sub_amt, tot_sum - cur_val

        for rid, fid, pno, amt, dstr, rt in rows:
            cur_amt = int(amt)
            new_amt, rec_d = apply_l05_raw_text_amount_repairs(fno, rt, cur_amt, dstr)
            if new_amt is None or new_amt == cur_amt:
                # Only query page_subtotal/detail_sum when raw_text actually looks like a candidate extra VR pattern!
                norm_rt = unicodedata.normalize("NFKC", str(rt))
                cells_chk = [c.strip() for c in norm_rt.split("|") if c.strip()]
                has_short_tail = any(_VR_SHORT_DATE_TAIL_RE.fullmatch(c) for c in cells_chk[2:])
                has_lead_one = cur_amt >= 1_000_000 and str(cur_amt).startswith("1") and "| 1 |" in norm_rt
                if has_short_tail or has_lead_one:
                    sub_clean, other_sum = _get_page_sub_info(int(fid), int(pno), cur_amt)
                    alt_amt, alt_d = _try_repair_extra_glued_vr_detail(rt, cur_amt, sub_clean, other_sum)
                    if alt_amt != cur_amt:
                        new_amt, rec_d = alt_amt, alt_d
            if new_amt is not None and 0 < new_amt < cur_amt:
                new_dstr = dstr
                new_diso = None
                if not dstr and rec_d:
                    new_dstr = rec_d
                    new_diso = _parse_era_to_iso(rec_d)
                detail_updates.append((tbl, new_amt, new_dstr, new_diso, int(rid)))
                stats[f"detail_repaired_f{fno}"] += 1
                if stats["sample_detail"] < 15:
                    print(f"  [P1-det] {tbl} id={rid} fid={fid} p.{pno}: {cur_amt:,} -> {new_amt:,} date={new_dstr}", flush=True)
                    stats["sample_detail"] += 1

        # Apply detail updates per table in 50-row chunks before subtotal checks if not dry_run
        tbl_det_updates = [u for u in detail_updates if u[0] == tbl]
        if not dry_run and tbl_det_updates:
            for i in range(0, len(tbl_det_updates), 50):
                for _t, na, nds, ndi, rid in tbl_det_updates[i : i + 50]:
                    if ndi:
                        conn.execute(f"UPDATE {tbl} SET amount=?, date_str=?, date_iso=? WHERE id=?", (na, nds, ndi, rid))
                    else:
                        conn.execute(f"UPDATE {tbl} SET amount=? WHERE id=?", (na, rid))
                conn.commit()

        # 1b. Repair page_subtotal rows >= 1,000,000,000 with trailing 3-digit noise (batched detail fetch!)
        det_override: Dict[int, int] = {u[4]: u[1] for u in tbl_det_updates}
        sub_rows = conn.execute(
            f"""
            SELECT id, file_id, page_no, amount, raw_text
              FROM {tbl}
             WHERE row_kind = 'page_subtotal' AND amount >= 1000000000
            """
        ).fetchall()
        det_sums_by_fp: Dict[Tuple[int, int], int] = defaultdict(int)
        if sub_rows:
            sub_fids = sorted({int(r[1]) for r in sub_rows})
            for i_ch in range(0, len(sub_fids), 200):
                ch = sub_fids[i_ch : i_ch + 200]
                ph = ",".join("?" for _ in ch)
                for dr_id, dr_fid, dr_pno, dr_amt in conn.execute(
                    f"SELECT id, file_id, page_no, amount FROM {tbl} WHERE file_id IN ({ph}) AND row_kind='detail'",
                    ch,
                ).fetchall():
                    det_sums_by_fp[(int(dr_fid), int(dr_pno))] += det_override.get(int(dr_id), int(dr_amt or 0))
        for rid, fid, pno, amt, rt in sub_rows:
            cur_amt = int(amt)
            cand_amt = cur_amt // 1000
            trail3 = cur_amt % 1000
            if cand_amt <= 0:
                continue
            det_sum = det_sums_by_fp.get((int(fid), int(pno)), 0)
            if det_sum == cand_amt or (
                trail3 in _SUBTOTAL_TRAIL_3_KNOWN
                and det_sum > 0
                and abs(det_sum - cand_amt) < abs(det_sum - cur_amt)
                and det_sum <= cand_amt * 2
            ):
                sub_updates.append((tbl, cand_amt, int(rid)))
                stats[f"subtotal_repaired_f{fno}"] += 1
                if stats["sample_sub"] < 15:
                    print(f"  [P1-sub] {tbl} id={rid} fid={fid} p.{pno}: {cur_amt:,} -> {cand_amt:,} (det_sum={det_sum:,}, trail={trail3})", flush=True)
                    stats["sample_sub"] += 1

        tbl_sub_updates = [u for u in sub_updates if u[0] == tbl]
        if not dry_run and tbl_sub_updates:
            for i in range(0, len(tbl_sub_updates), 50):
                for _t, na, rid in tbl_sub_updates[i : i + 50]:
                    conn.execute(f"UPDATE {tbl} SET amount=? WHERE id=?", (na, rid))
                conn.commit()

    stats["total_detail_repaired"] = len(detail_updates)
    stats["total_subtotal_repaired"] = len(sub_updates)
    return dict(stats)


def _is_clear_political_org_name(name: str, party_known_names: Set[str]) -> bool:
    s = unicodedata.normalize("NFKC", str(name or "")).strip()
    if not s or is_ditto_token(s) or is_subtotal_leak_name(s) or is_non_entity_reference_name(s):
        return False
    if _GENERIC_DONOR_NOISE_RE.match(s) or any(k in s for k in ("株式会社", "有限会社", "合同会社", "組合", "病院", "大学")):
        return False
    if s in party_known_names:
        return True
    if _extract_party(s):
        return True
    return bool(_CLEAR_POL_ORG_KW_RE.search(s))


def run_pass2_form07_category_and_leaks(
    conn: sqlite3.Connection,
    core_by_key: Dict[str, List[Tuple[str, str, str, str]]],
    ent_by_key: Dict[str, List[Tuple[str, str, str, str]]],
    *,
    dry_run: bool,
) -> Dict[str, int]:
    stats: Dict[str, int] = defaultdict(int)

    # 2a. Clean u9691 file_id=9781 page_no >= 12 NULL-amount header leak rows
    hdr_rows = conn.execute(
        """
        SELECT id, page_no, donor_name_raw, cleaned_name, amount
          FROM form_07_donations
         WHERE file_id = 9781 AND page_no >= 12 AND row_kind = 'detail' AND amount IS NULL
        """
    ).fetchall()
    hdr_del_ids: List[int] = []
    for rid, pno, dnr, cnm, amt in hdr_rows:
        lbl = unicodedata.normalize("NFKC", str(cnm or dnr or "")).strip()
        if _FORM07_HDR_LEAK_RE.match(lbl) or is_subtotal_leak_name(lbl) or is_non_entity_reference_name(lbl):
            hdr_del_ids.append(int(rid))
    stats["u9691_9781_hdr_leaks_deleted"] = len(hdr_del_ids)
    if not dry_run and hdr_del_ids:
        for i in range(0, len(hdr_del_ids), 50):
            ch = hdr_del_ids[i : i + 50]
            ph = ",".join("?" for _ in ch)
            conn.execute(f"DELETE FROM form_07_donations WHERE id IN ({ph})", ch)
            conn.commit()

    # Known political org canonical names from core_organizations + entities
    known_pol_names: Set[str] = set()
    for (nm,) in conn.execute("SELECT org_name FROM core_organizations WHERE org_name IS NOT NULL").fetchall():
        n = unicodedata.normalize("NFKC", str(nm)).strip()
        if len(n) >= 3:
            known_pol_names.add(n)

    # 2b. u9691 file_id=9781 page_no >= 12 section continuation ('個人' -> '政治団体')
    sec_rows = conn.execute(
        """
        SELECT id, page_no, donor_category, donor_name_raw, cleaned_name, address_raw, cleaned_address, prefecture, entity_id, amount
          FROM form_07_donations
         WHERE file_id = 9781 AND page_no >= 12 AND row_kind = 'detail'
           AND COALESCE(donor_category, '') != '政治団体'
           AND COALESCE(donor_category, '') != '法人その他の団体'
        """
    ).fetchall()
    hdr_del_set = set(hdr_del_ids)
    reclass_targets: Dict[int, Tuple[Any, ...]] = {}
    for r in sec_rows:
        rid = int(r[0])
        if rid in hdr_del_set:
            continue
        nm_chk = str(r[4] or r[3] or "").strip()
        if not nm_chk or _FORM07_HDR_LEAK_RE.match(nm_chk) or is_subtotal_leak_name(nm_chk):
            continue
        reclass_targets[rid] = r
        stats["u9691_9781_reclass_to_pol"] += 1

    # 2c. Global form_07_donations rows where donor_category='個人' but entity_id LIKE 'D%' or clear political org name w/o occupation
    glob_rows = conn.execute(
        """
        SELECT id, page_no, donor_category, donor_name_raw, cleaned_name, address_raw, cleaned_address, prefecture, entity_id, amount
          FROM form_07_donations
         WHERE row_kind = 'detail'
           AND donor_category = '個人'
           AND (
               entity_id LIKE 'D%'
               OR (COALESCE(TRIM(occupation_raw), '') = '' AND COALESCE(cleaned_name, donor_name_raw, '') != '')
           )
        """
    ).fetchall()
    for r in glob_rows:
        rid = int(r[0])
        if rid in reclass_targets or rid in hdr_del_set:
            continue
        nm_chk = str(r[4] or r[3] or "").strip()
        eid = str(r[8] or "")
        if eid.startswith("D") or _is_clear_political_org_name(nm_chk, known_pol_names):
            reclass_targets[rid] = r
            stats["global_f07_reclass_to_pol"] += 1

    stats["total_f07_reclass_to_pol"] = len(reclass_targets)
    print(f"  [P2] u9691 9781 hdr_del={stats['u9691_9781_hdr_leaks_deleted']}, u9691_reclass={stats['u9691_9781_reclass_to_pol']}, global_reclass={stats['global_f07_reclass_to_pol']}")

    if not dry_run and reclass_targets:
        items = list(reclass_targets.values())
        for i in range(0, len(items), 50):
            chunk = items[i : i + 50]
            for rid, _pno, _dcat, dnr, cnm, addr_raw, c_addr, pref, eid, _amt in chunk:
                name_in = str(dnr or cnm or "").strip()
                cn = clean_name(name_in)
                nm_final = cn.cleaned_text or str(cnm or name_in).strip()
                new_eid = eid
                if nm_final and not str(eid or "").startswith("D"):
                    new_eid = _resolve_or_register_pol_org(
                        conn,
                        nm_final,
                        cn.entity_key,
                        str(c_addr or addr_raw or ""),
                        str(pref or ""),
                        core_by_key,
                        ent_by_key,
                    )
                conn.execute(
                    """
                    UPDATE form_07_donations
                       SET donor_category = '政治団体',
                           cleaned_name = ?,
                           name_entity_key = ?,
                           entity_id = ?
                     WHERE id = ?
                    """,
                    (nm_final, cn.entity_key, new_eid, int(rid)),
                )
            conn.commit()
    return dict(stats)


def run_pass3_l1_and_links(
    conn: sqlite3.Connection,
    core_by_key: Dict[str, List[Tuple[str, str, str, str]]],
    ent_by_key: Dict[str, List[Tuple[str, str, str, str]]],
    *,
    dry_run: bool,
) -> Dict[str, int]:
    stats: Dict[str, int] = defaultdict(int)

    # 3a. Re-cleanse 'E 本維新の会...' / leading '本維新の会...' across f5/7/15/16
    for fno in (5, 7, 15, 16):
        spec = TABLES[fno]
        tbl, ncol, acol = spec["table"], spec["name"], spec["addr"]
        rows = conn.execute(
            f"""
            SELECT id, {ncol}, cleaned_name, {acol}, cleaned_address, prefecture, entity_id
              FROM {tbl}
             WHERE row_kind = 'detail'
               AND (cleaned_name LIKE '%本維新の会%' OR {ncol} LIKE '%本維新の会%')
            """
        ).fetchall()
        updates = []
        for rid, nraw, cnm, araw, caddr, pref, eid in rows:
            src = str(cnm or nraw or "").strip()
            if "日本維新の会" in src:
                continue
            if not _ISHIN_SEARCH_RE.search(src):
                continue
            # Also handle bare leading '本維新の会' -> '日本維新の会'
            fixed_in = re.sub(r"^本維新の会", "日本維新の会", src)
            cn = clean_name(fixed_in)
            nm_final = cn.cleaned_text or fixed_in
            if "日本維新の会" not in nm_final:
                continue
            updates.append((int(rid), nm_final, cn.entity_key, caddr or araw or "", pref or "", eid))
            if stats["sample_ishin"] < 10:
                print(f"  [P3a] {tbl} id={rid}: {src!r} -> {nm_final!r}")
                stats["sample_ishin"] += 1
        stats[f"ishin_fixed_f{fno}"] = len(updates)
        if not dry_run and updates:
            for i in range(0, len(updates), 50):
                for rid, nm_final, ekey, addr_v, pref_v, _eid in updates[i : i + 50]:
                    new_eid = _resolve_or_register_pol_org(
                        conn,
                        nm_final,
                        ekey,
                        addr_v,
                        pref_v,
                        core_by_key,
                        ent_by_key,
                    )
                    conn.execute(
                        f"UPDATE {tbl} SET cleaned_name=?, name_entity_key=?, entity_id=? WHERE id=?",
                        (nm_final, ekey, new_eid, rid),
                    )
                conn.commit()

    # 3b. u7054 '日本保守党' HQ reassignment (address 麹町2-2-31 -> D000000028470)
    hq_row = conn.execute(
        "SELECT entity_id FROM core_organizations WHERE org_name='日本保守党' AND pref_code='00' LIMIT 1"
    ).fetchone()
    if hq_row:
        hq_eid = str(hq_row[0])
        for fno in (15, 16):
            spec = TABLES[fno]
            tbl, ncol, acol = spec["table"], spec["name"], spec["addr"]
            h_rows = conn.execute(
                f"""
                SELECT id, {ncol}, cleaned_name, {acol}, entity_id, amount
                  FROM {tbl}
                 WHERE report_uid = 7054
                   AND row_kind = 'detail'
                   AND (cleaned_name = '日本保守党' OR {ncol} = '日本保守党')
                   AND COALESCE(entity_id, '') != ?
                """,
                (hq_eid,),
            ).fetchall()
            stats[f"hoshu_hq_fixed_f{fno}"] = len(h_rows)
            if h_rows:
                print(f"  [P3b] u7054 {tbl} -> {hq_eid}: {len(h_rows)} rows (sum={sum(int(r[5] or 0) for r in h_rows):,})")
            if not dry_run and h_rows:
                for r in h_rows:
                    conn.execute(
                        f"UPDATE {tbl} SET cleaned_name='日本保守党', entity_id=? WHERE id=?",
                        (hq_eid, int(r[0])),
                    )
                conn.commit()

    # Build digitized political_org index for 3c & 3d
    dig_orgs: List[Tuple[str, str, str, str, str, str, str]] = []  # (unique_eid, org_name, canon_key, party, pref, house, bnum)
    base_name_to_orgs: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)  # base_no_paren -> [(unique_eid, org_name, pref_code)]
    for ueid, oname, pcode in conn.execute(
        """
        SELECT ec.unique_entity_id, o.org_name, COALESCE(o.pref_code, '00')
          FROM core_organizations o
          JOIN entity_clusters ec ON ec.entity_id = o.entity_id
         WHERE o.org_name IS NOT NULL AND o.org_name != ''
        """
    ).fetchall():
        ueid_s = str(ueid)
        oname_s = unicodedata.normalize("NFKC", str(oname)).strip()
        pc_s = str(pcode or "00").zfill(2)
        ck = _canon_branch_key(oname_s)
        party = _extract_party(oname_s)
        pref = _extract_pref(oname_s)
        house = _extract_house(oname_s)
        bnum = _extract_branch_num(oname_s)
        if party and len(ck) >= 9:
            dig_orgs.append((ueid_s, oname_s, ck, party, pref, house, bnum))
        if re.search(r"[\(（][^\)）]+[\)）]\s*$", oname_s):
            base_nm = re.sub(r"[\(（][^\)）]+[\)）]\s*$", "", oname_s).strip()
            if len(base_nm) >= 4:
                base_name_to_orgs[base_nm].append((ueid_s, oname_s, pc_s))

    # Deduplicate dig_orgs by unique_eid
    dig_by_ueid: Dict[str, Tuple[str, str, str, str, str, str, str]] = {}
    for rec in dig_orgs:
        dig_by_ueid.setdefault(rec[0], rec)
    dig_list = list(dig_by_ueid.values())

    # 3c. Strict unique-prefix truncated branch resolution on form_05 / form_07 (and missing entity_id on form_05)
    for fno in (5, 7, 15, 16):
        spec = TABLES[fno]
        tbl, ncol, acol = spec["table"], spec["name"], spec["addr"]
        where_extra = "AND donor_category = '政治団体'" if fno == 7 else ""
        if fno in (15, 16):
            where_extra = (
                "AND (cleaned_name LIKE '%選挙%' OR cleaned_name LIKE '%支部%' OR cleaned_name LIKE '%比例%' "
                "OR cleaned_name LIKE '%連合%' OR cleaned_name LIKE '%参議%' OR cleaned_name LIKE '%衆議%' "
                "OR cleaned_name LIKE '%維新%' OR cleaned_name LIKE '%民主%' OR cleaned_name LIKE '%公明%' "
                "OR cleaned_name LIKE '%共産%' OR cleaned_name LIKE '%参政%')"
            )
        rows = conn.execute(
            f"""
            SELECT id, report_uid, {ncol}, cleaned_name, {acol}, cleaned_address, prefecture, entity_id, amount
              FROM {tbl}
             WHERE row_kind = 'detail' {where_extra}
               AND COALESCE(cleaned_name, {ncol}, '') != ''
            """
        ).fetchall()
        prefix_updates: List[Tuple[int, str, str]] = []
        null_eid_f5_updates: List[Tuple[int, str, str, str, str]] = []
        for rid, ruid, nraw, cnm, araw, caddr, pref, eid, amt in rows:
            nm = unicodedata.normalize("NFKC", str(cnm or nraw or "")).strip()
            if fno == 5 and (eid is None or str(eid).strip() == ""):
                if (
                    not is_ditto_token(nm)
                    and not is_subtotal_leak_name(nm)
                    and not is_non_entity_reference_name(nm)
                    and not re.fullmatch(r"[\d\s\-/\.,]+", nm)
                ):
                    null_eid_f5_updates.append((int(rid), nm, str(caddr or araw or ""), str(pref or ""), str(amt or "")))
            party = _extract_party(nm)
            if not party:
                continue
            # Only attempt prefix resolution on clearly truncated names (never complete org names ending in 会/連合/委員会/連盟/支部/本部/団)
            if nm.endswith(("支部", "連合会", "本部", "国会議員団", "連合", "委員会", "会", "協会", "連盟", "事務所")):
                continue
            ck = _canon_branch_key(nm)
            if len(ck) < 9:
                continue
            p_pref = _extract_pref(nm)
            p_house = _extract_house(nm)
            p_bnum = _extract_branch_num(nm)
            if ("比例区" in nm or "選挙区" in nm) and not p_bnum:
                continue
            cands = [
                d for d in dig_list
                if d[3] == party
                and d[2].startswith(ck)
                and d[2] != ck
                and (not p_pref or d[4] == p_pref)
                and (not p_house or (d[5] and d[5] == p_house) or (p_house == "選挙" and "選挙" in d[5]))
                and (not p_bnum or d[6] == p_bnum)
            ]
            if len(cands) == 1:
                tgt_ueid, tgt_name = cands[0][0], cands[0][1]
                if str(eid or "") != tgt_ueid:
                    prefix_updates.append((int(rid), tgt_name, tgt_ueid))
                    if stats["sample_prefix"] < 15:
                        print(f"  [P3c] {tbl} r={ruid} id={rid}: {nm!r} -> {tgt_name!r} ({tgt_ueid})")
                        stats["sample_prefix"] += 1

        stats[f"prefix_resolved_f{fno}"] = len(prefix_updates)
        if not dry_run and prefix_updates:
            for i in range(0, len(prefix_updates), 50):
                for rid, tgt_name, tgt_ueid in prefix_updates[i : i + 50]:
                    conn.execute(
                        f"UPDATE {tbl} SET cleaned_name=?, entity_id=? WHERE id=?",
                        (tgt_name, tgt_ueid, rid),
                    )
                conn.commit()

        if fno == 5:
            stats["f05_null_eid_registered"] = len(null_eid_f5_updates)
            if not dry_run and null_eid_f5_updates:
                prefix_ids = {u[0] for u in prefix_updates}
                for i in range(0, len(null_eid_f5_updates), 50):
                    for rid, nm, addr_v, pref_v, _amt in null_eid_f5_updates[i : i + 50]:
                        if rid in prefix_ids:
                            continue
                        cn = clean_name(nm)
                        nm_final = cn.cleaned_text or nm
                        new_eid = _resolve_or_register_pol_org(
                            conn,
                            nm_final,
                            cn.entity_key,
                            addr_v,
                            pref_v,
                            core_by_key,
                            ent_by_key,
                        )
                        conn.execute(
                            "UPDATE form_05_grant_income SET cleaned_name=?, name_entity_key=?, entity_id=? WHERE id=?",
                            (nm_final, cn.entity_key, new_eid, rid),
                        )
                    conn.commit()

    # 3d. Parenthesized-rep name match (e.g. '新政策研究会' in u9691 form_07 -> '新政策研究会(西村 明宏)' ¥5,540,000)
    # Only when base name maps to a UNIQUE digitized X(rep) org AND exact amount appears in opposite side
    unique_base_to_org = {k: v[0] for k, v in base_name_to_orgs.items() if len(set(x[0] for x in v)) == 1}
    # Use core_inter_org_reconciliation for exact 1:1 sender_only amount anchor!
    s_only_by_base: Dict[Tuple[str, int], List[str]] = defaultdict(list)
    for s_uid, s_nm, r_uid, s_amt in conn.execute(
        """
        SELECT sender_unique_entity_id, sender_name, receiver_unique_entity_id, sender_amount
          FROM core_inter_org_reconciliation
         WHERE fiscal_year = 'R7'
           AND triage_category = 'both_parsed_omission_or_ocr_suspect'
           AND match_status = 'sender_only'
           AND sender_amount > 50000
        """
    ).fetchall():
        base_nm = re.sub(r"[\(（][^\)）]+[\)）]\s*$", "", unicodedata.normalize("NFKC", str(s_nm or ""))).strip()
        if base_nm in unique_base_to_org and unique_base_to_org[base_nm][0] == str(s_uid):
            s_only_by_base[(base_nm, int(s_amt))].append(str(s_uid))

    paren_updates: List[Tuple[int, str, str]] = []
    for rid, cnm, dnr, eid, amt in conn.execute(
        """
        SELECT id, cleaned_name, donor_name_raw, entity_id, amount
          FROM form_07_donations
         WHERE row_kind = 'detail' AND donor_category = '政治団体' AND amount > 50000
        """
    ).fetchall():
        nm = unicodedata.normalize("NFKC", str(cnm or dnr or "")).strip()
        if nm not in unique_base_to_org:
            continue
        tgt_ueid, tgt_name, _pc = unique_base_to_org[nm]
        if str(eid or "") == tgt_ueid:
            continue
        hits = s_only_by_base.get((nm, int(amt)), [])
        if len(set(hits)) == 1 and hits[0] == tgt_ueid:
            paren_updates.append((int(rid), tgt_name, tgt_ueid))
            print(f"  [P3d] form_07 id={rid}: {nm!r} ({int(amt):,}) -> {tgt_name!r} ({tgt_ueid})")
    stats["paren_rep_linked_f07"] = len(paren_updates)
    if not dry_run and paren_updates:
        for i in range(0, len(paren_updates), 50):
            for rid, tgt_name, tgt_ueid in paren_updates[i : i + 50]:
                conn.execute(
                    "UPDATE form_07_donations SET cleaned_name=?, entity_id=? WHERE id=?",
                    (tgt_name, tgt_ueid, rid),
                )
            conn.commit()

    return dict(stats)


def main() -> int:
    configure_utf8_stdio()
    ap = argparse.ArgumentParser(description="Drop 188 deterministic L2/L1 repair script ($0.00)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    base_db = get_default_base_db()
    batch_db = get_default_batch_db()
    print(f"[Drop 188] base_db={base_db} dry_run={args.dry_run}")

    conn = sqlite3.connect(str(base_db), timeout=60.0)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 60000")
    bconn: Optional[sqlite3.Connection] = None
    if os.path.exists(batch_db):
        bconn = sqlite3.connect(str(batch_db), timeout=60.0)
        bconn.execute("PRAGMA journal_mode = WAL")
        bconn.execute("PRAGMA busy_timeout = 60000")

    try:
        if not args.dry_run and bconn is not None:
            sync_entity_sequences(bconn, conn)
            sync_entity_sequences(conn, bconn)
            print("[Drop 188] entity_sequences synced (pre)", flush=True)

        core_by_key, ent_by_key = _build_existing_pol_org_index(conn)
        print(f"[Drop 188] Loaded pol_org index: core_keys={len(core_by_key)}, entity_keys={len(ent_by_key)}", flush=True)

        print("=== Pass 1: L2 raw_text amount & subtotal repairs ===", flush=True)
        s1 = run_pass1_amount_repairs(conn, dry_run=args.dry_run)
        print("Pass 1 summary:", s1, flush=True)

        print("=== Pass 2: form_07 continuation donor_category & header leak cleanup ===", flush=True)
        s2 = run_pass2_form07_category_and_leaks(conn, core_by_key, ent_by_key, dry_run=args.dry_run)
        print("Pass 2 summary:", s2, flush=True)

        print("=== Pass 3: L1 Ishin/Hoshu HQ/form_05/07 prefix/paren-rep links ===", flush=True)
        s3 = run_pass3_l1_and_links(conn, core_by_key, ent_by_key, dry_run=args.dry_run)
        print("Pass 3 summary:", s3, flush=True)

        if not args.dry_run:
            cl_stats = sync_clusters_from_entities(conn)
            conn.commit()
            print(f"[Drop 188] sync_clusters_from_entities: {cl_stats}", flush=True)
            if bconn is not None:
                sync_entity_sequences(conn, bconn)
                sync_entity_sequences(bconn, conn)
                print("[Drop 188] entity_sequences synced (post)", flush=True)
                for c_label, c_obj in (("base.db", conn), ("batch.db", bconn)):
                    seq_rows = c_obj.execute("SELECT prefix, next_seq FROM entity_sequences ORDER BY prefix").fetchall()
                    print(f"  {c_label} entity_sequences: {seq_rows}", flush=True)
        return 0
    finally:
        if bconn is not None:
            bconn.close()
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
