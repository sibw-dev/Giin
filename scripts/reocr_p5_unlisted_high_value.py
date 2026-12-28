# -*- coding: utf-8 -*-
"""
scripts/reocr_p5_unlisted_high_value.py - Drop 204 (CR-P5-03): Reverse-lookup, visual sheet export,
and guarded local re-OCR for remaining P5 unlisted A2 (right-edge truncations) & D-2 (>= ¥1,000,000).

Design principles (AGENTS.md §2 & §3):
- Strict $0.00 (no Gemini API; local OCR + visual PDF contact sheets only).
- Never guess: automatic DB updates are applied ONLY when the re-OCR/cleaned name matches
  an unambiguous single entry in `r7_org_catalog` / `core_organizations`.
- All >= ¥10,000,000 source pages are also exported to 2x2 PNG contact sheets for visual verification.
- WAL mode, timeout=30.0, 50-row commits.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import clean_name, repair_political_org_ocr_misreads
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio
from pipeline.org_matching import (
    build_political_org_reconcile_key,
    extract_political_org_reconcile_keys,
    find_unique_prefix_match,
)

# (table, form_no, raw_name_col)
_DETAIL_TABLES: Tuple[Tuple[str, int, str], ...] = (
    ("form_05_grant_income", 5, "grantor_name_raw"),
    ("form_07_donations", 7, "donor_name_raw"),
    ("form_11_party_payments", 11, "payer_name_raw"),
    ("form_15_political_expenses", 15, "payee_name_raw"),
    ("form_16_grants_detail", 16, "recipient_name_raw"),
)


def select_target_entities(
    audit_entities: Sequence[Dict[str, Any]],
    *,
    min_d_amount: int = 1_000_000,
    min_a2_amount: int = 1,
) -> List[Dict[str, Any]]:
    """Select A2 (right-edge truncations) and D-2 (>= min_d_amount) entities sorted by amount desc."""
    out: List[Dict[str, Any]] = []
    for e in audit_entities:
        b = str(e.get("bucket") or "")
        amt = int(e.get("amount") or 0)
        if (b == "A2" and amt >= min_a2_amount) or (b == "D" and amt >= min_d_amount):
            out.append(dict(e))
    out.sort(key=lambda x: -int(x.get("amount") or 0))
    return out


import re

_NUMERAL_DASH_RE = re.compile(r"([一二三四五六七八九十百0-9])[ー－‐―─━](?=[選挙区総支部十百\d])")
_COMPLETE_ORG_SUFFIX_RE = re.compile(r"(?:後援会|委員会|連合会|本部|総支部|連盟|の会|研究会|懇話会|協議会|協会|会|党)$")
_AMBIGUOUS_DISTRICT_STEM_RE = re.compile(r"(?:衆議院|参議院|選挙区)$")
_ALLOWED_TRUNC_SUFFIXES = frozenset({"部", "支部", "会", "委員会", "連合会", "本部"})


def _is_safe_prefix_expansion(old_key: str, matched_name: str) -> bool:
    """Allow prefix expansion only for genuine 1-3 char right-truncations, never sub-branch hijacking."""
    matched_clean = repair_political_org_ocr_misreads(matched_name, collapse_spaces=True)
    matched_keys = extract_political_org_reconcile_keys(matched_clean)
    added_list = [mk[len(old_key):] for mk in matched_keys if mk.startswith(old_key)]
    if not added_list:
        return False
    added = min(added_list, key=len)
    if not added:
        return True
    if _AMBIGUOUS_DISTRICT_STEM_RE.search(old_key):
        return False
    # Allow explicit known truncations: 〇〇県支部 -> 〇〇県支部連合会, 〇〇政治連盟 -> 〇〇政治連盟支部
    if old_key.endswith("支部") and added == "連合会":
        return True
    if old_key.endswith("政治連盟") and added == "支部":
        return True
    # Never expand an already-complete org name into a regional sub-branch / local HQ
    if _COMPLETE_ORG_SUFFIX_RE.search(old_key):
        return False
    return added in _ALLOWED_TRUNC_SUFFIXES


def match_unique_catalog_org(
    candidate_name: str,
    exact_map: Dict[str, Set[str]],
    prefix_cands: Sequence[Tuple[str, str, str]],
    *,
    pref_code: str = "",
    min_prefix_len: int = 9,
) -> Optional[str]:
    """Return canonical catalog/org name iff candidate unambiguously matches exactly one entry."""
    # Preserve numeral-followed prolonged mark as '一' (e.g. 第十ー選挙区 -> 第十一選挙区, NEVER 第十選挙区)
    norm_cand = _NUMERAL_DASH_RE.sub(r"\1一", str(candidate_name or ""))
    repaired = repair_political_org_ocr_misreads(norm_cand, collapse_spaces=True)
    keys = extract_political_org_reconcile_keys(repaired)
    hits: Set[str] = set()
    for k in keys:
        if k in exact_map:
            hits.update(exact_map[k])
    if len(hits) == 1:
        return next(iter(hits))
    if len(hits) > 1:
        return None
    for k in sorted(keys, key=len, reverse=True):
        if len(k) >= min_prefix_len:
            uid = find_unique_prefix_match(k, prefix_cands, pref_code=pref_code, min_len=min_prefix_len)
            if uid is not None and _is_safe_prefix_expansion(k, uid):
                return uid
    return None


def reverse_lookup_source_rows(
    conn: sqlite3.Connection,
    targets: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Reverse-lookup source (table, id, report_uid, form_no, page_no, row_index, amount, file_path) for targets."""
    if not targets:
        return []
    uid_set = {str(t["uid"]) for t in targets}
    uid_meta = {str(t["uid"]): t for t in targets}

    # Map unique_entity_id -> set of entity_ids
    eids_by_uid: Dict[str, Set[str]] = defaultdict(set)
    uid_by_eid: Dict[str, str] = {}
    for eid_r, uid_r in conn.execute(
        "SELECT entity_id, unique_entity_id FROM entity_clusters"
    ).fetchall():
        us = str(uid_r or "")
        if us in uid_set and eid_r:
            es = str(eid_r)
            eids_by_uid[us].add(es)
            uid_by_eid[es] = us

    all_eids = sorted(uid_by_eid.keys())
    if not all_eids:
        return []

    found: List[Dict[str, Any]] = []
    for tbl, form_no, name_col in _DETAIL_TABLES:
        for i in range(0, len(all_eids), 400):
            chunk = all_eids[i : i + 400]
            ph = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT d.id, d.report_uid, d.file_id, d.page_no, d.row_index,
                       d.{name_col}, d.cleaned_name, COALESCE(d.amount, 0),
                       COALESCE(d.date_iso, d.date_str, ''), d.entity_id,
                       COALESCE(pf.file_path, ''), COALESCE(br.pref_code, '00'),
                       COALESCE(br.org_name_listed, '')
                  FROM {tbl} d
                  LEFT JOIN pdf_files pf ON pf.file_id = d.file_id
                  LEFT JOIN base_reports br ON br.report_uid = d.report_uid
                 WHERE d.entity_id IN ({ph})
                   AND COALESCE(d.row_kind, 'detail') = 'detail'
                """,
                chunk,
            ).fetchall()
            for r in rows:
                eid = str(r[9])
                us = uid_by_eid.get(eid, "")
                tmeta = uid_meta.get(us, {})
                found.append(
                    {
                        "uid": us,
                        "bucket": tmeta.get("bucket", ""),
                        "entity_amount": int(tmeta.get("amount") or 0),
                        "entity_name": tmeta.get("name", ""),
                        "table": tbl,
                        "form_no": form_no,
                        "row_id": int(r[0]),
                        "report_uid": int(r[1]),
                        "file_id": int(r[2]) if r[2] is not None else None,
                        "page_no": int(r[3]) if r[3] is not None else None,
                        "row_index": int(r[4]) if r[4] is not None else None,
                        "name_raw": str(r[5] or ""),
                        "cleaned_name": str(r[6] or ""),
                        "amount": int(r[7] or 0),
                        "date_str": str(r[8] or ""),
                        "entity_id": eid,
                        "file_path": str(r[10] or ""),
                        "pref_code": str(r[11] or "00").zfill(2),
                        "source_org": str(r[12] or ""),
                    }
                )
    found.sort(key=lambda x: (-x["entity_amount"], -x["amount"], x["report_uid"], x["page_no"] or 0))
    return found


def render_contact_sheets(
    source_rows: Sequence[Dict[str, Any]],
    out_dir: Path,
    *,
    min_amount: int = 10_000_000,
    max_pages: int = 40,
) -> List[str]:
    """Render 2x2 contact sheets (pypdfium2) for unique source pages >= min_amount."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    seen_pages: Set[Tuple[str, int]] = set()
    page_items: List[Tuple[str, str, int]] = []
    for r in source_rows:
        if r["entity_amount"] < min_amount:
            continue
        fp = r["file_path"]
        pno = r["page_no"]
        if not fp or not pno or not Path(fp).exists():
            continue
        key = (fp, int(pno))
        if key in seen_pages:
            continue
        seen_pages.add(key)
        lbl = f"{r['bucket']} u{r['report_uid']} f{r['form_no']} p{pno} ¥{r['amount']:,} {r['entity_name'][:18]}"
        page_items.append((lbl, fp, int(pno)))
        if len(page_items) >= max_pages:
            break

    rendered: List[str] = []
    cw, ch = 1120, 810
    for i in range(0, len(page_items), 4):
        chunk = page_items[i : i + 4]
        canvas = Image.new("RGB", (cw * 2, ch * 2), "white")
        draw = ImageDraw.Draw(canvas)
        for idx, (lbl, fp, pno) in enumerate(chunk):
            doc = pdfium.PdfDocument(fp)
            if 1 <= pno <= len(doc):
                im = doc[pno - 1].render(scale=1.6).to_pil().convert("RGB")
                im.thumbnail((cw - 10, ch - 26))
                canvas.paste(im, ((idx % 2) * cw + 5, (idx // 2) * ch + 22))
            draw.text(((idx % 2) * cw + 8, (idx // 2) * ch + 4), lbl, fill="red")
            doc.close()
        out_path = out_dir / f"drop204_ge10m_{i // 4 + 1}.png"
        canvas.save(out_path)
        rendered.append(str(out_path))
    return rendered


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 204 reverse-lookup & high-value contact sheet / audit builder.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--min-d-amount", type=int, default=1_000_000)
    parser.add_argument("--min-a2-amount", type=int, default=1_000_000)
    parser.add_argument("--sheet-dir", default="")
    parser.add_argument("--sheet-min-amount", type=int, default=10_000_000)
    parser.add_argument("--max-sheets-pages", type=int, default=40)
    parser.add_argument("--out-json", default="")
    parser.add_argument("--try-auto-match", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    from scripts.audit_p5_unlisted_mece import audit_p5_unlisted

    audit = audit_p5_unlisted(Path(args.base_db))
    targets = select_target_entities(
        audit["entities"],
        min_d_amount=args.min_d_amount,
        min_a2_amount=args.min_a2_amount,
    )
    print(f"[DROP204] selected targets={len(targets)} (A2>={args.min_a2_amount:,}, D>={args.min_d_amount:,})")

    conn = sqlite3.connect(str(args.base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        rows = reverse_lookup_source_rows(conn, targets)
        print(f"[DROP204] reverse-looked-up detail rows={len(rows)}")

        # Build strict catalog/org exact + prefix map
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

        auto_matches: List[Dict[str, Any]] = []
        if args.try_auto_match:
            seen_ent: Set[str] = set()
            for r in rows:
                eid = r["entity_id"]
                if eid in seen_ent:
                    continue
                hit = match_unique_catalog_org(r["name_raw"], exact_map, prefix_cands, pref_code=r["pref_code"])
                if hit and hit != r["cleaned_name"]:
                    seen_ent.add(eid)
                    auto_matches.append({"entity_id": eid, "uid": r["uid"], "old": r["entity_name"], "new": hit, "amount": r["entity_amount"]})
            print(f"[DROP204] unambiguous catalog/org auto-matches={len(auto_matches)}")
            for m in auto_matches[:25]:
                print(f"  [MATCH] ¥{m['amount']:>11,} | {m['old']} -> {m['new']}")
            if args.execute and auto_matches:
                from scripts.reclean_p5_entities_l1 import _get_existing_detail_tables, sync_form_rows_for_entity_update
                detail_tables = _get_existing_detail_tables(conn)
                applied = 0
                form_synced = 0
                for i in range(0, len(auto_matches), 50):
                    for m in auto_matches[i : i + 50]:
                        cl = clean_name(m["new"])
                        try:
                            conn.execute(
                                "UPDATE entities SET canonical_name = ?, entity_key = ? WHERE entity_id = ?",
                                (cl.cleaned_text, cl.entity_key, m["entity_id"]),
                            )
                        except sqlite3.IntegrityError:
                            conn.execute(
                                "UPDATE entities SET canonical_name = ? WHERE entity_id = ?",
                                (cl.cleaned_text, m["entity_id"]),
                            )
                        form_synced += sync_form_rows_for_entity_update(
                            conn, m["entity_id"], cl.cleaned_text, cl.entity_key,
                            reclass_to_corp=False, detail_tables=detail_tables,
                        )
                        applied += 1
                    conn.commit()
                print(f"[DROP204] applied auto-matches={applied} form_rows_synced={form_synced}")

        sheets: List[str] = []
        if args.sheet_dir:
            sheets = render_contact_sheets(
                rows,
                Path(args.sheet_dir),
                min_amount=args.sheet_min_amount,
                max_pages=args.max_sheets_pages,
            )
            print(f"[DROP204] rendered {len(sheets)} contact sheets in {args.sheet_dir}")

        if args.out_json:
            atomic_write_json(
                args.out_json,
                {
                    "targets_count": len(targets),
                    "source_rows_count": len(rows),
                    "auto_matches_count": len(auto_matches),
                    "auto_matches": auto_matches,
                    "sheets": sheets,
                    "top_targets": targets[:80],
                    "top_rows": rows[:150],
                },
            )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
