# -*- coding: utf-8 -*-
"""Benchmark OpenCV `detect_table_cells()` vs `TableCenterNetFallback` on Gold Set pages (Priority 6)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.extractor import detect_table_cells, render_page_bgr  # noqa: E402
from pipeline.io_utils import configure_utf8_stdio  # noqa: E402
from pipeline.paths import get_private_data_dir  # noqa: E402


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compare OpenCV vs TableCenterNet on Gold Set pages.")
    parser.add_argument("--goldset-path", default=str(get_private_data_dir() / "goldset_r7_v1.json"))
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--with-centernet", action="store_true", help="Also run TableCenterNet (may download ONNX model)")
    args = parser.parse_args(argv)

    gs_path = Path(args.goldset_path)
    if not gs_path.is_file():
        raise FileNotFoundError(f"Gold Set manifest not found: {gs_path}")
    manifest = json.loads(gs_path.read_text(encoding="utf-8"))
    items = (manifest.get("items") or [])[: max(1, int(args.limit))]

    cn_engine = None
    if args.with_centernet:
        from pipeline.table_centernet_fallback import TableCenterNetFallback

        cn_engine = TableCenterNetFallback()

    results: List[Dict[str, Any]] = []
    for item in items:
        fp = str(item.get("file_path") or "")
        pages = item.get("page_nos") or []
        if not fp or not Path(fp).is_file() or not pages:
            continue
        pno = int(pages[0])
        img_bgr = render_page_bgr(fp, pno, dpi=int(args.dpi))
        if img_bgr is None:
            continue
        t0 = time.perf_counter()
        cv_grid = detect_table_cells(img_bgr)
        cv_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        rec: Dict[str, Any] = {
            "report_uid": int(item["report_uid"]),
            "stratum": item.get("stratum", ""),
            "page_no": pno,
            "opencv_rows": len(cv_grid),
            "opencv_cells": sum(len(r) for r in cv_grid),
            "opencv_ms": cv_ms,
        }
        if cn_engine is not None:
            t1 = time.perf_counter()
            cn_grid = cn_engine.detect_grid(img_bgr)
            cn_ms = round((time.perf_counter() - t1) * 1000.0, 1)
            rec["centernet_rows"] = len(cn_grid)
            rec["centernet_cells"] = sum(len(r) for r in cn_grid)
            rec["centernet_ms"] = cn_ms
        results.append(rec)

    summary = {
        "sampled_pages": len(results),
        "opencv_empty_pages": sum(1 for r in results if r["opencv_cells"] == 0),
        "with_centernet": bool(args.with_centernet),
        "results": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
