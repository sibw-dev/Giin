# -*- coding: utf-8 -*-
"""Shared offline fixtures for Data Platform unit & contract tests."""

from pathlib import Path
import sqlite3
from typing import Dict, Iterable, List, Optional

from pipeline.base_db import init_base_db_schema
from pipeline.cleansing.address import ParsedAddressParts
from pipeline.core_schema import init_core_schema


class StubAddrResolver:
    """Deterministic offline address resolver stub for unit/contract tests."""

    last_result = None
    last_skip_reason = None

    def resolve(self, compact_addr: str) -> ParsedAddressParts:
        s = compact_addr or ""
        if "東京都" in s or "東京" in s:
            return ParsedAddressParts("東京都", "千代田区", "永田町", "1-7-1")
        if "山口県" in s:
            return ParsedAddressParts("山口県", "下関市", "", s)
        return ParsedAddressParts("", "", "", s)


def create_minimal_giin_inputs(
    tmp_dir: Path,
    members: Optional[List[dict]] = None,
    pages_rows: Optional[Iterable[str]] = None,
) -> Dict[str, str]:
    """Write minimal data.js, member_name_db.json, and pages.csv fixtures under tmp_dir."""
    import json

    tmp_dir = Path(tmp_dir)
    data_js = tmp_dir / "data.js"
    member_db = tmp_dir / "member_name_db.json"
    pages_csv = tmp_dir / "pages.csv"

    eff_members = members if members is not None else [
        {"id": "001", "name": "契約 太郎", "house": "衆議院", "party": "自民", "birthplace": "東京都"}
    ]
    data_js.write_text(
        f"window.DIET_DATA = {json.dumps({'members': eff_members}, ensure_ascii=False)};\n",
        encoding="utf-8",
    )
    member_db.write_text(
        json.dumps({"members": eff_members}, ensure_ascii=False),
        encoding="utf-8",
    )
    eff_pages = list(pages_rows) if pages_rows is not None else [
        "00,R7,政党,published,https://example.com"
    ]
    pages_csv.write_text(
        "pref_code,fiscal_year,category,status,target_url\n" + "\n".join(eff_pages) + "\n",
        encoding="utf-8",
    )
    return {
        "data_js": str(data_js),
        "member_db": str(member_db),
        "pages_csv": str(pages_csv),
    }


def create_base_db_with_core_schema(db_path: str) -> sqlite3.Connection:
    """Open db_path and initialize both base DB and core SSoT schemas."""
    conn = sqlite3.connect(db_path)
    init_base_db_schema(conn)
    init_core_schema(conn)
    return conn
