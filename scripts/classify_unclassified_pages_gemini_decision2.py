# -*- coding: utf-8 -*-
"""Classify remaining unclassified `base.db` `page_jobs` pages via Gemini Decisions API (`gemini-decision-2`).

Phase 2 (`CR-GV-02`):
- Targets ONLY pages where `page_jobs.form_no IS NULL OR page_jobs.form_no = 0`
  (after Phase 1 `backfill_page_jobs_form_no.py` restored 4,504 pages at `$0`).
- Zero output tokens (`$0.10 / 1M` input tokens only) -> ~`$0.00005 / page`.
- Default mode is `--estimate-only` (zero API calls). Pass `--execute` to call API.
- Pass `--apply-base-db` to persist high-confidence non-struck classifications
  (`confidence >= 0.75` and `is_struck_through < 0.5`) into `base.db` `page_jobs`
  in 50-row commit batches without ever overwriting positive `form_no`.
- Outputs Resumable JSONL keyed by `job_id` and 2-row-header UTF-8-BOM CSV (`AGENTS.md` §5).
"""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import pypdfium2 as pdfium  # noqa: E402

from pipeline.io_utils import configure_utf8_stdio, utc_now_iso  # noqa: E402
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_public_db,
    get_private_data_dir,
)

JST = timezone(timedelta(hours=9))

DECISIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
DEFAULT_MODEL = "gemini-decision-2"
INPUT_USD_PER_MILLION = 0.10
EST_TOKENS_PER_PAGE = 560
EST_PROMPT_TEXT_TOKENS = 420
EST_COST_PER_PAGE_USD = (EST_TOKENS_PER_PAGE + EST_PROMPT_TEXT_TOKENS) * INPUT_USD_PER_MILLION / 1_000_000.0

CHOICE_TO_FORM_NO: Dict[str, int] = {
    "form_01_cover": 1,
    "form_02_summary": 2,
    "form_03_business": 3,
    "form_04_loans": 4,
    "form_05_grants": 5,
    "form_06_other_income": 6,
    "form_07_12_income_detail": 7,
    "form_13_expense_summary": 13,
    "form_14_16_expense_detail": 15,
    "form_17_20_assets_oath": 17,
    "correction_or_struck": 0,
    "non_form_or_blank": 0,
}

PAGE_FORM_QUESTIONS: Dict[str, Dict[str, Any]] = {
    "form_class": {
        "type": "choice",
        "instructions": (
            "この画像は日本の政治資金収支報告書の1ページです。"
            "様式表題・見出し・表構造から、どの様式に該当するか最も適切なもの1つを選んでください。"
            "（東京都の「都団体用」や鳥取県の「県団体用」左右2欄総括表は form_02_summary を選択）"
        ),
        "criteria": {
            "form_01_cover": "その1（表紙）：「収支報告書」「政治団体の名称」「主たる事務所の所在地」等",
            "form_02_summary": "その2（収支の状況・総括表）：収入総額・前年繰越・本年収入・支出総額・翌年繰越・党費・寄附内訳（都団体用/県団体用の左右2欄含む）",
            "form_03_business": "その3（機関紙誌の発行その他の事業による収入）",
            "form_04_loans": "その4（借入金）",
            "form_05_grants": "その5（本部又は支部から供与された交付金に係る収入）",
            "form_06_other_income": "その6（その他の収入・1件10万円未満のもの・預金利子等）",
            "form_07_12_income_detail": "その7〜12（寄附明細・あっせん・匿名寄附・特定パーティー・政治資金パーティー対価明細等）",
            "form_13_expense_summary": "その13（支出項目別金額の内訳・(1)支出の総括表・経常経費/政治活動費の小計・合計、千葉県その13-1含む）",
            "form_14_16_expense_detail": "その14〜16（経常経費明細・政治活動費明細・本部又は支部への交付金明細）",
            "form_17_20_assets_oath": "その17〜20（資産等の状況・宣誓書・監査意見書等）",
            "correction_or_struck": "訂正願・収支報告書の訂正通知、または全面に斜線・取消線が引かれた旧ページ",
            "non_form_or_blank": "白紙・領収書写し・振込明細・目次・その他様式外の添付資料",
        },
    },
    "is_struck_through": {
        "type": "noul",
        "instructions": (
            "ページ全体（または表全体）に大きな斜線・バツ印・二重取消線などが引かれ、"
            "旧版として無効化・差し替え扱いになっているページですか？"
        ),
    },
}

CSV_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("job_id", "ページジョブID"),
    ("report_uid", "論理報告書ID"),
    ("file_id", "ファイルID"),
    ("page_no", "ページ番号"),
    ("total_pages", "総ページ数"),
    ("form_class", "判定様式クラス"),
    ("mapped_form_no", "対応様式番号"),
    ("confidence", "判定確信度"),
    ("is_struck_prob", "全面取消確率"),
    ("eligible_apply", "DB反映適格"),
    ("input_tokens", "入力トークン数"),
    ("est_cost_usd", "実費USD"),
    ("latency_sec", "処理秒"),
    ("local_pdf_path", "ローカルPDFパス"),
    ("error", "エラー"),
)


class BillingOrAuthStop(RuntimeError):
    """Raised on HTTP 401/402/403 to stop immediately without burning retries."""


def _parse_env_file(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[len("export ") :].strip()
        v = v.strip().strip('"').strip("'")
        if k:
            out[k] = v
    return out


def resolve_gemini_api_key(env_file: str = "") -> Tuple[str, str]:
    candidates: List[Tuple[str, Path]] = []
    if env_file:
        candidates.append((env_file, Path(env_file)))
    candidates.append((".env.local", _REPO_ROOT / ".env.local"))
    candidates.append((".env", _REPO_ROOT / ".env"))
    for label, p in candidates:
        vals = _parse_env_file(p)
        key = vals.get("GEMINI_API_KEY") or vals.get("GOOGLE_API_KEY") or ""
        if key:
            return key, label
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val, f"env:{name}"
    return "", "missing"


_PDFIUM_LOCK = threading.Lock()


def render_page_jpeg_b64(pdf_path: str, page_no: int, *, dpi: int = 120, quality: int = 80) -> str:
    with _PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf_path)
        try:
            idx = int(page_no) - 1
            if idx < 0 or idx >= len(doc):
                raise ValueError(f"page_no {page_no} out of range (1..{len(doc)})")
            pil = doc[idx].render(scale=dpi / 72.0).to_pil().convert("RGB")
            buf = io.BytesIO()
            pil.save(buf, format="JPEG", quality=quality)
            return base64.b64encode(buf.getvalue()).decode("ascii")
        finally:
            doc.close()


def build_decision_payload(target: Dict[str, Any], image_b64: str, *, model: str = DEFAULT_MODEL) -> Dict[str, Any]:
    ctx = (
        f"ファイル名: {Path(str(target.get('local_pdf_path') or '')).name}\n"
        f"ページ位置: p.{target.get('page_no')} / 全{target.get('total_pages')}頁"
    )
    return {
        "model": model,
        "input": [
            {"type": "text", "text": ctx},
            {"type": "image", "mime_type": "image/jpeg", "data": image_b64, "resolution": "medium"},
        ],
        "questions": PAGE_FORM_QUESTIONS,
    }


def parse_decision_result(
    target: Dict[str, Any],
    resp: Dict[str, Any],
    *,
    min_confidence: float = 0.75,
    max_struck_prob: float = 0.50,
) -> Dict[str, Any]:
    err = str(resp.get("error") or "")
    ans = resp.get("answers") or {}
    usage = resp.get("usage") or {}
    in_tok = int(usage.get("total_input_tokens") or 0)
    cost = round(in_tok * INPUT_USD_PER_MILLION / 1_000_000.0, 6)

    fc_obj = ans.get("form_class") or {}
    form_class = str(fc_obj.get("choice") or "")
    conf_raw = fc_obj.get("confidence")
    confidence = round(float(conf_raw), 4) if conf_raw is not None else 0.0

    struck_raw = (ans.get("is_struck_through") or {}).get("noul")
    struck_prob = round(float(struck_raw), 4) if struck_raw is not None else 0.0

    mapped_fno = CHOICE_TO_FORM_NO.get(form_class, 0)
    eligible = bool(
        not err
        and mapped_fno > 0
        and confidence >= float(min_confidence)
        and struck_prob < float(max_struck_prob)
    )
    return {
        "job_id": int(target["job_id"]),
        "report_uid": int(target["report_uid"]),
        "file_id": int(target["file_id"]),
        "page_no": int(target["page_no"]),
        "total_pages": int(target["total_pages"]),
        "form_class": form_class,
        "mapped_form_no": mapped_fno,
        "confidence": confidence,
        "is_struck_prob": struck_prob,
        "eligible_apply": eligible,
        "input_tokens": in_tok,
        "est_cost_usd": cost,
        "latency_sec": float(resp.get("_latency_sec") or resp.get("latency_sec") or 0.0),
        "local_pdf_path": str(target.get("local_pdf_path") or ""),
        "error": err,
        "classified_at": utc_now_iso(),
    }


def call_decision_api(
    api_key: str,
    payload: Dict[str, Any],
    *,
    client: Optional[Any] = None,
    timeout_sec: float = 90.0,
    max_retries: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    import httpx

    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    last_err = ""
    try:
        for attempt in range(max_retries + 1):
            t0 = time.time()
            try:
                resp = sess.post(DECISIONS_ENDPOINT, headers=headers, json=payload, timeout=timeout_sec)
            except Exception as exc:
                last_err = f"network:{exc}"
                if attempt < max_retries:
                    sleep_fn(2.0 ** attempt)
                    continue
                return {"error": last_err, "latency_sec": round(time.time() - t0, 2)}
            dt = round(time.time() - t0, 2)
            if resp.status_code == 200:
                data = resp.json()
                data["_latency_sec"] = dt
                return data
            if resp.status_code in (401, 402, 403):
                raise BillingOrAuthStop(f"HTTP {resp.status_code}: {resp.text[:400]}")
            last_err = f"HTTP {resp.status_code}: {resp.text[:400]}"
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                sleep_fn(2.0 ** (attempt + 1))
                continue
            return {"error": last_err, "latency_sec": dt}
        return {"error": last_err, "latency_sec": 0.0}
    finally:
        if owns_client:
            sess.close()


def select_unclassified_page_targets(
    base_conn: sqlite3.Connection,
    *,
    public_conn: Optional[sqlite3.Connection] = None,
    p3_adjusting_only: bool = True,
    all_unclassified: bool = False,
    uids: Optional[Sequence[int]] = None,
    limit: int = 0,
    check_file_exists: bool = True,
) -> List[Dict[str, Any]]:
    """Select `base.db` `page_jobs` where `form_no IS NULL OR form_no = 0`."""
    allowed_uids: Optional[set[int]] = None
    if uids:
        allowed_uids = {int(u) for u in uids}
    elif not all_unclassified and p3_adjusting_only and public_conn is not None:
        allowed_uids = {
            int(r[0])
            for r in public_conn.execute(
                """
                SELECT r.report_uid
                FROM reports r
                JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
                WHERE o.is_diet_member_related_org = 1
                  AND (
                      COALESCE(r.income_current_year, 0) != (
                          COALESCE(r.dues_amount,0)+COALESCE(r.donation_individual,0)+COALESCE(r.donation_corp,0)
                          +COALESCE(r.donation_political_org,0)+COALESCE(r.donation_anonymous,0)
                          +COALESCE(r.business_income_total,0)+COALESCE(r.loan_income_total,0)
                          +COALESCE(r.grant_income_total,0)+COALESCE(r.other_income_total,0)
                      )
                      OR COALESCE(r.total_expense, 0) != (
                          COALESCE(r.ordinary_expense_total,0)+COALESCE(r.political_expense_total,0)
                      )
                  )
                """
            ).fetchall()
        }

    rows = base_conn.execute(
        """
        SELECT pj.job_id, pf.report_uid, pj.file_id, pj.page_no, pf.total_pages, pf.file_path
        FROM page_jobs pj
        JOIN pdf_files pf ON pf.file_id = pj.file_id
        WHERE (pj.form_no IS NULL OR pj.form_no = 0)
        ORDER BY pf.report_uid ASC, pj.page_no ASC
        """
    ).fetchall()

    out: List[Dict[str, Any]] = []
    for job_id, ruid, fid, pno, tpages, fp in rows:
        ruid_i = int(ruid)
        if allowed_uids is not None and ruid_i not in allowed_uids:
            continue
        fp_s = str(fp or "")
        if check_file_exists and (not fp_s or not Path(fp_s).is_file()):
            continue
        out.append({
            "job_id": int(job_id),
            "report_uid": ruid_i,
            "file_id": int(fid),
            "page_no": int(pno),
            "total_pages": int(tpages or 0),
            "local_pdf_path": fp_s,
        })
        if limit > 0 and len(out) >= limit:
            break
    return out


def apply_classifications_to_base_db(
    base_conn: sqlite3.Connection,
    results: Sequence[Dict[str, Any]],
    *,
    min_confidence: float = 0.75,
    max_struck_prob: float = 0.50,
    commit_batch_size: int = 50,
) -> Dict[str, int]:
    """Persist eligible `gemini-decision-2` classifications without overwriting positive `form_no`."""
    to_update: List[Tuple[int, str, int]] = []
    skipped_low_conf = 0
    skipped_struck = 0
    skipped_zero_or_err = 0
    now = utc_now_iso()

    for r in results:
        if r.get("error") or int(r.get("mapped_form_no") or 0) <= 0:
            skipped_zero_or_err += 1
            continue
        if float(r.get("is_struck_prob") or 0.0) >= float(max_struck_prob):
            skipped_struck += 1
            continue
        if float(r.get("confidence") or 0.0) < float(min_confidence):
            skipped_low_conf += 1
            continue
        to_update.append((int(r["mapped_form_no"]), now, int(r["job_id"])))

    updated = 0
    bs = max(1, int(commit_batch_size))
    for i in range(0, len(to_update), bs):
        chunk = to_update[i : i + bs]
        cur = base_conn.executemany(
            "UPDATE page_jobs SET form_no = ?, updated_at = ? "
            "WHERE job_id = ? AND (form_no IS NULL OR form_no = 0)",
            chunk,
        )
        updated += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        base_conn.commit()

    return {
        "updated_rows": updated,
        "skipped_low_conf": skipped_low_conf,
        "skipped_struck": skipped_struck,
        "skipped_zero_or_err": skipped_zero_or_err,
    }


def _write_two_row_csv(path: Path, records: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in CSV_COLUMNS])
        w.writerow([c[1] for c in CSV_COLUMNS])
        for r in records:
            w.writerow([
                r.get("job_id", ""),
                r.get("report_uid", ""),
                r.get("file_id", ""),
                r.get("page_no", ""),
                r.get("total_pages", ""),
                r.get("form_class", ""),
                r.get("mapped_form_no", ""),
                r.get("confidence", ""),
                r.get("is_struck_prob", ""),
                1 if r.get("eligible_apply") else 0,
                r.get("input_tokens", 0),
                f"{float(r.get('est_cost_usd') or 0.0):.6f}",
                r.get("latency_sec", 0.0),
                r.get("local_pdf_path", ""),
                r.get("error", ""),
            ])
    os.replace(tmp, path)


def _load_resume_jsonl(path: Path) -> Dict[int, Dict[str, Any]]:
    done: Dict[int, Dict[str, Any]] = {}
    if not path.is_file():
        return done
    for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict) and "job_id" in obj and not obj.get("error"):
                done[int(obj["job_id"])] = obj
        except json.JSONDecodeError:
            continue
    return done


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Classify unclassified page_jobs via gemini-decision-2.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--env-file", default="")
    parser.add_argument("--p3-adjusting-only", action="store_true", default=True)
    parser.add_argument("--all-unclassified", action="store_true")
    parser.add_argument("--uids", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dpi", type=int, default=120)
    parser.add_argument("--min-confidence", type=float, default=0.75)
    parser.add_argument("--max-struck-prob", type=float, default=0.50)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--max-cost-usd", type=float, default=0.50)
    parser.add_argument("--resume-jsonl", default="")
    parser.add_argument("--estimate-only", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--apply-base-db", action="store_true")
    args = parser.parse_args(argv)

    explicit_uids = [int(x.strip()) for x in str(args.uids).split(",") if x.strip().isdigit()] if args.uids else None
    bconn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    pconn = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0)
    try:
        targets = select_unclassified_page_targets(
            bconn,
            public_conn=pconn,
            p3_adjusting_only=(not args.all_unclassified and not explicit_uids),
            all_unclassified=bool(args.all_unclassified),
            uids=explicit_uids,
            limit=int(args.limit),
        )
    finally:
        bconn.close()
        pconn.close()

    distinct_reports = len({int(t["report_uid"]) for t in targets})
    est_in_tokens = len(targets) * (EST_TOKENS_PER_PAGE + EST_PROMPT_TEXT_TOKENS)
    est_cost_usd = round(est_in_tokens * INPUT_USD_PER_MILLION / 1_000_000.0, 5)
    scope = "uids" if explicit_uids else ("all_unclassified" if args.all_unclassified else "p3_adjusting_only")

    if not args.execute or args.estimate_only:
        print(json.dumps({
            "mode": "estimate_only",
            "model": DEFAULT_MODEL,
            "scope": scope,
            "target_pages": len(targets),
            "distinct_reports": distinct_reports,
            "est_input_tokens": est_in_tokens,
            "est_cost_usd": est_cost_usd,
            "max_cost_usd": float(args.max_cost_usd),
        }, ensure_ascii=False, indent=2), flush=True)
        return 0

    api_key, key_src = resolve_gemini_api_key(args.env_file)
    if not api_key:
        raise RuntimeError("[FAIL-FAST] GEMINI_API_KEY not found in .env.local / .env / env.")

    import httpx

    run_dir = get_private_data_dir() / "gemini_page_classify"
    run_dir.mkdir(parents=True, exist_ok=True)
    tag = datetime.now(JST).strftime("%Y%m%d_%H%M%S")
    jsonl_p = Path(args.resume_jsonl) if args.resume_jsonl else (run_dir / f"pages_{scope}_{tag}.jsonl")
    cached = _load_resume_jsonl(jsonl_p)
    results: Dict[int, Dict[str, Any]] = {int(t["job_id"]): cached[int(t["job_id"])] for t in targets if int(t["job_id"]) in cached}
    pending = [t for t in targets if int(t["job_id"]) not in results]

    spent_usd = sum(float(r.get("est_cost_usd") or 0.0) for r in results.values())
    reserved_usd = 0.0
    reserve_per_page = max(0.0002, EST_COST_PER_PAGE_USD * 2.0)
    budget_stopped = False
    lock = threading.Lock()
    stop_event = threading.Event()

    def _worker(t: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        nonlocal reserved_usd, budget_stopped
        if stop_event.is_set():
            return None
        with lock:
            if spent_usd + reserved_usd + reserve_per_page > float(args.max_cost_usd) and (spent_usd > 0.0 or reserved_usd > 0.0):
                budget_stopped = True
                stop_event.set()
                return None
            reserved_usd += reserve_per_page
        try:
            b64 = render_page_jpeg_b64(t["local_pdf_path"], int(t["page_no"]), dpi=int(args.dpi))
            payload = build_decision_payload(t, b64)
            with httpx.Client(timeout=90.0) as client:
                resp = call_decision_api(api_key, payload, client=client)
            return parse_decision_result(
                t,
                resp,
                min_confidence=float(args.min_confidence),
                max_struck_prob=float(args.max_struck_prob),
            )
        finally:
            with lock:
                reserved_usd = max(0.0, reserved_usd - reserve_per_page)

    if pending and spent_usd < float(args.max_cost_usd):
        with jsonl_p.open("a", encoding="utf-8") as jf:
            with ThreadPoolExecutor(max_workers=max(1, int(args.concurrency))) as ex:
                futs = {ex.submit(_worker, t): t for t in pending}
                for fut in as_completed(futs):
                    rec = fut.result()
                    if rec is None:
                        continue
                    with lock:
                        results[int(rec["job_id"])] = rec
                        spent_usd += float(rec.get("est_cost_usd") or 0.0)
                        jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        jf.flush()
                        if spent_usd >= float(args.max_cost_usd):
                            budget_stopped = True
                            stop_event.set()

    ordered = [results[int(t["job_id"])] for t in targets if int(t["job_id"]) in results]
    csv_p = jsonl_p.with_suffix(".csv")
    _write_two_row_csv(csv_p, ordered)

    apply_stats: Optional[Dict[str, int]] = None
    if args.apply_base_db and ordered:
        wconn = sqlite3.connect(args.base_db, timeout=30.0)
        wconn.execute("PRAGMA journal_mode = WAL")
        wconn.execute("PRAGMA busy_timeout = 30000")
        try:
            apply_stats = apply_classifications_to_base_db(
                wconn,
                ordered,
                min_confidence=float(args.min_confidence),
                max_struck_prob=float(args.max_struck_prob),
            )
        finally:
            wconn.close()

    print(json.dumps({
        "mode": "executed",
        "api_key_source": key_src,
        "scope": scope,
        "target_pages": len(targets),
        "processed_pages": len(ordered),
        "eligible_count": sum(1 for r in ordered if r.get("eligible_apply")),
        "spent_usd": round(spent_usd, 6),
        "budget_stopped": budget_stopped,
        "apply_base_db": apply_stats,
        "jsonl_path": str(jsonl_p),
        "csv_path": str(csv_p),
    }, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
