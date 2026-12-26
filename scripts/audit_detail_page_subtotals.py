# -*- coding: utf-8 -*-
"""Read-only CLI auditing detail-page subtotals across forms 5/7/14/15/16 (Priority 5 / Drop 180)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
from typing import Optional, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.detail_page_auditor import (  # noqa: E402
    audit_detail_page_subtotals,
    export_mismatches_csv,
)
from pipeline.io_utils import configure_utf8_stdio  # noqa: E402
from pipeline.paths import (  # noqa: E402
    get_default_base_db,
    get_default_public_db,
    get_private_data_dir,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_stdio()
    default_csv = get_private_data_dir() / "detail_page_subtotal_mismatches.csv"

    parser = argparse.ArgumentParser(description="Audit SUM(detail+other_aggregate) vs page_subtotal.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--public-db", default=str(get_default_public_db()))
    parser.add_argument("--forms", default="", help="Comma-separated form numbers (e.g. 5,7,14,15,16)")
    parser.add_argument("--min-diff", type=int, default=1)
    parser.add_argument("--top", type=int, default=2000)
    parser.add_argument("--output-csv", default=str(default_csv))
    parser.add_argument("--no-csv", action="store_true")
    args = parser.parse_args(argv)

    form_nos = [int(x.strip()) for x in str(args.forms).split(",") if x.strip().isdigit()] or None
    bconn = sqlite3.connect(f"file:{args.base_db}?mode=ro", uri=True, timeout=30.0)
    pconn = sqlite3.connect(f"file:{args.public_db}?mode=ro", uri=True, timeout=30.0) if Path(args.public_db).is_file() else None
    try:
        res = audit_detail_page_subtotals(
            bconn,
            public_conn=pconn,
            form_nos=form_nos,
            min_diff=int(args.min_diff),
        )
    finally:
        bconn.close()
        if pconn is not None:
            pconn.close()

    mismatches = res.pop("mismatches")
    csv_written = ""
    if not args.no_csv and args.output_csv:
        rows_to_write = mismatches[: int(args.top)] if int(args.top) > 0 else mismatches
        export_mismatches_csv(rows_to_write, Path(args.output_csv))
        csv_written = str(args.output_csv)

    res["csv_path"] = csv_written
    res["top_10_mismatches"] = mismatches[:10]
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
