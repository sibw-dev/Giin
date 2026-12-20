#!/usr/bin/env python3
"""FundMesh production deploy orchestrator supporting --no-db (assets + Worker only).

Under --no-db:
  1. Exports anonymized public static JSON tiles into a temporary staging dir
     (leaves public/data/ and migrations/seed_batches_* untouched for local dev).
  2. Runs `npm run build` (`tsc -b && vite build`).
  3. Swaps staging dir into `dist/data`.
  4. Runs `verify_public_assets.py dist/data` (Fail-Fast anonymization & size guard).
  5. Runs `npx wrangler deploy` (NO remote D1 commands or migrations).
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
import time
from typing import Dict, List, Optional

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if _stream and hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGE_DIR_NAME = ".tmp_public_data_stage"
LOCAL_DIST_BAK_NAME = ".tmp_dist_data_local_bak"


def _resolve_cmd(name: str) -> str:
    if sys.platform == "win32":
        resolved = shutil.which(f"{name}.cmd") or shutil.which(name)
    else:
        resolved = shutil.which(name)
    return resolved or name


def _handle_remove_readonly(func, path, _exc_info) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _safe_rmtree(path: str) -> None:
    if not os.path.exists(path):
        return
    for attempt in range(3):
        try:
            shutil.rmtree(path, onerror=_handle_remove_readonly)
            return
        except PermissionError:
            if attempt == 2:
                raise
            time.sleep(0.2)


def build_deploy_plan(
    *,
    no_db: bool = False,
    full_db: bool = False,
    skip_static_export: bool = False,
    dry_run: bool = False,
    giin_dir: Optional[str] = None,
    years: str = "R7",
    stage_dir: Optional[str] = None,
    base_dir: str = BASE_DIR,
) -> List[Dict[str, object]]:
    """Build an ordered list of deploy steps without executing them."""
    py_exe = sys.executable
    npm_cmd = _resolve_cmd("npm")
    npx_cmd = _resolve_cmd("npx")
    dist_data_dir = os.path.join(base_dir, "dist", "data")
    effective_stage = stage_dir or os.path.join(base_dir, STAGE_DIR_NAME)

    steps: List[Dict[str, object]] = []

    if not skip_static_export:
        export_cmd: List[str] = [
            py_exe,
            "-u",
            os.path.join(base_dir, "scripts", "export_from_giin.py"),
            "--target",
            "public",
        ]
        if no_db:
            export_cmd.extend(["--static-only", "--static-dir", effective_stage])
        else:
            if not full_db:
                export_cmd.append("--diff")
            export_cmd.extend(["--static-dir", effective_stage])
        if giin_dir:
            export_cmd.extend(["--giin-dir", giin_dir])
        if years:
            export_cmd.extend(["--years", years])
        steps.append({"name": "export_public", "cmd": export_cmd})

    steps.append({"name": "build", "cmd": [npm_cmd, "run", "build"]})

    if not skip_static_export:
        steps.append({
            "name": "swap_dist_data",
            "src": effective_stage,
            "dst": dist_data_dir,
        })

    steps.append({
        "name": "verify_public",
        "cmd": [py_exe, "-u", os.path.join(base_dir, "scripts", "verify_public_assets.py"), "dist/data"],
    })

    if not dry_run:
        steps.append({"name": "wrangler_deploy", "cmd": [npx_cmd, "wrangler", "deploy"]})
        if not no_db:
            seed_cmd = [
                py_exe,
                "-u",
                os.path.join(base_dir, "scripts", "seed_d1.py"),
                "--remote",
                "--reset" if full_db else "--diff",
            ]
            steps.append({"name": "seed_d1_remote", "cmd": seed_cmd})

    return steps


def run_deploy(args: argparse.Namespace) -> int:
    stage_dir = os.path.join(BASE_DIR, STAGE_DIR_NAME)
    dist_data_bak = os.path.join(BASE_DIR, LOCAL_DIST_BAK_NAME)
    dist_data_dir = os.path.join(BASE_DIR, "dist", "data")
    backed_up_local_dist = False
    plan = build_deploy_plan(
        no_db=args.no_db,
        full_db=args.full_db,
        skip_static_export=args.skip_static_export,
        dry_run=args.dry_run,
        giin_dir=args.giin_dir or None,
        years=args.years,
        stage_dir=stage_dir,
        base_dir=BASE_DIR,
    )

    mode = "NO-DB (Worker + Frontend + Static Assets only)" if args.no_db else (
        "FULL-DB (Reset remote D1)" if args.full_db else "DIFF-DB (Diff remote D1)"
    )
    print(f"[DEPLOY] mode={mode} dry_run={args.dry_run} skip_static_export={args.skip_static_export}", flush=True)

    try:
        if not args.skip_static_export:
            _safe_rmtree(stage_dir)
            _safe_rmtree(dist_data_bak)
            os.makedirs(stage_dir, exist_ok=True)

        for idx, step in enumerate(plan, 1):
            name = str(step["name"])
            if name == "swap_dist_data":
                src = str(step["src"])
                dst = str(step["dst"])
                print(f"[{idx}/{len(plan)}] swap_dist_data: {src} -> {dst}", flush=True)
                if not os.path.isdir(src):
                    raise FileNotFoundError(f"Staging directory missing: {src}")
                if os.path.isdir(dst):
                    _safe_rmtree(dist_data_bak)
                    shutil.move(dst, dist_data_bak)
                    backed_up_local_dist = True
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                continue

            cmd = [str(c) for c in step["cmd"]]  # type: ignore[index]
            print(f"[{idx}/{len(plan)}] {name}: {' '.join(cmd)}", flush=True)
            res = subprocess.run(cmd, cwd=BASE_DIR, check=False)
            if res.returncode != 0:
                print(f"[DEPLOY][FAILED] Step {name!r} exited with code {res.returncode}", file=sys.stderr, flush=True)
                return res.returncode

        print("[DEPLOY][OK] Completed all planned steps.", flush=True)
        return 0
    finally:
        if backed_up_local_dist and os.path.isdir(dist_data_bak):
            _safe_rmtree(dist_data_dir)
            os.makedirs(os.path.dirname(dist_data_dir), exist_ok=True)
            shutil.move(dist_data_bak, dist_data_dir)
            print(f"[DEPLOY] Restored local dist/data from {dist_data_bak}", flush=True)
        else:
            _safe_rmtree(dist_data_bak)
        _safe_rmtree(stage_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="FundMesh production deploy orchestrator.")
    parser.add_argument("--no-db", action="store_true", help="Deploy Worker + Frontend + anonymized static JSON only (skip remote D1).")
    parser.add_argument("--full-db", action="store_true", help="With DB deploy, run --reset instead of --diff on remote D1.")
    parser.add_argument("--skip-static-export", action="store_true", help="Skip re-exporting public static JSON (re-verify existing dist/data).")
    parser.add_argument("--dry-run", action="store_true", help="Export, build, and verify without running wrangler deploy or D1 seed.")
    parser.add_argument("--giin-dir", default="", help="Optional override for GIIN_DIR.")
    parser.add_argument("--years", default="R7", help="Comma-separated fiscal years (default: R7).")
    args = parser.parse_args()

    if args.no_db and args.full_db:
        print("[ERROR] --no-db and --full-db cannot be used together.", file=sys.stderr)
        return 2

    return run_deploy(args)


if __name__ == "__main__":
    raise SystemExit(main())
