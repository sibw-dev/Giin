# -*- coding: utf-8 -*-
"""CLI runner for Gemini API summary verification (replacing/automating Muse checks).

Safety defaults (`GLOBAL_RULES.md` §3-2 #5 & §3-11):
- Dry-run (`--estimate-only`) is the default; no API call runs without `--execute`.
- Hard budget guard (`--max-cost-usd`, default `$1.00`) stops new requests when
  cumulative actual cost (incl. `thoughtsTokenCount`) reaches the cap.
- Resumable JSONL cache keyed by `report_uid` prevents duplicate billing on rerun.
- Outputs 2-row-header UTF-8-BOM CSV (`AGENTS.md` §5).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.gemini_cli_adapter import (  # noqa: E402
    CLI_DEFAULT_MODEL_SENTINEL,
    call_gemini_cli_generate_content,
    resolve_gemini_cli_bin,
)
from pipeline.gemini_summary_verifier import (  # noqa: E402
    ALL_18_KEYS,
    BATCH_SUCCEEDED_STATES,
    BillingOrAuthStop,
    DEFAULT_PREF_NOTES_PATH,
    DEFAULT_TIER1_MODEL,
    DEFAULT_TIER1_RESOLUTION,
    DEFAULT_TIER1_THINKING,
    DEFAULT_TIER2_MODEL,
    DEFAULT_TIER2_RESOLUTION,
    DEFAULT_TIER2_THINKING,
    PILOT_CONFIGS,
    apply_passed_to_verified_json,
    build_batch_jsonl_file,
    build_gemini_request_payload,
    call_gemini_generate_content,
    compare_record_against_truth,
    create_batch_job,
    determine_side_mode,
    download_batch_results,
    estimate_run_cost,
    evaluate_batch_output_rows,
    extract_batch_state,
    extract_prefecture_from_report,
    format_prefecture_hint_block,
    load_prefecture_format_notes,
    poll_batch_job,
    render_pages_image_b64,
    render_pages_jpeg_b64,
    select_summary_pages,
    should_skip_tier2_for_guard,
    stratified_select_pilot_targets,
    summarize_pilot_results,
    sync_prefecture_format_notes_from_sheet,
    upload_file_resumable,
    verify_single_report,
)
from pipeline.io_utils import configure_utf8_stdio, safe_replace  # noqa: E402
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_public_db,
    get_private_data_dir,
)
from scripts.eval_diet_clause_gemini_decision2 import resolve_gemini_api_key  # noqa: E402
from scripts.sync_muse_sheet_overrides import (  # noqa: E402
    DEFAULT_SHEET_NAME,
    DEFAULT_SPREADSHEET_ID,
    DEFAULT_VERIFIED_JSON,
    _build_check_formulas_for_row,
    _cell,
    IDX_REPORT_UID,
    batch_write_sheet,
    local_pdf_to_gdrive_path,
    read_muse_rows,
)

JST = timezone(timedelta(hours=9))

CSV_COLUMNS = (
    ("report_uid", "論理報告書ID"),
    ("canonical_name", "政治団体名"),
    ("source_pdf_name", "出典PDF名"),
    ("final_status", "最終判定"),
    ("final_tier", "確定Tier"),
    ("final_model", "確定モデル"),
    ("form_layout", "様式種別"),
    ("page_nos", "送信頁"),
    ("prompt_tokens", "入力トークン合計"),
    ("candidates_tokens", "出力トークン合計"),
    ("thoughts_tokens", "思考トークン合計"),
    ("total_cost_usd", "実費USD"),
    ("identity_errors", "恒等式エラー"),
    ("guard_errors", "ガードエラー"),
    ("source_error_note", "原本の誤りに関する注記"),
    ("confidence_notes", "判読メモ"),
    ("verified_at", "検証時刻UTC"),
)


def _write_two_row_csv(path: Path, records: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in CSV_COLUMNS])
        w.writerow([c[1] for c in CSV_COLUMNS])
        for r in records:
            atts = r.get("attempts") or []
            p_tok = sum(int(a.get("prompt_tokens") or 0) for a in atts)
            c_tok = sum(int(a.get("candidates_tokens") or 0) for a in atts)
            t_tok = sum(int(a.get("thoughts_tokens") or 0) for a in atts)
            w.writerow([
                r.get("report_uid", ""),
                r.get("canonical_name", ""),
                r.get("source_pdf_name", ""),
                r.get("final_status", ""),
                r.get("final_tier", ""),
                r.get("final_model", ""),
                r.get("form_layout", ""),
                ",".join(str(p) for p in (r.get("page_nos") or [])),
                p_tok,
                c_tok,
                t_tok,
                f"{float(r.get('total_cost_usd') or 0.0):.6f}",
                "; ".join(r.get("identity_errors") or []),
                "; ".join(r.get("guard_errors") or []),
                r.get("source_error_note", ""),
                r.get("confidence_notes", ""),
                r.get("verified_at", ""),
            ])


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
            if isinstance(obj, dict) and "report_uid" in obj:
                done[int(obj["report_uid"])] = obj
        except json.JSONDecodeError:
            continue
    return done


def _select_targets(
    public_conn: sqlite3.Connection,
    verified_json_path: Path,
    args: argparse.Namespace,
) -> List[Dict[str, Any]]:
    verified_uids: set[int] = set()
    if args.exclude_verified and verified_json_path.is_file():
        vdata = json.loads(verified_json_path.read_text(encoding="utf-8"))
        for v in vdata.values():
            if isinstance(v, dict) and str(v.get("report_uid", "")).isdigit():
                verified_uids.add(int(v["report_uid"]))

    explicit_uids: Optional[List[int]] = None
    if args.uids:
        explicit_uids = [int(x.strip()) for x in str(args.uids).split(",") if x.strip().isdigit()]

    where: List[str] = []
    params: List[Any] = []
    if explicit_uids:
        ph = ",".join("?" * len(explicit_uids))
        where.append(f"r.report_uid IN ({ph})")
        params.extend(explicit_uids)
    if args.fund_management_only:
        where.append("COALESCE(o.is_fund_management_org, 0) = 1")
    if args.diet_related_only:
        where.append("COALESCE(o.is_diet_member_related_org, 0) = 1")
    if getattr(args, "org_category", None):
        where.append("o.org_category = ?")
        params.append(str(args.org_category).strip())
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    sql = f"""
        SELECT r.report_uid, r.org_unique_entity_id, r.source_pdf_name, r.pdf_url,
               e.canonical_name, e.prefecture,
               COALESCE(r.income_current_year, 0) AS inc_cy,
               (
                   COALESCE(r.dues_amount,0)+COALESCE(r.donation_individual,0)+COALESCE(r.donation_corp,0)
                   +COALESCE(r.donation_political_org,0)+COALESCE(r.donation_anonymous,0)
                   +COALESCE(r.business_income_total,0)+COALESCE(r.loan_income_total,0)
                   +COALESCE(r.grant_income_total,0)+COALESCE(r.other_income_total,0)
               ) AS inc_bd,
               COALESCE(r.total_expense, 0) AS exp_tot,
               (
                   COALESCE(r.ordinary_expense_total,0)+COALESCE(r.political_expense_total,0)
               ) AS exp_bd,
               COALESCE(r.ordinary_expense_total, 0) AS ord_exp,
               COALESCE(r.political_expense_total, 0) AS pol_exp,
               COALESCE(r.business_income_total, 0) AS biz_inc,
               COALESCE(r.loan_income_total, 0) AS loan_inc,
               COALESCE(r.grant_income_total, 0) AS grant_inc,
               COALESCE(r.other_income_total, 0) AS other_inc
        FROM reports r
        JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id
        JOIN entities e ON e.unique_entity_id = r.org_unique_entity_id
        {where_sql}
    """
    out: List[Tuple[int, Dict[str, Any]]] = []
    for row in public_conn.execute(sql, params).fetchall():
        uid = int(row[0])
        if uid in verified_uids and not explicit_uids:
            continue
        inc_diff = abs(int(row[6] or 0) - int(row[7] or 0))
        exp_diff = abs(int(row[8] or 0) - int(row[9] or 0))
        total_diff = inc_diff + exp_diff
        if not explicit_uids:
            if total_diff < int(args.min_diff):
                continue
            if args.max_diff is not None and total_diff > int(args.max_diff):
                continue
        out.append((
            total_diff,
            {
                "report_uid": uid,
                "org_unique_entity_id": str(row[1] or ""),
                "source_pdf_name": str(row[2] or ""),
                "pdf_url": str(row[3] or ""),
                "canonical_name": str(row[4] or ""),
                "prefecture": str(row[5] or ""),
                "total_diff": total_diff,
                "db_context": {
                    "income_current_year": int(row[6] or 0),
                    "total_expense": int(row[8] or 0),
                    "inc_diff": inc_diff,
                    "exp_diff": exp_diff,
                    "ordinary_expense_total": int(row[10] or 0),
                    "political_expense_total": int(row[11] or 0),
                    "business_income_total": int(row[12] or 0),
                    "loan_income_total": int(row[13] or 0),
                    "grant_income_total": int(row[14] or 0),
                    "other_income_total": int(row[15] or 0),
                },
            },
        ))
    out.sort(key=lambda x: (-x[0], x[1]["report_uid"]))
    items = [x[1] for x in out]
    if args.limit and args.limit > 0:
        items = items[: int(args.limit)]
    return items


def _append_records_to_muse(
    records: Sequence[Dict[str, Any]],
    *,
    spreadsheet_id: str,
    sheet_name: str,
    base_conn: sqlite3.Connection,
    include_values: bool = False,
    service_account_json: Optional[str] = None,
    note_prefix: str = "[GeminiFallback]",
) -> Dict[str, Any]:
    """Append failed/guard-rejected (or optionally passed) records to Muse sheet."""
    if not records:
        return {"appended_count": 0}
    sheet_rows = read_muse_rows(spreadsheet_id, sheet_name, "A1:AF", service_account_json=service_account_json)
    seen_uids = {int(_cell(r, IDX_REPORT_UID)) for r in sheet_rows[2:] if _cell(r, IDX_REPORT_UID).isdigit()}
    start_row = max(3, len(sheet_rows) + 1)
    out_rows: List[List[Any]] = []
    for rec in records:
        uid = int(rec["report_uid"])
        if uid in seen_uids:
            continue
        rnum = start_row + len(out_rows)
        pf = base_conn.execute(
            "SELECT file_path FROM pdf_files WHERE report_uid = ? ORDER BY part_no ASC, file_id ASC LIMIT 1",
            (uid,),
        ).fetchone()
        gdrive_path = local_pdf_to_gdrive_path(str(pf[0])) if pf and pf[0] else ""
        c_formula, w_ab = _build_check_formulas_for_row(rnum)
        nums = rec.get("parsed_nums") if (include_values and isinstance(rec.get("parsed_nums"), dict)) else None
        if nums:
            val_cells: List[Any] = [rec.get("canonical_name", "")] + [int(nums[k]) for k in ALL_18_KEYS]
        else:
            val_cells = [""] * 19
        reason = "; ".join((rec.get("identity_errors") or []) + (rec.get("guard_errors") or []))
        note = f"{note_prefix} status={rec.get('final_status')} {reason}".strip()
        out_rows.append(
            [rec.get("pdf_url", ""), gdrive_path, c_formula]
            + val_cells
            + w_ab
            + [uid, rec.get("org_unique_entity_id", ""), "未反映", note]
        )
    if not out_rows:
        return {"appended_count": 0}
    end_row = start_row + len(out_rows) - 1
    batch_write_sheet(
        spreadsheet_id,
        [{"op": "write", "range": f"{sheet_name}!A{start_row}:AF{end_row}", "data": out_rows}],
        service_account_json=service_account_json,
    )
    return {"appended_count": len(out_rows), "start_row": start_row, "end_row": end_row}


def _save_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    safe_replace(tmp, path)


def _append_records_jsonl(path: Path, records: Sequence[Dict[str, Any]]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as jf:
        for rec in records:
            jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        jf.flush()


def _is_non_billable_guard(rec: Dict[str, Any]) -> bool:
    g = rec.get("guard_errors") or []
    return any(
        str(x).startswith(("missing_local_pdf", "multi_part_pdf", "exceeded_max_pages"))
        for x in g
    )


def _has_tier_attempt(rec: Dict[str, Any], tier_name: str) -> bool:
    return any(str(a.get("tier") or "") == tier_name for a in (rec.get("attempts") or []))


def _execute_batch(
    *,
    targets: Sequence[Dict[str, Any]],
    base_db_path: str,
    api_key: str,
    tier1_cfg: Dict[str, Any],
    tier2_cfg: Optional[Dict[str, Any]],
    resume_jsonl: Path,
    max_cost_usd: float,
    concurrency: int,
    dpi: int,
    max_pages: int,
    temperature: Optional[float],
    pref_notes: Optional[Dict[str, Any]] = None,
    side_specific: bool = False,
    crosscheck_promote_magnitude: bool = True,
    tier2_dpi: int = 300,
    tier2_format: str = "png",
    tier2_crop_table: bool = False,
    backend: str = "api",
    call_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    max_requests: int = 0,
    request_interval_sec: float = 0.0,
    stop_info_out: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], float, bool]:
    """Run synchronous batch with Resumable JSONL cache and hard USD budget stop."""
    import httpx

    resume_jsonl.parent.mkdir(parents=True, exist_ok=True)
    cached = _load_resume_jsonl(resume_jsonl)
    results: Dict[int, Dict[str, Any]] = {
        int(t["report_uid"]): cached[int(t["report_uid"])]
        for t in targets
        if int(t["report_uid"]) in cached
    }
    pending = [t for t in targets if int(t["report_uid"]) not in results]
    if max_requests and max_requests > 0:
        pending = pending[: int(max_requests)]
    spent_usd = sum(float(r.get("total_cost_usd") or 0.0) for r in results.values())
    reserved_usd = 0.0
    is_cli = backend == "cli"
    active_call_fn = call_fn or call_gemini_generate_content
    # Conservative per-report reservation so concurrent workers respect --max-cost-usd tightly.
    reserve_per_report = (
        0.0
        if is_cli
        else (0.025 if (tier2_cfg is not None or tier1_cfg.get("model") == "gemini-helium") else 0.004)
    )
    budget_stopped = False
    cli_stop_reason = ""
    lock = threading.Lock()
    stop_event = threading.Event()
    last_call_ts = [0.0]

    def _worker(t: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        nonlocal reserved_usd, budget_stopped, cli_stop_reason
        if stop_event.is_set():
            return None
        with lock:
            if (not is_cli) and spent_usd + reserved_usd + reserve_per_report > max_cost_usd and (spent_usd > 0.0 or reserved_usd > 0.0):
                budget_stopped = True
                stop_event.set()
                return None
            reserved_usd += reserve_per_report
        try:
            uid = int(t["report_uid"])
            side_mode, db_known = determine_side_mode(t.get("db_context"), enable_side_specific=side_specific)
            bconn = sqlite3.connect(f"file:{base_db_path}?mode=ro", uri=True, timeout=30.0)
            try:
                pinfo = select_summary_pages(bconn, uid, max_pages=max_pages, side_mode=side_mode)
            finally:
                bconn.close()
            if not pinfo["file_path"] or not Path(pinfo["file_path"]).is_file():
                return {
                    "report_uid": uid,
                    "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                    "source_pdf_name": t.get("source_pdf_name", ""),
                    "canonical_name": t.get("canonical_name", ""),
                    "page_nos": [],
                    "final_status": "parse_fail",
                    "final_tier": "",
                    "final_model": "",
                    "parsed_nums": None,
                    "identity_errors": [],
                    "guard_errors": ["missing_local_pdf"],
                    "source_error_note": "",
                    "total_cost_usd": 0.0,
                    "attempts": [],
                }
            if pinfo["multi_part_pdf"]:
                return {
                    "report_uid": uid,
                    "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                    "source_pdf_name": t.get("source_pdf_name", ""),
                    "canonical_name": t.get("canonical_name", ""),
                    "page_nos": pinfo["page_nos"],
                    "final_status": "guard_reject",
                    "final_tier": "",
                    "final_model": "",
                    "parsed_nums": None,
                    "identity_errors": [],
                    "guard_errors": ["multi_part_pdf_missing_form13"],
                    "source_error_note": "",
                    "confidence_notes": "分冊PDF・その13欠損のためAPI送信スキップ（Muse後半参照要）",
                    "total_cost_usd": 0.0,
                    "attempts": [],
                }
            if pinfo["exceeded_max_pages"]:
                return {
                    "report_uid": uid,
                    "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                    "source_pdf_name": t.get("source_pdf_name", ""),
                    "canonical_name": t.get("canonical_name", ""),
                    "page_nos": pinfo["page_nos"],
                    "final_status": "guard_reject",
                    "final_tier": "",
                    "final_model": "",
                    "parsed_nums": None,
                    "identity_errors": [],
                    "guard_errors": [f"exceeded_max_pages:{len(pinfo['page_nos'])}>{max_pages}"],
                    "source_error_note": "",
                    "total_cost_usd": 0.0,
                    "attempts": [],
                }
            pref = extract_prefecture_from_report(t.get("source_pdf_name", ""), t.get("prefecture", ""))
            pref_hint = format_prefecture_hint_block(pref, pref_notes)
            imgs = render_pages_jpeg_b64(pinfo["file_path"], pinfo["page_nos"], dpi=dpi)

            def _load_full_imgs() -> List[Tuple[int, str]]:
                fconn = sqlite3.connect(f"file:{base_db_path}?mode=ro", uri=True, timeout=30.0)
                try:
                    finfo = select_summary_pages(fconn, uid, max_pages=max_pages, side_mode="full")
                finally:
                    fconn.close()
                return render_pages_jpeg_b64(finfo["file_path"], finfo["page_nos"], dpi=dpi)

            def _load_tier2_imgs() -> List[Tuple[int, str, str]]:
                fconn = sqlite3.connect(f"file:{base_db_path}?mode=ro", uri=True, timeout=30.0)
                try:
                    finfo = select_summary_pages(fconn, uid, max_pages=max_pages, side_mode="full")
                finally:
                    fconn.close()
                return render_pages_image_b64(
                    finfo["file_path"],
                    finfo["page_nos"],
                    dpi=tier2_dpi,
                    image_format=tier2_format,
                    crop_table=tier2_crop_table,
                )

            if is_cli and request_interval_sec > 0.0:
                with lock:
                    now_ts = time.monotonic()
                    wait_sec = float(request_interval_sec) - (now_ts - last_call_ts[0])
                    if last_call_ts[0] > 0.0 and wait_sec > 0.0:
                        time.sleep(wait_sec)
                    last_call_ts[0] = time.monotonic()

            if is_cli:
                try:
                    return verify_single_report(
                        report_meta=t,
                        images_b64=imgs,
                        api_key="",
                        tier1_cfg=tier1_cfg,
                        tier2_cfg=tier2_cfg,
                        temperature=temperature,
                        prefecture_hint=pref_hint,
                        omitted_forms=pinfo.get("omitted_forms") or (),
                        side_mode=side_mode,
                        db_known_fields=db_known,
                        full_images_loader=(_load_full_imgs if (tier2_cfg is not None and side_mode != "full") else None),
                        tier2_images_loader=(_load_tier2_imgs if tier2_cfg is not None else None),
                        crosscheck_promote_magnitude=crosscheck_promote_magnitude,
                        client=None,
                        call_fn=active_call_fn,
                    )
                except BillingOrAuthStop as exc:
                    with lock:
                        cli_stop_reason = str(exc)
                        budget_stopped = True
                        stop_event.set()
                    return None

            with httpx.Client(timeout=120.0) as client:
                return verify_single_report(
                    report_meta=t,
                    images_b64=imgs,
                    api_key=api_key,
                    tier1_cfg=tier1_cfg,
                    tier2_cfg=tier2_cfg,
                    temperature=temperature,
                    prefecture_hint=pref_hint,
                    omitted_forms=pinfo.get("omitted_forms") or (),
                    side_mode=side_mode,
                    db_known_fields=db_known,
                    full_images_loader=(_load_full_imgs if (tier2_cfg is not None and side_mode != "full") else None),
                    tier2_images_loader=(_load_tier2_imgs if tier2_cfg is not None else None),
                    crosscheck_promote_magnitude=crosscheck_promote_magnitude,
                    client=client,
                    call_fn=active_call_fn,
                )
        finally:
            with lock:
                reserved_usd = max(0.0, reserved_usd - reserve_per_report)

    can_run = bool(pending) and (is_cli or spent_usd < max_cost_usd)
    if can_run:
        with resume_jsonl.open("a", encoding="utf-8") as jf:
            with ThreadPoolExecutor(max_workers=max(1, concurrency)) as ex:
                futs = {ex.submit(_worker, t): t for t in pending}
                for fut in as_completed(futs):
                    rec = fut.result()
                    if rec is None:
                        continue
                    with lock:
                        results[int(rec["report_uid"])] = rec
                        spent_usd += float(rec.get("total_cost_usd") or 0.0)
                        jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        jf.flush()
                        if (not is_cli) and spent_usd >= max_cost_usd:
                            budget_stopped = True
                            stop_event.set()
    elif pending and (not is_cli) and spent_usd >= max_cost_usd:
        budget_stopped = True

    if cli_stop_reason:
        if stop_info_out is not None:
            stop_info_out["cli_stopped"] = True
            stop_info_out["cli_stop_reason"] = cli_stop_reason
        print(f"[CLI-STOP] {cli_stop_reason}", file=sys.stderr, flush=True)
    ordered = [results[int(t["report_uid"])] for t in targets if int(t["report_uid"]) in results]
    return ordered, round(spent_usd, 6), budget_stopped


def _run_one_batch_tier(
    *,
    tier_name: str,
    cfg: Dict[str, Any],
    targets: Sequence[Dict[str, Any]],
    base_db_path: str,
    api_key: str,
    run_dir: Path,
    tag: str,
    max_cost_usd: float,
    spent_so_far: float,
    dpi: int,
    max_pages: int,
    temperature: Optional[float],
    pref_notes: Optional[Dict[str, Any]],
    side_specific: bool,
    poll_sec: float,
    timeout_sec: float,
    prior_records_by_uid: Optional[Dict[int, Dict[str, Any]]] = None,
    resume_state_path: Optional[Path] = None,
    crosscheck_promote_magnitude: bool = True,
    image_format: str = "jpeg",
    crop_table: bool = False,
) -> Tuple[Dict[int, Dict[str, Any]], bool]:
    """Build, upload, create, poll, download, and evaluate one Gemini Batch API tier."""
    import httpx

    model = str(cfg["model"])
    thinking = str(cfg["thinking_level"])
    resolution = str(cfg["media_resolution"])

    if resume_state_path is not None and resume_state_path.is_file():
        state = json.loads(resume_state_path.read_text(encoding="utf-8"))
        batch_name = str(state["batch_name"])
        meta_by_key: Dict[str, Dict[str, Any]] = state["meta_by_key"]
        state_path = resume_state_path
        print(f"[BATCH:{tier_name}] Resuming {batch_name} ({len(meta_by_key)} requests)", flush=True)
        out_records: Dict[int, Dict[str, Any]] = {}
    else:
        entries: List[Dict[str, Any]] = []
        meta_by_key = {}
        out_records = {}
        total_pages_tier = 0
        bconn = sqlite3.connect(f"file:{base_db_path}?mode=ro", uri=True, timeout=30.0)
        try:
            for t in targets:
                uid = int(t["report_uid"])
                use_side = bool(side_specific and tier_name == "tier1")
                side_mode, db_known = determine_side_mode(t.get("db_context"), enable_side_specific=use_side)
                pinfo = select_summary_pages(bconn, uid, max_pages=max_pages, side_mode=side_mode)
                if not pinfo["file_path"] or not Path(pinfo["file_path"]).is_file():
                    out_records[uid] = {
                        "report_uid": uid,
                        "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                        "source_pdf_name": t.get("source_pdf_name", ""),
                        "canonical_name": t.get("canonical_name", ""),
                        "page_nos": [],
                        "final_status": "parse_fail",
                        "final_tier": "",
                        "final_model": "",
                        "parsed_nums": None,
                        "identity_errors": [],
                        "guard_errors": ["missing_local_pdf"],
                        "source_error_note": "",
                        "total_cost_usd": 0.0,
                        "attempts": [],
                    }
                    continue
                if pinfo["multi_part_pdf"]:
                    out_records[uid] = {
                        "report_uid": uid,
                        "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                        "source_pdf_name": t.get("source_pdf_name", ""),
                        "canonical_name": t.get("canonical_name", ""),
                        "page_nos": pinfo["page_nos"],
                        "final_status": "guard_reject",
                        "final_tier": "",
                        "final_model": "",
                        "parsed_nums": None,
                        "identity_errors": [],
                        "guard_errors": ["multi_part_pdf_missing_form13"],
                        "source_error_note": "",
                        "confidence_notes": "分冊PDF・その13欠損のためAPI送信スキップ（Muse後半参照要）",
                        "total_cost_usd": 0.0,
                        "attempts": [],
                    }
                    continue
                if pinfo["exceeded_max_pages"]:
                    out_records[uid] = {
                        "report_uid": uid,
                        "org_unique_entity_id": t.get("org_unique_entity_id", ""),
                        "source_pdf_name": t.get("source_pdf_name", ""),
                        "canonical_name": t.get("canonical_name", ""),
                        "page_nos": pinfo["page_nos"],
                        "final_status": "guard_reject",
                        "final_tier": "",
                        "final_model": "",
                        "parsed_nums": None,
                        "identity_errors": [],
                        "guard_errors": [f"exceeded_max_pages:{len(pinfo['page_nos'])}>{max_pages}"],
                        "source_error_note": "",
                        "total_cost_usd": 0.0,
                        "attempts": [],
                    }
                    continue
                pref = extract_prefecture_from_report(t.get("source_pdf_name", ""), t.get("prefecture", ""))
                pref_hint = format_prefecture_hint_block(pref, pref_notes)
                imgs = render_pages_image_b64(
                    pinfo["file_path"],
                    pinfo["page_nos"],
                    dpi=dpi,
                    image_format=image_format,
                    crop_table=crop_table,
                )
                payload = build_gemini_request_payload(
                    imgs,
                    thinking_level=thinking,
                    media_resolution=resolution,
                    temperature=temperature,
                    prefecture_hint=pref_hint,
                    omitted_forms=(pinfo.get("omitted_forms") or () if side_mode != "exp_only" else ()),
                    side_mode=side_mode,
                )
                key = f"uid_{uid}"
                entries.append({"key": key, "request": payload})
                meta_by_key[key] = {
                    "report_uid": uid,
                    "report_meta": t,
                    "side_mode": side_mode,
                    "db_known_fields": db_known,
                    "page_nos": [int(item[0]) for item in imgs],
                }
                total_pages_tier += len(imgs)
        finally:
            bconn.close()

        if not entries:
            return out_records, False

        # Conservative pre-submit Batch cost guard (50% discount applied).
        from pipeline.gemini_summary_verifier import compute_usage_cost_usd

        tpp = 1120 if resolution == "MEDIA_RESOLUTION_HIGH" else 560
        est_thk = {"minimal": 650, "low": 650, "medium": 1000, "high": 2000, "xhigh": 3500}.get(thinking, 1000)
        est_tier_cost = compute_usage_cost_usd(
            model,
            {
                "promptTokenCount": total_pages_tier * tpp + len(entries) * 1500,
                "candidatesTokenCount": len(entries) * 380,
                "thoughtsTokenCount": len(entries) * est_thk,
            },
            batch_discount=True,
        )["cost_usd"]
        if spent_so_far + est_tier_cost > max_cost_usd:
            print(
                f"[BATCH:{tier_name}] Budget guard stopped before upload: "
                f"spent=${spent_so_far:.4f} + est=${est_tier_cost:.4f} > max=${max_cost_usd:.4f}",
                flush=True,
            )
            return out_records, True

        in_jsonl = run_dir / f"batch_input_{tier_name}_{tag}.jsonl"
        in_stats = build_batch_jsonl_file(entries, in_jsonl)
        print(
            f"[BATCH:{tier_name}] Uploading {in_stats['line_count']} requests "
            f"({total_pages_tier} pages, {in_stats['size_bytes'] / (1024 * 1024):.2f} MiB, est=${est_tier_cost:.4f})",
            flush=True,
        )
        state_path = run_dir / f"batch_state_{tier_name}_{tag}.json"
        with httpx.Client(timeout=300.0) as client:
            input_file_name = upload_file_resumable(
                api_key,
                in_jsonl,
                display_name=f"giin_verify_{tier_name}_{tag}",
                client=client,
            )
            job = create_batch_job(
                api_key,
                model,
                input_file_name,
                display_name=f"giin_verify_{tier_name}_{tag}",
                client=client,
            )
        batch_name = str(job["name"])
        _save_json_atomic(
            state_path,
            {
                "tier": tier_name,
                "model": model,
                "thinking_level": thinking,
                "media_resolution": resolution,
                "batch_name": batch_name,
                "input_file_name": input_file_name,
                "input_jsonl": str(in_jsonl),
                "request_count": len(entries),
                "total_pages": total_pages_tier,
                "meta_by_key": meta_by_key,
            },
        )
        print(f"[BATCH:{tier_name}] Created {batch_name} (state saved: {state_path.name})", flush=True)

    last_state: Dict[str, str] = {"s": ""}

    def _on_poll(st: Dict[str, Any]) -> None:
        s = extract_batch_state(st)
        if s != last_state["s"]:
            last_state["s"] = s
            print(f"[BATCH:{tier_name}] {batch_name} state={s}", flush=True)

    with httpx.Client(timeout=300.0) as client:
        final_status = poll_batch_job(
            api_key,
            batch_name,
            client=client,
            poll_interval_sec=poll_sec,
            timeout_sec=timeout_sec,
            on_poll=_on_poll,
        )
        final_state = extract_batch_state(final_status)
        if final_state not in BATCH_SUCCEEDED_STATES:
            raise RuntimeError(
                f"Batch job {batch_name} ({tier_name}) ended with state={final_state}: "
                f"{json.dumps(final_status, ensure_ascii=False)[:600]}"
            )
        out_jsonl = run_dir / f"batch_output_{tier_name}_{tag}.jsonl"
        raw_rows = download_batch_results(api_key, final_status, output_path=out_jsonl, client=client)

    evaluated = evaluate_batch_output_rows(
        raw_rows,
        meta_by_key,
        model=model,
        tier_name=tier_name,
        thinking_level=thinking,
        media_resolution=resolution,
        prior_records_by_uid=prior_records_by_uid,
        crosscheck_promote_magnitude=crosscheck_promote_magnitude,
    )
    out_records.update(evaluated)
    passed_n = sum(1 for r in evaluated.values() if r.get("final_status") == "pass")
    tier_cost = sum(
        float((r.get("attempts") or [{}])[-1].get("cost_usd") or 0.0)
        for r in evaluated.values()
    )
    print(
        f"[BATCH:{tier_name}] Completed: evaluated={len(evaluated)}, passed={passed_n}, tier_cost=${tier_cost:.5f}",
        flush=True,
    )
    return out_records, False


def _execute_batch_api(
    *,
    targets: Sequence[Dict[str, Any]],
    base_db_path: str,
    api_key: str,
    tier1_cfg: Dict[str, Any],
    tier2_cfg: Optional[Dict[str, Any]],
    resume_jsonl: Path,
    run_dir: Path,
    tag: str,
    max_cost_usd: float,
    dpi: int,
    max_pages: int,
    temperature: Optional[float],
    pref_notes: Optional[Dict[str, Any]] = None,
    side_specific: bool = False,
    poll_sec: float = 15.0,
    timeout_sec: float = 7200.0,
    resume_batch_state: str = "",
    crosscheck_promote_magnitude: bool = True,
    tier2_dpi: int = 300,
    tier2_format: str = "png",
    tier2_crop_table: bool = False,
) -> Tuple[List[Dict[str, Any]], float, bool]:
    """Execute Tier 1 (and optional Tier 2 full-page) via Gemini Batch API (50% OFF)."""
    resume_jsonl.parent.mkdir(parents=True, exist_ok=True)
    cached = _load_resume_jsonl(resume_jsonl)
    results: Dict[int, Dict[str, Any]] = {
        int(t["report_uid"]): cached[int(t["report_uid"])]
        for t in targets
        if int(t["report_uid"]) in cached
    }
    target_by_uid = {int(t["report_uid"]): t for t in targets}
    spent_usd = sum(float(r.get("total_cost_usd") or 0.0) for r in results.values())
    budget_stopped = False

    resume_path = Path(resume_batch_state) if resume_batch_state else None
    resume_tier = ""
    if resume_path is not None and resume_path.is_file():
        resume_tier = str(json.loads(resume_path.read_text(encoding="utf-8")).get("tier") or "tier1")

    pending_t1 = [t for t in targets if int(t["report_uid"]) not in results]
    if resume_tier == "tier1" or (pending_t1 and spent_usd < max_cost_usd and resume_tier != "tier2"):
        t1_recs, stopped_t1 = _run_one_batch_tier(
            tier_name="tier1",
            cfg=tier1_cfg,
            targets=pending_t1,
            base_db_path=base_db_path,
            api_key=api_key,
            run_dir=run_dir,
            tag=tag,
            max_cost_usd=max_cost_usd,
            spent_so_far=spent_usd,
            dpi=dpi,
            max_pages=max_pages,
            temperature=temperature,
            pref_notes=pref_notes,
            side_specific=side_specific,
            poll_sec=poll_sec,
            timeout_sec=timeout_sec,
            resume_state_path=(resume_path if resume_tier == "tier1" else None),
        )
        if t1_recs:
            _append_records_jsonl(resume_jsonl, list(t1_recs.values()))
            results.update(t1_recs)
            spent_usd = sum(float(r.get("total_cost_usd") or 0.0) for r in results.values())
        budget_stopped = budget_stopped or stopped_t1
    elif pending_t1 and spent_usd >= max_cost_usd:
        budget_stopped = True

    if tier2_cfg is not None and not budget_stopped:
        t2_targets = [
            target_by_uid[uid]
            for uid, rec in results.items()
            if uid in target_by_uid
            and rec.get("final_status") != "pass"
            and not _is_non_billable_guard(rec)
            and not should_skip_tier2_for_guard(
                str(rec.get("final_status") or ""),
                rec.get("guard_errors") or (),
                rec.get("guard_types"),
            )
            and not _has_tier_attempt(rec, "tier2")
        ]
        if resume_tier == "tier2" or t2_targets:
            t2_recs, stopped_t2 = _run_one_batch_tier(
                tier_name="tier2",
                cfg=tier2_cfg,
                targets=t2_targets,
                base_db_path=base_db_path,
                api_key=api_key,
                run_dir=run_dir,
                tag=tag,
                max_cost_usd=max_cost_usd,
                spent_so_far=spent_usd,
                dpi=tier2_dpi,
                max_pages=max_pages,
                temperature=temperature,
                pref_notes=pref_notes,
                side_specific=False,  # Always escalate on FULL summary pages for safety.
                poll_sec=poll_sec,
                timeout_sec=timeout_sec,
                prior_records_by_uid=results,
                resume_state_path=(resume_path if resume_tier == "tier2" else None),
                crosscheck_promote_magnitude=crosscheck_promote_magnitude,
                image_format=tier2_format,
                crop_table=tier2_crop_table,
            )
            if t2_recs:
                _append_records_jsonl(resume_jsonl, list(t2_recs.values()))
                results.update(t2_recs)
                spent_usd = sum(float(r.get("total_cost_usd") or 0.0) for r in results.values())
            budget_stopped = budget_stopped or stopped_t2

    ordered = [results[int(t["report_uid"])] for t in targets if int(t["report_uid"]) in results]
    return ordered, round(spent_usd, 6), budget_stopped


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Gemini API summary verifier (Muse check automation).")
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--verified-json", default=DEFAULT_VERIFIED_JSON)
    parser.add_argument("--env-file", default="")
    parser.add_argument("--uids", default="")
    parser.add_argument("--diet-related-only", action="store_true")
    parser.add_argument("--fund-management-only", action="store_true")
    parser.add_argument("--org-category", default=None, help="Filter organizations by MECE org_category (e.g. 政党の支部)")
    parser.add_argument("--min-diff", type=int, default=1)
    parser.add_argument("--max-diff", type=int, default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--exclude-verified", action="store_true", default=True)
    parser.add_argument("--include-verified", action="store_false", dest="exclude_verified")
    parser.add_argument("--backend", choices=["api", "cli"], default="api", help="Verification backend: 'api' (Gemini REST/Batch API, default) or 'cli' (Gemini CLI with Google OAuth)")
    parser.add_argument("--cli-bin", default="", help="Explicit path to gemini CLI executable (auto-detected if omitted)")
    parser.add_argument("--cli-tier1-model", default="", help="Model name passed to 'gemini -m' on Tier 1 in CLI mode (empty = CLI default)")
    parser.add_argument("--cli-tier2-model", default="", help="Model name passed to 'gemini -m' on Tier 2 in CLI mode (empty = CLI default)")
    parser.add_argument("--max-cli-requests", type=int, default=50, help="Maximum reports to process per run in --backend cli mode (default 50)")
    parser.add_argument("--cli-interval-sec", type=float, default=2.0, help="Minimum interval seconds between CLI requests (default 2.0)")
    parser.add_argument("--cli-timeout-sec", type=float, default=180.0, help="Per-invocation timeout seconds for Gemini CLI subprocess (default 180)")
    parser.add_argument("--cli-allow-api-key", action="store_true", help="Do NOT strip GEMINI_API_KEY/GOOGLE_API_KEY from Gemini CLI subprocess env")
    parser.add_argument("--tier1-model", default=DEFAULT_TIER1_MODEL)
    parser.add_argument("--tier1-thinking", default=DEFAULT_TIER1_THINKING)
    parser.add_argument("--tier1-resolution", default=DEFAULT_TIER1_RESOLUTION)
    parser.add_argument("--tier2-model", default=DEFAULT_TIER2_MODEL)
    parser.add_argument("--tier2-thinking", default=DEFAULT_TIER2_THINKING)
    parser.add_argument("--tier2-resolution", default=DEFAULT_TIER2_RESOLUTION)
    parser.add_argument("--no-tier2", action="store_true")
    parser.add_argument("--no-crosscheck-promote-magnitude", action="store_false", dest="crosscheck_promote_magnitude", default=True, help="Disable Option-A Tier1==Tier2 auto-promotion for pure magnitude_ratio guard")
    parser.add_argument("--side-specific", action="store_true", help="Omit already-matched side pages on Tier 1 (full pages on Tier 2)")
    parser.add_argument("--batch", action="store_true", help="Use Gemini Batch API (50%% cost discount)")
    parser.add_argument("--batch-poll-sec", type=float, default=15.0)
    parser.add_argument("--batch-timeout-sec", type=float, default=7200.0)
    parser.add_argument("--resume-batch-state", default="", help="Resume polling an already-submitted Batch state JSON")
    parser.add_argument("--temperature", type=float, default=None, help="Omitted by default (Gemini 3/4 convention)")
    parser.add_argument("--dpi", type=int, default=160)
    parser.add_argument("--tier2-dpi", type=int, default=300, help="Higher DPI for Tier 2 escalation (default 300)")
    parser.add_argument("--tier2-format", choices=["png", "jpeg"], default="png", help="Image format for Tier 2 escalation")
    parser.add_argument("--tier2-crop-table", action="store_true", help="Tight-crop outer whitespace on Tier 2 images")
    parser.add_argument("--max-pages", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=None, help="Worker concurrency (default: 4 for api, 1 for cli)")
    parser.add_argument("--max-cost-usd", type=float, default=1.00)
    parser.add_argument("--resume-jsonl", default="")
    parser.add_argument("--estimate-only", action="store_true", help="Default dry-run mode (no API calls)")
    parser.add_argument("--execute", action="store_true", help="Actually call Gemini API")
    parser.add_argument("--pilot-benchmark", action="store_true")
    parser.add_argument("--pilot-n", type=int, default=30)
    parser.add_argument("--pilot-configs", default="A,B,C")
    parser.add_argument("--apply-verified-json", action="store_true")
    parser.add_argument("--fallback-muse", action="store_true")
    parser.add_argument("--to-muse-sheet", action="store_true")
    parser.add_argument("--spreadsheet-id", default=DEFAULT_SPREADSHEET_ID)
    parser.add_argument("--sheet", default=DEFAULT_SHEET_NAME)
    parser.add_argument("--service-account-json", default=None)
    parser.add_argument("--pref-notes-path", default=str(DEFAULT_PREF_NOTES_PATH))
    parser.add_argument("--sync-pref-notes", action="store_true", help="Refresh prefecture_format_notes.json from Muse Description tab")
    args = parser.parse_args(argv)

    if args.sync_pref_notes:
        synced = sync_prefecture_format_notes_from_sheet(
            spreadsheet_id=args.spreadsheet_id,
            output_path=Path(args.pref_notes_path),
            service_account_json=args.service_account_json,
        )
        print(json.dumps({
            "mode": "sync_pref_notes",
            "output_path": str(args.pref_notes_path),
            "total_entries": synced["total_entries"],
            "prefecture_count": synced["prefecture_count"],
        }, ensure_ascii=False, indent=2))
        return 0

    if args.backend == "cli" and args.batch:
        raise RuntimeError(
            "[FAIL-FAST] --backend cli cannot be combined with --batch "
            "(Batch API is only supported on --backend api)."
        )
    if args.backend == "cli" and args.pilot_benchmark:
        raise RuntimeError(
            "[FAIL-FAST] --backend cli cannot be combined with --pilot-benchmark "
            "(use --backend api for pilot benchmarks)."
        )
    effective_concurrency = (
        int(args.concurrency)
        if args.concurrency is not None
        else (1 if args.backend == "cli" else 4)
    )

    pref_notes = load_prefecture_format_notes(Path(args.pref_notes_path))
    run_dir = get_private_data_dir() / "gemini_verify"
    tag = datetime.now(JST).strftime("%Y%m%d_%H%M%S")
    pconn = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0)
    bconn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    verified_path = Path(args.verified_json)

    try:
        if args.pilot_benchmark:
            targets = stratified_select_pilot_targets(verified_path, pconn, bconn, n=int(args.pilot_n))
            cfg_keys = [k.strip().upper() for k in str(args.pilot_configs).split(",") if k.strip()]
            est_by_cfg: Dict[str, Any] = {}
            total_est = 0.0
            for ck in cfg_keys:
                cfg = PILOT_CONFIGS[ck]
                est = estimate_run_cost(
                    targets,
                    bconn,
                    tier1_model=cfg["model"],
                    tier1_thinking=cfg["thinking_level"],
                    tier1_resolution=cfg["media_resolution"],
                    tier2_model=None,
                    max_pages=args.max_pages,
                )
                est_by_cfg[ck] = est
                total_est += float(est["est_total_cost_usd"])

            if not args.execute:
                print(json.dumps({
                    "mode": "pilot_estimate_only",
                    "pilot_n": len(targets),
                    "configs": est_by_cfg,
                    "est_combined_cost_usd": round(total_est, 5),
                    "max_cost_usd": args.max_cost_usd,
                }, ensure_ascii=False, indent=2))
                return 0

            api_key, key_src = resolve_gemini_api_key(args.env_file)
            if not api_key:
                raise RuntimeError("[FAIL-FAST] GEMINI_API_KEY not found in .env.local / .env / env.")
            truth_by_uid = {int(t["report_uid"]): t["truth"] for t in targets}
            summaries: List[Dict[str, Any]] = []
            combined_spent = 0.0
            for ck in cfg_keys:
                cfg = PILOT_CONFIGS[ck]
                rem_budget = max(0.0, float(args.max_cost_usd) - combined_spent)
                jsonl_p = Path(args.resume_jsonl) if args.resume_jsonl else (run_dir / f"pilot_{ck}_{tag}.jsonl")
                recs, spent, stopped = _execute_batch(
                    targets=targets,
                    base_db_path=args.base_db,
                    api_key=api_key,
                    tier1_cfg=cfg,
                    tier2_cfg=None,
                    resume_jsonl=jsonl_p,
                    max_cost_usd=rem_budget,
                    concurrency=effective_concurrency,
                    dpi=args.dpi,
                    max_pages=args.max_pages,
                    temperature=args.temperature,
                    pref_notes=pref_notes,
                )
                combined_spent += spent
                _write_two_row_csv(jsonl_p.with_suffix(".csv"), recs)
                sm = summarize_pilot_results(ck, cfg, recs, truth_by_uid)
                sm["budget_stopped"] = stopped
                sm["csv_path"] = str(jsonl_p.with_suffix(".csv"))
                summaries.append(sm)
                if stopped:
                    break
            print(json.dumps({
                "mode": "pilot_executed",
                "api_key_source": key_src,
                "pilot_n": len(targets),
                "combined_spent_usd": round(combined_spent, 6),
                "summaries": summaries,
            }, ensure_ascii=False, indent=2))
            return 0

        targets = _select_targets(pconn, verified_path, args)
        if args.backend == "cli":
            eff_tier1_model = str(args.cli_tier1_model or "").strip() or CLI_DEFAULT_MODEL_SENTINEL
            eff_tier2_model = (
                None
                if args.no_tier2
                else (str(args.cli_tier2_model or "").strip() or CLI_DEFAULT_MODEL_SENTINEL)
            )
            est_zero_cost = not bool(args.cli_allow_api_key)
        else:
            eff_tier1_model = args.tier1_model
            eff_tier2_model = None if args.no_tier2 else args.tier2_model
            est_zero_cost = False
        tier1_cfg = {
            "model": eff_tier1_model,
            "thinking_level": args.tier1_thinking,
            "media_resolution": args.tier1_resolution,
        }
        tier2_cfg = (
            None
            if eff_tier2_model is None
            else {
                "model": eff_tier2_model,
                "thinking_level": args.tier2_thinking,
                "media_resolution": args.tier2_resolution,
            }
        )
        est = estimate_run_cost(
            targets,
            bconn,
            tier1_model=eff_tier1_model,
            tier1_thinking=args.tier1_thinking,
            tier1_resolution=args.tier1_resolution,
            tier2_model=eff_tier2_model,
            tier2_thinking=args.tier2_thinking,
            tier2_resolution=args.tier2_resolution,
            max_pages=args.max_pages,
            batch_mode=bool(args.batch),
            side_specific=bool(args.side_specific),
            zero_cost_override=est_zero_cost,
        )
        if not args.execute or args.estimate_only:
            print(json.dumps({
                "mode": "estimate_only",
                "backend": args.backend,
                "estimate": est,
                "max_cost_usd": args.max_cost_usd,
            }, ensure_ascii=False, indent=2))
            return 0

        if args.backend == "cli":
            resolved_cli_bin = resolve_gemini_cli_bin(args.cli_bin)
            api_key = ""
            if args.cli_allow_api_key:
                api_key, _ = resolve_gemini_api_key(args.env_file)
                key_src = f"cli_api_key:{resolved_cli_bin}"
            else:
                key_src = f"cli_oauth:{resolved_cli_bin}"

            def _cli_call_fn(_k: str, _m: str, _p: Dict[str, Any], client: Optional[Any] = None) -> Dict[str, Any]:
                return call_gemini_cli_generate_content(
                    _k,
                    _m,
                    _p,
                    client=client,
                    cli_bin=resolved_cli_bin,
                    timeout_sec=float(args.cli_timeout_sec),
                    allow_api_key=bool(args.cli_allow_api_key),
                )

            cli_call_fn: Callable[..., Dict[str, Any]] = _cli_call_fn
        else:
            api_key, key_src = resolve_gemini_api_key(args.env_file)
            if not api_key:
                raise RuntimeError("[FAIL-FAST] GEMINI_API_KEY not found in .env.local / .env / env.")
            cli_call_fn = call_gemini_generate_content

        stop_info: Dict[str, Any] = {"cli_stopped": False, "cli_stop_reason": ""}
        jsonl_p = Path(args.resume_jsonl) if args.resume_jsonl else (run_dir / f"verify_{tag}.jsonl")
        if args.batch:
            recs, spent, stopped = _execute_batch_api(
                targets=targets,
                base_db_path=args.base_db,
                api_key=api_key,
                tier1_cfg=tier1_cfg,
                tier2_cfg=tier2_cfg,
                resume_jsonl=jsonl_p,
                run_dir=run_dir,
                tag=tag,
                max_cost_usd=float(args.max_cost_usd),
                dpi=args.dpi,
                max_pages=args.max_pages,
                temperature=args.temperature,
                pref_notes=pref_notes,
                side_specific=bool(args.side_specific),
                poll_sec=float(args.batch_poll_sec),
                timeout_sec=float(args.batch_timeout_sec),
                resume_batch_state=str(args.resume_batch_state or ""),
                crosscheck_promote_magnitude=bool(args.crosscheck_promote_magnitude),
                tier2_dpi=int(args.tier2_dpi),
                tier2_format=str(args.tier2_format),
                tier2_crop_table=bool(args.tier2_crop_table),
            )
        else:
            recs, spent, stopped = _execute_batch(
                targets=targets,
                base_db_path=args.base_db,
                api_key=api_key,
                tier1_cfg=tier1_cfg,
                tier2_cfg=tier2_cfg,
                resume_jsonl=jsonl_p,
                max_cost_usd=float(args.max_cost_usd),
                concurrency=effective_concurrency,
                dpi=args.dpi,
                max_pages=args.max_pages,
                temperature=args.temperature,
                pref_notes=pref_notes,
                side_specific=bool(args.side_specific),
                crosscheck_promote_magnitude=bool(args.crosscheck_promote_magnitude),
                tier2_dpi=int(args.tier2_dpi),
                tier2_format=str(args.tier2_format),
                tier2_crop_table=bool(args.tier2_crop_table),
                backend=args.backend,
                call_fn=cli_call_fn,
                max_requests=(int(args.max_cli_requests) if args.backend == "cli" else 0),
                request_interval_sec=(float(args.cli_interval_sec) if args.backend == "cli" else 0.0),
                stop_info_out=stop_info,
            )
        csv_p = jsonl_p.with_suffix(".csv")
        _write_two_row_csv(csv_p, recs)

        passed = [r for r in recs if r.get("final_status") == "pass"]
        failed = [r for r in recs if r.get("final_status") != "pass"]
        applied_n = 0
        if args.apply_verified_json and passed:
            applied_n = apply_passed_to_verified_json(passed, verified_path)

        muse_fb: Dict[str, Any] = {"appended_count": 0}
        if args.fallback_muse and failed:
            muse_fb = _append_records_to_muse(
                failed,
                spreadsheet_id=args.spreadsheet_id,
                sheet_name=args.sheet,
                base_conn=bconn,
                include_values=False,
                service_account_json=args.service_account_json,
                note_prefix="[GeminiFallback]",
            )
        muse_pass: Dict[str, Any] = {"appended_count": 0}
        if args.to_muse_sheet and passed:
            muse_pass = _append_records_to_muse(
                passed,
                spreadsheet_id=args.spreadsheet_id,
                sheet_name=args.sheet,
                base_conn=bconn,
                include_values=True,
                service_account_json=args.service_account_json,
                note_prefix="[GeminiVerified]",
            )

        summary_payload: Dict[str, Any] = {
            "mode": "executed",
            "backend": args.backend,
            "api_key_source": key_src,
            "target_count": len(targets),
            "processed_count": len(recs),
            "passed_count": len(passed),
            "failed_or_guard_count": len(failed),
            "applied_to_verified_json": applied_n,
            "fallback_muse": muse_fb,
            "to_muse_sheet": muse_pass,
            "spent_usd": spent,
            "budget_stopped": stopped,
            "jsonl_path": str(jsonl_p),
            "csv_path": str(csv_p),
        }
        if args.backend == "cli" or stop_info.get("cli_stopped"):
            summary_payload["cli_stopped"] = bool(stop_info.get("cli_stopped", False))
            summary_payload["cli_stop_reason"] = str(stop_info.get("cli_stop_reason", ""))
        print(json.dumps(summary_payload, ensure_ascii=False, indent=2))
        return 0
    finally:
        pconn.close()
        bconn.close()


if __name__ == "__main__":
    raise SystemExit(main())
