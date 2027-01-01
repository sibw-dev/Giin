# -*- coding: utf-8 -*-
"""Single-SSoT Core ETL: populate core_* tables and entity_clusters inside base.db."""

from collections import Counter, defaultdict
import csv
import difflib
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple
import unicodedata

from giin import member_name_db as mndb

from . import domain as pfdb
from .domain import (
    KEIJO_CATEGORIES,
    PARTY_MATCH_RULES,
    POLITICAL_RECIPIENT_RE,
    PREF_NAME_TO_CODE as _DOMAIN_PREF_NAME_TO_CODE,
    SEIJI_CATEGORIES,
)
from . import donor_normalizer as dnn
from . import keys
from .cleansing.abr_geocoder import (
    DEFAULT_ABR_CACHE_DB,
    ParsedAddressParts,
    _has_admin_anchor_in_input,
    parse_abr_json_payload,
)
from .cleansing.address import clean_address
from .cleansing.name import clean_name, is_explicit_non_political_corp_name
from .core_schema import CORE_INDEX_NAMES, CORE_INDEX_STATEMENTS, init_core_schema
from .diet_members_db import (
    build_member_name_db_dict_from_db,
    count_diet_members,
    load_diet_members_from_db,
)
from .entity_id.registry import (
    init_cluster_schema,
    register_or_get_entity,
    register_party_entity,
    sync_clusters_from_entities,
)
from .entity_id.validator import is_valid_entity_id
from .io_utils import utc_now_iso as _utc_now
from .org_matching import (
    clean_listed_org_name,
    classify_public_office,
    compute_report_verified_status,
    infer_donor_type,
    load_entity_alias_cache,
    load_seijishikin_overrides_map,
    load_soumu_index_meta_lookup,
    match_member_candidates_from_cover,
    norm_person_key,
    normalize_expense_category,
    resolve_entity_id_cached,
    strip_benchmark_suffix_filename,
    build_political_org_reconcile_key,
    infer_org_category_and_clause,
    infer_org_classification,
    normalize_compact_text,
    strip_japanese_ocr_spaces,
    validate_cover_non_incumbent_person,
)

# Official national headquarters org names (pref_code='00') per party short name
_PARTY_RECONCILE_PREFIXES: Tuple[str, ...] = (
    "自由民主党",
    "立憲民主党",
    "公明党",
    "日本維新の会",
    "国民民主党",
    "日本共産党",
    "れいわ新選組",
    "社会民主党",
    "参政党",
    "日本保守党",
    "チームみらい",
)
_ORG_RECONCILE_SUFFIXES: Tuple[str, ...] = (
    "支部連合会",
    "総支部連合会",
    "総支部",
    "支部",
    "委員会",
    "協議会",
)
_PREF_NAME_TO_CODE: Dict[str, str] = {name: code for name, code in _DOMAIN_PREF_NAME_TO_CODE.items() if code != "00"}
_DEFAULT_ABR_COMMON_SQLITE = str(Path(DEFAULT_ABR_CACHE_DB).parent / "abr_geocoder" / "database" / "common.sqlite")
_KANJI_NUM_DIGITS: Dict[str, int] = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


@lru_cache(maxsize=65536)
def _clean_name_cached(raw: str):
    return clean_name(raw)


@lru_cache(maxsize=65536)
def _reconcile_key_cached(raw: str) -> str:
    return build_political_org_reconcile_key(raw)


def _load_abr_municipality_sets(common_db_path: Optional[str] = None) -> Tuple[Set[str], Set[str]]:
    """Load real municipality full names and short stems from ABR common.sqlite if present."""
    path = Path(common_db_path or _DEFAULT_ABR_COMMON_SQLITE)
    muni_full: Set[str] = set()
    muni_stems: Set[str] = {"丹波", "丹後", "那珂湊", "県央", "県南", "県北", "県西", "県東"}
    if not path.exists():
        return muni_full, muni_stems
    conn_m = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30.0)
    try:
        for county, city, ward in conn_m.execute("SELECT county, city, ward FROM city").fetchall():
            for raw in (city, ward):
                if raw:
                    norm_r = str(raw).strip()
                    muni_full.add(norm_r)
                    st = re.sub(r"[市区町村]$", "", norm_r)
                    if len(st) >= 2:
                        muni_stems.add(st)
            if county:
                muni_full.add(str(county).strip())
    finally:
        conn_m.close()
    return muni_full, muni_stems


def _bounded_edit_distance(a: str, b: str, max_dist: int = 2) -> int:
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return abs(la - lb)
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _parse_jp_ordinal(raw: str) -> int:
    if raw.isdigit():
        return int(raw)
    total = 0
    cur = 0
    for ch in raw:
        if ch in _KANJI_NUM_DIGITS:
            cur = _KANJI_NUM_DIGITS[ch]
        elif ch == "十":
            total += (cur if cur else 1) * 10
            cur = 0
        elif ch == "百":
            total += (cur if cur else 1) * 100
            cur = 0
    return total + cur


def _extract_ordinal_numbers(text: str) -> List[int]:
    return [_parse_jp_ordinal(m.group(1)) for m in re.finditer(r"第([0-9一二三四五六七八九十百]+)", text)]


def _extract_pref47_name(text: str) -> str:
    for pname in _PREF_NAME_TO_CODE:
        if pname in text:
            return pname
    return ""


def _strip_party_and_suffix(nk: str, pp: str) -> str:
    body = nk[len(pp):]
    for sfx in _ORG_RECONCILE_SUFFIXES:
        if body.endswith(sfx):
            return body[:-len(sfx)]
    return body


def _extract_sub_places(stem: str, pref_nm: str) -> Set[str]:
    s = stem
    if pref_nm and pref_nm in s:
        s = s.replace(pref_nm, "", 1)
    s = re.sub(r"第[0-9一二三四五六七八九十百]+(?:選挙区)?$", "", s)
    places: Set[str] = set()
    for m in re.finditer(r"([\u4e00-\u9fffァ-ヶー]{1,5}?)(市|区|町|村|郡)", s):
        places.add(m.group(1) + m.group(2))
    if s and len(s) >= 2:
        places.add(s)
    return places


_NON_POL_CORP_BLOCK_RE = re.compile(
    r"(?:株式会社|有限会社|合同会社|合資会社|合名会社|公益社団法人|公益財団法人|"
    r"一般社団法人|一般財団法人|学校法人|医療法人|社会福祉法人|宗教法人|"
    r"特定非営利活動法人|NPO法人|協同組合|銀行|信用金庫|信用組合|日本郵便|郵便局)"
)
_TRADE_ASSOC_NON_POL_RE = re.compile(
    r"(?:建設業協会|建築業協会|技術協会|商工会議所|商工会|青年会議所|トラック協会|運送事業経営者連盟)"
)
_AGG_NOISE_BLOCK_RE = re.compile(
    r"(?:その他の寄|その附|そ他の|その害|合計|小計|不明|このページ)"
)
_CLEAR_POL_ORG_SUFFIX_RE = re.compile(
    r"(?:県本部|都本部|府本部|道本部|党本部|総支部|支部連合会|支部|"
    r"県委員会|都委員会|府委員会|道委員会|地区委員会|"
    r"政治連盟|医師連盟|歯科医師連盟|薬剤師連盟|看護連盟|"
    r"後援会|政策研究会|政経懇話会|政治活動委員会|選挙区)$"
)


def _is_clear_political_org_name(name: str) -> bool:
    """法人・公益法人・業界団体・集計ノイズを除き、明確に政治団体名称である場合のみ True を返す。"""
    s = unicodedata.normalize("NFKC", name or "").strip()
    comp = re.sub(r"[\s\u3000]+", "", s)
    if len(comp) < 4:
        return False
    if is_explicit_non_political_corp_name(s):
        return False
    if _NON_POL_CORP_BLOCK_RE.search(comp) or _AGG_NOISE_BLOCK_RE.search(comp):
        return False
    if _TRADE_ASSOC_NON_POL_RE.search(comp) and "政治" not in comp:
        return False
    if any(kw in comp for _, kws in PARTY_MATCH_RULES for kw in kws):
        return True
    if _CLEAR_POL_ORG_SUFFIX_RE.search(comp) or POLITICAL_RECIPIENT_RE.search(comp):
        return True
    return False


def reconcile_political_org_clusters(
    conn: sqlite3.Connection,
    org_map: Optional[Dict[str, Tuple[Any, ...]]] = None,
    pending_org_merges: Optional[Dict[str, Tuple[str, str]]] = None,
    muni_full: Optional[Set[str]] = None,
    muni_stems: Optional[Set[str]] = None,
    abr_common_db_path: Optional[str] = None,
) -> Dict[str, int]:
    """
    提出政治団体 (`core_organizations`) を基準として、重複登録・未提出相手先 `political_org` の
    OCR 誤読・空白・`pref_code='00'` 差異・高信頼1〜2文字編集距離を安全ガード付きで `entity_clusters` 統合する。
    """
    init_cluster_schema(conn)
    now = _utc_now()
    non_pol_corp_unmerged = 0
    stale_corp_rows = conn.execute(
        """
        SELECT ec.entity_id, e.canonical_name
        FROM entity_clusters ec
        JOIN entities e ON e.entity_id = ec.entity_id
        WHERE ec.reason IN ('corp_to_counterparty_pol_org_reconcile', 'corp_to_core_pol_org_reconcile')
          AND ec.entity_id != ec.unique_entity_id
        """
    ).fetchall()
    for s_eid_r, s_nm_r in stale_corp_rows:
        s_eid = str(s_eid_r)
        if not _is_clear_political_org_name(str(s_nm_r or "")):
            conn.execute(
                "UPDATE entity_clusters SET unique_entity_id = ?, reason = 'non_pol_corp_guard', updated_at = ? WHERE entity_id = ?",
                (s_eid, now, s_eid),
            )
            conn.execute(
                "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = ?",
                (s_eid,),
            )
            non_pol_corp_unmerged += 1
    if org_map is None:
        org_map = {}
        for r in conn.execute("SELECT entity_id, org_name, pref_code FROM core_organizations").fetchall():
            org_map[str(r[0])] = (str(r[0]), str(r[1] or ""), str(r[2] or "00"))

    if muni_full is None or muni_stems is None:
        loaded_full, loaded_stems = _load_abr_municipality_sets(abr_common_db_path)
        if muni_full is None:
            muni_full = loaded_full
        if muni_stems is None:
            muni_stems = loaded_stems

    # Normalize existing submitted org map tuples: eid -> (org_name, pref_code)
    canonical_orgs: Dict[str, Tuple[str, str]] = {
        str(eid): (str(tup[1]), str(tup[8] if len(tup) > 8 else (tup[6] if len(tup) > 6 else tup[2]) or "00").zfill(2))
        for eid, tup in org_map.items()
    }
    absorbed_eids: Set[str] = set((pending_org_merges or {}).keys())

    # Build normalized indexes from canonical submitted orgs
    by_norm: Dict[str, List[Tuple[str, str, str, str]]] = defaultdict(list)
    by_party_prefix: Dict[str, List[Tuple[str, str, str, str, str, List[int], str, Set[str]]]] = defaultdict(list)
    by_branch_slot: Dict[Tuple[str, str, str, Tuple[int, ...]], List[Tuple[str, str]]] = defaultdict(list)

    _SLOT_BOILERPLATE_RE = re.compile(
        r"(?:衆議院|参議院|小選挙区|選挙区|比例区|比例|総支部連合会|支部連合会|総支部|支部|県本部|都本部|府本部|道本部|本部|県委員会|都委員会|府委員会|道委員会|委員会)"
    )

    def _extract_branch_slot(nk_val: str, pref_code_val: str) -> Optional[Tuple[str, str, str, Tuple[int, ...], str]]:
        pp_s = next((pp for pp in _PARTY_RECONCILE_PREFIXES if nk_val.startswith(pp)), None)
        if not pp_s:
            return None
        p_nm = _extract_pref47_name(nk_val)
        pc_eff = _PREF_NAME_TO_CODE.get(p_nm, "") if p_nm else (pref_code_val if pref_code_val not in ("00", "") else "")
        nums_t = tuple(_extract_ordinal_numbers(nk_val))
        has_fed = any(k in nk_val for k in ("支部連合会", "総支部連合会", "県本部", "都本部", "府本部", "道本部", "県委員会", "都委員会", "府委員会"))
        if has_fed and not nums_t and pc_eff:
            slot = "pref_fed"
        elif "参議院" in nk_val and "比例" in nk_val and nums_t:
            slot = "hc_prop"
        elif "参議院" in nk_val and "選挙区" in nk_val and "比例" not in nk_val and nums_t and pc_eff:
            slot = "hc_const"
        elif (
            (
                ("衆議院" in nk_val and "比例" not in nk_val)
                or ("選挙区" in nk_val and "参議院" not in nk_val)
                or (
                    re.search(r"第[0-9一二三四五六七八九十百]+区(?=(?:総支部|支部|$))", nk_val)
                    and "比例" not in nk_val
                    and "参議院" not in nk_val
                )
            )
            and nums_t
            and pc_eff
        ):
            slot = "hr_const"
        else:
            return None
        rem = nk_val[len(pp_s):]
        if p_nm:
            rem = rem.replace(p_nm, "", 1)
        rem = re.sub(r"第[0-9一二三四五六七八九十百]+(?:選挙区|区|総支部|支部)?", "", rem)
        rem = _SLOT_BOILERPLATE_RE.sub("", rem)
        rem = re.sub(r"[\s\u3000・･\-ーの()（）]+", "", rem)
        if rem:
            return None
        return (pp_s, pc_eff, slot, nums_t, "".join(ch for ch in ("東", "西", "南", "北") if ch in nk_val))

    hq_alias_candidates: Dict[str, Tuple[str, str, str, str]] = {}
    for ceid, (cname, cpcode) in canonical_orgs.items():
        cnk = _reconcile_key_cached(cname)
        if not cnk:
            continue
        c_pref_nm = _extract_pref47_name(cnk)
        eff_cpcode = _PREF_NAME_TO_CODE.get(c_pref_nm, cpcode) if (cpcode in ("00", "") and c_pref_nm) else cpcode
        by_norm[cnk].append((ceid, cname, eff_cpcode, c_pref_nm))
        bs = _extract_branch_slot(cnk, eff_cpcode)
        if bs is not None:
            by_branch_slot[(bs[0], bs[1], bs[2], bs[3])].append((ceid, bs[4]))
        if eff_cpcode == "00" and cname in _HQ_ORG_TO_PARTY:
            if cnk.endswith("本部"):
                alt_nk = cnk[:-2]
            elif cnk != "日本共産党中央委員会":
                alt_nk = f"{cnk}本部"
            else:
                alt_nk = ""
            if alt_nk and alt_nk not in hq_alias_candidates:
                hq_alias_candidates[alt_nk] = (ceid, cname, eff_cpcode, c_pref_nm)
        for pp in _PARTY_RECONCILE_PREFIXES:
            if cnk.startswith(pp):
                c_stem = _strip_party_and_suffix(cnk, pp)
                by_party_prefix[pp].append((ceid, cname, eff_cpcode, cnk, c_pref_nm, _extract_ordinal_numbers(cnk), c_stem, _extract_sub_places(c_stem, c_pref_nm)))
                break
    for alt_nk, tup in hq_alias_candidates.items():
        if alt_nk not in by_norm:
            by_norm[alt_nk].append(tup)

    # Transaction provenance pref_codes for counterparty D-prefix entities
    tx_prefs: Dict[str, Set[str]] = defaultdict(set)
    for sql in (
        """
        SELECT i.donor_entity_id AS eid, o.pref_code AS pc
          FROM core_income_lines i
          JOIN core_reports r ON r.report_uid = i.report_uid
          JOIN core_organizations o ON o.entity_id = r.org_entity_id
         WHERE i.donor_entity_id LIKE 'D%'
        """,
        """
        SELECT COALESCE(NULLIF(e.recipient_org_entity_id, ''), e.payee_entity_id) AS eid, o.pref_code AS pc
          FROM core_expense_lines e
          JOIN core_reports r ON r.report_uid = e.report_uid
          JOIN core_organizations o ON o.entity_id = r.org_entity_id
         WHERE COALESCE(NULLIF(e.recipient_org_entity_id, ''), e.payee_entity_id) LIKE 'D%'
        """,
    ):
        for eid_r, pc_r in conn.execute(sql).fetchall():
            if eid_r and pc_r:
                tx_prefs[str(eid_r)].add(str(pc_r).zfill(2))

    # Candidate merge decisions: absorb_eid -> (keep_eid, reason)
    merges: Dict[str, Tuple[str, str]] = {}
    dedup_count = 0
    exact_count = 0
    fuzzy_count = 0

    for src_eid, (dst_eid, rsn) in (pending_org_merges or {}).items():
        if src_eid != dst_eid:
            merges[src_eid] = (dst_eid, rsn)
            dedup_count += 1

    space_clean_updates: List[Tuple[str, str, str, str]] = []
    pol_rows = conn.execute(
        "SELECT entity_id, canonical_name, pref_code FROM entities WHERE entity_type = 'political_org' AND status = 'active'"
    ).fetchall()

    for eid_r, raw_nm_r, ep_r in pol_rows:
        eid = str(eid_r)
        if eid in canonical_orgs or eid in absorbed_eids:
            continue
        raw_name = str(raw_nm_r or "")
        epcode = str(ep_r or "00").zfill(2)
        nk = _reconcile_key_cached(raw_name)
        if not nk:
            continue

        # (b) Exact / OCR-normalized match
        cands = by_norm.get(nk)
        if cands:
            e_pref_nm = _extract_pref47_name(nk)
            if len(cands) == 1:
                ceid, _cname, eff_cpcode, c_pref_nm = cands[0]
                same_pref_nm = bool(e_pref_nm and e_pref_nm == c_pref_nm)
                is_national_hq = bool(
                    eff_cpcode == "00"
                    and (_cname in _HQ_ORG_TO_PARTY or _cname == "一般財団法人国民政治協会")
                    and (not e_pref_nm or _cname == "一般財団法人国民政治協会")
                )
                if same_pref_nm or is_national_hq or epcode in ("00", "") or eff_cpcode in ("00", "") or epcode == eff_cpcode:
                    merges[eid] = (ceid, "pol_org_exact_reconcile")
                    exact_count += 1
                    continue
            else:
                matched = [c for c in cands if epcode not in ("00", "") and c[2] == epcode]
                if len(matched) == 1:
                    merges[eid] = (matched[0][0], "pol_org_exact_pref_reconcile")
                    exact_count += 1
                    continue
                if epcode in ("00", ""):
                    eid_tx_prefs = {p for p in tx_prefs.get(eid, set()) if p not in ("00", "")}
                    if len(eid_tx_prefs) == 1:
                        only_pref = next(iter(eid_tx_prefs))
                        tx_matched = [c for c in cands if c[2] == only_pref]
                        if len(tx_matched) == 1:
                            merges[eid] = (tx_matched[0][0], "pol_org_exact_tx_pref_reconcile")
                            exact_count += 1
                            continue
            # Do not fall through to fuzzy if exact candidates existed but were genuinely multi-pref ambiguous
            continue

        # (c) Guarded high-confidence fuzzy matching
        if len(nk) >= 8 and nk.endswith(_ORG_RECONCILE_SUFFIXES):
            pp_hit = next((pp for pp in _PARTY_RECONCILE_PREFIXES if nk.startswith(pp)), None)
            if pp_hit:
                e_pref_nm = _extract_pref47_name(nk)
                e_nums = _extract_ordinal_numbers(nk)
                e_hs = ("衆" in nk, "参" in nk)
                e_stem = _strip_party_and_suffix(nk, pp_hit)
                e_places = _extract_sub_places(e_stem, e_pref_nm)
                has_garbled_pref = (not e_pref_nm) and bool(
                    re.search(r"[\u4e00-\u9fff]{2,3}[県府]", nk[len(pp_hit) : len(pp_hit) + 6])
                )
                max_d = 2 if (has_garbled_pref and len(nk) >= 12) else 1

                f_cands: List[Tuple[int, str]] = []
                for ceid, _cname, eff_cpcode, cnk, c_pref_nm, c_nums, c_stem, c_places in by_party_prefix.get(pp_hit, ()):
                    if e_nums != c_nums or e_hs != ("衆" in cnk, "参" in cnk):
                        continue
                    d = _bounded_edit_distance(nk, cnk, max_dist=max_d)
                    if d == 0 or d > max_d:
                        continue
                    if e_pref_nm and c_pref_nm and e_pref_nm != c_pref_nm:
                        continue
                    if e_pref_nm and not c_pref_nm:
                        continue
                    if not e_pref_nm:
                        if epcode not in ("00", "") and eff_cpcode not in ("00", "") and epcode != eff_cpcode:
                            continue
                        if epcode in ("00", "") and eff_cpcode not in ("00", "") and eff_cpcode not in tx_prefs.get(eid, set()):
                            continue
                    if any((ch in e_stem) != (ch in c_stem) for ch in ("東", "西", "南", "北")):
                        continue
                    if not e_pref_nm and not c_pref_nm and len(e_stem) <= 1:
                        continue
                    diff_places = e_places - c_places
                    real_conflict = False
                    for p in diff_places:
                        if p in c_stem:
                            continue
                        p_base = re.sub(r"[市区町村]$", "", p)
                        if p_base and p_base in c_stem:
                            continue
                        if p in muni_full or (not p.endswith("郡") and p in muni_stems):
                            real_conflict = True
                            break
                    if real_conflict:
                        continue
                    f_cands.append((d, ceid))

                winner: Optional[str] = None
                if len(f_cands) == 1:
                    winner = f_cands[0][1]
                elif len(f_cands) > 1:
                    f_cands.sort(key=lambda x: x[0])
                    if f_cands[0][0] < f_cands[1][0]:
                        winner = f_cands[0][1]
                if winner:
                    merges[eid] = (winner, "pol_org_fuzzy_ocr_reconcile")
                    fuzzy_count += 1
                    continue

        # (c2) Structured party-branch slot matching (strict empty-stem, pref, slot, ordinal, dir, unique)
        e_bs = _extract_branch_slot(nk, epcode)
        if e_bs is not None:
            s_cands = by_branch_slot.get((e_bs[0], e_bs[1], e_bs[2], e_bs[3]), [])
            if len(s_cands) == 1 and s_cands[0][1] == e_bs[4]:
                merges[eid] = (s_cands[0][0], "pol_org_structured_slot_reconcile")
                exact_count += 1
                continue

        # (d) Clean Japanese OCR whitespace on remaining unmerged counterparty names
        cleaned_disp = strip_japanese_ocr_spaces(raw_name)
        if cleaned_disp and cleaned_disp != raw_name:
            space_clean_updates.append((cleaned_disp, normalize_compact_text(cleaned_disp), now, eid))

    if space_clean_updates:
        conn.executemany(
            "UPDATE entities SET canonical_name = ?, entity_key = ?, updated_at = ? WHERE entity_id = ?",
            space_clean_updates,
        )

    # (d2) Counterparty-to-counterparty exact-key dedup (strict pref & length guards)
    cp_dedup_groups: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
    for eid_r, raw_nm_r, ep_r in pol_rows:
        eid = str(eid_r)
        if eid in canonical_orgs or eid in absorbed_eids or eid in merges:
            continue
        raw_name = str(raw_nm_r or "")
        epcode = str(ep_r or "00").zfill(2)
        nk = _reconcile_key_cached(raw_name)
        if not nk:
            continue
        cp_dedup_groups[nk].append((eid, raw_name, epcode))

    cp_dedup_count = 0
    for nk, grp in cp_dedup_groups.items():
        if len(grp) < 2:
            continue
        e_pref_nm = _extract_pref47_name(nk)
        explicit_prefs = {pc for _, _, pc in grp if pc not in ("00", "")}
        if e_pref_nm:
            expected_pc = _PREF_NAME_TO_CODE.get(e_pref_nm, "")
            if not expected_pc or any(pc != expected_pc for pc in explicit_prefs):
                continue
        else:
            if len(explicit_prefs) > 1 or len(nk) < 6:
                continue
            expected_pc = ""

        def _keeper_sort_key(item: Tuple[str, str, str]) -> Tuple[int, int, str]:
            eid_i, _nm_i, pc_i = item
            pref_rank = 0 if (expected_pc and pc_i == expected_pc) else (1 if pc_i not in ("00", "") else 2)
            return (pref_rank, 0, eid_i)

        grp_sorted = sorted(grp, key=_keeper_sort_key)
        keeper_eid = grp_sorted[0][0]
        for other_eid, _onm, _opc in grp_sorted[1:]:
            if other_eid != keeper_eid:
                merges[other_eid] = (keeper_eid, "counterparty_pol_org_exact_dedup")
                cp_dedup_count += 1

    # Load existing redirects so _resolve_root always follows chains to the terminal 1-hop root
    existing_redirs: Dict[str, str] = {
        str(r[0]): str(r[1])
        for r in conn.execute(
            "SELECT old_unique_entity_id, new_unique_entity_id FROM unique_entity_redirects"
        ).fetchall()
        if r[0] and r[1] and str(r[0]) != str(r[1])
    }

    # Resolve transitive merge chains so all clusters remain 1-hop
    def _resolve_root(eid: str) -> str:
        cur = eid
        seen: Set[str] = set()
        while cur not in seen:
            seen.add(cur)
            if cur in merges:
                nxt = merges[cur][0]
            elif cur in existing_redirs:
                nxt = existing_redirs[cur]
            else:
                break
            if nxt == cur or nxt in seen:
                break
            cur = nxt
        return cur

    # (e) Merge corporation-typed party HQ duplicates (e.g. 国民民主党 corp <-> 国民民主党本部 HQ)
    hq_exact_norm: Dict[str, str] = {}
    for ceid, (cname, cpcode) in canonical_orgs.items():
        if cpcode == "00" and cname in _HQ_ORG_TO_PARTY:
            cnk = build_political_org_reconcile_key(cname)
            if cnk:
                hq_exact_norm[cnk] = ceid
                if cnk.endswith("本部"):
                    hq_exact_norm.setdefault(cnk[:-2], ceid)
                elif cnk != "日本共産党中央委員会":
                    hq_exact_norm.setdefault(f"{cnk}本部", ceid)
    if hq_exact_norm:
        corp_hq_rows = conn.execute(
            "SELECT entity_id, canonical_name FROM entities WHERE entity_type = 'corporation' AND status = 'active'"
        ).fetchall()
        for c_eid_r, c_nm_r in corp_hq_rows:
            c_eid = str(c_eid_r)
            if c_eid in merges or c_eid in absorbed_eids or c_eid in canonical_orgs:
                continue
            cnk = build_political_org_reconcile_key(str(c_nm_r or ""))
            target_hq = hq_exact_norm.get(cnk)
            if target_hq and target_hq != c_eid:
                merges[c_eid] = (target_hq, "party_hq_corp_dedup")
                exact_count += 1

    # (f) Merge corporation / unidentified_corp duplicates matching core_organizations
    corp_to_core_count = 0
    core_org_by_norm: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    for ceid, (cname, cpcode) in canonical_orgs.items():
        cnk = build_political_org_reconcile_key(cname)
        if cnk and len(cnk) >= 3:
            core_org_by_norm[cnk].append((ceid, cpcode))
    if core_org_by_norm:
        corp_rows_f = conn.execute(
            "SELECT entity_id, canonical_name, pref_code FROM entities "
            "WHERE entity_type IN ('corporation', 'unidentified_corp') AND status = 'active'"
        ).fetchall()
        for c_eid_r, c_nm_r, c_pref_r in corp_rows_f:
            c_eid = str(c_eid_r)
            if c_eid in merges or c_eid in absorbed_eids or c_eid in canonical_orgs:
                continue
            cnk = build_political_org_reconcile_key(str(c_nm_r or ""))
            cands = core_org_by_norm.get(cnk)
            if not cands:
                continue
            c_pref = str(c_pref_r or "").strip().zfill(2) if str(c_pref_r or "").strip() else ""
            compat = [
                (ceid, cpcode)
                for ceid, cpcode in cands
                if c_pref in ("00", "") or cpcode in ("00", "") or c_pref == cpcode
            ]
            target_eid: Optional[str] = None
            if len(compat) == 1:
                target_eid = compat[0][0]
            elif len(compat) > 1 and c_pref not in ("00", ""):
                exact_pref = [ceid for ceid, cpcode in compat if cpcode == c_pref]
                if len(exact_pref) == 1:
                    target_eid = exact_pref[0]
            if target_eid and target_eid != c_eid:
                merges[c_eid] = (target_eid, "corp_to_core_pol_org_reconcile")
                exact_count += 1
                corp_to_core_count += 1

    # (g) Merge corporation / unidentified_corp duplicates matching clear counterparty-only political_org
    corp_to_cp_count = 0
    cp_pol_by_norm: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    cp_pol_rows = conn.execute(
        "SELECT entity_id, canonical_name, pref_code FROM entities "
        "WHERE entity_type = 'political_org' AND status = 'active'"
    ).fetchall()
    for p_eid_r, p_nm_r, p_pref_r in cp_pol_rows:
        p_eid = str(p_eid_r)
        if p_eid in merges or p_eid in absorbed_eids or p_eid in canonical_orgs:
            continue
        p_nm = str(p_nm_r or "")
        if not _is_clear_political_org_name(p_nm):
            continue
        pnk = build_political_org_reconcile_key(p_nm)
        if pnk and len(pnk) >= 4:
            p_pref = str(p_pref_r or "").strip().zfill(2) if str(p_pref_r or "").strip() else ""
            cp_pol_by_norm[pnk].append((p_eid, p_pref))
    if cp_pol_by_norm:
        corp_rows_g = conn.execute(
            "SELECT entity_id, canonical_name, pref_code FROM entities "
            "WHERE entity_type IN ('corporation', 'unidentified_corp') AND status = 'active'"
        ).fetchall()
        for c_eid_r, c_nm_r, c_pref_r in corp_rows_g:
            c_eid = str(c_eid_r)
            if c_eid in merges or c_eid in absorbed_eids or c_eid in canonical_orgs:
                continue
            c_nm = str(c_nm_r or "")
            if not _is_clear_political_org_name(c_nm):
                continue
            cnk = build_political_org_reconcile_key(c_nm)
            cands = cp_pol_by_norm.get(cnk)
            if not cands:
                continue
            c_pref = str(c_pref_r or "").strip().zfill(2) if str(c_pref_r or "").strip() else ""
            compat = [
                (peid, ppref)
                for peid, ppref in cands
                if c_pref in ("00", "") or ppref in ("00", "") or c_pref == ppref
            ]
            target_eid = None
            if len(compat) == 1:
                target_eid = compat[0][0]
            elif len(compat) > 1 and c_pref not in ("00", ""):
                exact_pref = [peid for peid, ppref in compat if ppref == c_pref]
                if len(exact_pref) == 1:
                    target_eid = exact_pref[0]
            if target_eid and target_eid != c_eid:
                merges[c_eid] = (target_eid, "corp_to_counterparty_pol_org_reconcile")
                exact_count += 1
                corp_to_cp_count += 1

    if merges:
        resolved_merges = {src: (_resolve_root(dst), rsn) for src, (dst, rsn) in merges.items() if src != _resolve_root(dst)}
        # Ensure all root entity_ids have an initial cluster row
        root_rows = [(dst, dst, now) for dst, _ in resolved_merges.values()]
        conn.executemany(
            "INSERT OR IGNORE INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, 'initial', ?)",
            root_rows,
        )
        cluster_updates = [(dst, rsn, now, src) for src, (dst, rsn) in resolved_merges.items()]
        conn.executemany(
            "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE entity_id = ?",
            cluster_updates,
        )
        # Also collapse any existing transitive pointers whose unique_entity_id was absorbed
        conn.executemany(
            "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE unique_entity_id = ? AND entity_id != ?",
            [(dst, rsn, now, src, dst) for src, (dst, rsn) in resolved_merges.items()],
        )
        redir_rows = [(src, dst, rsn, now) for src, (dst, rsn) in resolved_merges.items()]
        conn.executemany(
            "INSERT OR REPLACE INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
            redir_rows,
        )

    # Enforce strict 1-hop invariants across both tables (remove self-loops and flatten residual chains)
    for _ in range(4):
        c_del = conn.execute(
            "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = new_unique_entity_id"
        ).rowcount
        c_r = conn.execute(
            """
            UPDATE unique_entity_redirects
               SET new_unique_entity_id = (
                   SELECT r2.new_unique_entity_id
                     FROM unique_entity_redirects r2
                    WHERE r2.old_unique_entity_id = unique_entity_redirects.new_unique_entity_id
               ),
                   merged_at = ?
             WHERE EXISTS (
                   SELECT 1
                     FROM unique_entity_redirects r2
                    WHERE r2.old_unique_entity_id = unique_entity_redirects.new_unique_entity_id
                      AND r2.new_unique_entity_id != unique_entity_redirects.old_unique_entity_id
             )
            """,
            (now,),
        ).rowcount
        c_ec = conn.execute(
            """
            UPDATE entity_clusters
               SET unique_entity_id = (
                   SELECT r.new_unique_entity_id
                     FROM unique_entity_redirects r
                    WHERE r.old_unique_entity_id = entity_clusters.unique_entity_id
               ),
                   updated_at = ?
             WHERE EXISTS (
                   SELECT 1
                     FROM unique_entity_redirects r
                    WHERE r.old_unique_entity_id = entity_clusters.unique_entity_id
             )
            """,
            (now,),
        ).rowcount
        if (c_del or 0) == 0 and (c_r or 0) == 0 and (c_ec or 0) == 0:
            break

    # Cross-jurisdiction homonym guard & distinct-filed-org invariant:
    # 1) Never merge MIC ('00') and prefectural ('01'..'47') core_organizations (except party HQ / 国民政治協会).
    # 2) Never merge two distinct org_entity_ids that each hold an independent report in the same fiscal_year.
    def _is_exempt_national_org(org_nm: str) -> bool:
        return org_nm in _HQ_ORG_TO_PARTY or org_nm == "一般財団法人国民政治協会"

    org_by_uid: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
    for r in conn.execute(
        """
        SELECT o.entity_id, o.org_name, COALESCE(NULLIF(o.pref_code, ''), '00'), ec.unique_entity_id
          FROM core_organizations o
          JOIN entity_clusters ec ON ec.entity_id = o.entity_id
        """
    ).fetchall():
        org_by_uid[str(r[3])].append((str(r[0]), str(r[1] or ""), str(r[2] or "00").zfill(2)))

    fys_by_org_eid: Dict[str, Set[str]] = defaultdict(set)
    for r_eid, r_fy in conn.execute(
        "SELECT DISTINCT org_entity_id, fiscal_year FROM core_reports"
    ).fetchall():
        if r_eid and r_fy:
            fys_by_org_eid[str(r_eid)].add(str(r_fy))

    split_count = 0
    distinct_filed_split_count = 0
    for ueid, members in org_by_uid.items():
        if len(members) < 2:
            continue
        root_row = next((m for m in members if m[0] == ueid), members[0])
        root_name = root_row[1]
        root_pref = root_row[2]
        if _is_exempt_national_org(root_name):
            continue

        # Invariant 2: split distinct org_entity_ids that each hold a report in the same fiscal_year
        seen_fys_in_cluster: Set[str] = set(fys_by_org_eid.get(root_row[0], ()))
        for meid, mname, mpref in members:
            if meid == root_row[0]:
                continue
            if _is_exempt_national_org(mname):
                continue
            m_fys = fys_by_org_eid.get(meid, set())
            if m_fys and (m_fys & seen_fys_in_cluster):
                conn.execute(
                    "UPDATE entity_clusters SET unique_entity_id = ?, reason = 'distinct_filed_org_guard', updated_at = ? WHERE entity_id = ?",
                    (meid, now, meid),
                )
                conn.execute(
                    "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = ?",
                    (meid,),
                )
                distinct_filed_split_count += 1
                split_count += 1
                continue
            # Invariant 1: split any jurisdiction mismatch (including '00' vs '01'..'47')
            if mpref != root_pref and mpref != "" and root_pref != "":
                conn.execute(
                    "UPDATE entity_clusters SET unique_entity_id = ?, reason = 'cross_pref_homonym_guard', updated_at = ? WHERE entity_id = ?",
                    (meid, now, meid),
                )
                conn.execute(
                    "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = ?",
                    (meid,),
                )
                split_count += 1
                continue
            seen_fys_in_cluster.update(m_fys)

    return {
        "org_dedup_merged": dedup_count,
        "exact_merged": exact_count,
        "fuzzy_merged": fuzzy_count,
        "counterparty_pol_org_dedup_merged": cp_dedup_count,
        "corp_to_core_pol_org_merged": corp_to_core_count,
        "corp_to_counterparty_pol_org_merged": corp_to_cp_count,
        "non_pol_corp_unmerged": non_pol_corp_unmerged,
        "total_merged": dedup_count + exact_count + fuzzy_count + cp_dedup_count,
        "cross_pref_homonym_split": split_count,
        "distinct_filed_org_split": distinct_filed_split_count,
        "spaces_cleaned": len(space_clean_updates),
    }


def _flatten_clusters_and_redirects(conn: sqlite3.Connection, now: str) -> None:
    """Enforce strict 1-hop invariants across unique_entity_redirects and entity_clusters."""
    for _ in range(4):
        c_del = conn.execute(
            "DELETE FROM unique_entity_redirects WHERE old_unique_entity_id = new_unique_entity_id"
        ).rowcount
        c_r = conn.execute(
            """
            UPDATE unique_entity_redirects
               SET new_unique_entity_id = (
                   SELECT r2.new_unique_entity_id
                     FROM unique_entity_redirects r2
                    WHERE r2.old_unique_entity_id = unique_entity_redirects.new_unique_entity_id
               ),
                   merged_at = ?
             WHERE EXISTS (
                   SELECT 1
                     FROM unique_entity_redirects r2
                    WHERE r2.old_unique_entity_id = unique_entity_redirects.new_unique_entity_id
                      AND r2.new_unique_entity_id != unique_entity_redirects.old_unique_entity_id
             )
            """,
            (now,),
        ).rowcount
        c_ec = conn.execute(
            """
            UPDATE entity_clusters
               SET unique_entity_id = (
                   SELECT r.new_unique_entity_id
                     FROM unique_entity_redirects r
                    WHERE r.old_unique_entity_id = entity_clusters.unique_entity_id
               ),
                   updated_at = ?
             WHERE EXISTS (
                   SELECT 1
                     FROM unique_entity_redirects r
                    WHERE r.old_unique_entity_id = entity_clusters.unique_entity_id
             )
            """,
            (now,),
        ).rowcount
        if (c_del or 0) == 0 and (c_r or 0) == 0 and (c_ec or 0) == 0:
            break


_DIET_OCCUPATION_KEYWORDS: Tuple[str, ...] = (
    "国会議員", "衆議院議員", "参議院議員", "衆議院", "参議院", "議員", "政治家", "大臣",
)


def reconcile_individual_politician_clusters(conn: sqlite3.Connection) -> Dict[str, int]:
    """Safely merge individual entities into unique Diet-member M-entities when occupation or prefecture matches."""
    init_cluster_schema(conn)
    now = _utc_now()
    pol_rows = conn.execute(
        "SELECT entity_id, name, pref_code FROM core_politicians WHERE entity_id IS NOT NULL AND entity_id != ''"
    ).fetchall()
    name_counts: Dict[str, int] = defaultdict(int)
    for _eid, pname, _pcode in pol_rows:
        nk = re.sub(r"[\s\u3000]+", "", str(pname or ""))
        if nk:
            name_counts[nk] += 1

    unique_pols: Dict[str, Tuple[str, str]] = {}
    for eid, pname, pcode in pol_rows:
        nk = re.sub(r"[\s\u3000]+", "", str(pname or ""))
        if nk and name_counts[nk] == 1:
            unique_pols[nk] = (str(eid), str(pcode or "00").zfill(2))

    if not unique_pols:
        return {"matched_by_occupation": 0, "matched_by_prefecture": 0, "total_merged": 0}

    cluster_map = {
        str(r[0]): str(r[1])
        for r in conn.execute("SELECT entity_id, unique_entity_id FROM entity_clusters").fetchall()
    }
    indiv_rows = conn.execute(
        "SELECT entity_id, canonical_name, pref_code, occupation FROM entities WHERE entity_type = 'individual' AND status = 'active'"
    ).fetchall()

    matched_occ = 0
    matched_pref = 0
    merge_rows: List[Tuple[str, str, str]] = []
    for eid_r, cname_r, pc_r, occ_r in indiv_rows:
        eid = str(eid_r)
        if cluster_map.get(eid, eid) != eid:
            continue
        nk = re.sub(r"[\s\u3000]+", "", str(cname_r or ""))
        pol_hit = unique_pols.get(nk)
        if not pol_hit:
            continue
        pol_eid, pol_pc = pol_hit
        pol_root = cluster_map.get(pol_eid, pol_eid)
        if eid == pol_root:
            continue
        occ_s = str(occ_r or "")
        ipc = str(pc_r or "00").zfill(2)
        is_occ = any(kw in occ_s for kw in _DIET_OCCUPATION_KEYWORDS)
        is_pref = (len(nk) >= 3 and ipc != "00" and pol_pc != "00" and ipc == pol_pc)
        if is_occ:
            merge_rows.append((pol_root, eid, "individual_politician_occ_reconcile"))
            matched_occ += 1
        elif is_pref:
            merge_rows.append((pol_root, eid, "individual_politician_pref_reconcile"))
            matched_pref += 1

    if merge_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, 'initial', ?)",
            [(dst, dst, now) for dst, _, _ in merge_rows],
        )
        conn.executemany(
            "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE entity_id = ?",
            [(dst, rsn, now, src) for dst, src, rsn in merge_rows],
        )
        conn.executemany(
            "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE unique_entity_id = ? AND entity_id != ?",
            [(dst, rsn, now, src, dst) for dst, src, rsn in merge_rows],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
            [(src, dst, rsn, now) for dst, src, rsn in merge_rows],
        )
        _flatten_clusters_and_redirects(conn, now)

    return {
        "matched_by_occupation": matched_occ,
        "matched_by_prefecture": matched_pref,
        "total_merged": len(merge_rows),
    }


def add_counterparty_party_links(
    conn: sqlite3.Connection,
    party_eid_by_name: Dict[str, str],
) -> int:
    """Populate core_org_party_links for active counterparty orgs matching PARTY_MATCH_RULES."""
    existing_orgs = {
        str(r[0]) for r in conn.execute("SELECT org_entity_id FROM core_org_party_links").fetchall()
    }
    rows = conn.execute(
        """
        SELECT e.entity_id, e.canonical_name
          FROM entities e
          JOIN entity_clusters ec ON ec.entity_id = e.entity_id
         WHERE e.status = 'active'
           AND ec.unique_entity_id = e.entity_id
           AND e.entity_type IN ('political_org', 'unidentified_corp', 'corporation')
        """
    ).fetchall()
    inserts: List[Tuple[str, str, int, str, float, str, int]] = []
    for eid_r, cname_r in rows:
        eid = str(eid_r)
        if eid in existing_orgs:
            continue
        pname, kw = pfdb.infer_party_from_text(str(cname_r or ""))
        if not pname or pname not in party_eid_by_name:
            continue
        inserts.append((eid, party_eid_by_name[pname], 0, "counterparty_name_rule", 0.90, kw, 0))
    if inserts:
        conn.executemany(
            """
            INSERT OR IGNORE INTO core_org_party_links(
                org_entity_id, party_entity_id, is_headquarters, link_source, confidence, matched_rule, is_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            inserts,
        )
    return len(inserts)


# Official national headquarters org names (pref_code='00') per party short name
_HQ_ORG_TO_PARTY: Dict[str, str] = {
    "自由民主党本部": "自民",
    "立憲民主党": "立憲",
    "公明党": "公明",
    "日本共産党中央委員会": "共産",
    "日本共産党": "共産",
    "日本維新の会": "維新",
    "国民民主党": "国民",
    "参政党": "参政",
    "れいわ新選組": "いのち",
    "いのちの党": "いのち",
    "社会民主党": "社民",
    "社会民主党全国連合": "社民",
    "日本保守党": "保守",
    "チームみらい": "みらい",
    "中道改革連合": "中道",
    "民主改革の会": "民主改革の会",
}

_CORP_NAME_HINT_RE = re.compile(
    r"(?:株式会社|有限会社|合同会社|合資会社|合名会社|一般社団法人|公益社団法人|一般財団法人|公益財団法人|"
    r"医療法人|社会福祉法人|学校法人|宗教法人|NPO法人|特定非営利活動法人|協同組合|農業協同組合|労働組合|"
    r"監査法人|税理士法人|弁護士法人|法律事務所|会計事務所|司法書士事務所|行政書士事務所|"
    r"選挙事務所|後援会|支部|委員会|協議会|連合会|協会|連盟|財団|社団|学会|銀行|信用金庫|"
    r"新聞社|出版社|放送局|テレビ|ホテル|百貨店|商店|商会|堂|社|組|会|"
    r"法務局|法務省|財務省|国税局|税務署|区役所|市役所|町役場|村役場|県庁|都庁|府庁|道庁|"
    r"保健所|警察署|消防署|図書館|美術館|博物館|体育館|公民館|文化会館|市民会館|県民会館|"
    r"区民センター|市民センター|居酒屋|飯店|レストラン|カフェ|結婚式場|駐車場|パーキング|"
    r"印刷所|製作所|工務店|薬店|書店|文具店|花店|鮮魚店|精肉店|酒販|本店|支店|"
    r"(?:銀座|赤坂|新宿|渋谷|東京|大阪|梅田|難波|肥後橋|天神橋|博多|仙台|名古屋|京都|神戸|横浜|札幌|小倉|国会内|駅前)店)$"
    r"|(?:（株）|\(株\)|（有）|\(有\)|（同）|\(同\)|（一社）|（公社）|（一財）|（公財）)"
    r"|^(?:[一公]?[社財][)）]|\([一公]?[社財]\)|（[一公]?[社財]）|\(?独法\)?|（独法）|NPO|株[\s\u3000)）]|株(?=[ァ-ヶーA-Za-z])|有[\s\u3000)）]|有(?=[ァ-ヶーA-Za-z]))"
    r"|(?:建設業協会|トラック協会|タクシー協会|宅地建物取引業協会|宅建協会|賃貸管理ビジネス協会|司厨士協会|税理士会|商工会|商工会議所|青年会議所)"
    r"|(?i:\bOffice\b)"
)
_GENERIC_UNKNOWN_NAMES = frozenset({"", "-", "―", "ー", "不明", "なし", "無し", "未記載", "計", "計 の 計", "合計", "小計"})
from .cleansing.name import (
    DITTO_ONLY_TOKENS as _DITTO_ONLY_TOKENS,
    _SUBTOTAL_OR_SHEET_NOISE_RE,
    is_ditto_token as _is_ditto_token,
    is_explicit_non_political_corp_name as _is_explicit_non_political_corp_name,
    is_local_assembly_group_name as _is_local_assembly_group_name,
    is_merged_multirow_corrupt_name as _is_merged_multirow_corrupt_name,
    is_non_entity_reference_name as _is_non_entity_reference_name,
    is_subtotal_leak_name as _is_subtotal_leak_name,
    repair_political_org_ocr_misreads as _repair_political_org_ocr_misreads,
    strip_attached_ditto_noise as _strip_attached_ditto_noise,
    strip_trailing_checkmark_no as _strip_trailing_checkmark_no,
)


def _norm_ditto_addr_key(addr: str) -> str:
    return re.sub(r"[\s\u3000\-－ー]+", "", unicodedata.normalize("NFKC", addr or ""))


class _AbrCacheOnlyResolver:
    """Offline AddressResolverProtocol backed strictly by abr_geocode_cache.db (no rule-based guessing)."""

    def __init__(self, cache_db_path: Optional[str] = DEFAULT_ABR_CACHE_DB) -> None:
        self._conn: Optional[sqlite3.Connection] = None
        self._mem: Dict[str, ParsedAddressParts] = {}
        if cache_db_path and os.path.exists(cache_db_path):
            self._conn = sqlite3.connect(f"file:{cache_db_path}?mode=ro", uri=True, timeout=30.0)
            self._conn.execute("PRAGMA cache_size = -65536")

    def resolve(self, compact_addr: str) -> ParsedAddressParts:
        s = (compact_addr or "").strip()
        if not s:
            return ParsedAddressParts("", "", "", "")
        if s in self._mem:
            return self._mem[s]
        parts = ParsedAddressParts("", "", "", s)
        if self._conn is not None:
            row = self._conn.execute("SELECT result_json FROM abr_cache_v2 WHERE input_key = ?", (s,)).fetchone()
            if row and row[0]:
                abr_res = parse_abr_json_payload(row[0])
                if abr_res is not None and _has_admin_anchor_in_input(s, abr_res):
                    parts = abr_res.to_parsed_parts()
        self._mem[s] = parts
        return parts

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


class _EntityIndex:
    """In-memory lookup cache over active `entities` to avoid N+1 SQLite queries during Core ETL."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.pol_orgs: Dict[Tuple[str, str], str] = {}
        self.corps: Dict[Tuple[str, str], str] = {}
        self.indiv_priv: Dict[Tuple[str, str], str] = {}
        self.indiv_pub: Dict[Tuple[str, str, str], str] = {}
        self.known_eids: Set[str] = set()
        self.ent_meta: Dict[str, Tuple[str, str]] = {}
        self.stale_collisions_rejected: int = 0

        has_priv = pfdb.has_column(conn, "entities", "private_address_key")
        priv_sel = "COALESCE(private_address_key, '')" if has_priv else "''"
        rows = conn.execute(
            f"""
            SELECT entity_id, entity_type, canonical_name, entity_key, prefecture, pref_code, occupation, {priv_sel} AS pkey
              FROM entities
             WHERE status = 'active'
            """
        ).fetchall()
        for eid, etype, cname, ekey, pref, pcode, occ, pkey in rows:
            s_eid = str(eid)
            self.known_eids.add(s_eid)
            self.ent_meta[s_eid] = (str(etype or ""), str(cname or ""))
            if etype == "political_org":
                self.pol_orgs.setdefault((str(ekey or ""), str(pcode or "00")), s_eid)
            elif etype in ("corporation", "unidentified_corp"):
                self.corps.setdefault((str(ekey or ""), str(pref or "")), s_eid)
            elif etype == "individual":
                if pkey:
                    self.indiv_priv.setdefault((str(ekey or ""), str(pkey)), s_eid)
                self.indiv_pub.setdefault((str(ekey or ""), str(pref or ""), str(occ or "")), s_eid)

    def is_compatible_existing_entity(self, cand_eid: str, entity_type_hint: str, name: str) -> bool:
        """Guard against stale batch.db sequential entity_id collisions pointing to unrelated entities."""
        if not cand_eid or cand_eid not in self.known_eids:
            return False
        cand_etype, cand_cname = self.ent_meta.get(cand_eid, ("", ""))
        if entity_type_hint == "individual" and cand_etype not in ("individual", "politician"):
            return False
        if entity_type_hint == "political_org" and cand_etype == "individual":
            return False
        if entity_type_hint in ("corporation", "unidentified_corp") and cand_etype in ("individual", "politician"):
            return False
        k_line = _reconcile_key_cached(name)
        k_ent = _reconcile_key_cached(cand_cname)
        if k_line and k_ent and k_line != k_ent:
            # Structural conflict guards: never reuse stale entity_id across prefectures, ordinals, houses, or parties
            p_line = _extract_pref47_name(k_line)
            p_ent = _extract_pref47_name(k_ent)
            if p_line and p_ent and p_line != p_ent:
                return False
            o_line = _extract_ordinal_numbers(k_line)
            o_ent = _extract_ordinal_numbers(k_ent)
            if o_line and o_ent and o_line != o_ent:
                return False
            if o_line and not o_ent and k_ent.endswith(_TRANSFER_NON_ORDINAL_SUFFIXES):
                return False
            if o_ent and not o_line and k_line.endswith(_TRANSFER_NON_ORDINAL_SUFFIXES):
                return False
            if ("衆" in k_line and "参" in k_ent) or ("参" in k_line and "衆" in k_ent):
                return False
            pt_line, _ = pfdb.infer_party_from_text(k_line)
            pt_ent, _ = pfdb.infer_party_from_text(k_ent)
            if pt_line and pt_ent and pt_line != pt_ent:
                return False
        if k_line and k_ent and k_line != k_ent and k_line not in k_ent and k_ent not in k_line:
            common = sum(1 for ch in set(k_line) if ch in k_ent)
            if common <= 1:
                return False
            if len(k_line) >= 4 and len(k_ent) >= 4:
                if difflib.SequenceMatcher(None, k_line, k_ent).ratio() < 0.55:
                    return False
        return True

    def ensure_counterparty(
        self,
        *,
        raw_eid: str,
        alias_map: Dict[str, str],
        entity_type_hint: str,
        name: str,
        prefecture: str,
        address: str,
        occupation: str,
        pref_code: str = "00",
    ) -> str:
        """Return a valid 13-char entity_id, allocating one into entities/entity_clusters if absent."""
        cand = resolve_entity_id_cached(raw_eid, alias_map) if raw_eid else ""
        if cand and is_valid_entity_id(cand) and cand in self.known_eids:
            if self.is_compatible_existing_entity(cand, entity_type_hint, name):
                return cand
            self.stale_collisions_rejected += 1

        cl = _clean_name_cached(name)
        canon = (cl.cleaned_text or name or "").strip()
        ekey = (cl.entity_key or re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", canon))).strip()
        if not ekey:
            ekey = canon

        addr_key = ""
        if address and entity_type_hint == "individual":
            cl_a = _clean_name_cached(address)
            addr_key = cl_a.entity_key or re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", address))

        if entity_type_hint == "political_org":
            hit = self.pol_orgs.get((ekey, pref_code or "00")) or self.pol_orgs.get((ekey, "00"))
            if hit:
                return hit
            eid = register_or_get_entity(
                self.conn,
                entity_type="political_org",
                canonical_name=canon,
                entity_key=ekey,
                prefecture=prefecture,
                pref_code=pref_code or "00",
                resolver=None,
                is_private=True,
            )
            self.known_eids.add(eid)
            self.ent_meta.setdefault(eid, ("political_org", canon))
            self.pol_orgs.setdefault((ekey, pref_code or "00"), eid)
            return eid

        if entity_type_hint in ("corporation", "unidentified_corp"):
            hit = self.corps.get((ekey, prefecture or ""))
            if hit:
                return hit
            eid = register_or_get_entity(
                self.conn,
                entity_type="corporation",
                canonical_name=canon,
                entity_key=ekey,
                prefecture=prefecture or "",
                pref_code=pref_code or "00",
                resolver=None,
                is_private=True,
            )
            self.known_eids.add(eid)
            self.ent_meta.setdefault(eid, ("corporation", canon))
            self.corps.setdefault((ekey, prefecture or ""), eid)
            return eid

        # individual
        if addr_key and (ekey, addr_key) in self.indiv_priv:
            return self.indiv_priv[(ekey, addr_key)]
        if not addr_key and (ekey, prefecture or "", occupation or "") in self.indiv_pub:
            return self.indiv_pub[(ekey, prefecture or "", occupation or "")]

        eid = register_or_get_entity(
            self.conn,
            entity_type="individual",
            canonical_name=canon,
            entity_key=ekey,
            prefecture=prefecture or "",
            address=address or "",
            address_key=addr_key,
            occupation=occupation or "",
            pref_code=pref_code or "00",
            resolver=None,
            is_private=True,
        )
        self.known_eids.add(eid)
        self.ent_meta.setdefault(eid, ("individual", canon))
        if addr_key:
            self.indiv_priv.setdefault((ekey, addr_key), eid)
        self.indiv_pub.setdefault((ekey, prefecture or "", occupation or ""), eid)
        return eid


def _is_generic_unknown_name(name: str) -> bool:
    s = re.sub(r"[\s　]+", " ", unicodedata.normalize("NFKC", str(name or "")).strip())
    if not s or s in _GENERIC_UNKNOWN_NAMES:
        return True
    comp = s.replace(" ", "")
    if comp in ("計の計", "この頁の小計", "小計", "合計", "総計", "その他の経費", "その他の支出"):
        return True
    return False


def _infer_counterparty_entity_class(category_label: str, name: str) -> str:
    if category_label == "政治団体":
        return "political_org"
    if "法人" in category_label:
        return "unidentified_corp"
    if category_label == "個人":
        # Guard against obvious orgs mislabeled as 個人
        if _CORP_NAME_HINT_RE.search(name):
            return "unidentified_corp"
        return "individual"
    cl = _clean_name_cached(name)
    if cl.extra.get("is_political_org_hint") and not _is_explicit_non_political_corp_name(name):
        return "political_org"
    if _CORP_NAME_HINT_RE.search(name) or cl.extra.get("is_organization"):
        return "unidentified_corp"
    return "individual"


def _sync_core_prefectures(conn: sqlite3.Connection) -> int:
    conn.executemany(
        "INSERT OR REPLACE INTO core_prefectures(pref_code, pref_name, region) VALUES (?, ?, ?)",
        pfdb.PREFECTURES,
    )
    return len(pfdb.PREFECTURES)


def _sync_core_source_urls(conn: sqlite3.Connection, pages_csv_path: Optional[str]) -> int:
    if pages_csv_path is None:
        return 0
    if not os.path.exists(pages_csv_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required pages CSV not found: {pages_csv_path}")
    rows_to_upsert: List[Tuple[str, str, str, str, str, str, str]] = []
    with open(pages_csv_path, "r", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            pref_code = pfdb.resolve_pref_code(r.get("都道府県"))
            url = (r.get("URL") or "").strip()
            if not pref_code or not url:
                continue
            raw_fy = (r.get("年度") or "").strip()
            try:
                fy = keys.fiscal_year_code(raw_fy) if raw_fy else "R7"
            except ValueError:
                fy = pfdb.normalize_fiscal_year(raw_fy, default="R7")
            rows_to_upsert.append(
                (
                    pref_code,
                    fy,
                    (r.get("区分") or "").strip(),
                    "published",
                    (r.get("遷移ルール") or "").strip(),
                    url,
                    (r.get("備考") or "").strip(),
                )
            )
    if rows_to_upsert:
        conn.executemany(
            """
            INSERT INTO core_source_urls(pref_code, fiscal_year, category, status, page_type, target_url, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(pref_code, fiscal_year, target_url) DO UPDATE SET
                category = excluded.category,
                status = excluded.status,
                page_type = excluded.page_type,
                notes = excluded.notes,
                updated_at = CURRENT_TIMESTAMP
            """,
            rows_to_upsert,
        )
    return len(rows_to_upsert)


def _sync_core_politicians(conn: sqlite3.Connection, data_js_path: Optional[str] = None) -> int:
    if data_js_path is not None:
        if not data_js_path or not os.path.exists(data_js_path):
            raise FileNotFoundError(f"[FAIL-FAST] Required data.js not found: {data_js_path}")
        with open(data_js_path, "r", encoding="utf-8") as f:
            raw = f.read()
        m = re.search(r"window\.DIET_DATA\s*=\s*(\{.*\})\s*;?\s*$", raw, re.DOTALL)
        if not m:
            raise ValueError(f"data.js から window.DIET_DATA を抽出できません: {data_js_path}")
        payload = json.loads(m.group(1))
    else:
        payload = load_diet_members_from_db(conn)
    members = payload.get("members") or []
    if data_js_path is None and not members:
        raise RuntimeError("[FAIL-FAST] base_diet_members is empty in base.db; run scraper.py or import first.")

    conn.execute("DELETE FROM core_politicians WHERE COALESCE(diet_member_id, '') = ''")
    existing_by_dmid = {
        str(r[0]): str(r[1])
        for r in conn.execute("SELECT diet_member_id, entity_id FROM core_politicians WHERE COALESCE(diet_member_id, '') != ''").fetchall()
    }
    rows_to_upsert = []
    for mem in members:
        member_id = str(mem.get("id") or "").strip()
        name = re.sub(r"\s+", " ", (mem.get("name") or "").strip())
        if not member_id or not name:
            continue
        house = (mem.get("house") or "").strip()
        office_type = f"{house}議員" if house in ("衆議院", "参議院") else house
        pref_code = pfdb.resolve_pref_code(mem.get("birthplace"), default="00") or "00"
        eid = existing_by_dmid.get(member_id)
        if not eid:
            cl = _clean_name_cached(name)
            eid = register_or_get_entity(
                conn,
                entity_type="politician",
                canonical_name=cl.cleaned_text or name,
                entity_key=cl.entity_key or name.replace(" ", ""),
                diet_member_id=member_id,
                pref_code=pref_code,
                is_private=True,
            )
        rows_to_upsert.append(
            (
                eid,
                member_id,
                name,
                (mem.get("furigana") or "").strip(),
                office_type,
                "国会議員",
                "incumbent",
                house,
                "",
                (mem.get("party") or "").strip(),
                pref_code,
                mem.get("elections"),
                (mem.get("gender") or "").strip(),
                (mem.get("profile_url") or "").strip(),
            )
        )
    if rows_to_upsert:
        conn.executemany(
            """
            INSERT INTO core_politicians(
                entity_id, diet_member_id, name, furigana, office_type,
                politician_category, incumbency_status, house,
                constituency, party, pref_code, elections, gender, profile_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(entity_id) DO UPDATE SET
                diet_member_id = excluded.diet_member_id,
                name = excluded.name,
                furigana = excluded.furigana,
                office_type = excluded.office_type,
                politician_category = excluded.politician_category,
                incumbency_status = excluded.incumbency_status,
                house = excluded.house,
                party = excluded.party,
                pref_code = excluded.pref_code,
                elections = excluded.elections,
                gender = excluded.gender,
                profile_url = excluded.profile_url
            """,
            rows_to_upsert,
        )
    active_dmids = [
        str(mem.get("id") or "").strip()
        for mem in members
        if str(mem.get("id") or "").strip() and str(mem.get("name") or "").strip()
    ]
    if active_dmids:
        placeholders = ",".join("?" for _ in active_dmids)
        conn.execute(
            f"""
            UPDATE core_politicians
            SET incumbency_status = 'former'
            WHERE COALESCE(diet_member_id, '') != ''
              AND diet_member_id NOT IN ({placeholders})
            """,
            active_dmids,
        )
    return len(rows_to_upsert)


def _sync_core_parties(conn: sqlite3.Connection) -> Dict[str, str]:
    party_defs: Dict[str, Tuple[str, str]] = {}
    for pname, off_name, color_hex in pfdb.PARTIES:
        party_defs[pname] = (off_name, color_hex)
    for (p_pol,) in conn.execute("SELECT DISTINCT party FROM core_politicians WHERE COALESCE(party, '') != ''").fetchall():
        p_str = str(p_pol).strip()
        if p_str and p_str not in party_defs:
            party_defs[p_str] = (p_str, "")

    party_eid_by_name: Dict[str, str] = {}
    rows_to_upsert = []
    for pname, (off_name, color_hex) in party_defs.items():
        eid = register_party_entity(conn, pname, off_name, is_private=True)
        party_eid_by_name[pname] = eid
        rows_to_upsert.append((eid, pname, off_name, color_hex))

    if rows_to_upsert:
        conn.executemany(
            """
            INSERT INTO core_parties(entity_id, party_name, official_name, color_hex)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(party_name) DO UPDATE SET
                official_name = CASE WHEN excluded.official_name != '' THEN excluded.official_name ELSE core_parties.official_name END,
                color_hex = CASE WHEN excluded.color_hex != '' THEN excluded.color_hex ELSE core_parties.color_hex END
            """,
            rows_to_upsert,
        )
    return party_eid_by_name


def _build_core_politician_lookup(
    conn: sqlite3.Connection,
    member_db_path: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, int], Dict[str, Tuple[int, str]], List[Tuple[str, int, str]], Dict[int, Dict[str, Any]], Dict[int, str]]:
    """Build compatible politician lookup structures keyed by synthetic integer pid mapped to politician entity_id."""
    if member_db_path is not None:
        if not member_db_path or not os.path.exists(member_db_path):
            raise FileNotFoundError(f"[FAIL-FAST] Required member_name_db.json not found: {member_db_path}")
        db_obj = mndb.load_member_name_db(member_db_path)
        if not isinstance(db_obj, dict):
            raise RuntimeError(f"[FAIL-FAST] Failed to load valid member_name_db.json object: {member_db_path}")
    else:
        db_obj = build_member_name_db_dict_from_db(conn)

    by_dmid: Dict[str, int] = {}
    by_compact_name: Dict[str, Tuple[int, str]] = {}
    kanji_keys: List[Tuple[str, int, str]] = []
    seen_key_pid: Set[Tuple[str, int]] = set()
    politician_meta: Dict[int, Dict[str, Any]] = {}
    pid_to_entity_id: Dict[int, str] = {}

    for idx, r in enumerate(
        conn.execute(
            "SELECT entity_id, diet_member_id, name, furigana, house, party, pref_code "
            "FROM core_politicians WHERE COALESCE(diet_member_id, '') != '' ORDER BY diet_member_id"
        ).fetchall(),
        start=1,
    ):
        eid, dmid, raw_name, raw_furi, house, party, pcode = [str(x or "") for x in r]
        pid_to_entity_id[idx] = eid
        if dmid:
            by_dmid[dmid] = idx
        cname = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", raw_name))
        if cname:
            by_compact_name[cname] = (idx, raw_name)
            if re.search(r"[\u4e00-\u9fff]", cname) and (cname, idx) not in seen_key_pid:
                kanji_keys.append((cname, idx, house))
                seen_key_pid.add((cname, idx))

        nm = unicodedata.normalize("NFKC", raw_name).strip()
        furi = unicodedata.normalize("NFKC", raw_furi).strip()
        nm_parts = nm.split()
        furi_parts = furi.split()
        norm_nm = norm_person_key(nm)
        aliases = {a for a in (cname, norm_nm) if a}
        aliases_norm = {norm_person_key(a) for a in aliases if a}
        politician_meta[idx] = {
            "pid": idx,
            "dmid": dmid,
            "name": nm,
            "furigana": furi,
            "house": house,
            "party": party,
            "pref_code": pcode,
            "surname": nm_parts[0] if nm_parts else "",
            "given": nm_parts[1] if len(nm_parts) >= 2 else "",
            "furi_full": "".join(furi_parts),
            "furi_surname": furi_parts[0] if furi_parts else "",
            "furi_given": furi_parts[1] if len(furi_parts) >= 2 else "",
            "aliases": aliases,
            "aliases_norm": {an for an in aliases_norm if an},
        }

    for key, entry in (db_obj.get("lookup_index") or {}).items():
        if "|" in key or entry.get("ambiguous"):
            continue
        if str(entry.get("match_type") or "") == "furigana":
            continue
        pid = by_dmid.get(str(entry.get("id") or ""))
        if pid is None:
            continue
        comp_k = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", key))
        if comp_k and re.search(r"[\u4e00-\u9fff]", comp_k) and (comp_k, pid) not in seen_key_pid:
            kanji_keys.append((comp_k, pid, str(entry.get("house") or "")))
            seen_key_pid.add((comp_k, pid))
        if pid in politician_meta:
            nk = norm_person_key(key)
            if comp_k:
                politician_meta[pid]["aliases"].add(comp_k)
            if nk:
                politician_meta[pid]["aliases"].add(nk)
                politician_meta[pid]["aliases_norm"].add(nk)

    return db_obj, by_dmid, by_compact_name, kanji_keys, politician_meta, pid_to_entity_id


def _load_pref_hint_lookup() -> Dict[str, str]:
    return {code: name for code, name, _ in pfdb.PREFECTURES if code != "00"}


def _reset_and_drop_core_indexes(conn: sqlite3.Connection) -> None:
    """Drop secondary indexes inside the active transaction and clear core_* tables before bulk rebuild."""
    for idx_name in CORE_INDEX_NAMES:
        conn.execute(f"DROP INDEX IF EXISTS {idx_name}")
    conn.execute("DELETE FROM core_inter_org_reconciliation")
    conn.execute("DELETE FROM core_income_lines")
    conn.execute("DELETE FROM core_expense_lines")
    conn.execute("DELETE FROM core_org_politician_links")
    conn.execute("DELETE FROM core_org_party_links")
    conn.execute("DELETE FROM core_reports")
    conn.execute("DELETE FROM core_organizations")


def _insert_core_orgs_and_links(
    conn: sqlite3.Connection,
    org_map: Dict[str, Tuple[Any, ...]],
    pol_link_rows: Dict[Tuple[Any, ...], Tuple[Any, ...]],
    party_link_rows: Dict[Tuple[Any, ...], Tuple[Any, ...]],
    stats: Dict[str, Any],
) -> None:
    """Bulk-insert organizations and politician/party links into core_* tables."""
    org_rows_list = list(org_map.values())
    conn.executemany(
        """
        INSERT INTO core_organizations(
            entity_id, org_name, org_category, law_clause,
            is_fund_management_org, is_diet_member_related_org,
            representative_name, treasurer_name, pref_code, source_pdf_name, org_source_pdf_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        org_rows_list,
    )
    stats["organizations"] = len(org_rows_list)

    if pol_link_rows:
        conn.executemany(
            """
            INSERT INTO core_org_politician_links(
                org_entity_id, politician_entity_id, fiscal_year, is_primary,
                match_status, ocr_verified, source_candidate_name, source_pdf_name, org_source_pdf_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            list(pol_link_rows.values()),
        )
        stats["politician_links"] = len(pol_link_rows)

    if party_link_rows:
        conn.executemany(
            """
            INSERT INTO core_org_party_links(
                org_entity_id, party_entity_id, is_headquarters, link_source, confidence, matched_rule, is_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            list(party_link_rows.values()),
        )
        stats["party_links"] = len(party_link_rows)


def _finalize_core_postprocess_and_indexes(
    conn: sqlite3.Connection,
    org_map: Dict[str, Tuple[Any, ...]],
    pending_org_merges: List[Tuple[str, str]],
    party_eid_by_name: Dict[str, str],
    norm_fys: Sequence[str],
    pre_entity_count: int,
    stats: Dict[str, Any],
) -> None:
    """Clean entity canonical names, sync clusters, run reconciliations, and rebuild secondary indexes."""
    now_ent_ts = _utc_now()
    ent_canon_now = {
        str(r[0]): str(r[1] or "")
        for r in conn.execute("SELECT entity_id, canonical_name FROM entities WHERE entity_type = 'political_org'").fetchall()
    }
    org_name_updates = [
        (tup[1], normalize_compact_text(tup[1]), now_ent_ts, eid)
        for eid, tup in org_map.items()
        if eid in ent_canon_now and ent_canon_now.get(eid) != tup[1]
    ]
    if org_name_updates:
        conn.executemany(
            "UPDATE entities SET canonical_name = ?, entity_key = ?, updated_at = ? WHERE entity_id = ?",
            org_name_updates,
        )

    sync_clusters_from_entities(conn)
    stats["political_org_reconcile"] = reconcile_political_org_clusters(
        conn,
        org_map=org_map,
        pending_org_merges=pending_org_merges,
    )
    target_fy = norm_fys[0] if len(norm_fys) == 1 else "R7"
    stats["inter_org_transfer_name_reconcile"] = reconcile_inter_org_transfers_by_date_amount(
        conn,
        fiscal_year=target_fy,
    )
    stats["expense_grant_dedup"] = deduplicate_form16_and_grant_duplicates(
        conn,
        fiscal_year=target_fy,
    )
    stats["individual_politician_reconcile"] = reconcile_individual_politician_clusters(conn)
    stats["counterparty_party_links_added"] = add_counterparty_party_links(conn, party_eid_by_name)
    stats["inter_org_reconciliation"] = build_inter_org_reconciliation(
        conn,
        fiscal_year=target_fy,
    )
    for idx_sql in CORE_INDEX_STATEMENTS:
        conn.execute(idx_sql)
    post_entity_count = int(conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0])
    stats["pre_entity_count"] = pre_entity_count
    stats["post_entity_count"] = post_entity_count


def build_core(
    conn: sqlite3.Connection,
    *,
    fiscal_years: Sequence[str] = ("R7",),
    data_js_path: Optional[str] = None,
    pages_csv_path: Optional[str] = pfdb.DEFAULT_PAGES_CSV,
    member_db_path: Optional[str] = None,
    overrides_dir: Optional[str] = None,
    address_resolver: Optional[Any] = None,
    abr_cache_db_path: Optional[str] = DEFAULT_ABR_CACHE_DB,
    require_complete_parts: bool = True,
    progress_every: int = 1000,
) -> Dict[str, Any]:
    """Build or refresh SSoT core_* tables directly inside base.db (R7-only, single transaction)."""
    t0 = time.perf_counter()
    norm_fys = tuple(keys.fiscal_year_code(y) for y in fiscal_years)
    if not norm_fys:
        raise ValueError("fiscal_years must not be empty")

    if data_js_path is not None and not os.path.exists(data_js_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required data.js not found: {data_js_path}")
    if pages_csv_path is not None and not os.path.exists(pages_csv_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required pages CSV not found: {pages_csv_path}")
    if member_db_path is not None and not os.path.exists(member_db_path):
        raise FileNotFoundError(f"[FAIL-FAST] Required member_name_db.json not found: {member_db_path}")
    if data_js_path is None and count_diet_members(conn) == 0:
        raise RuntimeError("[FAIL-FAST] base_diet_members is empty in base.db; run scraper.py or import first.")

    cache_resolver = _AbrCacheOnlyResolver(abr_cache_db_path) if address_resolver is None else None
    active_addr_resolver = address_resolver if address_resolver is not None else cache_resolver
    old_row_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA cache_size = -131072")
    conn.execute("PRAGMA temp_store = MEMORY")

    stats: Dict[str, Any] = {
        "fiscal_years": list(norm_fys),
        "reports_synced": 0,
        "skipped_inactive": 0,
        "skipped_incomplete": 0,
        "missing_source_url": 0,
        "overrides_applied": 0,
        "donor_overrides_applied": 0,
        "organizations": 0,
        "politicians": 0,
        "parties": 0,
        "politician_links": 0,
        "party_links": 0,
        "hq_links": 0,
        "income_lines": 0,
        "expense_lines": 0,
        "expense_other_aggregates": 0,
        "counterparty_entities_allocated": 0,
        "stale_entity_id_collisions_rejected": 0,
        "synthetic_unknown_aggregates": 0,
        "impossible_detail_lines_skipped": 0,
    }

    try:
        from .base_db import lookup_download_list_url
        from .mic_registry import load_mic_registry, normalize_registry_name

        mic_registry = load_mic_registry()
        mic_person_by_pref_map = mic_registry.get("org_person_by_pref_map") or {}
        mic_person_map = mic_registry.get("org_person_map") or {}
        party_name_by_eid_init: Dict[str, str] = {}
        seijishikin_overrides_map = load_seijishikin_overrides_map(overrides_dir)
        donor_override_resolver = dnn.DonorDictionaryResolver(
            org_dict={},
            alias_dict=dnn.load_donor_aliases(),
            overrides=dnn.load_donor_overrides(),
        )
        pref_name_by_code = _load_pref_hint_lookup()

        def _run_in_tx() -> None:
            init_core_schema(conn)
            sync_clusters_from_entities(conn)
            pre_entity_count = int(conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0])

            _sync_core_prefectures(conn)
            _sync_core_source_urls(conn, pages_csv_path)
            stats["politicians"] = _sync_core_politicians(conn, data_js_path)
            party_eid_by_name = _sync_core_parties(conn)
            party_name_by_eid_init = {v: k for k, v in party_eid_by_name.items()}
            stats["parties"] = len(party_eid_by_name)
            stats["politicians_non_incumbent"] = 0
            stats["self_politician_lines_linked"] = 0

            # Ensure clusters exist for newly added politicians / parties
            sync_clusters_from_entities(conn)

            # Purge core_* rows for non-target fiscal years (drops R6 cleanly) & target years before rebuild
            # Drop secondary indexes inside the transaction (using execute, never executescript) for bulk rebuild speed
            _reset_and_drop_core_indexes(conn)
            ph_fy = ",".join("?" for _ in norm_fys)

            member_db, by_dmid, by_compact_name, kanji_keys, pol_meta, pid_to_eid = _build_core_politician_lookup(
                conn, member_db_path=member_db_path
            )
            norm_to_pid: Dict[str, int] = {}
            for pid_k, pinfo in pol_meta.items():
                for nk in pinfo.get("aliases_norm") or ():
                    if nk and nk not in norm_to_pid:
                        norm_to_pid[nk] = pid_k
            kanji_keys_norm = [(norm_person_key(kn), kp, kh) for kn, kp, kh in kanji_keys]
            exact_norm_names = set(norm_to_pid.keys())
            if len(pol_meta) >= 50:
                index_meta_by_pdf, non_incumbent_names = load_soumu_index_meta_lookup(
                    member_db, by_dmid, exact_norm_names
                )
            else:
                index_meta_by_pdf, non_incumbent_names = {}, set()

            alias_cache = load_entity_alias_cache(conn)
            entity_idx = _EntityIndex(conn)

            # Bulk-load L0/L1 tables into memory dicts keyed by report_uid
            base_summaries = [dict(r) for r in conn.execute("SELECT * FROM v_base_report_summary ORDER BY report_uid").fetchall()]
            cover_by_uid = {int(r["report_uid"]): dict(r) for r in conn.execute("SELECT * FROM form_01_cover").fetchall()}
            f02_breakdown_by_uid = {
                int(r["report_uid"]): dict(r)
                for r in conn.execute(
                    """
                    SELECT report_uid, dues_amount, donation_individual, donation_corp,
                           donation_political_org, donation_anonymous, business_income_total,
                           loan_income_total, grant_income_total, other_income_total
                    FROM form_02_summary
                    """
                ).fetchall()
            }
            pf_by_uid: Dict[int, List[Dict[str, str]]] = defaultdict(list)
            for r_pf in conn.execute(
                "SELECT report_uid, file_id, file_path, source_pdf_url FROM pdf_files ORDER BY report_uid ASC, part_no ASC, file_id ASC"
            ).fetchall():
                pf_by_uid[int(r_pf["report_uid"])].append(
                    {
                        "file_id": int(r_pf["file_id"]),
                        "file_path": str(r_pf["file_path"] or ""),
                        "source_pdf_url": str(r_pf["source_pdf_url"] or ""),
                    }
                )

            def _group_by_uid(sql: str) -> Dict[int, List[Dict[str, Any]]]:
                grp: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
                for row in conn.execute(sql).fetchall():
                    d = dict(row)
                    grp[int(d["report_uid"])].append(d)
                return grp

            f07_by_uid = _group_by_uid(
                "SELECT * FROM form_07_donations WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f05_by_uid = _group_by_uid(
                "SELECT * FROM form_05_grant_income WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f11_by_uid = _group_by_uid(
                "SELECT * FROM form_11_party_payments WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f12_by_uid = _group_by_uid(
                "SELECT * FROM form_12_party_mediation WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f14_by_uid = _group_by_uid(
                "SELECT * FROM form_14_ordinary_expenses WHERE row_kind IN ('detail', 'other_aggregate') AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f15_by_uid = _group_by_uid(
                "SELECT * FROM form_15_political_expenses WHERE row_kind IN ('detail', 'other_aggregate') AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )
            f16_by_uid = _group_by_uid(
                "SELECT * FROM form_16_grants_detail WHERE row_kind = 'detail' AND COALESCE(amount, 0) > 0 ORDER BY report_uid, page_no, row_index, id"
            )

            org_map: Dict[str, Tuple[str, str, str, str, str, str, str, str, str]] = {}
            org_eid_by_name_pref: Dict[Tuple[str, str], str] = {}
            org_eid_by_name_key: Dict[str, str] = {}
            org_eids_by_name_key: Dict[str, List[str]] = defaultdict(list)
            org_eids_active: Set[str] = set()
            pending_org_merges: Dict[str, Tuple[str, str]] = {}
            pol_link_rows: Dict[Tuple[str, str, str], Tuple[Any, ...]] = {}
            party_link_rows: Dict[Tuple[str, str], Tuple[Any, ...]] = {}
            # Preload authoritative public HTML / official list classifications from r7_org_catalog
            # to prevent noisy form_01_cover checkbox OCR from misclassifying newly digitized reports.
            # Excludes category_source='base_db' so already-verified classifications remain untouched.
            catalog_cls_by_ruid: Dict[int, Tuple[str, int, int]] = {}
            catalog_cls_by_pdf: Dict[str, Tuple[str, int, int]] = {}
            catalog_pdf_url_by_ruid: Dict[int, str] = {}
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='r7_org_catalog'"
            ).fetchone():
                _rc_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(r7_org_catalog)").fetchall()}
                _fy_list = sorted(norm_fys)
                _fy_ph = ",".join("?" for _ in _fy_list)
                if {"fiscal_year", "category_source", "org_category", "report_uid"}.issubset(_rc_cols):
                    _sfn_expr = "sample_pdf_name" if "sample_pdf_name" in _rc_cols else "''"
                    _fm_expr = "COALESCE(is_fund_management_org, 0)" if "is_fund_management_org" in _rc_cols else "0"
                    _dm_expr = "COALESCE(is_diet_member_related_org, 0)" if "is_diet_member_related_org" in _rc_cols else "0"
                    for _ruid, _sfn, _ocat, _fm, _dm in conn.execute(
                        f"""
                        SELECT report_uid, {_sfn_expr}, org_category, {_fm_expr}, {_dm_expr}
                        FROM r7_org_catalog
                        WHERE fiscal_year IN ({_fy_ph})
                          AND (category_source LIKE 'html_%' OR category_source LIKE 'official_list_%')
                          AND COALESCE(org_category, '') NOT IN ('', '未判定')
                        """,
                        tuple(_fy_list),
                    ).fetchall():
                        _cls = (str(_ocat), int(_fm or 0), int(_dm or 0))
                        if _ruid is not None:
                            catalog_cls_by_ruid[int(_ruid)] = _cls
                        if _sfn:
                            catalog_cls_by_pdf[os.path.basename(str(_sfn))] = _cls
                if {"fiscal_year", "report_uid", "sample_pdf_url"}.issubset(_rc_cols):
                    for _ruid, _spu in conn.execute(
                        f"""
                        SELECT report_uid, sample_pdf_url
                        FROM r7_org_catalog
                        WHERE fiscal_year IN ({_fy_ph})
                          AND report_uid IS NOT NULL
                          AND sample_pdf_url LIKE 'http%'
                        """,
                        tuple(_fy_list),
                    ).fetchall():
                        _spu_s = str(_spu or "").strip()
                        if _spu_s.startswith(("http://", "https://")) and int(_ruid) not in catalog_pdf_url_by_ruid:
                            catalog_pdf_url_by_ruid[int(_ruid)] = _spu_s
            eligible_items: List[Tuple[int, Dict[str, Any], str, str, str, str, str, str, str]] = []
            non_incumbent_pols: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
            non_incumbent_pending_links: List[Tuple[Tuple[Any, ...], str, str, str, str, str, str, str]] = []
            # Preload existing non-incumbent politician entity IDs for idempotent re-runs
            existing_non_inc_eid: Dict[Tuple[str, str], str] = {}
            for e_id_r, e_key_r, e_pc_r in conn.execute(
                "SELECT entity_id, entity_key, pref_code FROM entities "
                "WHERE status='active' AND entity_type='politician' AND COALESCE(diet_member_id, '') = ''"
            ).fetchall():
                ek_norm = norm_person_key(str(e_key_r or ""))
                if ek_norm:
                    existing_non_inc_eid.setdefault((ek_norm, str(e_pc_r or "00").zfill(2)), str(e_id_r))
                    existing_non_inc_eid.setdefault((ek_norm, ""), str(e_id_r))

            def _match_incumbent_strict(cand_name: str, office_hint: str) -> Optional[int]:
                c_raw = unicodedata.normalize("NFKC", cand_name or "").strip()
                if not c_raw:
                    return None
                h_hint = "衆議院" if "衆" in (office_hint or "") else ("参議院" if "参" in (office_hint or "") else None)
                variants: List[str] = []
                # Prefer alias outside parentheses, legal name inside parentheses, then raw string
                outer = re.sub(r"[（(][^）)]*[）)]", " ", c_raw)
                outer = re.sub(r"[\s\u3000]+", " ", outer).strip()
                if outer:
                    variants.append(outer)
                for m_p in re.finditer(r"[（(]([^）)]+)[）)]", c_raw):
                    inner = re.sub(r"[\s\u3000]+", " ", m_p.group(1) or "").strip()
                    if inner and inner not in variants:
                        variants.append(inner)
                if c_raw not in variants:
                    variants.append(c_raw)
                for v in variants:
                    if member_db is not None:
                        hit = mndb.lookup_member(v, house=h_hint, db=member_db, allow_furigana=False)
                        if hit and str(hit.get("id") or "") in by_dmid:
                            return by_dmid[str(hit["id"])]
                    comp = re.sub(r"[\s\u3000]+", "", v)
                    if comp in by_compact_name:
                        return by_compact_name[comp][0]
                    nk = norm_person_key(comp)
                    if nk in norm_to_pid:
                        return norm_to_pid[nk]
                return None

            def _extract_office_pref_code(office_str: str, fallback_pref: str) -> str:
                s_off = unicodedata.normalize("NFKC", office_str or "")
                for p_nm in pfdb.PREFECTURE_NAMES_BY_LEN:
                    if p_nm in s_off:
                        return _DOMAIN_PREF_NAME_TO_CODE.get(p_nm, fallback_pref or "00")
                return fallback_pref or "00"

            def _register_non_incumbent(
                person_name: str,
                raw_office: str,
                match_status: str,
                *,
                org_eid_in: str,
                norm_fy_in: str,
                verified_status_in: str,
                is_diet_org_in: bool,
                org_pref_code_in: str,
                src_pdf_in: str,
                org_src_pdf_in: str,
            ) -> None:
                p_cat, inc_stat, p_house, clean_off = classify_public_office(
                    raw_office,
                    is_diet_incumbent=False,
                    is_diet_related_org=is_diet_org_in,
                )
                pol_pc = _extract_office_pref_code(raw_office, org_pref_code_in)
                nk = norm_person_key(person_name)
                if not nk or len(nk) < 2:
                    return
                dedup_key: Tuple[Any, ...] = (nk, "国会議員") if p_cat == "国会議員" else (nk, p_cat, pol_pc)
                rec = non_incumbent_pols.get(dedup_key)
                if rec is None:
                    ent_key = f"{nk}::{p_cat}" if p_cat == "国会議員" else f"{nk}::{p_cat}::{pol_pc}"
                    eid_found = (
                        existing_non_inc_eid.get((norm_person_key(ent_key), ""))
                        or existing_non_inc_eid.get((nk, pol_pc))
                        or (existing_non_inc_eid.get((nk, "")) if p_cat == "国会議員" else None)
                    )
                    if eid_found:
                        p_eid = eid_found
                    else:
                        p_eid = register_or_get_entity(
                            conn,
                            entity_type="politician",
                            canonical_name=person_name,
                            entity_key=ent_key,
                            prefecture=pref_name_by_code.get(pol_pc, ""),
                            occupation=clean_off,
                            diet_member_id="",
                            pref_code=pol_pc,
                            is_private=True,
                        )
                        existing_non_inc_eid[(norm_person_key(ent_key), "")] = p_eid
                    non_incumbent_pols[dedup_key] = {
                        "entity_id": p_eid,
                        "name": person_name,
                        "office_type": clean_off,
                        "politician_category": p_cat,
                        "incumbency_status": inc_stat,
                        "house": p_house,
                        "pref_code": pol_pc,
                        "org_eids": {org_eid_in},
                    }
                else:
                    rec["org_eids"].add(org_eid_in)
                    if rec["pref_code"] == "00" and pol_pc != "00":
                        rec["pref_code"] = pol_pc
                    if not rec["house"] and p_house:
                        rec["house"] = p_house
                    if not rec["office_type"] and clean_off:
                        rec["office_type"] = clean_off
                    if rec["politician_category"] == "公職（種別未記載）" and p_cat != "公職（種別未記載）":
                        rec["politician_category"] = p_cat
                    if rec["incumbency_status"] in ("", "unknown") and inc_stat in ("incumbent", "candidate"):
                        rec["incumbency_status"] = inc_stat
                non_incumbent_pending_links.append(
                    (dedup_key, org_eid_in, norm_fy_in, match_status, verified_status_in, person_name, src_pdf_in, org_src_pdf_in)
                )

            for sr in base_summaries:
                uid = int(sr["report_uid"])
                raw_fy = str(sr.get("fiscal_year") or "R7")
                try:
                    norm_fy = keys.fiscal_year_code(raw_fy)
                except ValueError:
                    norm_fy = pfdb.normalize_fiscal_year(raw_fy, default="R7")
                if norm_fy not in norm_fys:
                    continue
                if int(sr.get("is_active") or 0) != 1:
                    stats["skipped_inactive"] += 1
                    continue

                part_cnt = int(sr.get("part_count") or 0)
                exp_parts = int(sr.get("expected_parts") or 1)
                pending_cnt = int(sr.get("pending_page_count") or 0)
                if require_complete_parts and (part_cnt < exp_parts or pending_cnt > 0):
                    stats["skipped_incomplete"] += 1
                    continue

                cov = cover_by_uid.get(uid)
                listed_cleaned = clean_listed_org_name(sr.get("org_name_listed") or "")
                ocr_cleaned = clean_listed_org_name((cov.get("org_name_raw") if cov else "") or "")
                # Prefer clean municipality HTML text (org_name_listed) over OCR cover name
                org_name = listed_cleaned or ocr_cleaned
                if not org_name:
                    continue
                pref_code = str(sr.get("pref_code") or "00").zfill(2)

                pf_list = pf_by_uid.get(uid) or []
                rep_pf = pf_list[0] if pf_list else None
                local_pdf = str(rep_pf["file_path"] or "") if rep_pf else ""
                pdf_url = ""
                for pfi in pf_list:
                    cu = str(pfi.get("source_pdf_url") or "").strip()
                    if cu.startswith(("http://", "https://")):
                        pdf_url = cu
                        break
                if not pdf_url:
                    for pfi in pf_list:
                        cp = str(pfi.get("file_path") or "").strip()
                        if cp:
                            pdf_url = lookup_download_list_url(cp)
                            if pdf_url:
                                break
                if not pdf_url:
                    pdf_url = catalog_pdf_url_by_ruid.get(uid, "")
                if not pdf_url:
                    stats["missing_source_url"] += 1

                src_pdf = pfdb.extract_pdf_filename(local_pdf, pdf_url) or f"{org_name}.pdf"
                org_src_pdf = pfdb.extract_org_pdf_filename(pdf_url, local_pdf) or src_pdf
                cand_pdf_names = [src_pdf, org_src_pdf]
                for pfi in pf_list:
                    sp = pfdb.extract_pdf_filename(pfi["file_path"], pfi["source_pdf_url"])
                    op = pfdb.extract_org_pdf_filename(pfi["source_pdf_url"], pfi["file_path"])
                    if sp:
                        cand_pdf_names.append(sp)
                    if op:
                        cand_pdf_names.append(op)

                hq_party = _HQ_ORG_TO_PARTY.get(org_name) if pref_code == "00" else None
                tier1_non_inc: Optional[Tuple[str, str, str]] = None
                pol_matches: List[Tuple[int, str, str]] = []
                if not hq_party:
                    cover_matches = match_member_candidates_from_cover(
                        cov,
                        org_name,
                        member_db,
                        by_dmid,
                        by_compact_name,
                        kanji_keys=kanji_keys,
                        politician_meta=pol_meta,
                        non_incumbent_names=non_incumbent_names,
                        index_meta_by_pdf=index_meta_by_pdf,
                        source_pdf_names=cand_pdf_names,
                        report_pref_code=pref_code,
                        norm_to_pid=norm_to_pid,
                        kanji_keys_norm=kanji_keys_norm,
                    )
                    # Prefer explicit jurisdiction-qualified MIC registry lookup; forbid cross-pref matches
                    reg_key_pref = f"{pref_code}|{normalize_registry_name(org_name)}"
                    if mic_person_by_pref_map:
                        reg_cands = list(mic_person_by_pref_map.get(reg_key_pref) or ())
                    else:
                        legacy_p = mic_person_map.get(normalize_registry_name(org_name))
                        reg_cands = [legacy_p] if legacy_p else []

                    cover_pids = {pid for pid, _st, _nm in cover_matches}
                    has_index_meta_exact = any(st == "index_meta_exact" for _pid, st, _nm in cover_matches)

                    # Extract explicit cover person text (diet candidate / representative) to reject contradictory MIC matches
                    cover_explicit_norm: Set[str] = set()
                    if cov:
                        for cov_col in ("diet_candidate_name", "fund_mgmt_notifier_name"):
                            cv = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(cov.get(cov_col) or "")))
                            if len(cv) >= 2:
                                cover_explicit_norm.add(cv)
                        if cov.get("diet_candidates_json"):
                            try:
                                for item in json.loads(cov["diet_candidates_json"]) or []:
                                    if isinstance(item, dict) and item.get("name"):
                                        cv = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(item["name"])))
                                        if len(cv) >= 2:
                                            cover_explicit_norm.add(cv)
                            except Exception:
                                pass

                    if has_index_meta_exact:
                        pol_matches = cover_matches
                    elif reg_cands:
                        resolved_reg: List[Tuple[Optional[int], Dict[str, str]]] = []
                        for rp in reg_cands:
                            if not rp or not rp.get("name"):
                                continue
                            inc_pid = _match_incumbent_strict(str(rp["name"]), str(rp.get("office") or ""))
                            resolved_reg.append((inc_pid, rp))

                        # Filter by cover consistency when cover identifies specific incumbent(s)
                        distinct_inc_map: Dict[int, Dict[str, str]] = {}
                        non_inc_resolved: List[Dict[str, str]] = []
                        for pid, rp in resolved_reg:
                            if pid is not None:
                                distinct_inc_map.setdefault(pid, rp)
                            else:
                                non_inc_resolved.append(rp)

                        if cover_pids:
                            matching_inc = [(pid, rp) for pid, rp in distinct_inc_map.items() if pid in cover_pids]
                            if len(matching_inc) == 1:
                                pol_matches = [(matching_inc[0][0], "mic_registry_incumbent", str(matching_inc[0][1]["name"]))]
                            else:
                                pol_matches = cover_matches
                        elif len(distinct_inc_map) == 1 and not non_inc_resolved:
                            only_pid, only_rp = next(iter(distinct_inc_map.items()))
                            all_alias_norms = set()
                            for _, rp_i in resolved_reg:
                                raw_n = str(rp_i.get("name") or "")
                                for part in [re.sub(r"[（(][^）)]*[）)]", "", raw_n)] + re.findall(r"[（(]([^）)]+)[）)]", raw_n):
                                    pn = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", part))
                                    if len(pn) >= 2:
                                        all_alias_norms.add(pn)
                            contradicts_cover = bool(
                                cover_explicit_norm
                                and all_alias_norms
                                and not any((an in cv or cv in an) for an in all_alias_norms for cv in cover_explicit_norm)
                            )
                            if not contradicts_cover:
                                pol_matches = [(only_pid, "mic_registry_incumbent", str(only_rp["name"]))]
                        elif not distinct_inc_map and len(non_inc_resolved) == 1:
                            only_rp = non_inc_resolved[0]
                            rp_norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", re.sub(r"[（(][^）)]*[）)]", "", str(only_rp["name"]))))
                            contradicts_cover = bool(
                                cover_explicit_norm
                                and rp_norm
                                and not any((rp_norm in cv or cv in rp_norm) for cv in cover_explicit_norm)
                            )
                            if not contradicts_cover:
                                tier1_non_inc = (
                                    str(only_rp["name"]).strip(),
                                    str(only_rp.get("office") or "").strip(),
                                    "mic_registry_official",
                                )
                        else:
                            # Ambiguous same-prefecture homonym in MIC registry: do not guess first entry
                            pol_matches = cover_matches
                    else:
                        pol_matches = cover_matches
                org_cat, is_fm_org, is_diet_org, law_clause = infer_org_classification(
                    cov,
                    org_name=org_name,
                    has_politician_link=bool(pol_matches),
                    is_party_hq=bool(hq_party),
                    mic_registry=mic_registry,
                    pref_code=pref_code,
                )
                if not hq_party:
                    _cat_override = catalog_cls_by_ruid.get(uid)
                    if _cat_override is None:
                        for _cpn in cand_pdf_names:
                            if _cpn:
                                _cat_override = catalog_cls_by_pdf.get(os.path.basename(_cpn))
                                if _cat_override is not None:
                                    break
                    if _cat_override is not None:
                        org_cat, is_fm_org, is_diet_org = _cat_override
                        if not is_diet_org:
                            law_clause = ""
                org_cat = str(org_cat or "その他の政治団体")
                law_clause = str(law_clause or "")
                rep_name = str(sr.get("representative_name_raw") or (cov.get("representative_name_raw") if cov else "") or "").strip()
                trs_name = str(sr.get("treasurer_name_raw") or (cov.get("treasurer_name_raw") if cov else "") or "").strip()

                raw_org_eid = str(sr.get("org_entity_id") or "").strip()
                org_eid = resolve_entity_id_cached(raw_org_eid, alias_cache) if raw_org_eid else ""
                if not org_eid or not is_valid_entity_id(org_eid):
                    org_eid = entity_idx.ensure_counterparty(
                        raw_eid="",
                        alias_map=alias_cache,
                        entity_type_hint="political_org",
                        name=org_name,
                        prefecture=pref_name_by_code.get(pref_code, ""),
                        address="",
                        occupation="",
                        pref_code=pref_code,
                    )

                # Unify national party headquarters directly into core_parties.entity_id
                if hq_party and hq_party in party_eid_by_name:
                    party_eid = party_eid_by_name[hq_party]
                    if org_eid and org_eid != party_eid:
                        pending_org_merges[org_eid] = (party_eid, "party_headquarters_merge")
                        alias_cache[org_eid] = party_eid
                    org_eid = party_eid

                org_key_pair = (org_name, pref_code)
                if org_key_pair in org_eid_by_name_pref:
                    orig_eid = org_eid
                    org_eid = org_eid_by_name_pref[org_key_pair]
                    if orig_eid and orig_eid != org_eid:
                        pending_org_merges[orig_eid] = (org_eid, "clean_org_name_dedup")
                        alias_cache[orig_eid] = org_eid
                elif org_eid in org_map:
                    existing_pc = str(org_map[org_eid][8] or "00").zfill(2)
                    existing_nm = str(org_map[org_eid][1] or "")
                    existing_rk = _reconcile_key_cached(existing_nm)
                    cur_rk = _reconcile_key_cached(org_name)
                    pref_conflict = existing_pc != pref_code
                    name_conflict = bool(existing_rk and cur_rk and existing_rk != cur_rk)
                    if (
                        not hq_party
                        and org_name != "一般財団法人国民政治協会"
                        and (pref_conflict or name_conflict)
                    ):
                        # Do not reuse another prefecture's or distinct organization's org_eid
                        new_eid = entity_idx.ensure_counterparty(
                            raw_eid="",
                            alias_map=alias_cache,
                            entity_type_hint="political_org",
                            name=org_name,
                            prefecture=pref_name_by_code.get(pref_code, ""),
                            address="",
                            occupation="",
                            pref_code=pref_code,
                        )
                        if new_eid in org_map:
                            new_pc = str(org_map[new_eid][8] or "00").zfill(2)
                            new_rk = _reconcile_key_cached(str(org_map[new_eid][1] or ""))
                            if new_pc != pref_code or (new_rk and cur_rk and new_rk != cur_rk):
                                new_eid = register_or_get_entity(
                                    conn,
                                    entity_type="political_org",
                                    canonical_name=org_name,
                                    entity_key=f"{normalize_compact_text(org_name)}#{pref_code}",
                                    prefecture=pref_name_by_code.get(pref_code, ""),
                                    pref_code=pref_code,
                                )
                        org_eid = new_eid
                        if org_eid not in org_map:
                            org_eid_by_name_pref[org_key_pair] = org_eid
                            org_map[org_eid] = (
                                org_eid,
                                org_name,
                                org_cat,
                                law_clause,
                                is_fm_org,
                                is_diet_org,
                                rep_name,
                                trs_name,
                                pref_code,
                                src_pdf,
                                org_src_pdf,
                            )
                        else:
                            org_eid_by_name_pref[org_key_pair] = org_eid
                    else:
                        # Same entity_id already registered under another surface spelling; reuse canonical org row
                        # If multiple HQ orgs share a party_eid (e.g. れいわ新選組 + いのちの党), prefer the '政党' row
                        if hq_party and org_cat == "政党" and org_map[org_eid][2] != "政党":
                            org_map[org_eid] = (
                                org_eid,
                                org_name,
                                org_cat,
                                law_clause,
                                is_fm_org,
                                is_diet_org,
                                rep_name,
                                trs_name,
                                pref_code,
                                src_pdf,
                                org_src_pdf,
                            )
                        org_eid_by_name_pref[org_key_pair] = org_eid
                else:
                    org_eid_by_name_pref[org_key_pair] = org_eid
                    org_map[org_eid] = (
                        org_eid,
                        org_name,
                        org_cat,
                        law_clause,
                        is_fm_org,
                        is_diet_org,
                        rep_name,
                        trs_name,
                        pref_code,
                        src_pdf,
                        org_src_pdf,
                    )
                    org_eids_active.add(org_eid)
                is_hq_priority = bool(
                    hq_party or (org_cat in ("政党", "政治資金団体") and str(pref_code or "00").zfill(2) == "00")
                )
                for _nk_cand in (
                    pfdb.norm_org_lookup_key(org_name),
                    pfdb.norm_org_lookup_key(dnn.normalize_org_or_corp_name(org_name, "政治団体")),
                ):
                    if not _nk_cand:
                        continue
                    _cand_list = org_eids_by_name_key[_nk_cand]
                    if org_eid not in _cand_list:
                        _cand_list.append(org_eid)
                    if is_hq_priority or _nk_cand not in org_eid_by_name_key:
                        org_eid_by_name_key[_nk_cand] = org_eid

                verified_status = compute_report_verified_status(sr)
                for idx_m, (pid_m, mstatus, cand_nm) in enumerate(pol_matches):
                    pol_eid = pid_to_eid[pid_m]
                    lk = (org_eid, pol_eid, norm_fy)
                    prev = pol_link_rows.get(lk)
                    is_prim = 1 if idx_m == 0 else 0
                    if prev is None:
                        pol_link_rows[lk] = (org_eid, pol_eid, norm_fy, is_prim, mstatus, verified_status, cand_nm, src_pdf, org_src_pdf)
                    else:
                        pol_link_rows[lk] = (
                            org_eid,
                            pol_eid,
                            norm_fy,
                            max(prev[3], is_prim),
                            prev[4] or mstatus,
                            verified_status,
                            prev[6] or cand_nm,
                            prev[7] or src_pdf,
                            prev[8] or org_src_pdf,
                        )
                if not hq_party and not pol_matches:
                    if tier1_non_inc is not None:
                        _register_non_incumbent(
                            tier1_non_inc[0],
                            tier1_non_inc[1],
                            tier1_non_inc[2],
                            org_eid_in=org_eid,
                            norm_fy_in=norm_fy,
                            verified_status_in=verified_status,
                            is_diet_org_in=bool(is_diet_org),
                            org_pref_code_in=pref_code,
                            src_pdf_in=src_pdf,
                            org_src_pdf_in=org_src_pdf,
                        )
                    elif (is_diet_org or is_fm_org) and cov:
                        if is_diet_org and str(cov.get("diet_candidate_name") or "").strip():
                            cand_nm_t2 = str(cov.get("diet_candidate_name") or "")
                            cand_off_t2 = str(cov.get("diet_public_office") or "")
                        else:
                            cand_nm_t2 = str(cov.get("fund_mgmt_notifier_name") or "")
                            cand_off_t2 = str(cov.get("fund_mgmt_public_office") or "")
                        valid_t2 = validate_cover_non_incumbent_person(
                            cand_nm_t2,
                            cand_off_t2,
                            org_name=org_name,
                            rep_name=rep_name,
                            is_diet_org=bool(is_diet_org),
                            is_fund_mgmt_org=bool(is_fm_org),
                        )
                        if valid_t2:
                            _register_non_incumbent(
                                valid_t2,
                                cand_off_t2,
                                "cover_non_incumbent_verified",
                                org_eid_in=org_eid,
                                norm_fy_in=norm_fy,
                                verified_status_in=verified_status,
                                is_diet_org_in=bool(is_diet_org),
                                org_pref_code_in=pref_code,
                                src_pdf_in=src_pdf,
                                org_src_pdf_in=org_src_pdf,
                            )

                # Party link + HQ flag
                if hq_party and hq_party in party_eid_by_name:
                    party_eid = party_eid_by_name[hq_party]
                    if (org_eid, party_eid) not in party_link_rows or org_cat == "政党":
                        party_link_rows[(org_eid, party_eid)] = (org_eid, party_eid, 1, "headquarters_exact", 1.0, f"hq:{org_name}", 1)
                    stats["hq_links"] += 1
                else:
                    p_cat, kw_cat = pfdb.infer_party_from_text(org_cat)
                    if p_cat and p_cat in party_eid_by_name:
                        party_eid = party_eid_by_name[p_cat]
                        party_link_rows.setdefault((org_eid, party_eid), (org_eid, party_eid, 0, "org_category", 0.90, f"org_category:{kw_cat}", 0))
                    else:
                        p_nm, kw_nm = pfdb.infer_party_from_text(org_name)
                        if p_nm and p_nm in party_eid_by_name:
                            party_eid = party_eid_by_name[p_nm]
                            party_link_rows.setdefault((org_eid, party_eid), (org_eid, party_eid, 0, "org_name_match", 0.85, f"org_name:{kw_nm}", 0))

                fn_a = strip_benchmark_suffix_filename(src_pdf)
                fn_b = strip_benchmark_suffix_filename(org_src_pdf)
                ov_match = (
                    seijishikin_overrides_map.get((norm_fy, f"uid:{uid}"))
                    or seijishikin_overrides_map.get((norm_fy, fn_a))
                    or seijishikin_overrides_map.get((norm_fy, fn_b))
                    or seijishikin_overrides_map.get(("", f"uid:{uid}"))
                    or seijishikin_overrides_map.get(("", fn_a))
                    or seijishikin_overrides_map.get(("", fn_b))
                )
                f02_bd = f02_breakdown_by_uid.get(uid)
                if f02_bd or ov_match is not None:
                    sr = dict(sr)
                    if f02_bd:
                        for k_bd, v_bd in f02_bd.items():
                            if k_bd != "report_uid" and k_bd not in sr:
                                sr[k_bd] = v_bd
                if ov_match is not None:
                    se_flag = bool(ov_match.get("source_error"))
                    se_note = str(ov_match.get("source_error_note") or "").strip() if se_flag else None
                    for ov_k, ov_v in ov_match.items():
                        if ov_k in ("source_error", "source_error_note"):
                            continue
                        sr[ov_k] = ov_v
                    sr["verified_status"] = "source_error" if se_flag else "manual_verified"
                    sr["source_error_note"] = se_note
                    verified_status = sr["verified_status"]
                    stats["overrides_applied"] += 1

                eligible_items.append((uid, sr, org_eid, org_name, pref_code, norm_fy, pdf_url, local_pdf, src_pdf))

            # Finalize & insert non-incumbent politicians (single-party inheritance only)
            if non_incumbent_pols:
                parties_by_org: Dict[str, Set[str]] = defaultdict(set)
                for (o_eid_p, p_eid_p) in party_link_rows:
                    p_nm_p = party_name_by_eid_init.get(p_eid_p, "")
                    if p_nm_p and p_nm_p not in ("無所属", "その他"):
                        parties_by_org[o_eid_p].add(p_nm_p)
                ni_upsert_rows: List[Tuple[Any, ...]] = []
                for rec in non_incumbent_pols.values():
                    pol_parties: Set[str] = set()
                    for oe in rec["org_eids"]:
                        pol_parties.update(parties_by_org.get(oe, ()))
                    single_party = next(iter(pol_parties)) if len(pol_parties) == 1 else ""
                    ni_upsert_rows.append(
                        (
                            rec["entity_id"],
                            "",
                            rec["name"],
                            "",
                            rec["office_type"],
                            rec["politician_category"],
                            rec["incumbency_status"],
                            rec["house"],
                            "",
                            single_party,
                            rec["pref_code"],
                            None,
                            "",
                            "",
                        )
                    )
                conn.executemany(
                    """
                    INSERT INTO core_politicians(
                        entity_id, diet_member_id, name, furigana, office_type,
                        politician_category, incumbency_status, house,
                        constituency, party, pref_code, elections, gender, profile_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entity_id) DO UPDATE SET
                        name = excluded.name,
                        office_type = excluded.office_type,
                        politician_category = excluded.politician_category,
                        incumbency_status = excluded.incumbency_status,
                        house = excluded.house,
                        party = excluded.party,
                        pref_code = excluded.pref_code
                    """,
                    ni_upsert_rows,
                )
                stats["politicians_non_incumbent"] = len(ni_upsert_rows)
                stats["politicians"] += len(ni_upsert_rows)
                for dkey, o_eid_l, nfy_l, mst_l, vst_l, cnm_l, spdf_l, ospdf_l in non_incumbent_pending_links:
                    p_eid_l = non_incumbent_pols[dkey]["entity_id"]
                    lk = (o_eid_l, p_eid_l, nfy_l)
                    if lk not in pol_link_rows:
                        pol_link_rows[lk] = (o_eid_l, p_eid_l, nfy_l, 1, mst_l, vst_l, cnm_l, spdf_l, ospdf_l)
                sync_clusters_from_entities(conn)

            # Build per-org self-politician map for strict same-report personal donation/expense linking
            pol_name_by_eid: Dict[str, str] = {
                str(r[0]): norm_person_key(str(r[1] or ""))
                for r in conn.execute("SELECT entity_id, name FROM core_politicians").fetchall()
            }
            org_self_pol_map: Dict[Tuple[str, str], str] = {}
            for (o_eid_s, p_eid_s, _nfy_s) in pol_link_rows:
                pn_norm = pol_name_by_eid.get(p_eid_s, "")
                if len(pn_norm) >= 3:
                    org_self_pol_map.setdefault((o_eid_s, pn_norm), p_eid_s)

            # Insert organizations & links
            _insert_core_orgs_and_links(conn, org_map, pol_link_rows, party_link_rows, stats)

            # Build reports & income/expense detail rows in batched chunks
            report_rows_batch: List[Tuple[Any, ...]] = []
            income_rows_batch: List[Tuple[Any, ...]] = []
            expense_rows_batch: List[Tuple[Any, ...]] = []
            total_elig = len(eligible_items)

            def _resolve_pref_fast(raw_pref: str, raw_addr: str, hint_pref: str) -> str:
                if raw_pref:
                    return raw_pref
                if not raw_addr:
                    return "不明"
                return (
                    pfdb.normalize_prefecture_from_address(
                        raw_addr,
                        hint_prefecture=hint_pref,
                        address_resolver=active_addr_resolver,
                    )
                    or "不明"
                )

            for m_idx, (uid, sr, org_eid, org_name, pref_code, norm_fy, pdf_url, local_pdf, rep_src_pdf) in enumerate(eligible_items, start=1):
                if progress_every > 0 and total_elig >= 200 and (m_idx % progress_every == 0 or m_idx == total_elig):
                    el = max(0.01, time.perf_counter() - t0)
                    eta = ((total_elig - m_idx) / (m_idx / el)) if m_idx > 0 else 0.0
                    print(
                        f"[CORE_ETL] {m_idx:,}/{total_elig:,} ({m_idx * 100.0 / total_elig:.1f}%) "
                        f"inc={stats['income_lines']:,} exp={stats['expense_lines']:,} "
                        f"alloc={stats['counterparty_entities_allocated']:,} elapsed={el:.1f}s eta={eta:.1f}s",
                        flush=True,
                    )

                src_pdf = rep_src_pdf or f"{org_name}.pdf"
                org_src_pdf = pfdb.extract_org_pdf_filename(pdf_url, local_pdf) or src_pdf
                fy_label = keys.fiscal_year_label(norm_fy)
                report_pref_name = pref_name_by_code.get(pref_code, "")
                verified_status = compute_report_verified_status(sr)
                if str(sr.get("verified_status") or "") in ("manual_verified", "source_error"):
                    verified_status = str(sr["verified_status"])

                # --- Income lines ---
                income_candidates: List[Tuple[int, Dict[str, Any], str, str, str, str, str, str, str, str, int, str]] = []
                for r7 in f07_by_uid.get(uid, ()):
                    raw_nm = str(r7.get("donor_name_raw") or "").strip()
                    cl_nm = str(r7.get("cleaned_name") or raw_nm).strip()
                    raw_eid = str(r7.get("entity_id") or "").strip()
                    res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if raw_eid else ""
                    dtype = infer_donor_type(r7.get("donor_category"), res_eid, cl_nm or raw_nm)
                    income_candidates.append(
                        (
                            7, r7, dtype, dtype, raw_nm, cl_nm,
                            str(r7.get("cleaned_address") or r7.get("address_raw") or "").strip(),
                            str(r7.get("prefecture") or "").strip(),
                            str(r7.get("cleaned_occupation") or r7.get("occupation_raw") or "").strip(),
                            str(r7.get("date_str") or r7.get("date_iso") or "").strip(),
                            int(r7["amount"]), res_eid,
                        )
                    )
                for r5 in f05_by_uid.get(uid, ()):
                    raw_nm = str(r5.get("grantor_name_raw") or "").strip()
                    cl_nm = str(r5.get("cleaned_name") or raw_nm).strip()
                    raw_eid = str(r5.get("entity_id") or "").strip()
                    res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if raw_eid else ""
                    income_candidates.append(
                        (
                            5, r5, "政治団体", "交付金", raw_nm, cl_nm,
                            str(r5.get("cleaned_address") or r5.get("office_address_raw") or "").strip(),
                            str(r5.get("prefecture") or "").strip(),
                            "",
                            str(r5.get("date_str") or r5.get("date_iso") or "").strip(),
                            int(r5["amount"]), res_eid,
                        )
                    )
                for p_form_no, p_map, cat_col, name_col, dstr_col, diso_col, p_cat_label in (
                    (11, f11_by_uid, "payer_category", "payer_name_raw", "date_str", "date_iso", "政治資金パーティー対価"),
                    (12, f12_by_uid, "mediator_category", "mediator_name_raw", "provided_date_str", "provided_date_iso", "政治資金パーティー対価（あっせん）"),
                ):
                    for pr in p_map.get(uid, ()):
                        stat_cat = str(pr.get(cat_col) or "").strip()
                        if stat_cat not in ("個人", "法人その他の団体", "政治団体"):
                            continue
                        raw_nm = str(pr.get(name_col) or "").strip()
                        cl_nm = str(pr.get("cleaned_name") or raw_nm).strip()
                        raw_eid = str(pr.get("entity_id") or "").strip()
                        res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if raw_eid else ""
                        dtype = infer_donor_type(stat_cat, res_eid, cl_nm or raw_nm)
                        income_candidates.append(
                            (
                                p_form_no, pr, dtype, p_cat_label, raw_nm, cl_nm,
                                str(pr.get("cleaned_address") or pr.get("address_raw") or "").strip(),
                                str(pr.get("prefecture") or "").strip(),
                                str(pr.get("cleaned_occupation") or pr.get("occupation_raw") or "").strip(),
                                str(pr.get(dstr_col) or pr.get(diso_col) or "").strip(),
                                int(pr["amount"]), res_eid,
                            )
                        )

                def _is_impossible_detail_amt(amt_v: int, rep_cap_v: int) -> bool:
                    if amt_v >= 10_000_000_000 and (rep_cap_v <= 0 or amt_v > rep_cap_v):
                        return True
                    if rep_cap_v > 0 and amt_v > rep_cap_v and amt_v >= 100_000_000:
                        return True
                    if pref_code != "00" and rep_cap_v <= 0 and amt_v >= 300_000_000:
                        return True
                    return False

                rep_inc_cap = int(sr.get("income_current_year") or 0)
                rep_exp_cap = int(sr.get("total_expense") or 0)
                prev_inc_by_form: Dict[Tuple[int, str], Tuple[str, str, str, str, str, str]] = {}
                prev_occ_by_form_page: Dict[Tuple[int, str, int], str] = {}

                # Pre-index unique non-ditto (form_no, page_no, norm_addr) -> candidate info for row_index=0 ditto fallback
                _inc_addr_buckets: Dict[Tuple[int, int, str], Dict[str, Tuple[str, str, str, str, str, str]]] = {}
                for f_no_c, rr_c, dt_c, _, _, bn_c, ra_c, pf_c, oc_c, _, _, re_c in income_candidates:
                    p_no_c = int(rr_c["page_no"]) if rr_c.get("page_no") is not None else -1
                    ak_c = _norm_ditto_addr_key(ra_c)
                    bn_clean = _strip_trailing_checkmark_no(_strip_attached_ditto_noise(bn_c))
                    if p_no_c >= 0 and len(ak_c) >= 5 and bn_clean and not _is_ditto_token(bn_clean) and not _is_subtotal_leak_name(bn_clean) and not _is_generic_unknown_name(bn_clean):
                        b_map = _inc_addr_buckets.setdefault((f_no_c, p_no_c, ak_c), {})
                        b_map.setdefault(bn_clean, (bn_clean, ra_c, pf_c, re_c, dt_c, oc_c))
                inc_same_page_unique_addr: Dict[Tuple[int, int, str], Tuple[str, str, str, str, str, str]] = {
                    k: next(iter(v.values())) for k, v in _inc_addr_buckets.items() if len(v) == 1
                }

                for form_no, raw_row, dtype_in, cat_in, raw_nm, base_nm, raw_addr, pref_in, occ_in, date_in, amt, raw_eid in income_candidates:
                    if _is_impossible_detail_amt(int(amt), rep_inc_cap):
                        stats["impossible_detail_lines_skipped"] += 1
                        continue
                    eff_base_nm = _strip_trailing_checkmark_no(_strip_attached_ditto_noise(base_nm))
                    eff_raw_addr = raw_addr
                    eff_pref_in = pref_in
                    eff_raw_eid = raw_eid
                    eff_dtype_in = dtype_in
                    occ_eff = occ_in
                    p_no_cur = int(raw_row["page_no"]) if raw_row.get("page_no") is not None else -1
                    inc_prev_key = (form_no, dtype_in if form_no == 7 else "")
                    if _is_subtotal_leak_name(eff_base_nm):
                        stats["impossible_detail_lines_skipped"] += 1
                        continue
                    if _is_ditto_token(eff_base_nm):
                        prev_i = prev_inc_by_form.get(inc_prev_key)
                        if prev_i is None and form_no == 7 and (not dtype_in or dtype_in == "不明"):
                            prev_i = prev_inc_by_form.get((form_no, ""))
                        if prev_i is None:
                            ak_cur = _norm_ditto_addr_key(raw_addr)
                            if p_no_cur >= 0 and len(ak_cur) >= 5:
                                prev_i = inc_same_page_unique_addr.get((form_no, p_no_cur, ak_cur))
                        if prev_i is not None:
                            eff_base_nm, eff_raw_addr, eff_pref_in, eff_raw_eid, eff_dtype_in, prev_occ = prev_i
                            if (not occ_eff or _is_ditto_token(occ_eff)) and prev_occ and not _is_ditto_token(prev_occ):
                                occ_eff = prev_occ
                        else:
                            eff_base_nm = ""
                            eff_raw_eid = ""
                    if _is_ditto_token(occ_eff):
                        inherited_occ = ""
                        if p_no_cur >= 0:
                            inherited_occ = prev_occ_by_form_page.get((form_no, dtype_in if form_no == 7 else "", p_no_cur), "")
                            if not inherited_occ and form_no == 7:
                                inherited_occ = prev_occ_by_form_page.get((form_no, "", p_no_cur), "")
                        occ_eff = inherited_occ
                    line_uid = keys.make_line_uid(uid, form_no, int(raw_row["id"]))
                    file_id = int(raw_row["file_id"]) if raw_row.get("file_id") is not None else None
                    eff_base_nm = _strip_trailing_checkmark_no(eff_base_nm)
                    donor_name = dnn.normalize_org_or_corp_name(eff_base_nm, donor_type=eff_dtype_in) or eff_base_nm
                    donor_name = _strip_trailing_checkmark_no(donor_name)
                    dtype_eff = eff_dtype_in
                    ov_donor = donor_override_resolver.resolve_with_meta(
                        raw_nm or eff_base_nm,
                        donor_type=dtype_eff,
                        recipient_org_name=org_name,
                        recipient_pref_code=pref_code,
                        source_pdf_name=strip_benchmark_suffix_filename(src_pdf) or src_pdf,
                    )
                    if ov_donor.get("resolution_method") == "override" and ov_donor.get("donor_name"):
                        donor_name = str(ov_donor["donor_name"]).strip()
                        if ov_donor.get("donor_type"):
                            dtype_eff = str(ov_donor["donor_type"]).strip()
                        stats["donor_overrides_applied"] += 1

                    pref = _resolve_pref_fast(eff_pref_in, eff_raw_addr, report_pref_name)
                    if _is_generic_unknown_name(donor_name) or _is_non_entity_reference_name(donor_name):
                        is_other = 1
                        donor_name = f"その他の{cat_in}（相手先不明）"
                        dtype = "その他集約"
                        occ_raw_clean = ""
                        occ_cat = "不明"
                        donor_eid = ""
                        stats["synthetic_unknown_aggregates"] += 1
                    else:
                        is_other = 0
                        dtype = infer_donor_type(dtype_eff, eff_raw_eid, donor_name)
                        # Drop 206: never classify explicit non-political corps/associations or U-reclassified entities as 政治団体
                        eff_inc_meta = entity_idx.ent_meta.get(eff_raw_eid) if eff_raw_eid else None
                        if form_no != 5 and dtype == "政治団体" and (
                            (eff_inc_meta is not None and eff_inc_meta[0] in ("unidentified_corp", "corporation"))
                            or _is_explicit_non_political_corp_name(donor_name)
                        ):
                            dtype = "法人その他の団体"
                            if eff_raw_eid.startswith("D"):
                                eff_raw_eid = ""
                        occ_raw_clean = occ_eff if dtype == "個人" else ""
                        occ_cat = pfdb.normalize_occupation(occ_raw_clean, dtype)
                        self_pol_eid = org_self_pol_map.get((org_eid, norm_person_key(donor_name))) if dtype == "個人" else None
                        if self_pol_eid:
                            donor_eid = self_pol_eid
                            stats["self_politician_lines_linked"] += 1
                        else:
                            had_valid = bool(eff_raw_eid and is_valid_entity_id(eff_raw_eid) and eff_raw_eid in entity_idx.known_eids)
                            eclass = _infer_counterparty_entity_class(dtype, donor_name)
                            donor_eid = entity_idx.ensure_counterparty(
                                raw_eid=eff_raw_eid,
                                alias_map=alias_cache,
                                entity_type_hint=eclass,
                                name=donor_name,
                                prefecture=pref,
                                address=eff_raw_addr,
                                occupation=occ_raw_clean,
                                pref_code="00",
                            )
                            if not had_valid:
                                stats["counterparty_entities_allocated"] += 1
                        prev_inc_by_form[inc_prev_key] = (donor_name, eff_raw_addr, pref, donor_eid, dtype, occ_raw_clean)
                        if dtype == "個人" and occ_raw_clean and not _is_ditto_token(occ_raw_clean) and p_no_cur >= 0:
                            prev_occ_by_form_page[(form_no, dtype_in if form_no == 7 else "", p_no_cur)] = occ_raw_clean
                            if form_no == 7:
                                prev_occ_by_form_page[(form_no, "", p_no_cur)] = occ_raw_clean

                    tx_date = pfdb.normalize_and_validate_date(date_in)
                    off_addr = eff_raw_addr if (not is_other and dtype != "個人") else ""
                    income_rows_batch.append(
                        (
                            line_uid,
                            uid,
                            file_id,
                            form_no,
                            donor_eid,
                            dtype,
                            cat_in,
                            donor_name,
                            eff_raw_addr,
                            off_addr,
                            pref,
                            occ_raw_clean,
                            occ_cat,
                            amt,
                            tx_date,
                            is_other,
                            src_pdf,
                            org_src_pdf,
                        )
                    )
                    stats["income_lines"] += 1

                # --- Expense lines + other_aggregate complement ---
                cat_emitted: Dict[str, int] = {}
                grant_itemized_sum = 0
                grant_other_sum = 0
                agg_seq = 0
                prev_exp_by_form: Dict[int, Tuple[str, str, str, str]] = {}

                # Pre-index unique non-ditto (form_no, page_no, norm_addr) -> candidate info for expense row_index=0 ditto fallback
                _exp_addr_buckets: Dict[Tuple[int, int, str], Dict[str, Tuple[str, str, str, str]]] = {}
                for e_fno, e_rows, e_ncol, e_acol in (
                    (14, f14_by_uid.get(uid, ()), "payee_name_raw", "address_raw"),
                    (15, f15_by_uid.get(uid, ()), "payee_name_raw", "address_raw"),
                    (16, f16_by_uid.get(uid, ()), "recipient_name_raw", "office_address_raw"),
                ):
                    for er in e_rows:
                        if e_fno in (14, 15) and er.get("row_kind") == "other_aggregate":
                            continue
                        p_no_e = int(er["page_no"]) if er.get("page_no") is not None else -1
                        ra_e = str(er.get("cleaned_address") or er.get(e_acol) or "").strip()
                        ak_e = _norm_ditto_addr_key(ra_e)
                        bn_e = _strip_attached_ditto_noise(str(er.get("cleaned_name") or er.get(e_ncol) or ""))
                        if p_no_e >= 0 and len(ak_e) >= 5 and bn_e and not _is_ditto_token(bn_e) and not _is_subtotal_leak_name(bn_e) and not _is_generic_unknown_name(bn_e):
                            re_e = resolve_entity_id_cached(str(er.get("entity_id") or "").strip(), alias_cache) if er.get("entity_id") else ""
                            b_map = _exp_addr_buckets.setdefault((e_fno, p_no_e, ak_e), {})
                            b_map.setdefault(bn_e, (bn_e, ra_e, str(er.get("prefecture") or "").strip(), re_e))
                exp_same_page_unique_addr: Dict[Tuple[int, int, str], Tuple[str, str, str, str]] = {
                    k: next(iter(v.values())) for k, v in _exp_addr_buckets.items() if len(v) == 1
                }

                def _append_expense(
                    *,
                    line_uid: str,
                    file_id: Optional[int],
                    form_no: int,
                    exp_group: str,
                    cat: str,
                    sub_cat: str,
                    purpose: str,
                    base_payee: str,
                    raw_addr: str,
                    pref_in: str,
                    date_in: str,
                    amount: int,
                    is_other: bool,
                    raw_eid: str,
                    page_no: int = -1,
                ) -> None:
                    nonlocal grant_itemized_sum, grant_other_sum
                    if amount <= 0:
                        return
                    if form_no in (13, 14, 15, 16) and _is_impossible_detail_amt(int(amount), rep_exp_cap):
                        stats["impossible_detail_lines_skipped"] += 1
                        return

                    eff_other = is_other
                    b_payee = _strip_attached_ditto_noise(base_payee) if not eff_other else base_payee
                    eff_addr = raw_addr
                    eff_pref_in = pref_in
                    eff_raw_eid = raw_eid
                    if not eff_other:
                        if _is_subtotal_leak_name(b_payee):
                            stats["impossible_detail_lines_skipped"] += 1
                            return
                        if _is_ditto_token(b_payee):
                            prev_e = prev_exp_by_form.get(form_no)
                            if prev_e is None and page_no >= 0:
                                ak_cur = _norm_ditto_addr_key(raw_addr)
                                if len(ak_cur) >= 5:
                                    prev_e = exp_same_page_unique_addr.get((form_no, page_no, ak_cur))
                            if prev_e is not None:
                                b_payee, eff_addr, eff_pref_in, eff_raw_eid = prev_e
                            else:
                                eff_other = True
                                b_payee = f"その他の{cat}（相手先不明）"
                                stats["synthetic_unknown_aggregates"] += 1
                        elif _is_generic_unknown_name(b_payee) or _is_non_entity_reference_name(b_payee):
                            eff_other = True
                            b_payee = f"その他の{cat}（相手先不明）"
                            stats["synthetic_unknown_aggregates"] += 1

                    rec_org_eid = ""
                    if not eff_other:
                        _nk_b1 = pfdb.norm_org_lookup_key(b_payee)
                        _nk_b2 = pfdb.norm_org_lookup_key(dnn.normalize_org_or_corp_name(b_payee, "政治団体"))
                        _cand_eids: List[str] = []
                        for _nkb in (_nk_b1, _nk_b2):
                            for _ce in org_eids_by_name_key.get(_nkb, ()):
                                if _ce not in _cand_eids:
                                    _cand_eids.append(_ce)
                        exact_org_eid = org_eid_by_name_key.get(_nk_b1) or org_eid_by_name_key.get(_nk_b2) or ""
                        if _cand_eids:
                            if eff_raw_eid and eff_raw_eid in _cand_eids:
                                rec_org_eid = eff_raw_eid
                            else:
                                _addr_pref_code = _PREF_NAME_TO_CODE.get(_resolve_pref_fast(eff_pref_in, eff_addr, ""), "")
                                _pref_cands = (
                                    [
                                        _ce for _ce in _cand_eids
                                        if _ce in org_map and str(org_map[_ce][8] or "00").zfill(2) == _addr_pref_code
                                    ]
                                    if _addr_pref_code and _addr_pref_code != "00"
                                    else []
                                )
                                _hq_cands = [
                                    _ce for _ce in _cand_eids
                                    if _ce in org_map and str(org_map[_ce][8] or "00").zfill(2) == "00"
                                ]
                                if len(_pref_cands) == 1:
                                    chosen_org_eid = _pref_cands[0]
                                elif _hq_cands:
                                    chosen_org_eid = _hq_cands[0]
                                else:
                                    chosen_org_eid = exact_org_eid or _cand_eids[0]
                                rec_org_eid = chosen_org_eid
                                if eff_raw_eid and eff_raw_eid != chosen_org_eid:
                                    entity_idx.stale_collisions_rejected += 1
                                    eff_raw_eid = ""
                        elif (
                            eff_raw_eid
                            and eff_raw_eid in org_eids_active
                            and entity_idx.is_compatible_existing_entity(eff_raw_eid, "political_org", b_payee)
                        ):
                            rec_org_eid = eff_raw_eid
                        else:
                            if eff_raw_eid and eff_raw_eid in org_eids_active:
                                entity_idx.stale_collisions_rejected += 1
                                eff_raw_eid = ""
                            rec_org_eid = ""

                    if eff_other:
                        rec_type = "その他集約"
                        payee_name = b_payee
                        pref_val = ""
                        off_addr = ""
                        tx_date = ""
                        payee_eid = ""
                    else:
                        b_payee = _strip_trailing_checkmark_no(b_payee)
                        # Drop 206: prevent D-prefix pull-back of non-political corps / unidentified_corp entities
                        eff_exp_meta = entity_idx.ent_meta.get(eff_raw_eid) if eff_raw_eid else None
                        is_non_pol_exp = (
                            not rec_org_eid
                            and (
                                (eff_exp_meta is not None and eff_exp_meta[0] in ("unidentified_corp", "corporation"))
                                or _is_explicit_non_political_corp_name(b_payee)
                            )
                        )
                        if is_non_pol_exp:
                            rec_type = "法人その他の団体"
                            if eff_raw_eid.startswith("D"):
                                eff_raw_eid = ""
                        else:
                            rec_type = "政治団体" if rec_org_eid else pfdb.infer_recipient_type(
                                b_payee, is_other_aggregate=False, matched_org_id=None
                            )
                            if eff_raw_eid and rec_type in ("不明", "個人"):
                                if eff_raw_eid.startswith("D") and (eff_exp_meta is None or eff_exp_meta[0] == "political_org"):
                                    rec_type = "政治団体"
                                elif eff_raw_eid.startswith("U") or (len(eff_raw_eid) == 13 and eff_raw_eid.isdigit()):
                                    rec_type = "法人その他の団体"

                        payee_name = (
                            dnn.normalize_org_or_corp_name(b_payee, rec_type) or b_payee
                            if rec_type in ("法人その他の団体", "政治団体")
                            else b_payee
                        )
                        pref_val = _resolve_pref_fast(eff_pref_in, eff_addr, report_pref_name)
                        off_addr = eff_addr if rec_type in ("法人その他の団体", "政治団体") else ""
                        tx_date = pfdb.normalize_and_validate_date(date_in)

                        if rec_org_eid:
                            payee_eid = rec_org_eid
                        else:
                            self_pol_exp = org_self_pol_map.get((org_eid, norm_person_key(payee_name))) if rec_type == "個人" else None
                            if self_pol_exp:
                                payee_eid = self_pol_exp
                                stats["self_politician_lines_linked"] += 1
                            else:
                                had_valid = bool(eff_raw_eid and is_valid_entity_id(eff_raw_eid) and eff_raw_eid in entity_idx.known_eids)
                                eclass = _infer_counterparty_entity_class(rec_type, payee_name)
                                payee_eid = entity_idx.ensure_counterparty(
                                    raw_eid=eff_raw_eid,
                                    alias_map=alias_cache,
                                    entity_type_hint=eclass,
                                    name=payee_name,
                                    prefecture=pref_val,
                                    address=eff_addr,
                                    occupation="",
                                    pref_code="00",
                                )
                                if not had_valid:
                                    stats["counterparty_entities_allocated"] += 1
                        prev_exp_by_form[form_no] = (payee_name, eff_addr, pref_val, payee_eid)

                    expense_rows_batch.append(
                        (
                            line_uid,
                            uid,
                            file_id,
                            form_no,
                            exp_group,
                            cat,
                            sub_cat or cat,
                            purpose,
                            payee_name,
                            "" if eff_other else eff_addr,
                            off_addr,
                            pref_val,
                            rec_type,
                            rec_org_eid,
                            payee_eid,
                            1 if eff_other else 0,
                            amount,
                            tx_date,
                            src_pdf,
                            org_src_pdf,
                        )
                    )
                    cat_emitted[cat] = cat_emitted.get(cat, 0) + amount
                    if cat == "寄附・交付金":
                        if eff_other:
                            grant_other_sum += amount
                        else:
                            grant_itemized_sum += amount
                    stats["expense_lines"] += 1
                    if eff_other:
                        stats["expense_other_aggregates"] += 1

                for r14 in f14_by_uid.get(uid, ()):
                    cat14 = normalize_expense_category("経常経費", r14.get("item_category"))
                    is_oth = r14.get("row_kind") == "other_aggregate"
                    raw_eid = str(r14.get("entity_id") or "").strip()
                    res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if (raw_eid and not is_oth) else ""
                    _append_expense(
                        line_uid=keys.make_line_uid(uid, 14, int(r14["id"])),
                        file_id=int(r14["file_id"]) if r14.get("file_id") is not None else None,
                        form_no=14,
                        exp_group="経常経費",
                        cat=cat14,
                        sub_cat=cat14,
                        purpose=str(r14.get("purpose_raw") or f"その他の{cat14}"),
                        base_payee=f"その他の{cat14}（明細記載基準未満）" if is_oth else str(r14.get("cleaned_name") or r14.get("payee_name_raw") or ""),
                        raw_addr="" if is_oth else str(r14.get("cleaned_address") or r14.get("address_raw") or "").strip(),
                        pref_in="" if is_oth else str(r14.get("prefecture") or "").strip(),
                        date_in="" if is_oth else str(r14.get("date_str") or r14.get("date_iso") or "").strip(),
                        amount=int(r14["amount"]),
                        is_other=is_oth,
                        raw_eid=res_eid,
                        page_no=int(r14["page_no"]) if r14.get("page_no") is not None else -1,
                    )

                for r15 in f15_by_uid.get(uid, ()):
                    cat15 = normalize_expense_category("政治活動費", r15.get("item_category"))
                    sub15 = str(r15.get("sub_category") or cat15)
                    is_oth = r15.get("row_kind") == "other_aggregate"
                    raw_eid = str(r15.get("entity_id") or "").strip()
                    res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if (raw_eid and not is_oth) else ""
                    _append_expense(
                        line_uid=keys.make_line_uid(uid, 15, int(r15["id"])),
                        file_id=int(r15["file_id"]) if r15.get("file_id") is not None else None,
                        form_no=15,
                        exp_group="政治活動費",
                        cat=cat15,
                        sub_cat=sub15,
                        purpose=str(r15.get("purpose_raw") or f"その他の{cat15}"),
                        base_payee=f"その他の{cat15}（明細記載基準未満）" if is_oth else str(r15.get("cleaned_name") or r15.get("payee_name_raw") or ""),
                        raw_addr="" if is_oth else str(r15.get("cleaned_address") or r15.get("address_raw") or "").strip(),
                        pref_in="" if is_oth else str(r15.get("prefecture") or "").strip(),
                        date_in="" if is_oth else str(r15.get("date_str") or r15.get("date_iso") or "").strip(),
                        amount=int(r15["amount"]),
                        is_other=is_oth,
                        raw_eid=res_eid,
                        page_no=int(r15["page_no"]) if r15.get("page_no") is not None else -1,
                    )

                for r16 in f16_by_uid.get(uid, ()):
                    raw_eid = str(r16.get("entity_id") or "").strip()
                    res_eid = resolve_entity_id_cached(raw_eid, alias_cache) if raw_eid else ""
                    _append_expense(
                        line_uid=keys.make_line_uid(uid, 16, int(r16["id"])),
                        file_id=int(r16["file_id"]) if r16.get("file_id") is not None else None,
                        form_no=16,
                        exp_group="政治活動費",
                        cat="寄附・交付金",
                        sub_cat=str(r16.get("expense_item_raw") or "交付金"),
                        purpose=str(r16.get("expense_item_raw") or "本部・支部交付金"),
                        base_payee=str(r16.get("cleaned_name") or r16.get("recipient_name_raw") or ""),
                        raw_addr=str(r16.get("cleaned_address") or r16.get("office_address_raw") or "").strip(),
                        pref_in=str(r16.get("prefecture") or "").strip(),
                        date_in=str(r16.get("date_str") or r16.get("date_iso") or "").strip(),
                        amount=int(r16["amount"]),
                        is_other=False,
                        raw_eid=res_eid,
                        page_no=int(r16["page_no"]) if r16.get("page_no") is not None else -1,
                    )

                summary_cat_targets: List[Tuple[str, str, Optional[int], bool]] = [
                    ("経常経費", "人件費", sr.get("exp_personnel"), True),
                    ("経常経費", "光熱水費", sr.get("exp_utility"), True),
                    ("経常経費", "備品・消耗品費", sr.get("exp_supplies"), False),
                    ("経常経費", "事務所費", sr.get("exp_office"), False),
                    ("政治活動費", "組織活動費", sr.get("exp_org_activity"), False),
                    ("政治活動費", "選挙関係費", sr.get("exp_election"), False),
                    ("政治活動費", "機関紙誌の発行その他の事業費", sr.get("exp_business_total"), False),
                    ("政治活動費", "調査研究費", sr.get("exp_research"), False),
                    ("政治活動費", "寄附・交付金", sr.get("exp_grants"), False),
                    ("政治活動費", "その他の経費", sr.get("exp_other"), False),
                ]
                ord_rem: Optional[int] = (
                    max(0, int(sr["ordinary_expense_total"]) - sum(cat_emitted.get(c, 0) for c in KEIJO_CATEGORIES))
                    if sr.get("ordinary_expense_total") is not None
                    else None
                )
                pol_rem: Optional[int] = (
                    max(0, int(sr["political_expense_total"]) - sum(cat_emitted.get(c, 0) for c in SEIJI_CATEGORIES))
                    if sr.get("political_expense_total") is not None
                    else None
                )
                grand_rem: Optional[int] = (
                    max(0, int(sr["total_expense"]) - sum(cat_emitted.values()))
                    if sr.get("total_expense") is not None
                    else None
                )
                for grp, cat, tgt_raw, no_itemization in summary_cat_targets:
                    if tgt_raw is None:
                        continue
                    diff = int(tgt_raw) - cat_emitted.get(cat, 0)
                    if grp == "経常経費" and ord_rem is not None:
                        diff = min(diff, ord_rem)
                    elif grp == "政治活動費" and pol_rem is not None:
                        diff = min(diff, pol_rem)
                    if grand_rem is not None:
                        diff = min(diff, grand_rem)
                    if diff > 0:
                        agg_seq += 1
                        lbl = f"{cat}（明細記載対象外）" if no_itemization and cat_emitted.get(cat, 0) == 0 else f"その他の{cat}（明細記載基準未満）"
                        _append_expense(
                            line_uid=f"{uid}-13-agg-{agg_seq}",
                            file_id=None,
                            form_no=13,
                            exp_group=grp,
                            cat=cat,
                            sub_cat=cat,
                            purpose=lbl,
                            base_payee=lbl,
                            raw_addr="",
                            pref_in="",
                            date_in="",
                            amount=diff,
                            is_other=True,
                            raw_eid="",
                        )
                        if grp == "経常経費" and ord_rem is not None:
                            ord_rem = max(0, ord_rem - diff)
                        elif grp == "政治活動費" and pol_rem is not None:
                            pol_rem = max(0, pol_rem - diff)
                        if grand_rem is not None:
                            grand_rem = max(0, grand_rem - diff)

                ord_sum_now = sum(cat_emitted.get(c, 0) for c in KEIJO_CATEGORIES)
                if sr.get("ordinary_expense_total") is not None and int(sr["ordinary_expense_total"]) > ord_sum_now:
                    agg_seq += 1
                    cat_ord = "人件費" if ord_sum_now == 0 else "事務所費"
                    _append_expense(
                        line_uid=f"{uid}-13-agg-{agg_seq}",
                        file_id=None,
                        form_no=13,
                        exp_group="経常経費",
                        cat=cat_ord,
                        sub_cat=cat_ord,
                        purpose="その他の経常経費（総括表差額集約）",
                        base_payee="その他の経常経費（総括表差額集約）",
                        raw_addr="",
                        pref_in="",
                        date_in="",
                        amount=int(sr["ordinary_expense_total"]) - ord_sum_now,
                        is_other=True,
                        raw_eid="",
                    )

                pol_sum_now = sum(cat_emitted.get(c, 0) for c in SEIJI_CATEGORIES)
                if sr.get("political_expense_total") is not None and int(sr["political_expense_total"]) > pol_sum_now:
                    agg_seq += 1
                    _append_expense(
                        line_uid=f"{uid}-13-agg-{agg_seq}",
                        file_id=None,
                        form_no=13,
                        exp_group="政治活動費",
                        cat="その他の経費",
                        sub_cat="その他の経費",
                        purpose="その他の政治活動費（総括表差額集約）",
                        base_payee="その他の政治活動費（総括表差額集約）",
                        raw_addr="",
                        pref_in="",
                        date_in="",
                        amount=int(sr["political_expense_total"]) - pol_sum_now,
                        is_other=True,
                        raw_eid="",
                    )

                all_exp_sum = sum(cat_emitted.values())
                grand_tgt = sr.get("total_expense")
                if grand_tgt is not None and int(grand_tgt) > all_exp_sum:
                    agg_seq += 1
                    sum_rem = int(grand_tgt) - all_exp_sum
                    _append_expense(
                        line_uid=f"{uid}-13-agg-{agg_seq}",
                        file_id=None,
                        form_no=13,
                        exp_group="政治活動費",
                        cat="その他の経費",
                        sub_cat="その他の経費",
                        purpose="その他の支出（総括表差額集約）",
                        base_payee="その他の支出（総括表差額集約）",
                        raw_addr="",
                        pref_in="",
                        date_in="",
                        amount=sum_rem,
                        is_other=True,
                        raw_eid="",
                    )
                    all_exp_sum += sum_rem

                g_tgt = int(sr["exp_grants"]) if sr.get("exp_grants") is not None else None
                g_tot_now = grant_itemized_sum + grant_other_sum
                if g_tgt == 0 and g_tot_now == 0:
                    g_status = "zero"
                elif g_tgt is not None and g_tot_now == g_tgt:
                    g_status = "exact"
                elif g_tgt is not None and g_tot_now > 0:
                    g_status = "partial"
                elif g_tgt is None and g_tot_now == 0:
                    g_status = None
                else:
                    g_status = "mismatch"

                if grand_tgt == 0 and all_exp_sum == 0:
                    e_status = "zero"
                elif grand_tgt is not None and all_exp_sum == int(grand_tgt):
                    e_status = "exact"
                elif grand_tgt is not None and all_exp_sum > 0:
                    e_status = "partial"
                else:
                    e_status = "pending" if all_exp_sum == 0 else "partial"

                report_rows_batch.append(
                    (
                        uid,
                        org_eid,
                        norm_fy,
                        fy_label,
                        int(sr["carry_over_prev"] or 0),
                        int(sr["income_current_year"] or 0),
                        int(sr["total_income"] or 0),
                        int(sr["total_expense"] or 0),
                        int(sr["carry_over_next"] or 0),
                        pdf_url,
                        local_pdf,
                        src_pdf,
                        org_src_pdf,
                        "parsed",
                        verified_status,
                        sr.get("source_error_note"),
                        None,
                        g_tgt,
                        grant_itemized_sum,
                        grant_other_sum,
                        g_status,
                        e_status,
                        int(sr["dues_amount"]) if sr.get("dues_amount") is not None else None,
                        int(sr["donation_individual"]) if sr.get("donation_individual") is not None else None,
                        int(sr["donation_corp"]) if sr.get("donation_corp") is not None else None,
                        int(sr["donation_political_org"]) if sr.get("donation_political_org") is not None else None,
                        int(sr["donation_anonymous"]) if sr.get("donation_anonymous") is not None else None,
                        int(sr["business_income_total"]) if sr.get("business_income_total") is not None else None,
                        int(sr["loan_income_total"]) if sr.get("loan_income_total") is not None else None,
                        int(sr["grant_income_total"]) if sr.get("grant_income_total") is not None else None,
                        int(sr["other_income_total"]) if sr.get("other_income_total") is not None else None,
                        int(sr["ordinary_expense_total"]) if sr.get("ordinary_expense_total") is not None else None,
                        int(sr["political_expense_total"]) if sr.get("political_expense_total") is not None else None,
                    )
                )
                stats["reports_synced"] += 1

                if len(income_rows_batch) >= 20000:
                    conn.executemany(
                        """
                        INSERT INTO core_income_lines(
                            line_uid, report_uid, file_id, form_no, donor_entity_id, donor_type, category,
                            payer_name, payer_address, office_address, payer_prefecture, payer_occupation,
                            occupation_category, amount, transaction_date, is_other_aggregate, source_pdf_name, org_source_pdf_name
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        income_rows_batch,
                    )
                    income_rows_batch.clear()
                if len(expense_rows_batch) >= 20000:
                    conn.executemany(
                        """
                        INSERT INTO core_expense_lines(
                            line_uid, report_uid, file_id, form_no, expense_group, category, sub_category,
                            purpose, payee_name, payee_address, office_address, payee_prefecture, recipient_type,
                            recipient_org_entity_id, payee_entity_id, is_other_aggregate, amount, transaction_date,
                            source_pdf_name, org_source_pdf_name
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        expense_rows_batch,
                    )
                    expense_rows_batch.clear()

            if report_rows_batch:
                conn.executemany(
                    """
                    INSERT INTO core_reports(
                        report_uid, org_entity_id, fiscal_year, fiscal_year_label, carry_over_prev,
                        income_current_year, total_income, total_expense, carry_over_next,
                        pdf_url, local_pdf_path, source_pdf_name, org_source_pdf_name, parse_status,
                        verified_status, source_error_note, page_used, grant_expense_total, grant_expense_itemized_total,
                        grant_expense_other_total, grant_reconcile_status, expense_reconcile_status,
                        dues_amount, donation_individual, donation_corp, donation_political_org,
                        donation_anonymous, business_income_total, loan_income_total,
                        grant_income_total, other_income_total, ordinary_expense_total,
                        political_expense_total
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    report_rows_batch,
                )
            if income_rows_batch:
                conn.executemany(
                    """
                    INSERT INTO core_income_lines(
                        line_uid, report_uid, file_id, form_no, donor_entity_id, donor_type, category,
                        payer_name, payer_address, office_address, payer_prefecture, payer_occupation,
                        occupation_category, amount, transaction_date, is_other_aggregate, source_pdf_name, org_source_pdf_name
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    income_rows_batch,
                )
            if expense_rows_batch:
                conn.executemany(
                    """
                    INSERT INTO core_expense_lines(
                        line_uid, report_uid, file_id, form_no, expense_group, category, sub_category,
                        purpose, payee_name, payee_address, office_address, payee_prefecture, recipient_type,
                        recipient_org_entity_id, payee_entity_id, is_other_aggregate, amount, transaction_date,
                        source_pdf_name, org_source_pdf_name
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    expense_rows_batch,
                )

            # Post-process canonical names, cluster reconciliations, and rebuild secondary indexes
            stats["stale_entity_id_collisions_rejected"] = entity_idx.stale_collisions_rejected
            _finalize_core_postprocess_and_indexes(
                conn,
                org_map=org_map,
                pending_org_merges=pending_org_merges,
                party_eid_by_name=party_eid_by_name,
                norm_fys=norm_fys,
                pre_entity_count=pre_entity_count,
                stats=stats,
            )

        if conn.in_transaction:
            _run_in_tx()
        else:
            with conn:
                _run_in_tx()

        stats["elapsed_sec"] = round(time.perf_counter() - t0, 2)
        return stats
    finally:
        conn.row_factory = old_row_factory
        if cache_resolver is not None:
            cache_resolver.close()


_OVERRIDE_REPORT_COLS: Tuple[str, ...] = (
    "carry_over_prev",
    "income_current_year",
    "total_income",
    "total_expense",
    "carry_over_next",
    "dues_amount",
    "donation_individual",
    "donation_corp",
    "donation_political_org",
    "donation_anonymous",
    "business_income_total",
    "loan_income_total",
    "grant_income_total",
    "other_income_total",
    "ordinary_expense_total",
    "political_expense_total",
)


def apply_overrides_fast(
    conn: sqlite3.Connection,
    fiscal_years: Sequence[str] = ("R7",),
    overrides_dir: Optional[str] = None,
    commit_batch_size: int = 50,
) -> Dict[str, Any]:
    """Fast-path override updater: differentially update core_reports summary columns without rebuilding detail lines."""
    t0 = time.perf_counter()
    norm_fys = sorted({keys.fiscal_year_code(fy) for fy in fiscal_years if str(fy or "").strip()})
    if not norm_fys:
        norm_fys = ["R7"]

    tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "core_reports" not in tables:
        raise RuntimeError("[FAIL-FAST] core_reports table does not exist in base.db; run full Stage 4 first.")

    old_row_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        ph = ",".join("?" for _ in norm_fys)
        col_sql = ", ".join(_OVERRIDE_REPORT_COLS)
        rows = conn.execute(
            f"""
            SELECT report_uid, org_entity_id, fiscal_year, source_pdf_name, org_source_pdf_name,
                   verified_status, source_error_note, {col_sql}
              FROM core_reports
             WHERE fiscal_year IN ({ph})
             ORDER BY report_uid
            """,
            norm_fys,
        ).fetchall()
        if not rows:
            raise RuntimeError(f"[FAIL-FAST] core_reports has 0 rows for fiscal_years={norm_fys}; run full Stage 4 first.")

        ov_map = load_seijishikin_overrides_map(overrides_dir)
        updates: List[Tuple[Any, ...]] = []
        overrides_matched = 0

        for r in rows:
            uid = int(r["report_uid"])
            norm_fy = str(r["fiscal_year"] or "R7")
            src_pdf = str(r["source_pdf_name"] or "")
            org_src_pdf = str(r["org_source_pdf_name"] or "")
            fn_a = strip_benchmark_suffix_filename(src_pdf)
            fn_b = strip_benchmark_suffix_filename(org_src_pdf)
            ov_match = (
                ov_map.get((norm_fy, f"uid:{uid}"))
                or ov_map.get((norm_fy, fn_a))
                or ov_map.get((norm_fy, fn_b))
                or ov_map.get(("", f"uid:{uid}"))
                or ov_map.get(("", fn_a))
                or ov_map.get(("", fn_b))
            )
            if ov_match is None:
                continue
            overrides_matched += 1

            se_flag = bool(ov_match.get("source_error"))
            target_vs = "source_error" if se_flag else "manual_verified"
            target_se_note = str(ov_match.get("source_error_note") or "").strip() if se_flag else None
            new_vals: List[Optional[int]] = []
            changed = (
                str(r["verified_status"] or "") != target_vs
                or (r["source_error_note"] or None) != target_se_note
            )
            for idx_c, col in enumerate(_OVERRIDE_REPORT_COLS):
                cur_raw = r[col]
                cur_val = int(cur_raw) if cur_raw is not None else None
                if col in ov_match:
                    ov_v = ov_match[col]
                    target_val = int(ov_v) if ov_v is not None else (0 if idx_c < 5 else None)
                else:
                    target_val = cur_val
                if target_val != cur_val:
                    changed = True
                new_vals.append(target_val)

            if changed:
                updates.append((*new_vals, target_vs, target_se_note, uid))

        set_clause = ", ".join(f"{c} = ?" for c in _OVERRIDE_REPORT_COLS) + ", verified_status = ?, source_error_note = ?"
        batch_sz = max(1, int(commit_batch_size))
        for start in range(0, len(updates), batch_sz):
            chunk = updates[start : start + batch_sz]
            with conn:
                conn.executemany(
                    f"UPDATE core_reports SET {set_clause} WHERE report_uid = ?",
                    chunk,
                )

        return {
            "mode": "overrides_only",
            "fiscal_years": norm_fys,
            "reports_checked": len(rows),
            "overrides_matched": overrides_matched,
            "reports_updated": len(updates),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    finally:
        conn.row_factory = old_row_factory


_TRANSFER_BOILERPLATE_TOKENS: Tuple[str, ...] = (
    "自由民主党", "立憲民主党", "公明党", "日本維新の会", "国民民主党", "日本共産党",
    "れいわ新選組", "社会民主党", "参政党", "日本保守党", "チームみらい",
    "総支部連合会", "支部連合会", "都道府県委員会", "地区委員会", "総支部", "支部",
    "政治連盟", "協議会", "ブロック", "プロック", "後援会", "選挙区", "比例区", "衆議院", "参議院", "本部",
)
_TRANSFER_ORG_KEYWORDS: Tuple[str, ...] = (
    "党", "会", "支部", "連盟", "連合", "本部", "委員", "協会", "研究所", "フォーラム", "クラブ", "事務所", "選挙区",
)
_TRANSFER_NON_ORDINAL_SUFFIXES: Tuple[str, ...] = (
    "支部連合会", "総支部連合会", "連合会", "本部",
)
_TRANSFER_REGIONAL_BLOCKS: Tuple[str, ...] = (
    "北陸信越", "北信越", "北海道", "北関東", "南関東", "東北", "東京", "東海", "近畿", "中国", "四国", "九州",
)


def _extract_distinguishing_org_stem(enh_key: str) -> str:
    s = enh_key
    for tok in _TRANSFER_BOILERPLATE_TOKENS:
        s = s.replace(tok, "")
    return s


def _extract_regional_blocks(enh_key: str) -> Set[str]:
    norm = enh_key.replace("プロック", "ブロック")
    found: Set[str] = set()
    if "ブロック" not in norm:
        return found
    for blk in _TRANSFER_REGIONAL_BLOCKS:
        if blk in norm:
            found.add("北信越" if blk == "北陸信越" else blk)
    return found


def _evaluate_transfer_name_safety(
    garbled_name: str,
    garbled_in_canon: bool,
    true_info: Dict[str, Any],
    muni_full: Set[str],
    *,
    strict_stem_match: bool = True,
) -> Tuple[str, float]:
    """Evaluate 7 deterministic safety guards before updating an inter-org counterparty name."""
    true_name = str(true_info.get("org_name") or "")
    # Guard 1: never overwrite a line already linked to a different submitted canonical org
    if garbled_in_canon:
        return ("REJECT_DIFF_SUBMITTED_ORG", 0.0)
    # Guard 2: corporate designator conflict
    if _NON_POL_CORP_BLOCK_RE.search(garbled_name) and not _NON_POL_CORP_BLOCK_RE.search(true_name):
        return ("REJECT_CORP_DESIGNATOR", 0.0)
    # Guard 3: representative / treasurer or bare Japanese personal name protection
    g_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", garbled_name or ""))
    rep_name = str(true_info.get("rep_name") or "")
    trs_name = str(true_info.get("trs_name") or "")
    if g_comp and g_comp in (rep_name, trs_name):
        return ("REJECT_PERSON_NAME", 0.0)
    if 2 <= len(g_comp) <= 5 and re.fullmatch(r"[\u4e00-\u9fff]+", g_comp):
        if not any(kw in g_comp for kw in _TRANSFER_ORG_KEYWORDS):
            return ("REJECT_PERSON_NAME", 0.0)

    g_enh = _reconcile_key_cached(garbled_name)
    t_enh = _reconcile_key_cached(true_name)
    if not g_enh or not t_enh:
        return ("REVIEW_AMBIGUOUS", 0.0)
    if g_enh == t_enh:
        return ("PASS_EXACT_ENH", 1.0)

    # Guard 4: explicit ordinal / house conflict
    g_nums = _extract_ordinal_numbers(g_enh)
    t_nums = _extract_ordinal_numbers(t_enh)
    if g_nums and t_nums and g_nums != t_nums:
        return ("REJECT_ORDINAL_CONFLICT", 0.0)
    if g_nums and not t_nums:
        return ("REJECT_ORDINAL_ONE_SIDED", 0.0)
    if t_nums and not g_nums and g_enh.endswith(_TRANSFER_NON_ORDINAL_SUFFIXES):
        return ("REJECT_ORDINAL_ONE_SIDED", 0.0)
    if ("衆" in g_enh and "参" in t_enh) or ("参" in g_enh and "衆" in t_enh):
        return ("REJECT_HOUSE_CONFLICT", 0.0)

    # Guard 5: prefecture / party / regional block / municipality conflict
    g_pref = _extract_pref47_name(g_enh)
    t_pref = _extract_pref47_name(t_enh)
    if g_pref and t_pref and g_pref != t_pref:
        return ("REJECT_PREF_CONFLICT", 0.0)
    g_party, _ = pfdb.infer_party_from_text(g_enh)
    t_party, _ = pfdb.infer_party_from_text(t_enh)
    if g_party and t_party and g_party != t_party:
        return ("REJECT_PARTY_CONFLICT", 0.0)
    g_blocks = _extract_regional_blocks(g_enh)
    t_blocks = _extract_regional_blocks(t_enh)
    if g_blocks and t_blocks and g_blocks != t_blocks:
        return ("REJECT_BLOCK_CONFLICT", 0.0)
    if muni_full:
        for m in re.finditer(r"([\u4e00-\u9fffァ-ヶー]{2,6}?)(市|区|町|村|郡)", g_enh):
            gm = m.group(1) + m.group(2)
            if gm in muni_full:
                gm_base = re.sub(r"[市区町村郡]$", "", gm)
                if gm not in t_enh and gm_base not in t_enh:
                    return ("REJECT_MUNI_CONFLICT", 0.0)

    if not strict_stem_match:
        return ("PASS_CLUSTER_COMPATIBLE", 1.0)

    # Guard 6: distinguishing stem-aware similarity (after removing party/branch boilerplate)
    g_stem = _extract_distinguishing_org_stem(g_enh)
    t_stem = _extract_distinguishing_org_stem(t_enh)
    if len(g_enh) >= 5 and (g_enh in t_enh or t_enh in g_enh):
        if not t_stem or (len(g_stem) >= 2 and (g_stem in t_stem or t_stem in g_stem)):
            return ("PASS_TRUNCATION_SUBSTR", 0.95)
    if g_stem and t_stem:
        stem_ratio = difflib.SequenceMatcher(None, g_stem, t_stem).ratio()
        stem_common = sum(1 for ch in set(g_stem) if ch in t_stem)
    else:
        stem_ratio = difflib.SequenceMatcher(None, g_enh, t_enh).ratio()
        stem_common = sum(1 for ch in set(g_enh) if ch in t_enh)
    full_ratio = difflib.SequenceMatcher(None, g_enh, t_enh).ratio()
    if stem_ratio >= 0.50 and stem_common >= 2 and full_ratio >= 0.60:
        return ("PASS_STEM_SIMILAR", round(stem_ratio, 3))
    # Truncated formal industry/union federation names (e.g. '全日本電機・電子・情報関連産' vs '電機連合政治活動委員会')
    _IND_STEMS = ("電機", "電力", "自動車", "情報", "基幹", "交通", "郵政", "繊維", "金属", "化学", "鉄鋼", "通信", "建設")
    _UNION_CLUE = re.compile(r"(?:連合|労組|労働|連盟|産)")
    if (
        _UNION_CLUE.search(g_enh)
        and _UNION_CLUE.search(t_enh)
        and any(tok in g_enh and tok in t_enh for tok in _IND_STEMS)
    ):
        return ("PASS_TRUNCATED_FEDERATION", 0.85)
    return ("REVIEW_AMBIGUOUS", round(stem_ratio, 3))


def reconcile_inter_org_transfers_by_date_amount(
    conn: sqlite3.Connection,
    *,
    fiscal_year: str = "R7",
    abr_common_db_path: Optional[str] = None,
    muni_full: Optional[Set[str]] = None,
    review_csv_path: Optional[str] = None,
) -> Dict[str, int]:
    """Deterministically resolve OCR-garbled inter-org transfer lines via strict 1-to-1 (date, amount) matching.

    Updates only passing line_uid rows (leaving shared ambiguous entities unmerged unless orphaned),
    unifies already-cluster-linked political-org line display names to canonical org_name,
    and writes ambiguous review candidates to a UTF-8 BOM two-row-header CSV.
    """
    fy = str(fiscal_year or "R7").strip() or "R7"
    if muni_full is None:
        muni_full, _ = _load_abr_municipality_sets(abr_common_db_path)

    old_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    stats: Dict[str, int] = {
        "layer2a_tx_fixed": 0,
        "layer2a_lines_fixed": 0,
        "layer2b_lines_fixed": 0,
        "layer3_pairs_fixed": 0,
        "layer3_lines_fixed": 0,
        "layer2a_lag_lines_fixed": 0,
        "layer2b_lag_lines_fixed": 0,
        "layer2c_addr_lines_fixed": 0,
        "orphan_entities_merged": 0,
        "cluster_income_names_unified": 0,
        "cluster_expense_names_unified": 0,
        "review_candidates": 0,
        "rejected_guard": 0,
    }
    try:
        ec_map: Dict[str, str] = {
            str(r[0]): str(r[1])
            for r in conn.execute("SELECT entity_id, unique_entity_id FROM entity_clusters").fetchall()
        }

        def _ueid(eid: str) -> str:
            e = str(eid or "").strip()
            return ec_map.get(e, e) if e else ""

        org_by_ueid: Dict[str, Dict[str, Any]] = {}
        for r in conn.execute(
            """
            SELECT o.entity_id, o.org_name, o.pref_code, o.representative_name, o.treasurer_name
              FROM core_organizations o
             ORDER BY o.entity_id ASC
            """
        ).fetchall():
            eid = str(r["entity_id"] or "").strip()
            u = _ueid(eid)
            if not u:
                continue
            if u not in org_by_ueid or eid == u:
                org_by_ueid[u] = {
                    "ueid": u,
                    "entity_id": eid,
                    "org_name": str(r["org_name"] or ""),
                    "pref_code": str(r["pref_code"] or "00"),
                    "rep_name": re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(r["representative_name"] or ""))),
                    "trs_name": re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(r["treasurer_name"] or ""))),
                }

        inc_rows: List[Dict[str, Any]] = []
        for r in conn.execute(
            """
            SELECT i.line_uid, i.report_uid, cr.org_entity_id AS recv_org_eid,
                   i.form_no, i.donor_entity_id, i.donor_type, i.payer_name, i.amount, i.transaction_date,
                   COALESCE(NULLIF(i.office_address, ''), i.payer_address, '') AS addr
              FROM core_income_lines i
              JOIN core_reports cr ON cr.report_uid = i.report_uid
             WHERE cr.fiscal_year = ?
               AND i.is_other_aggregate = 0
               AND i.amount > 0
               AND (i.form_no = 5 OR i.donor_type = '政治団体')
            """,
            (fy,),
        ).fetchall():
            dt = pfdb.normalize_and_validate_date(r["transaction_date"]) or ""
            addr_val = str(r["addr"] or "")
            if not dt and not addr_val:
                continue
            recv_u = _ueid(r["recv_org_eid"])
            send_eid_raw = str(r["donor_entity_id"] or "").strip()
            send_u = _ueid(send_eid_raw)
            if not recv_u or recv_u == send_u:
                continue
            inc_rows.append({
                "line_uid": str(r["line_uid"]),
                "report_uid": int(r["report_uid"]),
                "recv_u": recv_u,
                "send_eid_raw": send_eid_raw,
                "send_u": send_u,
                "send_in_canon": send_u in org_by_ueid,
                "form_no": int(r["form_no"]),
                "payer_name": str(r["payer_name"] or ""),
                "amount": int(r["amount"]),
                "dt": dt,
                "addr": addr_val,
            })

        exp_rows: List[Dict[str, Any]] = []
        for r in conn.execute(
            """
            SELECT e.line_uid, e.report_uid, cr.org_entity_id AS send_org_eid,
                   e.form_no, e.recipient_org_entity_id, e.payee_entity_id, e.recipient_type,
                   e.payee_name, e.amount, e.transaction_date,
                   COALESCE(NULLIF(e.office_address, ''), e.payee_address, '') AS addr
              FROM core_expense_lines e
              JOIN core_reports cr ON cr.report_uid = e.report_uid
             WHERE cr.fiscal_year = ?
               AND e.is_other_aggregate = 0
               AND e.amount > 0
               AND (
                   e.form_no = 16
                   OR e.recipient_type IN ('政治団体', 'political_org')
                   OR (e.form_no = 15 AND e.category = '寄附・交付金' AND e.recipient_type != '個人')
               )
            """,
            (fy,),
        ).fetchall():
            dt = pfdb.normalize_and_validate_date(r["transaction_date"]) or ""
            addr_val = str(r["addr"] or "")
            if not dt and not addr_val:
                continue
            send_u = _ueid(r["send_org_eid"])
            recv_eid_raw = str(r["recipient_org_entity_id"] or r["payee_entity_id"] or "").strip()
            recv_u = _ueid(recv_eid_raw)
            if not send_u or send_u == recv_u:
                continue
            exp_rows.append({
                "line_uid": str(r["line_uid"]),
                "report_uid": int(r["report_uid"]),
                "send_u": send_u,
                "recv_eid_raw": recv_eid_raw,
                "recv_u": recv_u,
                "recv_in_canon": recv_u in org_by_ueid,
                "form_no": int(r["form_no"]),
                "payee_name": str(r["payee_name"] or ""),
                "amount": int(r["amount"]),
                "dt": dt,
                "addr": addr_val,
            })

        # Exclude already-matched (send_ueid, recv_ueid, dt, amount) 4-tuples
        inc_by_exact4: Dict[Tuple[str, str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for ir in inc_rows:
            if ir["send_in_canon"] and ir["dt"]:
                inc_by_exact4[(ir["send_u"], ir["recv_u"], ir["dt"], ir["amount"])].append(ir)
        exp_by_exact4: Dict[Tuple[str, str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for er in exp_rows:
            if er["recv_in_canon"] and er["dt"]:
                exp_by_exact4[(er["send_u"], er["recv_u"], er["dt"], er["amount"])].append(er)

        matched_inc_uids: Set[str] = set()
        matched_exp_uids: Set[str] = set()
        for k4, irl in inc_by_exact4.items():
            erl = exp_by_exact4.get(k4)
            if irl and erl:
                matched_inc_uids.update(x["line_uid"] for x in irl)
                matched_exp_uids.update(x["line_uid"] for x in erl)

        rem_inc = [x for x in inc_rows if x["line_uid"] not in matched_inc_uids]
        rem_exp = [x for x in exp_rows if x["line_uid"] not in matched_exp_uids]

        inc_updates: Dict[str, Tuple[str, str, str]] = {}  # line_uid -> (target_eid, target_org_name, target_ueid)
        exp_updates: Dict[str, Tuple[str, str, str]] = {}
        old_eid_targets: Dict[str, Set[str]] = defaultdict(set)
        old_eid_reasons: Dict[str, str] = {}
        review_rows: List[Tuple[Any, ...]] = []
        used_exp_uids: Set[str] = set()
        used_inc_uids: Set[str] = set()

        # Layer 2A: Receiver anchored -> fix Sender unresolved expense payee
        inc_anch: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for ir in rem_inc:
            if ir["dt"] and ir["send_in_canon"] and ir["recv_u"] in org_by_ueid:
                inc_anch[(ir["send_u"], ir["dt"], ir["amount"])].append(ir)
        exp_unr: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for er in rem_exp:
            if er["dt"] and not er["recv_in_canon"]:
                exp_unr[(er["send_u"], er["dt"], er["amount"])].append(er)

        for k3, irl in inc_anch.items():
            if len(irl) != 1:
                continue
            erl = exp_unr.get(k3, [])
            if not erl:
                continue
            forms = {e["form_no"] for e in erl}
            rep_uids = {e["report_uid"] for e in erl}
            pnames = {e["payee_name"] for e in erl}
            if not (len(erl) == 1 or (len(erl) == 2 and forms == {15, 16} and len(rep_uids) == 1 and len(pnames) == 1)):
                continue
            ti = org_by_ueid[irl[0]["recv_u"]]
            verdict, score = _evaluate_transfer_name_safety(erl[0]["payee_name"], False, ti, muni_full)
            if verdict.startswith("PASS_"):
                stats["layer2a_tx_fixed"] += 1
                for e_row in erl:
                    exp_updates[e_row["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                    used_exp_uids.add(e_row["line_uid"])
                    if e_row["recv_eid_raw"]:
                        old_eid_targets[e_row["recv_eid_raw"]].add(ti["ueid"])
                    stats["layer2a_lines_fixed"] += 1
                used_inc_uids.add(irl[0]["line_uid"])
            elif verdict.startswith("REVIEW_"):
                review_rows.append(("2A_expense", fy, erl[0]["line_uid"], k3[1], k3[2], erl[0]["payee_name"], ti["org_name"], verdict, score))
            else:
                stats["rejected_guard"] += 1

        # Layer 2B: Sender anchored -> fix Receiver unresolved income payer
        exp_anch: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for er in rem_exp:
            if er["dt"] and er["recv_in_canon"] and er["send_u"] in org_by_ueid:
                exp_anch[(er["recv_u"], er["dt"], er["amount"])].append(er)
        inc_unr: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
        for ir in rem_inc:
            if ir["dt"] and not ir["send_in_canon"]:
                inc_unr[(ir["recv_u"], ir["dt"], ir["amount"])].append(ir)

        for k3, erl in exp_anch.items():
            if len({e["send_u"] for e in erl}) != 1:
                continue
            forms = {e["form_no"] for e in erl}
            rep_uids = {e["report_uid"] for e in erl}
            if not (len(erl) == 1 or (len(erl) == 2 and forms == {15, 16} and len(rep_uids) == 1)):
                continue
            irl = inc_unr.get(k3, [])
            if len(irl) != 1 or irl[0]["line_uid"] in used_inc_uids:
                continue
            ti = org_by_ueid[erl[0]["send_u"]]
            verdict, score = _evaluate_transfer_name_safety(irl[0]["payer_name"], False, ti, muni_full)
            if verdict.startswith("PASS_"):
                ir0 = irl[0]
                inc_updates[ir0["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                used_inc_uids.add(ir0["line_uid"])
                if ir0["send_eid_raw"]:
                    old_eid_targets[ir0["send_eid_raw"]].add(ti["ueid"])
                stats["layer2b_lines_fixed"] += 1
                used_exp_uids.update(e_row["line_uid"] for e_row in erl)
            elif verdict.startswith("REVIEW_"):
                review_rows.append(("2B_income", fy, irl[0]["line_uid"], k3[1], k3[2], irl[0]["payer_name"], ti["org_name"], verdict, score))
            else:
                stats["rejected_guard"] += 1

        # Layer 3: Both sides unresolved on (date, amount), unique mutual stem-passing pair
        exp0: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for er in rem_exp:
            if er["dt"] and not er["recv_in_canon"] and er["line_uid"] not in used_exp_uids:
                exp0[(er["dt"], er["amount"])].append(er)
        inc0: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for ir in rem_inc:
            if ir["dt"] and not ir["send_in_canon"] and ir["line_uid"] not in used_inc_uids:
                inc0[(ir["dt"], ir["amount"])].append(ir)

        for k2, irl in inc0.items():
            erl = exp0.get(k2, [])
            if not erl:
                continue
            valid_pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
            for er in erl:
                if er["send_u"] not in org_by_ueid:
                    continue
                for ir in irl:
                    if ir["recv_u"] not in org_by_ueid or er["send_u"] == ir["recv_u"]:
                        continue
                    v_exp, _ = _evaluate_transfer_name_safety(er["payee_name"], False, org_by_ueid[ir["recv_u"]], muni_full)
                    if not v_exp.startswith("PASS_"):
                        continue
                    v_inc, _ = _evaluate_transfer_name_safety(ir["payer_name"], False, org_by_ueid[er["send_u"]], muni_full)
                    if not v_inc.startswith("PASS_"):
                        continue
                    valid_pairs.append((er, ir))
            uniq_sr = {(p[0]["send_u"], p[1]["recv_u"]) for p in valid_pairs}
            if len(uniq_sr) == 1:
                send_u, recv_u = next(iter(uniq_sr))
                t_send = org_by_ueid[send_u]
                t_recv = org_by_ueid[recv_u]
                matched_es = {p[0]["line_uid"]: p[0] for p in valid_pairs}
                matched_is = {p[1]["line_uid"]: p[1] for p in valid_pairs}
                forms = {e["form_no"] for e in matched_es.values()}
                rep_uids = {e["report_uid"] for e in matched_es.values()}
                if len(matched_is) == 1 and (len(matched_es) == 1 or (len(matched_es) == 2 and forms == {15, 16} and len(rep_uids) == 1)):
                    stats["layer3_pairs_fixed"] += 1
                    for e_row in matched_es.values():
                        exp_updates[e_row["line_uid"]] = (t_recv["entity_id"], t_recv["org_name"], t_recv["ueid"])
                        used_exp_uids.add(e_row["line_uid"])
                        if e_row["recv_eid_raw"]:
                            old_eid_targets[e_row["recv_eid_raw"]].add(t_recv["ueid"])
                        stats["layer3_lines_fixed"] += 1
                    for i_row in matched_is.values():
                        inc_updates[i_row["line_uid"]] = (t_send["entity_id"], t_send["org_name"], t_send["ueid"])
                        used_inc_uids.add(i_row["line_uid"])
                        if i_row["send_eid_raw"]:
                            old_eid_targets[i_row["send_eid_raw"]].add(t_send["ueid"])
                        stats["layer3_lines_fixed"] += 1

        # Drop 207 — Layer 2A/2B ±7-day lag pass (strictly unique candidate in window + all 7 guards)
        from datetime import date as _date

        def _parse_iso_dt(s: str) -> Optional[_date]:
            st = str(s or "").strip()
            if not st:
                return None
            m_r = re.fullmatch(r"([RHSrhs])(\d{1,2})[./\-](\d{1,2})[./\-](\d{1,2})", st)
            if m_r:
                era = m_r.group(1).upper()
                base_y = 2018 if era == "R" else (1988 if era == "H" else 1925)
                try:
                    return _date(base_y + int(m_r.group(2)), int(m_r.group(3)), int(m_r.group(4)))
                except ValueError:
                    return None
            m_y = re.fullmatch(r"(\d{4})[./\-](\d{1,2})[./\-](\d{1,2})", st)
            if m_y:
                try:
                    return _date(int(m_y.group(1)), int(m_y.group(2)), int(m_y.group(3)))
                except ValueError:
                    return None
            return None

        inc_lag_anch: Dict[Tuple[str, int], List[Tuple[_date, Dict[str, Any]]]] = defaultdict(list)
        for ir in rem_inc:
            if ir["dt"] and ir["send_in_canon"] and ir["recv_u"] in org_by_ueid and ir["line_uid"] not in used_inc_uids:
                d_i = _parse_iso_dt(ir["dt"])
                if d_i is not None:
                    inc_lag_anch[(ir["send_u"], ir["amount"])].append((d_i, ir))

        for er in rem_exp:
            if not er["dt"] or er["recv_in_canon"] or er["line_uid"] in used_exp_uids:
                continue
            d_e = _parse_iso_dt(er["dt"])
            if d_e is None:
                continue
            cands_lag = [
                (d_i, ir)
                for d_i, ir in inc_lag_anch.get((er["send_u"], er["amount"]), ())
                if ir["line_uid"] not in used_inc_uids and 1 <= abs((d_e - d_i).days) <= 7
            ]
            uniq_recv = {ir["recv_u"] for _di, ir in cands_lag}
            if len(uniq_recv) != 1:
                continue
            cand_i_uids = {ir["line_uid"] for _di, ir in cands_lag}
            if len(cand_i_uids) != 1:
                continue
            target_u = next(iter(uniq_recv))
            if target_u == er["send_u"]:
                continue
            ti = org_by_ueid[target_u]
            verdict, score = _evaluate_transfer_name_safety(er["payee_name"], False, ti, muni_full, strict_stem_match=True)
            if verdict.startswith("PASS_"):
                exp_updates[er["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                used_exp_uids.add(er["line_uid"])
                used_inc_uids.update(cand_i_uids)
                if er["recv_eid_raw"]:
                    old_eid_targets[er["recv_eid_raw"]].add(ti["ueid"])
                    old_eid_reasons.setdefault(er["recv_eid_raw"], "inter_org_date_lag_reconcile")
                stats["layer2a_lag_lines_fixed"] += 1
            elif verdict.startswith("REVIEW_"):
                review_rows.append(("2A_lag_expense", fy, er["line_uid"], er["dt"], er["amount"], er["payee_name"], ti["org_name"], verdict, score))
            else:
                stats["rejected_guard"] += 1

        exp_lag_anch: Dict[Tuple[str, int], List[Tuple[_date, Dict[str, Any]]]] = defaultdict(list)
        for er in rem_exp:
            if er["dt"] and er["recv_in_canon"] and er["send_u"] in org_by_ueid and er["line_uid"] not in used_exp_uids:
                d_e = _parse_iso_dt(er["dt"])
                if d_e is not None:
                    exp_lag_anch[(er["recv_u"], er["amount"])].append((d_e, er))

        for ir in rem_inc:
            if not ir["dt"] or ir["send_in_canon"] or ir["line_uid"] in used_inc_uids:
                continue
            d_i = _parse_iso_dt(ir["dt"])
            if d_i is None:
                continue
            cands_lag = [
                (d_e, er)
                for d_e, er in exp_lag_anch.get((ir["recv_u"], ir["amount"]), ())
                if er["line_uid"] not in used_exp_uids and 1 <= abs((d_i - d_e).days) <= 7
            ]
            uniq_send = {er["send_u"] for _de, er in cands_lag}
            if len(uniq_send) != 1:
                continue
            cand_e_uids = {er["line_uid"] for _de, er in cands_lag}
            cand_forms = {er["form_no"] for _de, er in cands_lag}
            cand_reps = {er["report_uid"] for _de, er in cands_lag}
            if not (len(cand_e_uids) == 1 or (len(cand_e_uids) == 2 and cand_forms == {15, 16} and len(cand_reps) == 1)):
                continue
            target_u = next(iter(uniq_send))
            if target_u == ir["recv_u"]:
                continue
            ti = org_by_ueid[target_u]
            verdict, score = _evaluate_transfer_name_safety(ir["payer_name"], False, ti, muni_full, strict_stem_match=True)
            if verdict.startswith("PASS_"):
                inc_updates[ir["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                used_inc_uids.add(ir["line_uid"])
                used_exp_uids.update(cand_e_uids)
                if ir["send_eid_raw"]:
                    old_eid_targets[ir["send_eid_raw"]].add(ti["ueid"])
                    old_eid_reasons.setdefault(ir["send_eid_raw"], "inter_org_date_lag_reconcile")
                stats["layer2b_lag_lines_fixed"] += 1
            elif verdict.startswith("REVIEW_"):
                review_rows.append(("2B_lag_income", fy, ir["line_uid"], ir["dt"], ir["amount"], ir["payer_name"], ti["org_name"], verdict, score))
            else:
                stats["rejected_guard"] += 1

        # Drop 207 — Layer 2C: Unique normalized office-address anchor (excludes shared buildings & city-only addresses)
        _ADDR_STRIP_RE = re.compile(r"[\s\u3000\-－ー―‐–—丁目番地番号の]+")

        def _norm_anchor_addr(raw_addr: str) -> str:
            na = _ADDR_STRIP_RE.sub("", unicodedata.normalize("NFKC", raw_addr or ""))
            if len(na) < 9 or not any(ch.isdigit() for ch in na):
                return ""
            return na

        has_f01 = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_01_cover'").fetchone()
        )
        uniq_addr_to_ueid: Dict[str, str] = {}
        if has_f01:
            f01_cols = {str(c[1]) for c in conn.execute("PRAGMA table_info(form_01_cover)").fetchall()}
            sel_c1 = "COALESCE(f.cleaned_office_address, '')" if "cleaned_office_address" in f01_cols else "''"
            sel_c2 = "COALESCE(f.office_address_raw, '')" if "office_address_raw" in f01_cols else "''"
            addr_owners: Dict[str, Set[str]] = defaultdict(set)
            for org_eid_r, a1, a2 in conn.execute(
                f"""
                SELECT cr.org_entity_id, {sel_c1}, {sel_c2}
                  FROM form_01_cover f
                  JOIN core_reports cr ON cr.report_uid = f.report_uid
                 WHERE cr.fiscal_year = ?
                """,
                (fy,),
            ).fetchall():
                ou = _ueid(org_eid_r)
                if ou not in org_by_ueid:
                    continue
                for a_raw in (a1, a2):
                    na = _norm_anchor_addr(str(a_raw or ""))
                    if na:
                        addr_owners[na].add(ou)
            uniq_addr_to_ueid = {na: next(iter(oset)) for na, oset in addr_owners.items() if len(oset) == 1}

        if uniq_addr_to_ueid:
            for er in rem_exp:
                if er["recv_in_canon"] or er["line_uid"] in used_exp_uids:
                    continue
                na = _norm_anchor_addr(er["addr"])
                target_u = uniq_addr_to_ueid.get(na, "") if na else ""
                if not target_u or target_u == er["send_u"] or target_u not in org_by_ueid:
                    continue
                ti = org_by_ueid[target_u]
                verdict, score = _evaluate_transfer_name_safety(er["payee_name"], False, ti, muni_full, strict_stem_match=True)
                if verdict.startswith("PASS_"):
                    exp_updates[er["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                    used_exp_uids.add(er["line_uid"])
                    if er["recv_eid_raw"]:
                        old_eid_targets[er["recv_eid_raw"]].add(ti["ueid"])
                        old_eid_reasons.setdefault(er["recv_eid_raw"], "inter_org_address_anchor_reconcile")
                    stats["layer2c_addr_lines_fixed"] += 1
                elif verdict.startswith("REVIEW_"):
                    review_rows.append(("2C_addr_expense", fy, er["line_uid"], er["dt"], er["amount"], er["payee_name"], ti["org_name"], verdict, score))
                else:
                    stats["rejected_guard"] += 1

            for ir in rem_inc:
                if ir["send_in_canon"] or ir["line_uid"] in used_inc_uids:
                    continue
                na = _norm_anchor_addr(ir["addr"])
                target_u = uniq_addr_to_ueid.get(na, "") if na else ""
                if not target_u or target_u == ir["recv_u"] or target_u not in org_by_ueid:
                    continue
                ti = org_by_ueid[target_u]
                verdict, score = _evaluate_transfer_name_safety(ir["payer_name"], False, ti, muni_full, strict_stem_match=True)
                if verdict.startswith("PASS_"):
                    inc_updates[ir["line_uid"]] = (ti["entity_id"], ti["org_name"], ti["ueid"])
                    used_inc_uids.add(ir["line_uid"])
                    if ir["send_eid_raw"]:
                        old_eid_targets[ir["send_eid_raw"]].add(ti["ueid"])
                        old_eid_reasons.setdefault(ir["send_eid_raw"], "inter_org_address_anchor_reconcile")
                    stats["layer2c_addr_lines_fixed"] += 1
                elif verdict.startswith("REVIEW_"):
                    review_rows.append(("2C_addr_income", fy, ir["line_uid"], ir["dt"], ir["amount"], ir["payer_name"], ti["org_name"], verdict, score))
                else:
                    stats["rejected_guard"] += 1

        # Apply line-level updates
        if inc_updates:
            conn.executemany(
                """
                UPDATE core_income_lines
                   SET donor_entity_id = ?, donor_type = '政治団体', payer_name = ?
                 WHERE line_uid = ?
                """,
                [(v[0], v[1], luid) for luid, v in inc_updates.items()],
            )
        if exp_updates:
            conn.executemany(
                """
                UPDATE core_expense_lines
                   SET recipient_org_entity_id = ?, payee_entity_id = ?, recipient_type = '政治団体', payee_name = ?
                 WHERE line_uid = ?
                """,
                [(v[0], v[0], v[1], luid) for luid, v in exp_updates.items()],
            )

        # Merge old entity_ids into entity_clusters ONLY when 0 lines still reference them and they are non-canonical
        if old_eid_targets:
            protected_eids: Set[str] = {
                str(r[0]) for r in conn.execute("SELECT entity_id FROM core_organizations").fetchall()
            } | {
                str(r[0]) for r in conn.execute("SELECT entity_id FROM core_politicians").fetchall()
            } | {
                str(r[0]) for r in conn.execute("SELECT entity_id FROM core_parties").fetchall()
            }
            candidate_old_eids = [
                oe for oe, dsts in old_eid_targets.items()
                if len(dsts) == 1 and oe not in protected_eids and oe not in org_by_ueid
            ]
            if candidate_old_eids:
                still_used: Set[str] = set()
                for i in range(0, len(candidate_old_eids), 500):
                    chunk = candidate_old_eids[i : i + 500]
                    ph = ",".join("?" for _ in chunk)
                    for r in conn.execute(
                        f"SELECT DISTINCT donor_entity_id FROM core_income_lines WHERE donor_entity_id IN ({ph})",
                        chunk,
                    ).fetchall():
                        still_used.add(str(r[0]))
                    for r in conn.execute(
                        f"""
                        SELECT DISTINCT payee_entity_id FROM core_expense_lines WHERE payee_entity_id IN ({ph})
                        UNION
                        SELECT DISTINCT recipient_org_entity_id FROM core_expense_lines WHERE recipient_org_entity_id IN ({ph})
                        """,
                        chunk + chunk,
                    ).fetchall():
                        still_used.add(str(r[0]))
                now_ts = _utc_now()
                orphan_merges: List[Tuple[str, str, str]] = []
                for oe in candidate_old_eids:
                    if oe in still_used:
                        continue
                    dst_u = next(iter(old_eid_targets[oe]))
                    if dst_u and dst_u != oe:
                        orphan_merges.append((oe, dst_u, old_eid_reasons.get(oe, "inter_org_date_amount_reconcile")))
                if orphan_merges:
                    conn.executemany(
                        "INSERT OR IGNORE INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, 'initial', ?)",
                        [(dst, dst, now_ts) for _src, dst, _rsn in orphan_merges],
                    )
                    conn.executemany(
                        "UPDATE entity_clusters SET unique_entity_id = ?, reason = ?, updated_at = ? WHERE entity_id = ?",
                        [(dst, rsn, now_ts, src) for src, dst, rsn in orphan_merges],
                    )
                    conn.executemany(
                        "INSERT OR REPLACE INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id, reason, merged_at) VALUES (?, ?, ?, ?)",
                        [(src, dst, rsn, now_ts) for src, dst, rsn in orphan_merges],
                    )
                    _flatten_clusters_and_redirects(conn, now_ts)
                    stats["orphan_entities_merged"] = len(orphan_merges)

        # Unify display names of already-cluster-linked political-org detail lines (passing Guards 2-5)
        inc_name_fixes: List[Tuple[str, str]] = []
        for r in conn.execute(
            """
            SELECT i.line_uid, i.donor_entity_id, i.payer_name
              FROM core_income_lines i
              JOIN core_reports cr ON cr.report_uid = i.report_uid
             WHERE cr.fiscal_year = ?
               AND i.is_other_aggregate = 0
               AND i.form_no IN (5, 7, 11)
               AND i.donor_type = '政治団体'
            """,
            (fy,),
        ).fetchall():
            du = _ueid(r["donor_entity_id"])
            ti = org_by_ueid.get(du)
            if not ti:
                continue
            cur_nm = str(r["payer_name"] or "")
            if cur_nm == ti["org_name"]:
                continue
            v_u, _ = _evaluate_transfer_name_safety(cur_nm, False, ti, muni_full, strict_stem_match=False)
            if v_u.startswith("PASS_"):
                inc_name_fixes.append((ti["org_name"], str(r["line_uid"])))
        if inc_name_fixes:
            conn.executemany(
                "UPDATE core_income_lines SET payer_name = ? WHERE line_uid = ?",
                inc_name_fixes,
            )
            stats["cluster_income_names_unified"] = len(inc_name_fixes)

        exp_name_fixes: List[Tuple[str, str, str]] = []
        for r in conn.execute(
            """
            SELECT e.line_uid, e.recipient_org_entity_id, e.payee_entity_id, e.payee_name
              FROM core_expense_lines e
              JOIN core_reports cr ON cr.report_uid = e.report_uid
             WHERE cr.fiscal_year = ?
               AND e.is_other_aggregate = 0
               AND (e.form_no IN (15, 16) OR e.recipient_type IN ('政治団体', 'political_org'))
            """,
            (fy,),
        ).fetchall():
            ru = _ueid(r["recipient_org_entity_id"] or r["payee_entity_id"])
            ti = org_by_ueid.get(ru)
            if not ti:
                continue
            cur_nm = str(r["payee_name"] or "")
            if cur_nm == ti["org_name"] and str(r["recipient_org_entity_id"] or "") == ti["entity_id"]:
                continue
            v_u, _ = _evaluate_transfer_name_safety(cur_nm, False, ti, muni_full, strict_stem_match=False)
            if v_u.startswith("PASS_"):
                exp_name_fixes.append((ti["entity_id"], ti["org_name"], str(r["line_uid"])))
        if exp_name_fixes:
            conn.executemany(
                """
                UPDATE core_expense_lines
                   SET recipient_org_entity_id = ?, recipient_type = '政治団体', payee_name = ?
                 WHERE line_uid = ?
                """,
                exp_name_fixes,
            )
            stats["cluster_expense_names_unified"] = len(exp_name_fixes)

        stats["review_candidates"] = len(review_rows)
        # Export review candidates CSV (UTF-8 BOM, 2-row header per AGENTS.md §5) for file-backed DBs
        out_csv: Optional[Path] = None
        if review_csv_path:
            out_csv = Path(review_csv_path)
        else:
            db_list = conn.execute("PRAGMA database_list").fetchall()
            main_db_file = str(db_list[0][2] or "") if db_list else ""
            if main_db_file and "base.db" in Path(main_db_file).name:
                cand_dir = Path(main_db_file).parent
                if cand_dir.is_dir():
                    out_csv = cand_dir / "inter_org_transfer_review_candidates.csv"
        if out_csv is not None:
            tmp_csv = out_csv.with_suffix(".csv.tmp")
            with open(tmp_csv, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["direction", "fiscal_year", "line_uid", "transaction_date", "amount", "ocr_name", "candidate_org_name", "verdict", "stem_ratio"])
                w.writerow(["突合方向", "対象会計年度", "明細行ID", "取引日", "金額", "OCR団体名_現状", "正式団体名候補", "判定区分", "固有語幹類似度"])
                w.writerows(review_rows)
            os.replace(tmp_csv, out_csv)

        return stats
    finally:
        conn.row_factory = old_rf


_PAGE_REF_ADDR_RE = re.compile(r"^['`.*・,、\-\s]*\d{1,4}(?:\s+\d{1,2})?\s*$")
_EXTRA_NON_PERSON_ORG_KEYWORDS: Tuple[str, ...] = (
    "総支部", "連合", "委員会", "基金", "財団", "社団", "組合", "協同", "法人",
)
_FORM16_GENERIC_PURP_SET: FrozenSet[str] = frozenset((
    "", "寄附金", "寄付金", "寄附交付金", "寄付交付金", "寄附・交付金", "寄付・交付金", "本部・支部交付金", "交付金",
))
_TRUNC_ORG_FRAG_RE = re.compile(r"(?:選挙)?区支部|総支部|支部|支部連合会|連合会")
_CLEAN_BOX_UNIT_PREFIX_RE = re.compile(
    r"^(?:十億|千億|百万|万百|白万|百百|白力|日力|自力|日万|白方|日方|十倍|十餘|十歳|\+T|千円|千|円|万|億|干|チ)\s*"
)
_CLEAN_BOX_DATE_RE = re.compile(
    r"^(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8]\s*[./年\-]\s*\d{1,2}|[5-8]\s+[1-9]\d?\s+[1-9]\d?)\b"
)
_CLEAN_BOX_DATE_ALL_RE = re.compile(
    r"(?:R\s*[5-8]|令\s*和?\s*[5-8]|202[3-6]|[5-8]\s*[./年\-]\s*\d{1,2}\s*[./月\-]\s*\d{1,2}|[5-8]\s+[1-9]\d?\s+[1-9]\d?)\b"
)
_CLEAN_BOX_DISALLOWED_LEADS: FrozenSet[str] = frozenset(("0", "00", "000", "10", "11", "100", "111"))


def _extract_strict_clean_box_amount(raw_text: Optional[str]) -> Optional[int]:
    """Extract an unambiguous amount from 2-3 pure-digit pipe-delimited boxes immediately before the date cell."""
    if not raw_text:
        return None
    nrt = unicodedata.normalize("NFKC", str(raw_text))
    cells = [c.strip() for c in nrt.split("|")]
    dt_idx: Optional[int] = None
    for idx, c in enumerate(cells):
        if _CLEAN_BOX_DATE_RE.search(c):
            if idx >= 2:
                if len(_CLEAN_BOX_DATE_ALL_RE.findall(c)) >= 2:
                    return None
                dt_idx = idx
                break
    if dt_idx is None:
        return None
    # Reject rows containing >= 2 separate date cells
    if sum(1 for c in cells if _CLEAN_BOX_DATE_RE.search(c)) >= 2:
        return None
    boxes: List[Tuple[str, str]] = []
    lead_idx = -1
    for j in range(dt_idx - 1, -1, -1):
        c = _CLEAN_BOX_UNIT_PREFIX_RE.sub("", cells[j]).strip()
        if re.fullmatch(r"\d(?:\s*\d){0,2}", c):
            d = re.sub(r"\s+", "", c)
            boxes.append((c, d))
            lead_idx = j
            if len(boxes) == 3:
                break
        else:
            break
    if len(boxes) < 2:
        return None
    boxes.reverse()
    if any(len(d) != 3 for _, d in boxes[1:]):
        return None
    lead_raw, lead_d = boxes[0]
    if lead_d in _CLEAN_BOX_DISALLOWED_LEADS or lead_d.startswith("0") or re.match(r"^1\s+1", lead_raw):
        return None
    if lead_d == "1" and lead_idx > 0:
        prev_c = cells[lead_idx - 1]
        if "1 1" in prev_c or "11" in prev_c:
            return None
    if (
        len(boxes) == 3
        and re.fullmatch(r"\d(?:\s*\d)?\s+1", lead_raw)
        and boxes[1][1] in ("000", "500", "050")
    ):
        return None
    val = int("".join(d for _, d in boxes))
    return val if val > 0 else None


def deduplicate_form16_and_grant_duplicates(
    conn: sqlite3.Connection,
    *,
    fiscal_year: str = "R7",
) -> Dict[str, int]:
    """Deduplicate form_16 grant sub-schedule lines against form_15 and remove misclassified その16 pages inside form_15."""
    fy = str(fiscal_year or "R7").strip() or "R7"
    old_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    stats = {
        "form15_repaired_from_clean_form16": 0,
        "form16_overlap_deleted": 0,
        "form16_corrupted_amt_deleted": 0,
        "form15_misclassified_f16_deleted": 0,
        "misclassified_pages": 0,
    }
    try:
        rows_15_16 = conn.execute(
            """
            SELECT e.line_uid, e.report_uid, e.form_no, e.amount, e.transaction_date, e.payee_name,
                   COALESCE(ec_rec.unique_entity_id, ec_pay.unique_entity_id, '') AS tgt_ueid
              FROM core_expense_lines e
              JOIN core_reports r ON r.report_uid = e.report_uid
              LEFT JOIN entity_clusters ec_rec ON ec_rec.entity_id = NULLIF(e.recipient_org_entity_id, '')
              LEFT JOIN entity_clusters ec_pay ON ec_pay.entity_id = NULLIF(e.payee_entity_id, '')
             WHERE r.fiscal_year = ?
               AND e.is_other_aggregate = 0
               AND e.form_no IN (15, 16)
               AND COALESCE(e.amount, 0) > 0
               AND COALESCE(ec_rec.unique_entity_id, ec_pay.unique_entity_id, '') != ''
             ORDER BY e.report_uid, e.form_no, e.line_uid
            """,
            (fy,),
        ).fetchall()

        has_f15_tbl = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_15_political_expenses'").fetchone()
        )
        has_f16_tbl = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_16_grants_detail'").fetchone()
        )
        f15_raw_by_id: Dict[int, str] = {}
        f16_raw_by_id: Dict[int, str] = {}
        if has_f15_tbl and has_f16_tbl:
            f15_raw_by_id = {
                int(rr[0]): str(rr[1] or "")
                for rr in conn.execute("SELECT id, raw_text FROM form_15_political_expenses WHERE raw_text IS NOT NULL").fetchall()
            }
            f16_raw_by_id = {
                int(rr[0]): str(rr[1] or "")
                for rr in conn.execute("SELECT id, raw_text FROM form_16_grants_detail WHERE raw_text IS NOT NULL").fetchall()
            }

        f15_dates: Dict[Tuple[int, str, int], Counter[str]] = defaultdict(Counter)
        f15_unconsumed_by_ramt_dt: Dict[Tuple[int, int, str], List[Tuple[str, str]]] = defaultdict(list)
        f15_unconsumed_by_ruid_tgt_dt: Counter[Tuple[int, str, str]] = Counter()
        f15_rows_by_key: Dict[Tuple[int, str, str], List[Tuple[str, int]]] = defaultdict(list)
        f16_rows: List[Tuple[str, int, str, int, str, str]] = []
        for r in rows_15_16:
            ruid = int(r["report_uid"])
            tgt = str(r["tgt_ueid"])
            amt = int(r["amount"])
            raw_dt = str(r["transaction_date"] or "").strip()
            norm_dt = pfdb.normalize_and_validate_date(raw_dt) or raw_dt
            pname = str(r["payee_name"] or "").strip()
            luid = str(r["line_uid"])
            if int(r["form_no"]) == 15:
                f15_dates[(ruid, tgt, amt)][norm_dt] += 1
                if norm_dt:
                    f15_unconsumed_by_ramt_dt[(ruid, amt, norm_dt)].append((tgt, pname))
                    f15_unconsumed_by_ruid_tgt_dt[(ruid, tgt, norm_dt)] += 1
                    f15_rows_by_key[(ruid, tgt, norm_dt)].append((luid, amt))
            else:
                f16_rows.append((luid, ruid, tgt, amt, norm_dt, pname))

        def _consume_f15_pool(ruid: int, tgt: str, amt: int, dt: str) -> None:
            if not dt:
                return
            if f15_unconsumed_by_ruid_tgt_dt[(ruid, tgt, dt)] > 0:
                f15_unconsumed_by_ruid_tgt_dt[(ruid, tgt, dt)] -= 1
            pool = f15_unconsumed_by_ramt_dt.get((ruid, amt, dt))
            if not pool:
                return
            for idx_p, (ptgt, _pname) in enumerate(pool):
                if ptgt == tgt:
                    pool.pop(idx_p)
                    break

        delete_uids: List[str] = []
        f16_matched_per_report: Counter[int] = Counter()
        # Phase A Pass 1: exact (report_uid, tgt_ueid, amount, non-empty normalized date) 1-to-1 match
        f16_rem: List[Tuple[str, int, str, int, str, str]] = []
        consumed_f15_luids: Set[str] = set()
        for luid, ruid, tgt, amt, dt, pname in f16_rows:
            ctr = f15_dates.get((ruid, tgt, amt))
            if dt and ctr and ctr[dt] > 0:
                ctr[dt] -= 1
                _consume_f15_pool(ruid, tgt, amt, dt)
                # Mark one matching form_15 line_uid consumed for dual-entry verification
                for cand_luid, cand_amt in f15_rows_by_key.get((ruid, tgt, dt), ()):
                    if cand_amt == amt and cand_luid not in consumed_f15_luids:
                        consumed_f15_luids.add(cand_luid)
                        break
                delete_uids.append(luid)
                f16_matched_per_report[ruid] += 1
            else:
                f16_rem.append((luid, ruid, tgt, amt, dt, pname))

        # Phase A Pass 1b: dual-entry mutual amount verification (dirty unconsumed form_15 <- clean unconsumed form_16)
        if f15_raw_by_id and f16_raw_by_id and f16_rem:
            f16_rem_by_key: Dict[Tuple[int, str, str], List[Tuple[str, int, str, int, str, str]]] = defaultdict(list)
            for tup in f16_rem:
                if tup[4]:
                    f16_rem_by_key[(tup[1], tup[2], tup[4])].append(tup)
            repaired_f16_luids: Set[str] = set()
            f15_amt_updates: List[Tuple[int, str]] = []
            for key, f16_cands in f16_rem_by_key.items():
                if len(f16_cands) != 1:
                    continue
                ruid, tgt, dt = key
                unconsumed_f15 = [
                    (fl, fa) for fl, fa in f15_rows_by_key.get(key, ()) if fl not in consumed_f15_luids
                ]
                if len(unconsumed_f15) != 1:
                    continue
                f15_luid, f15_amt = unconsumed_f15[0]
                f16_luid, _r16, _t16, _a16, _d16, _p16 = f16_cands[0]
                p15 = f15_luid.rsplit("-15-", 1)
                p16 = f16_luid.rsplit("-16-", 1)
                if len(p15) != 2 or not p15[1].isdigit() or len(p16) != 2 or not p16[1].isdigit():
                    continue
                f15_raw = f15_raw_by_id.get(int(p15[1]), "")
                f16_raw = f16_raw_by_id.get(int(p16[1]), "")
                if _extract_strict_clean_box_amount(f15_raw) is not None:
                    continue
                f16_clean = _extract_strict_clean_box_amount(f16_raw)
                if f16_clean is not None and f16_clean >= 50_000 and f16_clean != f15_amt:
                    f15_amt_updates.append((f16_clean, f15_luid))
                    consumed_f15_luids.add(f15_luid)
                    if f15_dates[(ruid, tgt, f15_amt)][dt] > 0:
                        f15_dates[(ruid, tgt, f15_amt)][dt] -= 1
                    _consume_f15_pool(ruid, tgt, f15_amt, dt)
                    repaired_f16_luids.add(f16_luid)
                    delete_uids.append(f16_luid)
                    f16_matched_per_report[ruid] += 1
                    stats["form15_repaired_from_clean_form16"] += 1
            if f15_amt_updates:
                conn.executemany(
                    "UPDATE core_expense_lines SET amount = ? WHERE line_uid = ?",
                    f15_amt_updates,
                )
            if repaired_f16_luids:
                f16_rem = [tup for tup in f16_rem if tup[0] not in repaired_f16_luids]

        # Phase A Pass 2: remaining same (report_uid, tgt_ueid, amount) regardless of blank/noisy date
        f16_rem2: List[Tuple[str, int, str, int, str, str]] = []
        for luid, ruid, tgt, amt, dt, pname in f16_rem:
            ctr = f15_dates.get((ruid, tgt, amt))
            if ctr:
                pick = next((k for k, v in ctr.items() if v > 0), None)
                if pick is not None:
                    ctr[pick] -= 1
                    _consume_f15_pool(ruid, tgt, amt, pick)
                    delete_uids.append(luid)
                    f16_matched_per_report[ruid] += 1
                    continue
            f16_rem2.append((luid, ruid, tgt, amt, dt, pname))

        # Phase B: detect misclassified その16 pages sitting inside form_15_political_expenses
        pol_org_uids: Set[str] = {
            str(r[0])
            for r in conn.execute(
                """
                SELECT DISTINCT ec.unique_entity_id
                  FROM entity_clusters ec
                  JOIN entities e ON e.entity_id = ec.entity_id
                 WHERE e.entity_type = 'political_org'
                """
            ).fetchall()
            if r[0]
        } | {
            str(r[0])
            for r in conn.execute(
                """
                SELECT DISTINCT ec.unique_entity_id
                  FROM core_reports r
                  JOIN entity_clusters ec ON ec.entity_id = r.org_entity_id
                 WHERE r.fiscal_year = ?
                """,
                (fy,),
            ).fetchall()
            if r[0]
        }

        # Phase A Pass 3: truncated generic form_16 fragment dedup (e.g. '区支部' matching unconsumed '自由民主党北海道第八選挙区支部')
        f16_rem3: List[Tuple[str, int, str, int, str, str]] = []
        for luid, ruid, tgt, amt, dt, pname in f16_rem2:
            if dt and pname and _TRUNC_ORG_FRAG_RE.fullmatch(pname):
                pool = f15_unconsumed_by_ramt_dt.get((ruid, amt, dt))
                if pool:
                    hit_idx: Optional[int] = None
                    for idx_p, (ptgt, ppname) in enumerate(pool):
                        if ptgt in pol_org_uids and ppname.endswith(pname) and len(ppname) > len(pname):
                            hit_idx = idx_p
                            break
                    if hit_idx is not None:
                        ptgt_hit, _ = pool.pop(hit_idx)
                        if f15_unconsumed_by_ruid_tgt_dt[(ruid, ptgt_hit, dt)] > 0:
                            f15_unconsumed_by_ruid_tgt_dt[(ruid, ptgt_hit, dt)] -= 1
                        delete_uids.append(luid)
                        f16_matched_per_report[ruid] += 1
                        continue
            f16_rem3.append((luid, ruid, tgt, amt, dt, pname))

        # Phase A Pass 4: corrupted-amount form_16 duplicate sweep when report already has >=3 form_16/form_15 overlaps
        for luid, ruid, tgt, _amt, dt, _pname in f16_rem3:
            if dt and f16_matched_per_report[ruid] >= 3 and f15_unconsumed_by_ruid_tgt_dt[(ruid, tgt, dt)] > 0:
                f15_unconsumed_by_ruid_tgt_dt[(ruid, tgt, dt)] -= 1
                delete_uids.append(luid)
                stats["form16_corrupted_amt_deleted"] += 1

        stats["form16_overlap_deleted"] = len(delete_uids)
        deleted_set = set(delete_uids)

        has_f15_tbl = bool(
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='form_15_political_expenses'").fetchone()
        )
        if has_f15_tbl and pol_org_uids:
            has_purp_col = pfdb.has_column(conn, "form_15_political_expenses", "purpose_raw")
            purp_sel = "purpose_raw" if has_purp_col else "'' AS purpose_raw"
            f15_meta_by_id: Dict[int, Tuple[int, int, str, str]] = {}
            for mr in conn.execute(
                f"SELECT id, file_id, page_no, address_raw, {purp_sel} FROM form_15_political_expenses WHERE row_kind = 'detail'"
            ).fetchall():
                if mr["file_id"] is None or mr["page_no"] is None:
                    continue
                purp_clean = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(mr["purpose_raw"] or "")))
                f15_meta_by_id[int(mr["id"])] = (
                    int(mr["file_id"]),
                    int(mr["page_no"]),
                    str(mr["address_raw"] or "").strip(),
                    purp_clean,
                )

            pages_by_report: Dict[int, Dict[Tuple[int, int], List[Tuple[str, str, int, str, bool, str]]]] = defaultdict(
                lambda: defaultdict(list)
            )
            for r in rows_15_16:
                if int(r["form_no"]) != 15:
                    continue
                luid = str(r["line_uid"])
                if luid in deleted_set:
                    continue
                tgt = str(r["tgt_ueid"])
                if tgt not in pol_org_uids:
                    continue
                parts = luid.rsplit("-15-", 1)
                if len(parts) != 2 or not parts[1].isdigit():
                    continue
                meta = f15_meta_by_id.get(int(parts[1]))
                if meta is None:
                    continue
                fid, pno, addr_raw, purp_clean = meta
                is_page_ref = bool(addr_raw and _PAGE_REF_ADDR_RE.match(addr_raw))
                raw_dt = str(r["transaction_date"] or "").strip()
                norm_dt = pfdb.normalize_and_validate_date(raw_dt) or raw_dt
                pages_by_report[int(r["report_uid"])][(fid, pno)].append(
                    (luid, tgt, int(r["amount"]), norm_dt, is_page_ref, purp_clean)
                )

            f15_dup_uids: List[str] = []
            for _ruid, pmap in pages_by_report.items():
                seen_dt: Counter[Tuple[str, int, str]] = Counter()
                seen_nodt: Counter[Tuple[str, int]] = Counter()
                seen_tgt_dt: Counter[Tuple[str, str]] = Counter()
                seen_tgt: Counter[str] = Counter()
                seen_purps: Dict[Tuple[str, int, str], Set[str]] = defaultdict(set)
                for (_fid, _pno) in sorted(pmap.keys()):
                    prows = pmap[(_fid, _pno)]
                    tot_p = len(prows)
                    page_ref_cnt = sum(1 for x in prows if x[4])
                    null_purp_cnt = sum(1 for x in prows if not x[5])
                    all_null_purp = null_purp_cnt == tot_p
                    all_generic_purp = all(x[5] in _FORM16_GENERIC_PURP_SET for x in prows)

                    # Copy counters for strict 1-to-1 matching against earlier pages ONLY (never self-dedup on same page)
                    tmp_dt_used: Counter[Tuple[str, int, str]] = Counter()
                    tmp_nodt_used: Counter[Tuple[str, int]] = Counter()
                    matched_luids: List[str] = []
                    has_purp_switch = False
                    for luid, tgt, amt, dt, is_pref, purp in prows:
                        k_dt = (tgt, amt, dt)
                        k_nd = (tgt, amt)
                        if dt and seen_dt[k_dt] - tmp_dt_used[k_dt] > 0:
                            tmp_dt_used[k_dt] += 1
                            tmp_nodt_used[k_nd] += 1
                            matched_luids.append(luid)
                            earlier_ps = seen_purps.get(k_dt)
                            if (not purp) or (earlier_ps and any(ep and ep != purp for ep in earlier_ps)):
                                has_purp_switch = True
                        elif (not dt or is_pref or all_null_purp) and seen_nodt[k_nd] - tmp_nodt_used[k_nd] > 0:
                            tmp_nodt_used[k_nd] += 1
                            matched_luids.append(luid)
                            if not purp:
                                has_purp_switch = True

                    is_mis_page = (
                        len(matched_luids) >= 3
                        and (
                            len(matched_luids) * 2 >= tot_p
                            or (page_ref_cnt >= 2 and page_ref_cnt * 2 >= tot_p)
                        )
                    ) or (
                        1 <= tot_p <= 2
                        and len(matched_luids) == tot_p
                        and all_generic_purp
                        and has_purp_switch
                    )
                    if is_mis_page:
                        stats["misclassified_pages"] += 1
                        matched_set_p = set(matched_luids)
                        dropped_p: Set[str] = set(matched_luids)
                        f15_dup_uids.extend(matched_luids)
                        # Corrupted-amount duplicate sweep on confirmed misclassified その16 page
                        for luid, tgt, amt, dt, is_pref, _purp in prows:
                            if luid in matched_set_p:
                                continue
                            if (dt and seen_tgt_dt[(tgt, dt)] > 0) or (is_pref and seen_tgt[tgt] > 0):
                                f15_dup_uids.append(luid)
                                dropped_p.add(luid)
                        for luid, tgt, amt, dt, _is_pref, purp in prows:
                            if luid not in dropped_p:
                                seen_dt[(tgt, amt, dt)] += 1
                                seen_nodt[(tgt, amt)] += 1
                                if dt:
                                    seen_tgt_dt[(tgt, dt)] += 1
                                seen_tgt[tgt] += 1
                                if purp:
                                    seen_purps[(tgt, amt, dt)].add(purp)
                    else:
                        for _luid, tgt, amt, dt, _is_pref, purp in prows:
                            seen_dt[(tgt, amt, dt)] += 1
                            seen_nodt[(tgt, amt)] += 1
                            if dt:
                                seen_tgt_dt[(tgt, dt)] += 1
                            seen_tgt[tgt] += 1
                            if purp:
                                seen_purps[(tgt, amt, dt)].add(purp)

            stats["form15_misclassified_f16_deleted"] = len(f15_dup_uids)
            delete_uids.extend(f15_dup_uids)

        if delete_uids:
            chunk = 500
            for i in range(0, len(delete_uids), chunk):
                part = delete_uids[i : i + chunk]
                ph = ",".join("?" for _ in part)
                conn.execute(f"DELETE FROM core_expense_lines WHERE line_uid IN ({ph})", part)
        return stats
    finally:
        conn.row_factory = old_rf


def build_inter_org_reconciliation(
    conn: sqlite3.Connection,
    fiscal_year: str = "R7",
) -> Dict[str, int]:
    """Build political-org-to-political-org reconciliation summary in core_inter_org_reconciliation."""
    fy = str(fiscal_year or "R7").strip() or "R7"
    old_row_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA cache_size = -131072")
    conn.execute("PRAGMA temp_store = MEMORY")
    try:
        tbl_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='core_inter_org_reconciliation'"
        ).fetchone()
        if tbl_row and tbl_row[0]:
            tbl_sql = str(tbl_row[0])
            if "CHECK" in tbl_sql.upper() and (
                "account_asymmetry" not in tbl_sql or "cross_entity_attribution" not in tbl_sql
            ):
                conn.execute("DROP TABLE IF EXISTS core_inter_org_reconciliation_new")
                conn.execute(
                    """
                    CREATE TABLE core_inter_org_reconciliation_new (
                        fiscal_year TEXT NOT NULL,
                        sender_unique_entity_id TEXT NOT NULL,
                        receiver_unique_entity_id TEXT NOT NULL,
                        sender_name TEXT NOT NULL DEFAULT '',
                        receiver_name TEXT NOT NULL DEFAULT '',
                        sender_report_uid INTEGER DEFAULT NULL,
                        receiver_report_uid INTEGER DEFAULT NULL,
                        sender_pdf_url TEXT DEFAULT NULL,
                        receiver_pdf_url TEXT DEFAULT NULL,
                        sender_parse_status TEXT DEFAULT NULL,
                        receiver_parse_status TEXT DEFAULT NULL,
                        sender_tx_count INTEGER NOT NULL DEFAULT 0,
                        sender_amount INTEGER NOT NULL DEFAULT 0,
                        receiver_tx_count INTEGER NOT NULL DEFAULT 0,
                        receiver_amount INTEGER NOT NULL DEFAULT 0,
                        diff_amount INTEGER NOT NULL DEFAULT 0,
                        match_status TEXT NOT NULL CHECK (match_status IN ('matched', 'amount_mismatch', 'sender_only', 'receiver_only')),
                        triage_category TEXT NOT NULL CHECK (triage_category IN (
                            'matched',
                            'below_50k_threshold',
                            'account_asymmetry',
                            'cross_entity_attribution',
                            'counterparty_report_missing',
                            'both_parsed_omission_or_ocr_suspect',
                            'both_parsed_amount_mismatch'
                        )),
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (fiscal_year, sender_unique_entity_id, receiver_unique_entity_id)
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO core_inter_org_reconciliation_new
                    SELECT fiscal_year, sender_unique_entity_id, receiver_unique_entity_id,
                           sender_name, receiver_name,
                           sender_report_uid, receiver_report_uid,
                           sender_pdf_url, receiver_pdf_url,
                           sender_parse_status, receiver_parse_status,
                           sender_tx_count, sender_amount,
                           receiver_tx_count, receiver_amount,
                           diff_amount, match_status, triage_category, created_at
                      FROM core_inter_org_reconciliation
                    """
                )
                conn.execute("DROP TABLE core_inter_org_reconciliation")
                conn.execute(
                    "ALTER TABLE core_inter_org_reconciliation_new RENAME TO core_inter_org_reconciliation"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_core_ior_match ON core_inter_org_reconciliation(fiscal_year, match_status)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_core_ior_triage ON core_inter_org_reconciliation(fiscal_year, triage_category)"
                )
        conn.execute("DELETE FROM core_inter_org_reconciliation WHERE fiscal_year = ?", (fy,))

        etype_by_uid: Dict[str, str] = {}
        name_by_uid: Dict[str, str] = {}
        for r in conn.execute(
            """
            SELECT ec.unique_entity_id, e.entity_id, e.entity_type, e.canonical_name
              FROM entity_clusters ec
              JOIN entities e ON e.entity_id = ec.entity_id
             ORDER BY CASE WHEN e.entity_id = ec.unique_entity_id THEN 0 ELSE 1 END,
                      e.created_at ASC, e.entity_id ASC
            """
        ).fetchall():
            uid_s = str(r["unique_entity_id"] or "").strip()
            if not uid_s or uid_s in etype_by_uid:
                continue
            etype_by_uid[uid_s] = str(r["entity_type"] or "")
            name_by_uid[uid_s] = str(r["canonical_name"] or "")

        for r in conn.execute(
            """
            SELECT ec.unique_entity_id, o.org_name
              FROM core_organizations o
              JOIN entity_clusters ec ON ec.entity_id = o.entity_id
            """
        ).fetchall():
            uid_s = str(r["unique_entity_id"] or "").strip()
            nm = str(r["org_name"] or "").strip()
            if uid_s and nm and not name_by_uid.get(uid_s):
                name_by_uid[uid_s] = nm

        all_fy_reports = conn.execute(
            """
            SELECT ec.unique_entity_id, r.report_uid, r.pdf_url, r.parse_status, COALESCE(r.source_pdf_name, '') AS source_pdf_name
              FROM core_reports r
              JOIN entity_clusters ec ON ec.entity_id = r.org_entity_id
             WHERE r.fiscal_year = ?
             ORDER BY CASE WHEN COALESCE(r.pdf_url, '') != '' THEN 0 ELSE 1 END, r.report_uid DESC
            """,
            (fy,),
        ).fetchall()

        # Pillar 4-2: detect superseded prior-year (R2..R6 / teiki01..06) sibling reports for multi-report entities
        reps_by_uid: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
        for r in all_fy_reports:
            uid_s = str(r["unique_entity_id"] or "").strip()
            if uid_s:
                reps_by_uid[uid_s].append((int(r["report_uid"]), str(r["source_pdf_name"] or "")))

        multi_ruids: Set[int] = set()
        for uid_s, rep_list in reps_by_uid.items():
            if len(rep_list) >= 2:
                for ruid, _fn in rep_list:
                    multi_ruids.add(ruid)

        rep_year_counts: Dict[int, List[int]] = {}
        if multi_ruids:
            m_list = sorted(multi_ruids)
            _r7_dt_re = re.compile(r"^(?:R7|2025|令和7)")
            _pr_dt_re = re.compile(r"^(?:R[1-6]|2019|202[0-4]|令和[1-6])")
            for i_ch in range(0, len(m_list), 500):
                ch = m_list[i_ch : i_ch + 500]
                ph = ",".join("?" for _ in ch)
                for tbl in ("core_income_lines", "core_expense_lines"):
                    for rr in conn.execute(
                        f"SELECT report_uid, transaction_date FROM {tbl} WHERE report_uid IN ({ph}) AND COALESCE(transaction_date, '') != ''",
                        ch,
                    ).fetchall():
                        rd_s = str(rr[1] or "").strip()
                        cnts = rep_year_counts.setdefault(int(rr[0]), [0, 0])
                        if _r7_dt_re.match(rd_s):
                            cnts[0] += 1
                        elif _pr_dt_re.match(rd_s):
                            cnts[1] += 1

        superseded_report_uids: Set[int] = set()
        for uid_s, rep_list in reps_by_uid.items():
            if len(rep_list) < 2:
                continue
            has_confirmed_r7 = any(
                rep_year_counts.get(ruid, [0, 0])[0] > 0 or bool(re.search(r"(?:teiki07|_r7-)", fn, re.I))
                for ruid, fn in rep_list
            )
            if not has_confirmed_r7:
                continue
            has_teiki07_sib = any("teiki07" in fn.lower() for _ruid, fn in rep_list)
            for ruid, fn in rep_list:
                r7_c, pr_c = rep_year_counts.get(ruid, [0, 0])
                fn_l = fn.lower()
                if (
                    (r7_c == 0 and pr_c > 0)
                    or bool(re.search(r"teiki0[1-6]", fn_l))
                    or ("山梨県" in fn and "teiki" not in fn_l and has_teiki07_sib)
                ):
                    superseded_report_uids.add(ruid)

        report_by_uid: Dict[str, Tuple[int, Optional[str], Optional[str]]] = {}
        for r in all_fy_reports:
            ruid = int(r["report_uid"])
            if ruid in superseded_report_uids:
                continue
            uid_s = str(r["unique_entity_id"] or "").strip()
            if uid_s and uid_s not in report_by_uid:
                url = str(r["pdf_url"] or "").strip() or None
                pst = str(r["parse_status"] or "").strip() or None
                report_by_uid[uid_s] = (ruid, url, pst)

        pol_org_uids: Set[str] = {
            u for u, et in etype_by_uid.items() if et == "political_org"
        } | set(report_by_uid.keys())

        _inter_org_loan_or_repay_re = re.compile(r"(?:貸付|借入金返済|借入返済|借入金返還)")
        _leaked_agg_purp_re = re.compile(
            r"^(?:その他の(?:支出|経費|その他の経費|機関紙誌|組織活動|選挙関係|事業|調査研究|寄附)|(?:この頁の小計|小計|合計|総計)$)"
        )
        _transfer_purp_keep_re = re.compile(
            r"(?:交付|寄附|寄付|負担|納付|上納|活動費|助成|補助|公認|陣中|推薦|賛助|支援|会費|パーティ|励ます|集い|セミナー|フォーラム|シンポジウム|祝賀|懇親|朝食|昼食|勉強会|講演会)"
        )
        _non_transfer_purp_excl_re = re.compile(
            r"(?:印刷|ポスター|ビラ|パンフ|チラシ|月刊公明|月刊|機関紙購読|機関紙|機関誌|自由民主$|自由民主代|党報|新聞代|赤旗|購読料|グッズ|物品購入|仕入|講師料|講演料|研修費|書籍購入|書籍代|書籍|お土産|お土產|土産代|広告|宣伝物|看板|家賃|賃料|室料|会場借上|駐車場|光熱|電気|ガス|水道|電話|通信|切手|郵送|送料|宅配|備品|消耗品|名刺|封筒|文具|車両|ガソリン|燃料|修繕|保険|業務委託|委託費|清掃|警備|立替|精算|返還|返金|払戻|供託|積立|預り)"
        )
        _explicit_non_transfer_override_re = re.compile(
            r"(?:月刊公明|機関紙購入|機関紙購読|自由民主代|グッズ仕入|グッズ購入|党グッズ|講師料|講演料|書籍代|お土産代|お土產代|パーティお土産|パーティお土產)"
        )
        _dues_fee_purp_re = re.compile(
            r"(?:党費|年会費|議員会費|県連会費|支部会費|本部会費|連盟会費|党費納入|会費納入|^会費$)"
        )
        _party_event_purp_re = re.compile(
            r"(?:パーティ|パーテイ|パープ|セミナー|フォーラム|励ます|育てる|囲む|集い|シンポジウム|勉強会|朝食会|昼食会|懇親会|祝賀会|講演会)"
        )
        _party_event_org_name_re = re.compile(
            r"(?:政経セミナー|政経文化セミナー|政経フォーラム|政経懇話会|政経懇談会|を励ます会|を育てる会|を囲む会|を支える会|と未来を創る会|と21世紀を拓く会|と輝く日本をつくる会|と語る会|セミナー事務局|フォーラム事務局)"
        )
        sender_agg: Dict[Tuple[str, str], List[int]] = {}
        sender_all_dues: Dict[Tuple[str, str], bool] = {}
        sender_all_party_ticket: Dict[Tuple[str, str], bool] = {}
        for r in conn.execute(
            """
            SELECT r.report_uid,
                   ec_s.unique_entity_id AS sender_uid,
                   COALESCE(ec_rec.unique_entity_id, ec_pay.unique_entity_id, '') AS recv_uid,
                   e.form_no,
                   e.category,
                   e.purpose,
                   e.payee_name,
                   e.amount
              FROM core_expense_lines e
              JOIN core_reports r ON r.report_uid = e.report_uid
              JOIN entity_clusters ec_s ON ec_s.entity_id = r.org_entity_id
              LEFT JOIN entity_clusters ec_rec ON ec_rec.entity_id = NULLIF(e.recipient_org_entity_id, '')
              LEFT JOIN entity_clusters ec_pay ON ec_pay.entity_id = NULLIF(e.payee_entity_id, '')
             WHERE r.fiscal_year = ?
               AND e.is_other_aggregate = 0
               AND COALESCE(e.form_no, 0) != 14
               AND (e.form_no IN (15, 16) OR (COALESCE(e.form_no, 0) = 0 AND e.recipient_type IN ('政治団体', 'political_org')))
               AND COALESCE(ec_rec.unique_entity_id, ec_pay.unique_entity_id, '') != ''
            """,
            (fy,),
        ).fetchall():
            if int(r["report_uid"]) in superseded_report_uids:
                continue
            purp_raw_s = str(r["purpose"] or "")
            if _inter_org_loan_or_repay_re.search(purp_raw_s):
                continue
            purp_norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", purp_raw_s))
            if _leaked_agg_purp_re.search(purp_norm):
                continue
            cat_norm = str(r["category"] or "")
            fno = int(r["form_no"] or 0)
            if fno == 15:
                if (
                    _explicit_non_transfer_override_re.search(purp_norm)
                    and "寄附" not in purp_norm
                    and "交付" not in purp_norm
                ):
                    continue
                if not any(k in cat_norm for k in ("寄附", "交付", "負担")):
                    if not _transfer_purp_keep_re.search(purp_norm) and _non_transfer_purp_excl_re.search(purp_norm):
                        continue
            s_uid = str(r["sender_uid"] or "").strip()
            r_uid = str(r["recv_uid"] or "").strip()
            amt = int(r["amount"] or 0)
            if not s_uid or not r_uid or s_uid == r_uid or amt <= 0 or r_uid not in pol_org_uids:
                continue
            payee_nm_norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(r["payee_name"] or "")))
            is_dues_row = (
                fno == 15
                and not any(k in cat_norm for k in ("寄附", "交付"))
                and bool(_dues_fee_purp_re.search(purp_norm))
                and not _party_event_purp_re.search(purp_norm)
            )
            is_party_ticket_row = (
                fno == 15
                and not any(k in cat_norm for k in ("寄附", "寄付", "交付"))
                and not any(k in purp_norm for k in ("寄附", "寄付", "交付"))
                and (bool(_party_event_purp_re.search(purp_norm)) or bool(_party_event_org_name_re.search(payee_nm_norm)))
            )
            key = (s_uid, r_uid)
            bucket = sender_agg.setdefault(key, [0, 0])
            bucket[0] += 1
            bucket[1] += amt
            sender_all_dues[key] = sender_all_dues.get(key, True) and is_dues_row
            sender_all_party_ticket[key] = sender_all_party_ticket.get(key, True) and is_party_ticket_row

        catalog_org_keys: Set[str] = set()
        has_catalog = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='r7_org_catalog'"
            ).fetchone()
            and pfdb.has_column(conn, "r7_org_catalog", "official_org_name")
        )
        if has_catalog:
            for (cname_cat,) in conn.execute(
                "SELECT official_org_name FROM r7_org_catalog WHERE fiscal_year = ?",
                (fy,),
            ).fetchall():
                ck = _reconcile_key_cached(str(cname_cat or ""))
                if ck:
                    catalog_org_keys.add(ck)

        sender_agg_filtered: Dict[Tuple[str, str], List[int]] = {}
        for (s_uid, r_uid), bkt in sender_agg.items():
            if r_uid not in report_by_uid:
                rnm = name_by_uid.get(r_uid, "")
                rk = _reconcile_key_cached(rnm)
                if rk not in catalog_org_keys:
                    rnm_rep = _repair_political_org_ocr_misreads(rnm, collapse_spaces=True)
                    if (
                        rnm.rstrip("!！").endswith("選挙事務所")
                        or rnm_rep.rstrip("!！").endswith("選挙事務所")
                        or _is_subtotal_leak_name(rnm)
                        or _is_non_entity_reference_name(rnm)
                        or _is_merged_multirow_corrupt_name(rnm)
                        or _is_explicit_non_political_corp_name(rnm)
                        or _is_local_assembly_group_name(rnm)
                    ):
                        continue
            sender_agg_filtered[(s_uid, r_uid)] = bkt
        sender_agg = sender_agg_filtered

        receiver_agg: Dict[Tuple[str, str], List[int]] = {}
        for r in conn.execute(
            """
            SELECT r.report_uid,
                   ec_s.unique_entity_id AS sender_uid,
                   ec_r.unique_entity_id AS recv_uid,
                   i.donor_type,
                   i.payer_name,
                   i.amount
              FROM core_income_lines i
              JOIN core_reports r ON r.report_uid = i.report_uid
              JOIN entity_clusters ec_r ON ec_r.entity_id = r.org_entity_id
              JOIN entity_clusters ec_s ON ec_s.entity_id = NULLIF(i.donor_entity_id, '')
             WHERE r.fiscal_year = ?
               AND i.is_other_aggregate = 0
               AND i.form_no IN (5, 7, 11)
            """,
            (fy,),
        ).fetchall():
            if int(r["report_uid"]) in superseded_report_uids:
                continue
            s_uid = str(r["sender_uid"] or "").strip()
            r_uid = str(r["recv_uid"] or "").strip()
            d_type = str(r["donor_type"] or "").strip()
            amt = int(r["amount"] or 0)
            if not s_uid or not r_uid or s_uid == r_uid or amt <= 0 or s_uid not in pol_org_uids:
                continue
            pname_raw = str(r["payer_name"] or name_by_uid.get(s_uid, "")).strip()
            pk = _reconcile_key_cached(pname_raw)
            if d_type == "個人":
                if etype_by_uid.get(s_uid) in ("politician", "individual"):
                    continue
                if etype_by_uid.get(s_uid) != "political_org":
                    continue
                if s_uid not in report_by_uid and (not pk or pk not in catalog_org_keys):
                    continue
            if s_uid not in report_by_uid:
                if pk not in catalog_org_keys:
                    pnm_rep = _repair_political_org_ocr_misreads(pname_raw, collapse_spaces=True)
                    if (
                        pname_raw.rstrip("!！").endswith("選挙事務所")
                        or pnm_rep.rstrip("!！").endswith("選挙事務所")
                        or _is_subtotal_leak_name(pname_raw)
                        or _is_non_entity_reference_name(pname_raw)
                        or _is_merged_multirow_corrupt_name(pname_raw)
                        or _is_explicit_non_political_corp_name(pname_raw)
                        or _is_local_assembly_group_name(pname_raw)
                    ):
                        continue
                if d_type == "法人その他の団体" and (not pk or pk not in catalog_org_keys):
                    continue
                if etype_by_uid.get(s_uid) in ("politician", "individual"):
                    continue
                if pk not in catalog_org_keys:
                    p_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", pname_raw))
                    if (
                        2 <= len(p_comp) <= 6
                        and re.fullmatch(r"[\u4e00-\u9fff\u3040-\u309f]+", p_comp)
                        and not any(kw in p_comp for kw in _TRANSFER_ORG_KEYWORDS)
                        and not any(kw in p_comp for kw in _EXTRA_NON_PERSON_ORG_KEYWORDS)
                    ):
                        continue
            bucket = receiver_agg.setdefault((s_uid, r_uid), [0, 0])
            bucket[0] += 1
            bucket[1] += amt

        def _expand_person_norms(raw_name: str) -> Set[str]:
            out: Set[str] = set()
            s = unicodedata.normalize("NFKC", str(raw_name or "")).strip()
            if not s:
                return out
            # Split main name and parenthesized alias (e.g. 丸川珠代(大塚珠代))
            parts = [re.sub(r"[\s\u3000]+", "", p) for p in re.split(r"[\(（\)）]", s)]
            for p in parts:
                if 2 <= len(p) <= 8 and re.fullmatch(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]+", p):
                    out.add(p)
            return out

        org_person_norms: Dict[str, Set[str]] = defaultdict(set)
        org_pol_keys: Dict[str, Set[str]] = defaultdict(set)

        has_pol_links = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_org_politician_links'"
            ).fetchone()
        )
        if has_pol_links:
            has_cand_col = pfdb.has_column(conn, "core_org_politician_links", "source_candidate_name")
            cand_expr = "COALESCE(l.source_candidate_name, '')" if has_cand_col else "''"
            for lr in conn.execute(
                f"""
                SELECT ec_o.unique_entity_id AS org_uid,
                       l.politician_entity_id,
                       COALESCE(ep.canonical_name, '') AS pol_name,
                       {cand_expr} AS cand_name
                  FROM core_org_politician_links l
                  JOIN entity_clusters ec_o ON ec_o.entity_id = l.org_entity_id
                  LEFT JOIN entities ep ON ep.entity_id = l.politician_entity_id
                """
            ).fetchall():
                ouid = str(lr["org_uid"] or "").strip()
                if not ouid:
                    continue
                pol_eid = str(lr["politician_entity_id"] or "").strip()
                if pol_eid:
                    org_pol_keys[ouid].add(f"pol:{pol_eid}")
                for nm_raw in (str(lr["pol_name"] or ""), str(lr["cand_name"] or "")):
                    org_person_norms[ouid].update(_expand_person_norms(nm_raw))

        has_org_rep = pfdb.has_column(conn, "core_organizations", "representative_name")
        has_org_fm = pfdb.has_column(conn, "core_organizations", "is_fund_management_org")
        has_org_dm = pfdb.has_column(conn, "core_organizations", "is_diet_member_related_org")
        has_org_cat = pfdb.has_column(conn, "core_organizations", "org_category")
        if has_org_rep:
            fm_expr = "COALESCE(o.is_fund_management_org, 0)" if has_org_fm else "0"
            dm_expr = "COALESCE(o.is_diet_member_related_org, 0)" if has_org_dm else "0"
            cat_expr = "COALESCE(o.org_category, '')" if has_org_cat else "''"
            for orow in conn.execute(
                f"""
                SELECT ec_o.unique_entity_id AS org_uid,
                       COALESCE(o.representative_name, '') AS rep_name,
                       {fm_expr} AS is_fm,
                       {dm_expr} AS is_dm,
                       {cat_expr} AS org_cat
                  FROM core_organizations o
                  JOIN entity_clusters ec_o ON ec_o.entity_id = o.entity_id
                """
            ).fetchall():
                ouid = str(orow["org_uid"] or "").strip()
                rep_s = str(orow["rep_name"] or "").strip()
                if not ouid or not rep_s:
                    continue
                norms = _expand_person_norms(rep_s)
                org_person_norms[ouid].update(norms)
                if (int(orow["is_fm"] or 0) == 1 or int(orow["is_dm"] or 0) == 1) and str(
                    orow["org_cat"] or ""
                ) not in ("政党", "政治資金団体", "政党の支部"):
                    for rn in norms:
                        org_pol_keys[ouid].add(f"rep:{rn}")

        for uid_s, nm_s in name_by_uid.items():
            m_br = re.search(r"[\(（]([^\)）]+)[\)）]\s*$", str(nm_s or ""))
            if m_br:
                org_person_norms[uid_s].update(_expand_person_norms(m_br.group(1)))

        recv_indiv_amt: Dict[Tuple[str, str], int] = defaultdict(int)
        for ir in conn.execute(
            """
            SELECT r.report_uid,
                   ec_r.unique_entity_id AS recv_uid,
                   i.payer_name,
                   i.amount
              FROM core_income_lines i
              JOIN core_reports r ON r.report_uid = i.report_uid
              JOIN entity_clusters ec_r ON ec_r.entity_id = r.org_entity_id
             WHERE r.fiscal_year = ?
               AND i.is_other_aggregate = 0
               AND i.form_no = 7
               AND i.donor_type = '個人'
            """,
            (fy,),
        ).fetchall():
            if int(ir["report_uid"]) in superseded_report_uids:
                continue
            r_uid = str(ir["recv_uid"] or "").strip()
            p_norm = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", str(ir["payer_name"] or "")))
            amt_i = int(ir["amount"] or 0)
            if r_uid and p_norm and amt_i > 0:
                recv_indiv_amt[(r_uid, p_norm)] += amt_i

        now_ts = _utc_now()
        counts: Dict[str, int] = {
            "total_pairs": 0,
            "matched": 0,
            "amount_mismatch": 0,
            "sender_only": 0,
            "receiver_only": 0,
            "below_50k_threshold": 0,
            "account_asymmetry": 0,
            "cross_entity_attribution": 0,
            "counterparty_report_missing": 0,
            "both_parsed_omission_or_ocr_suspect": 0,
            "both_parsed_amount_mismatch": 0,
        }
        all_pairs = sorted(set(sender_agg.keys()) | set(receiver_agg.keys()))
        pair_records: List[Dict[str, Any]] = []
        for s_uid, r_uid in all_pairs:
            s_cnt, s_amt = sender_agg.get((s_uid, r_uid), [0, 0])
            r_cnt, r_amt = receiver_agg.get((s_uid, r_uid), [0, 0])
            diff = s_amt - r_amt
            s_rep = report_by_uid.get(s_uid, (None, None, None))
            r_rep = report_by_uid.get(r_uid, (None, None, None))

            if s_amt > 0 and r_amt > 0 and s_amt == r_amt:
                m_status = "matched"
                triage = "matched"
            elif s_amt > 0 and r_amt > 0:
                m_status = "amount_mismatch"
                triage = "both_parsed_amount_mismatch"
            elif s_amt > 0:
                m_status = "sender_only"
                if s_amt <= 50_000:
                    triage = "below_50k_threshold"
                elif fy == "R7" and s_amt <= 200_000 and sender_all_party_ticket.get((s_uid, r_uid), False):
                    triage = "account_asymmetry"
                elif r_rep[0] is None:
                    triage = "counterparty_report_missing"
                elif sender_all_dues.get((s_uid, r_uid), False):
                    triage = "account_asymmetry"
                else:
                    triage = "both_parsed_omission_or_ocr_suspect"
            else:
                m_status = "receiver_only"
                if r_amt <= 50_000:
                    triage = "below_50k_threshold"
                elif s_rep[0] is None:
                    triage = "counterparty_report_missing"
                else:
                    triage = "both_parsed_omission_or_ocr_suspect"

            pair_records.append({
                "s_uid": s_uid,
                "r_uid": r_uid,
                "s_rep": s_rep,
                "r_rep": r_rep,
                "s_cnt": s_cnt,
                "s_amt": s_amt,
                "r_cnt": r_cnt,
                "r_amt": r_amt,
                "diff": diff,
                "m_status": m_status,
                "triage": triage,
            })

        # (4a) Cross-entity attribution: sender_only exact-amount match against linked politician/rep individual donation
        used_indiv_keys: Set[Tuple[str, str]] = set()
        for rec in pair_records:
            if (
                rec["m_status"] != "sender_only"
                or rec["triage"] != "both_parsed_omission_or_ocr_suspect"
                or rec["s_amt"] <= 50_000
                or rec["r_rep"][0] is None
            ):
                continue
            r_uid = rec["r_uid"]
            s_amt = rec["s_amt"]
            hits = [
                (r_uid, pn)
                for pn in sorted(org_person_norms.get(rec["s_uid"], ()))
                if (r_uid, pn) not in used_indiv_keys and recv_indiv_amt.get((r_uid, pn), 0) == s_amt
            ]
            if len(hits) == 1:
                used_indiv_keys.add(hits[0])
                rec["triage"] = "cross_entity_attribution"

        # (4b) Cross-entity attribution: 1:1 exact-amount match between sibling orgs sharing politician_entity_id / rep
        #      or politician-name-prefixed org (e.g. '俊風会' <=> 'あべ俊子政策研究会' ¥525,000, including counterparty_report_missing)
        _pol_prefixed_org_re = re.compile(
            r"^([\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]{3,8}?)(?:後援会|政策研究会|政経|事務所|を育てる会|を励ます会|を支える会|と語る会)"
        )
        recv_only_by_key: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
        for idx_p, rec in enumerate(pair_records):
            if (
                rec["m_status"] == "receiver_only"
                and rec["triage"] in ("both_parsed_omission_or_ocr_suspect", "counterparty_report_missing")
                and rec["r_amt"] > 50_000
            ):
                for pkey in org_pol_keys.get(rec["s_uid"], ()):
                    recv_only_by_key[(rec["r_uid"], pkey, rec["r_amt"])].append(idx_p)
                if rec["triage"] == "counterparty_report_missing":
                    _snm_comp = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", name_by_uid.get(rec["s_uid"], "")))
                    _m_pn = _pol_prefixed_org_re.match(_snm_comp)
                    if _m_pn:
                        _pnorm = _m_pn.group(1)
                        recv_only_by_key[(rec["r_uid"], f"pname:{_pnorm}", rec["r_amt"])].append(idx_p)

        used_recv_only_idx: Set[int] = set()
        for idx_s, rec in enumerate(pair_records):
            if (
                rec["m_status"] != "sender_only"
                or rec["triage"] != "both_parsed_omission_or_ocr_suspect"
                or rec["s_amt"] <= 50_000
                or rec["r_rep"][0] is None
            ):
                continue
            cand_indices: Set[int] = set()
            for pkey in org_pol_keys.get(rec["s_uid"], ()):
                for idx_r in recv_only_by_key.get((rec["r_uid"], pkey, rec["s_amt"]), ()):
                    if idx_r != idx_s and idx_r not in used_recv_only_idx and pair_records[idx_r]["s_uid"] != rec["s_uid"]:
                        cand_indices.add(idx_r)
            if not cand_indices:
                for _pn_s in org_person_norms.get(rec["s_uid"], ()):
                    if len(_pn_s) >= 3:
                        for idx_r in recv_only_by_key.get((rec["r_uid"], f"pname:{_pn_s}", rec["s_amt"]), ()):
                            if idx_r != idx_s and idx_r not in used_recv_only_idx and pair_records[idx_r]["s_uid"] != rec["s_uid"]:
                                cand_indices.add(idx_r)
            if len(cand_indices) == 1:
                idx_r = next(iter(cand_indices))
                used_recv_only_idx.add(idx_r)
                rec["triage"] = "cross_entity_attribution"
                pair_records[idx_r]["triage"] = "cross_entity_attribution"

        batch: List[Tuple[Any, ...]] = []
        for rec in pair_records:
            s_uid = rec["s_uid"]
            r_uid = rec["r_uid"]
            m_status = rec["m_status"]
            triage = rec["triage"]
            counts["total_pairs"] += 1
            counts[m_status] += 1
            if triage != "matched":
                counts[triage] += 1

            batch.append((
                fy,
                s_uid,
                r_uid,
                name_by_uid.get(s_uid, ""),
                name_by_uid.get(r_uid, ""),
                rec["s_rep"][0],
                rec["r_rep"][0],
                rec["s_rep"][1],
                rec["r_rep"][1],
                rec["s_rep"][2],
                rec["r_rep"][2],
                rec["s_cnt"],
                rec["s_amt"],
                rec["r_cnt"],
                rec["r_amt"],
                rec["diff"],
                m_status,
                triage,
                now_ts,
            ))

        if batch:
            conn.executemany(
                """
                INSERT INTO core_inter_org_reconciliation(
                    fiscal_year, sender_unique_entity_id, receiver_unique_entity_id,
                    sender_name, receiver_name,
                    sender_report_uid, receiver_report_uid,
                    sender_pdf_url, receiver_pdf_url,
                    sender_parse_status, receiver_parse_status,
                    sender_tx_count, sender_amount,
                    receiver_tx_count, receiver_amount,
                    diff_amount, match_status, triage_category, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
        return counts
    finally:
        conn.row_factory = old_row_factory
