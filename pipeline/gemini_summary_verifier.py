# -*- coding: utf-8 -*-
"""Gemini API (v1beta) structured summary verifier replacing/automating Muse checks.

Design invariants (v2, 2026-12-22):
- Current models only: Tier 1 `gemini-3.5-flash-lite` -> Tier 2 `gemini-helium`.
  Never references shut-down `gemini-2.5-*` models.
- Explicit `thinkingConfig.thinkingLevel` and `mediaResolution`; omits `temperature`
  by default (Gemini 3/4 family convention).
- Bills `thoughtsTokenCount` together with `candidatesTokenCount` at output rate.
- Zero same-model arithmetic-feedback retry (prevents silent fudging); failed Tier 1
  escalates directly to Tier 2 (`MEDIA_RESOLUTION_HIGH`) without yen-shortfall hints.
- Deterministic 6-accounting-identity gate plus `all_zero_guard` and
  `order_of_magnitude_guard`; any unresolved or guard-rejected row routes to Muse.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import random
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx
import pypdfium2 as pdfium

from .io_utils import safe_replace, utc_now_iso
from scripts.sync_muse_sheet_overrides import (
    NUMERIC_COL_KEYS,
    validate_accounting_identities,
)

JST = timezone(timedelta(hours=9))

GEMINI_GENERATE_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

DEFAULT_TIER1_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIER1_THINKING = "minimal"
DEFAULT_TIER1_RESOLUTION = "MEDIA_RESOLUTION_MEDIUM"

DEFAULT_TIER2_MODEL = "gemini-helium"
DEFAULT_TIER2_THINKING = "medium"
DEFAULT_TIER2_RESOLUTION = "MEDIA_RESOLUTION_HIGH"

# Paid Tier standard pricing (USD / 1M tokens) as of 2026-12-22.
# Output pricing covers both `candidatesTokenCount` and `thoughtsTokenCount`.
MODEL_PRICING_USD_PER_M: Dict[str, Dict[str, float]] = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-helium": {"input": 1.50, "output": 7.50},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75},
    "gemini-4-neon": {"input": 3.00, "output": 15.00},
    "gemini-4-carbon": {"input": 4.00, "output": 20.00},
}

PILOT_CONFIGS: Dict[str, Dict[str, str]] = {
    "A": {
        "model": "gemini-3.5-flash-lite",
        "thinking_level": "minimal",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "A: 3.5-flash-lite / minimal / MEDIUM",
    },
    "B": {
        "model": "gemini-3.5-flash-lite",
        "thinking_level": "low",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "B: 3.5-flash-lite / low / MEDIUM",
    },
    "C": {
        "model": "gemini-helium",
        "thinking_level": "minimal",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "C: gemini-helium / minimal / MEDIUM",
    },
}

ALL_18_KEYS: Tuple[str, ...] = tuple(k for _, k in NUMERIC_COL_KEYS)

SYSTEM_INSTRUCTION = """\
あなたは日本の政治資金収支報告書（総務省・各都道府県選管様式）の監査員です。
添付されたページ画像から、以下の 18 金額項目（単位：円、非負整数）を厳密に読み取り JSON のみ返してください。

必須ルール:
1. 金額欄が空欄・「ー」・「該当なし」の場合は 0 を返してください。ただし汚れ・潰れ等で本当に判読不能な場合のみ null を返してください（無理に推測・帳尻合わせしないこと）。
2. コンマやドット区切りの誤認、罫線（|）を「1」と誤読することに厳重注意してください。
3. 「個人の負担する党費又は会費 (dues_amount)」は必ず「金額」欄を読み取り、右隣の「員数（人数）」欄と絶対に混同しないでください。
4. 様式その3〜その6が複数ページある場合は、ページ途中の小計ではなく最終ページの「合計」欄のみを採用してください。
5. その6「その他の収入 (other_income_total)」は「1件10万円未満のもの」行および預金利子等を含んだ合計欄を採用してください。
6. 東京都の「都団体用」様式（その2・都団体用）では、左列に「2. 寄附 (1)〜(2)の計」「3〜6.」、右列に「II 支出総額」「1. 経常経費 合計」「2. 政治活動費 合計」が配置されている点に注意してください。
7. その13（支出の総括表）の「経常経費合計 (ordinary_expense_total)」と「政治活動費合計 (political_expense_total)」を取り違えないでください。
8. 寄附の内訳「個人 (donation_individual)」「法人その他の団体 (donation_corp)」「政治団体 (donation_political_org)」の行位置を厳密に確認し、入れ替わらないようにしてください。

会計恒等式（確認用定義・原本と矛盾する場合は原本の数字をそのまま返してください）:
- carried_over_prev + income_current_year == income_total
- income_current_year == dues_amount + donation_total + business_income_total + loan_income_total + grant_income_total + other_income_total
- expenditure_total == ordinary_expense_total + political_expense_total
- income_total - expenditure_total == carried_over_next
- donation_individual + donation_corp + donation_political_org == donation_subtotal
- donation_subtotal + donation_anonymous == donation_total
"""

FIELD_DESCRIPTIONS: Dict[str, str] = {
    "carried_over_prev": "その2 前年からの繰越額",
    "income_current_year": "その2 本年の収入額",
    "income_total": "その2 収入総額 (A)",
    "expenditure_total": "その2 支出総額 (B)（都団体用は右列 II 支出総額）",
    "carried_over_next": "その2 翌年への繰越額 (A-B)",
    "dues_amount": "その2 (1) 個人の負担する党費又は会費「金額」欄（員数と混同禁止）",
    "donation_individual": "その2 (2) ア(ア) 個人からの寄附",
    "donation_corp": "その2 (2) ア(イ) 法人その他の団体からの寄附",
    "donation_political_org": "その2 (2) ア(ウ) 政治団体からの寄附",
    "donation_subtotal": "その2 (2) 寄附 小計 (ア)",
    "donation_anonymous": "その2 (2) イ 政党匿名寄附",
    "donation_total": "その2 (2) 寄附 合計 (ア+イ)",
    "business_income_total": "その2/その3 機関紙誌の発行その他の事業による収入 合計",
    "loan_income_total": "その2/その4 借入金 合計",
    "grant_income_total": "その2/その5 本部又は支部から供与された交付金に係る収入 合計",
    "other_income_total": "その2/その6 その他の収入 合計（1件10万円未満を含む）",
    "ordinary_expense_total": "その13 1. 経常経費 小計/合計",
    "political_expense_total": "その13 2. 政治活動費 小計/合計",
}


def build_response_schema() -> Dict[str, Any]:
    """Strict Gemini JSON schema mirroring Muse 18 numeric columns + metadata."""
    props: Dict[str, Any] = {
        "org_name_detected": {"type": "STRING", "description": "画像から読み取れた政治団体名"},
        "form_layout": {
            "type": "STRING",
            "enum": ["national", "tokyo_org", "other"],
            "description": "様式種別",
        },
        "confidence_notes": {
            "type": "STRING",
            "description": "判読困難箇所・複数頁合計選択・修正注意点の簡潔なメモ",
        },
    }
    for key in ALL_18_KEYS:
        props[key] = {
            "type": "INTEGER",
            "nullable": True,
            "description": FIELD_DESCRIPTIONS[key],
        }
    return {
        "type": "OBJECT",
        "properties": props,
        "required": list(ALL_18_KEYS) + ["form_layout"],
    }


def _distinct_pages(conn: sqlite3.Connection, table_name: str, report_uid: int) -> List[int]:
    try:
        rows = conn.execute(
            f"SELECT DISTINCT page_no FROM {table_name} WHERE report_uid = ? AND page_no IS NOT NULL ORDER BY page_no ASC",
            (int(report_uid),),
        ).fetchall()
        return [int(r[0]) for r in rows if int(r[0]) >= 1]
    except sqlite3.OperationalError:
        return []


def select_summary_pages(
    base_conn: sqlite3.Connection,
    report_uid: int,
    *,
    max_pages: int = 10,
) -> Dict[str, Any]:
    """Select compact summary pages (avg ~3.5 pages) with empirical form_13 fallback.

    Empirical `form_13` position (`base.db`, n=15,082):
    - `min(form_14) - 1`: 95.8%
    - `min(form_15) - 1`: 69.5%
    - after `max(form_07)`: 99.6%
    - median relative position: 0.50 (p25=0.42, p75=0.57)
    """
    pf_row = base_conn.execute(
        "SELECT file_id, file_path, total_pages FROM pdf_files "
        "WHERE report_uid = ? ORDER BY part_no ASC, file_id ASC LIMIT 1",
        (int(report_uid),),
    ).fetchone()
    if pf_row is None:
        return {
            "report_uid": int(report_uid),
            "file_path": "",
            "total_pages": 0,
            "page_nos": [],
            "form13_missing": True,
            "fallback_used": "no_pdf_file",
            "exceeded_max_pages": False,
        }

    file_path = str(pf_row[1] or "")
    total_pages = int(pf_row[2] or 0)

    p2 = _distinct_pages(base_conn, "form_02_summary", report_uid)
    p3 = _distinct_pages(base_conn, "form_03_business_income", report_uid)
    p4 = _distinct_pages(base_conn, "form_04_loans", report_uid)
    p5 = _distinct_pages(base_conn, "form_05_grant_income", report_uid)
    p6 = _distinct_pages(base_conn, "form_06_other_income", report_uid)
    p13 = _distinct_pages(base_conn, "form_13_expense_summary", report_uid)

    chosen: set[int] = set()
    chosen.update(p2)
    # Multi-page forms 3..6 carry the authoritative total on their last page.
    for plist in (p3, p4, p5, p6):
        if plist:
            chosen.add(max(plist))
    chosen.update(p13)

    # Always include page 2 if no form_02 row exists and PDF has at least 2 pages.
    if not p2 and total_pages >= 2:
        chosen.add(2)

    max_p2 = max(p2) if p2 else (2 if total_pages >= 2 else 1)
    form13_missing = len(p13) == 0
    fallback_used = ""

    if form13_missing and total_pages >= 2:
        fb_pages: List[int] = []
        p14 = _distinct_pages(base_conn, "form_14_ordinary_expenses", report_uid)
        p15 = _distinct_pages(base_conn, "form_15_political_expenses", report_uid)
        if p14:
            fallback_used = "before_form14"
            m14 = min(p14)
            fb_pages = [p for p in (m14 - 1, m14 - 2) if max_p2 < p <= total_pages]
            if not fb_pages and 1 <= m14 - 1 <= total_pages:
                fb_pages = [m14 - 1]
        elif p15:
            fallback_used = "before_form15"
            m15 = min(p15)
            fb_pages = [p for p in (m15 - 1, m15 - 2) if max_p2 < p <= total_pages]
            if not fb_pages and 1 <= m15 - 1 <= total_pages:
                fb_pages = [m15 - 1]
        else:
            inc_all: List[int] = []
            for t in (
                "form_03_business_income",
                "form_04_loans",
                "form_05_grant_income",
                "form_06_other_income",
                "form_07_donations",
                "form_08_donation_mediation",
                "form_09_anonymous_donations",
                "form_10_specified_parties",
                "form_11_party_payments",
                "form_12_party_mediation",
            ):
                inc_all.extend(_distinct_pages(base_conn, t, report_uid))
            if inc_all:
                fallback_used = "after_last_income"
                last_inc = max(inc_all)
                fb_pages = [p for p in (last_inc + 1, last_inc + 2, last_inc + 3) if p <= total_pages]
            else:
                fallback_used = "mid_window"
                center = max(max_p2 + 1, round(total_pages * 0.50))
                cand = [center - 1, center, center + 1, center + 2]
                fb_pages = [p for p in cand if max_p2 < p <= total_pages][:4]
        chosen.update(fb_pages[:4])

    valid_pages = sorted(p for p in chosen if 1 <= p <= max(total_pages, p))
    if total_pages > 0:
        valid_pages = [p for p in valid_pages if p <= total_pages]
    exceeded = len(valid_pages) > max_pages
    return {
        "report_uid": int(report_uid),
        "file_path": file_path,
        "total_pages": total_pages,
        "page_nos": valid_pages,
        "form13_missing": form13_missing,
        "fallback_used": fallback_used,
        "exceeded_max_pages": exceeded,
    }


def render_pages_jpeg_b64(
    pdf_path: str,
    page_nos: Sequence[int],
    *,
    dpi: int = 160,
    quality: int = 85,
) -> List[Tuple[int, str]]:
    """Render 1-based PDF pages into `(page_no, base64_jpeg)` pairs."""
    doc = pdfium.PdfDocument(pdf_path)
    out: List[Tuple[int, str]] = []
    try:
        n_pages = len(doc)
        scale = dpi / 72.0
        for pno in page_nos:
            idx = int(pno) - 1
            if idx < 0 or idx >= n_pages:
                continue
            pil = doc[idx].render(scale=scale).to_pil().convert("RGB")
            buf = io.BytesIO()
            pil.save(buf, format="JPEG", quality=quality)
            out.append((int(pno), base64.b64encode(buf.getvalue()).decode("ascii")))
    finally:
        doc.close()
    return out


def build_gemini_request_payload(
    images_b64: Sequence[Tuple[int, str]],
    *,
    thinking_level: str,
    media_resolution: str,
    temperature: Optional[float] = None,
) -> Dict[str, Any]:
    """Build Gemini 3/4 REST `generateContent` payload.

    Omits `temperature` by default per Gemini 3/4 control semantics.
    """
    page_label = ", ".join(f"p.{pno}" for pno, _ in images_b64)
    parts: List[Dict[str, Any]] = [
        {
            "text": (
                f"以下の政治資金収支報告書ページ画像（{page_label}）から "
                "18 項目を厳密に読み取り JSON で返してください。"
            )
        }
    ]
    for pno, b64 in images_b64:
        parts.append({"text": f"[ページ p.{pno}]"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})

    gen_cfg: Dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": build_response_schema(),
        "thinkingConfig": {
            "thinkingLevel": str(thinking_level),
        },
        "mediaResolution": str(media_resolution),
    }
    if temperature is not None:
        gen_cfg["temperature"] = float(temperature)

    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": gen_cfg,
    }


def compute_usage_cost_usd(
    model: str,
    usage_metadata: Optional[Dict[str, Any]],
    *,
    batch_discount: bool = False,
) -> Dict[str, Any]:
    """Compute exact USD cost including `thoughtsTokenCount` in output tokens."""
    if model not in MODEL_PRICING_USD_PER_M:
        raise ValueError(f"[FAIL-FAST] Unknown Gemini model pricing: {model}")
    usage = usage_metadata or {}
    prompt_tokens = int(usage.get("promptTokenCount") or 0)
    cand_tokens = int(usage.get("candidatesTokenCount") or 0)
    thought_tokens = int(usage.get("thoughtsTokenCount") or 0)
    billable_output = cand_tokens + thought_tokens
    rates = MODEL_PRICING_USD_PER_M[model]
    mult = 0.5 if batch_discount else 1.0
    cost_usd = (
        prompt_tokens * rates["input"] + billable_output * rates["output"]
    ) * mult / 1_000_000.0
    return {
        "prompt_tokens": prompt_tokens,
        "candidates_tokens": cand_tokens,
        "thoughts_tokens": thought_tokens,
        "billable_output_tokens": billable_output,
        "cost_usd": cost_usd,
    }


def estimate_run_cost(
    targets: Sequence[Dict[str, Any]],
    base_conn: sqlite3.Connection,
    *,
    tier1_model: str = DEFAULT_TIER1_MODEL,
    tier1_thinking: str = DEFAULT_TIER1_THINKING,
    tier1_resolution: str = DEFAULT_TIER1_RESOLUTION,
    tier2_model: Optional[str] = DEFAULT_TIER2_MODEL,
    tier2_thinking: str = DEFAULT_TIER2_THINKING,
    tier2_resolution: str = DEFAULT_TIER2_RESOLUTION,
    escalation_rate: float = 0.15,
    tokens_per_page_medium: int = 560,
    tokens_per_page_high: int = 1120,
    system_tokens: int = 1000,
    output_tokens: int = 320,
    thought_tokens_by_level: Optional[Dict[str, int]] = None,
    max_pages: int = 10,
) -> Dict[str, Any]:
    """Estimate total pages, tokens (incl. thinking), and USD cost with zero API calls."""
    t_map = thought_tokens_by_level or {
        "minimal": 0,
        "low": 350,
        "medium": 1000,
        "high": 2000,
        "xhigh": 3500,
    }
    tpp1 = tokens_per_page_high if tier1_resolution == "MEDIA_RESOLUTION_HIGH" else tokens_per_page_medium
    tpp2 = tokens_per_page_high if tier2_resolution == "MEDIA_RESOLUTION_HIGH" else tokens_per_page_medium

    total_pages = 0
    exceeded_count = 0
    missing_f13_count = 0
    for t in targets:
        info = select_summary_pages(base_conn, int(t["report_uid"]), max_pages=max_pages)
        total_pages += min(len(info["page_nos"]), max_pages)
        if info["exceeded_max_pages"]:
            exceeded_count += 1
        if info["form13_missing"]:
            missing_f13_count += 1

    n = len(targets)
    avg_pages = (total_pages / n) if n else 0.0
    in_tok1 = total_pages * tpp1 + n * system_tokens
    out_tok1 = n * (output_tokens + t_map.get(tier1_thinking, 500))
    c1 = compute_usage_cost_usd(
        tier1_model,
        {"promptTokenCount": in_tok1, "candidatesTokenCount": n * output_tokens, "thoughtsTokenCount": n * t_map.get(tier1_thinking, 500)},
    )["cost_usd"]

    c2 = 0.0
    in_tok2 = 0
    out_tok2 = 0
    if tier2_model:
        eff_n2 = n * escalation_rate
        eff_p2 = total_pages * escalation_rate
        in_tok2 = int(round(eff_p2 * tpp2 + eff_n2 * system_tokens))
        th2 = int(round(eff_n2 * t_map.get(tier2_thinking, 1000)))
        ca2 = int(round(eff_n2 * output_tokens))
        out_tok2 = ca2 + th2
        c2 = compute_usage_cost_usd(
            tier2_model,
            {"promptTokenCount": in_tok2, "candidatesTokenCount": ca2, "thoughtsTokenCount": th2},
        )["cost_usd"]

    return {
        "target_count": n,
        "total_pages": total_pages,
        "avg_pages": round(avg_pages, 2),
        "form13_missing_count": missing_f13_count,
        "exceeded_max_pages_count": exceeded_count,
        "tier1": {
            "model": tier1_model,
            "thinking_level": tier1_thinking,
            "media_resolution": tier1_resolution,
            "est_input_tokens": in_tok1,
            "est_output_tokens_incl_thinking": out_tok1,
            "est_cost_usd": round(c1, 5),
        },
        "tier2": (
            {
                "model": tier2_model,
                "thinking_level": tier2_thinking,
                "media_resolution": tier2_resolution,
                "assumed_escalation_rate": escalation_rate,
                "est_input_tokens": in_tok2,
                "est_output_tokens_incl_thinking": out_tok2,
                "est_cost_usd": round(c2, 5),
            }
            if tier2_model
            else None
        ),
        "est_total_cost_usd": round(c1 + c2, 5),
    }


def parse_gemini_json_response(resp_json: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Extract parsed JSON dict from Gemini `generateContent` response."""
    candidates = resp_json.get("candidates") or []
    if not candidates:
        return None, "no_candidates"
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought")]
    raw = "".join(texts).strip()
    if not raw:
        return None, "empty_text"
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, f"json_decode_error:{e.msg}"
    if not isinstance(obj, dict):
        return None, "json_not_object"
    return obj, ""


def evaluate_safety_guards(
    parsed_obj: Optional[Dict[str, Any]],
    db_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run deterministic 6-identity gate plus `all_zero_guard` and `order_of_magnitude_guard`."""
    if not parsed_obj:
        return {
            "status": "parse_fail",
            "parsed_nums": None,
            "identity_errors": [],
            "guard_errors": ["empty_or_invalid_json"],
        }

    parsed_nums: Dict[str, int] = {}
    bad_fields: List[str] = []
    for key in ALL_18_KEYS:
        val = parsed_obj.get(key)
        if val is None or isinstance(val, bool) or not isinstance(val, int) or val < 0:
            bad_fields.append(f"{key}={val!r}")
        else:
            parsed_nums[key] = int(val)

    if bad_fields:
        return {
            "status": "parse_fail",
            "parsed_nums": None,
            "identity_errors": [],
            "guard_errors": [f"missing_or_invalid:{','.join(bad_fields)}"],
        }

    id_errors = validate_accounting_identities(parsed_nums)
    if id_errors:
        return {
            "status": "identity_fail",
            "parsed_nums": parsed_nums,
            "identity_errors": id_errors,
            "guard_errors": [],
        }

    guard_errors: List[str] = []
    # 1) All-zero guard: 0/0 trivially satisfies all 6 identities.
    if parsed_nums["income_total"] == 0 and parsed_nums["expenditure_total"] == 0:
        guard_errors.append("all_zero_guard:income_total==0_and_expenditure_total==0")

    # 2) Order-of-magnitude guard vs existing public.db summary values.
    if db_context:
        checks = (
            ("income_current_year", int(db_context.get("income_current_year") or 0)),
            ("expenditure_total", int(db_context.get("total_expense") or 0)),
        )
        for ext_key, db_val in checks:
            ext_val = parsed_nums[ext_key]
            if db_val > 0 and ext_val == 0:
                guard_errors.append(f"order_of_magnitude_guard:{ext_key}_zero_vs_db_{db_val}")
            elif db_val > 0 and ext_val > 0:
                ratio = max(ext_val / db_val, db_val / ext_val)
                if ratio >= 10.0 and abs(ext_val - db_val) >= 1_000_000:
                    guard_errors.append(
                        f"order_of_magnitude_guard:{ext_key}_ext_{ext_val}_vs_db_{db_val}_ratio_{ratio:.1f}x"
                    )

    if guard_errors:
        return {
            "status": "guard_reject",
            "parsed_nums": parsed_nums,
            "identity_errors": [],
            "guard_errors": guard_errors,
        }

    return {
        "status": "pass",
        "parsed_nums": parsed_nums,
        "identity_errors": [],
        "guard_errors": [],
    }


def call_gemini_generate_content(
    api_key: str,
    model: str,
    payload: Dict[str, Any],
    *,
    client: Optional[httpx.Client] = None,
    timeout_sec: float = 120.0,
    max_retries: int = 4,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    """Call Gemini REST `generateContent` with exponential backoff on 429/5xx only."""
    url = GEMINI_GENERATE_ENDPOINT_TMPL.format(model=model)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    try:
        for attempt in range(max_retries + 1):
            t0 = time.time()
            try:
                resp = sess.post(url, headers=headers, json=payload, timeout=timeout_sec)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if attempt >= max_retries:
                    raise RuntimeError(f"Gemini transport error after {max_retries + 1} attempts: {e}") from e
                sleep_fn((2 ** attempt) + random.uniform(0.1, 0.6))
                continue

            latency = time.time() - t0
            if resp.status_code in (401, 403):
                raise RuntimeError(f"[FAIL-FAST] Gemini auth error HTTP {resp.status_code}: {resp.text[:300]}")
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt >= max_retries:
                    raise RuntimeError(f"Gemini HTTP {resp.status_code} after retries: {resp.text[:300]}")
                sleep_fn((2 ** attempt) + random.uniform(0.2, 0.8))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:400]}")
            data = resp.json()
            data["_latency_sec"] = round(latency, 3)
            return data
        raise RuntimeError("Unexpected retry exit")
    finally:
        if owns_client:
            sess.close()


def verify_single_report(
    *,
    report_meta: Dict[str, Any],
    images_b64: Sequence[Tuple[int, str]],
    api_key: str,
    tier1_cfg: Dict[str, Any],
    tier2_cfg: Optional[Dict[str, Any]] = None,
    temperature: Optional[float] = None,
    client: Optional[httpx.Client] = None,
    call_fn: Callable[..., Dict[str, Any]] = call_gemini_generate_content,
) -> Dict[str, Any]:
    """Run Tier 1 -> 6-identity+safety gate -> direct Tier 2 escalation (NO shortfall hint)."""
    uid = int(report_meta["report_uid"])
    attempts: List[Dict[str, Any]] = []
    total_cost = 0.0
    tiers: List[Tuple[str, Dict[str, Any]]] = [("tier1", tier1_cfg)]
    if tier2_cfg is not None:
        tiers.append(("tier2", tier2_cfg))

    final_verdict: Dict[str, Any] = {
        "status": "parse_fail",
        "parsed_nums": None,
        "identity_errors": [],
        "guard_errors": ["no_attempt"],
    }
    final_tier = ""
    final_model = ""
    final_obj: Optional[Dict[str, Any]] = None

    for tier_name, cfg in tiers:
        model = str(cfg["model"])
        thinking = str(cfg["thinking_level"])
        resolution = str(cfg["media_resolution"])
        payload = build_gemini_request_payload(
            images_b64,
            thinking_level=thinking,
            media_resolution=resolution,
            temperature=temperature,
        )
        resp = call_fn(api_key, model, payload, client=client)
        usage_cost = compute_usage_cost_usd(model, resp.get("usageMetadata"))
        parsed_obj, parse_err = parse_gemini_json_response(resp)
        if parse_err:
            verdict = {
                "status": "parse_fail",
                "parsed_nums": None,
                "identity_errors": [],
                "guard_errors": [parse_err],
            }
        else:
            verdict = evaluate_safety_guards(parsed_obj, report_meta.get("db_context"))

        total_cost += usage_cost["cost_usd"]
        attempts.append({
            "tier": tier_name,
            "model": model,
            "thinking_level": thinking,
            "media_resolution": resolution,
            "status": verdict["status"],
            "identity_errors": verdict["identity_errors"],
            "guard_errors": verdict["guard_errors"],
            "latency_sec": resp.get("_latency_sec", 0.0),
            "form_layout": (parsed_obj or {}).get("form_layout", ""),
            "confidence_notes": (parsed_obj or {}).get("confidence_notes", ""),
            **usage_cost,
        })
        final_verdict = verdict
        final_tier = tier_name
        final_model = model
        final_obj = parsed_obj

        if verdict["status"] == "pass":
            break

    return {
        "report_uid": uid,
        "org_unique_entity_id": str(report_meta.get("org_unique_entity_id") or ""),
        "source_pdf_name": str(report_meta.get("source_pdf_name") or ""),
        "canonical_name": str(report_meta.get("canonical_name") or ""),
        "page_nos": [pno for pno, _ in images_b64],
        "final_status": final_verdict["status"],
        "final_tier": final_tier,
        "final_model": final_model,
        "parsed_nums": final_verdict["parsed_nums"],
        "identity_errors": final_verdict["identity_errors"],
        "guard_errors": final_verdict["guard_errors"],
        "form_layout": (final_obj or {}).get("form_layout", ""),
        "org_name_detected": (final_obj or {}).get("org_name_detected", ""),
        "confidence_notes": (final_obj or {}).get("confidence_notes", ""),
        "total_cost_usd": round(total_cost, 6),
        "attempts": attempts,
        "verified_at": utc_now_iso(),
    }


def apply_passed_to_verified_json(
    passed_records: Sequence[Dict[str, Any]],
    verified_json_path: Path,
) -> int:
    """Atomically write passed & guard-clean records into `R7_verified.json`."""
    verified_data: Dict[str, Any] = {}
    if verified_json_path.exists():
        verified_data = json.loads(verified_json_path.read_text(encoding="utf-8"))

    today_str = datetime.now(JST).strftime("%Y-%m-%d")
    applied = 0
    for rec in passed_records:
        if rec.get("final_status") != "pass":
            continue
        pdf_name = str(rec.get("source_pdf_name") or "").strip()
        nums = rec.get("parsed_nums")
        if not pdf_name or not isinstance(nums, dict):
            continue
        if validate_accounting_identities(nums):
            continue
        entry: Dict[str, Any] = {
            "report_uid": int(rec["report_uid"]),
            "name": str(rec.get("canonical_name") or rec.get("org_name_detected") or ""),
        }
        for key in ALL_18_KEYS:
            entry[key] = int(nums[key])
        entry["note"] = f"Gemini API ({rec.get('final_model')}) 読取確定・1円完全一致 ({today_str})"
        verified_data[pdf_name] = entry
        applied += 1

    if applied > 0:
        tmp = verified_json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(verified_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        safe_replace(tmp, verified_json_path)
    return applied


def stratified_select_pilot_targets(
    verified_json_path: Path,
    public_conn: sqlite3.Connection,
    base_conn: sqlite3.Connection,
    *,
    n: int = 30,
) -> List[Dict[str, Any]]:
    """Select diverse ground-truth reports from `R7_verified.json` for model benchmarking."""
    ver_data = json.loads(verified_json_path.read_text(encoding="utf-8"))
    by_uid: Dict[int, Dict[str, Any]] = {}
    for pdf_name, entry in ver_data.items():
        if not isinstance(entry, dict) or not str(entry.get("report_uid", "")).isdigit():
            continue
        uid = int(entry["report_uid"])
        if any(entry.get(k) is None for k in ALL_18_KEYS):
            continue
        r = public_conn.execute(
            "SELECT r.org_unique_entity_id, r.source_pdf_name, e.canonical_name, e.prefecture, "
            "r.income_current_year, r.total_expense, o.org_category "
            "FROM reports r "
            "JOIN entities e ON e.unique_entity_id = r.org_unique_entity_id "
            "JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id "
            "WHERE r.report_uid = ?",
            (uid,),
        ).fetchone()
        if r is None:
            continue
        pinfo = select_summary_pages(base_conn, uid)
        if not pinfo["file_path"] or not Path(pinfo["file_path"]).is_file() or pinfo["exceeded_max_pages"]:
            continue
        has_multipage_56 = (
            len(_distinct_pages(base_conn, "form_05_grant_income", uid)) >= 2
            or len(_distinct_pages(base_conn, "form_06_other_income", uid)) >= 2
        )
        truth = {k: int(entry[k]) for k in ALL_18_KEYS}
        by_uid[uid] = {
            "report_uid": uid,
            "org_unique_entity_id": str(r[0] or ""),
            "source_pdf_name": str(r[1] or pdf_name),
            "canonical_name": str(r[2] or entry.get("name") or ""),
            "prefecture": str(r[3] or ""),
            "org_category": str(r[6] or ""),
            "has_multipage_56": has_multipage_56,
            "form13_missing": bool(pinfo["form13_missing"]),
            "db_context": {
                "income_current_year": int(r[4] or 0),
                "total_expense": int(r[5] or 0),
            },
            "truth": truth,
        }

    # Stratified buckets: Tokyo, national (総務省), multi-page 5/6, missing form_13, other prefectures.
    all_items = sorted(by_uid.values(), key=lambda x: x["report_uid"])
    buckets: List[List[Dict[str, Any]]] = [
        [x for x in all_items if "東京都" in x["source_pdf_name"] or x["prefecture"] == "東京都"],
        [x for x in all_items if "総務省" in x["source_pdf_name"]],
        [x for x in all_items if x["has_multipage_56"]],
        [x for x in all_items if x["form13_missing"]],
        [x for x in all_items if "東京都" not in x["source_pdf_name"] and "総務省" not in x["source_pdf_name"]],
    ]
    quotas = [max(1, n // 5)] * 5
    selected: List[Dict[str, Any]] = []
    seen: set[int] = set()
    for b, q in zip(buckets, quotas):
        for item in b:
            if len(selected) >= n:
                break
            if item["report_uid"] in seen:
                continue
            selected.append(item)
            seen.add(item["report_uid"])
            q -= 1
            if q <= 0:
                break
    for item in all_items:
        if len(selected) >= n:
            break
        if item["report_uid"] not in seen:
            selected.append(item)
            seen.add(item["report_uid"])
    return selected[:n]


def compare_record_against_truth(
    parsed_nums: Optional[Dict[str, int]],
    truth_nums: Dict[str, int],
) -> Dict[str, Any]:
    """Cell-by-cell audit with explicit `U/V` and `K/L/M` swap detection."""
    if not parsed_nums:
        return {"exact_all18": False, "mismatch_keys": list(ALL_18_KEYS), "uv_swap": False, "klm_swap": False}
    mismatch = [k for k in ALL_18_KEYS if int(parsed_nums.get(k, -1)) != int(truth_nums[k])]
    uv_swap = (
        parsed_nums["ordinary_expense_total"] == truth_nums["political_expense_total"]
        and parsed_nums["political_expense_total"] == truth_nums["ordinary_expense_total"]
        and truth_nums["ordinary_expense_total"] != truth_nums["political_expense_total"]
    )
    p_klm = sorted([parsed_nums["donation_individual"], parsed_nums["donation_corp"], parsed_nums["donation_political_org"]])
    t_klm = sorted([truth_nums["donation_individual"], truth_nums["donation_corp"], truth_nums["donation_political_org"]])
    klm_keys = ("donation_individual", "donation_corp", "donation_political_org")
    klm_swap = (p_klm == t_klm) and any(parsed_nums[k] != truth_nums[k] for k in klm_keys)
    return {
        "exact_all18": len(mismatch) == 0,
        "mismatch_keys": mismatch,
        "uv_swap": uv_swap,
        "klm_swap": klm_swap,
    }


def summarize_pilot_results(
    config_key: str,
    cfg: Dict[str, str],
    records: Sequence[Dict[str, Any]],
    truth_by_uid: Dict[int, Dict[str, int]],
) -> Dict[str, Any]:
    """Aggregate accuracy, silent false-positives, swaps, tokens, and costs for one config."""
    n = len(records)
    passed = 0
    exact_on_passed = 0
    silent_mismatch = 0
    uv_swaps = 0
    klm_swaps = 0
    sum_prompt = 0
    sum_cand = 0
    sum_thought = 0
    sum_cost = 0.0
    for r in records:
        uid = int(r["report_uid"])
        truth = truth_by_uid[uid]
        att = (r.get("attempts") or [{}])[0]
        sum_prompt += int(att.get("prompt_tokens") or 0)
        sum_cand += int(att.get("candidates_tokens") or 0)
        sum_thought += int(att.get("thoughts_tokens") or 0)
        sum_cost += float(r.get("total_cost_usd") or 0.0)
        if r.get("final_status") == "pass":
            passed += 1
            cmp = compare_record_against_truth(r.get("parsed_nums"), truth)
            if cmp["exact_all18"]:
                exact_on_passed += 1
            else:
                silent_mismatch += 1
            if cmp["uv_swap"]:
                uv_swaps += 1
            if cmp["klm_swap"]:
                klm_swaps += 1
    return {
        "config": config_key,
        "label": cfg.get("label", config_key),
        "model": cfg["model"],
        "thinking_level": cfg["thinking_level"],
        "media_resolution": cfg["media_resolution"],
        "total": n,
        "passed": passed,
        "pass_rate": round(passed / n, 4) if n else 0.0,
        "exact_all18_on_passed": exact_on_passed,
        "silent_mismatch_count": silent_mismatch,
        "uv_swap_count": uv_swaps,
        "klm_swap_count": klm_swaps,
        "avg_prompt_tokens": round(sum_prompt / n, 1) if n else 0.0,
        "avg_cand_tokens": round(sum_cand / n, 1) if n else 0.0,
        "avg_thoughts_tokens": round(sum_thought / n, 1) if n else 0.0,
        "avg_cost_usd": round(sum_cost / n, 6) if n else 0.0,
        "total_cost_usd": round(sum_cost, 6),
    }
