# -*- coding: utf-8 -*-
"""Read-only visual audit helper: render PDF pages to PNG and dump extracted base.db rows."""

from __future__ import annotations

import argparse
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

import pypdfium2 as pdfium

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.io_utils import configure_utf8_stdio
from pipeline.paths import get_default_base_db, get_default_batch_db

DEFAULT_OUT_DIR = Path(
    r"C:\Users\m03k0\.gemini\antigravity\brain\638e030d-78d7-4554-b5f2-79c107058a71\scratch\visual_audit"
)

FORM_TABLES: Dict[int, Tuple[str, str, str]] = {
    5: ("form_05_grant_income", "grantor_name_raw", "office_address_raw"),
    7: ("form_07_donations", "donor_name_raw", "address_raw"),
    11: ("form_11_party_payments", "payer_name_raw", "address_raw"),
    14: ("form_14_ordinary_expenses", "payee_name_raw", "address_raw"),
    15: ("form_15_political_expenses", "payee_name_raw", "address_raw"),
    16: ("form_16_grants_detail", "recipient_name_raw", "office_address_raw"),
}


def _parse_int_list(raw: Optional[str]) -> List[int]:
    if not raw:
        return []
    out: List[int] = []
    for part in str(raw).split(","):
        p = part.strip()
        if not p:
            continue
        if "-" in p:
            a, b = p.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(p))
    return sorted(set(out))


def render_page(pdf_path: Path, page_no_1idx: int, out_path: Path, dpi: int = 220) -> bool:
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        if page_no_1idx < 1 or page_no_1idx > len(doc):
            return False
        page = doc[page_no_1idx - 1]
        scale = dpi / 72.0
        bm = page.render(scale=scale)
        pil = bm.to_pil()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        pil.save(str(out_path))
        return True
    finally:
        doc.close()


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Render PDF pages to PNG and inspect base.db rows.")
    parser.add_argument("--report-uid", type=int, required=True)
    parser.add_argument("--file-id", type=int, default=None)
    parser.add_argument("--forms", type=str, default="", help="Comma-separated form numbers (e.g. 5,7,15,16)")
    parser.add_argument("--pages", type=str, default="", help="Comma-separated/range page numbers (e.g. 1,2,24-26)")
    parser.add_argument("--keyword", type=str, default="", help="Search keyword in detail raw_text/name/address")
    parser.add_argument("--dpi", type=int, default=220)
    parser.add_argument("--max-render", type=int, default=12)
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--base-db", type=Path, default=get_default_base_db())
    parser.add_argument("--batch-db", type=Path, default=get_default_batch_db())
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    forms_filter = _parse_int_list(args.forms)
    pages_filter = _parse_int_list(args.pages)

    base = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    base.row_factory = sqlite3.Row
    batch = (
        sqlite3.connect(f"file:{args.batch_db}?mode=ro", uri=True, timeout=30.0)
        if args.batch_db and args.batch_db.is_file()
        else None
    )
    if batch is not None:
        batch.row_factory = sqlite3.Row

    try:
        ruid = args.report_uid
        pfs = base.execute(
            "SELECT file_id, part_no, file_path FROM pdf_files WHERE report_uid=? ORDER BY part_no, file_id",
            (ruid,),
        ).fetchall()
        pf_map: Dict[int, Path] = {}
        print(f"=== Report u{ruid} | pdf_files={len(pfs)} ===")
        for pf in pfs:
            fid = int(pf["file_id"])
            fp = Path(str(pf["file_path"] or ""))
            pf_map[fid] = fp
            npages = -1
            if fp.is_file():
                try:
                    d = pdfium.PdfDocument(str(fp))
                    npages = len(d)
                    d.close()
                except Exception:
                    npages = -1
            print(f"  file_id={fid} part={pf['part_no']} pages={npages} exists={fp.is_file()} path={fp}")

        cov = base.execute(
            "SELECT org_name_raw, representative_name_raw, treasurer_name_raw, office_address_raw FROM form_01_cover WHERE report_uid=?",
            (ruid,),
        ).fetchone()
        if cov:
            print(f"  cover: {dict(cov)}")
        f02 = base.execute(
            "SELECT income_current_year, total_income, dues_amount, donation_individual, donation_corp, donation_political_org, business_income_total, loan_income_total, grant_income_total, other_income_total FROM form_02_summary WHERE report_uid=?",
            (ruid,),
        ).fetchone()
        if f02:
            print(f"  form_02: {dict(f02)}")
        f13 = base.execute(
            "SELECT expense_grand_total, ordinary_expense_total, political_expense_total, exp_grants FROM form_13_expense_summary WHERE report_uid=?",
            (ruid,),
        ).fetchone()
        if f13:
            print(f"  form_13: {dict(f13)}")

        target_pages: Set[Tuple[int, int]] = set()
        if pages_filter:
            fids = [args.file_id] if args.file_id else list(pf_map.keys())
            for fid in fids:
                if fid in pf_map:
                    for p in pages_filter:
                        target_pages.add((fid, p))

        check_forms = forms_filter if forms_filter else list(FORM_TABLES.keys())
        for fno in check_forms:
            if fno not in FORM_TABLES:
                continue
            tbl, ncol, acol = FORM_TABLES[fno]
            where = ["report_uid = ?"]
            params: List[Any] = [ruid]
            if args.file_id is not None:
                where.append("file_id = ?")
                params.append(args.file_id)
            if pages_filter:
                ph = ",".join("?" for _ in pages_filter)
                where.append(f"page_no IN ({ph})")
                params.extend(pages_filter)
            if args.keyword:
                kw = f"%{args.keyword}%"
                where.append(f"(COALESCE({ncol},'') LIKE ? OR COALESCE({acol},'') LIKE ? OR COALESCE(raw_text,'') LIKE ?)")
                params.extend([kw, kw, kw])
            rows = base.execute(
                f"SELECT id, file_id, page_no, row_kind, amount, date_str, {ncol} AS name_raw, {acol} AS addr_raw, entity_id, raw_text "
                f"FROM {tbl} WHERE {' AND '.join(where)} ORDER BY file_id, page_no, row_index, id LIMIT 80",
                params,
            ).fetchall()
            if rows:
                print(f"\n--- {tbl} (matched {len(rows)}) ---")
                for r in rows:
                    if r["file_id"] is not None and r["page_no"] is not None and (args.keyword or forms_filter or pages_filter):
                        target_pages.add((int(r["file_id"]), int(r["page_no"])))
                    print(
                        f"  id={r['id']} fid={r['file_id']} p.{r['page_no']} [{r['row_kind']}] "
                        f"amt={r['amount']} d={r['date_str']} eid={r['entity_id']} "
                        f"nm={r['name_raw']} addr={r['addr_raw']} | rt={str(r['raw_text'] or '')[:140]}"
                    )

        if batch is not None and (forms_filter or not args.keyword):
            for pf in pfs:
                fid = int(pf["file_id"])
                if args.file_id is not None and fid != args.file_id:
                    continue
                fp = pf_map[fid]
                bp = batch.execute("SELECT file_id FROM pdf_files WHERE file_path=?", (str(fp),)).fetchone()
                if not bp:
                    continue
                bfid = int(bp["file_id"])
                brows = batch.execute(
                    "SELECT page_no, detected_form_no AS form_no, status, is_skipped, needs_review FROM page_jobs WHERE file_id=? ORDER BY page_no",
                    (bfid,),
                ).fetchall()
                if brows and (forms_filter or pages_filter):
                    filt = [
                        dict(x) for x in brows
                        if (not forms_filter or (x["form_no"] in forms_filter))
                        and (not pages_filter or (x["page_no"] in pages_filter))
                    ]
                    if filt:
                        print(f"\n--- batch.db page_jobs fid={fid} (batch_fid={bfid}) matched={len(filt)}/{len(brows)} ---")
                        for x in filt[:40]:
                            print(f"  p.{x['page_no']} form={x['form_no']} status={x['status']} skip={x['is_skipped']} review={x['needs_review']}")
                            target_pages.add((fid, int(x["page_no"])))
                    elif forms_filter:
                        by_f: Dict[Any, int] = {}
                        for x in brows:
                            by_f[x["form_no"]] = by_f.get(x["form_no"], 0) + 1
                        print(f"\n--- batch.db page_jobs fid={fid} (batch_fid={bfid}) total={len(brows)} forms={sorted(by_f.items(), key=lambda t: str(t[0]))} ---")

        if not args.no_render and target_pages:
            ordered = sorted(target_pages)[: args.max_render]
            print(f"\n=== Rendered PNGs ({len(ordered)}/{len(target_pages)}) ===")
            for fid, pno in ordered:
                fp = pf_map.get(fid)
                if not fp or not fp.is_file():
                    print(f"  SKIP missing PDF fid={fid} p.{pno}")
                    continue
                out_png = args.out_dir / f"u{ruid}_fid{fid}_p{pno:03d}.png"
                ok = render_page(fp, pno, out_png, dpi=args.dpi)
                print(f"  {'OK' if ok else 'OOR'} {out_png}")
        return 0
    finally:
        if batch is not None:
            batch.close()
        base.close()


if __name__ == "__main__":
    raise SystemExit(main())
