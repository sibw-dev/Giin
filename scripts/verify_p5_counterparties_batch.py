# -*- coding: utf-8 -*-
"""
scripts/verify_p5_counterparties_batch.py - Drop 208 Part B:
Verify remaining actionable corrupted P5 counterparties via Gemini 3.5 Flash-Lite Batch API (50% OFF).

Safety guarantees (AGENTS.md §2 & §3, GLOBAL_RULES.md):
- Default mode is `--estimate-only` (zero API calls, zero DB writes).
- Hard budget guard `--max-est-cost-usd` (default $2.00) aborts before any upload/submit.
- Resumable JSONL cache keyed by `(file_path, page_no)` prevents duplicate billing on rerun.
- Each unique PDF page is rendered & sent at most once (even with multiple target rows on it).
- Strict Tier A/B/C anti-hallucination & anti-boomerang adoption guards:
  - Tier A: high-confidence `political_org` matching uniquely via hardened `match_unique_catalog_org()`.
  - Tier B: high-confidence `political_org` repair for A1/A2/A4 or visibly corrupted raw OCR names.
  - Tier C: high-confidence `non_political_corp` on form_07/11/15 only (never form_05/16) with catalog protection.
  - Everything else (subtotal_or_header, deleted_page, individual, unreadable, medium/low confidence)
    goes strictly to `partb_review_queue.csv` (never blind-deleted or blind-reclassified).
- Outputs 2-row-header UTF-8-BOM CSVs (AGENTS.md §5). WAL mode, timeout=30.0, 50-row commits.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline import paths as pf_paths
from pipeline.cleansing.name import (
    clean_name,
    is_ditto_token,
    is_explicit_non_political_corp_name,
    is_non_entity_reference_name,
    is_subtotal_leak_name,
)
from pipeline.gemini_summary_verifier import (
    BATCH_SUCCEEDED_STATES,
    BillingOrAuthStop,
    build_batch_jsonl_file,
    compute_usage_cost_usd,
    create_batch_job,
    download_batch_results,
    extract_batch_state,
    parse_gemini_json_response,
    poll_batch_job,
    render_pages_image_b64,
    upload_file_resumable,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio, safe_replace, utc_now_iso
from pipeline.org_matching import extract_political_org_reconcile_keys
from scripts.eval_diet_clause_gemini_decision2 import resolve_gemini_api_key
from scripts.reocr_p5_unlisted_high_value import match_unique_catalog_org, reverse_lookup_source_rows

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_THINKING = "minimal"
DEFAULT_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_HIGH"
DEFAULT_AUDIT_CSV = Path(r"D:\local_data\Giin\private\phase1_r7_refresh\p5_unlisted_mece_audit.csv")
DEFAULT_WORK_DIR = Path(r"D:\local_data\Giin\private\phase1_r7_refresh\drop208_partb_batch")
MAX_PAGES_PER_CHUNK = 300

ROW_TYPES = (
    "political_org",
    "non_political_corp",
    "individual",
    "subtotal_or_header",
    "deleted_page",
    "unreadable",
)

TIER_C_ALLOWED_TABLES = frozenset({
    "form_07_donations",
    "form_11_party_payments",
    "form_15_political_expenses",
})

_VISIBLE_OCR_NOISE_RE = re.compile(
    r"[A-Za-z]{3,}|[<>\\/|{}~\[\]\^]|[\.・]{2,}|[〃\"”“″′]|"
    r"([\u4e00-\u9fff\u3040-\u30ff]{2,})\1|"
    r"(?:民|国|支|部|選|挙|区){3,}|"
    r"(?:自由民主|立憲民主|国民民主|日本共産|社会民主|公明|参政)[覚尚学営堂]|"
    r"目田|白山民|文部$|寺部$|連合人$|ユヾ|行政党"
)
_TIER_B_BAD_MARKER_RE = re.compile(r"政党助成金|交付金|自由民主党支部$")
_PARTY_HQ_ALIAS_MAP: Dict[str, str] = {
    "立憲民主党本部": "立憲民主党",
    "国民民主党本部": "国民民主党",
    "公明党本部": "公明党",
    "参政党本部": "参政党",
    "社会民主党本部": "社会民主党",
    "日本維新の会本部": "日本維新の会",
    "日本保守党本部": "日本保守党",
    "れいわ新選組本部": "れいわ新選組",
    "チームみらい本部": "チームみらい",
}
_B23_CORR_RE = re.compile(r"後援会.*後援会|[\s\u3000A-Za-z]{4,}|十[^\s]|文部|寺部")

SYSTEM_INSTRUCTION = """\
あなたは日本の政治資金収支報告書PDF（スキャン画像）の明細行に記載された「相手先名称（寄附者・交付先・支出先）」を厳密に判読する監査員です。
各行について、指定された金額・日付・OCR読み取り値を手がかりに画像上の該当行を特定し、以下のルールで JSON のみ返してください。

厳守ルール:
1. 推測で名称を補完しない。画像上で明確に読める正式名称（空白や改行を自然に結合したもの）を返す。読めない・該当行が見つからない場合は row_type="unreadable", confidence="low"。
2. ページ全体が斜線・取消線・手書き「訂正願により削除」等で抹消されている場合は page_deleted=true とし、全行 row_type="deleted_page" を返す。
3. 該当行が「〃」「同上」の場合は、同一ページ直前の印字・記載行の名称を展開して返す。
4. 該当行が「この頁の小計」「合計」「(計)」「その他の寄附」「その他の支出」等の小計・集計・表頭行である場合は row_type="subtotal_or_header" を返す。
5. 企業・株式会社・社団法人・財団法人・学校・組合・商工会・病院・ホテル・商店等の非政治団体であれば row_type="non_political_corp"（ただし「政治連盟」「政治団体」「後援会」「支部」「国民政治協会」「党」は political_org）。
6. 個人名であれば row_type="individual"。
7. 2段組（上段/下段に別団体・別金額がある表、例：維新の会）では、指定金額と日付に一致する段の団体名のみを返す。
8. 「広報宣伝車の譲受」等の事由が氏名欄にあり、住所欄に政治団体名（例：〇〇支部）が書かれている場合は、その政治団体名を official_name に返す。
9. row_key は入力で与えられた文字列をそのまま一字一句変えずに返す。
"""

RESULTS_CSV_COLUMNS = (
    ("page_key", "ページキー"),
    ("report_uid", "論理報告書ID"),
    ("form_no", "様式番号"),
    ("page_no", "頁"),
    ("row_key", "行キー"),
    ("bucket", "監査区分"),
    ("entity_id", "旧エンティティID"),
    ("amount", "金額"),
    ("date_str", "日付"),
    ("ocr_name_raw", "OCR名称_原文"),
    ("row_type", "判定種別"),
    ("official_name", "判読名称"),
    ("confidence", "信頼度"),
    ("page_deleted", "削除頁フラグ"),
    ("note", "判読メモ"),
    ("action", "採用区分"),
    ("applied_name", "適用名称"),
)


def build_response_schema() -> Dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "page_deleted": {"type": "BOOLEAN"},
            "rows": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "row_key": {"type": "STRING"},
                        "row_type": {"type": "STRING", "enum": list(ROW_TYPES)},
                        "official_name": {"type": "STRING"},
                        "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
                        "note": {"type": "STRING"},
                    },
                    "required": ["row_key", "row_type", "official_name", "confidence", "note"],
                },
            },
        },
        "required": ["page_deleted", "rows"],
    }


def load_partb_targets(audit_csv: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with audit_csv.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        next(r, None)
        next(r, None)
        for row in r:
            if len(row) < 7:
                continue
            rows.append({
                "bucket": row[0],
                "uid": row[2],
                "name": row[3],
                "pairs": int(row[4]),
                "act": int(row[5]),
                "amount": int(row[6]),
            })
    a12d = [x for x in rows if x["bucket"] in ("A1", "A2", "A4", "D") and x["act"] > 0]
    b23_corr = [
        x for x in rows
        if x["bucket"] in ("B2", "B3")
        and x["act"] > 0
        and (len(x["name"]) >= 22 or bool(_B23_CORR_RE.search(x["name"])))
    ]
    return sorted(a12d + b23_corr, key=lambda z: -z["amount"])


def enrich_rows_with_address(conn: sqlite3.Connection, src_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_tbl: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for sr in src_rows:
        by_tbl[sr["table"]].append(sr)
    for tbl, items in by_tbl.items():
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
        addr_col = next(
            (c for c in ("address_raw", "grantor_address_raw", "donor_address_raw", "payee_address_raw", "recipient_address_raw", "office_address_raw") if c in cols),
            None,
        )
        if not addr_col:
            for it in items:
                it["address_raw"] = ""
            continue
        id_map: Dict[int, str] = {}
        ids = [int(it["row_id"]) for it in items]
        for i in range(0, len(ids), 400):
            chunk = ids[i : i + 400]
            ph = ",".join("?" for _ in chunk)
            for rid, aval in conn.execute(
                f"SELECT id, COALESCE({addr_col}, '') FROM {tbl} WHERE id IN ({ph})",
                chunk,
            ).fetchall():
                id_map[int(rid)] = str(aval or "")
        for it in items:
            it["address_raw"] = id_map.get(int(it["row_id"]), "")
    return src_rows


def make_page_key(file_path: str, page_no: int) -> str:
    return f"{Path(file_path).name}::p{int(page_no)}"


def group_rows_by_page(src_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for sr in src_rows:
        fp = str(sr.get("file_path") or "")
        pno = sr.get("page_no")
        if not fp or not pno or not Path(fp).exists():
            continue
        grouped[(fp, int(pno))].append(dict(sr))
    pages: List[Dict[str, Any]] = []
    for (fp, pno), items in sorted(grouped.items(), key=lambda kv: (-max(x["entity_amount"] for x in kv[1]), kv[0][0], kv[0][1])):
        items.sort(key=lambda x: (x.get("row_index") if x.get("row_index") is not None else 999, int(x["row_id"])))
        pages.append({
            "page_key": make_page_key(fp, pno),
            "file_path": fp,
            "page_no": pno,
            "report_uid": int(items[0]["report_uid"]),
            "form_no": int(items[0]["form_no"]),
            "pref_code": str(items[0].get("pref_code") or "00"),
            "rows": items,
        })
    return pages


def build_page_request_payload(
    page_info: Dict[str, Any],
    image_b64_tuple: Tuple[int, str, str],
    *,
    thinking_level: str = DEFAULT_THINKING,
    media_resolution: str = DEFAULT_MEDIA_RESOLUTION,
    max_output_tokens: int = 8192,
) -> Dict[str, Any]:
    pno, mime, b64 = image_b64_tuple
    lines = [
        f"以下の政治資金収支報告書ページ（様式: その{page_info['form_no']}, p.{pno}）から、指定された対象行の相手先名称を厳密に読み取り JSON で返してください。",
        "",
        "[対象行一覧]",
    ]
    for it in page_info["rows"]:
        rkey = f"{it['table']}:{it['row_id']}"
        ridx = it.get("row_index")
        idx_lbl = f"r{ridx}" if ridx is not None else "r?"
        amt = int(it.get("amount") or 0)
        dt = str(it.get("date_str") or "").strip() or "(日付なし)"
        nm = str(it.get("name_raw") or "").strip()[:120]
        ad = str(it.get("address_raw") or "").strip()[:100]
        lines.append(
            f"- row_key={rkey} | {idx_lbl} | 金額={amt:,}円 | 日付={dt} | OCR名称={nm!r} | OCR住所={ad!r}"
        )
    parts = [
        {"text": "\n".join(lines)},
        {"text": f"[ページ p.{pno}]"},
        {"inlineData": {"mimeType": mime, "data": b64}},
    ]
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": build_response_schema(),
            "thinkingConfig": {"thinkingLevel": str(thinking_level)},
            "mediaResolution": str(media_resolution),
            "maxOutputTokens": int(max_output_tokens),
        },
    }


def chunk_pages(pages: Sequence[Dict[str, Any]], max_per_chunk: int = MAX_PAGES_PER_CHUNK) -> List[List[Dict[str, Any]]]:
    step = max(1, int(max_per_chunk))
    return [list(pages[i : i + step]) for i in range(0, len(pages), step)]


def estimate_pages_cost(
    pages: Sequence[Dict[str, Any]],
    *,
    model: str = DEFAULT_MODEL,
) -> Dict[str, Any]:
    n_pages = len(pages)
    n_rows = sum(len(p["rows"]) for p in pages)
    # 180dpi cropped single page (~1,120 img tokens + ~480 text/system tokens), output ~90 tok/row + 100 base, minimal thinking ~100
    est_prompt = n_pages * 1550 + n_rows * 65
    est_cand = n_pages * 60 + n_rows * 75
    est_thought = n_pages * 100
    usage = {
        "promptTokenCount": est_prompt,
        "candidatesTokenCount": est_cand,
        "thoughtsTokenCount": est_thought,
    }
    cost = compute_usage_cost_usd(model, usage, batch_discount=True)
    return {
        "model": model,
        "pages": n_pages,
        "rows": n_rows,
        "chunks": (n_pages + MAX_PAGES_PER_CHUNK - 1) // MAX_PAGES_PER_CHUNK if n_pages else 0,
        "est_prompt_tokens": est_prompt,
        "est_candidates_tokens": est_cand,
        "est_thoughts_tokens": est_thought,
        "est_cost_usd": round(float(cost["cost_usd"]), 4),
    }


def has_visible_ocr_noise(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return True
    if is_ditto_token(s) or is_subtotal_leak_name(s) or is_non_entity_reference_name(s):
        return True
    if len(s) >= 28:
        return True
    return bool(_VISIBLE_OCR_NOISE_RE.search(s))


def classify_row_adoption(
    src_row: Dict[str, Any],
    pred: Dict[str, Any],
    *,
    page_deleted: bool,
    exact_map: Dict[str, Set[str]],
    prefix_cands: Sequence[Tuple[str, str, str]],
    catalog_keys: Set[str],
) -> Tuple[str, str]:
    """Return `(action, applied_name)` using strict Tier A/B/C guards.

    Actions: `tier_a_catalog`, `tier_b_clean`, `tier_c_corp`, `skip_unchanged`, `review`.
    """
    if page_deleted:
        return ("review", "")
    row_type = str(pred.get("row_type") or "")
    conf = str(pred.get("confidence") or "")
    official = str(pred.get("official_name") or "").strip()
    if conf != "high" or row_type not in ("political_org", "non_political_corp") or not official:
        return ("review", "")

    cl = clean_name(official)
    clean_off = cl.cleaned_text.strip()
    old_cleaned = str(src_row.get("cleaned_name") or "").strip()
    if not clean_off or is_ditto_token(clean_off) or is_subtotal_leak_name(clean_off) or is_non_entity_reference_name(clean_off):
        return ("review", "")

    if row_type == "non_political_corp":
        if src_row.get("table") not in TIER_C_ALLOWED_TABLES:
            return ("review", "")
        if not is_explicit_non_political_corp_name(clean_off):
            return ("review", "")
        if any(k in catalog_keys for k in extract_political_org_reconcile_keys(clean_off)):
            return ("review", "")
        if clean_off == old_cleaned:
            return ("skip_unchanged", "")
        return ("tier_c_corp", clean_off)

    # row_type == "political_org"
    hq_alias = _PARTY_HQ_ALIAS_MAP.get(clean_off)
    if hq_alias:
        clean_off = hq_alias
    hit = match_unique_catalog_org(
        clean_off,
        exact_map,
        prefix_cands,
        pref_code=str(src_row.get("pref_code") or ""),
    )
    if hit:
        cl_hit = clean_name(hit)
        hit_nm = cl_hit.cleaned_text or hit
        if hit_nm == old_cleaned:
            return ("skip_unchanged", "")
        return ("tier_a_catalog", hit_nm)

    # Tier B: unlisted political_org repair only when source row is visibly corrupted or in A1/A2/A4
    bucket = str(src_row.get("bucket") or "")
    name_raw = str(src_row.get("name_raw") or "")
    flags = set(cl.confidence_flags or ())
    if (
        (bucket in ("A1", "A2", "A4") or has_visible_ocr_noise(name_raw))
        and 3 <= len(cl.entity_key) <= 38
        and "NAME_INVALID_SYMBOL" not in flags
        and "NAME_TOO_LONG" not in flags
        and not _TIER_B_BAD_MARKER_RE.search(clean_off)
    ):
        if clean_off == old_cleaned:
            return ("skip_unchanged", "")
        return ("tier_b_clean", clean_off)

    return ("review", "")


def _build_catalog_maps(conn: sqlite3.Connection) -> Tuple[Dict[str, Set[str]], List[Tuple[str, str, str]], Set[str]]:
    exact_map: Dict[str, Set[str]] = defaultdict(set)
    prefix_cands: List[Tuple[str, str, str]] = []
    catalog_keys: Set[str] = set()
    for pc, nm in conn.execute(
        "SELECT pref_code, official_org_name FROM r7_org_catalog WHERE fiscal_year='R7' AND status!='non_report'"
    ).fetchall():
        ns = str(nm or "").strip()
        pcs = str(pc or "00").zfill(2)
        for k in extract_political_org_reconcile_keys(ns):
            exact_map[k].add(ns)
            catalog_keys.add(k)
            if len(k) >= 9:
                prefix_cands.append((k, pcs, ns))
    for pc, nm in conn.execute("SELECT pref_code, org_name FROM core_organizations").fetchall():
        ns = str(nm or "").strip()
        pcs = str(pc or "00").zfill(2)
        for k in extract_political_org_reconcile_keys(ns):
            exact_map[k].add(ns)
            catalog_keys.add(k)
            if len(k) >= 9:
                prefix_cands.append((k, pcs, ns))
    return exact_map, prefix_cands, catalog_keys


def _load_cached_page_results(cache_path: Path) -> Dict[str, Dict[str, Any]]:
    import json

    out: Dict[str, Dict[str, Any]] = {}
    if not cache_path.exists():
        return out
    for ln in cache_path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        obj = json.loads(ln)
        if obj.get("page_key"):
            out[str(obj["page_key"])] = obj
    return out


def _save_cached_page_results(cache_path: Path, cache: Dict[str, Dict[str, Any]]) -> None:
    import json

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for k in sorted(cache.keys()):
            f.write(json.dumps(cache[k], ensure_ascii=False) + "\n")
    safe_replace(tmp, cache_path)


def _write_two_row_csv(path: Path, rows: Sequence[List[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in RESULTS_CSV_COLUMNS])
        w.writerow([c[1] for c in RESULTS_CSV_COLUMNS])
        w.writerows(rows)


def submit_and_wait(
    pages: Sequence[Dict[str, Any]],
    work_dir: Path,
    *,
    model: str = DEFAULT_MODEL,
    max_est_cost_usd: float = 2.00,
) -> Dict[str, Any]:
    import json

    est = estimate_pages_cost(pages, model=model)
    print(f"[PARTB-EST] {est}", flush=True)
    if est["est_cost_usd"] > max_est_cost_usd:
        raise RuntimeError(f"Estimated cost ${est['est_cost_usd']:.4f} exceeds cap ${max_est_cost_usd:.2f}")

    api_key, key_src = resolve_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found")
    print(f"[PARTB] API key resolved from {key_src}", flush=True)

    work_dir.mkdir(parents=True, exist_ok=True)
    cache_path = work_dir / "results_by_page.jsonl"
    jobs_path = work_dir / "batch_jobs.json"
    cache = _load_cached_page_results(cache_path)
    jobs_state: Dict[str, Any] = json.loads(jobs_path.read_text(encoding="utf-8")) if jobs_path.exists() else {}

    pending_pages = [p for p in pages if p["page_key"] not in cache]
    print(f"[PARTB] total_pages={len(pages)} cached={len(cache)} pending={len(pending_pages)}", flush=True)

    chunks = chunk_pages(pending_pages, MAX_PAGES_PER_CHUNK)
    for ci, ch in enumerate(chunks, start=1):
        chunk_id = f"chunk_{ci:02d}_{len(ch)}p"
        in_jsonl = work_dir / f"{chunk_id}_input.jsonl"
        out_jsonl = work_dir / f"{chunk_id}_output.jsonl"
        st = jobs_state.get(chunk_id, {})

        # Reuse already-completed chunk output if present
        if st.get("state") in BATCH_SUCCEEDED_STATES and out_jsonl.exists():
            print(f"[PARTB][{chunk_id}] Already succeeded; reloading {out_jsonl.name}", flush=True)
            raw_out = [json.loads(ln) for ln in out_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        else:
            batch_name = str(st.get("batch_name") or "")
            if not batch_name:
                print(f"[PARTB][{chunk_id}] Rendering {len(ch)} pages (180dpi JPEG cropped)...", flush=True)
                entries: List[Dict[str, Any]] = []
                for idx, pg in enumerate(ch, start=1):
                    imgs = render_pages_image_b64(
                        pg["file_path"],
                        [pg["page_no"]],
                        dpi=180,
                        image_format="jpeg",
                        quality=85,
                        crop_table=True,
                    )
                    if not imgs:
                        continue
                    req = build_page_request_payload(pg, imgs[0])
                    entries.append({"key": pg["page_key"], "request": req})
                    if idx % 50 == 0:
                        print(f"  rendered {idx}/{len(ch)}", flush=True)
                info = build_batch_jsonl_file(entries, in_jsonl)
                print(f"[PARTB][{chunk_id}] Built {info['line_count']} requests ({info['size_bytes']/1e6:.1f} MB)", flush=True)
                file_name = upload_file_resumable(api_key, in_jsonl, display_name=f"drop208_partb_{chunk_id}")
                print(f"[PARTB][{chunk_id}] Uploaded -> {file_name}", flush=True)
                created = create_batch_job(api_key, model, file_name, display_name=f"drop208_partb_{chunk_id}")
                batch_name = str(created["name"])
                st = {"batch_name": batch_name, "input_file": file_name, "state": extract_batch_state(created), "created_at": utc_now_iso()}
                jobs_state[chunk_id] = st
                atomic_write_json(jobs_path, jobs_state)
                print(f"[PARTB][{chunk_id}] Created batch job -> {batch_name}", flush=True)

            print(f"[PARTB][{chunk_id}] Polling {batch_name}...", flush=True)
            final_status = poll_batch_job(
                api_key,
                batch_name,
                poll_interval_sec=15.0,
                max_poll_interval_sec=30.0,
                timeout_sec=3600.0,
                on_poll=lambda d, cid=chunk_id: print(f"  [{cid}] state={extract_batch_state(d)}", flush=True),
            )
            fstate = extract_batch_state(final_status)
            st["state"] = fstate
            st["finished_at"] = utc_now_iso()
            jobs_state[chunk_id] = st
            atomic_write_json(jobs_path, jobs_state)
            if fstate not in BATCH_SUCCEEDED_STATES:
                raise RuntimeError(f"Batch {chunk_id} ({batch_name}) ended in state={fstate}")
            raw_out = download_batch_results(api_key, final_status, output_path=out_jsonl)
            print(f"[PARTB][{chunk_id}] Downloaded {len(raw_out)} rows -> {out_jsonl.name}", flush=True)

        # Parse & store in resumable page cache
        for item in raw_out:
            pkey = str(item.get("key") or "").strip()
            if not pkey:
                continue
            resp_json = item.get("response") or {}
            cost_info = compute_usage_cost_usd(model, resp_json.get("usageMetadata"), batch_discount=True)
            err_block = item.get("error") or item.get("status")
            if err_block and "response" not in item:
                cache[pkey] = {
                    "page_key": pkey,
                    "ok": False,
                    "error": str(err_block)[:300],
                    "parsed": None,
                    **cost_info,
                }
                continue
            parsed_obj, parse_err = parse_gemini_json_response(resp_json)
            cache[pkey] = {
                "page_key": pkey,
                "ok": not bool(parse_err),
                "error": parse_err or "",
                "parsed": parsed_obj,
                **cost_info,
            }
        _save_cached_page_results(cache_path, cache)

    total_cost = sum(float(v.get("cost_usd") or 0.0) for v in cache.values())
    ok_pages = sum(1 for v in cache.values() if v.get("ok"))
    p_tok = sum(int(v.get("prompt_tokens") or 0) for v in cache.values())
    c_tok = sum(int(v.get("candidates_tokens") or 0) for v in cache.values())
    t_tok = sum(int(v.get("thoughts_tokens") or 0) for v in cache.values())
    summary = {
        "model": model,
        "cached_pages": len(cache),
        "ok_pages": ok_pages,
        "fail_pages": len(cache) - ok_pages,
        "prompt_tokens": p_tok,
        "candidates_tokens": c_tok,
        "thoughts_tokens": t_tok,
        "total_cost_usd": round(total_cost, 6),
    }
    atomic_write_json(work_dir / "partb_cost_summary.json", summary)
    print(f"[PARTB][DONE] {summary}", flush=True)
    return summary


def apply_results(
    base_db: Path,
    pages: Sequence[Dict[str, Any]],
    work_dir: Path,
    *,
    execute: bool = False,
) -> Dict[str, Any]:
    cache = _load_cached_page_results(work_dir / "results_by_page.jsonl")
    if not cache:
        raise RuntimeError(f"No cached results found in {work_dir / 'results_by_page.jsonl'}")

    conn = sqlite3.connect(str(base_db), timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        exact_map, prefix_cands, catalog_keys = _build_catalog_maps(conn)
        counts: Dict[str, int] = defaultdict(int)
        all_csv_rows: List[List[Any]] = []
        review_rows: List[Tuple[int, List[Any]]] = []
        updates: List[Tuple[str, int, str, str, str]] = []  # (table, row_id, clean_name, entity_key, action)

        for pg in pages:
            pkey = pg["page_key"]
            entry = cache.get(pkey)
            parsed = (entry or {}).get("parsed") if entry and entry.get("ok") else None
            page_deleted = bool((parsed or {}).get("page_deleted"))
            pred_by_key = {
                str(r.get("row_key") or "").split("|")[0].strip(): r
                for r in ((parsed or {}).get("rows") or [])
                if isinstance(r, dict)
            }
            for sr in pg["rows"]:
                rkey = f"{sr['table']}:{sr['row_id']}"
                pred = pred_by_key.get(rkey) or {
                    "row_type": "deleted_page" if page_deleted else "unreadable",
                    "official_name": "",
                    "confidence": "low",
                    "note": "missing_prediction" if parsed else (entry or {}).get("error", "no_cache"),
                }
                action, applied_nm = classify_row_adoption(
                    sr,
                    pred,
                    page_deleted=page_deleted,
                    exact_map=exact_map,
                    prefix_cands=prefix_cands,
                    catalog_keys=catalog_keys,
                )
                counts[action] += 1
                row_out = [
                    pkey,
                    sr["report_uid"],
                    sr["form_no"],
                    sr["page_no"],
                    rkey,
                    sr["bucket"],
                    sr["entity_id"],
                    sr["amount"],
                    sr["date_str"],
                    sr["name_raw"],
                    pred.get("row_type", ""),
                    pred.get("official_name", ""),
                    pred.get("confidence", ""),
                    1 if page_deleted else 0,
                    pred.get("note", ""),
                    action,
                    applied_nm,
                ]
                all_csv_rows.append(row_out)
                if action == "review":
                    review_rows.append((int(sr["amount"] or 0), row_out))
                elif action in ("tier_a_catalog", "tier_b_clean", "tier_c_corp"):
                    cl = clean_name(applied_nm)
                    updates.append((sr["table"], int(sr["row_id"]), cl.cleaned_text, cl.entity_key, action))

        _write_two_row_csv(work_dir / "partb_results.csv", all_csv_rows)
        review_rows.sort(key=lambda x: -x[0])
        _write_two_row_csv(work_dir / "partb_review_queue.csv", [r for _, r in review_rows])

        print(f"[PARTB-APPLY] execute={execute} counts={dict(counts)} updates={len(updates)} review={len(review_rows)}", flush=True)
        for tbl, rid, nm, _ek, act in updates[:25]:
            print(f"  [{act}] {tbl}:{rid} -> {nm!r}", flush=True)

        applied = 0
        if execute and updates:
            for i in range(0, len(updates), 50):
                for tbl, rid, nm, ek, _act in updates[i : i + 50]:
                    cur = conn.execute(
                        f"UPDATE {tbl} SET cleaned_name = ?, name_entity_key = ?, entity_id = NULL WHERE id = ?",
                        (nm, ek, rid),
                    )
                    applied += max(0, int(cur.rowcount or 0))
                conn.commit()
            print(f"[PARTB-APPLY][DONE] applied_rows={applied}", flush=True)
        return {"counts": dict(counts), "updates": len(updates), "applied": applied, "review": len(review_rows)}
    finally:
        conn.close()


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Drop 208 Part B Gemini 3.5 Flash-Lite Batch API counterparty verifier.")
    parser.add_argument("--base-db", default=str(pf_paths.get_default_base_db()))
    parser.add_argument("--audit-csv", default=str(DEFAULT_AUDIT_CSV))
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-est-cost-usd", type=float, default=2.00)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--estimate-only", action="store_true")
    mode.add_argument("--submit-and-wait", action="store_true")
    mode.add_argument("--apply-dry-run", action="store_true")
    mode.add_argument("--apply-execute", action="store_true")
    args = parser.parse_args()

    targets = load_partb_targets(Path(args.audit_csv))
    conn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    try:
        src_rows = reverse_lookup_source_rows(conn, targets)
        src_rows = enrich_rows_with_address(conn, src_rows)
    finally:
        conn.close()
    pages = group_rows_by_page(src_rows)
    print(f"[PARTB] targets={len(targets)} src_rows={len(src_rows)} unique_pages={len(pages)}", flush=True)

    work_dir = Path(args.work_dir)
    if args.submit_and_wait:
        submit_and_wait(pages, work_dir, model=args.model, max_est_cost_usd=args.max_est_cost_usd)
    elif args.apply_dry_run:
        apply_results(Path(args.base_db), pages, work_dir, execute=False)
    elif args.apply_execute:
        apply_results(Path(args.base_db), pages, work_dir, execute=True)
    else:
        est = estimate_pages_cost(pages, model=args.model)
        print(f"[PARTB-ESTIMATE] {est}", flush=True)
        if est["est_cost_usd"] > args.max_est_cost_usd:
            raise SystemExit(f"Estimate ${est['est_cost_usd']:.4f} exceeds cap ${args.max_est_cost_usd:.2f}")


if __name__ == "__main__":
    main()
