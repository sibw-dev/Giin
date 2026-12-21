# -*- coding: utf-8 -*-
"""Contract tests ensuring exported political_funds_public.db satisfies FundMesh's schema contract."""

from pathlib import Path
import re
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
                indiv_eid = register_or_get_entity(
                    conn, entity_type="individual", canonical_name="契約 個人", entity_key="契約個人", pref_code="13", address="東京都港区秘密1-2-3"
                )
                conn.execute(
                    "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, is_active, created_at, updated_at) "
                    "VALUES (1, 'R7', '13', 'prefecture', 'contract_1', '契約テスト会', ?, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (1, 1, 1, 1, '2025_東京都_契約テスト会.pdf', 'hc1', 3, 'https://example.com/c1.pdf', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) "
                    "VALUES (1, 1, 1, 1, 'done', '2026-01-01T00:00:00Z'), (2, 1, 2, 2, 'done', '2026-01-01T00:00:00Z'), (3, 1, 3, 7, 'done', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, carry_over_prev, income_current_year, total_income, total_expense, carry_over_next, donation_individual) "
                    "VALUES (1, 1, 2, 2, 0, '2026-01-01T00:00:00Z', 0, 50000, 50000, 0, 50000, 50000)"
                )
                conn.execute(
                    "INSERT INTO form_07_donations(id, report_uid, file_id, job_id, page_no, row_index, donor_category, row_kind, donor_name_raw, amount, entity_id, address_raw, occupation_raw, cleaned_occupation, extracted_at) "
                    "VALUES (1, 1, 1, 3, 3, 0, '個人', 'detail', '契約 個人', 50000, ?, '東京都港区秘密1-2-3', '会社員', '会社員', '2026-01-01T00:00:00Z')",
                    (indiv_eid,),
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS r7_org_catalog (
                        fiscal_year TEXT NOT NULL, org_key TEXT NOT NULL, pref_code TEXT NOT NULL,
                        org_category TEXT NOT NULL, is_fund_management_org INTEGER NOT NULL DEFAULT 0,
                        is_diet_member_related_org INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
                        report_uid INTEGER
                    )
                    """
                )
                conn.executemany(
                    "INSERT INTO r7_org_catalog VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        ("R7", "13:D:contract_1", "13", "その他の政治団体", 0, 0, "digitized", 1),
                        ("R7", "13:U:non_report_1", "13", "その他の政治団体", 0, 0, "non_report", None),
                    ],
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

                # Value & anonymization invariants
                for (hex_val,) in pub.execute("SELECT color_hex FROM parties").fetchall():
                    self.assertRegex(str(hex_val or ""), r"^#[0-9A-Fa-f]{6}$")

                indiv_addrs = pub.execute(
                    "SELECT office_address FROM income_lines WHERE donor_type = '個人'"
                ).fetchall() + pub.execute(
                    "SELECT office_address FROM expense_lines WHERE recipient_type = '個人'"
                ).fetchall()
                self.assertGreater(len(indiv_addrs), 0)
                for (addr,) in indiv_addrs:
                    self.assertEqual(addr or "", "", "Individual office_address must be blank in public.db")

                qc_rows = pub.execute(
                    "SELECT dimension, dim_key, total_orgs, matched_orgs, adjusting_orgs, zero_excluded_orgs, undigitized_orgs "
                    "FROM quality_org_coverage"
                ).fetchall()
                self.assertGreater(len(qc_rows), 0)
                for dim, key, tot, matched, adj, zero_ex, undig in qc_rows:
                    self.assertEqual(
                        tot,
                        matched + adj + zero_ex + undig,
                        f"Coverage sum mismatch for {dim}/{key}",
                    )
                other_cat = next((r for r in qc_rows if r[0] == "category" and r[1] == "その他の政治団体"), None)
                self.assertIsNotNone(other_cat)
                # non_report row must be excluded from total_orgs (only 1 digitized org counted)
                self.assertEqual(other_cat[2], 1)
            finally:
                pub.close()


if __name__ == "__main__":
    unittest.main()
