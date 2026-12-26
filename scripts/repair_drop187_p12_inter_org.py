# -*- coding: utf-8 -*-
"""Drop 187: P1/P2 inter-org omission & counterparty_missing Shift-Left repair ($0, 100% local).

Passes:
  - Pass 1 (Targeted L0 re-OCR of P1/P2 form_15 / form_16 problem pages):
      Re-OCRs ONLY P1 (13 parties) & P2 (3 political fund orgs) form_15/form_16 pages
      containing truncated 2-line names, strikethrough garbage, P-entity party names, or NULL amounts.
      Uses enhanced NdlOcrEngine (2-line narrow-gap band split + tight X-span strikethrough detection)
      with selective RapidOcrEngine(PPOCRV6, intra_threads=2) second opinion for pages that still have
      NULL/implausible amounts or severe garbage. Rejects any page whose valid detail count drops < 70%.
  - Pass 2 (P1/P2 counterpart form_05 gap resolution):
      (2a) Deterministic parent-party entity_id link for existing form_05_grant_income rows where
           grantor_name_raw is '政党交付金'/'本部交付金'/'支部交付金' and entity_id IS NULL,
           guarded by recipient org party prefix AND non-contradicting HQ address.
      (2b) Local gap-page extraction for P1/P2 omission counterpart reports with grant_income_total > 0
           and 0 rows in form_05_grant_income (scans unclassified pages 2..min(total_pages, 15), cap 10/report).
  - Pass 3 (L1 re-cleansing, exact-normalized duplicate D-cluster merge, strict truncated-branch resolution):
      - Re-cleanses form_05/07/15/16 rows affected by Drop 187 L1 rules or misclassified as P-entity.
      - Safely clusters exact duplicate political_org entities (kanji->arabic numerals, hyphen stripped,
        same pref/compatible pref '00') via entity_id_aliases + entity_clusters.
      - Resolves remaining truncated party branch names (len >= 9) ONLY via:
        (Rule 1) unique prefix match in digitized orgs (1 candidate, same party/pref/number), OR
        (Rule 2) 1:1 exact opposite-side amount anchor among 2..5 prefix candidates (same party/pref/house).
      - Hard guard: NEVER merges across differing party, prefecture, house/proportional type, or branch number.
  - Pass 4 (Review CSV export to scratch dir):
      - p12_alias_candidates_for_review.csv (same-amount unmatched opposite pairs for human approval)
      - p12_missing_catalog_subpages.csv (likely missing prefecture catalog subpages)

Safety invariants:
  - Cost $0.00 (no paid API).
  - NEVER modifies form_02_summary or form_13_expense_summary.
  - WAL mode, timeout=30.0, chunked commits every 50 items.
  - Drop 179 entity_sequences bidirectional sync before/after any ID allocation.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
import multiprocessing
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import unicodedata

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.base_db.inserters import _insert_detail_row
from pipeline.base_db.metadata import _parse_era_to_iso
from pipeline.cleansing import AbrGeocoderResolver, clean_address, clean_name
from pipeline.cleansing.name import is_ditto_token, is_non_entity_reference_name, is_subtotal_leak_name
from pipeline.entity_id import (
    LocalNtaCorporateResolver,
    register_or_get_entity,
    sync_entity_sequences,
)
from pipeline.entity_id.registry import merge_entities_cluster
from pipeline.extractor import NdlOcrEngine, PdfDocumentCache, RapidOcrEngine, extract_page_raw
from pipeline.io_utils import configure_utf8_stdio, utc_now_iso
from pipeline.org_matching import build_political_org_reconcile_key
from pipeline.paths import get_default_base_db, get_default_batch_db, get_private_data_dir

configure_utf8_stdio()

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

PARTY_PREFIXES: Tuple[str, ...] = (
    "自由民主党", "立憲民主党", "公明党", "日本維新の会", "国民民主党",
    "日本共産党", "参政党", "れいわ新選組", "いのちの党", "社会民主党",
    "日本保守党", "チームみらい", "みんなでつくる党",
)

# Known HQ address keywords for strict non-contradiction guard on generic '政党交付金' rows
PARTY_HQ_ADDR_HINT: Dict[str, Tuple[str, ...]] = {
    "自由民主党": ("永田町1-11-23", "永田町一丁目11", "永田町"),
    "公明党": ("南元町17", "南元町", "信濃町"),
    "日本共産党": ("千駄ヶ谷4-26-7", "千駄ヶ谷", "千駄ケ谷"),
    "立憲民主党": ("平河町", "永田町", "赤坂"),
    "国民民主党": ("永田町", "平河町", "赤坂"),
    "日本維新の会": ("島之内", "中央区", "永田町", "大阪"),
    "参政党": ("北青山", "赤坂", "港区", "南青山", "永田町"),
    "社会民主党": ("永田町", "四谷", "新宿"),
    "れいわ新選組": ("永田町", "港区", "千代田区", "赤坂", "新宿"),
    "日本保守党": ("虎ノ門", "港区", "永田町", "千代田区"),
}

TABLES: Dict[int, Dict[str, str]] = {
    5: {"table": "form_05_grant_income", "name": "grantor_name_raw", "addr": "office_address_raw", "occ": "", "item": ""},
    7: {"table": "form_07_donations", "name": "donor_name_raw", "addr": "address_raw", "occ": "occupation_raw", "item": "donor_category"},
    15: {"table": "form_15_political_expenses", "name": "payee_name_raw", "addr": "address_raw", "occ": "", "item": "item_category"},
    16: {"table": "form_16_grants_detail", "name": "recipient_name_raw", "addr": "office_address_raw", "occ": "", "item": "expense_item_raw"},
}

GENERIC_GRANTOR_TOKENS = frozenset({
    "政党交付金", "本部交付金", "政党支部交付金", "交付金", "支部交付金",
    "政党交付金交付金", "政党交付金（支部交付金）", "政党本部交付金",
})

_KANJI_MP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "〇": 0, "零": 0}
_KANJI_MULT = {"十": 10, "百": 100}
_PREF_RE = re.compile(r"(北海道|東京都|大阪府|京都府|(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県)")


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
    s = re.sub(r"^(?:立憲民主党|自由民主党|公明党|日本維新の会|国民民主党)参議院比例(区)?第(\d)(\d)(総支部|支部)$", r"\g<0>", s)
    s = _kanji_num_to_arabic(s)
    return s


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


def _pick_amount(row: Dict[str, Any]) -> Optional[int]:
    if row.get("amount") is not None:
        try:
            return int(row["amount"])
        except Exception:
            pass
    cands = row.get("amount_candidates") or []
    if cands:
        try:
            return int(cands[0])
        except Exception:
            pass
    return None


def _score_extraction(raw_rows: List[Dict[str, Any]]) -> Tuple[int, int, int, int, int]:
    """Higher tuple is better: (valid_dt_and_nm, valid_nonnull_amt, -bad_trunc_or_garbage, -null_amt, -large_spike)."""
    valid_dt_nm = 0
    nonnull_amt = 0
    bad_name = 0
    null_amt = 0
    large_spike = 0
    for r in raw_rows or []:
        rk = str(r.get("row_kind") or "detail")
        if rk != "detail":
            continue
        amt = _pick_amount(r)
        nm_raw = str(r.get("payer_or_payee") or "").strip()
        dt = r.get("date_str")
        if amt is None:
            null_amt += 1
        elif amt > 0:
            nonnull_amt += 1
            if amt >= 100_000_000:
                large_spike += 1
        if dt and nm_raw:
            valid_dt_nm += 1
        cn = clean_name(nm_raw).cleaned_text if nm_raw else ""
        if cn.endswith(("選挙", "参議院比", "衆議院比", "支部連", "総支部連", "選挙区支")):
            bad_name += 1
        elif not cn or is_non_entity_reference_name(cn):
            bad_name += 1
        elif " " in nm_raw and len(nm_raw) >= 22 and not re.search(r"(?:区支部|連合会|総支部|青年|女性)", nm_raw):
            bad_name += 1
    return (valid_dt_nm, nonnull_amt, -bad_name, -null_amt, -large_spike)


def _open_rw(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _append_flag(existing: Optional[str], flag: str) -> str:
    try:
        arr = json.loads(existing) if existing else []
        if not isinstance(arr, list):
            arr = [str(arr)]
    except Exception:
        arr = []
    if flag not in arr:
        arr.append(flag)
    return json.dumps(arr, ensure_ascii=False)


def _get_p12_info(base: sqlite3.Connection) -> Tuple[Dict[int, Tuple[str, str, str]], Dict[str, str]]:
    """Return (ruid -> (unique_entity_id, org_name, org_category), party_key -> canonical_party_entity_id)."""
    p12_by_ruid: Dict[int, Tuple[str, str, str]] = {}
    party_head_eid: Dict[str, str] = {}
    for r in base.execute(
        """
        SELECT rep.report_uid, o.entity_id, ec.unique_entity_id, o.org_name, o.org_category
          FROM core_organizations o
          JOIN entity_clusters ec ON ec.entity_id = o.entity_id
          JOIN core_reports rep ON rep.org_entity_id = o.entity_id AND rep.fiscal_year = 'R7'
         WHERE o.org_category IN ('政党', '政治資金団体')
         ORDER BY CASE WHEN o.pref_code = '00' THEN 0 ELSE 1 END, rep.report_uid DESC
        """
    ).fetchall():
        p12_by_ruid[int(r["report_uid"])] = (
            str(r["unique_entity_id"]),
            str(r["org_name"] or ""),
            str(r["org_category"] or ""),
        )
        if str(r["org_category"]) == "政党":
            pk = _extract_party(str(r["org_name"] or ""))
            if pk and pk not in party_head_eid:
                party_head_eid[pk] = str(r["entity_id"])
    return p12_by_ruid, party_head_eid


def _resolve_entity_safe(
    conn: sqlite3.Connection,
    name_raw: str,
    addr_raw: str,
    occ_raw: str,
    section_type: str,
    abr: AbrGeocoderResolver,
    nta: LocalNtaCorporateResolver,
    dry_run: bool,
) -> Dict[str, Any]:
    nf = clean_name(name_raw)
    af = clean_address(addr_raw, resolver=abr) if addr_raw else None
    cleaned_nm = nf.cleaned_text
    ent_key = nf.entity_key
    cleaned_addr = af.cleaned_text if af else ""
    addr_key = af.entity_key if af else ""
    postal = str(af.extra.get("postal_code") or "") if af else ""
    pref = str(af.extra.get("prefecture") or "") if af else ""
    pref_code = PREF_TO_JIS.get(pref, "00")

    eid: Optional[str] = None
    skip = (
        not ent_key
        or is_ditto_token(name_raw)
        or is_subtotal_leak_name(name_raw)
        or is_non_entity_reference_name(cleaned_nm)
    )
    if not skip and not dry_run:
        is_pol = bool(nf.extra.get("is_political_org_hint")) or ("その5" in section_type)
        is_org = bool(nf.extra.get("is_organization")) or ("その5" in section_type) or ("その16" in section_type)
        ent_type = "political_org" if is_pol else ("corporation" if is_org else "individual")
        if pref_code == "00" and ent_type == "political_org":
            npref = _extract_pref(cleaned_nm)
            if npref:
                pref_code = PREF_TO_JIS.get(npref, "00")
                pref = npref
        eid = register_or_get_entity(
            conn,
            entity_type=ent_type,
            canonical_name=cleaned_nm,
            entity_key=ent_key,
            prefecture=pref,
            address=cleaned_addr,
            address_key=addr_key,
            occupation="" if is_org else occ_raw,
            pref_code=pref_code,
            resolver=nta,
            is_private=True,
        )
    return {
        "cleaned_name": cleaned_nm,
        "name_entity_key": ent_key,
        "cleaned_address": cleaned_addr,
        "address_entity_key": addr_key,
        "postal_code": postal,
        "prefecture": pref,
        "cleaned_occupation": "" if nf.extra.get("is_organization") else occ_raw,
        "entity_id": eid,
        "nf": nf,
    }


_W_NDL: Any = None
_W_RAPID: Any = None
_W_CACHE: Any = None
_W_DEV: str = "cpu"
_W_THREADS: int = 2


def _init_p1_worker(device_queue: Any) -> None:
    global _W_NDL, _W_RAPID, _W_CACHE, _W_DEV, _W_THREADS
    import os as _os

    _os.environ["OMP_NUM_THREADS"] = "2"
    _os.environ["OPENBLAS_NUM_THREADS"] = "2"
    _os.environ["MKL_NUM_THREADS"] = "2"
    dev, threads = device_queue.get()
    _W_DEV = str(dev)
    _W_THREADS = max(1, min(int(threads or 2), 2))
    _W_CACHE = PdfDocumentCache()
    _W_NDL = NdlOcrEngine(device=_W_DEV, intra_threads=_W_THREADS)
    _W_RAPID = None


def _run_p1_worker_task(task: Tuple[int, int, int, int, str, str]) -> Dict[str, Any]:
    global _W_RAPID
    fno, ruid, fid, pno, sec_type, fp = task
    try:
        res_best = extract_page_raw(_W_CACHE, _W_NDL, fid, fp, pno, force_form_no=fno)
        eng_used = "ndl"
        raw_best = list(res_best.raw_rows or [])
        pt_best = res_best.page_total
        best_score = _score_extraction(raw_best)
        need_v6 = fno == 16 and (best_score[3] < 0 or best_score[4] < 0 or best_score[2] < 0)
        if need_v6:
            if _W_RAPID is None:
                _W_RAPID = RapidOcrEngine(intra_threads=2)
            res_v6 = extract_page_raw(_W_CACHE, _W_RAPID, fid, fp, pno, force_form_no=fno)
            v6_score = _score_extraction(res_v6.raw_rows or [])
            if v6_score > best_score:
                raw_best = list(res_v6.raw_rows or [])
                pt_best = res_v6.page_total
                best_score = v6_score
                eng_used = "ppocrv6"
        return {
            "ok": True,
            "fno": fno, "ruid": ruid, "fid": fid, "pno": pno, "sec_type": sec_type,
            "eng": eng_used, "dev": _W_DEV, "raw_rows": raw_best, "page_total": pt_best, "score": best_score,
        }
    except Exception as exc:
        return {"ok": False, "fno": fno, "ruid": ruid, "fid": fid, "pno": pno, "err": str(exc)}


def run_pass1_p12_reocr(
    base: sqlite3.Connection,
    p12_by_ruid: Dict[int, Tuple[str, str, str]],
    abr: AbrGeocoderResolver,
    nta: LocalNtaCorporateResolver,
    *,
    dry_run: bool,
    max_pages: int = 0,
    workers: int = 4,
) -> Dict[str, int]:
    stats = Counter()
    p12_ruids = sorted(p12_by_ruid.keys())
    if not p12_ruids:
        return dict(stats)
    ph = ",".join("?" for _ in p12_ruids)

    targets: List[Tuple[int, int, int, int, str]] = []
    # form_15 (skip pages already adopted by DROP187_REOCR_)
    done_15 = {
        (int(r[0]), int(r[1]), int(r[2]))
        for r in base.execute(
            f"SELECT DISTINCT report_uid, file_id, page_no FROM form_15_political_expenses WHERE report_uid IN ({ph}) AND confidence_flags LIKE '%DROP187_REOCR_%'",
            p12_ruids,
        ).fetchall()
    }
    for r in base.execute(
        f"""
        SELECT report_uid, file_id, page_no, COUNT(*) AS n
          FROM form_15_political_expenses
         WHERE report_uid IN ({ph}) AND row_kind = 'detail'
           AND (
             payee_name_raw LIKE '%選挙' OR payee_name_raw LIKE '%参議院比' OR payee_name_raw LIKE '%衆議院比'
             OR payee_name_raw LIKE '%支部連' OR payee_name_raw LIKE '%総支部連' OR payee_name_raw LIKE '%選挙区支'
             OR payee_name_raw LIKE '%挙選%' OR payee_name_raw LIKE '%自由県%' OR payee_name_raw LIKE '%区支部%'
             OR (entity_id LIKE 'P%' AND (payee_name_raw LIKE '%自由民主%' OR payee_name_raw LIKE '%立憲%' OR payee_name_raw LIKE '%維新%' OR payee_name_raw LIKE '%公明%' OR payee_name_raw LIKE '%国民民主%' OR payee_name_raw LIKE '%参政%' OR payee_name_raw LIKE '%共産%' OR payee_name_raw LIKE '%社民%' OR payee_name_raw LIKE '%選挙%'))
             OR amount IS NULL
           )
         GROUP BY report_uid, file_id, page_no
         ORDER BY report_uid, file_id, page_no
        """,
        p12_ruids,
    ).fetchall():
        key = (int(r["report_uid"]), int(r["file_id"]), int(r["page_no"]))
        if key not in done_15:
            targets.append((15, key[0], key[1], key[2], "その15（政治活動費の内訳）"))
    # form_16 (skip pages already adopted by DROP187_REOCR_)
    done_16 = {
        (int(r[0]), int(r[1]), int(r[2]))
        for r in base.execute(
            f"SELECT DISTINCT report_uid, file_id, page_no FROM form_16_grants_detail WHERE report_uid IN ({ph}) AND confidence_flags LIKE '%DROP187_REOCR_%'",
            p12_ruids,
        ).fetchall()
    }
    for r in base.execute(
        f"""
        SELECT report_uid, file_id, page_no, COUNT(*) AS n
          FROM form_16_grants_detail
         WHERE report_uid IN ({ph}) AND row_kind = 'detail'
           AND (
             recipient_name_raw LIKE '% %' OR recipient_name_raw LIKE '%選挙' OR recipient_name_raw LIKE '%支部連'
             OR entity_id LIKE 'P%' OR amount IS NULL OR amount >= 100000000
           )
         GROUP BY report_uid, file_id, page_no
         ORDER BY report_uid, file_id, page_no
        """,
        p12_ruids,
    ).fetchall():
        key = (int(r["report_uid"]), int(r["file_id"]), int(r["page_no"]))
        if key not in done_16:
            targets.append((16, key[0], key[1], key[2], "その16（交付金支出の内訳）"))

    if max_pages > 0:
        targets = targets[:max_pages]

    print(
        f"[Pass 1] Target P1/P2 pages: {len(targets)} (form_15={sum(1 for t in targets if t[0]==15)}, "
        f"form_16={sum(1 for t in targets if t[0]==16)}, skipped_done={len(done_15)+len(done_16)}, workers={workers})",
        flush=True,
    )
    if dry_run or not targets:
        stats["targets"] = len(targets)
        return dict(stats)

    fp_map = {
        int(r["file_id"]): str(r["file_path"])
        for r in base.execute("SELECT file_id, file_path FROM pdf_files").fetchall()
    }
    work_items: List[Tuple[int, int, int, int, str, str]] = []
    for fno, ruid, fid, pno, sec_type in targets:
        fp = fp_map.get(fid, "")
        if not fp or not os.path.isfile(fp):
            stats["missing_pdf"] += 1
            continue
        work_items.append((fno, ruid, fid, pno, sec_type, fp))

    from run_batch import _assign_worker_devices

    n_w = max(1, min(int(workers), len(work_items)))
    devs = _assign_worker_devices(n_w, "auto")
    print(f"[Pass 1] Launching {n_w} workers: {devs}", flush=True)

    mgr = multiprocessing.Manager()
    dev_q = mgr.Queue()
    for d in devs:
        dev_q.put(d)

    pending_commits = 0
    now_ts = utc_now_iso()
    with multiprocessing.Pool(processes=n_w, initializer=_init_p1_worker, initargs=(dev_q,)) as pool:
        for idx, out in enumerate(pool.imap_unordered(_run_p1_worker_task, work_items, chunksize=1), 1):
            if not out.get("ok"):
                stats["err"] += 1
                print(f"  [WARN] Pass1 err f{out['fno']} u{out['ruid']} p{out['pno']}: {out.get('err')}", flush=True)
                continue
            fno = int(out["fno"])
            ruid = int(out["ruid"])
            fid = int(out["fid"])
            pno = int(out["pno"])
            sec_type = str(out["sec_type"])
            eng_used = str(out["eng"])
            raw_rows_best = out["raw_rows"]
            page_total_best = out["page_total"]
            best_score = tuple(out["score"])

            meta = TABLES[fno]
            tbl = meta["table"]
            old_rows = base.execute(
                f"SELECT * FROM {tbl} WHERE report_uid=? AND file_id=? AND page_no=? ORDER BY row_index",
                (ruid, fid, pno),
            ).fetchall()
            old_det = [dict(x) for x in old_rows if str(x["row_kind"] or "detail") == "detail"]
            old_nonnull = sum(1 for x in old_det if x.get("amount") is not None and int(x.get("amount") or 0) > 0)
            old_as_raw = [
                {
                    "row_kind": x.get("row_kind") or "detail",
                    "amount": x.get("amount"),
                    "date_str": x.get("date_str"),
                    "payer_or_payee": x.get(meta["name"]),
                }
                for x in old_det
            ]
            old_score = _score_extraction(old_as_raw)

            new_det_rows = [r for r in raw_rows_best if str(r.get("row_kind") or "detail") == "detail"]
            new_nonnull = sum(1 for r in new_det_rows if (_pick_amount(r) or 0) > 0)

            if old_nonnull > 0 and new_nonnull < int(old_nonnull * 0.7):
                stats["rejected_row_drop"] += 1
                continue
            if best_score <= old_score:
                stats["kept_old"] += 1
                continue

            rows_to_insert = list(raw_rows_best)
            new_has_sub = any(
                str(r.get("row_kind") or "") == "page_subtotal" and _pick_amount(r) is not None
                for r in rows_to_insert
            )
            if not new_has_sub and page_total_best is not None:
                rows_to_insert.append({
                    "row_kind": "page_subtotal",
                    "item_name": "この頁の小計",
                    "amount": int(page_total_best),
                    "date_str": None,
                    "payer_or_payee": None,
                    "address": None,
                    "raw_text": f"この頁の小計 | {int(page_total_best):,}",
                    "confidence": 0.9,
                })
                new_has_sub = True
            old_non_det = [dict(x) for x in old_rows if str(x["row_kind"] or "detail") != "detail"]
            job_id = old_rows[0]["job_id"] if old_rows else 0

            try:
                base.execute("SAVEPOINT sp_p1")
                base.execute(f"DELETE FROM {tbl} WHERE report_uid=? AND file_id=? AND page_no=?", (ruid, fid, pno))
                for r_i, rr in enumerate(rows_to_insert):
                    rk = str(rr.get("row_kind") or "detail")
                    amt = _pick_amount(rr)
                    nm_raw = str(rr.get("payer_or_payee") or "").strip()
                    addr_raw = str(rr.get("address") or "").strip()
                    dt_str = rr.get("date_str")
                    dt_iso = _parse_era_to_iso(dt_str) if dt_str else None
                    item_val = str(rr.get("item_name") or "").strip()
                    raw_txt = str(rr.get("raw_text") or "")
                    conf = float(rr.get("confidence") or 0.0)
                    flags = _append_flag("[]", f"DROP187_REOCR_{eng_used.upper()}")
                    if rk == "detail":
                        en = _resolve_entity_safe(base, nm_raw, addr_raw, "", sec_type, abr, nta, False)
                        if fno == 15:
                            base.execute(
                                f"""
                                INSERT INTO {tbl} (
                                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                                    raw_text, extracted_at, row_kind, item_category, sub_category, purpose_raw,
                                    amount, date_str, date_iso, payee_name_raw, address_raw, remarks,
                                    cleaned_name, name_entity_key, cleaned_address, address_entity_key,
                                    postal_code, prefecture, cleaned_occupation, entity_id
                                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                                """,
                                (
                                    ruid, fid, job_id, pno, r_i, conf, flags, raw_txt, now_ts, "detail",
                                    old_det[0].get("item_category") if old_det else item_val,
                                    old_det[0].get("sub_category") if old_det else None,
                                    item_val or (old_det[0].get("purpose_raw") if old_det else None),
                                    amt, dt_str, dt_iso, nm_raw, addr_raw, rr.get("remarks"),
                                    en["cleaned_name"], en["name_entity_key"], en["cleaned_address"], en["address_entity_key"],
                                    en["postal_code"], en["prefecture"], en["cleaned_occupation"], en["entity_id"],
                                ),
                            )
                        else:
                            base.execute(
                                f"""
                                INSERT INTO {tbl} (
                                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                                    raw_text, extracted_at, row_kind, expense_item_raw,
                                    amount, date_str, date_iso, recipient_name_raw, office_address_raw, remarks,
                                    cleaned_name, name_entity_key, cleaned_address, address_entity_key,
                                    postal_code, prefecture, cleaned_occupation, entity_id
                                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                                """,
                                (
                                    ruid, fid, job_id, pno, r_i, conf, flags, raw_txt, now_ts, "detail",
                                    item_val or (old_det[0].get("expense_item_raw") if old_det else "寄附・交付金"),
                                    amt, dt_str, dt_iso, nm_raw, addr_raw, rr.get("remarks"),
                                    en["cleaned_name"], en["name_entity_key"], en["cleaned_address"], en["address_entity_key"],
                                    en["postal_code"], en["prefecture"], en["cleaned_occupation"], en["entity_id"],
                                ),
                            )
                    else:
                        if fno == 15:
                            base.execute(
                                f"""
                                INSERT INTO {tbl} (
                                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                                    raw_text, extracted_at, row_kind, item_category, purpose_raw, amount
                                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                                """,
                                (ruid, fid, job_id, pno, r_i, conf, flags, raw_txt, now_ts, rk, item_val, item_val, amt),
                            )
                        else:
                            base.execute(
                                f"""
                                INSERT INTO {tbl} (
                                    report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                                    raw_text, extracted_at, row_kind, expense_item_raw, amount
                                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                                """,
                                (ruid, fid, job_id, pno, r_i, conf, flags, raw_txt, now_ts, rk, item_val, amt),
                            )
                if not new_has_sub and old_non_det:
                    for ox in old_non_det:
                        ox_copy = {k: v for k, v in ox.items() if k != "id"}
                        cols = list(ox_copy.keys())
                        base.execute(
                            f"INSERT INTO {tbl} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                            [ox_copy[k] for k in cols],
                        )
                base.execute("RELEASE sp_p1")
                stats[f"adopted_{eng_used}"] += 1
                pending_commits += 1
                if pending_commits >= 25:
                    base.commit()
                    pending_commits = 0
            except Exception as exc:
                base.execute("ROLLBACK TO sp_p1")
                base.execute("RELEASE sp_p1")
                stats["db_err"] += 1
                print(f"  [WARN] Pass1 DB err f{fno} u{ruid} p{pno}: {exc}", flush=True)

            if idx % 50 == 0 or idx == len(work_items):
                print(f"  [Pass 1] {idx}/{len(work_items)} {dict(stats)}", flush=True)

    if pending_commits:
        base.commit()
    return dict(stats)


def run_pass2_form05_gaps(
    base: sqlite3.Connection,
    p12_by_ruid: Dict[int, Tuple[str, str, str]],
    party_head_eid: Dict[str, str],
    abr: AbrGeocoderResolver,
    nta: LocalNtaCorporateResolver,
    *,
    dry_run: bool,
) -> Dict[str, int]:
    stats = Counter()

    # 2a) Deterministic parent-party link for generic '政党交付金' rows with entity_id IS NULL
    org_by_ruid = {
        int(r["report_uid"]): str(r["org_name"] or "")
        for r in base.execute(
            """
            SELECT rep.report_uid, o.org_name
              FROM core_reports rep
              JOIN core_organizations o ON o.entity_id = rep.org_entity_id
             WHERE rep.fiscal_year = 'R7'
            """
        ).fetchall()
    }
    generic_rows = base.execute(
        """
        SELECT id, report_uid, grantor_name_raw, office_address_raw, confidence_flags
          FROM form_05_grant_income
         WHERE row_kind = 'detail' AND COALESCE(entity_id, '') = ''
        """
    ).fetchall()
    linked_2a = 0
    for r in generic_rows:
        gn = unicodedata.normalize("NFKC", str(r["grantor_name_raw"] or "")).replace(" ", "").replace("　", "")
        if gn not in GENERIC_GRANTOR_TOKENS:
            continue
        rec_nm = org_by_ruid.get(int(r["report_uid"]), "")
        pk = _extract_party(rec_nm)
        if not pk or pk not in party_head_eid:
            continue
        addr_n = unicodedata.normalize("NFKC", str(r["office_address_raw"] or "")).replace(" ", "").replace("　", "")
        hints = PARTY_HQ_ADDR_HINT.get(pk, ())
        if addr_n and hints and not any(h in addr_n for h in hints):
            stats["2a_skipped_addr_mismatch"] += 1
            continue
        if not dry_run:
            flags = _append_flag(r["confidence_flags"], "DROP187_PARENT_PARTY_LINK")
            base.execute(
                "UPDATE form_05_grant_income SET entity_id=?, confidence_flags=? WHERE id=?",
                (party_head_eid[pk], flags, int(r["id"])),
            )
        linked_2a += 1
    if not dry_run and linked_2a:
        base.commit()
    stats["2a_linked_parent_party"] = linked_2a
    print(f"[Pass 2a] Generic '政党交付金' linked to parent party HQ: {linked_2a} (skipped addr mismatch: {stats['2a_skipped_addr_mismatch']})", flush=True)

    # 2b) Scan unclassified early pages (2..min(total_pages, 15)) for P1/P2 counterpart reports
    #     where grant_income_total > 0 AND form_05_grant_income has 0 rows.
    p12_uids = {v[0] for v in p12_by_ruid.values()}
    om_rows = base.execute(
        """
        SELECT sender_unique_entity_id, receiver_unique_entity_id, receiver_report_uid
          FROM core_inter_org_reconciliation
         WHERE fiscal_year = 'R7' AND triage_category = 'both_parsed_omission_or_ocr_suspect'
           AND match_status = 'sender_only'
        """
    ).fetchall()
    gap_ruids: Set[int] = set()
    for r in om_rows:
        if r["sender_unique_entity_id"] in p12_uids or r["receiver_unique_entity_id"] in p12_uids:
            ruid = int(r["receiver_report_uid"])
            gi = base.execute(
                "SELECT COALESCE(grant_income_total, 0) FROM core_reports WHERE report_uid=?", (ruid,)
            ).fetchone()
            f5_cnt = base.execute(
                "SELECT COUNT(*) FROM form_05_grant_income WHERE report_uid=?", (ruid,)
            ).fetchone()[0]
            if gi and int(gi[0]) > 0 and int(f5_cnt) == 0:
                gap_ruids.add(ruid)

    print(f"[Pass 2b] Gap reports (grant_income_total>0 & form_05==0): {len(gap_ruids)}", flush=True)
    if dry_run or not gap_ruids:
        stats["2b_gap_reports"] = len(gap_ruids)
        return dict(stats)

    # Pre-load already classified page numbers per (report_uid, file_id)
    known_pages: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
    for tbl in (
        "form_02_summary", "form_07_donations", "form_13_expense_summary",
        "form_14_ordinary_expenses", "form_15_political_expenses", "form_16_grants_detail",
    ):
        for r in base.execute(f"SELECT DISTINCT report_uid, file_id, page_no FROM {tbl}").fetchall():
            known_pages[(int(r[0]), int(r[1]))].add(int(r[2]))

    cache = PdfDocumentCache()
    ndl = NdlOcrEngine(intra_threads=2)
    now_ts = utc_now_iso()
    scanned = 0
    for idx, ruid in enumerate(sorted(gap_ruids), 1):
        pdfs = base.execute(
            "SELECT file_id, file_path, total_pages FROM pdf_files WHERE report_uid=? ORDER BY part_no",
            (ruid,),
        ).fetchall()
        found_for_rep = 0
        pages_checked = 0
        for p in pdfs:
            fid = int(p["file_id"])
            fp = str(p["file_path"] or "")
            tot_p = int(p["total_pages"] or 0)
            if not fp or not os.path.isfile(fp) or tot_p < 2:
                continue
            used = known_pages.get((ruid, fid), set())
            for pno in range(2, min(tot_p, 15) + 1):
                if pno in used or pages_checked >= 10:
                    continue
                pages_checked += 1
                scanned += 1
                try:
                    res = extract_page_raw(cache, ndl, fid, fp, pno)
                except Exception:
                    stats["2b_err"] += 1
                    continue
                if res.detected_form_no == 5 and res.raw_rows:
                    f5_rows_to_insert = list(res.raw_rows)
                    if (
                        res.page_total is not None
                        and not any(
                            str(x.get("row_kind") or "") == "page_subtotal" and _pick_amount(x) is not None
                            for x in f5_rows_to_insert
                        )
                    ):
                        f5_rows_to_insert.append({
                            "row_kind": "page_subtotal",
                            "item_name": "この頁の小計",
                            "amount": int(res.page_total),
                            "date_str": None,
                            "payer_or_payee": None,
                            "address": None,
                            "raw_text": f"この頁の小計 | {int(res.page_total):,}",
                            "confidence": 0.9,
                        })
                    for r_i, rr in enumerate(f5_rows_to_insert):
                        rk = str(rr.get("row_kind") or "detail")
                        amt = _pick_amount(rr)
                        nm_raw = str(rr.get("payer_or_payee") or "").strip()
                        addr_raw = str(rr.get("address") or "").strip()
                        dt_str = rr.get("date_str")
                        dt_iso = _parse_era_to_iso(dt_str) if dt_str else None
                        flags = _append_flag("[]", "DROP187_GAP_FORM05_SCAN")
                        en = _resolve_entity_safe(base, nm_raw, addr_raw, "", "その5（本部又は支部から供与された交付金）", abr, nta, False) if rk == "detail" else {}
                        # Link generic grantor on newly extracted form_05 immediately
                        eid_val = en.get("entity_id")
                        if rk == "detail" and not eid_val:
                            gn = unicodedata.normalize("NFKC", nm_raw).replace(" ", "").replace("　", "")
                            pk = _extract_party(org_by_ruid.get(ruid, ""))
                            if gn in GENERIC_GRANTOR_TOKENS and pk in party_head_eid:
                                eid_val = party_head_eid[pk]
                        base.execute(
                            """
                            INSERT INTO form_05_grant_income (
                                report_uid, file_id, job_id, page_no, row_index, confidence, confidence_flags,
                                raw_text, extracted_at, row_kind, grantor_name_raw, amount, date_str, date_iso,
                                office_address_raw, remarks, cleaned_name, name_entity_key, cleaned_address,
                                address_entity_key, postal_code, prefecture, cleaned_occupation, entity_id
                            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                ruid, fid, 0, pno, r_i, float(rr.get("confidence") or 0.0), flags,
                                str(rr.get("raw_text") or ""), now_ts, rk, nm_raw, amt, dt_str, dt_iso,
                                addr_raw, rr.get("remarks"),
                                en.get("cleaned_name"), en.get("name_entity_key"),
                                en.get("cleaned_address"), en.get("address_entity_key"),
                                en.get("postal_code"), en.get("prefecture"),
                                en.get("cleaned_occupation"), eid_val,
                            ),
                        )
                    found_for_rep += 1
                    stats["2b_pages_inserted"] += 1
        if found_for_rep:
            stats["2b_reports_recovered"] += 1
            base.commit()
        if idx % 20 == 0 or idx == len(gap_ruids):
            print(f"  [Pass 2b] {idx}/{len(gap_ruids)} scanned={scanned} {dict(stats)}", flush=True)

    stats["2b_pages_scanned"] = scanned
    return dict(stats)


def run_pass3_l1_and_guarded_match(
    base: sqlite3.Connection,
    p12_by_ruid: Dict[int, Tuple[str, str, str]],
    abr: AbrGeocoderResolver,
    nta: LocalNtaCorporateResolver,
    *,
    dry_run: bool,
) -> Dict[str, int]:
    stats = Counter()

    # 3a) Re-cleanse rows with P-entity party/org leaks or changed cleaned_name under Drop 187 L1 rules
    re_upd = 0
    for fno in (5, 7, 15, 16):
        meta = TABLES[fno]
        tbl = meta["table"]
        nm_col = meta["name"]
        addr_col = meta["addr"]
        sec = {
            5: "その5（本部又は支部から供与された交付金）",
            7: "その7（寄附）",
            15: "その15（政治活動費の内訳）",
            16: "その16（交付金支出の内訳）",
        }[fno]
        rows = base.execute(
            f"""
            SELECT id, {nm_col} AS nm_raw, {addr_col} AS addr_raw, cleaned_name, entity_id, confidence_flags
              FROM {tbl}
             WHERE row_kind = 'detail' AND COALESCE({nm_col}, '') != ''
               AND (
                 entity_id LIKE 'P%'
                 OR {nm_col} LIKE '%維新%' OR {nm_col} LIKE '%自由%' OR {nm_col} LIKE '%立憲%'
                 OR {nm_col} LIKE '%公明%' OR {nm_col} LIKE '%国民民主%' OR {nm_col} LIKE '%参政%'
                 OR {nm_col} LIKE '%共産%' OR {nm_col} LIKE '%社民%' OR {nm_col} LIKE '%選举%'
                 OR {nm_col} LIKE '%支邹%' OR {nm_col} LIKE '%宫城%' OR {nm_col} LIKE '%宫崎%'
                 OR {nm_col} LIKE '%選挙部支区%' OR {nm_col} LIKE '%区支部主党%'
                 OR {nm_col} LIKE '%比例第2-2%' OR {nm_col} LIKE '%連合公%' OR {nm_col} LIKE '%連合会1%'
                 OR {nm_col} LIKE '%連合会(1)%'
               )
            """
        ).fetchall()
        batch_u: List[Tuple[Any, ...]] = []
        re_upd_fno = 0
        for r in rows:
            nm_raw = str(r["nm_raw"] or "")
            old_clean = str(r["cleaned_name"] or "")
            old_eid = str(r["entity_id"] or "")
            nf = clean_name(nm_raw)
            need_fix = (
                (old_eid.startswith("P") and bool(nf.extra.get("is_political_org_hint")))
                or (nf.cleaned_text != old_clean and bool(nf.extra.get("is_political_org_hint")))
            )
            if not need_fix:
                continue
            if not dry_run:
                en = _resolve_entity_safe(base, nm_raw, str(r["addr_raw"] or ""), "", sec, abr, nta, False)
                if en["entity_id"] and (en["entity_id"] != old_eid or en["cleaned_name"] != old_clean):
                    flags = _append_flag(r["confidence_flags"], "DROP187_L1_RECLEAN")
                    batch_u.append((en["cleaned_name"], en["name_entity_key"], en["entity_id"], flags, int(r["id"])))
            re_upd += 1
            re_upd_fno += 1
            if len(batch_u) >= 200:
                base.executemany(
                    f"UPDATE {tbl} SET cleaned_name=?, name_entity_key=?, entity_id=?, confidence_flags=? WHERE id=?",
                    batch_u,
                )
                base.commit()
                batch_u.clear()
        if batch_u:
            base.executemany(
                f"UPDATE {tbl} SET cleaned_name=?, name_entity_key=?, entity_id=?, confidence_flags=? WHERE id=?",
                batch_u,
            )
            base.commit()
        stats[f"3a_f{fno}_recleaned"] = re_upd_fno
    stats["3a_total_recleaned"] = re_upd
    print(f"[Pass 3a] L1 re-cleansed / P->D reclassified rows: {re_upd}", flush=True)

    # 3b) Exact normalized-duplicate political_org cluster merge (SINGLETON non-party clusters only!)
    # Guard against absorbing multi-member clusters (e.g. D000000021089) or party HQs (e.g. 日本保守党).
    cluster_member_names: Dict[str, Set[str]] = defaultdict(set)
    for r in base.execute(
        """
        SELECT ec.unique_entity_id, e.canonical_name
          FROM entity_clusters ec
          JOIN entities e ON e.entity_id = ec.entity_id
         WHERE e.status = 'active'
        """
    ).fetchall():
        ck_m = _canon_branch_key(str(r["canonical_name"] or ""))
        if ck_m:
            cluster_member_names[str(r["unique_entity_id"])].add(ck_m)

    p12_protected_uids: Set[str] = {v[0] for v in p12_by_ruid.values()} | {
        str(r[0]) for r in base.execute(
            "SELECT ec.unique_entity_id FROM entities e JOIN entity_clusters ec ON ec.entity_id=e.entity_id WHERE e.entity_type='party'"
        ).fetchall()
    }
    report_eids = {
        str(r[0]) for r in base.execute("SELECT DISTINCT org_entity_id FROM core_reports WHERE fiscal_year='R7'").fetchall()
    }
    dig_orgs: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_d_active: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in base.execute(
        """
        SELECT e.entity_id, e.canonical_name, e.pref_code, ec.unique_entity_id
          FROM entities e
          JOIN entity_clusters ec ON ec.entity_id = e.entity_id
         WHERE e.status = 'active' AND e.entity_type = 'political_org'
        """
    ).fetchall():
        d = dict(r)
        ck = _canon_branch_key(d["canonical_name"])
        if not ck or len(ck) < 4:
            continue
        all_d_active[ck].append(d)
        if d["entity_id"] in report_eids:
            dig_orgs[ck].append(d)

    merged_3b = 0
    skipped_multi_3b = 0
    seen_absorbed: Set[str] = set()
    for ck, dig_list in dig_orgs.items():
        if len(dig_list) != 1:
            continue
        canon_ent = dig_list[0]
        canon_uid = canon_ent["unique_entity_id"]
        canon_pref = str(canon_ent["pref_code"] or "00")
        if canon_uid in p12_protected_uids:
            continue
        for other in all_d_active.get(ck, []):
            o_uid = other["unique_entity_id"]
            if o_uid == canon_uid or o_uid in seen_absorbed:
                continue
            if o_uid in p12_protected_uids:
                continue
            # Hard guard: NEVER absorb a cluster that holds multiple distinct canonical names!
            if len(cluster_member_names.get(o_uid, set())) != 1:
                skipped_multi_3b += 1
                continue
            # Hard guard: NEVER absorb an entity that already owns its own R7 report!
            if other["entity_id"] in report_eids:
                skipped_multi_3b += 1
                continue
            o_pref = str(other["pref_code"] or "00")
            # Only merge if prefecture codes agree OR one side is national/unspecified '00'
            if o_pref != canon_pref and o_pref != "00" and canon_pref != "00":
                continue
            if not dry_run:
                try:
                    merge_entities_cluster(
                        base,
                        keep_unique_id=canon_uid,
                        absorb_unique_id=o_uid,
                        reason=f"drop187_exact_canon:{ck[:24]}",
                    )
                except Exception as exc:
                    print(f"  [WARN] Pass3b merge err {o_uid}->{canon_uid}: {exc}", flush=True)
                    continue
            seen_absorbed.add(o_uid)
            merged_3b += 1
    if not dry_run and merged_3b:
        base.commit()
    stats["3b_exact_canon_merged"] = merged_3b
    stats["3b_skipped_multi_or_report"] = skipped_multi_3b
    print(f"[Pass 3b] Exact normalized-duplicate singleton clusters merged: {merged_3b} (skipped multi/report/protected: {skipped_multi_3b})", flush=True)

    # 3c) Guarded truncated-branch resolution on P1/P2 form_15 / form_16 rows (len >= 9, strict rules)
    # Preload digitized org list for prefix matching
    dig_by_party_pref: Dict[Tuple[str, str], List[Tuple[str, str, str, str, str]]] = defaultdict(list)
    for r in base.execute(
        """
        SELECT o.entity_id, o.org_name, ec.unique_entity_id, rep.report_uid
          FROM core_organizations o
          JOIN entity_clusters ec ON ec.entity_id = o.entity_id
          JOIN core_reports rep ON rep.org_entity_id = o.entity_id AND rep.fiscal_year = 'R7'
        """
    ).fetchall():
        nm = str(r["org_name"] or "")
        party = _extract_party(nm)
        pref = _extract_pref(nm)
        if party and pref:
            ck = _canon_branch_key(nm)
            dig_by_party_pref[(party, pref)].append((str(r["entity_id"]), str(r["unique_entity_id"]), nm, ck, _extract_house(nm)))

    # Preload receiver_only amounts per (p12_uid, recv_uid) for Rule 2 (1:1 opposite-side amount anchor)
    recv_only_by_p12: Dict[str, List[Tuple[str, int]]] = defaultdict(list)
    for r in base.execute(
        """
        SELECT sender_unique_entity_id, receiver_unique_entity_id, receiver_amount
          FROM core_inter_org_reconciliation
         WHERE fiscal_year = 'R7' AND match_status = 'receiver_only' AND receiver_amount > 0
        """
    ).fetchall():
        recv_only_by_p12[str(r["sender_unique_entity_id"])].append((str(r["receiver_unique_entity_id"]), int(r["receiver_amount"])))

    p12_ruids = sorted(p12_by_ruid.keys())
    ph = ",".join("?" for _ in p12_ruids)
    rule1_cnt = 0
    rule2_cnt = 0
    for fno in (15, 16):
        meta = TABLES[fno]
        tbl = meta["table"]
        nm_col = meta["name"]
        rows = base.execute(
            f"""
            SELECT id, report_uid, {nm_col} AS nm_raw, cleaned_name, amount, entity_id, confidence_flags
              FROM {tbl}
             WHERE report_uid IN ({ph}) AND row_kind = 'detail'
               AND ({nm_col} LIKE '%選挙' OR {nm_col} LIKE '%参議院比' OR {nm_col} LIKE '%衆議院比'
                    OR {nm_col} LIKE '%支部連' OR {nm_col} LIKE '%総支部連' OR {nm_col} LIKE '%参議院選'
                    OR {nm_col} LIKE '%選挙区支' OR cleaned_name LIKE '%選挙' OR cleaned_name LIKE '%支部連'
                    OR cleaned_name LIKE '%参議院選' OR cleaned_name LIKE '%参議院比')
            """,
            p12_ruids,
        ).fetchall()
        # Group by (report_uid, cleaned_name) for annual sum matching in Rule 2
        amt_sum_by_grp: Dict[Tuple[int, str], int] = defaultdict(int)
        for r in rows:
            cn = clean_name(str(r["nm_raw"] or "")).cleaned_text
            amt_sum_by_grp[(int(r["report_uid"]), cn)] += int(r["amount"] or 0)

        for r in rows:
            ruid = int(r["report_uid"])
            p12_uid = p12_by_ruid[ruid][0]
            cn = clean_name(str(r["nm_raw"] or "")).cleaned_text
            ck = _canon_branch_key(cn)
            if len(ck) < 9:
                continue
            party = _extract_party(cn)
            pref = _extract_pref(cn)
            if not party or not pref:
                continue
            house = _extract_house(cn)
            bnum = _extract_branch_num(cn)
            cands = []
            for eid, uid, d_nm, d_ck, d_house in dig_by_party_pref.get((party, pref), []):
                if not d_ck.startswith(ck):
                    continue
                if house and d_house and house != d_house:
                    # Allow '選挙' prefix to match '衆選挙' or '参選挙' only
                    if not (house == "選挙" and d_house in ("衆選挙", "参選挙")):
                        continue
                if bnum and _extract_branch_num(d_nm) != bnum:
                    continue
                cands.append((eid, uid, d_nm))
            if not cands:
                continue
            chosen: Optional[Tuple[str, str, str]] = None
            rule_tag = ""
            if len(cands) == 1:
                chosen = cands[0]
                rule_tag = "DROP187_PREFIX_UNIQUE"
            elif 2 <= len(cands) <= 5:
                grp_sum = amt_sum_by_grp[(ruid, cn)]
                row_amt = int(r["amount"] or 0)
                cand_uids = {c[1]: c for c in cands}
                hits_sum = [cand_uids[ru] for ru, ra in recv_only_by_p12.get(p12_uid, []) if ru in cand_uids and ra == grp_sum]
                hits_row = [cand_uids[ru] for ru, ra in recv_only_by_p12.get(p12_uid, []) if ru in cand_uids and ra == row_amt]
                if len(hits_sum) == 1:
                    chosen = hits_sum[0]
                    rule_tag = "DROP187_PREFIX_AMOUNT_ANCHOR"
                elif len(hits_row) == 1:
                    chosen = hits_row[0]
                    rule_tag = "DROP187_PREFIX_AMOUNT_ANCHOR"
            if chosen and str(r["entity_id"] or "") != chosen[0]:
                if not dry_run:
                    flags = _append_flag(r["confidence_flags"], rule_tag)
                    base.execute(
                        f"UPDATE {tbl} SET cleaned_name=?, entity_id=?, confidence_flags=? WHERE id=?",
                        (chosen[2], chosen[0], flags, int(r["id"])),
                    )
                if rule_tag == "DROP187_PREFIX_UNIQUE":
                    rule1_cnt += 1
                else:
                    rule2_cnt += 1
    if not dry_run and (rule1_cnt or rule2_cnt):
        base.commit()
    stats["3c_rule1_unique_prefix"] = rule1_cnt
    stats["3c_rule2_amount_anchor"] = rule2_cnt
    print(f"[Pass 3c] Truncated branch resolved: unique_prefix={rule1_cnt}, amount_anchor={rule2_cnt}", flush=True)
    return dict(stats)


def run_pass4_export_review_csvs(
    base: sqlite3.Connection,
    p12_by_ruid: Dict[int, Tuple[str, str, str]],
    out_dir: Path,
) -> Dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    p12_uids = {v[0] for v in p12_by_ruid.values()}
    rows = base.execute("SELECT * FROM core_inter_org_reconciliation WHERE fiscal_year='R7'").fetchall()

    # 1) Alias candidates: same P1/P2 org, unmatched counterparty_report_missing (+X) vs opposite receiver_only/sender_only (-X)
    cm_list = []
    opp_by_p12: Dict[str, List[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        s_in = r["sender_unique_entity_id"] in p12_uids
        r_in = r["receiver_unique_entity_id"] in p12_uids
        if not s_in and not r_in:
            continue
        if r["triage_category"] == "counterparty_report_missing":
            cm_list.append(r)
        if r["match_status"] in ("receiver_only", "sender_only"):
            if s_in:
                opp_by_p12[r["sender_unique_entity_id"]].append(r)
            if r_in:
                opp_by_p12[r["receiver_unique_entity_id"]].append(r)

    alias_path = out_dir / "p12_alias_candidates_for_review.csv"
    alias_cnt = 0
    with alias_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["p12_org", "amount", "missing_uid", "missing_name", "candidate_uid", "candidate_name", "direction", "decision"])
        w.writerow(["政党/政治資金団体", "金額", "欠落側ID", "欠落側名称", "候補ID", "候補名称", "方向", "判定(approve/reject)"])
        for r in sorted(cm_list, key=lambda x: abs(int(x["diff_amount"] or 0)), reverse=True):
            miss_is_recv = r["receiver_report_uid"] is None
            p_uid = r["sender_unique_entity_id"] if miss_is_recv else r["receiver_unique_entity_id"]
            p_nm = r["sender_name"] if miss_is_recv else r["receiver_name"]
            m_uid = r["receiver_unique_entity_id"] if miss_is_recv else r["sender_unique_entity_id"]
            m_nm = r["receiver_name"] if miss_is_recv else r["sender_name"]
            amt = abs(int(r["diff_amount"] or 0))
            for o in opp_by_p12.get(p_uid, []):
                if miss_is_recv and o["sender_unique_entity_id"] == p_uid and o["match_status"] == "receiver_only" and int(o["receiver_amount"] or 0) == amt:
                    w.writerow([p_nm, amt, m_uid, m_nm, o["receiver_unique_entity_id"], o["receiver_name"], "P12->X", ""])
                    alias_cnt += 1
                elif (not miss_is_recv) and o["receiver_unique_entity_id"] == p_uid and o["match_status"] == "sender_only" and int(o["sender_amount"] or 0) == amt:
                    w.writerow([p_nm, amt, m_uid, m_nm, o["sender_unique_entity_id"], o["sender_name"], "X->P12", ""])
                    alias_cnt += 1

    # 2) Missing catalog subpages audit CSV
    cat_keys = {
        _canon_branch_key(str(r[0] or ""))
        for r in base.execute("SELECT official_org_name FROM r7_org_catalog WHERE fiscal_year='R7'").fetchall()
    }
    miss_path = out_dir / "p12_missing_catalog_subpages.csv"
    miss_cnt = 0
    with miss_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["p12_org", "amount", "missing_name", "prefecture", "has_sangiin", "in_r7_catalog"])
        w.writerow(["政党/政治資金団体", "金額", "未紐付相手先名", "推定都道府県", "参議院含", "R7カタログ一致"])
        for r in sorted(cm_list, key=lambda x: abs(int(x["diff_amount"] or 0)), reverse=True):
            miss_is_recv = r["receiver_report_uid"] is None
            p_nm = r["sender_name"] if miss_is_recv else r["receiver_name"]
            m_nm = str((r["receiver_name"] if miss_is_recv else r["sender_name"]) or "")
            amt = abs(int(r["diff_amount"] or 0))
            in_cat = 1 if _canon_branch_key(m_nm) in cat_keys else 0
            if not in_cat:
                w.writerow([p_nm, amt, m_nm, _extract_pref(m_nm), 1 if "参議院" in m_nm else 0, in_cat])
                miss_cnt += 1

    print(f"[Pass 4] Exported {alias_cnt} alias candidates -> {alias_path}", flush=True)
    print(f"[Pass 4] Exported {miss_cnt} missing-catalog items -> {miss_path}", flush=True)
    return {"alias_candidates": alias_cnt, "missing_catalog_rows": miss_cnt}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-pass1", action="store_true")
    parser.add_argument("--skip-pass2", action="store_true")
    parser.add_argument("--skip-pass3", action="store_true")
    parser.add_argument("--max-pass1-pages", type=int, default=0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--out-dir",
        type=str,
        default=str(get_private_data_dir() / "drop187_audit"),
    )
    args = parser.parse_args()

    t0 = time.time()
    base_path = get_default_base_db()
    batch_path = get_default_batch_db()
    print(f"Drop 187 repair starting (dry_run={args.dry_run}) base={base_path}", flush=True)

    base = _open_rw(base_path)
    batch = _open_rw(batch_path) if batch_path.exists() else None
    try:
        if batch is not None and not args.dry_run:
            seq_before = sync_entity_sequences(batch, base)
            sync_entity_sequences(base, batch)
            base.commit()
            batch.commit()
            print(f"[SEQ] Pre-sync: {seq_before}", flush=True)

        p12_by_ruid, party_head_eid = _get_p12_info(base)
        print(f"P1/P2 reports: {len(p12_by_ruid)}, party HQs: {len(party_head_eid)}", flush=True)

        abr = AbrGeocoderResolver()
        nta = LocalNtaCorporateResolver()
        summary: Dict[str, Any] = {}

        if not args.skip_pass1:
            summary["pass1"] = run_pass1_p12_reocr(
                base, p12_by_ruid, abr, nta, dry_run=args.dry_run, max_pages=args.max_pass1_pages, workers=args.workers
            )
        if not args.skip_pass2:
            summary["pass2"] = run_pass2_form05_gaps(
                base, p12_by_ruid, party_head_eid, abr, nta, dry_run=args.dry_run
            )
        if not args.skip_pass3:
            summary["pass3"] = run_pass3_l1_and_guarded_match(
                base, p12_by_ruid, abr, nta, dry_run=args.dry_run
            )
        summary["pass4"] = run_pass4_export_review_csvs(base, p12_by_ruid, Path(args.out_dir))

        if batch is not None and not args.dry_run:
            sync_entity_sequences(base, batch)
            seq_after = sync_entity_sequences(batch, base)
            base.commit()
            batch.commit()
            print(f"[SEQ] Post-sync: {seq_after}", flush=True)

        print(f"Drop 187 repair done in {time.time() - t0:.1f}s: {json.dumps(summary, ensure_ascii=False)}", flush=True)
        return 0
    finally:
        base.close()
        if batch is not None:
            batch.close()


if __name__ == "__main__":
    raise SystemExit(main())
