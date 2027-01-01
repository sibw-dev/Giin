# -*- coding: utf-8 -*-
"""Resumable SQLite-managed batch extractor CLI for political funds PDFs."""

import argparse
import ctypes
import json
import multiprocessing
import os
from pathlib import Path
import signal
import sqlite3
import sys
import threading
import time
import traceback
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from pipeline.base_db import export_base_db_to_csv, sync_batch_db_to_base_db
from pipeline.cleansing import (
    AbrGeocoderResolver,
    AddressResolverProtocol,
    RequiredResourceUnavailableError,
)
from pipeline.cleansing.abr_geocoder import append_irregular_record
from pipeline.db import (
    claim_next_pending_job,
    commit_page_result,
    consolidate_cross_page_groups,
    connect_db,
    get_progress_summary,
    get_unenriched_completed_file_ids,
    has_active_jobs,
    init_schema,
    mark_file_enriched,
    mark_file_zero_activity_and_skip_pages,
    mark_job_error,
    recover_zombie_jobs,
    register_pdf_files,
    requeue_error_jobs,
    requeue_review_jobs,
)
from pipeline.entity_id import (
    DEFAULT_NTA_INDEX_DB_PATH,
    CorporateNumberResolverProtocol,
    LocalNtaCorporateResolver,
    sync_entity_sequences,
)
from pipeline import paths as pf_paths
from pipeline.extractor import (
    NdlOcrEngine,
    OcrEngineProtocol,
    PdfDocumentCache,
    RapidOcrEngine,
    extract_page_raw,
    is_son2_zero_activity,
)
from pipeline.ov_backend import is_dgpu_available, is_openvino_gpu_available, is_openvino_npu_available
from pipeline.postprocess import enrich_file_rows, prefetch_batch_addresses
from pipeline.validator import validate_page_rows


ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
ES_KEEP_AWAKE = ES_CONTINUOUS | ES_DISPLAY_REQUIRED  # 0x80000002 per spec


class WindowsSleepPreventer:
    """Prevent Windows automatic sleep during batch execution and restore in finally."""

    def __init__(self, *, enabled: bool = True, allow_display_sleep: bool = False) -> None:
        self._active = False
        self._enabled = bool(enabled)
        self._allow_display_sleep = bool(allow_display_sleep)

    def __enter__(self) -> "WindowsSleepPreventer":
        if self._enabled and sys.platform == "win32":
            try:
                flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if self._allow_display_sleep else ES_KEEP_AWAKE
                ctypes.windll.kernel32.SetThreadExecutionState(flags)
                self._active = True
            except Exception:
                self._active = False
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._active and sys.platform == "win32":
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except Exception:
                pass
            self._active = False


BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def _apply_windows_low_priority() -> bool:
    """Lower current process priority to BELOW_NORMAL on Windows so foreground work stays responsive."""
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetCurrentProcess()
        return bool(kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS))
    except Exception:
        return False


def _read_control_state(control_file: Optional[str]) -> Tuple[str, Optional[int]]:
    """Read (state, max_active_workers) from control JSON; tolerate missing/transient errors."""
    if not control_file:
        return "running", None
    try:
        p = Path(control_file)
        if not p.is_file():
            return "running", None
        obj = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            return "running", None
        raw_st = str(obj.get("state") or "running").strip().lower()
        state = raw_st if raw_st in ("running", "paused", "stopping") else "running"
        raw_aw = obj.get("max_active_workers")
        max_aw = int(raw_aw) if raw_aw is not None else None
        return state, max_aw
    except Exception:
        return "running", None


def _load_pdf_list_file(list_path: str) -> List[str]:
    """Load target PDF file paths from a JSON list/manifest or line-delimited text file."""
    p = Path(list_path)
    if not p.exists():
        raise FileNotFoundError(f"[FAIL-FAST] --pdf-list file not found: {list_path}")
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        obj = json.loads(text)
        if isinstance(obj, dict) and isinstance(obj.get("pdfs"), list):
            items = obj["pdfs"]
        elif isinstance(obj, list):
            items = obj
        else:
            raise ValueError(f"Unsupported JSON structure in --pdf-list: {list_path}")
        paths: List[str] = []
        for it in items:
            if isinstance(it, str) and it.strip():
                paths.append(it.strip())
            elif isinstance(it, dict):
                cand = it.get("pdf_path") or it.get("local_path") or it.get("file_path")
                if cand and str(cand).strip():
                    paths.append(str(cand).strip())
        return paths
    out: List[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            out.append(s)
    return out


def _assign_worker_devices(
    workers: int,
    requested_device: str,
    *,
    enable_dgpu: bool = False,
) -> List[Tuple[str, Optional[int]]]:
    """Return [(device_str, intra_threads), ...] for each parallel worker."""
    req = (requested_device or "auto").strip().lower()
    cpu_cnt = os.cpu_count() or 8
    cpu_threads = max(1, min(4, cpu_cnt // max(1, workers)))
    configs: List[Tuple[str, Optional[int]]] = []
    has_npu = is_openvino_npu_available() if req == "auto" else (req == "npu")
    has_gpu = is_openvino_gpu_available() if req == "auto" else (req == "gpu")
    has_dgpu = (enable_dgpu and is_dgpu_available()) if req == "auto" else (req in ("dgpu", "cuda", "dml"))

    if req in ("cpu", "npu", "gpu", "dgpu", "cuda", "dml"):
        dev_thr = cpu_threads if req == "cpu" else max(2, cpu_threads)
        return [(req, dev_thr) for _ in range(workers)]

    accel_queue: List[str] = []
    if has_npu:
        accel_queue.append("npu")
    if has_gpu:
        accel_queue.append("gpu")
    if has_dgpu and workers >= len(accel_queue) + 2:
        accel_queue.append("dgpu")

    for idx in range(workers):
        if idx < len(accel_queue):
            configs.append((accel_queue[idx], max(2, cpu_threads)))
        else:
            configs.append(("cpu", cpu_threads))
    return configs


def _process_single_job_record(
    conn: Any,
    doc_cache: PdfDocumentCache,
    engine: OcrEngineProtocol,
    job: Any,
    *,
    dpi: int,
    enable_column_constraints: bool,
    forms_mode: str,
    min_confidence: float,
    son2_zero_skip: bool,
    worker_tag: str = "",
) -> Tuple[int, bool, bool]:
    """Process one claimed page job. Returns (file_id, ok, became_zero_activity)."""
    job_id = int(job["job_id"])
    file_id = int(job["file_id"])
    page_no = int(job["page_no"])
    total_pages = int(job["total_pages"])
    file_path = str(job["file_path"])
    prefix = f"[W{worker_tag}] " if worker_tag != "" else ""

    try:
        ext_res = extract_page_raw(
            doc_cache=doc_cache,
            ocr_engine=engine,
            file_id=file_id,
            file_path=file_path,
            page_no=page_no,
            dpi=dpi,
            enable_column_constraints=enable_column_constraints,
            forms_mode=forms_mode,
        )
        final_rows, needs_review = validate_page_rows(
            raw_rows=ext_res.raw_rows,
            page_total=ext_res.page_total,
            has_red_stamp=ext_res.has_red_stamp,
            min_confidence=min_confidence,
        )
        struct_json = (
            json.dumps(ext_res.structured_data, ensure_ascii=False)
            if ext_res.structured_data is not None
            else None
        )
        saved_cnt = commit_page_result(
            conn=conn,
            job_id=job_id,
            file_id=file_id,
            page_no=page_no,
            rows=final_rows,
            needs_review=needs_review,
            detected_form_no=ext_res.detected_form_no,
            is_attachment=1 if ext_res.is_attachment else 0,
            structured_json=struct_json,
            is_skipped=1 if ext_res.is_skipped else 0,
        )
        became_zero = False
        skipped_cnt = 0
        if (
            son2_zero_skip
            and ext_res.detected_form_no == 2
            and is_son2_zero_activity(
                ext_res.structured_data,
                total_pages=total_pages,
                raw_rows=ext_res.raw_rows,
            )
        ):
            skipped_cnt = mark_file_zero_activity_and_skip_pages(conn, file_id)
            became_zero = True
        print(
            f"{prefix}[OK] job={job_id} file_id={file_id} page={page_no}/{total_pages} "
            f"src={ext_res.source_type} form={ext_res.detected_form_no} "
            f"rows={saved_cnt} review={needs_review}"
            + (f" skipped_zero={skipped_cnt}" if became_zero else (" [SKIP-FORM]" if ext_res.is_skipped else "")),
            flush=True,
        )
        return file_id, True, became_zero
    except (RequiredResourceUnavailableError, FileNotFoundError):
        raise
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        mark_job_error(conn, job_id, err_msg)
        append_irregular_record(
            {
                "stage": "ocr_page_error",
                "job_id": job_id,
                "file_id": file_id,
                "file_path": file_path,
                "page_no": page_no,
                "reason": type(exc).__name__,
                "detail": str(exc),
            }
        )
        print(
            f"{prefix}[ERR] job={job_id} file_id={file_id} page={page_no}/{total_pages}: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return file_id, False, False


def _format_eta(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _print_ocr_progress(
    conn: Any,
    initial_done: int,
    run_start_ts: float,
) -> None:
    prog = get_progress_summary(conn)
    elapsed = max(0.01, time.perf_counter() - run_start_ts)
    cur_done = int(prog["done"])
    cur_tot = max(1, int(prog["total"]))
    eff_done_session = max(0, cur_done - initial_done)
    eff_rate = eff_done_session / elapsed
    eta_s = (int(prog["pending"]) / eff_rate) if eff_rate > 0 else 0.0
    print(
        f"[PROGRESS] done={cur_done:,}/{cur_tot:,} ({cur_done * 100.0 / cur_tot:.1f}%) "
        f"pending={int(prog['pending']):,} skipped={int(prog['skipped']):,} "
        f"zero_files={int(prog['zero_activity_files']):,} rate={eff_rate:.2f} p/s "
        f"elapsed={_format_eta(elapsed)} eta={_format_eta(eta_s)}",
        flush=True,
    )


def _worker_process_main(
    worker_idx: int,
    cfg: Dict[str, Any],
    shared_counter: Any,
    shared_lock: Any,
    mp_stop_event: Any,
    result_queue: Any,
    progress_counter: Any = None,
) -> None:
    """Spawned worker loop for parallel page extraction against SQLite WAL queue."""
    from pipeline.io_utils import configure_utf8_stdio
    configure_utf8_stdio()

    w_dev = cfg["worker_device"]
    w_threads = cfg["intra_threads"]
    if cfg.get("low_priority"):
        _apply_windows_low_priority()
    if w_dev == "cpu":
        os.environ["OMP_NUM_THREADS"] = str(w_threads or 1)
        os.environ["OPENBLAS_NUM_THREADS"] = "1"

    conn = connect_db(cfg["db_path"], timeout=30.0)
    doc_cache = PdfDocumentCache()
    processed = 0
    touched: Set[int] = set()
    zero_fids: Set[int] = set()
    fatal_err: Optional[str] = None
    try:
        if cfg["ocr_engine_name"] == "rapidocr":
            engine: OcrEngineProtocol = RapidOcrEngine()
        else:
            engine = NdlOcrEngine(
                device=w_dev,
                ov_cache_dir=cfg.get("ov_cache_dir"),
                intra_threads=w_threads,
            )
            print(f"[W{worker_idx}] engine=ndlocr device={w_dev} threads={w_threads}", flush=True)

        limit = cfg.get("limit")
        son2_zero_skip = bool(cfg.get("son2_zero_skip"))
        control_file = cfg.get("control_file")
        idle_poll_sec = float(cfg.get("idle_poll_sec") or 0.0)
        while not mp_stop_event.is_set():
            if control_file:
                ctl_state, max_aw = _read_control_state(control_file)
                if ctl_state == "stopping":
                    break
                if ctl_state == "paused" or (max_aw is not None and worker_idx >= max(0, max_aw)):
                    time.sleep(2.0)
                    continue

            reserved_slot = False
            if limit is not None:
                with shared_lock:
                    if shared_counter.value >= int(limit):
                        break
                    shared_counter.value += 1
                    reserved_slot = True

            job = claim_next_pending_job(conn, prefer_son2_first=son2_zero_skip)
            if job is None:
                if reserved_slot:
                    with shared_lock:
                        shared_counter.value = max(0, shared_counter.value - 1)
                if son2_zero_skip and has_active_jobs(conn):
                    time.sleep(0.25)
                    continue
                if idle_poll_sec > 0:
                    waited = 0.0
                    should_stop = False
                    while waited < idle_poll_sec and not mp_stop_event.is_set():
                        if control_file:
                            ctl_state, _ = _read_control_state(control_file)
                            if ctl_state == "stopping":
                                should_stop = True
                                break
                        step = min(2.0, idle_poll_sec - waited)
                        time.sleep(step)
                        waited += step
                    if should_stop:
                        break
                    continue
                break

            fid, ok, became_zero = _process_single_job_record(
                conn,
                doc_cache,
                engine,
                job,
                dpi=int(cfg["dpi"]),
                enable_column_constraints=bool(cfg["enable_column_constraints"]),
                forms_mode=str(cfg["forms_mode"]),
                min_confidence=float(cfg["min_confidence"]),
                son2_zero_skip=son2_zero_skip,
                worker_tag=str(worker_idx),
            )
            if ok:
                touched.add(fid)
            if became_zero:
                zero_fids.add(fid)
            processed += 1
            if progress_counter is not None:
                should_log = False
                with shared_lock:
                    progress_counter.value += 1
                    if progress_counter.value % 50 == 0:
                        should_log = True
                if should_log:
                    _print_ocr_progress(
                        conn,
                        initial_done=int(cfg.get("initial_done", 0)),
                        run_start_ts=float(cfg.get("run_start_ts", time.perf_counter())),
                    )
    except Exception as exc:
        fatal_err = f"[W{worker_idx}] {type(exc).__name__}: {exc}\n{traceback.format_exc()}"
        mp_stop_event.set()
    finally:
        doc_cache.close()
        conn.close()
        result_queue.put((worker_idx, processed, sorted(touched), sorted(zero_fids), fatal_err))


def _select_differential_base_sync_file_ids(
    batch_conn: Any,
    base_db_path: str,
    candidate_file_ids: Set[int],
    *,
    skip_zero_activity: bool = False,
) -> List[int]:
    """Select completed report file_ids in batch.db that were touched/enriched or are missing from base.db."""
    import sqlite3 as _sqlite3

    existing_base_paths: Set[str] = set()
    if base_db_path and os.path.exists(base_db_path):
        bconn = _sqlite3.connect(f"file:{os.path.abspath(base_db_path)}?mode=ro", uri=True, timeout=30.0)
        try:
            tables = {str(r[0]) for r in bconn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "pdf_files" in tables:
                existing_base_paths = {
                    str(r[0]) for r in bconn.execute("SELECT file_path FROM pdf_files").fetchall() if r[0]
                }
        finally:
            bconn.close()

    rows = batch_conn.execute(
        """
        SELECT
            pf.file_id,
            pf.file_path,
            pf.is_zero_activity,
            COUNT(pj.job_id) AS total_cnt,
            SUM(CASE WHEN pj.status != 'done' THEN 1 ELSE 0 END) AS not_done_cnt,
            SUM(CASE WHEN pj.detected_form_no BETWEEN 1 AND 20 THEN 1 ELSE 0 END) AS form_cnt
        FROM pdf_files pf
        LEFT JOIN page_jobs pj ON pj.file_id = pf.file_id
        GROUP BY pf.file_id, pf.file_path, pf.is_zero_activity
        ORDER BY pf.file_id
        """
    ).fetchall()

    selected: List[int] = []
    for fid_raw, fpath_raw, is_z_raw, tot_cnt, not_done_cnt, form_cnt in rows:
        fid = int(fid_raw)
        fpath = str(fpath_raw or "")
        if fid not in candidate_file_ids and fpath in existing_base_paths:
            continue
        if int(tot_cnt or 0) <= 0 or int(not_done_cnt or 0) != 0:
            continue
        if skip_zero_activity and int(is_z_raw or 0) == 1:
            continue
        if int(form_cnt or 0) <= 0:
            continue
        selected.append(fid)
    return selected


def run_batch(
    pdf_dir: Optional[str] = None,
    db_path: str = "data/pdf_batch_jobs.db",
    retry_errors: bool = False,
    retry_review: bool = False,
    limit: Optional[int] = None,
    min_confidence: float = 0.65,
    dpi: int = 300,
    ocr_engine: Optional[OcrEngineProtocol] = None,
    ocr_engine_name: str = "ndlocr",
    device: str = "auto",
    ov_cache_dir: Optional[str] = None,
    enable_column_constraints: bool = True,
    skip_postprocess: bool = False,
    abr_mode: str = "rest",
    nta_index_db: Optional[str] = DEFAULT_NTA_INDEX_DB_PATH,
    address_resolver: Optional[AddressResolverProtocol] = None,
    corp_resolver: Optional[CorporateNumberResolverProtocol] = None,
    stop_event: Optional[threading.Event] = None,
    install_signal_handlers: bool = True,
    base_db_path: Optional[str] = None,
    export_base_csv_dir: Optional[str] = None,
    pdf_list: Optional[Sequence[str]] = None,
    workers: int = 1,
    forms_mode: str = "all",
    son2_zero_skip: bool = False,
    commit_batch_size: int = 50,
    full_base_sync: bool = False,
    enable_dgpu: bool = False,
    re_enrich_all: bool = False,
    low_priority: bool = False,
    control_file: Optional[str] = None,
    idle_poll_sec: float = 0.0,
    no_sleep_prevent: bool = False,
    allow_display_sleep: bool = False,
) -> Dict[str, int]:
    """Execute resumable per-page PDF extraction batch with graceful shutdown and optional multi-worker parallel OCR."""
    commit_batch_size = int(commit_batch_size)
    if commit_batch_size < 1:
        raise ValueError(f"commit_batch_size must be >= 1, got {commit_batch_size}")
    local_stop = stop_event or threading.Event()
    mp_ctx = multiprocessing.get_context("spawn")
    mp_stop = mp_ctx.Event() if (workers > 1 and ocr_engine is None) else None
    prev_sigint = None
    prev_sigterm = None

    def _handle_signal(signum, _frame):
        if not local_stop.is_set():
            print(f"\n[SIGNAL {signum}] Graceful shutdown requested. Finishing current page...", file=sys.stderr, flush=True)
            local_stop.set()
            if mp_stop is not None:
                mp_stop.set()

    if install_signal_handlers:
        prev_sigint = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, _handle_signal)
        if hasattr(signal, "SIGTERM"):
            prev_sigterm = signal.getsignal(signal.SIGTERM)
            signal.signal(signal.SIGTERM, _handle_signal)

    conn: Optional[Any] = None
    doc_cache: Optional[PdfDocumentCache] = None
    processed_in_run = 0
    touched_file_ids: Set[int] = set()
    owned_abr_resolver: Optional[AbrGeocoderResolver] = None
    owned_corp_resolver: Optional[LocalNtaCorporateResolver] = None
    active_addr_resolver: Optional[AddressResolverProtocol] = address_resolver
    active_corp_resolver: Optional[CorporateNumberResolverProtocol] = corp_resolver
    engine_for_base_db: Optional[OcrEngineProtocol] = ocr_engine

    try:
        if not skip_postprocess:
            if active_addr_resolver is None:
                owned_abr_resolver = AbrGeocoderResolver(mode=abr_mode)
                active_addr_resolver = owned_abr_resolver
            if hasattr(active_addr_resolver, "preflight_check"):
                active_addr_resolver.preflight_check()
            if active_corp_resolver is None:
                owned_corp_resolver = LocalNtaCorporateResolver(index_db_path=nta_index_db)
                active_corp_resolver = owned_corp_resolver
            if hasattr(active_corp_resolver, "preflight_check"):
                active_corp_resolver.preflight_check()

        conn = connect_db(db_path, timeout=30.0)

        with WindowsSleepPreventer(enabled=not no_sleep_prevent, allow_display_sleep=allow_display_sleep):
            if low_priority:
                _apply_windows_low_priority()
            init_schema(conn)
            zombies = recover_zombie_jobs(conn)
            if zombies:
                print(f"[RESUME] Recovered {zombies} zombie job(s) ('processing' -> 'pending').", flush=True)

            if pdf_list is not None or pdf_dir is not None:
                reg_files, new_jobs = register_pdf_files(
                    conn,
                    pdf_dir=pdf_dir if pdf_list is None else None,
                    pdf_paths=pdf_list,
                    chunk_size=commit_batch_size,
                )
                print(f"[SCAN] Registered/updated files={reg_files}, new page jobs={new_jobs}.", flush=True)
            else:
                print("[SCAN] Skipping registration (running against pre-enqueued queue DB).", flush=True)

            if retry_errors:
                re_err = requeue_error_jobs(conn)
                print(f"[REQUEUE] Re-queued {re_err} error job(s).", flush=True)
            if retry_review:
                re_rev = requeue_review_jobs(conn)
                print(f"[REQUEUE] Re-queued {re_rev} needs_review job(s).", flush=True)

            pre_prog = get_progress_summary(conn)
            initial_done = int(pre_prog.get("done", 0))
            total_jobs = int(pre_prog.get("total", 0))
            run_start_ts = time.perf_counter()
            if int(pre_prog.get("pending", 0)) == 0 and float(idle_poll_sec or 0.0) <= 0.0:
                print("[OCR] No pending page jobs; skipping worker startup.", flush=True)
            elif workers > 1 and ocr_engine is None:
                # Release parent DB write lock & run preflight model build cleanly across spawned workers
                conn.close()
                conn = None
                worker_cfgs = _assign_worker_devices(workers, device, enable_dgpu=enable_dgpu)
                shared_counter = mp_ctx.Value("i", 0)
                progress_counter = mp_ctx.Value("i", 0)
                shared_lock = mp_ctx.Lock()
                result_queue = mp_ctx.Queue()
                procs = []
                for w_idx, (w_dev, w_thr) in enumerate(worker_cfgs):
                    cfg_dict = {
                        "db_path": db_path,
                        "worker_device": w_dev,
                        "intra_threads": w_thr,
                        "ov_cache_dir": ov_cache_dir,
                        "ocr_engine_name": ocr_engine_name,
                        "dpi": dpi,
                        "enable_column_constraints": enable_column_constraints,
                        "forms_mode": forms_mode,
                        "min_confidence": min_confidence,
                        "son2_zero_skip": son2_zero_skip,
                        "limit": limit,
                        "initial_done": initial_done,
                        "total_jobs": total_jobs,
                        "run_start_ts": run_start_ts,
                        "low_priority": bool(low_priority),
                        "control_file": control_file,
                        "idle_poll_sec": float(idle_poll_sec or 0.0),
                    }
                    p = mp_ctx.Process(
                        target=_worker_process_main,
                        args=(w_idx, cfg_dict, shared_counter, shared_lock, mp_stop, result_queue, progress_counter),
                    )
                    p.start()
                    procs.append(p)

                fatal_errors: List[str] = []
                for _ in range(len(procs)):
                    _widx, w_proc_cnt, w_touched, _w_zero, w_err = result_queue.get()
                    processed_in_run += int(w_proc_cnt)
                    touched_file_ids.update(w_touched)
                    if w_err:
                        fatal_errors.append(w_err)
                for p in procs:
                    p.join()
                if fatal_errors:
                    raise RuntimeError("Worker failed:\n" + "\n".join(fatal_errors))
                conn = connect_db(db_path, timeout=30.0)
            else:
                doc_cache = PdfDocumentCache()
                if ocr_engine is not None:
                    engine: OcrEngineProtocol = ocr_engine
                elif ocr_engine_name == "rapidocr":
                    engine = RapidOcrEngine()
                else:
                    engine = NdlOcrEngine(device=device, ov_cache_dir=ov_cache_dir)
                    print(f"[OCR] engine={ocr_engine_name} device={device}", flush=True)
                engine_for_base_db = engine

                while not local_stop.is_set():
                    if limit is not None and processed_in_run >= limit:
                        print(f"[LIMIT] Reached page limit ({limit}). Stopping cleanly.", flush=True)
                        break

                    job = claim_next_pending_job(conn, prefer_son2_first=son2_zero_skip)
                    if job is None:
                        break

                    fid, ok, _became_zero = _process_single_job_record(
                        conn,
                        doc_cache,
                        engine,
                        job,
                        dpi=dpi,
                        enable_column_constraints=enable_column_constraints,
                        forms_mode=forms_mode,
                        min_confidence=min_confidence,
                        son2_zero_skip=son2_zero_skip,
                    )
                    if ok:
                        touched_file_ids.add(fid)
                    processed_in_run += 1
                    if total_jobs >= 50 and processed_in_run % 50 == 0:
                        _print_ocr_progress(conn, initial_done=initial_done, run_start_ts=run_start_ts)

            # Skip postprocess/enrich on zero-activity files when son2_zero_skip=True
            zero_file_ids: Set[int] = set()
            if son2_zero_skip:
                zero_file_ids = {
                    int(r[0]) for r in conn.execute("SELECT file_id FROM pdf_files WHERE is_zero_activity = 1").fetchall()
                }

            if not skip_postprocess:
                # Sync batch.db.entity_sequences >= base.db before L1 allocates any new entity IDs
                _seq_src_path: Optional[str] = None
                if base_db_path and Path(base_db_path).is_file():
                    _seq_src_path = str(base_db_path)
                else:
                    try:
                        _def_batch = pf_paths.get_default_batch_db()
                        _def_base = pf_paths.get_default_base_db()
                        if _def_base.is_file() and Path(db_path).resolve() == _def_batch.resolve():
                            _seq_src_path = str(_def_base)
                    except Exception:
                        _seq_src_path = None
                if _seq_src_path:
                    _base_ro = sqlite3.connect(f"file:{Path(_seq_src_path).resolve()}?mode=ro", uri=True, timeout=30.0)
                    try:
                        synced_hwm = sync_entity_sequences(_base_ro, conn)
                        conn.commit()
                        print(f"[SEQ-SYNC] batch.db synced from base.db: {synced_hwm}", flush=True)
                    finally:
                        _base_ro.close()
                unenriched_fids = set(get_unenriched_completed_file_ids(conn))
                enrich_targets = sorted((touched_file_ids | unenriched_fids) - zero_file_ids)
            else:
                enrich_targets = sorted(touched_file_ids - zero_file_ids)
            total_enrich = len(enrich_targets)
            enrich_start = time.perf_counter()
            only_unenriched = not bool(re_enrich_all)
            idx_e = 0
            for chunk_start in range(0, total_enrich, commit_batch_size):
                chunk_fids = enrich_targets[chunk_start : chunk_start + commit_batch_size]
                if not skip_postprocess:
                    prefetch_batch_addresses(
                        conn,
                        chunk_fids,
                        active_addr_resolver,
                        only_unenriched=only_unenriched,
                    )
                with conn:
                    for fid in chunk_fids:
                        idx_e += 1
                        merged_cnt = consolidate_cross_page_groups(conn, fid, auto_commit=False)
                        if merged_cnt:
                            print(f"[CONSOLIDATE] file_id={fid} unified {merged_cnt} cross-page row(s).", flush=True)
                        if not skip_postprocess:
                            try:
                                estats = enrich_file_rows(
                                    conn,
                                    fid,
                                    address_resolver=active_addr_resolver,
                                    corp_resolver=active_corp_resolver,
                                    is_private=True,
                                    only_unenriched=only_unenriched,
                                    auto_commit=False,
                                )
                            except (RequiredResourceUnavailableError, KeyboardInterrupt):
                                raise
                            except Exception as exc:
                                pf_r = conn.execute("SELECT file_path FROM pdf_files WHERE file_id = ?", (fid,)).fetchone()
                                append_irregular_record(
                                    {
                                        "stage": "enrich_file_error",
                                        "file_id": fid,
                                        "file_path": str(pf_r[0]) if pf_r and pf_r[0] else None,
                                        "reason": type(exc).__name__,
                                        "detail": str(exc),
                                    }
                                )
                                mark_file_enriched(conn, fid, auto_commit=False)
                                print(
                                    f"[WARN] Irregular data in file_id={fid} skipped & logged: {type(exc).__name__}: {exc}",
                                    file=sys.stderr,
                                    flush=True,
                                )
                                continue
                            mark_file_enriched(conn, fid, auto_commit=False)
                            el_e = max(0.01, time.perf_counter() - enrich_start)
                            eta_e = ((total_enrich - idx_e) / (idx_e / el_e)) if idx_e > 0 else 0.0
                            print(
                                f"[ENRICH] file_id={fid} ({idx_e:,}/{total_enrich:,} {idx_e * 100.0 / total_enrich:.1f}% eta={_format_eta(eta_e)}) "
                                f"rows={estats['enriched_rows']} "
                                f"ids={estats['assigned_entity_ids']} corp={estats['corporation']} "
                                f"U={estats['unidentified_corp']} D={estats['political_org']} "
                                f"P={estats['individual']} flagged={estats['flagged_rows']}",
                                flush=True,
                            )

            summary = get_progress_summary(conn)
            summary["processed_in_run"] = processed_in_run
            summary["interrupted"] = 1 if local_stop.is_set() else 0

            if base_db_path:
                if full_base_sync:
                    if engine_for_base_db is None and ocr_engine is not None:
                        engine_for_base_db = ocr_engine
                    elif engine_for_base_db is None:
                        engine_for_base_db = NdlOcrEngine(device=device, ov_cache_dir=ov_cache_dir)
                    bstats = sync_batch_db_to_base_db(
                        batch_db_path=db_path,
                        base_db_path=base_db_path,
                        ocr_engine=engine_for_base_db,
                        dpi=dpi,
                        address_resolver=active_addr_resolver,
                        forms_mode=forms_mode,
                        skip_zero_activity=son2_zero_skip,
                        commit_batch_size=commit_batch_size,
                        allow_pdf_fallback=bool(engine_for_base_db is not None),
                    )
                else:
                    candidate_sync_fids = set(touched_file_ids) | set(enrich_targets)
                    diff_fids = _select_differential_base_sync_file_ids(
                        conn,
                        base_db_path,
                        candidate_sync_fids,
                        skip_zero_activity=son2_zero_skip,
                    )
                    if diff_fids:
                        bstats = sync_batch_db_to_base_db(
                            batch_db_path=db_path,
                            base_db_path=base_db_path,
                            ocr_engine=ocr_engine,
                            dpi=dpi,
                            address_resolver=active_addr_resolver,
                            forms_mode=forms_mode,
                            skip_zero_activity=son2_zero_skip,
                            commit_batch_size=commit_batch_size,
                            only_file_ids=diff_fids,
                            allow_pdf_fallback=bool(ocr_engine is not None),
                        )
                    else:
                        bstats = {
                            "reports": 0,
                            "files": 0,
                            "fixed_forms": 0,
                            "detail_rows": 0,
                            "skipped_zero_files": 0,
                        }
                summary["base_db_reports"] = bstats.get("reports", 0)
                summary["base_db_fixed_forms"] = bstats.get("fixed_forms", 0)
                summary["base_db_detail_rows"] = bstats.get("detail_rows", 0)
                print(
                    f"[BASE_DB] path={base_db_path} reports={bstats['reports']} "
                    f"fixed_forms={bstats['fixed_forms']} detail_rows={bstats['detail_rows']} "
                    f"skipped_zero={bstats.get('skipped_zero_files', 0)}",
                    flush=True,
                )
                if export_base_csv_dir:
                    exported_csvs = export_base_db_to_csv(base_db_path, export_base_csv_dir)
                    summary["base_csv_count"] = len(exported_csvs)
                    print(
                        f"[BASE_CSV] dir={export_base_csv_dir} exported_files={len(exported_csvs)}",
                        flush=True,
                    )

            print(
                f"[SUMMARY] files={summary['files']} total={summary['total']} "
                f"done={summary['done']} pending={summary['pending']} "
                f"skipped={summary.get('skipped', 0)} error={summary['error']} "
                f"needs_review={summary['needs_review']} extracted_rows={summary['extracted_rows']} "
                f"processed_now={processed_in_run}",
                flush=True,
            )
            return summary
    finally:
        if owned_abr_resolver is not None:
            owned_abr_resolver.close()
        if owned_corp_resolver is not None:
            owned_corp_resolver.close()
        if doc_cache is not None:
            doc_cache.close()
        if conn is not None:
            conn.close()
        if install_signal_handlers:
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)
            if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, prev_sigterm)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Resumable SQLite-managed batch extractor for political funds PDFs"
    )
    parser.add_argument("--pdf-dir", default=None, help="Directory containing PDF files")
    parser.add_argument("--pdf-list", default=None, help="JSON or text file listing target PDF paths")
    parser.add_argument("--db-path", default="data/pdf_batch_jobs.db", help="SQLite job/output DB path")
    parser.add_argument("--workers", type=int, default=1, help="Number of parallel worker processes (default: 1)")
    parser.add_argument("--retry-errors", action="store_true", help="Re-queue jobs with status='error'")
    parser.add_argument("--retry-review", action="store_true", help="Re-queue jobs with needs_review=1")
    parser.add_argument("--limit", type=int, default=None, help="Maximum pages to process in this run")
    parser.add_argument("--min-confidence", type=float, default=0.65, help="Minimum OCR confidence threshold")
    parser.add_argument("--dpi", type=int, default=300, help="Render DPI for scanned PDF pages")
    parser.add_argument("--ocr-engine", choices=["ndlocr", "rapidocr"], default="ndlocr", help="OCR engine backend")
    parser.add_argument(
        "--device",
        choices=["auto", "npu", "gpu", "dgpu", "cuda", "dml", "cpu"],
        default="auto",
        help="Inference device for ndlocr (auto uses Intel NPU + iGPU + discrete GPU hybrid when available)",
    )
    parser.add_argument(
        "--enable-dgpu",
        action="store_true",
        help="Opt-in discrete GPU (CUDA/DirectML) worker in --device auto mode (disabled by default after GT 1030 A/B)",
    )
    parser.add_argument(
        "--re-enrich-all",
        action="store_true",
        help="Re-enrich all extracted rows instead of differential unenriched counterparty rows only",
    )
    parser.add_argument(
        "--forms-mode",
        choices=["all", "fundmesh"],
        default="all",
        help="Extract all 22 forms ('all') or FundMesh 9 forms only ('fundmesh')",
    )
    parser.add_argument(
        "--son2-zero-skip",
        action="store_true",
        help="Inspect Page 2 (Son-2) first and skip Page 1 and Pages 3+ when current income == 0 and total expense == 0",
    )
    parser.add_argument("--ov-cache-dir", default=None, help="OpenVINO compiled model cache directory")
    parser.add_argument(
        "--disable-column-constraints",
        action="store_true",
        help="Disable PARSEQ column-specific vocabulary logit masking",
    )
    parser.add_argument(
        "--skip-postprocess",
        action="store_true",
        help="Skip FundMesh cleansing, ABR geocoding, and 13-digit entity ID assignment",
    )
    parser.add_argument(
        "--abr-mode",
        choices=["rest", "cli"],
        default="rest",
        help="Digital Agency ABR geocoder mode (rule-based fallback is abolished; fails fast if unreachable)",
    )
    parser.add_argument(
        "--nta-index-db",
        default=DEFAULT_NTA_INDEX_DB_PATH,
        help="Path to offline NTA 5.86M corporate number SQLite index DB",
    )
    parser.add_argument(
        "--base-db-path",
        default=None,
        help="Optional output path for the normalized 22-form Base DB SQLite file",
    )
    parser.add_argument(
        "--export-base-csv-dir",
        default=None,
        help="Optional output directory to export all Base DB tables & view as 2-row header CSVs",
    )
    parser.add_argument(
        "--commit-batch-size",
        type=int,
        default=50,
        help="Number of files/reports per SQLite commit batch (default: 50)",
    )
    parser.add_argument(
        "--full-base-sync",
        action="store_true",
        help="Re-sync all files in batch.db to base.db instead of differential sync",
    )
    parser.add_argument(
        "--low-priority",
        action="store_true",
        help="Run OCR worker processes at BELOW_NORMAL priority on Windows",
    )
    parser.add_argument(
        "--control-file",
        default=None,
        help="Optional control JSON path for dynamic pause/resume/throttle/stop",
    )
    parser.add_argument(
        "--idle-poll-sec",
        type=float,
        default=0.0,
        help="If > 0, keep workers alive polling every N seconds when queue is empty",
    )
    parser.add_argument(
        "--no-sleep-prevent",
        action="store_true",
        help="Disable Windows SetThreadExecutionState sleep prevention",
    )
    parser.add_argument(
        "--allow-display-sleep",
        action="store_true",
        help="Keep system awake without forcing display on",
    )
    args = parser.parse_args()
    if not args.pdf_dir and not args.pdf_list and float(args.idle_poll_sec or 0.0) <= 0.0:
        parser.error("Either --pdf-dir or --pdf-list must be specified (unless --idle-poll-sec > 0).")
    loaded_pdf_list = _load_pdf_list_file(args.pdf_list) if args.pdf_list else None

    summary = run_batch(
        pdf_dir=args.pdf_dir,
        pdf_list=loaded_pdf_list,
        db_path=args.db_path,
        workers=max(1, int(args.workers or 1)),
        retry_errors=args.retry_errors,
        retry_review=args.retry_review,
        limit=args.limit,
        min_confidence=args.min_confidence,
        dpi=args.dpi,
        ocr_engine_name=args.ocr_engine,
        device=args.device,
        ov_cache_dir=args.ov_cache_dir,
        enable_column_constraints=not args.disable_column_constraints,
        skip_postprocess=args.skip_postprocess,
        abr_mode=args.abr_mode,
        nta_index_db=args.nta_index_db,
        base_db_path=args.base_db_path,
        export_base_csv_dir=args.export_base_csv_dir,
        forms_mode=args.forms_mode,
        son2_zero_skip=args.son2_zero_skip,
        commit_batch_size=args.commit_batch_size,
        full_base_sync=args.full_base_sync,
        enable_dgpu=bool(args.enable_dgpu),
        re_enrich_all=args.re_enrich_all,
        low_priority=bool(args.low_priority),
        control_file=args.control_file,
        idle_poll_sec=float(args.idle_poll_sec or 0.0),
        no_sleep_prevent=bool(args.no_sleep_prevent),
        allow_display_sleep=bool(args.allow_display_sleep),
    )
    if summary.get("interrupted"):
        sys.exit(130)


if __name__ == "__main__":
    main()
