# -*- coding: utf-8 -*-
"""Contract tests ensuring exported political_funds_public.db satisfies FundMesh's schema contract."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from pipeline.base_db import init_base_db_schema
from pipeline.core_etl import build_core
from pipeline.core_schema import init_core_schema
from pipeline.entity_id.registry import register_or_get_entity
from pipeline.exporters import export_public_db

# Mirrors FundMesh/scripts/export_from_giin.py REQUIRED_GIIN_TABLES + auxiliary tables
REQUIRED_PUBLIC_TABLES = (
    "prefectures",
    "parties",
    "organizations",
    "politicians",
    "org_politician_links",
    "org_party_links",
    "reports",
    "income_lines",
    "expense_lines",
    "entities",
    "unique_entity_redirects",
    "pdf_coverage",
    "quality_org_coverage",
)
OPTIONAL_PUBLIC_TABLES = ("dining_venues",)

REQUIRED_COLUMNS_BY_TABLE = {
    "parties": ("unique_entity_id", "party_name", "color_hex"),
    "organizations": (
        "unique_entity_id",
        "org_name",
        "org_category",
        "is_fund_management_org",
        "is_diet_member_related_org",
        "pref_code",
    ),
    "politicians": (
        "unique_entity_id",
        "diet_member_id",
        "name",
        "politician_category",
        "incumbency_status",
        "party",
    ),
    "reports": (
        "report_uid",
        "org_unique_entity_id",
        "fiscal_year",
        "income_current_year",
        "total_expense",
        "pdf_url",
    ),
    "income_lines": (
        "line_uid",
        "report_uid",
        "donor_unique_entity_id",
        "donor_type",
        "amount",
        "is_other_aggregate",
    ),
    "expense_lines": (
        "line_uid",
        "report_uid",
        "payee_unique_entity_id",
        "recipient_org_unique_entity_id",
        "recipient_type",
        "amount",
        "is_other_aggregate",
    ),
    "pdf_coverage": ("fiscal_year", "pref_code", "total_pdf_count", "digitized_pdf_count"),
    "quality_org_coverage": (
        "fiscal_year",
        "dimension",
        "dim_key",
        "total_orgs",
        "matched_orgs",
        "adjusting_orgs",
        "zero_excluded_orgs",
        "undigitized_orgs",
    ),
    "dining_venues": (
        "fiscal_year",
        "venue_id",
        "venue_name",
        "prefecture",
        "address",
        "lat",
        "lng",
        "org_count",
        "tx_count",
        "total_amount",
    ),
}

FORBIDDEN_SENSITIVE_COLUMNS = frozenset(
    {"full_address", "payer_address", "payee_address", "private_address_key", "entity_id"}
)


class _StubAddrResolver:
    last_result = None
    last_skip_reason = None

    def resolve(self, raw_addr: str):
        from pipeline.cleansing.address import ParsedAddressParts

        if "東京" in (raw_addr or ""):
            return ParsedAddressParts("東京都", "千代田区", "永田町", "1-7-1")
        return ParsedAddressParts("", "", "", raw_addr or "")


class TestPublicDbContract(unittest.TestCase):
    def test_exported_public_db_satisfies_fundmesh_schema_and_anonymization_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            pub_db = str(tdir / "public.db")
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text(
                'window.DIET_DATA = {"members": [{"id": "001", "name": "契約 太郎", "house": "衆議院", "party": "自民", "birthplace": "東京都"}]};\n',
                encoding="utf-8",
            )
            Path(member_db).write_text('{"members": []}', encoding="utf-8")
            Path(pages_csv).write_text(
                "pref_code,fiscal_year,category,status,target_url\n00,R7,政党,published,https://example.com\n",
                encoding="utf-8",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                org_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="契約テスト会", entity_key="契約テスト会", pref_code="13"
                )
                conn.execute(
                    "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, is_active, created_at, updated_at) "
                    "VALUES (1, 'R7', '13', 'prefecture', 'contract_1', '契約テスト会', ?, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (1, 1, 1, 1, '2025_東京都_契約テスト会.pdf', 'hc1', 2, 'https://example.com/c1.pdf', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) "
                    "VALUES (1, 1, 1, 1, 'done', '2026-01-01T00:00:00Z'), (2, 1, 2, 2, 'done', '2026-01-01T00:00:00Z')"
                )
                conn.commit()
                build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db,
                    address_resolver=_StubAddrResolver(),
                )
            finally:
                conn.close()

            export_public_db(base_db, pub_db)

            pub = sqlite3.connect(f"file:{pub_db}?mode=ro", uri=True)
            try:
                tables = {
                    str(r[0]) for r in pub.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                for req_t in REQUIRED_PUBLIC_TABLES:
                    self.assertIn(req_t, tables, f"Missing required public DB table: {req_t}")

                for tbl in tables:
                    cols = {str(r[1]) for r in pub.execute(f"PRAGMA table_info({tbl})").fetchall()}
                    leaked = cols & FORBIDDEN_SENSITIVE_COLUMNS
                    self.assertEqual(leaked, set(), f"Sensitive columns leaked in public.{tbl}: {leaked}")

                for tbl, req_cols in REQUIRED_COLUMNS_BY_TABLE.items():
                    if tbl in OPTIONAL_PUBLIC_TABLES and tbl not in tables:
                        continue
                    cols = {str(r[1]) for r in pub.execute(f"PRAGMA table_info({tbl})").fetchall()}
                    for rc in req_cols:
                        self.assertIn(rc, cols, f"Missing required column {tbl}.{rc}")
            finally:
                pub.close()


if __name__ == "__main__":
    unittest.main()
