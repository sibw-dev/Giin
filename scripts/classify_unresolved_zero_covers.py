# -*- coding: utf-8 -*-
"""Classify unresolved `zero_excluded` page-1 covers via Gemini Decisions API.

Targets `r7_org_catalog` rows with `org_category = '未判定' AND status = 'zero_excluded'`.
Reuses `gemini-decision-2` (`v1beta/decisions`) to read the actual checkbox marks on
page 1 (政治資金収支報告書 表紙・その1). Writes a resumable JSONL audit log and,
with `--execute`, persists resolved categories/flags into `batch.db` `page_jobs`
(`page_no = 1`, 50-row batched commits). Never guesses unclear/blank covers.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import httpx  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from pipeline.paths import get_default_base_db, get_default_batch_db  # noqa: E402
from scripts.eval_diet_clause_gemini_decision2 import (  # noqa: E402
    BillingOrAuthStop,
    DECISIONS_ENDPOINT,
    DEFAULT_MODEL,
    INPUT_USD_PER_MILLION,
    resolve_gemini_api_key,
)

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

CHOICE_TO_MECE: Dict[str, str] = {
    "party": "政党",
    "party_branch": "政党の支部",
    "fund_org": "政治資金団体",
    "other": "その他の政治団体",
}

COVER_QUESTIONS: Dict[str, Dict[str, Any]] = {
    "is_cover_page": {
        "type": "noul",
        "instructions": (
            "この画像は日本の政治資金収支報告書の表紙（第14号様式 その1、または都道府県・総務省の同等の表紙）ですか？"
            "解散届・異動届・添付書類・白紙・一覧表・別の様式（その2以降）のみの場合は False としてください。"
        ),
    },
    "org_category_choice": {
        "type": "choice",
        "instructions": (
            "表紙（その1）の「政治団体の区分」欄で、実際にチェック印・丸囲み・レ点・塗りつぶし・"
            "斜線等で選択されている項目はどれですか？空欄の枠線のみ・汚れ・未チェックの場合は unclear を選んでください。"
        ),
        "criteria": {
            "party": "「政党」にチェック印または丸囲みがある（支部ではなく本部）",
            "party_branch": "「政党の支部」にチェック印または丸囲みがある",
            "fund_org": "「政治資金団体」にチェック印または丸囲みがある",
            "other": (
                "「その他の政治団体」「その他の政治団体の支部」"
                "「政治資金規正法第18条の2第1項の規定による政治団体」のいずれかにチェック印または丸囲みがある"
            ),
            "unclear": "いずれの区分にもチェック印がない、判読不能、または表紙（その1）ではない",
        },
    },
    "fund_mgmt_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）の「資金管理団体の指定の有無」欄で、「有」にチェック印または丸囲みがありますか？"
            "「無」・空欄・判読不能・表紙以外の場合は False としてください。"
        ),
    },
    "diet_related_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）の「国会議員関係政治団体の区分」欄で、第1号・第2号・第3号・みなし1号のいずれかに"
            "チェック印（または「国会議員関係政治団体の特例適用」の該当有マーク）が付いていますか？"
            "空欄・非該当・地方議員のみ・判読不能の場合は False としてください。"
        ),
    },
}


def render_page1_images(
    pdf_path: str,
    full_dpi: int = 160,
    crop_dpi: int = 220,
) -> Tuple[str, str]:
    """Render page 1 full image and lower/middle checkbox crop as base64 JPEGs."""
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        if len(pdf) == 0:
            raise ValueError("PDF has 0 pages")
        page = pdf[0]
        full_pil = page.render(scale=full_dpi / 72.0).to_pil().convert("RGB")
        hi_pil = page.render(scale=crop_dpi / 72.0).to_pil().convert("RGB")
    finally:
        pdf.close()

    hw, hh = hi_pil.size
    # Crop covering 政治団体の区分 / 資金管理団体 / 国会議員関係政治団体の区分
    crop_pil = hi_pil.crop((0, int(hh * 0.28), hw, int(hh * 0.96)))

    buf_full = io.BytesIO()
    full_pil.save(buf_full, format="JPEG", quality=85)
    buf_crop = io.BytesIO()
    crop_pil.save(buf_crop, format="JPEG", quality=90)
    return (
        base64.b64encode(buf_full.getvalue()).decode("ascii"),
        base64.b64encode(buf_crop.getvalue()).decode("ascii"),
    )


def load_unresolved_targets(base_db: Path, batch_db: Path) -> List[Dict[str, Any]]:
    """Load `未判定 / zero_excluded` rows from base.db joined with batch.db pdf_files."""
    cb = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True, timeout=30.0)
    cb.row_factory = sqlite3.Row
    try:
        rows = cb.execute(
            """
            SELECT pref_code, org_key, official_org_name, sample_pdf_name
            FROM r7_org_catalog
            WHERE org_category = '未判定' AND status = 'zero_excluded'
            ORDER BY pref_code, official_org_name
            """
        ).fetchall()
    finally:
        cb.close()

    by_fn = {str(r["sample_pdf_name"]): dict(r) for r in rows if r["sample_pdf_name"]}
    cbt = sqlite3.connect(f"file:{batch_db}?mode=ro", uri=True, timeout=30.0)
    cbt.row_factory = sqlite3.Row
    try:
        fn_to_file: Dict[str, Tuple[int, str]] = {}
        for r in cbt.execute("SELECT file_id, file_path FROM pdf_files").fetchall():
            bn = os.path.basename(str(r["file_path"] or ""))
            if bn in by_fn and bn not in fn_to_file:
                fn_to_file[bn] = (int(r["file_id"]), str(r["file_path"] or ""))
    finally:
        cbt.close()

    targets: List[Dict[str, Any]] = []
    for fn, row in by_fn.items():
        if fn not in fn_to_file:
            continue
        fid, fpath = fn_to_file[fn]
        targets.append(
            {
                "file_id": fid,
                "file_path": fpath,
                "sample_pdf_name": fn,
                "pref_code": str(row["pref_code"]),
                "org_key": str(row["org_key"]),
                "official_org_name": str(row["official_org_name"]),
            }
        )
    return targets


def call_cover_decision_api(
    client: httpx.Client,
    api_key: str,
    model: str,
    target: Dict[str, Any],
    full_b64: str,
    crop_b64: str,
    max_retries: int = 3,
) -> Dict[str, Any]:
    context_text = (
        "日本の政治資金収支報告書の1ページ目（表紙・その1）です。"
        "1枚目はページ全体、2枚目は中下部（「政治団体の区分」「資金管理団体」「国会議員関係政治団体の区分」欄）の拡大画像です。"
        "必ず画像上の実際のチェック印・丸囲み・レ点・塗りつぶしで判定してください。"
        f"参考団体名: {target.get('official_org_name', '')}"
    )
    payload = {
        "model": model,
        "input": [
            {"type": "text", "text": context_text},
            {"type": "image", "mime_type": "image/jpeg", "data": full_b64, "resolution": "medium"},
            {"type": "image", "mime_type": "image/jpeg", "data": crop_b64, "resolution": "high"},
        ],
        "questions": COVER_QUESTIONS,
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    last_err = ""
    for attempt in range(max_retries + 1):
        t0 = time.time()
        try:
            resp = client.post(DECISIONS_ENDPOINT, headers=headers, json=payload, timeout=90.0)
        except Exception as exc:
            last_err = f"network:{exc}"
            if attempt < max_retries:
                time.sleep(2.0 ** attempt)
                continue
            return {"error": last_err, "latency_sec": round(time.time() - t0, 2)}

        dt = round(time.time() - t0, 2)
        if resp.status_code == 200:
            data = resp.json()
            data["_latency_sec"] = dt
            return data
        if resp.status_code in (401, 402, 403):
            raise BillingOrAuthStop(f"HTTP {resp.status_code}: {resp.text[:500]}")
        last_err = f"HTTP {resp.status_code}: {resp.text[:500]}"
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
            time.sleep(2.0 ** (attempt + 1))
            continue
        return {"error": last_err, "latency_sec": dt}
    return {"error": last_err, "latency_sec": 0.0}


def format_decision_record(target: Dict[str, Any], resp: Dict[str, Any], thr: float = 0.5) -> Dict[str, Any]:
    ans = resp.get("answers") or {}
    usage = resp.get("usage") or {}
    in_tok = int(usage.get("total_input_tokens") or 0)
    cost = round(in_tok * INPUT_USD_PER_MILLION / 1_000_000.0, 6)

    def _noul(key: str) -> Optional[float]:
        v = (ans.get(key) or {}).get("noul")
        return round(float(v), 4) if v is not None else None

    obj_cat = ans.get("org_category_choice") or {}
    ch = str(obj_cat.get("choice") or "unclear")
    ch_conf = round(float(obj_cat["confidence"]), 4) if obj_cat.get("confidence") is not None else None
    is_cov_p = _noul("is_cover_page")
    fund_p = _noul("fund_mgmt_checked")
    diet_p = _noul("diet_related_checked")

    is_cover = is_cov_p is not None and is_cov_p >= thr
    mece_cat = CHOICE_TO_MECE.get(ch, "未判定") if is_cover else "未判定"

    return {
        "file_id": target["file_id"],
        "sample_pdf_name": target["sample_pdf_name"],
        "pref_code": target["pref_code"],
        "org_key": target["org_key"],
        "official_org_name": target["official_org_name"],
        "file_path": target["file_path"],
        "is_cover_page": is_cover,
        "is_cover_page_prob": is_cov_p,
        "org_category_choice": ch,
        "org_category_conf": ch_conf,
        "mece_category": mece_cat,
        "fund_mgmt_checked": bool(fund_p is not None and fund_p >= thr),
        "fund_mgmt_prob": fund_p,
        "diet_related_checked": bool(diet_p is not None and diet_p >= thr),
        "diet_related_prob": diet_p,
        "input_tokens": in_tok,
        "est_cost_usd": cost,
        "latency_sec": float(resp.get("_latency_sec") or resp.get("latency_sec") or 0.0),
        "error": str(resp.get("error") or ""),
    }


def apply_decisions_to_batch_db(batch_db: Path, records: List[Dict[str, Any]], chunk_size: int = 50) -> int:
    """Persist resolved cover classifications into batch.db page_jobs (page_no = 1)."""
    updates: List[Tuple[str, int]] = []
    conn = sqlite3.connect(str(batch_db), timeout=60.0)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        existing_map: Dict[int, str] = {}
        fids = [int(r["file_id"]) for r in records if not r.get("error")]
        if fids:
            ph = ",".join("?" * len(fids))
            for fid, sj in conn.execute(
                f"SELECT file_id, structured_json FROM page_jobs WHERE file_id IN ({ph}) AND page_no = 1",
                fids,
            ).fetchall():
                existing_map[int(fid)] = str(sj or "")

        for r in records:
            if r.get("error"):
                continue
            ch = str(r.get("org_category_choice") or "")
            if not r.get("is_cover_page") or ch not in CHOICE_TO_MECE:
                continue
            fid = int(r["file_id"])
            raw_old = existing_map.get(fid, "")
            obj: Dict[str, Any] = {}
            if raw_old:
                try:
                    parsed = json.loads(raw_old)
                    if isinstance(parsed, dict):
                        obj = parsed
                except Exception:
                    obj = {}
            obj["is_cat_party"] = 1 if ch == "party" else 0
            obj["is_cat_party_branch"] = 1 if ch == "party_branch" else 0
            obj["is_cat_fund_org"] = 1 if ch == "fund_org" else 0
            obj["is_cat_other"] = 1 if ch == "other" else 0
            obj["is_fund_mgmt_org"] = 1 if r.get("fund_mgmt_checked") else 0
            obj["is_diet_member_related_org"] = 1 if r.get("diet_related_checked") else 0
            obj["cover_decision_source"] = DEFAULT_MODEL
            obj["cover_decision_choice"] = ch
            obj["cover_decision_conf"] = r.get("org_category_conf")
            updates.append((json.dumps(obj, ensure_ascii=False), fid))

        for i in range(0, len(updates), chunk_size):
            with conn:
                conn.executemany(
                    """
                    UPDATE page_jobs
                    SET detected_form_no = 1,
                        is_skipped = 0,
                        status = 'done',
                        structured_json = ?
                    WHERE file_id = ? AND page_no = 1
                    """,
                    updates[i : i + chunk_size],
                )
    finally:
        conn.close()
    return len(updates)


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify unresolved zero_excluded page-1 covers via gemini-decision-2")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--batch-db", default=str(get_default_batch_db()))
    parser.add_argument("--out-jsonl", default=str(BASE_DIR / "scratch" / "unresolved_158_cover_decisions.jsonl"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--env-file", default="")
    parser.add_argument("--execute", action="store_true", help="Write resolved categories back to batch.db page_jobs")
    args = parser.parse_args()

    api_key, key_src = resolve_gemini_api_key(args.env_file)
    if not api_key:
        print("[ERROR] GEMINI_API_KEY not found (.env.local / .env / env).", file=sys.stderr)
        return 1
    print(f"[INFO] model={args.model} key_source={key_src} workers={args.workers}", flush=True)

    base_db = Path(args.base_db)
    batch_db = Path(args.batch_db)
    targets = load_unresolved_targets(base_db, batch_db)
    print(f"[INFO] Loaded targets: {len(targets)}", flush=True)

    out_path = Path(args.out_jsonl)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cached: Dict[int, Dict[str, Any]] = {}
    if out_path.is_file():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not rec.get("error"):
                    cached[int(rec["file_id"])] = rec
            except Exception:
                pass
    print(f"[INFO] Resumed cached valid records: {len(cached)}", flush=True)

    pending = [t for t in targets if int(t["file_id"]) not in cached]
    lock = threading.Lock()
    stop_event = threading.Event()
    fatal_error: List[str] = []
    results_by_fid: Dict[int, Dict[str, Any]] = dict(cached)

    def _worker(t: Dict[str, Any], client: httpx.Client) -> Dict[str, Any]:
        if stop_event.is_set():
            return {"file_id": t["file_id"], "error": "aborted_by_billing_or_auth"}
        fp = t["file_path"]
        if not Path(fp).is_file():
            return format_decision_record(t, {"error": f"pdf_missing:{fp}"})
        try:
            full_b64, crop_b64 = render_page1_images(fp)
            resp = call_cover_decision_api(client, api_key, args.model, t, full_b64, crop_b64)
            return format_decision_record(t, resp)
        except BillingOrAuthStop as exc:
            stop_event.set()
            with lock:
                fatal_error.append(str(exc))
            return format_decision_record(t, {"error": f"billing_or_auth:{exc}"})
        except Exception as exc:
            return format_decision_record(t, {"error": f"render_or_call:{exc}"})

    if pending:
        done_cnt = 0
        with out_path.open("a", encoding="utf-8") as fout, httpx.Client() as client:
            with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
                futs = {ex.submit(_worker, t, client): t for t in pending}
                for fut in as_completed(futs):
                    rec = fut.result()
                    done_cnt += 1
                    fid = int(rec["file_id"])
                    if not rec.get("error"):
                        results_by_fid[fid] = rec
                    with lock:
                        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        fout.flush()
                    if done_cnt % 25 == 0 or done_cnt == len(pending):
                        print(f"[PROGRESS] {done_cnt}/{len(pending)} done (total valid={len(results_by_fid)})", flush=True)

    if fatal_error:
        print(f"[FATAL] Stopped due to billing/auth error: {fatal_error[0]}", file=sys.stderr)
        return 2

    all_recs = [results_by_fid[int(t["file_id"])] for t in targets if int(t["file_id"]) in results_by_fid]
    cat_counter = Counter(r["mece_category"] for r in all_recs)
    cov_counter = Counter((r["is_cover_page"], r["org_category_choice"]) for r in all_recs)
    fund_cnt = sum(1 for r in all_recs if r["fund_mgmt_checked"])
    diet_cnt = sum(1 for r in all_recs if r["diet_related_checked"])
    total_tok = sum(int(r.get("input_tokens") or 0) for r in all_recs)
    total_cost = sum(float(r.get("est_cost_usd") or 0.0) for r in all_recs)
    err_cnt = len(targets) - len(all_recs)

    print(
        f"[SUMMARY] targets={len(targets)} valid={len(all_recs)} errors={err_cnt} "
        f"input_tokens={total_tok:,} est_cost_usd=${total_cost:.5f}",
        flush=True,
    )
    print(f"[SUMMARY] by_mece={dict(cat_counter)}", flush=True)
    print(f"[SUMMARY] by_(is_cover,choice)={dict(cov_counter)}", flush=True)
    print(f"[SUMMARY] fund_mgmt=1:{fund_cnt} diet_related=1:{diet_cnt}", flush=True)

    unresolved_recs = [
        r for r in all_recs if not r["is_cover_page"] or r["org_category_choice"] not in CHOICE_TO_MECE
    ]
    if unresolved_recs:
        print(f"[UNRESOLVED] {len(unresolved_recs)} rows:", flush=True)
        for r in unresolved_recs[:40]:
            print(
                f"  pref={r['pref_code']} name={r['official_org_name']!r} "
                f"is_cover={r['is_cover_page']}({r['is_cover_page_prob']}) "
                f"choice={r['org_category_choice']}({r['org_category_conf']}) "
                f"file={r['sample_pdf_name']}",
                flush=True,
            )

    if args.execute:
        updated = apply_decisions_to_batch_db(batch_db, all_recs, chunk_size=50)
        print(f"[APPLY] Updated {updated} page_jobs (page_no=1) rows in {batch_db}", flush=True)
    else:
        print("[DRY-RUN] Pass --execute to persist resolved categories to batch.db", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
