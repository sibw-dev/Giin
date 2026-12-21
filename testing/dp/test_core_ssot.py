# -*- coding: utf-8 -*-
"""Tests for Stage 2 SSoT: entity_clusters, build_core, exporters, and Stage 2 audits."""

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pipeline.base_db import init_base_db_schema
from pipeline.cleansing.abr_geocoder import ParsedAddressParts
from pipeline.core_etl import build_core
from pipeline.core_schema import (
    CORE_INDEX_NAMES,
    CORE_REPORTS_BREAKDOWN_COLS,
    PUBLIC_INDEX_NAMES,
    init_core_schema,
)
from pipeline.entity_id.registry import (
    merge_entities_cluster,
    register_or_get_entity,
    resolve_unique_entity_id,
    sync_clusters_from_entities,
)
from pipeline.exporters import (
    audit_ssot_and_public_db,
    compute_summary_discrepancy_metrics,
    export_data_js,
    export_donors_js,
    export_member_name_db_json,
    export_party_colors_js,
    export_public_db,
    export_summary_js,
)


class _StubAddrResolver:
    def resolve(self, compact_addr: str) -> ParsedAddressParts:
        s = compact_addr or ""
        if "東京都" in s:
            return ParsedAddressParts("東京都", "千代田区", "", s)
        if "山口県" in s:
            return ParsedAddressParts("山口県", "下関市", "", s)
        return ParsedAddressParts("", "", "", s)


class TestCoreSsot(unittest.TestCase):
    def test_entity_clusters_1hop_merge_keeps_detail_immutable(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)
            eid_org = register_or_get_entity(
                conn, entity_type="political_org", canonical_name="テスト団体", entity_key="テスト団体", pref_code="13"
            )
            eid_u1 = register_or_get_entity(
                conn, entity_type="corporation", canonical_name="株式会社テストA", entity_key="株式会社テストa", prefecture="東京都"
            )
            eid_u2 = register_or_get_entity(
                conn, entity_type="corporation", canonical_name="テストA株式会社", entity_key="テストa株式会社", prefecture="東京都"
            )
            eid_corp = register_or_get_entity(
                conn,
                entity_type="corporation",
                canonical_name="株式会社テストA",
                entity_key="株式会社テストa",
                prefecture="東京都",
                corporate_number="5010001000001",
            )
            # First-allocated U1 keeps its unique_entity_id even when corporate number resolves it!
            self.assertEqual(resolve_unique_entity_id(conn, eid_corp), eid_u1)

            conn.execute(
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, 'テスト団体', '資金管理団体', '13')",
                (eid_org,),
            )
            conn.execute(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label) VALUES (100, ?, 'R7', '令和7年')",
                (eid_org,),
            )
            conn.execute(
                """
                INSERT INTO core_income_lines(
                    line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, is_other_aggregate
                ) VALUES ('100-07-1', 100, 7, ?, '法人その他の団体', '法人その他の団体', '株式会社テストA', 100000, 0)
                """,
                (eid_u1,),
            )
            conn.execute(
                """
                INSERT INTO core_expense_lines(
                    line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, payee_entity_id, amount, is_other_aggregate
                ) VALUES ('100-15-1', 100, 15, '政治活動費', '組織活動費', 'テストA株式会社', '法人その他の団体', ?, 50000, 0)
                """,
                (eid_u2,),
            )

            # Merge U2 -> U1 via 1-hop cluster update; raw detail entity_id must stay immutable
            res_merge = merge_entities_cluster(conn, eid_u1, eid_u2, reason="manual_dedup")
            self.assertGreaterEqual(res_merge["reassigned_entities"], 1)

            raw_inc = conn.execute("SELECT donor_entity_id FROM core_income_lines WHERE line_uid='100-07-1'").fetchone()[0]
            raw_exp = conn.execute("SELECT payee_entity_id FROM core_expense_lines WHERE line_uid='100-15-1'").fetchone()[0]
            self.assertEqual(raw_inc, eid_u1)
            self.assertEqual(raw_exp, eid_u2)  # NOT rewritten

            pub_inc = conn.execute("SELECT donor_unique_entity_id FROM v_public_income_lines WHERE line_uid='100-07-1'").fetchone()[0]
            pub_exp = conn.execute("SELECT payee_unique_entity_id FROM v_public_expense_lines WHERE line_uid='100-15-1'").fetchone()[0]
            self.assertEqual(pub_inc, eid_u1)
            self.assertEqual(pub_exp, eid_u1)

            redir = conn.execute(
                "SELECT new_unique_entity_id FROM v_public_unique_entity_redirects WHERE old_unique_entity_id=?",
                (eid_u2,),
            ).fetchone()
            self.assertEqual(redir[0], eid_u1)
        finally:
            conn.close()

    def test_build_core_and_exporters_e2e_r7_only_and_zero_empty_eids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            pub_db = str(tdir / "public.db")
            donors_js = str(tdir / "donors.js")
            data_js = str(tdir / "data.js")
            member_db_js = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")

            Path(data_js).write_text(
                "window.DIET_DATA = "
                + json.dumps(
                    {
                        "members": [
                            {
                                "id": "001",
                                "name": "林 芳正",
                                "furigana": "はやし よしまさ",
                                "house": "衆議院",
                                "party": "自民",
                                "birthplace": "山口県",
                                "elections": 5,
                                "gender": "男性",
                                "profile_url": "https://example.com/001",
                            },
                            {
                                "id": "103",
                                "name": "鬼木 誠",
                                "furigana": "おにき まこと",
                                "house": "衆議院",
                                "party": "自民",
                                "birthplace": "福岡県",
                                "elections": 5,
                                "gender": "男性",
                                "profile_url": "https://example.com/103",
                            },
                            {
                                "id": "526",
                                "name": "鬼木 誠",
                                "furigana": "おにき まこと",
                                "house": "参議院",
                                "party": "立憲",
                                "birthplace": "福岡県",
                                "elections": 2,
                                "gender": "男性",
                                "profile_url": "https://example.com/526",
                            },
                        ]
                    },
                    ensure_ascii=False,
                )
                + ";\n",
                encoding="utf-8",
            )
            Path(member_db_js).write_text(
                json.dumps({"lookup_index": {}, "meta": {}}, ensure_ascii=False),
                encoding="utf-8",
            )
            Path(pages_csv).write_text(
                "都道府県,年度,区分,URL,遷移ルール,備考\n東京都,令和7年,直リンク,https://example.com/tokyo,DIRECT,\n",
                encoding="utf-8-sig",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                org_hq_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="自由民主党本部", entity_key="自由民主党本部", pref_code="00"
                )
                org_r7_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="林芳正を支える会", entity_key="林芳正を支える会", pref_code="00"
                )
                org_r6_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="旧R6テスト団体", entity_key="旧r6テスト団体", pref_code="13"
                )
                donor_eid = register_or_get_entity(
                    conn, entity_type="individual", canonical_name="山田 太郎", entity_key="山田太郎", prefecture="東京都", address_key="東京都千代田区1-1"
                )

                conn.execute(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (1, 'R7', '00', 'national', 'R7|00|自由民主党本部|regular|0', '自由民主党本部', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (org_hq_eid,),
                )
                conn.execute(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (2, 'R7', '00', 'national', 'R7|00|林芳正を支える会|regular|0', '林芳正を支える会', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (org_r7_eid,),
                )
                conn.execute(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (3, 'R6', '13', 'prefecture', 'R6|13|旧R6テスト団体|regular|0', '旧R6テスト団体', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (org_r6_eid,),
                )
                for fid, uid, path, url in (
                    (1, 1, r"D:\dev\Giin\Reports\2025\hq.pdf", "https://example.com/hq.pdf"),
                    (2, 2, r"D:\dev\Giin\Reports\2025\hayashi.pdf", "https://example.com/hayashi.pdf"),
                    (3, 3, r"D:\dev\Giin\Reports\2024\old.pdf", "https://example.com/old.pdf"),
                ):
                    conn.execute(
                        "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) VALUES (?, ?, 1, 1, ?, 'h', 1, ?, 'now')",
                        (fid, uid, path, url),
                    )
                    conn.execute(
                        "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (?, ?, 1, 1, 'done', 'now')",
                        (fid, fid),
                    )

                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_other) VALUES (1, 1, 1, 1, 0, 'now', '自由民主党本部', 1)"
                )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_diet_clause_1, diet_candidate_name) VALUES (2, 2, 2, 1, 0, 'now', '林芳正を支える会', 1, '林 芳正')"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, total_income, income_current_year, total_expense, carry_over_prev, carry_over_next) VALUES (1, 1, 1, 1, 0, 'now', 1000, 1000, 0, 0, 1000)"
                )
                conn.execute(
                    """
                    INSERT INTO form_02_summary(
                        report_uid, file_id, job_id, page_no, row_index, extracted_at,
                        total_income, income_current_year, total_expense, carry_over_prev, carry_over_next,
                        dues_amount, donation_individual, donation_corp, donation_political_org,
                        donation_anonymous, business_income_total, loan_income_total,
                        grant_income_total, other_income_total,
                        ordinary_expense_total, political_expense_total
                    ) VALUES (2, 2, 2, 1, 0, 'now', 200000, 200000, 120000, 0, 80000, 10000, 100000, 80000, 0, 0, 5000, NULL, 5000, 0, 0, 120000)
                    """
                )
                # Known donor entity_id, empty entity_id with named donor, and unnamed donor
                conn.execute(
                    "INSERT INTO form_07_donations(report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, donor_category, donor_name_raw, amount, address_raw, prefecture, entity_id) VALUES (2, 2, 2, 2, 0, 'now', 'detail', '個人', '山田 太郎', 100000, '東京都千代田区1-1', '東京都', ?)",
                    (donor_eid,),
                )
                conn.execute(
                    "INSERT INTO form_07_donations(report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, donor_category, donor_name_raw, amount, address_raw, prefecture, entity_id) VALUES (2, 2, 2, 2, 1, 'now', 'detail', '法人その他の団体', '株式会社サンプル', 80000, '東京都港区1-2', '東京都', NULL)"
                )
                conn.execute(
                    "INSERT INTO form_07_donations(report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, donor_category, donor_name_raw, amount, entity_id) VALUES (2, 2, 2, 2, 2, 'now', 'detail', '個人', '', 20000, NULL)"
                )
                # Expense with empty entity_id -> auto-allocated
                conn.execute(
                    "INSERT INTO form_15_political_expenses(report_uid, file_id, job_id, page_no, row_index, extracted_at, row_kind, item_category, purpose_raw, amount, payee_name_raw, address_raw, prefecture, entity_id) VALUES (2, 2, 2, 3, 0, 'now', 'detail', '組織活動費', '会場費', 120000, 'サンプルホテル株式会社', '東京都千代田区2-2', '東京都', NULL)"
                )
                conn.commit()

                pre_eids = {r[0] for r in conn.execute("SELECT entity_id FROM entities").fetchall()}
                stats = build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db_js,
                    overrides_dir=str(tdir / "empty_overrides"),
                    address_resolver=_StubAddrResolver(),
                    progress_every=0,
                )
                self.assertEqual(stats["reports_synced"], 2)  # R6 discarded!
                self.assertEqual(stats["hq_links"], 1)
                self.assertGreaterEqual(stats["counterparty_entities_allocated"], 2)
                self.assertEqual(stats["synthetic_unknown_aggregates"], 1)
            finally:
                conn.close()

            export_public_db(base_db, pub_db)
            summary_js = str(tdir / "summary.js")
            summary_info = export_summary_js(base_db, summary_js, fiscal_years=("R7",))
            self.assertEqual(summary_info["available_years"], ["令和7年"])
            self.assertEqual(summary_info["matched_member_count"], 1)
            self.assertEqual(summary_info["matched_org_count"], 1)
            summary_payload = json.loads(Path(summary_js).read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\r\n "))
            self.assertEqual(summary_payload["by_member_id"]["001"]["total_income"], 200000)
            self.assertEqual(summary_payload["by_member_id"]["001"]["total_expenditure"], 120000)
            self.assertEqual(summary_payload["by_member_id"]["001"]["orgs"][0]["source_url"], "https://example.com/hayashi.pdf")

            donors_info = export_donors_js(base_db, donors_js, fiscal_year="R7")
            self.assertEqual(donors_info["available_years"], ["令和7年"])
            self.assertEqual(donors_info["donor_count"], 2)

            audit = audit_ssot_and_public_db(base_db, pub_db, pre_entity_ids=pre_eids)
            self.assertEqual(audit["public_reports"], 2)
            self.assertEqual(audit["hq_links_count"], 1)

            # Party entity_id is unified with HQ org entity_id, and old HQ ID redirects 1-hop to party entity_id
            chk = sqlite3.connect(pub_db)
            hq_row = chk.execute(
                "SELECT p.unique_entity_id, o.unique_entity_id, l.is_headquarters FROM org_party_links l JOIN parties p ON p.unique_entity_id=l.party_unique_entity_id JOIN organizations o ON o.unique_entity_id=l.org_unique_entity_id WHERE o.org_name='自由民主党本部'"
            ).fetchone()
            self.assertIsNotNone(hq_row)
            self.assertEqual(hq_row[0], hq_row[1])
            self.assertEqual(hq_row[2], 1)
            hq_redir = chk.execute(
                "SELECT new_unique_entity_id, reason FROM unique_entity_redirects WHERE old_unique_entity_id=?",
                (org_hq_eid,),
            ).fetchone()
            self.assertIsNotNone(hq_redir)
            self.assertEqual(hq_redir[0], hq_row[0])
            self.assertEqual(hq_redir[1], "party_headquarters_merge")

            rep2 = chk.execute(
                "SELECT dues_amount, donation_individual, donation_corp, donation_political_org, donation_anonymous, business_income_total, loan_income_total, grant_income_total, other_income_total, ordinary_expense_total, political_expense_total FROM reports WHERE report_uid=2"
            ).fetchone()
            self.assertEqual(rep2, (10000, 100000, 80000, 0, 0, 5000, None, 5000, 0, 0, 120000))
            chk.close()

    def test_build_core_merges_multiple_hq_orgs_into_single_party_entity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            data_js = str(tdir / "data.js")
            member_db_js = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text("window.DIET_DATA = {\"members\": []};\n", encoding="utf-8")
            Path(member_db_js).write_text(json.dumps({"lookup_index": {}, "meta": {}}), encoding="utf-8")
            Path(pages_csv).write_text("都道府県,年度,区分,URL,遷移ルール,備考\n", encoding="utf-8-sig")

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                eid_inochi = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="いのちの党", entity_key="いのちの党", pref_code="00"
                )
                eid_reiwa = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="れいわ新選組", entity_key="れいわ新選組", pref_code="00"
                )
                # Insert 'いのちの党' (その他の政治団体) BEFORE 'れいわ新選組' (政党) to ensure '政党' row wins
                conn.execute(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (10, 'R7', '00', 'national', 'R7|00|いのちの党|regular|0', 'いのちの党', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (eid_inochi,),
                )
                conn.execute(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (11, 'R7', '00', 'national', 'R7|00|れいわ新選組|regular|0', 'れいわ新選組', ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    (eid_reiwa,),
                )
                for fid, uid, path in ((10, 10, "inochi.pdf"), (11, 11, "reiwa.pdf")):
                    conn.execute(
                        "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) VALUES (?, ?, 1, 1, ?, 'h', 1, 'https://example.com/' || ?, 'now')",
                        (fid, uid, path, path),
                    )
                    conn.execute(
                        "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (?, ?, 1, 1, 'done', 'now')",
                        (fid, fid),
                    )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_other) VALUES (10, 10, 10, 1, 0, 'now', 'いのちの党', 1)"
                )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_party) VALUES (11, 11, 11, 1, 0, 'now', 'れいわ新選組', 1)"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, total_income, income_current_year, total_expense, carry_over_prev, carry_over_next) VALUES (10, 10, 10, 1, 0, 'now', 0, 0, 360000, 360000, 0)"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, total_income, income_current_year, total_expense, carry_over_prev, carry_over_next) VALUES (11, 11, 11, 1, 0, 'now', 1000000, 1000000, 800000, 0, 200000)"
                )
                conn.commit()

                build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db_js,
                    overrides_dir=str(tdir / "empty_overrides"),
                    address_resolver=_StubAddrResolver(),
                    progress_every=0,
                )

                party_row = conn.execute(
                    "SELECT entity_id, party_name FROM core_parties WHERE party_name='いのち'"
                ).fetchone()
                self.assertIsNotNone(party_row)
                party_eid = party_row[0]

                org_row = conn.execute(
                    "SELECT org_name, org_category FROM core_organizations WHERE entity_id=?",
                    (party_eid,),
                ).fetchone()
                self.assertEqual(org_row, ("いのちの党", "政党"))

                rep_uids = [
                    r[0]
                    for r in conn.execute(
                        "SELECT report_uid FROM core_reports WHERE org_entity_id=? ORDER BY report_uid",
                        (party_eid,),
                    ).fetchall()
                ]
                self.assertEqual(rep_uids, [10, 11])

                for old_eid in (eid_inochi, eid_reiwa):
                    redir = conn.execute(
                        "SELECT new_unique_entity_id, reason FROM unique_entity_redirects WHERE old_unique_entity_id=?",
                        (old_eid,),
                    ).fetchone()
                    self.assertEqual(redir, (party_eid, "party_headquarters_merge"))
                # Party entity canonical_name must not be overwritten by HQ org_name
                p_ent_name = conn.execute(
                    "SELECT canonical_name FROM entities WHERE entity_id=?",
                    (party_eid,),
                ).fetchone()[0]
                self.assertEqual(p_ent_name, "いのちの党（旧・れいわ新選組）")
            finally:
                conn.close()

    def test_export_summary_js_excludes_party_hq_and_includes_prefecture(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            summary_js = str(tdir / "seijishikin_summary.js")
            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                conn.execute("INSERT INTO core_prefectures VALUES ('00', '総務省（全国）', '全国'), ('35', '山口県', '中国')")
                pol_eid = register_or_get_entity(
                    conn, entity_type="politician", canonical_name="林 芳正", entity_key="林芳正", diet_member_id="001", prefecture="山口県"
                )
                party_eid = register_or_get_entity(
                    conn, entity_type="party", canonical_name="自由民主党", entity_key="自由民主党", pref_code="00"
                )
                org_hq = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="自由民主党本部", entity_key="自由民主党本部", pref_code="00"
                )
                org_nat = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="林芳正政経会", entity_key="林芳正政経会", pref_code="00"
                )
                org_pref = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="自由民主党山口県第三選挙区支部", entity_key="自由民主党山口県第三選挙区支部", pref_code="35"
                )
                sync_clusters_from_entities(conn)
                conn.execute("INSERT INTO core_parties VALUES (?, '自民', '自由民主党', '#D32F2F')", (party_eid,))
                conn.execute(
                    "INSERT INTO core_politicians(entity_id, diet_member_id, name, house, party, pref_code) VALUES (?, '001', '林 芳正', '衆議院', '自民', '35')",
                    (pol_eid,),
                )
                conn.execute(
                    "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, '自由民主党本部', '政党', '00')",
                    (org_hq,),
                )
                conn.execute(
                    "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, '林芳正政経会', '資金管理団体', '00')",
                    (org_nat,),
                )
                conn.execute(
                    "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, '自由民主党山口県第三選挙区支部', '政党の支部', '35')",
                    (org_pref,),
                )
                conn.execute(
                    "INSERT INTO core_org_party_links(org_entity_id, party_entity_id, is_headquarters) VALUES (?, ?, 1)",
                    (org_hq, party_eid),
                )
                for org_eid in (org_hq, org_nat, org_pref):
                    conn.execute(
                        "INSERT INTO core_org_politician_links(org_entity_id, politician_entity_id, fiscal_year, is_primary) VALUES (?, ?, 'R7', 1)",
                        (org_eid, pol_eid),
                    )
                conn.execute(
                    "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year, total_expense, verified_status, pdf_url) VALUES (1, ?, 'R7', '令和7年', 99999999, 88888888, 'exact', 'https://example.com/hq.pdf')",
                    (org_hq,),
                )
                conn.execute(
                    "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year, total_expense, verified_status, pdf_url) VALUES (2, ?, 'R7', '令和7年', 1000000, 400000, 'exact', 'https://example.com/nat.pdf')",
                    (org_nat,),
                )
                conn.execute(
                    "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year, total_expense, verified_status, pdf_url) VALUES (3, ?, 'R7', '令和7年', 2500000, 1100000, 'exact', 'C:\\\\local\\\\leak.pdf')",
                    (org_pref,),
                )
                conn.commit()
            finally:
                conn.close()

            info = export_summary_js(base_db, summary_js)
            self.assertEqual(info["matched_member_count"], 1)
            self.assertEqual(info["matched_org_count"], 2)
            payload = json.loads(Path(summary_js).read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\r\n "))
            m001 = payload["by_member_id"]["001"]
            self.assertEqual(m001["org_count"], 2)
            self.assertEqual(m001["total_income"], 3500000)
            self.assertEqual(m001["total_expenditure"], 1500000)
            self.assertEqual([o["org_name"] for o in m001["orgs"]], ["林芳正政経会", "自由民主党山口県第三選挙区支部"])
            self.assertEqual(m001["orgs"][0]["source_url"], "https://example.com/nat.pdf")
            # Non-http local path in pdf_url must be sanitized to ''
            self.assertEqual(m001["orgs"][1]["source_url"], "")

    def test_export_party_colors_js_round_trip(self) -> None:
        from pipeline.domain import load_party_colors

        with tempfile.TemporaryDirectory() as td:
            out_js = str(Path(td) / "party_colors.js")
            res = export_party_colors_js(out_js)
            self.assertGreaterEqual(res["party_key_count"], 15)
            loaded_json = load_party_colors()
            loaded_js = load_party_colors(out_js)
            self.assertEqual(loaded_js, loaded_json)

    def test_ensure_core_reports_columns_non_destructive_migration(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            conn.execute(
                """
                CREATE TABLE core_reports (
                    report_uid INTEGER PRIMARY KEY,
                    org_entity_id TEXT NOT NULL,
                    fiscal_year TEXT NOT NULL,
                    fiscal_year_label TEXT NOT NULL,
                    carry_over_prev INTEGER NOT NULL DEFAULT 0,
                    income_current_year INTEGER NOT NULL DEFAULT 0,
                    total_income INTEGER NOT NULL DEFAULT 0,
                    total_expense INTEGER NOT NULL DEFAULT 0,
                    carry_over_next INTEGER NOT NULL DEFAULT 0,
                    pdf_url TEXT NOT NULL DEFAULT '',
                    local_pdf_path TEXT NOT NULL DEFAULT '',
                    source_pdf_name TEXT NOT NULL DEFAULT '',
                    org_source_pdf_name TEXT NOT NULL DEFAULT '',
                    parse_status TEXT NOT NULL DEFAULT 'parsed',
                    verified_status TEXT NOT NULL DEFAULT '',
                    page_used INTEGER,
                    parsed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    grant_expense_total INTEGER,
                    grant_expense_itemized_total INTEGER NOT NULL DEFAULT 0,
                    grant_expense_other_total INTEGER NOT NULL DEFAULT 0,
                    grant_reconcile_status TEXT,
                    expense_reconcile_status TEXT
                )
                """
            )
            conn.execute(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year) VALUES (99, 'D000000000001', 'R7', '令和7年', 5000)"
            )
            init_core_schema(conn)
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(core_reports)").fetchall()}
            for col in CORE_REPORTS_BREAKDOWN_COLS:
                self.assertIn(col, cols)
            row = conn.execute("SELECT income_current_year, dues_amount FROM core_reports WHERE report_uid=99").fetchone()
            self.assertEqual(row, (5000, None))
        finally:
            conn.close()

    def test_diet_members_base_db_ssot_and_exports_without_external_files(self) -> None:
        from giin import member_name_db as mndb
        from pipeline.diet_members_db import upsert_diet_member_aliases, upsert_diet_members

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            out_data_js = str(tdir / "data.js")
            out_mdb_json = str(tdir / "member_name_db.json")
            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                conn.execute("INSERT INTO core_prefectures VALUES ('00', '総務省（全国）', '全国'), ('13', '東京都', '関東')")
                upsert_diet_members(
                    conn,
                    [
                        {
                            "id": "001",
                            "name": "テスト 太郎",
                            "furigana": "てすと たろう",
                            "house": "衆議院",
                            "party": "自民",
                            "gender": "男性",
                            "elections": 3,
                            "birthdate": "1975年4月1日",
                            "birthplace": "東京都",
                            "school": "テスト大学",
                            "faculty": "法学部",
                            "profile_url": "https://www.shugiin.go.jp/001.html",
                            "secondary_source": "wikipedia",
                            "secondary_fields": ["gender"],
                        }
                    ],
                )
                upsert_diet_member_aliases(conn, {"001": ["試験太郎"]})
                # Run build_core strictly from base.db (no external data.js / member_name_db.json paths)
                stats = build_core(conn, pages_csv_path=None, address_resolver=_StubAddrResolver())
                self.assertEqual(stats["politicians"], 1)
            finally:
                conn.close()

            res_js = export_data_js(base_db, out_data_js)
            res_mdb = export_member_name_db_json(base_db, out_mdb_json)
            self.assertEqual(res_js["member_count"], 1)
            self.assertEqual(res_mdb["total_members"], 1)
            loaded_js = mndb.load_diet_members(out_data_js)
            self.assertEqual(loaded_js[0]["id"], "001")
            self.assertEqual(loaded_js[0]["birthdate"], "1975年4月1日")
            loaded_mdb = mndb.load_member_name_db(out_mdb_json)
            hit = mndb.lookup_member("試験太郎", house="衆議院", db=loaded_mdb)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["id"], "001")

    def test_summary_discrepancy_amount_and_ratio_ranges_and_history(self) -> None:
        from scripts.run_phase1_refresh import _append_discrepancy_history

        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                """
                CREATE TABLE reports (
                    report_uid INTEGER PRIMARY KEY,
                    income_current_year INTEGER,
                    total_expense INTEGER,
                    dues_amount INTEGER,
                    donation_individual INTEGER,
                    donation_corp INTEGER,
                    donation_political_org INTEGER,
                    donation_anonymous INTEGER,
                    business_income_total INTEGER,
                    loan_income_total INTEGER,
                    grant_income_total INTEGER,
                    other_income_total INTEGER,
                    ordinary_expense_total INTEGER,
                    political_expense_total INTEGER
                )
                """
            )
            # Test each ratio & amount range via max(inc, exp)
            rows = [
                # 1: 0% exact match
                (1, 1000, 500, 1000, 0, 0, 0, 0, 0, 0, 0, 0, 500, 0),
                # 2: < 1% (diff=5 on 1000 = 0.5%, amount < 100k)
                (2, 1000, 500, 995, 0, 0, 0, 0, 0, 0, 0, 0, 500, 0),
                # 3: 1%..10% (diff=5000 on 100000 = 5%, amount < 100k)
                (3, 100000, 0, 95000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 4: 10%..100% (diff=150000 on 300000 = 50%, amount 100k..1M)
                (4, 300000, 0, 150000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 5: 100%..10x exact 1.0 (exp=2000000 vs eb=0 -> 100%, amount 1M..10M)
                (5, 1000, 2000000, 1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 6: 10x..100x (ic=1000000 vs ib=21000000 -> 20x, amount 10M..100M)
                (6, 1000000, 0, 21000000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 7: 100x..1000x (ic=1000000 vs ib=201000000 -> 200x, amount 100M..1B)
                (7, 1000000, 0, 201000000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 8: >=1000x finite (ic=1000000 vs ib=2001000000 -> 2000x, amount 1B..10B)
                (8, 1000000, 0, 2001000000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                # 9: >=1000x denominator=0 inf (ic=0 vs ib=15000000000 -> inf, amount >= 10B)
                (9, 0, 0, 15000000000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            ]
            conn.executemany(
                "INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            metrics = compute_summary_discrepancy_metrics(conn)
            self.assertEqual(metrics["total_reports"], 9)
            self.assertEqual(metrics["exact_zero"], 1)
            self.assertEqual(metrics["either_mismatch"], 8)
            self.assertEqual(metrics["max_diff_yen"], 15_000_000_000)

            ratio_max = metrics["ratio_ranges"]["max"]
            self.assertEqual(ratio_max["0%完全一致"], 1)
            self.assertEqual(ratio_max["1%未満"], 1)
            self.assertEqual(ratio_max["1%～10%未満"], 1)
            self.assertEqual(ratio_max["10%～100%未満"], 1)
            self.assertEqual(ratio_max["100%～10倍未満"], 1)
            self.assertEqual(ratio_max["10倍～100倍未満"], 1)
            self.assertEqual(ratio_max["100倍～1000倍未満"], 1)
            self.assertEqual(ratio_max["1000倍～以上"], 2)
            self.assertEqual(metrics["ratio_ranges"]["inf_count"]["max"], 1)
            self.assertEqual(metrics["ratio_ranges"]["eq_100pct_count"]["max"], 1)

            amt_max = metrics["amount_ranges"]["max"]
            self.assertEqual(amt_max["0円完全一致"], 1)
            self.assertEqual(amt_max["10万円未満"], 2)
            self.assertEqual(amt_max["10万～100万円未満"], 1)
            self.assertEqual(amt_max["100万～1,000万円未満"], 1)
            self.assertEqual(amt_max["1,000万～1億円未満"], 1)
            self.assertEqual(amt_max["1億～10億円未満"], 1)
            self.assertEqual(amt_max["10億～100億円未満"], 1)
            self.assertEqual(amt_max["100億円以上"], 1)
        finally:
            conn.close()

        with tempfile.TemporaryDirectory() as td:
            hist_path = Path(td) / "refresh_discrepancy_history.jsonl"
            sample_summary = {
                "completed_at": "2026-12-14T00:00:00Z",
                "mode": "production",
                "audit": {"public_db_size_mb": 291.0, "summary_discrepancy": metrics},
            }
            _append_discrepancy_history(hist_path, sample_summary, repo_root=Path(td))
            _append_discrepancy_history(hist_path, sample_summary, repo_root=Path(td))
            lines = hist_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            parsed0 = json.loads(lines[0])
            self.assertEqual(parsed0["summary_discrepancy"]["total_reports"], 9)

    def test_stage4_indexes_recreated_and_distinct_audit_and_flag_helpers(self) -> None:
        from scripts.run_phase1_refresh import (
            should_run_aux_db_health_check,
            should_run_repair_occupation,
        )

        # Flag helper truth tables (stage4_only, explicit_flag)
        self.assertTrue(should_run_repair_occupation(False, False))
        self.assertTrue(should_run_repair_occupation(False, True))
        self.assertFalse(should_run_repair_occupation(True, False))
        self.assertTrue(should_run_repair_occupation(True, True))

        self.assertTrue(should_run_aux_db_health_check(False, False))
        self.assertTrue(should_run_aux_db_health_check(False, True))
        self.assertFalse(should_run_aux_db_health_check(True, False))
        self.assertTrue(should_run_aux_db_health_check(True, True))

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            pub_db = str(tdir / "public.db")
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")

            Path(data_js).write_text(
                'window.DIET_DATA = {"members": [{"id": "001", "name": "テスト 太郎", "house": "衆議院", "party": "自民", "birthplace": "東京都"}]};\n',
                encoding="utf-8",
            )
            Path(member_db).write_text(json.dumps({"members": []}, ensure_ascii=False), encoding="utf-8")
            Path(pages_csv).write_text(
                "pref_code,fiscal_year,category,status,target_url\n00,R7,政党,published,https://example.com/list\n",
                encoding="utf-8",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db,
                    address_resolver=_StubAddrResolver(),
                )
                core_indexes = {
                    str(r[0])
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
                }
                for idx_name in CORE_INDEX_NAMES:
                    self.assertIn(idx_name, core_indexes, f"Missing core index after build_core: {idx_name}")
            finally:
                conn.close()

            export_public_db(base_db, pub_db)
            pub_conn = sqlite3.connect(pub_db)
            try:
                pub_indexes = {
                    str(r[0])
                    for r in pub_conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
                }
                for idx_name in PUBLIC_INDEX_NAMES:
                    self.assertIn(idx_name, pub_indexes, f"Missing public index after export_public_db: {idx_name}")
            finally:
                pub_conn.close()

            # Valid baseline passes audit
            audit_ssot_and_public_db(base_db, pub_db)

            # Empty and invalid non-aggregate donor_entity_id must still fail SELECT DISTINCT audit
            for bad_eid in ("", "INVALID"):
                bconn = sqlite3.connect(base_db)
                try:
                    bconn.execute("DELETE FROM core_income_lines")
                    bconn.execute(
                        """
                        INSERT INTO core_income_lines(
                            line_uid, report_uid, form_no, donor_entity_id, donor_type, category,
                            payer_name, amount, is_other_aggregate
                        ) VALUES (?, 999, 7, ?, '個人', '寄附', 'テスト寄附者', 10000, 0)
                        """,
                        (f"L_{bad_eid or 'EMPTY'}", bad_eid),
                    )
                    bconn.commit()
                finally:
                    bconn.close()
                with self.assertRaisesRegex(AssertionError, "empty/invalid entity_id"):
                    audit_ssot_and_public_db(base_db, pub_db)

    def test_ditto_token_and_attached_noise_stripping(self) -> None:
        from pipeline.core_etl import _is_ditto_token, _strip_attached_ditto_noise

        for tok in (
            "同上",
            "(同上)",
            "（同上）",
            "同上上",
            "同上上同上向上",
            "同上同",
            "同上1",
            "同上口",
            "同上 口",
            "同上江",
            "上同 上同 上同 上同",
            "同上 198 上同 10 同 19 同 10 同",
        ):
            self.assertTrue(_is_ditto_token(tok), f"Expected ditto token: {tok!r}")

        self.assertFalse(_is_ditto_token("野上同"))
        self.assertFalse(_is_ditto_token("自由民主党石川県支部連合会"))

        self.assertEqual(_strip_attached_ditto_noise("株式会社早水組上同上同上同上同"), "株式会社早水組")
        self.assertEqual(_strip_attached_ditto_noise("トヨタファイナンス株式会社上同上同上同上同"), "トヨタファイナンス株式会社")
        self.assertEqual(_strip_attached_ditto_noise("西岡国昭建設株式会社上同上同上同西岡建設株式会社"), "西岡国昭建設株式会社")
        self.assertEqual(_strip_attached_ditto_noise("自由民主党新潟県支部連合会上同"), "自由民主党新潟県支部連合会")
        self.assertEqual(_strip_attached_ditto_noise("上同 }小野"), "小野")
        self.assertEqual(_strip_attached_ditto_noise("野上同"), "野上同")

    def test_corp_to_political_org_reconciliation_and_guards(self) -> None:
        from pipeline.core_etl import reconcile_political_org_clusters
        from pipeline.entity_id.registry import init_cluster_schema

        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            init_cluster_schema(conn)
            now = "2026-12-20T00:00:00Z"
            ent_rows = [
                # Case (f): corporation -> core_organization
                ("D000000028355", "political_org", "日本看護連盟", "日本看護連盟", "全国", "00", "", "active", now, now),
                ("3700150008505", "corporation", "日本看護連盟", "日本看護連盟", "東京都", "13", "3700150008505", "active", now, now),
                # Case (g): unidentified_corp -> counterparty-only political_org
                ("D000000029559", "political_org", "公明党熊本県本部", "公明党熊本県本部", "熊本県", "43", "", "active", now, now),
                ("U000000016613", "unidentified_corp", "公明党熊本県本部", "公明党熊本県本部", "熊本県", "43", "", "active", now, now),
                # Negative guards (must NOT merge)
                ("D000000030370", "political_org", "公益社団法人日本将棋連盟", "公益社団法人日本将棋連盟", "東京都", "13", "", "active", now, now),
                ("1011005003366", "corporation", "公益社団法人日本将棋連盟", "公益社団法人日本将棋連盟", "東京都", "13", "1011005003366", "active", now, now),
                ("D000000007397", "political_org", "日本郵便株式会社", "日本郵便株式会社", "全国", "00", "", "active", now, now),
                ("1010001112577", "corporation", "日本郵便株式会社", "日本郵便株式会社", "東京都", "13", "1010001112577", "active", now, now),
                ("D000000028526", "political_org", "その他の寄付", "その他の寄付", "全国", "00", "", "active", now, now),
                ("U000000025427", "unidentified_corp", "その他の寄付", "その他の寄付", "全国", "00", "", "active", now, now),
            ]
            conn.executemany(
                "INSERT INTO entities(entity_id, entity_type, canonical_name, entity_key, prefecture, pref_code, corporate_number, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ent_rows,
            )
            conn.executemany(
                "INSERT INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, 'sync_initial', ?)",
                [(r[0], r[0], now) for r in ent_rows],
            )
            conn.execute(
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, ?, ?)",
                ("D000000028355", "日本看護連盟", "その他の政治団体", "00"),
            )
            res = reconcile_political_org_clusters(
                conn,
                muni_full=set(),
                muni_stems=set(),
            )
            self.assertEqual(res["corp_to_core_pol_org_merged"], 1)
            self.assertEqual(res["corp_to_counterparty_pol_org_merged"], 1)

            def _root(eid: str) -> str:
                return str(conn.execute("SELECT unique_entity_id FROM entity_clusters WHERE entity_id = ?", (eid,)).fetchone()[0])

            # Merged into canonical political_org
            self.assertEqual(_root("3700150008505"), "D000000028355")
            self.assertEqual(_root("U000000016613"), "D000000029559")
            # Negative guards preserved separately
            self.assertEqual(_root("1011005003366"), "1011005003366")
            self.assertEqual(_root("1010001112577"), "1010001112577")
            self.assertEqual(_root("U000000025427"), "U000000025427")
        finally:
            conn.close()

    def test_core_politicians_partial_unique_migration_and_giin_isolation(self) -> None:
        from pipeline.core_schema import ensure_core_politicians_schema, init_core_schema
        from pipeline.exporters import export_donors_js, export_summary_js

        with tempfile.TemporaryDirectory() as tmpd:
            db_path = str(Path(tmpd) / "legacy.db")
            conn = sqlite3.connect(db_path)
            try:
                conn.execute(
                    """
                    CREATE TABLE core_politicians (
                        entity_id TEXT PRIMARY KEY,
                        diet_member_id TEXT UNIQUE NOT NULL,
                        name TEXT NOT NULL,
                        furigana TEXT NOT NULL DEFAULT '',
                        office_type TEXT NOT NULL DEFAULT '',
                        house TEXT NOT NULL DEFAULT '',
                        constituency TEXT NOT NULL DEFAULT '',
                        party TEXT NOT NULL DEFAULT '',
                        pref_code TEXT NOT NULL DEFAULT '00',
                        elections INTEGER,
                        gender TEXT NOT NULL DEFAULT '',
                        profile_url TEXT NOT NULL DEFAULT ''
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO core_politicians VALUES ('M000000000001', '001', '現職 太郎', '', '衆議院議員', '衆議院', '', '自民', '13', 1, '', '')"
                )
                # Simulate existing v_public_politicians view referencing core_politicians
                conn.execute(
                    "CREATE VIEW v_public_politicians AS SELECT entity_id, diet_member_id, name FROM core_politicians"
                )
                migrated = ensure_core_politicians_schema(conn)
                self.assertTrue(migrated)
                # Second call is idempotent no-op
                self.assertFalse(ensure_core_politicians_schema(conn))

                init_core_schema(conn)
                now = "2026-12-20T00:00:00Z"
                conn.executemany(
                    "INSERT INTO entities(entity_id, entity_type, canonical_name, entity_key, prefecture, pref_code, diet_member_id, status, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                    [
                        ("M000000000001", "politician", "現職 太郎", "現職太郎", "東京都", "13", "001", now, now),
                        ("M000000000002", "politician", "相川 絹二郎", "相川絹二郎", "東京都", "13", "", now, now),
                        ("M000000000003", "politician", "赤座 孝明", "赤座孝明", "東京都", "13", "", now, now),
                        ("D000000000001", "political_org", "現職後援会", "現職後援会", "東京都", "13", "", now, now),
                        ("D000000000002", "political_org", "ネオ幕府アキノリ党", "ネオ幕府アキノリ党", "東京都", "13", "", now, now),
                    ],
                )
                conn.executemany(
                    "INSERT INTO entity_clusters(entity_id, unique_entity_id, reason, updated_at) VALUES (?, ?, 'initial', ?)",
                    [(eid, eid, now) for eid in ("M000000000001", "M000000000002", "M000000000003", "D000000000001", "D000000000002")],
                )
                # Multiple diet_member_id='' rows must succeed
                conn.executemany(
                    "INSERT INTO core_politicians(entity_id, diet_member_id, name, office_type, politician_category, incumbency_status, pref_code) "
                    "VALUES (?, '', ?, ?, ?, ?, '13')",
                    [
                        ("M000000000002", "相川 絹二郎", "東京都知事", "首長", "unknown"),
                        ("M000000000003", "赤座 孝明", "調布市議会議員", "地方議会議員", "unknown"),
                    ],
                )
                # Duplicate non-empty diet_member_id must fail
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        "INSERT INTO core_politicians(entity_id, diet_member_id, name, pref_code) VALUES ('M000000000099', '001', '重複 議員', '13')"
                    )
                conn.executemany(
                    "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, 'その他の政治団体', '13')",
                    [("D000000000001", "現職後援会"), ("D000000000002", "ネオ幕府アキノリ党")],
                )
                conn.executemany(
                    "INSERT INTO core_org_politician_links(org_entity_id, politician_entity_id, fiscal_year, is_primary) VALUES (?, ?, 'R7', 1)",
                    [("D000000000001", "M000000000001"), ("D000000000002", "M000000000002")],
                )
                conn.executemany(
                    "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, income_current_year, total_expense) VALUES (?, ?, 'R7', '令和7年', 100000, 50000)",
                    [(1, "D000000000001"), (2, "D000000000002")],
                )
                conn.execute(
                    "INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, is_other_aggregate) "
                    "VALUES ('2-7-1', 2, 7, 'M000000000002', '個人', '寄附', '相川 絹二郎', 100000, 0)"
                )
                conn.commit()
            finally:
                conn.close()

            sum_js = str(Path(tmpd) / "summary.js")
            don_js = str(Path(tmpd) / "donors.js")
            export_summary_js(db_path, sum_js)
            export_donors_js(db_path, don_js, fiscal_year="R7")
            sum_txt = open(sum_js, encoding="utf-8").read()
            don_txt = open(don_js, encoding="utf-8").read()
            # Giin JS exports include ONLY diet_member_id != ''
            self.assertIn("現職後援会", sum_txt)
            self.assertNotIn("ネオ幕府アキノリ党", sum_txt)
            self.assertNotIn("相川 絹二郎", don_txt)

    def test_occupation_16_categories_and_same_page_ditto_inheritance(self) -> None:
        from pipeline.domain import OCCUPATION_CATEGORIES, normalize_occupation

        self.assertEqual(len(OCCUPATION_CATEGORIES), 16)
        self.assertNotIn("その他・不明", OCCUPATION_CATEGORIES)
        self.assertIn("その他", OCCUPATION_CATEGORIES)
        self.assertIn("不明", OCCUPATION_CATEGORIES)

        cases = [
            ("", "個人", "不明"),
            ("不明", "個人", "不明"),
            ('"', "個人", "不明"),
            ("〃", "個人", "不明"),
            ("阪", "個人", "不明"),
            ("学生", "個人", "その他"),
            ("政党役員", "個人", "政党役員・職員"),
            ("政労職員", "個人", "政党役員・職員"),
            ("議員税書", "個人", "政党役員・職員"),
            ("市議", "個人", "議員・首長"),
            ("医会議員", "個人", "議員・首長"),
            ("師医", "個人", "医師・医療"),
            ("弁護士", "個人", "弁護士・士業"),
            ("パート/アルバイト", "個人", "パート・アルバイト"),
            ("大学教授", "個人", "公務員・教員"),
            ("保育士", "個人", "公務員・教員"),
            ("団体役員", "個人", "団体役員・職員"),
            ("営者", "個人", "会社役員"),
            ("会社経営", "個人", "会社役員"),
            ("業農", "個人", "農林水産業"),
            ("自由業", "個人", "自営業・個人事業"),
            ("業由由", "個人", "自営業・個人事業"),
            ("事務職", "個人", "会社員"),
            ("営業", "個人", "会社員"),
            ("主婦/主夫", "個人", "無職"),
            ("年金生活者", "個人", "無職"),
            ("", "法人その他の団体", "法人・団体"),
            ("", "政治団体", "政治団体"),
        ]
        for raw, dtype, expected in cases:
            self.assertEqual(
                normalize_occupation(raw, dtype),
                expected,
                f"raw={raw!r} dtype={dtype!r}",
            )

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text(
                'window.DIET_DATA = {"members": [{"id": "001", "name": "テスト 太郎", "house": "衆議院", "party": "自民", "birthplace": "東京都"}]};\n',
                encoding="utf-8",
            )
            Path(member_db).write_text(json.dumps({"members": []}, ensure_ascii=False), encoding="utf-8")
            Path(pages_csv).write_text(
                "pref_code,fiscal_year,category,status,target_url\n00,R7,政党,published,https://example.com/list\n",
                encoding="utf-8",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                org_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="職業継承テスト会", entity_key="職業継承テスト会", pref_code="13"
                )
                conn.execute(
                    "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, is_active, created_at, updated_at) "
                    "VALUES (1, 'R7', '13', 'prefecture', 'test_occ_ditto', '職業継承テスト会', ?, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (1, 1, 1, 1, 'test_occ_ditto.pdf', 'h1', 3, 'https://example.com/test.pdf', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (1, 1, 1, 7, 'done', '2026-01-01T00:00:00Z'), (2, 1, 2, 7, 'done', '2026-01-01T00:00:00Z')"
                )
                conn.executemany(
                    "INSERT INTO form_07_donations(id, report_uid, file_id, job_id, page_no, row_index, donor_category, row_kind, donor_name_raw, amount, address_raw, occupation_raw, cleaned_occupation, extracted_at) "
                    "VALUES (?, 1, 1, ?, ?, ?, '個人', 'detail', ?, 10000, '東京都千代田区1-1', ?, ?, '2026-01-01T00:00:00Z')",
                    [
                        (1, 1, 1, 0, "佐藤 一郎", "会社役員", "会社役員"),
                        (2, 1, 1, 1, "鈴木 二郎", '"', '"'),
                        (3, 2, 2, 0, "高橋 三郎", '"', '"'),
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
                got = [
                    (r[0], r[1], r[2])
                    for r in conn.execute(
                        "SELECT payer_name, payer_occupation, occupation_category FROM core_income_lines ORDER BY line_uid"
                    ).fetchall()
                ]
                self.assertEqual(
                    got,
                    [
                        ("佐藤 一郎", "会社役員", "会社役員"),
                        ("鈴木 二郎", "会社役員", "会社役員"),
                        ("高橋 三郎", "", "不明"),
                    ],
                )
            finally:
                conn.close()

    def test_ocr_kaku_rengo_key_and_date_amount_reconcile(self) -> None:
        from pipeline.core_etl import reconcile_political_org_clusters
        from pipeline.org_matching import build_political_org_reconcile_key

        self.assertEqual(
            build_political_org_reconcile_key("立憲民主覚神奈川県総支部連合"),
            build_political_org_reconcile_key("立憲民主党神奈川県総支部連合会"),
        )
        self.assertEqual(
            build_political_org_reconcile_key("由民主覚三重県第四選挙区支部"),
            build_political_org_reconcile_key("自由民主党三重県第四選挙区支部"),
        )

        with tempfile.TemporaryDirectory() as td:
            conn = sqlite3.connect(str(Path(td) / "base.db"))
            try:
                conn.executescript(
                    """
                    CREATE TABLE entities (entity_id TEXT PRIMARY KEY, entity_type TEXT, canonical_name TEXT, pref_code TEXT, status TEXT);
                    CREATE TABLE core_organizations (entity_id TEXT PRIMARY KEY, org_name TEXT, pref_code TEXT);
                    CREATE TABLE core_reports (report_uid INTEGER PRIMARY KEY, org_entity_id TEXT, fiscal_year TEXT);
                    CREATE TABLE core_income_lines (
                        line_uid TEXT PRIMARY KEY, report_uid INTEGER, form_no INTEGER, donor_entity_id TEXT,
                        amount INTEGER, transaction_date TEXT, is_other_aggregate INTEGER
                    );
                    CREATE TABLE core_expense_lines (
                        line_uid TEXT PRIMARY KEY, report_uid INTEGER, recipient_type TEXT,
                        recipient_org_entity_id TEXT, payee_entity_id TEXT,
                        amount INTEGER, transaction_date TEXT, is_other_aggregate INTEGER
                    );
                    CREATE TABLE entity_clusters (entity_id TEXT PRIMARY KEY, unique_entity_id TEXT, reason TEXT, updated_at TEXT);
                    CREATE TABLE unique_entity_redirects (old_unique_entity_id TEXT PRIMARY KEY, new_unique_entity_id TEXT, reason TEXT, merged_at TEXT);
                    """
                )
                conn.executemany(
                    "INSERT INTO entities VALUES (?, ?, ?, ?, 'active')",
                    [
                        ("D_RECV", "political_org", "立憲民主党神奈川県第18区総支部", "14"),
                        ("D_SEND", "political_org", "テスト政治経済研究会", "14"),
                        # Typo entity that is similar (>=0.72) and matches date+amount
                        ("D_TYPO_MATCH", "political_org", "テスト政治経済研会", "14"),
                        # Different ordinal (第1区 vs 第2区) must NOT merge even with same date+amount
                        ("D_ORD_1", "political_org", "自由民主党神奈川県第1区支部", "14"),
                        ("D_ORD_2", "political_org", "自由民主党神奈川県第2区支部", "14"),
                        # Same name similarity but mismatched amount must NOT merge
                        ("D_TYPO_NOMATCH", "political_org", "テスト政治経済研充会", "14"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO core_organizations VALUES (?, ?, ?)",
                    [
                        ("D_RECV", "立憲民主党神奈川県第18区総支部", "14"),
                        ("D_SEND", "テスト政治経済研究会", "14"),
                        ("D_ORD_1", "自由民主党神奈川県第1区支部", "14"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO core_reports VALUES (?, ?, 'R7')",
                    [
                        (1, "D_RECV"),
                        (2, "D_SEND"),
                        (3, "D_ORD_1"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO core_income_lines VALUES (?, ?, 7, ?, ?, ?, 0)",
                    [
                        ("i1", 1, "D_TYPO_MATCH", 750000, "2025-05-10"),
                        ("i2", 1, "D_ORD_2", 500000, "2025-06-01"),
                        ("i3", 1, "D_TYPO_NOMATCH", 999999, "2025-05-10"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO core_expense_lines VALUES (?, ?, '政治団体', ?, ?, ?, ?, 0)",
                    [
                        ("e1", 2, "D_RECV", "D_RECV", 750000, "2025-05-10"),
                        ("e2", 3, "D_RECV", "D_RECV", 500000, "2025-06-01"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO entity_clusters VALUES (?, ?, 'initial', 'now')",
                    [
                        ("D_RECV", "D_RECV"),
                        ("D_SEND", "D_SEND"),
                        ("D_TYPO_MATCH", "D_TYPO_MATCH"),
                        ("D_ORD_1", "D_ORD_1"),
                        ("D_ORD_2", "D_ORD_2"),
                        ("D_TYPO_NOMATCH", "D_TYPO_NOMATCH"),
                    ],
                )
                stats = reconcile_political_org_clusters(conn, muni_full=set(), muni_stems=set())
                self.assertGreaterEqual(stats["date_amount_merged"], 1)
                redir = dict(
                    conn.execute("SELECT old_unique_entity_id, new_unique_entity_id FROM unique_entity_redirects").fetchall()
                )
                self.assertEqual(redir.get("D_TYPO_MATCH"), "D_SEND")
                self.assertNotIn("D_ORD_2", redir)
                self.assertNotIn("D_TYPO_NOMATCH", redir)
            finally:
                conn.close()

    def test_form15_and_form16_multiset_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text(
                'window.DIET_DATA = {"members": [{"id": "001", "name": "テスト 太郎", "house": "衆議院", "party": "立憲", "birthplace": "神奈川県"}]};\n',
                encoding="utf-8",
            )
            Path(member_db).write_text(json.dumps({"members": []}, ensure_ascii=False), encoding="utf-8")
            Path(pages_csv).write_text(
                "pref_code,fiscal_year,category,status,target_url\n14,R7,政党の支部,published,https://example.com/list\n",
                encoding="utf-8",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                org_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="立憲民主党神奈川県総支部連合会", entity_key="立憲民主党神奈川県総支部連合会", pref_code="14"
                )
                conn.execute(
                    "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, is_active, created_at, updated_at) "
                    "VALUES (1, 'R7', '14', 'prefecture', 'test_f15_16', '立憲民主党神奈川県総支部連合会', ?, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (1, 1, 1, 1, 'test_f15_16.pdf', 'h1', 3, 'https://example.com/test.pdf', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (1, 1, 1, 15, 'done', '2026-01-01T00:00:00Z'), (2, 1, 2, 16, 'done', '2026-01-01T00:00:00Z')"
                )
                conn.executemany(
                    "INSERT INTO form_15_political_expenses(id, report_uid, file_id, job_id, page_no, row_index, item_category, sub_category, row_kind, purpose_raw, payee_name_raw, cleaned_name, amount, date_str, extracted_at) "
                    "VALUES (?, 1, 1, 1, 1, ?, '寄附・交付金', '寄附・交付金', 'detail', '交付金', ?, ?, ?, ?, '2026-01-01T00:00:00Z')",
                    [
                        (1, 0, "立憲民主党神奈川県第18区総支部", "立憲民主党神奈川県第18区総支部", 750000, "R7.2.18"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO form_16_grants_detail(id, report_uid, file_id, job_id, page_no, row_index, row_kind, expense_item_raw, recipient_name_raw, cleaned_name, amount, date_str, extracted_at) "
                    "VALUES (?, 1, 1, 2, 2, ?, 'detail', '交付金', ?, ?, ?, ?, '2026-01-01T00:00:00Z')",
                    [
                        # Duplicate of form 15 (truncated OCR name) -> must be skipped
                        (1, 0, "立憲民主党神奈川県第18区総", "立憲民主党神奈川県第18区総", 750000, "R7.2.18"),
                        # Distinct grant only in form 16 -> must be kept
                        (2, 1, "立憲民主党神奈川県第19区総支部", "立憲民主党神奈川県第19区総支部", 500000, "R7.3.10"),
                    ],
                )
                conn.commit()
                stats = build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db,
                    address_resolver=_StubAddrResolver(),
                )
                self.assertEqual(stats["form16_dedup_skipped"], 1)
                rows = conn.execute(
                    "SELECT form_no, payee_name, amount FROM core_expense_lines WHERE is_other_aggregate=0 ORDER BY form_no, amount DESC"
                ).fetchall()
                self.assertEqual(
                    rows,
                    [
                        (15, "立憲民主党神奈川県第18区総支部", 750000),
                        (16, "立憲民主党神奈川県第19区総支部", 500000),
                    ],
                )
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
