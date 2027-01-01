# -*- coding: utf-8 -*-
"""Priority-ordered, L0-only background OCR daemon orchestrator (Drop 230).

Strict isolation contract:
- Reads `base.db` ONLY in read-only URI mode (`?mode=ro`) during `enqueue` / `freshness-audit`.
- Writes L0 OCR results ONLY to isolated `bg_ocr_queue.db` (`skip_postprocess=True`, `base_db_path=None`).
- Zero contention with foreground `base.db`, `abr_geocode_cache.db`, Stage 4 rebuilds, or backups.
- Dynamic control (`pause` / `resume` / `throttle --workers N` / `stop`) via `bg_ocr_control.json`.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.db import (
    connect_db,
    get_priority_queue_summary,
    get_progress_summary,
    init_schema,
    register_pdf_files,
)
from pipeline.io_utils import atomic_write_json, configure_utf8_stdio, utc_now_iso
from pipeline.paths import get_default_base_db
from run_batch import run_batch
from scripts.build_r7_org_catalog import is_non_report_pdf

configure_utf8_stdio()

DEFAULT_PRIVATE_DIR = get_default_base_db().parent
DEFAULT_REPORTS_DIR = REPO_ROOT / "Reports" / "2025"


def _paths_for_dir(private_dir: Path, queue_db_override: Optional[str] = None) -> Dict[str, Path]:
    qdb = Path(queue_db_override) if queue_db_override else (private_dir / "bg_ocr_queue.db")
    return {
        "queue_db": qdb,
        "control_file": private_dir / "bg_ocr_control.json",
        "pid_file": private_dir / "bg_ocr_daemon.pid",
        "log_file": private_dir / "bg_ocr_daemon.log",
        "freshness_json": private_dir / "bg_ocr_freshness.json",
    }


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return int(code.value) == STILL_ACTIVE
            return True
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid_file(pid_file: Path) -> Optional[int]:
    if not pid_file.is_file():
        return None
    try:
        txt = pid_file.read_text(encoding="utf-8").strip()
        return int(txt) if txt.isdigit() else None
    except Exception:
        return None


def write_control_state(
    control_file: Path,
    *,
    state: Optional[str] = None,
    max_active_workers: Optional[int] = None,
) -> Dict[str, Any]:
    cur: Dict[str, Any] = {}
    if control_file.is_file():
        try:
            loaded = json.loads(control_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cur = loaded
        except Exception:
            cur = {}
    if state is not None:
        if state not in ("running", "paused", "stopping"):
            raise ValueError(f"Invalid control state: {state}")
        cur["state"] = state
    else:
        cur.setdefault("state", "running")
    if max_active_workers is not None:
        cur["max_active_workers"] = max(0, int(max_active_workers))
    cur["updated_at"] = utc_now_iso()
    atomic_write_json(str(control_file), cur)
    return cur


def select_enqueue_pdfs(
    base_db: Path,
    reports_dir: Path,
    *,
    fiscal_year: str = "R7",
    pref_code: Optional[str] = None,
    categories: Optional[Sequence[str]] = None,
    pdf_list: Optional[Sequence[str]] = None,
    exclude_names: Optional[Set[str]] = None,
    limit: int = 0,
    soumu_p7_only: bool = False,
) -> Dict[str, Any]:
    """Strictly select genuine undigitized R7 disk PDFs, excluding detached R6/non-R7/inactive files."""
    if not base_db.is_file():
        raise FileNotFoundError(f"base.db not found: {base_db}")
    if not reports_dir.is_dir():
        raise FileNotFoundError(f"Reports directory not found: {reports_dir}")

    exclude_set = {Path(x).name for x in (exclude_names or set()) if x}
    cbase = sqlite3.connect(f"file:{base_db.resolve()}?mode=ro", uri=True, timeout=30.0)
    cbase.row_factory = sqlite3.Row
    try:
        # 1. Detached / non-R7 / inactive filenames MUST NEVER be re-enqueued into R7 queue.
        detached_fns: Set[str] = {
            os.path.basename(str(r[0]))
            for r in cbase.execute(
                """
                SELECT pf.file_path
                  FROM pdf_files pf
                  JOIN base_reports br ON br.report_uid = pf.report_uid
                 WHERE br.fiscal_year != ? OR COALESCE(br.is_active, 1) = 0
                """,
                (fiscal_year,),
            ).fetchall()
            if r[0]
        }
        # 2. Already-synced active R7 filenames in base.db.
        active_fns: Set[str] = {
            os.path.basename(str(r[0]))
            for r in cbase.execute(
                """
                SELECT pf.file_path
                  FROM pdf_files pf
                  JOIN base_reports br ON br.report_uid = pf.report_uid
                 WHERE br.fiscal_year = ? AND COALESCE(br.is_active, 1) = 1
                """,
                (fiscal_year,),
            ).fetchall()
            if r[0]
        }
        # 3. Non-undigitized sample_pdf_names in catalog.
        blocked_cat_fns: Set[str] = {
            str(r[0]).strip()
            for r in cbase.execute(
                """
                SELECT sample_pdf_name
                  FROM r7_org_catalog
                 WHERE fiscal_year = ?
                   AND status IN ('non_report', 'zero_excluded', 'digitized')
                   AND sample_pdf_name IS NOT NULL AND sample_pdf_name != ''
                """,
                (fiscal_year,),
            ).fetchall()
            if r[0]
        }

        if pdf_list is not None:
            raw_candidates: List[Tuple[str, str]] = []
            for p in pdf_list:
                pp = Path(p)
                raw_candidates.append((str(pp), pp.name))
        else:
            where = ["fiscal_year = ?", "status = 'undigitized'"]
            params: List[Any] = [fiscal_year]
            if soumu_p7_only:
                where.append("pref_code = '00'")
                where.append("org_category = 'その他の政治団体'")
                where.append("COALESCE(is_fund_management_org, 0) = 0")
                where.append("COALESCE(is_diet_member_related_org, 0) = 0")
            elif pref_code:
                where.append("pref_code = ?")
                params.append(str(pref_code).zfill(2))
            if categories:
                ph = ",".join("?" for _ in categories)
                where.append(f"org_category IN ({ph})")
                params.extend(list(categories))
            rows = cbase.execute(
                f"""
                SELECT pref_code, org_category, official_org_name, sample_pdf_name
                  FROM r7_org_catalog
                 WHERE {' AND '.join(where)}
                 ORDER BY pref_code ASC, org_category ASC, org_key ASC
                """,
                tuple(params),
            ).fetchall()
            raw_candidates = [
                (str(reports_dir / str(r["sample_pdf_name"])), str(r["sample_pdf_name"]))
                for r in rows
                if r["sample_pdf_name"] and str(r["sample_pdf_name"]).strip()
            ]
    finally:
        cbase.close()

    # Fast filename index of Reports/2025 when needed
    disk_exists_cache: Dict[str, Optional[Path]] = {}
    selected: List[str] = []
    seen_fn: Set[str] = set()
    skipped_detached = 0
    skipped_active = 0
    skipped_blocked_cat = 0
    skipped_non_report = 0
    skipped_excluded = 0
    skipped_missing = 0

    for fp_str, fn in raw_candidates:
        if fn in seen_fn:
            continue
        seen_fn.add(fn)
        if fn in exclude_set:
            skipped_excluded += 1
            continue
        if fn in detached_fns:
            skipped_detached += 1
            continue
        if fn in active_fns:
            skipped_active += 1
            continue
        if fn in blocked_cat_fns:
            skipped_blocked_cat += 1
            continue
        if is_non_report_pdf(fn):
            skipped_non_report += 1
            continue
        cand = Path(fp_str)
        if not cand.is_file():
            if not disk_exists_cache:
                for p in reports_dir.rglob("*.pdf"):
                    disk_exists_cache.setdefault(p.name, p)
            alt = disk_exists_cache.get(fn)
            if alt is None or not alt.is_file():
                skipped_missing += 1
                continue
            cand = alt
        selected.append(str(cand.resolve()))
        if limit > 0 and len(selected) >= limit:
            break

    return {
        "selected": selected,
        "counts": {
            "candidates": len(raw_candidates),
            "selected": len(selected),
            "skipped_detached_r6_or_inactive": skipped_detached,
            "skipped_already_active_r7": skipped_active,
            "skipped_blocked_catalog_status": skipped_blocked_cat,
            "skipped_non_report": skipped_non_report,
            "skipped_explicit_exclude": skipped_excluded,
            "skipped_missing_on_disk": skipped_missing,
        },
    }


def _load_list_file(path: Path) -> List[str]:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        obj = json.loads(text)
        items = obj["pdfs"] if isinstance(obj, dict) and "pdfs" in obj else obj
        return [str(x["file_path"] if isinstance(x, dict) else x).strip() for x in items if x]
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def cmd_enqueue(args: argparse.Namespace) -> int:
    paths = _paths_for_dir(Path(args.private_dir), args.queue_db)
    pdf_list = _load_list_file(Path(args.pdf_list)) if args.pdf_list else None
    exclude_set: Set[str] = set(_load_list_file(Path(args.exclude_list))) if args.exclude_list else set()
    if args.exclude_name:
        exclude_set.update(args.exclude_name)

    cats = [c.strip() for c in args.categories.split(",") if c.strip()] if args.categories else None
    soumu_p7_only = args.wave == "p7_soumu" and not args.pdf_list and not args.pref and not cats

    sel = select_enqueue_pdfs(
        Path(args.base_db),
        Path(args.reports_dir),
        fiscal_year=args.fiscal_year,
        pref_code=args.pref,
        categories=cats,
        pdf_list=pdf_list,
        exclude_names=exclude_set,
        limit=int(args.limit or 0),
        soumu_p7_only=soumu_p7_only,
    )
    out: Dict[str, Any] = {
        "mode": "execute" if args.execute else "dry_run",
        "wave_tag": args.wave,
        "priority_rank": int(args.priority),
        "queue_db": str(paths["queue_db"]),
        **sel["counts"],
    }
    if args.execute and sel["selected"]:
        qconn = connect_db(str(paths["queue_db"]), timeout=30.0)
        try:
            init_schema(qconn)
            reg_files, new_jobs = register_pdf_files(
                qconn,
                pdf_paths=sel["selected"],
                chunk_size=50,
                preserve_order=True,
                priority_rank=int(args.priority),
                wave_tag=str(args.wave),
            )
            out["registered_files"] = reg_files
            out["new_page_jobs"] = new_jobs
            out["queue_summary"] = get_priority_queue_summary(qconn)
        finally:
            qconn.close()
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    paths = _paths_for_dir(Path(args.private_dir), args.queue_db)
    paths["queue_db"].parent.mkdir(parents=True, exist_ok=True)

    existing_pid = read_pid_file(paths["pid_file"])
    if existing_pid is not None and existing_pid != os.getpid() and is_pid_alive(existing_pid):
        print(f"[REFUSED] Daemon already running with PID={existing_pid} ({paths['pid_file']})", flush=True)
        return 1

    if not args.foreground:
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "start",
            "--foreground",
            "--private-dir", str(args.private_dir),
            "--queue-db", str(paths["queue_db"]),
            "--max-workers", str(args.max_workers),
            "--active-workers", str(args.active_workers),
            "--device", str(args.device),
            "--dpi", str(args.dpi),
            "--idle-poll-sec", str(args.idle_poll_sec),
        ]
        if args.no_son2_zero_skip:
            cmd.append("--no-son2-zero-skip")
        if args.no_low_priority:
            cmd.append("--no-low-priority")
        if args.exit_when_empty:
            cmd.append("--exit-when-empty")
        if args.retry_errors:
            cmd.append("--retry-errors")

        log_fp = open(paths["log_file"], "a", encoding="utf-8", buffering=1)
        creationflags = 0
        if sys.platform == "win32":
            creationflags = (
                getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=log_fp,
            stderr=log_fp,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=(sys.platform != "win32"),
        )
        log_fp.close()
        write_control_state(
            paths["control_file"],
            state="running",
            max_active_workers=int(args.active_workers),
        )
        # Wait briefly for child to write its real PID (Windows venv python.exe stub spawns a child PID).
        real_pid = proc.pid
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            cpid = read_pid_file(paths["pid_file"])
            if cpid is not None and is_pid_alive(cpid):
                real_pid = cpid
                break
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        print(
            json.dumps(
                {
                    "started": proc.poll() is None or (read_pid_file(paths["pid_file"]) is not None and is_pid_alive(real_pid)),
                    "pid": real_pid,
                    "spawn_pid": proc.pid,
                    "max_workers": int(args.max_workers),
                    "active_workers": int(args.active_workers),
                    "son2_zero_skip": not bool(args.no_son2_zero_skip),
                    "low_priority": not bool(args.no_low_priority),
                    "exit_when_empty": bool(args.exit_when_empty),
                    "queue_db": str(paths["queue_db"]),
                    "control_file": str(paths["control_file"]),
                    "log_file": str(paths["log_file"]),
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        return 0

    # Foreground daemon body (executed inside detached child process or directly)
    paths["pid_file"].write_text(str(os.getpid()), encoding="utf-8")
    write_control_state(
        paths["control_file"],
        state="running",
        max_active_workers=int(args.active_workers),
    )
    print(
        f"[BG-OCR] start pid={os.getpid()} max_workers={args.max_workers} "
        f"active_workers={args.active_workers} queue_db={paths['queue_db']} "
        f"son2_zero_skip={not args.no_son2_zero_skip} low_priority={not args.no_low_priority}",
        flush=True,
    )
    try:
        idle_sec = 0.0 if args.exit_when_empty else float(args.idle_poll_sec)
        run_batch(
            db_path=str(paths["queue_db"]),
            workers=max(1, int(args.max_workers)),
            retry_errors=bool(args.retry_errors),
            dpi=int(args.dpi),
            ocr_engine_name="ndlocr",
            device=str(args.device),
            skip_postprocess=True,
            base_db_path=None,
            forms_mode="all",
            son2_zero_skip=not bool(args.no_son2_zero_skip),
            low_priority=not bool(args.no_low_priority),
            control_file=str(paths["control_file"]),
            idle_poll_sec=idle_sec,
            allow_display_sleep=True,
        )
        print("[BG-OCR] exited cleanly.", flush=True)
        return 0
    finally:
        cur_pid = read_pid_file(paths["pid_file"])
        if cur_pid == os.getpid():
            try:
                paths["pid_file"].unlink()
            except OSError:
                pass


def cmd_status(args: argparse.Namespace) -> int:
    paths = _paths_for_dir(Path(args.private_dir), args.queue_db)
    pid = read_pid_file(paths["pid_file"])
    alive = is_pid_alive(pid) if pid is not None else False
    ctl: Dict[str, Any] = {}
    if paths["control_file"].is_file():
        try:
            ctl = json.loads(paths["control_file"].read_text(encoding="utf-8"))
        except Exception:
            ctl = {}
    overall: Dict[str, Any] = {}
    by_wave: List[Dict[str, Any]] = []
    if paths["queue_db"].is_file():
        qconn = sqlite3.connect(f"file:{paths['queue_db'].resolve()}?mode=ro", uri=True, timeout=15.0)
        qconn.row_factory = sqlite3.Row
        try:
            overall = get_progress_summary(qconn)
            by_wave = get_priority_queue_summary(qconn)
        finally:
            qconn.close()
    out = {
        "pid": pid,
        "running": alive,
        "control": ctl,
        "queue_db": str(paths["queue_db"]),
        "overall": overall,
        "waves": by_wave,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0


def cmd_control(args: argparse.Namespace, *, state: Optional[str] = None, workers: Optional[int] = None) -> int:
    paths = _paths_for_dir(Path(args.private_dir), args.queue_db)
    updated = write_control_state(paths["control_file"], state=state, max_active_workers=workers)
    if state == "stopping" and getattr(args, "wait", False):
        pid = read_pid_file(paths["pid_file"])
        deadline = time.monotonic() + float(getattr(args, "timeout", 45.0))
        while pid and is_pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(1.0)
        updated["alive_after_wait"] = bool(pid and is_pid_alive(pid))
    print(json.dumps(updated, ensure_ascii=False, indent=2), flush=True)
    return 0


def cmd_freshness_audit(args: argparse.Namespace) -> int:
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    paths = _paths_for_dir(Path(args.private_dir), args.queue_db)
    pc = str(args.pref).zfill(2)
    sel = select_enqueue_pdfs(
        Path(args.base_db),
        Path(args.reports_dir),
        pref_code=pc,
        categories=["その他の政治団体"],
    )
    all_pdfs = sel["selected"]
    rng = random.Random(int(args.seed))
    sample_n = min(len(all_pdfs), max(1, int(args.sample)))
    chosen = rng.sample(all_pdfs, sample_n) if len(all_pdfs) > sample_n else list(all_pdfs)

    out_dir = Path(args.out_dir) if args.out_dir else (Path(args.private_dir) / "drop230_visual")
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = out_dir / f"freshness_pref_{pc}.png"

    tiles = []
    entries = []
    for i, fp in enumerate(chosen, 1):
        doc = pdfium.PdfDocument(fp)
        pages = len(doc)
        pil = doc[0].render(scale=85 / 72.0).to_pil().convert("RGB")
        doc.close()
        w, h = 420, 560
        pil.thumbnail((w, h - 40))
        tile = Image.new("RGB", (w, h), (255, 255, 255))
        tile.paste(pil, ((w - pil.width) // 2, 40))
        dr = ImageDraw.Draw(tile)
        dr.rectangle([0, 0, w, 38], fill=(30, 41, 59))
        dr.text((6, 4), f"#{i:02d} ({pages}p) {Path(fp).name[:34]}", fill=(255, 255, 255))
        tiles.append(tile)
        entries.append({"idx": i, "path": fp, "name": Path(fp).name, "pages": pages})

    cols = 4
    rows = max(1, (len(tiles) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * 420, rows * 560), (240, 240, 240))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % cols) * 420, (k // cols) * 560))
    sheet.save(sheet_path)

    ledger: Dict[str, Any] = {}
    if paths["freshness_json"].is_file():
        try:
            ledger = json.loads(paths["freshness_json"].read_text(encoding="utf-8"))
        except Exception:
            ledger = {}
    ledger[pc] = {
        "checked_at": utc_now_iso(),
        "total_candidates": len(all_pdfs),
        "sample_count": len(entries),
        "contact_sheet": str(sheet_path),
        "samples": entries,
    }
    atomic_write_json(str(paths["freshness_json"]), ledger)
    print(json.dumps(ledger[pc], ensure_ascii=False, indent=2), flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Priority-ordered L0-only background OCR daemon (Drop 230).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--private-dir", default=str(DEFAULT_PRIVATE_DIR))
        p.add_argument("--queue-db", default=None)

    pe = sub.add_parser("enqueue", help="Enqueue genuine undigitized R7 PDFs with priority.")
    _add_common(pe)
    pe.add_argument("--base-db", default=str(get_default_base_db()))
    pe.add_argument("--reports-dir", default=str(DEFAULT_REPORTS_DIR))
    pe.add_argument("--fiscal-year", default="R7")
    pe.add_argument("--wave", required=True)
    pe.add_argument("--priority", type=int, default=8)
    pe.add_argument("--pref", default=None)
    pe.add_argument("--categories", default=None)
    pe.add_argument("--pdf-list", default=None)
    pe.add_argument("--exclude-list", default=None)
    pe.add_argument("--exclude-name", action="append", default=[])
    pe.add_argument("--limit", type=int, default=0)
    pe.add_argument("--dry-run", action="store_true")
    pe.add_argument("--execute", action="store_true")

    ps = sub.add_parser("start", help="Start background L0 OCR daemon.")
    _add_common(ps)
    ps.add_argument("--max-workers", type=int, default=5)
    ps.add_argument("--active-workers", type=int, default=2)
    ps.add_argument("--device", default="auto")
    ps.add_argument("--dpi", type=int, default=300)
    ps.add_argument("--idle-poll-sec", type=float, default=15.0)
    ps.add_argument("--no-son2-zero-skip", action="store_true")
    ps.add_argument("--no-low-priority", action="store_true")
    ps.add_argument("--exit-when-empty", action="store_true")
    ps.add_argument("--retry-errors", action="store_true")
    ps.add_argument("--foreground", action="store_true")

    pst = sub.add_parser("status", help="Show daemon and per-wave progress.")
    _add_common(pst)

    pp = sub.add_parser("pause", help="Pause workers cleanly at page boundary.")
    _add_common(pp)

    pr = sub.add_parser("resume", help="Resume paused workers.")
    _add_common(pr)

    pt = sub.add_parser("throttle", help="Change active worker count dynamically.")
    _add_common(pt)
    pt.add_argument("--workers", type=int, required=True)

    pstop = sub.add_parser("stop", help="Stop daemon gracefully after current page.")
    _add_common(pstop)
    pstop.add_argument("--wait", action="store_true")
    pstop.add_argument("--timeout", type=float, default=45.0)

    pf = sub.add_parser("freshness-audit", help="Render random cover contact sheet for P8 R7 freshness check.")
    _add_common(pf)
    pf.add_argument("--base-db", default=str(get_default_base_db()))
    pf.add_argument("--reports-dir", default=str(DEFAULT_REPORTS_DIR))
    pf.add_argument("--pref", required=True)
    pf.add_argument("--sample", type=int, default=8)
    pf.add_argument("--seed", type=int, default=230)
    pf.add_argument("--out-dir", default=None)

    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "enqueue":
        if args.dry_run:
            args.execute = False
        return cmd_enqueue(args)
    if args.cmd == "start":
        return cmd_start(args)
    if args.cmd == "status":
        return cmd_status(args)
    if args.cmd == "pause":
        return cmd_control(args, state="paused")
    if args.cmd == "resume":
        return cmd_control(args, state="running")
    if args.cmd == "throttle":
        return cmd_control(args, workers=args.workers)
    if args.cmd == "stop":
        return cmd_control(args, state="stopping")
    if args.cmd == "freshness-audit":
        return cmd_freshness_audit(args)
    raise ValueError(f"Unknown command: {args.cmd}")


if __name__ == "__main__":
    raise SystemExit(main())
