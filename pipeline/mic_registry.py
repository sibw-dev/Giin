# -*- coding: utf-8 -*-
"""Official MIC (総務省) political organization registry parser & cached lookup (Track [DP-FM-MECE-Org-Category])."""

from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

from .domain import PREF_NAME_TO_CODE

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIST_DIR = REPO_ROOT / "Reports" / "List" / "20251231"
DEFAULT_CACHE_PATH = REPO_ROOT / "pipeline" / "cleansing" / "dictionaries" / "mic_org_registry_20251231.json"

# Canonical clause ordering for 国会議員関係政治団体区分
CLAUSE_ORDER: Tuple[str, ...] = ("1号", "2号", "3号", "みなし1号")

# Known R7 party HQ aliases linking report names / entity names to official MIC 政党 entries
KNOWN_PARTY_ALIASES: Tuple[str, ...] = (
    "れいわ新選組",
    "日本共産党",
    "日本共産党中央委員会",
    "自由民主党",
    "自由民主党本部",
    "立憲民主党",
    "公明党",
    "日本維新の会",
    "国民民主党",
    "参政党",
    "社会民主党",
    "日本保守党",
    "チームみらい",
    "中道改革連合",
    "いのちの党",
    "みんなでつくる党",
    "ＮＨＫから国民を守る党",
    "NHKから国民を守る党",
)

# Known short/alias forms for official MIC 政治資金団体 entries
KNOWN_FUND_ORG_ALIASES: Tuple[str, ...] = (
    "国民政治協会",
    "一般財団法人国民政治協会",
    "国民改革懇話会",
    "未来創造党",
)

_PARENS_RE = re.compile(r"[（(][^）)]*[）)]")
_SECTION_HDR_RE = re.compile(r"^【.*】$")


def normalize_registry_name(name: str) -> str:
    """Normalize political org name for exact dictionary lookup against the MIC registry."""
    s = unicodedata.normalize("NFKC", name or "")
    s = s.replace("\r", " ").replace("\n", " ")
    s = _PARENS_RE.sub("", s)
    s = re.sub(r"[\s\u3000]+", "", s)
    return s.strip()


def _resolve_pref_code(raw_pref: str) -> str:
    """Resolve prefectural election commission label (e.g. '岡山県', '東京都') to 2-digit pref_code."""
    s = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", raw_pref or ""))
    if not s:
        return ""
    if s in ("総務省", "総務大臣", "全国"):
        return "00"
    if s in PREF_NAME_TO_CODE:
        return PREF_NAME_TO_CODE[s]
    for pname, pcode in PREF_NAME_TO_CODE.items():
        if pname and pname in s:
            return pcode
    return ""


def normalize_clause_token(raw_clause: str) -> str:
    """Normalize MIC clause label (e.g. '１・３（主）', '３（構）') to canonical '・'-joined string."""
    s = unicodedata.normalize("NFKC", raw_clause or "")
    found: Set[str] = set()
    if "みなし" in s:
        found.add("みなし1号")
    # Remove parenthetical annotations like (主) / (構)
    s_clean = _PARENS_RE.sub("", s)
    if re.search(r"(?<!\d)1(?!\d)", s_clean) and "みなし1号" not in s_clean:
        found.add("1号")
    if re.search(r"(?<!\d)2(?!\d)", s_clean):
        found.add("2号")
    if re.search(r"(?<!\d)3(?!\d)", s_clean):
        found.add("3号")
    return "・".join(c for c in CLAUSE_ORDER if c in found)


def merge_clause_strings(*items: str) -> str:
    """Merge multiple clause strings into a single canonically ordered '・'-joined string."""
    found: Set[str] = set()
    for it in items:
        if not it:
            continue
        s = unicodedata.normalize("NFKC", str(it))
        if "みなし1号" in s or "みなし" in s:
            found.add("みなし1号")
            s = s.replace("みなし1号", "").replace("みなし", "")
        if "1号" in s or re.search(r"(?<!\d)1(?!\d)", s):
            found.add("1号")
        if "2号" in s or re.search(r"(?<!\d)2(?!\d)", s):
            found.add("2号")
        if "3号" in s or re.search(r"(?<!\d)3(?!\d)", s):
            found.add("3号")
    return "・".join(c for c in CLAUSE_ORDER if c in found)


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    return str(val).replace("\r", "").replace("\n", " ").strip()


def _is_header_or_section_row(first_cell: str) -> bool:
    c = normalize_registry_name(first_cell)
    if not c:
        return True
    if _SECTION_HDR_RE.match(c):
        return True
    if c in ("名称", "氏名", "団体名", "合計"):
        return True
    return False


def _iter_pdf_table_rows(pdf_path: Path) -> List[List[str]]:
    import pdfplumber

    rows: List[List[str]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tbl = page.extract_table()
            if not tbl:
                continue
            for r in tbl:
                if not r:
                    continue
                rows.append([_clean_cell(c) for c in r])
    return rows


from .io_utils import sha256_file as _file_sha256


def parse_mic_registry_dir(list_dir: Path = DEFAULT_LIST_DIR) -> Dict[str, Any]:
    """Parse all distinct MIC registry PDFs in list_dir into normalized lookup structures."""
    list_dir = Path(list_dir)
    if not list_dir.exists():
        raise FileNotFoundError(f"MIC registry directory not found: {list_dir}")

    parties: Set[str] = set()
    political_fund_orgs: Set[str] = set()
    party_branches: Set[str] = set()
    other_orgs: Dict[str, Dict[str, int]] = {}
    fund_mgmt_orgs: Set[str] = set()
    diet_fund_mgmt_orgs: Set[str] = set()
    diet_related_orgs: Dict[str, str] = {}
    org_person_map: Dict[str, Dict[str, str]] = {}

    # Jurisdiction-qualified maps (pref_code = '00' for MIC, '01'..'47' for prefectures)
    fund_mgmt_orgs_by_pref: Set[str] = set()
    diet_fund_mgmt_orgs_by_pref: Set[str] = set()
    diet_related_orgs_by_pref: Dict[str, str] = {}
    org_person_by_pref_map: Dict[str, List[Dict[str, str]]] = {}

    _CID_KANJI_MAP = {
        "(cid:22184)": "辻",
        "(cid:22191)": "逢",
    }

    def _norm_person_display(raw_nm: str) -> str:
        s = unicodedata.normalize("NFKC", raw_nm or "").replace("\r", " ").replace("\n", " ")
        for cid_tok, ch in _CID_KANJI_MAP.items():
            if cid_tok in s:
                s = s.replace(cid_tok, ch)
        return re.sub(r"[\s\u3000]+", " ", s).strip()

    def _house_to_office(raw_h: str) -> str:
        h = unicodedata.normalize("NFKC", raw_h or "").strip()
        if h in ("衆", "衆議院", "衆議院議員"):
            return "衆議院議員"
        if h in ("参", "参議院", "参議院議員"):
            return "参議院議員"
        return h

    def _record_org_person(
        org_key: str,
        person_name: str,
        office_str: str,
        source_tag: str,
        *,
        pref_code: str = "",
        constituency: str = "",
        prefer_override: bool = False,
    ) -> None:
        if not org_key or not person_name:
            return
        cur = org_person_map.get(org_key)
        if cur is None:
            org_person_map[org_key] = {"name": person_name, "office": office_str, "source": source_tag}
        elif prefer_override:
            eff_office = office_str or cur.get("office", "")
            org_person_map[org_key] = {"name": person_name, "office": eff_office, "source": source_tag}
        elif not cur.get("office") and office_str:
            cur["office"] = office_str

        if pref_code:
            pkey = f"{pref_code}|{org_key}"
            entries = org_person_by_pref_map.setdefault(pkey, [])
            person_compact = re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", person_name))
            matched_entry = next(
                (
                    e
                    for e in entries
                    if re.sub(r"[\s\u3000]+", "", unicodedata.normalize("NFKC", e.get("name", ""))) == person_compact
                ),
                None,
            )
            if matched_entry is None:
                entries.append(
                    {
                        "name": person_name,
                        "office": office_str,
                        "constituency": constituency,
                        "source": source_tag,
                    }
                )
            else:
                if not matched_entry.get("office") and office_str:
                    matched_entry["office"] = office_str
                if not matched_entry.get("constituency") and constituency:
                    matched_entry["constituency"] = constituency
                if prefer_override:
                    matched_entry["source"] = source_tag

    raw_counts: Dict[str, int] = {}

    # 1. 政党.pdf
    p_party = list_dir / "政党.pdf"
    if p_party.exists():
        cnt = 0
        for row in _iter_pdf_table_rows(p_party):
            if not row or _is_header_or_section_row(row[0]):
                continue
            nm = normalize_registry_name(row[0])
            if nm:
                parties.add(nm)
                cnt += 1
        raw_counts["政党"] = cnt
    for alias in KNOWN_PARTY_ALIASES:
        na = normalize_registry_name(alias)
        if na:
            parties.add(na)

    # 2. 政治資金団体.pdf
    p_fund = list_dir / "政治資金団体.pdf"
    if p_fund.exists():
        cnt = 0
        for row in _iter_pdf_table_rows(p_fund):
            if not row or _is_header_or_section_row(row[0]):
                continue
            # Cell has e.g. '一般財団法人国民政治協会\n（自由民主党本部）'
            nm = normalize_registry_name(row[0])
            if nm:
                political_fund_orgs.add(nm)
                cnt += 1
        raw_counts["政治資金団体"] = cnt
    for alias in KNOWN_FUND_ORG_ALIASES:
        na = normalize_registry_name(alias)
        if na:
            political_fund_orgs.add(na)

    # 3. 政党の支部.pdf
    p_branch = list_dir / "政党の支部.pdf"
    if p_branch.exists():
        cnt = 0
        for row in _iter_pdf_table_rows(p_branch):
            if not row or _is_header_or_section_row(row[0]):
                continue
            nm = normalize_registry_name(row[0])
            if nm:
                party_branches.add(nm)
                cnt += 1
        raw_counts["政党の支部"] = cnt

    # 4. その他の政治団体.pdf
    p_other = list_dir / "その他の政治団体.pdf"
    if p_other.exists():
        cnt = 0
        for row in _iter_pdf_table_rows(p_other):
            if not row or _is_header_or_section_row(row[0]):
                continue
            nm = normalize_registry_name(row[0])
            if not nm:
                continue
            shitei = row[5] if len(row) >= 6 else ""
            is_fm = 1 if ("有" in shitei) else 0
            prev_fm = other_orgs.get(nm, {}).get("is_fund_mgmt", 0)
            other_orgs[nm] = {"is_fund_mgmt": 1 if (prev_fm or is_fm) else 0}
            if is_fm:
                fund_mgmt_orgs.add(nm)
                fund_mgmt_orgs_by_pref.add(f"00|{nm}")
            cnt += 1
        raw_counts["その他の政治団体"] = cnt

    # 5. 資金管理団体.pdf (総務大臣届出 = pref_code '00')
    p_fm = list_dir / "資金管理団体.pdf"
    if p_fm.exists():
        cnt = 0
        last_nm, last_off = "", ""
        for row in _iter_pdf_table_rows(p_fm):
            if len(row) < 3:
                continue
            c0_norm = normalize_registry_name(row[0])
            if _SECTION_HDR_RE.match(c0_norm):
                last_nm, last_off = "", ""
                continue
            if c0_norm == "氏名" or "資金管理団体名" in row[2]:
                continue
            if row[0].strip():
                last_nm = _norm_person_display(row[0])
                last_off = ""
            if row[1].strip():
                last_off = unicodedata.normalize("NFKC", row[1]).replace("\r", "").replace("\n", " ").strip()
            nm = normalize_registry_name(row[2])
            if nm:
                fund_mgmt_orgs.add(nm)
                fund_mgmt_orgs_by_pref.add(f"00|{nm}")
                _record_org_person(nm, last_nm, last_off, "資金管理団体.pdf", pref_code="00", prefer_override=False)
                cnt += 1
        raw_counts["資金管理団体"] = cnt

    # 6. 国会議員関係_資金管理団体.pdf (skip 国会議員関係_政治資金団体.pdf if byte-identical)
    p_diet_fm = list_dir / "国会議員関係_資金管理団体.pdf"
    p_diet_pf_dup = list_dir / "国会議員関係_政治資金団体.pdf"
    skip_dup = p_diet_fm.exists() and p_diet_pf_dup.exists() and _file_sha256(p_diet_fm) == _file_sha256(p_diet_pf_dup)
    raw_counts["dup_skipped_国会議員関係_政治資金団体"] = 1 if skip_dup else 0
    if p_diet_fm.exists():
        cnt = 0
        last_nm, last_off, last_const = "", "", ""
        for row in _iter_pdf_table_rows(p_diet_fm):
            if len(row) < 6:
                continue
            c0 = normalize_registry_name(row[0])
            if _SECTION_HDR_RE.match(c0):
                last_nm, last_off, last_const = "", "", ""
                continue
            if c0 == "氏名" or (not c0 and normalize_registry_name(row[3]) == "団体名"):
                continue
            if row[0].strip():
                last_nm = _norm_person_display(row[0])
                last_off = ""
                last_const = ""
            if row[1].strip():
                last_off = _house_to_office(row[1])
            if row[2].strip():
                last_const = _norm_person_display(row[2])
            # Column 3 = 総務大臣届出 団体名 (pref_code='00')
            nm_mic = normalize_registry_name(row[3])
            if nm_mic and nm_mic not in ("団体名",):
                fund_mgmt_orgs.add(nm_mic)
                diet_fund_mgmt_orgs.add(nm_mic)
                fund_mgmt_orgs_by_pref.add(f"00|{nm_mic}")
                diet_fund_mgmt_orgs_by_pref.add(f"00|{nm_mic}")
                _record_org_person(
                    nm_mic, last_nm, last_off, "国会議員関係_資金管理団体.pdf",
                    pref_code="00", constituency=last_const, prefer_override=True,
                )
                cnt += 1
            # Column 4 = 届出先選管, Column 5 = 都道府県選管届出 団体名
            nm_pref = normalize_registry_name(row[5])
            if nm_pref and nm_pref not in ("団体名",):
                pc_pref = _resolve_pref_code(row[4])
                fund_mgmt_orgs.add(nm_pref)
                diet_fund_mgmt_orgs.add(nm_pref)
                if pc_pref:
                    fund_mgmt_orgs_by_pref.add(f"{pc_pref}|{nm_pref}")
                    diet_fund_mgmt_orgs_by_pref.add(f"{pc_pref}|{nm_pref}")
                _record_org_person(
                    nm_pref, last_nm, last_off, "国会議員関係_資金管理団体.pdf",
                    pref_code=pc_pref, constituency=last_const, prefer_override=True,
                )
                cnt += 1
        raw_counts["国会議員関係_資金管理団体"] = cnt

    # 7. 国会議員関係_政治団体（総務省）.pdf (fallback to legacy name 国会議員関係_政治団体.pdf; pref_code='00')
    p_diet_org = list_dir / "国会議員関係_政治団体（総務省）.pdf"
    if not p_diet_org.exists():
        p_diet_org = list_dir / "国会議員関係_政治団体.pdf"
    if p_diet_org.exists():
        cnt = 0
        last_nm, last_off = "", ""
        for row in _iter_pdf_table_rows(p_diet_org):
            if len(row) < 4:
                continue
            c0_norm = normalize_registry_name(row[0])
            if _SECTION_HDR_RE.match(c0_norm):
                last_nm, last_off = "", ""
                continue
            c2 = normalize_registry_name(row[2])
            if not c2 or "国会議員関係政治団体名" in c2:
                continue
            if row[0].strip():
                last_nm = _norm_person_display(row[0])
                last_off = ""
            if row[1].strip():
                last_off = _house_to_office(row[1])
            cl = normalize_clause_token(row[3])
            existing = diet_related_orgs.get(c2, "")
            diet_related_orgs[c2] = merge_clause_strings(existing, cl)
            pkey_mic = f"00|{c2}"
            diet_related_orgs_by_pref[pkey_mic] = merge_clause_strings(diet_related_orgs_by_pref.get(pkey_mic, ""), cl)
            _record_org_person(c2, last_nm, last_off, "国会議員関係_政治団体（総務省）.pdf", pref_code="00", prefer_override=True)
            cnt += 1
        raw_counts["国会議員関係_政治団体（総務省）"] = cnt

    # 8. 国会議員関係_政治団体（都道府県）.pdf (cols: 氏名, 衆・参, 選挙区, 総務団体名, 総務区分, 届出先選管, 都道府県団体名, 都道府県区分)
    p_diet_pref = list_dir / "国会議員関係_政治団体（都道府県）.pdf"
    if p_diet_pref.exists():
        cnt_mic = 0
        cnt_pref = 0
        last_nm, last_off, last_const = "", "", ""
        for row in _iter_pdf_table_rows(p_diet_pref):
            if len(row) < 8:
                continue
            c0 = normalize_registry_name(row[0])
            c3 = normalize_registry_name(row[3])
            if _SECTION_HDR_RE.match(c0):
                last_nm, last_off, last_const = "", "", ""
                continue
            if c0 == "氏名" or c3 == "団体名":
                continue
            if row[0].strip():
                last_nm = _norm_person_display(row[0])
                last_off = ""
                last_const = ""
            if row[1].strip():
                last_off = _house_to_office(row[1])
            if row[2].strip():
                last_const = _norm_person_display(row[2])
            # MIC column pair (row[3], row[4]) -> pref_code='00'
            if c3 and c3 != "団体名":
                cl_mic = normalize_clause_token(row[4])
                diet_related_orgs[c3] = merge_clause_strings(diet_related_orgs.get(c3, ""), cl_mic)
                pkey_mic = f"00|{c3}"
                diet_related_orgs_by_pref[pkey_mic] = merge_clause_strings(diet_related_orgs_by_pref.get(pkey_mic, ""), cl_mic)
                _record_org_person(
                    c3, last_nm, last_off, "国会議員関係_政治団体（都道府県）.pdf",
                    pref_code="00", constituency=last_const, prefer_override=True,
                )
                cnt_mic += 1
            # Prefectural column pair (row[5]=届出先選管, row[6]=団体名, row[7]=区分)
            c6 = normalize_registry_name(row[6])
            if c6 and c6 != "団体名":
                pc_pref = _resolve_pref_code(row[5])
                cl_pref = normalize_clause_token(row[7])
                diet_related_orgs[c6] = merge_clause_strings(diet_related_orgs.get(c6, ""), cl_pref)
                if pc_pref:
                    pkey_pref = f"{pc_pref}|{c6}"
                    diet_related_orgs_by_pref[pkey_pref] = merge_clause_strings(diet_related_orgs_by_pref.get(pkey_pref, ""), cl_pref)
                _record_org_person(
                    c6, last_nm, last_off, "国会議員関係_政治団体（都道府県）.pdf",
                    pref_code=pc_pref, constituency=last_const, prefer_override=True,
                )
                cnt_pref += 1
        raw_counts["国会議員関係_政治団体（都道府県）_総務"] = cnt_mic
        raw_counts["国会議員関係_政治団体（都道府県）_都道府県"] = cnt_pref

    # Ensure every diet fund management org is marked as diet-related (clause left empty if not in either diet-org list)
    for nm in diet_fund_mgmt_orgs:
        if nm not in diet_related_orgs:
            diet_related_orgs[nm] = ""
    for pkey in diet_fund_mgmt_orgs_by_pref:
        if pkey not in diet_related_orgs_by_pref:
            diet_related_orgs_by_pref[pkey] = ""

    return {
        "source_dir": str(list_dir),
        "raw_counts": raw_counts,
        "parties": sorted(parties),
        "political_fund_orgs": sorted(political_fund_orgs),
        "party_branches": sorted(party_branches),
        "other_orgs": dict(sorted(other_orgs.items())),
        "fund_mgmt_orgs": sorted(fund_mgmt_orgs),
        "diet_fund_mgmt_orgs": sorted(diet_fund_mgmt_orgs),
        "diet_related_orgs": dict(sorted(diet_related_orgs.items())),
        "org_person_map": dict(sorted(org_person_map.items())),
        "fund_mgmt_orgs_by_pref": sorted(fund_mgmt_orgs_by_pref),
        "diet_fund_mgmt_orgs_by_pref": sorted(diet_fund_mgmt_orgs_by_pref),
        "diet_related_orgs_by_pref": dict(sorted(diet_related_orgs_by_pref.items())),
        "org_person_by_pref_map": dict(sorted(org_person_by_pref_map.items())),
    }


def build_and_save_mic_registry_cache(
    list_dir: Path = DEFAULT_LIST_DIR,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> Dict[str, Any]:
    """Parse official MIC registry PDFs and atomically save the JSON cache."""
    data = parse_mic_registry_dir(list_dir)
    cache_path = Path(cache_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp_path, cache_path)
    load_mic_registry.cache_clear()
    return data


@lru_cache(maxsize=4)
def load_mic_registry(cache_path: Optional[str] = None) -> Dict[str, Any]:
    """Load the cached MIC registry as fast lookup sets/dicts."""
    path = Path(cache_path) if cache_path else DEFAULT_CACHE_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"MIC registry cache not found: {path}. Run 'python -m pipeline.mic_registry' first."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        "source_dir": raw.get("source_dir", ""),
        "raw_counts": raw.get("raw_counts", {}),
        "parties": frozenset(raw.get("parties", ())),
        "political_fund_orgs": frozenset(raw.get("political_fund_orgs", ())),
        "party_branches": frozenset(raw.get("party_branches", ())),
        "other_orgs": dict(raw.get("other_orgs", {})),
        "fund_mgmt_orgs": frozenset(raw.get("fund_mgmt_orgs", ())),
        "diet_fund_mgmt_orgs": frozenset(raw.get("diet_fund_mgmt_orgs", ())),
        "diet_related_orgs": dict(raw.get("diet_related_orgs", {})),
        "org_person_map": dict(raw.get("org_person_map", {})),
        "fund_mgmt_orgs_by_pref": frozenset(raw.get("fund_mgmt_orgs_by_pref", ())),
        "diet_fund_mgmt_orgs_by_pref": frozenset(raw.get("diet_fund_mgmt_orgs_by_pref", ())),
        "diet_related_orgs_by_pref": dict(raw.get("diet_related_orgs_by_pref", {})),
        "org_person_by_pref_map": dict(raw.get("org_person_by_pref_map", {})),
    }


def main() -> None:
    data = build_and_save_mic_registry_cache()
    print(f"[MIC_REGISTRY] Saved cache to {DEFAULT_CACHE_PATH}")
    print(f"[MIC_REGISTRY] raw_counts={data['raw_counts']}")
    print(
        f"[MIC_REGISTRY] unique keys: parties={len(data['parties'])}, "
        f"political_fund_orgs={len(data['political_fund_orgs'])}, "
        f"party_branches={len(data['party_branches'])}, "
        f"other_orgs={len(data['other_orgs'])}, "
        f"fund_mgmt_orgs={len(data['fund_mgmt_orgs'])}, "
        f"diet_fund_mgmt_orgs={len(data['diet_fund_mgmt_orgs'])}, "
        f"diet_related_orgs={len(data['diet_related_orgs'])}, "
        f"org_person_map={len(data['org_person_map'])}"
    )


if __name__ == "__main__":
    main()
