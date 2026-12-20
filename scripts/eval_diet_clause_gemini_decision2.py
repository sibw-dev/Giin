# -*- coding: utf-8 -*-
"""Read-only evaluator using Gemini Decisions API (gemini-decision-2) on page-1 covers.

Classifies 国会議員関係政治団体の区分 (law_clause checkboxes, candidate name,
public office level, and 資金管理団体 designation) directly from page-1 cover
images in a single prefill pass with zero output tokens.

Never writes to base.db, public.db, or FundMesh. Outputs resumable JSONL and a
2-row-header UTF-8-BOM CSV (AGENTS.md §5).
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import httpx  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from pipeline.paths import get_default_base_db  # noqa: E402

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

DECISIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
DEFAULT_MODEL = "gemini-decision-2"
INPUT_USD_PER_MILLION = 0.10

QUESTIONS: Dict[str, Dict[str, Any]] = {
    "clause_1_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）右側の「国会議員関係政治団体の区分」欄で、"
            "第1号（法第19条の7第1項第1号）のチェックボックスにチェック印"
            "（✓・レ・■・●・×・斜線・丸囲み等）が付いていますか？"
            "空欄の四角枠のみ・汚れ・枠線のかすれは False としてください。"
        ),
    },
    "clause_2_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）右側の「国会議員関係政治団体の区分」欄で、"
            "第2号（法第19条の7第1項第2号）のチェックボックスにチェック印"
            "（✓・レ・■・●・×・斜線・丸囲み等）が付いていますか？"
        ),
    },
    "clause_3_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）右側の「国会議員関係政治団体の区分」欄で、"
            "第3号（法第19条の7第1項第3号）のチェックボックスにチェック印"
            "（✓・レ・■・●・×・斜線・丸囲み等）が付いていますか？"
        ),
    },
    "clause_deemed_checked": {
        "type": "noul",
        "instructions": (
            "表紙（その1）右側の「国会議員関係政治団体の区分」欄で、"
            "みなし1号（第19条の7第2項・第19条の16の3等「みなされる」条項）の"
            "チェックボックスにチェック印が付いていますか？"
        ),
    },
    "candidate_name_filled": {
        "type": "noul",
        "instructions": (
            "国会議員関係政治団体欄の「公職の候補者の氏名」欄に、"
            "実在の個人氏名が記入されていますか？"
            "空欄、横線・斜線（― / 一 / /）のみ、印刷ラベル文字のみの場合は False。"
        ),
    },
    "office_level": {
        "type": "choice",
        "instructions": "「公職の候補者の公職の種類」欄の記載はどれに該当しますか？",
        "criteria": {
            "diet_member": "衆議院議員・参議院議員（現職・候補者・比例等を含む）",
            "local_politician": "都道府県知事・市区町村長・都道府県議会・市区町村議会議員などの地方公職",
            "blank_or_none": "空欄・横線/斜線のみ・記載なし",
            "unreadable": "かすれ・潰れ等で判読不能",
        },
    },
    "cover_fund_mgmt": {
        "type": "choice",
        "instructions": "表紙（その1）の「資金管理団体の指定の有無」欄はどれですか？",
        "criteria": {
            "yes": "「有」にチェックまたは丸囲みがある、または届出者氏名が記入されている",
            "no": "「無」にチェックまたは丸囲みがある",
            "blank_or_unclear": "空欄または判読不能",
        },
    },
    "diet_org_disposition": {
        "type": "choice",
        "instructions": "表紙画像のみから判断した本報告書の国会議員関係政治団体の扱いとして最も適切なものはどれですか？",
        "criteria": {
            "has_clause_check": "国会議員関係政治団体の区分の号数チェックボックスに1つ以上チェックがある",
            "diet_candidate_listed_no_check": "号数チェックボックスは確認できないが、国会議員の候補者氏名・公職（衆/参）が明確に記入されている",
            "not_diet_related_org": "号数チェックボックスはすべて未チェックで、国会議員候補者の記入もない（空欄または地方公職のみ）",
            "unclear_needs_review": "薄色スキャン・切り切れ・汚れ等で目視再確認が必要",
        },
    },
}

CSV_COLUMNS: List[Tuple[str, str]] = [
    ("priority", "優先区分"),
    ("report_uid", "論理報告書ID"),
    ("entity_id", "エンティティID"),
    ("org_name", "政治団体名"),
    ("org_category", "MECE区分"),
    ("is_fund_management_org", "資金管理団体フラグ"),
    ("is_diet_member_related_org", "国会議員関係フラグ"),
    ("diet_candidate_name_db", "DB候補者名"),
    ("diet_public_office_db", "DB公職種類"),
    ("linked_politicians", "紐付国会議員"),
    ("opencv_box_status", "OpenCV枠検出状態"),
    ("clause_1_prob", "1号チェック確率"),
    ("clause_2_prob", "2号チェック確率"),
    ("clause_3_prob", "3号チェック確率"),
    ("clause_deemed_prob", "みなし1号チェック確率"),
    ("candidate_name_filled_prob", "候補者名記入確率"),
    ("detected_clauses", "検出号数"),
    ("office_level", "公職レベル判定"),
    ("office_level_conf", "公職レベル確信度"),
    ("cover_fund_mgmt", "表紙資金管理判定"),
    ("cover_fund_mgmt_conf", "表紙資金管理確信度"),
    ("diet_org_disposition", "総合判定"),
    ("diet_org_disposition_conf", "総合判定確信度"),
    ("input_tokens", "入力トークン数"),
    ("est_cost_usd", "推定費用USD"),
    ("latency_sec", "処理秒"),
    ("local_pdf_path", "ローカルPDFパス"),
    ("error", "エラー"),
]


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
            k = k[len("export "):].strip()
        v = v.strip().strip('"').strip("'")
        if k:
            out[k] = v
    return out


def resolve_gemini_api_key(env_file: str = "") -> Tuple[str, str]:
    """Load GEMINI_API_KEY preferring explicit env file / .env.local / .env over OS env."""
    candidates: List[Tuple[str, Path]] = []
    if env_file:
        candidates.append((env_file, Path(env_file)))
    candidates.append((".env.local", BASE_DIR / ".env.local"))
    candidates.append((".env", BASE_DIR / ".env"))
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


def render_cover_images(
    pdf_path: str,
    full_dpi: int = 150,
    crop_dpi: int = 220,
    save_crop_path: Optional[Path] = None,
) -> Tuple[str, str]:
    """Render page 1 full JPEG and zoomed right-hand JPEG as base64 strings."""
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
    crop_box = (int(hw * 0.50), int(hh * 0.20), hw, int(hh * 0.92))
    crop_pil = hi_pil.crop(crop_box)

    if save_crop_path is not None:
        save_crop_path.parent.mkdir(parents=True, exist_ok=True)
        crop_pil.save(save_crop_path, format="PNG")

    buf_full = io.BytesIO()
    full_pil.save(buf_full, format="JPEG", quality=85)
    buf_crop = io.BytesIO()
    crop_pil.save(buf_crop, format="JPEG", quality=90)
    return (
        base64.b64encode(buf_full.getvalue()).decode("ascii"),
        base64.b64encode(buf_crop.getvalue()).decode("ascii"),
    )


def load_targets_from_csv(path: Path, priority_filter: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return rows
        # Skip 2nd Japanese logical header row if present
        second = next(reader, None)
        if second and second[0] not in ("A", "B", "P1", "P2") and not (len(second) > 1 and second[1].isdigit()):
            pass
        elif second:
            rows.append(dict(zip(header, second)))
        for r in reader:
            if not r:
                continue
            rows.append(dict(zip(header, r)))
    pf = priority_filter.upper()
    if pf in ("A", "B"):
        rows = [r for r in rows if str(r.get("priority") or "").upper() == pf]
    return rows


def load_targets_from_uids(base_db: str, uids: Sequence[int]) -> List[Dict[str, Any]]:
    con = sqlite3.connect(f"file:{base_db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        ph = ",".join("?" * len(uids))
        raw = con.execute(
            f"""
            SELECT r.report_uid, o.entity_id, o.org_name, o.org_category,
                   COALESCE(o.is_fund_management_org, 0) AS is_fund_management_org,
                   COALESCE(o.is_diet_member_related_org, 0) AS is_diet_member_related_org,
                   COALESCE(f1.diet_candidate_name, '') AS diet_candidate_name,
                   COALESCE(f1.diet_public_office, '') AS diet_public_office,
                   COALESCE((
                       SELECT GROUP_CONCAT(p.name, ',')
                         FROM core_org_politician_links l
                         JOIN core_politicians p ON p.entity_id = l.politician_entity_id
                        WHERE l.org_entity_id = o.entity_id
                   ), '') AS linked_politicians,
                   COALESCE(r.local_pdf_path, '') AS local_pdf_path
              FROM core_reports r
              JOIN core_organizations o ON o.entity_id = r.org_entity_id
              LEFT JOIN form_01_cover f1 ON f1.report_uid = r.report_uid
             WHERE r.report_uid IN ({ph})
             ORDER BY r.report_uid ASC
            """,
            [int(u) for u in uids],
        ).fetchall()
    finally:
        con.close()
    out: List[Dict[str, Any]] = []
    for r in raw:
        d = dict(r)
        d["priority"] = "U"
        d["opencv_box_status"] = ""
        out.append(d)
    return out


class BillingOrAuthStop(RuntimeError):
    """Raised on HTTP 401/402/403 so batch stops immediately without burning retries."""


def call_decision_api(
    client: httpx.Client,
    api_key: str,
    model: str,
    target: Dict[str, Any],
    full_b64: str,
    crop_b64: str,
    max_retries: int = 3,
) -> Dict[str, Any]:
    context_text = (
        "日本の政治資金収支報告書の表紙（その1）です。"
        "1枚目は表紙全体、2枚目は右半分（国会議員関係政治団体の区分・候補者氏名・資金管理団体欄）の拡大画像です。"
        "参考メタデータ（誤読の可能性あり、必ず画像上の実際のチェック印・記載内容で判定すること）:\n"
        f"- 団体名: {target.get('org_name', '')}\n"
        f"- MECE区分: {target.get('org_category', '')}\n"
        f"- DB資金管理団体フラグ: {target.get('is_fund_management_org', '')}\n"
        f"- 紐付国会議員候補: {target.get('linked_politicians', '') or 'なし'}"
    )
    payload = {
        "model": model,
        "input": [
            {"type": "text", "text": context_text},
            {"type": "image", "mime_type": "image/jpeg", "data": full_b64, "resolution": "medium"},
            {"type": "image", "mime_type": "image/jpeg", "data": crop_b64, "resolution": "high"},
        ],
        "questions": QUESTIONS,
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


def format_result_row(target: Dict[str, Any], resp: Dict[str, Any], thr: float = 0.5) -> Dict[str, Any]:
    ans = resp.get("answers") or {}
    usage = resp.get("usage") or {}
    in_tok = int(usage.get("total_input_tokens") or 0)
    cost = round(in_tok * INPUT_USD_PER_MILLION / 1_000_000.0, 6)

    def _noul(key: str) -> Optional[float]:
        v = (ans.get(key) or {}).get("noul")
        return round(float(v), 4) if v is not None else None

    def _choice(key: str) -> Tuple[str, Optional[float]]:
        obj = ans.get(key) or {}
        ch = str(obj.get("choice") or "")
        cf = obj.get("confidence")
        return ch, (round(float(cf), 4) if cf is not None else None)

    c1 = _noul("clause_1_checked")
    c2 = _noul("clause_2_checked")
    c3 = _noul("clause_3_checked")
    cd = _noul("clause_deemed_checked")
    cand_p = _noul("candidate_name_filled")

    parts: List[str] = []
    if c1 is not None and c1 >= thr:
        parts.append("1号")
    if c2 is not None and c2 >= thr:
        parts.append("2号")
    if c3 is not None and c3 >= thr:
        parts.append("3号")
    if cd is not None and cd >= thr:
        parts.append("みなし1号")

    off, off_cf = _choice("office_level")
    fm, fm_cf = _choice("cover_fund_mgmt")
    disp, disp_cf = _choice("diet_org_disposition")

    return {
        "priority": target.get("priority", ""),
        "report_uid": int(target["report_uid"]),
        "entity_id": target.get("entity_id", ""),
        "org_name": target.get("org_name", ""),
        "org_category": target.get("org_category", ""),
        "is_fund_management_org": target.get("is_fund_management_org", ""),
        "is_diet_member_related_org": target.get("is_diet_member_related_org", ""),
        "diet_candidate_name_db": target.get("diet_candidate_name", ""),
        "diet_public_office_db": target.get("diet_public_office", ""),
        "linked_politicians": target.get("linked_politicians", ""),
        "opencv_box_status": target.get("opencv_box_status", ""),
        "clause_1_prob": c1,
        "clause_2_prob": c2,
        "clause_3_prob": c3,
        "clause_deemed_prob": cd,
        "candidate_name_filled_prob": cand_p,
        "detected_clauses": "・".join(parts),
        "office_level": off,
        "office_level_conf": off_cf,
        "cover_fund_mgmt": fm,
        "cover_fund_mgmt_conf": fm_cf,
        "diet_org_disposition": disp,
        "diet_org_disposition_conf": disp_cf,
        "input_tokens": in_tok,
        "est_cost_usd": cost,
        "latency_sec": resp.get("_latency_sec", resp.get("latency_sec", 0.0)),
        "local_pdf_path": target.get("local_pdf_path", ""),
        "error": resp.get("error", ""),
    }


def write_two_row_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in CSV_COLUMNS])
        w.writerow([c[1] for c in CSV_COLUMNS])
        for r in rows:
            w.writerow(["" if r.get(c[0]) is None else r.get(c[0]) for c in CSV_COLUMNS])
    os.replace(tmp, path)


def run(args: argparse.Namespace) -> int:
    api_key, key_src = resolve_gemini_api_key(args.env_file)
    if not api_key:
        print("[ERROR] GEMINI_API_KEY not found in env file, .env.local, .env, or OS env.", file=sys.stderr)
        return 2
    print(f"[INIT] model={args.model} key_source={key_src} concurrency={args.concurrency}", flush=True)

    if args.uids:
        uids = [int(x.strip()) for x in args.uids.split(",") if x.strip()]
        targets = load_targets_from_uids(args.base_db, uids)
    else:
        csv_path = Path(args.targets_csv)
        if not csv_path.is_file():
            print(f"[ERROR] Targets CSV not found: {csv_path}", file=sys.stderr)
            return 2
        targets = load_targets_from_csv(csv_path, args.priority)

    if args.limit > 0:
        targets = targets[: args.limit]

    out_jsonl = Path(args.out_jsonl)
    out_csv = Path(args.out_csv)
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)

    done_by_uid: Dict[int, Dict[str, Any]] = {}
    if out_jsonl.is_file() and not args.overwrite:
        for line in out_jsonl.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if not obj.get("error"):
                    done_by_uid[int(obj["report_uid"])] = obj
            except Exception:
                continue

    pending = [t for t in targets if int(t["report_uid"]) not in done_by_uid]
    print(f"[QUEUE] total={len(targets)} cached={len(done_by_uid)} pending={len(pending)}", flush=True)

    crops_dir = Path(args.save_crops_dir) if args.save_crops_dir else None
    lock = threading.Lock()
    rate_lock = threading.Lock()
    last_call_ts = [0.0]
    stop_event = threading.Event()
    fatal_error: List[str] = []
    t0 = time.time()

    def _worker(t: Dict[str, Any], client: httpx.Client) -> Dict[str, Any]:
        if stop_event.is_set():
            return {}
        uid = int(t["report_uid"])
        fp = str(t.get("local_pdf_path") or "")
        if not fp or not os.path.exists(fp):
            return format_result_row(t, {"error": f"missing_pdf:{fp}"})
        crop_path = (crops_dir / f"uid_{uid}.png") if crops_dir else None
        full_b64, crop_b64 = render_cover_images(fp, full_dpi=args.full_dpi, crop_dpi=args.crop_dpi, save_crop_path=crop_path)
        if args.min_interval_sec > 0:
            with rate_lock:
                wait = args.min_interval_sec - (time.time() - last_call_ts[0])
                if wait > 0:
                    time.sleep(wait)
                last_call_ts[0] = time.time()
        resp = call_decision_api(client, api_key, args.model, t, full_b64, crop_b64, max_retries=5)
        return format_result_row(t, resp, thr=args.clause_threshold)

    if pending:
        with out_jsonl.open("a", encoding="utf-8") as jf, httpx.Client() as client:
            with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as ex:
                futs = {ex.submit(_worker, t, client): t for t in pending}
                completed = 0
                for fut in as_completed(futs):
                    try:
                        row = fut.result()
                    except BillingOrAuthStop as exc:
                        stop_event.set()
                        fatal_error.append(str(exc))
                        break
                    except Exception as exc:
                        t = futs[fut]
                        row = format_result_row(t, {"error": f"exc:{exc}"})
                    if not row:
                        continue
                    with lock:
                        jf.write(json.dumps(row, ensure_ascii=False) + "\n")
                        jf.flush()
                        done_by_uid[int(row["report_uid"])] = row
                        completed += 1
                        if completed % 10 == 0 or completed == len(pending):
                            tot_tok = sum(int(r.get("input_tokens") or 0) for r in done_by_uid.values())
                            print(
                                f"[DECISION2] {completed}/{len(pending)} elapsed={time.time()-t0:.1f}s "
                                f"total_tokens={tot_tok:,} est_usd=${tot_tok * INPUT_USD_PER_MILLION / 1e6:.4f}",
                                flush=True,
                            )

    if fatal_error:
        print(f"[STOPPED] Auth/Billing error: {fatal_error[0]}", file=sys.stderr)
        return 3

    ordered = [done_by_uid[int(t["report_uid"])] for t in targets if int(t["report_uid"]) in done_by_uid]
    write_two_row_csv(out_csv, ordered)

    disp_c = Counter(str(r.get("diet_org_disposition") or "(error)") for r in ordered)
    off_c = Counter(str(r.get("office_level") or "(error)") for r in ordered)
    cl_c = Counter(str(r.get("detected_clauses") or "(none)") for r in ordered)
    tot_tok = sum(int(r.get("input_tokens") or 0) for r in ordered)
    summary = {
        "rows_written": len(ordered),
        "total_input_tokens": tot_tok,
        "est_cost_usd": round(tot_tok * INPUT_USD_PER_MILLION / 1_000_000.0, 5),
        "errors": sum(1 for r in ordered if r.get("error")),
        "disposition": dict(disp_c.most_common()),
        "office_level": dict(off_c.most_common()),
        "detected_clauses": dict(cl_c.most_common()),
        "out_csv": str(out_csv),
        "out_jsonl": str(out_jsonl),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate page-1 diet clause flags via Gemini Decision 2 (read-only).")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--targets-csv", default=str(BASE_DIR / "data" / "private" / "diet_clause_gemini_targets.csv"))
    parser.add_argument("--priority", default="ALL", choices=["A", "B", "ALL", "a", "b", "all"])
    parser.add_argument("--uids", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--env-file", default="")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--min-interval-sec", type=float, default=0.0)
    parser.add_argument("--full-dpi", type=int, default=150)
    parser.add_argument("--crop-dpi", type=int, default=220)
    parser.add_argument("--clause-threshold", type=float, default=0.5)
    parser.add_argument("--out-jsonl", default=str(BASE_DIR / "data" / "private" / "gemini_decision2_results.jsonl"))
    parser.add_argument("--out-csv", default=str(BASE_DIR / "data" / "private" / "gemini_decision2_results.csv"))
    parser.add_argument("--save-crops-dir", default="")
    parser.add_argument("--overwrite", action="store_true")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
