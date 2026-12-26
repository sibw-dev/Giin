# -*- coding: utf-8 -*-
"""CLI for building & evaluating the stratified R7 OCR Gold Set (Priority 1 / Drop 180).

Strictly read-only against `base.db` / `public.db` with zero paid API calls.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.io_utils import configure_utf8_stdio, safe_replace  # noqa: E402
from pipeline.ocr_goldset import (  # noqa: E402
    build_stratified_goldset,
    evaluate_predictions_against_goldset,
    extract_base_db_raw_summary_predictions,
)
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_public_db,
    get_private_data_dir,
)
from scripts.sync_muse_sheet_overrides import DEFAULT_VERIFIED_JSON  # noqa: E402


def _load_gemini_jsonl(path: Path) -> tuple[Dict[int, Optional[Dict[str, int]]], Dict[int, Dict[str, Any]]]:
    preds: Dict[int, Optional[Dict[str, int]]] = {}
    metas: Dict[int, Dict[str, Any]] = {}
    for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        obj = json.loads(ln)
        if not isinstance(obj, dict) or "report_uid" not in obj:
            continue
        uid = int(obj["report_uid"])
        nums = obj.get("parsed_nums")
        preds[uid] = nums if isinstance(nums, dict) else None
        atts = obj.get("attempts") or []
        metas[uid] = {
            "vlm_escalated": any(a.get("tier") == "tier2" for a in atts if isinstance(a, dict)),
            "total_cost_usd": float(obj.get("total_cost_usd") or 0.0),
        }
    return preds, metas


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    default_goldset = get_private_data_dir() / "goldset_r7_v1.json"

    parser = argparse.ArgumentParser(description="Build and evaluate stratified R7 OCR Gold Set.")
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--verified-json", default=DEFAULT_VERIFIED_JSON)
    parser.add_argument("--goldset-path", default=str(default_goldset))
    parser.add_argument("--n", type=int, default=240)
    parser.add_argument("--build-goldset", action="store_true")
    parser.add_argument("--eval-base-db", action="store_true")
    parser.add_argument("--eval-gemini-jsonl", default="")
    parser.add_argument("--output-report", default="")
    args = parser.parse_args(argv)

    gs_path = Path(args.goldset_path)
    output: Dict[str, Any] = {"goldset_path": str(gs_path)}

    pconn = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0)
    bconn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    try:
        if args.build_goldset or not gs_path.is_file():
            manifest = build_stratified_goldset(
                Path(args.verified_json),
                pconn,
                bconn,
                n=int(args.n),
                output_path=gs_path,
            )
            output["goldset_built"] = {
                "total_items": manifest["total_items"],
                "available_by_stratum": manifest["available_by_stratum"],
                "selected_by_stratum": manifest["selected_by_stratum"],
            }
        else:
            manifest = json.loads(gs_path.read_text(encoding="utf-8"))
            output["goldset_loaded"] = {
                "total_items": manifest["total_items"],
                "selected_by_stratum": manifest["selected_by_stratum"],
            }

        items = manifest.get("items") or []
        uids = [int(it["report_uid"]) for it in items]

        if args.eval_base_db:
            raw_preds = extract_base_db_raw_summary_predictions(bconn, uids)
            output["base_db_raw_eval"] = evaluate_predictions_against_goldset(items, raw_preds)

        if args.eval_gemini_jsonl:
            g_preds, g_metas = _load_gemini_jsonl(Path(args.eval_gemini_jsonl))
            output["gemini_jsonl_eval"] = evaluate_predictions_against_goldset(
                items,
                g_preds,
                meta_by_uid=g_metas,
            )
    finally:
        pconn.close()
        bconn.close()

    if args.output_report:
        rp = Path(args.output_report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        tmp = rp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        safe_replace(tmp, rp)

    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
