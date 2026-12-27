# -*- coding: utf-8 -*-
"""
scripts/audit_p5_unlisted_mece.py - Deterministic MECE (A1-D) audit for P5 unlisted counterparties.

Classifies every `entity_type='political_org'` counterparty transacting directly with P1-P4
that does NOT match any non-`non_report` entry in `r7_org_catalog` (and is not in `v_public_organizations`)
into the 11 mutually exclusive buckets (A1, A2, A3, A4, B1, B2, B3, B4, C1, C2, D).

Outputs summary table to stdout, optional JSON snapshot, and optional 2-row header UTF-8 BOM CSV (AGENTS.md §5).
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
from typing import Any, Dict, List, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import (
    is_explicit_non_political_corp_name,
    is_non_entity_reference_name,
    is_subtotal_leak_name,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio, write_two_row_csv
from pipeline.org_matching import extract_political_org_reconcile_keys, find_unique_prefix_match

BUCKET_ORDER: Tuple[str, ...] = ("A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4", "C1", "C2", "D")
BUCKET_LABELS: Dict[str, str] = {
    "A1": "OCRゴミ・住所/日付連結・小計断片",
    "A2": "右端切れ・政党名OCR崩れ・記号誤読",
    "A3": "表記ゆれ・末尾事務局/他県同名ブロック",
    "A4": "略称支部・OCR崩れ支部名(党→尚/学/覚等)",
    "B1": "政党・支部(正常名称・R7カタログ未収載)",
    "B2": "個人後援会・支援の会",
    "B3": "政治連盟・研究会・政策団体",
    "B4": "選挙事務所・後援会事務局表記",
    "C1": "議会会派・議員団・議員連盟",
    "C2": "非政治法人・自治会等の混入疑い",
    "D": "その他任意団体名・通称・重度OCR破損",
}

_NON_ACTIONABLE_STATUSES = frozenset(
    {"matched", "below_50k_threshold", "account_asymmetry", "cross_entity_attribution"}
)
_PARTY_NAMES = (
    "自由民主党", "立憲民主党", "公明党", "日本共産党", "国民民主党",
    "日本維新の会", "参政党", "れいわ新選組", "社会民主党", "日本保守党",
    "チームみらい", "中道改革連合", "幸福実現党",
)
_A1_RE = re.compile(
    r"(?:^[\(（]?計[\)）]?$|^(?:R[67]/\d|令和\d年)|^\d{1,2}/\d{1,2}\s|\d{1,3}-\d{1,3}-\d|"
    r"(?:北海道|東京都|大阪府|京都府|.{1,3}県).{1,5}[市区町村郡].*\d{1,4}[\-ー丁目番])"
)
_A2_TRUNC_RE = re.compile(
    r"(?:参議院比(?!例区)|参議院選(?!挙区)|衆議院選(?!挙区)|衆議院比(?!例区)|総支部連(?!合会)|支部連$|選挙区第$|比例区第$|第ー[選挙区支総]|"
    r"(?:自由民主党|立憲民主党|公明党|日本共産党|国民民主党)[^\s]{1,6}(?:都|道|府|県)(?:参議院|衆議院)?$)"
)
_A4_RE = re.compile(
    r"(?:^自民党|^社民党|共産[尚学覚営堂]|実現[覚尚学営堂]|[挙労]政党|"
    r"(?:自由|立憲|国民|社会)[\.・･](?:民主)[党覚尚学営堂]|"
    r"(?:自由民主|立憲民主|国民民主|日本共産|社会民主|公明|参政)[尚学覚営堂])"
)
_B4_RE = re.compile(r"(?:選挙事務所|事務所|事務局|連絡所)$")
_C1_RE = re.compile(r"(?:議員団|議会会派|議員連盟)")
_C2_RE = re.compile(r"(?:自治会連合会|自治会|町内会|学部$|株式会社|有限会社|合同会社)")
_B1_RE = re.compile(r"(?:支部|総支部|支部連合会|委員会|県本部|都本部|府本部|道本部|党本部|本部)$")
_B2_RE = re.compile(r"(?:後援会|を育てる会|を励ます会|を支える会|応援団|友の会|の会$)")
_B3_RE = re.compile(r"(?:政治連盟|連盟|研究会|研究所|懇話会|政策|フォーラム|協議会|同志会|政治団体)")


def classify_unlisted_p5_name(
    raw_name: str,
    cat_keys: Set[str],
    cat_prefix_cands: List[Tuple[str, str, str]],
) -> str:
    """Deterministically classify one unlisted P5 entity name into A1..D."""
    nm = unicodedata.normalize("NFKC", str(raw_name or "")).strip()
    if not nm or is_subtotal_leak_name(nm) or is_non_entity_reference_name(nm) or _A1_RE.search(nm):
        return "A1"
    if _C2_RE.search(nm) or is_explicit_non_political_corp_name(nm):
        if not any(p in nm for p in _PARTY_NAMES):
            return "C2"
    if _C1_RE.search(nm):
        return "C1"
    if _A4_RE.search(nm):
        return "A4"
    if _B4_RE.search(nm):
        return "B4"
    # Check if stripped/keyed prefix matches catalog (>=9 chars) -> A2 truncation or A3 variant
    ks = extract_political_org_reconcile_keys(nm)
    if _A2_TRUNC_RE.search(nm):
        return "A2"
    for k in ks:
        if len(k) >= 9 and find_unique_prefix_match(k, cat_prefix_cands, min_len=9) is not None:
            return "A2"
    # Short generic names often hit same-name cross-pref block
    if len(re.sub(r"[\s\u3000]+", "", nm)) <= 5 and any(nm.endswith(s) for s in ("会", "塾", "団")):
        if any(k in cat_keys for k in ks):
            return "A3"
    if any(p in nm for p in _PARTY_NAMES) and (_B1_RE.search(nm) or "連合会" in nm):
        return "B1"
    if _B2_RE.search(nm):
        return "B2"
    if _B3_RE.search(nm):
        return "B3"
    return "D"


def audit_p5_unlisted(base_db: Path, fiscal_year: str = "R7") -> Dict[str, Any]:
    conn = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=60.0)
    try:
        cat_keys: Set[str] = set()
        cat_prefix_cands: List[Tuple[str, str, str]] = []
        for idx, (pc, nm) in enumerate(
            conn.execute(
                "SELECT pref_code, official_org_name FROM r7_org_catalog "
                "WHERE fiscal_year = ? AND status != 'non_report'",
                (fiscal_year,),
            ).fetchall()
        ):
            for k in extract_political_org_reconcile_keys(str(nm or "")):
                cat_keys.add(k)
                if len(k) >= 9:
                    cat_prefix_cands.append((k, str(pc or "00").zfill(2), str(idx)))

        pub_orgs: Dict[str, Tuple[str, int]] = {
            str(oid): (str(cat or ""), int(dm or 0))
            for oid, cat, dm in conn.execute(
                "SELECT unique_entity_id, org_category, COALESCE(is_diet_member_related_org, 0) "
                "FROM v_public_organizations"
            ).fetchall()
            if oid is not None
        }
        p14 = {
            oid
            for oid, (cat, dm) in pub_orgs.items()
            if cat in ("政党", "政治資金団体", "政党の支部") or dm == 1
        }

        ent_type_map: Dict[str, str] = {}
        for u_raw, et in conn.execute(
            "SELECT ec.unique_entity_id, COALESCE(e.entity_type, '') "
            "FROM entity_clusters ec JOIN entities e ON e.entity_id = ec.entity_id"
        ).fetchall():
            if u_raw:
                ent_type_map.setdefault(str(u_raw), str(et))

        entities: Dict[str, Dict[str, Any]] = {}
        for s, r, sn, rn, sa, ra, st in conn.execute(
            """
            SELECT sender_unique_entity_id, receiver_unique_entity_id,
                   sender_name, receiver_name,
                   COALESCE(sender_amount, 0), COALESCE(receiver_amount, 0),
                   triage_category
            FROM core_inter_org_reconciliation
            WHERE fiscal_year = ?
            """,
            (fiscal_year,),
        ).fetchall():
            su, ru = str(s or ""), str(r or "")
            amt = max(int(sa or 0), int(ra or 0))
            is_act = 0 if str(st or "") in _NON_ACTIONABLE_STATUSES else 1
            for side_u, other_u, nm in ((ru, su, rn), (su, ru, sn)):
                if not (other_u in p14 and side_u and side_u not in p14 and side_u not in pub_orgs):
                    continue
                if ent_type_map.get(side_u) and ent_type_map.get(side_u) != "political_org":
                    continue
                ks = extract_political_org_reconcile_keys(str(nm or ""))
                if ks & cat_keys:
                    continue
                rec = entities.setdefault(
                    side_u,
                    {"uid": side_u, "name": str(nm or ""), "pairs": 0, "act": 0, "amount": 0},
                )
                rec["pairs"] += 1
                rec["act"] += is_act
                rec["amount"] += amt

        bucket_stats: Dict[str, Dict[str, Any]] = {
            b: {"bucket": b, "label": BUCKET_LABELS[b], "orgs": 0, "pairs": 0, "act": 0, "amount": 0, "samples": []}
            for b in BUCKET_ORDER
        }
        rows_out: List[Dict[str, Any]] = []
        for rec in sorted(entities.values(), key=lambda x: -x["amount"]):
            b = classify_unlisted_p5_name(rec["name"], cat_keys, cat_prefix_cands)
            bs = bucket_stats[b]
            bs["orgs"] += 1
            bs["pairs"] += rec["pairs"]
            bs["act"] += rec["act"]
            bs["amount"] += rec["amount"]
            if len(bs["samples"]) < 5:
                bs["samples"].append(rec["name"])
            rows_out.append({**rec, "bucket": b, "bucket_label": BUCKET_LABELS[b]})

        total_orgs = sum(bs["orgs"] for bs in bucket_stats.values())
        total_pairs = sum(bs["pairs"] for bs in bucket_stats.values())
        total_act = sum(bs["act"] for bs in bucket_stats.values())
        total_amt = sum(bs["amount"] for bs in bucket_stats.values())
        return {
            "fiscal_year": fiscal_year,
            "totals": {"orgs": total_orgs, "pairs": total_pairs, "act": total_act, "amount": total_amt},
            "buckets": [bucket_stats[b] for b in BUCKET_ORDER],
            "entities": rows_out,
        }
    finally:
        conn.close()


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Audit P5 unlisted counterparties by MECE A1-D buckets.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--fiscal-year", default="R7")
    parser.add_argument("--out-json", default="")
    parser.add_argument("--out-csv", default="")
    args = parser.parse_args()

    res = audit_p5_unlisted(Path(args.base_db), fiscal_year=args.fiscal_year)
    t = res["totals"]
    print(f"[P5-UNLISTED-AUDIT] fiscal_year={res['fiscal_year']} orgs={t['orgs']:,} pairs={t['pairs']:,} act={t['act']:,} amount=¥{t['amount']:,}")
    for bs in res["buckets"]:
        print(
            f"  {bs['bucket']:2s} | orgs={bs['orgs']:4d} | pairs={bs['pairs']:4d} | act={bs['act']:4d} "
            f"| ¥{bs['amount']/1e6:8.1f}M | {bs['label']}"
        )
    if args.out_json:
        summary = {k: v for k, v in res.items() if k != "entities"}
        atomic_write_json(args.out_json, summary)
    if args.out_csv:
        cols = [
            ("bucket", "MECE区分"),
            ("bucket_label", "区分名"),
            ("unique_entity_id", "エンティティID"),
            ("org_name", "相手先名称"),
            ("pair_count", "直接ペア数"),
            ("actionable_count", "要解消ペア数"),
            ("amount_yen", "合計金額"),
        ]
        csv_rows = [
            [r["bucket"], r["bucket_label"], r["uid"], r["name"], r["pairs"], r["act"], r["amount"]]
            for r in res["entities"]
        ]
        write_two_row_csv(args.out_csv, cols, csv_rows)


if __name__ == "__main__":
    main()
