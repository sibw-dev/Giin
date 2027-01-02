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
from pipeline.core_etl import build_core
from testing.dp._fixtures import StubAddrResolver as _StubAddrResolver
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
    export_member_name_db_json,
    export_party_colors_js,
    export_public_db,
    export_summary_js,
)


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
        from pipeline.exporters import export_summary_js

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
            export_summary_js(db_path, sum_js)
            sum_txt = Path(sum_js).read_text(encoding="utf-8")
            # Giin JS exports include ONLY diet_member_id != ''
            self.assertIn("現職後援会", sum_txt)
            self.assertNotIn("ネオ幕府アキノリ党", sum_txt)

    def test_retired_donors_js_is_absent_from_repo_root(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        self.assertFalse((repo_root / "seijishikin_donors.js").exists())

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

    def test_two_stage_public_db_js_exports_and_apply_overrides_fast(self) -> None:
        from pipeline.core_etl import apply_overrides_fast

        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            base_db = str(tdir / "base.db")
            pub_db = str(tdir / "public.db")
            sum_from_base = str(tdir / "sum_base.js")
            sum_from_pub = str(tdir / "sum_pub.js")
            ov_dir = tdir / "overrides"
            ov_dir.mkdir()
            data_js = str(tdir / "data.js")
            member_db = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text(
                'window.DIET_DATA = {"members": [{"id": "001", "name": "テスト 太郎", "house": "衆議院", "party": "自民", "birthplace": "東京都"}]};\n',
                encoding="utf-8",
            )
            Path(member_db).write_text(json.dumps({"members": [{"id": "001", "name": "テスト 太郎", "house": "衆議院", "party": "自民"}]}, ensure_ascii=False), encoding="utf-8")
            Path(pages_csv).write_text(
                "pref_code,fiscal_year,category,status,target_url\n13,R7,資金管理団体,published,https://example.com/list\n",
                encoding="utf-8",
            )

            conn = sqlite3.connect(base_db)
            try:
                init_base_db_schema(conn)
                init_core_schema(conn)
                org_eid = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="テスト太郎後援会", entity_key="テスト太郎後援会", pref_code="13"
                )
                conn.execute(
                    "INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, is_active, created_at, updated_at) "
                    "VALUES (10, 'R7', '13', 'prefecture', 'test_fast_ov', 'テスト太郎後援会', ?, 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                    (org_eid,),
                )
                conn.execute(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) "
                    "VALUES (10, 10, 1, 1, '2025_東京都_テスト太郎後援会.pdf', 'h10', 3, 'https://example.com/10.pdf', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) "
                    "VALUES (10, 10, 1, 1, 'done', '2026-01-01T00:00:00Z'), (11, 10, 2, 2, 'done', '2026-01-01T00:00:00Z'), (12, 10, 3, 7, 'done', '2026-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_diet_clause_1, diet_candidate_name) "
                    "VALUES (10, 10, 10, 1, 0, '2026-01-01T00:00:00Z', 'テスト太郎後援会', 1, 'テスト 太郎')"
                )
                conn.execute(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, carry_over_prev, income_current_year, total_income, total_expense, carry_over_next) "
                    "VALUES (10, 10, 11, 2, 0, '2026-01-01T00:00:00Z', 0, 100000, 100000, 40000, 60000)"
                )
                conn.execute(
                    "INSERT INTO form_07_donations(id, report_uid, file_id, job_id, page_no, row_index, donor_category, row_kind, donor_name_raw, amount, address_raw, occupation_raw, cleaned_occupation, extracted_at) "
                    "VALUES (10, 10, 10, 12, 3, 0, '個人', 'detail', '寄附 花子', 100000, '東京都港区1-1', '会社員', '会社員', '2026-01-01T00:00:00Z')"
                )
                conn.commit()
                build_core(
                    conn,
                    fiscal_years=("R7",),
                    data_js_path=data_js,
                    pages_csv_path=pages_csv,
                    member_db_path=member_db,
                    overrides_dir=str(ov_dir),
                    address_resolver=_StubAddrResolver(),
                )
            finally:
                conn.close()

            export_public_db(base_db, pub_db)

            export_summary_js(base_db, sum_from_base, fiscal_years=("R7",))
            export_summary_js(pub_db, sum_from_pub, fiscal_years=("R7",))
            sb_obj = json.loads(Path(sum_from_base).read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))
            sp_obj = json.loads(Path(sum_from_pub).read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))
            self.assertEqual(sb_obj["by_member_id"], sp_obj["by_member_id"])

            # Fast override update without rebuilding detail lines
            (ov_dir / "R7_verified.json").write_text(
                json.dumps(
                    {
                        "2025_東京都_テスト太郎後援会.pdf": {
                            "report_uid": 10,
                            "carried_over_prev": 5000,
                            "income_current_year": 250000,
                            "income_total": 255000,
                            "expenditure_total": 55000,
                            "carried_over_next": 200000,
                            "donation_individual": 250000,
                            "ordinary_expense_total": 55000,
                            "political_expense_total": 0,
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            conn2 = sqlite3.connect(base_db)
            try:
                ov_res = apply_overrides_fast(conn2, fiscal_years=("R7",), overrides_dir=str(ov_dir))
                self.assertEqual(ov_res["overrides_matched"], 1)
                self.assertEqual(ov_res["reports_updated"], 1)
                row_after = conn2.execute(
                    "SELECT income_current_year, total_expense, verified_status, donation_individual FROM core_reports WHERE report_uid=10"
                ).fetchone()
                self.assertEqual(row_after, (250000, 55000, "manual_verified", 250000))
                # Second invocation must detect 0 changes (idempotent)
                ov_res2 = apply_overrides_fast(conn2, fiscal_years=("R7",), overrides_dir=str(ov_dir))
                self.assertEqual(ov_res2["reports_updated"], 0)

                # Partial breakdown override matched by filename (no report_uid key) must preserve unspecified breakdown cols
                (ov_dir / "R7_verified.json").write_text(
                    json.dumps(
                        {
                            "2025_東京都_テスト太郎後援会.pdf": {
                                "carried_over_prev": 5000,
                                "income_current_year": 260000,
                                "income_total": 265000,
                                "expenditure_total": 55000,
                                "carried_over_next": 210000,
                                "donation_corp": 10000,
                            }
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                ov_res3 = apply_overrides_fast(conn2, fiscal_years=("R7",), overrides_dir=str(ov_dir))
                self.assertEqual(ov_res3["overrides_matched"], 1)
                self.assertEqual(ov_res3["reports_updated"], 1)
                row_partial = conn2.execute(
                    "SELECT income_current_year, total_expense, donation_individual, donation_corp, ordinary_expense_total FROM core_reports WHERE report_uid=10"
                ).fetchone()
                self.assertEqual(row_partial, (260000, 55000, 250000, 10000, 55000))
            finally:
                conn2.close()

            # Fail-Fast when core_reports table is missing or empty
            empty_db = sqlite3.connect(":memory:")
            try:
                with self.assertRaises(RuntimeError):
                    apply_overrides_fast(empty_db, fiscal_years=("R7",), overrides_dir=str(ov_dir))
                init_core_schema(empty_db)
                with self.assertRaises(RuntimeError):
                    apply_overrides_fast(empty_db, fiscal_years=("R7",), overrides_dir=str(ov_dir))
            finally:
                empty_db.close()

    def test_political_org_ocr_normalization_and_keys(self) -> None:
        from pipeline.donor_normalizer import normalize_org_or_corp_name
        from pipeline.org_matching import (
            build_political_org_reconcile_key,
            clean_listed_org_name,
            normalize_political_org_ocr_name,
        )

        # Party prefix OCR misreads (full context-anchored)
        self.assertEqual(
            normalize_political_org_ocr_name("目田氏主党北海道第十二選挙区支部{"),
            "自由民主党北海道第十二選挙区支部",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("目田氏王兒北海道支部連合会"),
            "自由民主党北海道支部連合会",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("白山民主党江差支部"),
            "自由民主党江差支部",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("立憲氏主党東京都第5区総文部"),
            "立憲民主党東京都第5区総支部",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党愛知県参議院選挙区第五古部"),
            "自由民主党愛知県参議院選挙区第五支部",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党京都府京都市中京区. 笛二寸部"),
            "自由民主党京都府京都市中京区. 第二支部",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党京都府支部連合会 【署名】【署名】"),
            "自由民主党京都府支部連合会",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党京都府支部巡合会"),
            "自由民主党京都府支部連合会",
        )
        # Idempotency on clean LDP name
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党東京都第十五選挙区支部"),
            "自由民主党東京都第十五選挙区支部",
        )
        # CRITICAL: Hita-shi (日田市 misread as 目田市) MUST stay intact!
        self.assertEqual(
            normalize_political_org_ocr_name("自由民主党大分県目田市第一支部"),
            "自由民主党大分県目田市第一支部",
        )
        # donor_normalizer integrates political org OCR normalization
        self.assertEqual(
            normalize_org_or_corp_name("目田氏王兒兵庫県参議院選挙区第一古部", "政治団体"),
            "自由民主党兵庫県参議院選挙区第一支部",
        )
        # Leading Okinawa list numbers removed only before party prefixes; 21世紀 preserved
        self.assertEqual(clean_listed_org_name("58自由民主党沖縄県宮古島市区第一支部"), "自由民主党沖縄県宮古島市区第一支部")
        self.assertEqual(clean_listed_org_name("13社会民主党沖縄県連合"), "社会民主党沖縄県連合")
        self.assertEqual(clean_listed_org_name("21世紀政策研究所"), "21世紀政策研究所")
        # Arabic vs Kanji ordinals unify in reconcile key
        self.assertEqual(
            build_political_org_reconcile_key("自由民主党熊本県熊本市第48支部"),
            build_political_org_reconcile_key("自由民主党熊本県熊本市第四十八支部"),
        )
        self.assertEqual(
            build_political_org_reconcile_key("参政党佐賀第1支部"),
            build_political_org_reconcile_key("参政党佐賀第一支部"),
        )

    def test_stale_entity_id_collision_guard(self) -> None:
        from pipeline.core_etl import _EntityIndex

        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)
            eid_wakayama = register_or_get_entity(
                conn,
                entity_type="political_org",
                canonical_name="和歌山より日本を再起動飛躍の会",
                entity_key="和歌山より日本を再起動飛躍の会",
                pref_code="30",
            )
            eid_person = register_or_get_entity(
                conn,
                entity_type="individual",
                canonical_name="山田太郎",
                entity_key="山田太郎",
                pref_code="13",
            )
            idx = _EntityIndex(conn)
            # Unrelated stale D-id must be rejected and reallocated to a new entity
            self.assertFalse(idx.is_compatible_existing_entity(eid_wakayama, "political_org", "東京都歯科医師連盟荏原支部"))
            reallocated = idx.ensure_counterparty(
                raw_eid=eid_wakayama,
                alias_map={},
                entity_type_hint="political_org",
                name="東京都歯科医師連盟荏原支部",
                prefecture="東京都",
                address="",
                occupation="",
                pref_code="13",
            )
            self.assertNotEqual(reallocated, eid_wakayama)
            self.assertEqual(idx.stale_collisions_rejected, 1)
            # Type mismatch (org line pointing to individual entity) must be rejected
            self.assertFalse(idx.is_compatible_existing_entity(eid_person, "political_org", "山田太郎後援会"))
            # Compatible org name (minor OCR variant) must be accepted
            self.assertTrue(idx.is_compatible_existing_entity(eid_wakayama, "political_org", "和歌山より日本を再起動!!飛躍の会"))
        finally:
            conn.close()

    def test_inter_org_date_amount_reconcile_and_7_guards(self) -> None:
        from pipeline.core_etl import (
            _evaluate_transfer_name_safety,
            build_inter_org_reconciliation,
            reconcile_inter_org_transfers_by_date_amount,
        )

        muni_full = {"四日市市", "中京区", "上浦町", "直川村"}

        # 7 safety guard checks
        self.assertTrue(
            _evaluate_transfer_name_safety("自由民主党三重県四日市市", False, {"org_name": "自由民主党三重県四日市市第三支部"}, muni_full)[0].startswith("PASS_")
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("自主民主党京都府参議院選挙区第五支部", False, {"org_name": "自由民主党京都府参議院選挙区第四支部"}, muni_full)[0],
            "REJECT_ORDINAL_CONFLICT",
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("自由民主党千葉県第10区支部", False, {"org_name": "自由民主党千葉県支部連合会"}, muni_full)[0],
            "REJECT_ORDINAL_ONE_SIDED",
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("白山民主党上浦支部", False, {"org_name": "自由民主党直川支部"}, muni_full)[0],
            "REVIEW_AMBIGUOUS",
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("社会民主党中国プロック協議会", False, {"org_name": "社会民主党北信越ブロック協議会"}, muni_full)[0],
            "REJECT_BLOCK_CONFLICT",
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("青木義照", False, {"org_name": "自由民主党京都府京都市中京区第二支部", "rep_name": "青木義照"}, muni_full)[0],
            "REJECT_PERSON_NAME",
        )
        self.assertEqual(
            _evaluate_transfer_name_safety("株式会社テスト政治部", False, {"org_name": "自由民主党京都府第一支部"}, muni_full)[0],
            "REJECT_CORP_DESIGNATOR",
        )

        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)

            e_send = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党三重県支部連合会", entity_key="自由民主党三重県支部連合会", pref_code="24")
            e_recv = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党三重県四日市市第三支部", entity_key="自由民主党三重県四日市市第三支部", pref_code="24")
            e_send2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党京都府第五選挙区支部", entity_key="自由民主党京都府第五選挙区支部", pref_code="26")
            e_recv2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="本田太郎政策研究所", entity_key="本田太郎政策研究所", pref_code="26")
            e_trunc = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党三重県四日市市", entity_key="自由民主党三重県四日市市", pref_code="00")
            e_garb_s = register_or_get_entity(conn, entity_type="political_org", canonical_name="本田太郞政策研究所", entity_key="本田太郞政策研究所", pref_code="00")
            e_garb_r = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党京都府第五選挙区支", entity_key="自由民主党京都府第五選挙区支", pref_code="00")
            e_bad5 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自主民主党三重県第五支部", entity_key="自主民主党三重県第五支部", pref_code="00")
            e_recv4 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党三重県第四支部", entity_key="自由民主党三重県第四支部", pref_code="24")
            sync_clusters_from_entities(conn)

            for eid, nm, pc in (
                (e_send, "自由民主党三重県支部連合会", "24"),
                (e_recv, "自由民主党三重県四日市市第三支部", "24"),
                (e_send2, "自由民主党京都府第五選挙区支部", "26"),
                (e_recv2, "本田太郎政策研究所", "26"),
                (e_recv4, "自由民主党三重県第四支部", "24"),
            ):
                conn.execute("INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, '政党の支部', ?)", (eid, nm, pc))
            for ruid, eid in ((1, e_send), (2, e_recv), (3, e_send2), (4, e_recv2), (5, e_recv4)):
                conn.execute("INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label) VALUES (?, ?, 'R7', '令和7年')", (ruid, eid))

            # Layer 2A: form_15 + form_16 pair with truncated payee -> receiver anchored
            conn.execute("INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate) VALUES ('2-5-1', 2, 5, ?, '政治団体', '交付金', '自由民主党三重県支部連合会', 520000, '2025-06-16', 0)", (e_send,))
            conn.execute("INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate) VALUES ('1-15-1', 1, 15, '政治活動費', '寄附・交付金', '自由民主党三重県四日市市', '政治団体', '', ?, 520000, '2025-06-16', 0)", (e_trunc,))
            conn.execute("INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate) VALUES ('1-16-1', 1, 16, '政治活動費', '寄附・交付金', '自由民主党三重県四日市市', '政治団体', '', ?, 520000, '2025-06-16', 0)", (e_trunc,))
            # Another unrelated date still references e_trunc -> e_trunc MUST NOT be globally merged!
            conn.execute("INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate) VALUES ('1-16-2', 1, 16, '政治活動費', '寄附・交付金', '自由民主党三重県四日市市', '政治団体', '', ?, 99999, '2025-07-07', 0)", (e_trunc,))

            # Layer 3: both sides garbled on mutual (2025-01-10, 3000000)
            conn.execute("INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate) VALUES ('3-15-1', 3, 15, '政治活動費', '寄附・交付金', '本田太郞政策研究所', '政治団体', '', ?, 3000000, '2025-01-10', 0)", (e_garb_s,))
            conn.execute("INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate) VALUES ('4-7-1', 4, 7, ?, '政治団体', '政治団体', '自由民主党京都府第五選挙区支', 3000000, '2025-01-10', 0)", (e_garb_r,))

            # Guard test: ordinal conflict 第五 vs 第四 on same date/amount MUST NOT be overwritten
            conn.execute("INSERT INTO core_expense_lines(line_uid, report_uid, form_no, expense_group, category, payee_name, recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate) VALUES ('5-15-1', 5, 15, '政治活動費', '寄附・交付金', '自由民主党三重県支部連合会', '政治団体', '', ?, 100000, '2025-01-31', 0)", (e_send,))
            conn.execute("INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate) VALUES ('1-7-1', 1, 7, ?, '政治団体', '政治団体', '自主民主党三重県第五支部', 100000, '2025-01-31', 0)", (e_bad5,))

            res = reconcile_inter_org_transfers_by_date_amount(conn, fiscal_year="R7", muni_full=muni_full)
            self.assertEqual(res["layer2a_tx_fixed"], 1)
            self.assertEqual(res["layer2a_lines_fixed"], 2)
            self.assertEqual(res["layer3_pairs_fixed"], 1)
            self.assertEqual(res["rejected_guard"], 1)

            # Layer 2A updated both form_15 and form_16 lines
            rows_2a = conn.execute("SELECT line_uid, payee_name, recipient_org_entity_id FROM core_expense_lines WHERE line_uid IN ('1-15-1', '1-16-1') ORDER BY line_uid").fetchall()
            self.assertEqual(rows_2a, [("1-15-1", "自由民主党三重県四日市市第三支部", e_recv), ("1-16-1", "自由民主党三重県四日市市第三支部", e_recv)])
            # Unmatched date line sharing e_trunc stays untouched & e_trunc is NOT merged in entity_clusters!
            row_keep = conn.execute("SELECT payee_name, payee_entity_id FROM core_expense_lines WHERE line_uid='1-16-2'").fetchone()
            self.assertEqual(row_keep, ("自由民主党三重県四日市市", e_trunc))
            self.assertEqual(resolve_unique_entity_id(conn, e_trunc), e_trunc)

            # Layer 3 updated both sides
            row_l3_exp = conn.execute("SELECT payee_name, recipient_org_entity_id FROM core_expense_lines WHERE line_uid='3-15-1'").fetchone()
            row_l3_inc = conn.execute("SELECT payer_name, donor_entity_id FROM core_income_lines WHERE line_uid='4-7-1'").fetchone()
            self.assertEqual(row_l3_exp, ("本田太郎政策研究所", e_recv2))
            self.assertEqual(row_l3_inc, ("自由民主党京都府第五選挙区支部", e_send2))

            # Ordinal conflict stayed untouched
            row_bad5 = conn.execute("SELECT payer_name, donor_entity_id FROM core_income_lines WHERE line_uid='1-7-1'").fetchone()
            self.assertEqual(row_bad5, ("自主民主党三重県第五支部", e_bad5))

            ior = build_inter_org_reconciliation(conn, fiscal_year="R7")
            self.assertGreaterEqual(ior["matched"], 1)
        finally:
            conn.close()

    def test_drop165_form17_cascade_guard_amount_cells_and_org_keys(self) -> None:
        from pipeline.base_db.metadata import resolve_report_page_forms
        from pipeline.forms.amount_cells import extract_row_amount_candidates, join_split_amount_cells
        from pipeline.org_matching import build_political_org_reconcile_key, normalize_political_org_ocr_name
        from pipeline.core_etl import _is_ditto_token

        # 1. resolve_report_page_forms must NOT cascade 7 -> 17 after a false form=10 page
        pages = [
            {"part_no": 1, "page_no": 1, "detected_form_no": 1, "row_form_no": None, "is_attachment": 0, "has_rows": False, "raw_text_hint": "表紙"},
            {"part_no": 1, "page_no": 2, "detected_form_no": 2, "row_form_no": None, "is_attachment": 0, "has_rows": True, "raw_text_hint": "収支の総括表"},
            {"part_no": 1, "page_no": 3, "detected_form_no": 10, "row_form_no": None, "is_attachment": 0, "has_rows": True, "raw_text_hint": "政治資金パーティー"},
        ]
        for pno in range(4, 24):
            pages.append({
                "part_no": 1, "page_no": pno, "detected_form_no": 7, "row_form_no": None,
                "is_attachment": 0, "has_rows": True, "raw_text_hint": "(7) 寄附の内訳 その他の寄附",
            })
        pages.extend([
            {"part_no": 1, "page_no": 24, "detected_form_no": 13, "row_form_no": None, "is_attachment": 0, "has_rows": True, "raw_text_hint": "(13) 支出の総括表"},
            {"part_no": 1, "page_no": 25, "detected_form_no": 15, "row_form_no": None, "is_attachment": 0, "has_rows": True, "raw_text_hint": "(15) 政治活動費の内訳"},
            {"part_no": 1, "page_no": 26, "detected_form_no": 17, "row_form_no": None, "is_attachment": 0, "has_rows": False, "raw_text_hint": "(17) 資産等の有無 土地 建物 預金"},
            {"part_no": 1, "page_no": 27, "detected_form_no": 20, "row_form_no": None, "is_attachment": 0, "has_rows": False, "raw_text_hint": "宣誓書"},
        ])
        resolved = resolve_report_page_forms(pages)
        self.assertEqual(resolved.count(7), 20)
        self.assertEqual(resolved.count(17), 1)
        self.assertEqual(resolved[-4:], [13, 15, 17, 20])

        # 2. 3-digit delimited grid >=4-digit cell handling
        self.assertEqual(join_split_amount_cells(["1 8 0 1", "0 0 0"]), 80000)
        self.assertEqual(join_split_amount_cells(["1.4 2 4", "P 0 0 0"]), 24000)
        self.assertEqual(join_split_amount_cells(["1 110 1", "0 0 0"]), 110000)
        self.assertEqual(join_split_amount_cells(["1 12 0 1", "0 0 0"]), 20000)
        self.assertEqual(join_split_amount_cells(["213 1", "9 4 7"]), 213947)
        self.assertEqual(join_split_amount_cells(["7", "1 0 0 0", "0 0 0"]), 7000000)
        self.assertEqual(join_split_amount_cells(["2 0 6 9", "3 7 3"]), 2069373)
        self.assertEqual(join_split_amount_cells(["2 3 6 5 1", "6 1 8"]), 23651618)
        self.assertIn(80000, extract_row_amount_candidates(["1 8 0 1", "0 0 0"]))

        # 3. Hyphen reconcile key, party 覚->党 OCR rule, and ASCII ditto tokens
        self.assertEqual(
            build_political_org_reconcile_key("あけど亮太後援会-明新会-"),
            build_political_org_reconcile_key("あけど亮太後援会明新会"),
        )
        self.assertEqual(normalize_political_org_ocr_name("未来創造覚"), "未来創造党")
        self.assertEqual(normalize_political_org_ocr_name("日木養豚振興政治連盟"), "日本養豚振興政治連盟")
        self.assertTrue(_is_ditto_token("II"))
        self.assertTrue(_is_ditto_token("FF"))
        self.assertTrue(_is_ditto_token("ff"))

        # 4. _recover_legacy_detail_fields_from_raw restores "〃" on form_15 ditto rows when payer is None
        from pipeline.base_db.inserters import _recover_legacy_detail_fields_from_raw
        rec_payer, _rec_amt, _rec_dstr, rec_addr, _rec_occ, _rec_item, rec_stale = _recover_legacy_detail_fields_from_raw(
            15, 'II | 120,000,000 | 令和7年6月16日 | II | II', None, 120000000, '令和7年6月16日', None, None, 'II'
        )
        self.assertEqual(rec_payer, "〃")
        self.assertEqual(rec_addr, "〃")
        self.assertTrue(rec_stale)

    def test_drop166_form15_split_date_recovery_kokumin_seiji_and_corp_exclusion(self) -> None:
        from pipeline.base_db.inserters import _recover_legacy_detail_fields_from_raw
        from pipeline.core_etl import (
            _is_clear_political_org_name,
            build_inter_org_reconciliation,
            init_core_schema,
            sync_clusters_from_entities,
        )
        from pipeline.domain import infer_recipient_type
        from pipeline.entity_id.registry import register_or_get_entity
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. Split-cell / inline date / dotted date / leaked-date-amount recovery on form_15
        p1, a1, d1, _ad1, _o1, _i1, st1 = _recover_legacy_detail_fields_from_raw(
            15,
            "寄 付 | 5,000,000 | 7 | 4 | 3 | 一般財団法人 国民政治協会 | 東京都千代田区平河町2-6-1",
            None,
            5000000,
            None,
            None,
            None,
            "寄 付",
        )
        self.assertEqual((p1, a1, d1, st1), ("一般財団法人 国民政治協会", 5000000, "R7/4/3", True))

        p2, a2, d2, _ad2, _o2, _i2, st2 = _recover_legacy_detail_fields_from_raw(
            15,
            "〃 | 2.500.000 | 7 | 12 | 18 | 一般財団法人 国民政治協会 | 東京都千代田区",
            None,
            71218,
            None,
            None,
            None,
            "〃",
        )
        self.assertEqual((p2, a2, d2, st2), ("一般財団法人 国民政治協会", 2500000, "R7/12/18", True))

        p3, a3, d3, _ad3, _o3, _i3, st3 = _recover_legacy_detail_fields_from_raw(
            15,
            "寄付 | 100,000,000 | 7 10 | 8一般財団法人国民政治協会 | 東京都千代田区平河町2-6-1",
            None,
            100000000,
            None,
            None,
            None,
            "寄付",
        )
        self.assertEqual((p3, a3, d3, st3), ("一般財団法人国民政治協会", 100000000, "R7/10/8", True))

        p4, a4, d4, _ad4, _o4, _i4, st4 = _recover_legacy_detail_fields_from_raw(
            15,
            "寄附 | 5,000,0000 | 7 | 4 | 25 | 一般財団法人 国民政治協会 | 東京都千代田区",
            None,
            None,
            None,
            None,
            None,
            "寄附",
        )
        self.assertEqual((p4, a4, d4, st4), ("一般財団法人 国民政治協会", 5000000, "R7/4/25", True))

        p5, a5, d5, _ad5, _o5, _i5, st5 = _recover_legacy_detail_fields_from_raw(
            15,
            "寄附 | 200,000 R7 | 2 28 一般財団法人国民政治協会 | 東京都千代田区",
            None,
            200000,
            None,
            None,
            None,
            "寄附",
        )
        self.assertEqual((p5, a5, d5, st5), ("一般財団法人国民政治協会", 200000, "R7/2/28", True))

        # 2. Prefectural branches & OCR variants of 国民政治協会 unify to 一般財団法人国民政治協会 (政治団体)
        for raw_nm in (
            "一般財団法人国民政治協会岡山県支部",
            "(一財)国民政治協会富山県支部",
            "国民政治協会鳥取県支部",
            "一版財団法人国民政治協会富山県支部",
            "一般財団法人国民政治協会千葉県支部。",
            "ギ般財回法人国民政治場会長崎県",
        ):
            self.assertEqual(normalize_political_org_ocr_name(raw_nm), "一般財団法人国民政治協会", raw_nm)
            self.assertEqual(infer_recipient_type(raw_nm), "政治団体", raw_nm)

        # 3. Non-political trade associations labeled 法人その他の団体 must not enter inter-org reconciliation
        self.assertFalse(_is_clear_political_org_name("香川県建設業協会高松支部"))
        self.assertFalse(_is_clear_political_org_name("静岡県トラック運送事業経営者連盟"))
        self.assertTrue(_is_clear_political_org_name("栃木県建設業協会政治連盟"))

        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)
            e_recv = register_or_get_entity(
                conn, entity_type="political_org", canonical_name="一般財団法人国民政治協会",
                entity_key="一般財団法人国民政治協会", pref_code="00",
            )
            e_trade = register_or_get_entity(
                conn, entity_type="political_org", canonical_name="香川県建設業協会高松支部",
                entity_key="香川県建設業協会高松支部", pref_code="37",
            )
            e_pol = register_or_get_entity(
                conn, entity_type="political_org", canonical_name="栃木県建設業協会政治連盟",
                entity_key="栃木県建設業協会政治連盟", pref_code="09",
            )
            sync_clusters_from_entities(conn)
            conn.execute(
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, '一般財団法人国民政治協会', '政治資金団体', '00')",
                (e_recv,),
            )
            conn.execute(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label) VALUES (9410, ?, 'R7', '令和7年')",
                (e_recv,),
            )
            conn.execute(
                "INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate) VALUES ('9410-7-1', 9410, 7, ?, '法人その他の団体', '法人その他の団体', '香川県建設業協会高松支部', 120000, '2025-05-01', 0)",
                (e_trade,),
            )
            conn.execute(
                "INSERT INTO core_income_lines(line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate) VALUES ('9410-7-2', 9410, 7, ?, '政治団体', '政治団体', '栃木県建設業協会政治連盟', 200000, '2025-06-16', 0)",
                (e_pol,),
            )
            ior = build_inter_org_reconciliation(conn, fiscal_year="R7")
            self.assertEqual(ior["total_pairs"], 1)
            self.assertEqual(ior["counterparty_report_missing"], 1)
        finally:
            conn.close()

    def test_drop167_kokumin_anchor_entity_collision_and_japanese_month_day(self) -> None:
        from pipeline.base_db.inserters import _parse_compact_reiwa_date, _recover_legacy_detail_fields_from_raw
        from pipeline.core_etl import _EntityIndex, reconcile_political_org_clusters
        from pipeline.entity_id.registry import init_cluster_schema
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. Start-anchored _KOKUMIN_SEIJI_KYOKAI_RE normalizes branch OCR noise without swallowing stacked cells
        for raw_nm in (
            "(一財) 国民政治協会岐阜支部",
            "一般財団法人国民政治協会大分",
            "一般財団法人国民政治協会大分 県支県",
            "(財)国民政治協会鹿児島県児児児児県県児児児島児島県鹿島島",
            "(一財)国民政治協会福岡県支部 197",
            "一般財団法人国民政治協会北海道 支部",
        ):
            self.assertEqual(normalize_political_org_ocr_name(raw_nm), "一般財団法人国民政治協会", raw_nm)

        stacked = "自由民主党参議院比例区第九十 九支部 - 自由民主党本部 自民党広島県支部連合会 (一財)国民政治協会"
        self.assertNotEqual(normalize_political_org_ocr_name(stacked), "一般財団法人国民政治協会")
        self.assertIn("自由民主党参議院比例区", normalize_political_org_ocr_name(stacked))

        # 2. EntityIndex rejects stale D... collisions sharing only 3 common chars (e.g. 民/政/治)
        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            init_cluster_schema(conn)
            now = "2026-12-25T00:00:00Z"
            ent_rows = [
                ("D000000023438", "political_org", "一般財団法人国民政治協会", "一般財団法人国民政治協会", "東京都", "00", "", "active", now, now),
                ("D000000021698", "political_org", "自由民主党愛媛県四国中央市第三支部", "自由民主党愛媛県四国中央市第三支部", "愛媛県", "38", "", "active", now, now),
                ("D000000006459", "political_org", "一般財団法人国民政治協会岐阜支部", "一般財団法人国民政治協会岐阜支部", "岐阜県", "21", "", "active", now, now),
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
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES ('D000000023438', '一般財団法人国民政治協会', '政治資金団体', '00')"
            )
            idx = _EntityIndex(conn)
            self.assertFalse(
                idx.is_compatible_existing_entity("D000000021698", "political_org", "一般財団法人国民政治協会福島県支部")
            )
            self.assertTrue(
                idx.is_compatible_existing_entity("D000000006459", "political_org", "一般財団法人国民政治協会岐阜支部")
            )

            # reconcile_political_org_clusters merges regional branch entity into national HQ D000000023438
            reconcile_political_org_clusters(conn, muni_full=set(), muni_stems=set())
            root = conn.execute(
                "SELECT unique_entity_id FROM entity_clusters WHERE entity_id='D000000006459'"
            ).fetchone()[0]
            self.assertEqual(root, "D000000023438")
        finally:
            conn.close()

        # 3. Japanese month-day date parsing & form_15 recovery (uid=13893) + header guard
        self.assertEqual(_parse_compact_reiwa_date("8月8日"), "R7/8/8")
        self.assertEqual(_parse_compact_reiwa_date("7年6月30日"), "R7/6/30")
        self.assertEqual(_parse_compact_reiwa_date("令和7年8月8日"), "R7/8/8")
        p_rec, a_rec, d_rec, _ad_rec, _o_rec, _i_rec, st_rec = _recover_legacy_detail_fields_from_raw(
            15,
            "〃 | 3 0 0 | 0 0 0 | 8月8日 | 一般財団法人国民政治協会 鹿児島県支部 | 鹿児島市真砂町52番地2号",
            None,
            300000,
            None,
            None,
            None,
            "寄附・交付金",
        )
        self.assertEqual((p_rec, a_rec, d_rec, st_rec), ("一般財団法人国民政治協会 鹿児島県支部", 300000, "R7/8/8", True))

        p_hdr, _a_hdr, _d_hdr, _ad_hdr, _o_hdr, _i_hdr, st_hdr = _recover_legacy_detail_fields_from_raw(
            15,
            "行番号 | 支 出 項 目 | S | 額 | 年 月 日 | 交付金の供与を受けた | 主たる事務所の所在地 | 考備",
            None,
            None,
            None,
            None,
            None,
            None,
        )
        self.assertIsNone(p_hdr)
        self.assertFalse(st_hdr)

    def test_drop170_dedup_vertical_rule_dates_subtotals_and_leaks(self) -> None:
        from pipeline.base_db.inserters import (
            _parse_compact_reiwa_date,
            _recover_legacy_detail_fields_from_raw,
            repair_vertical_rule_amount_from_raw_text,
        )
        from pipeline.base_db.metadata import _classify_row_kind
        from pipeline.core_etl import (
            build_inter_org_reconciliation,
            deduplicate_form16_and_grant_duplicates,
            init_core_schema,
            sync_clusters_from_entities,
        )
        from pipeline.entity_id.registry import register_or_get_entity
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. Vertical-rule billion-yen amount repair (and guards against genuine amounts)
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "177 | 支部政党交付金 | 1 1 1 | 2 | 0 0 0 | 0 0 0 | R7/4/25 | 日本維新の会衆議院大阪府第19選挙区支部",
                1112000000,
            ),
            2000000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "5 | 郵便代 | 1 | 1 1 1 | 1 1 0 | 0 0 0 | R7/2/17 | 日本郵便(株)",
                1111110000,
            ),
            110000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "155 | WEB広告配信費 | 1 | 4 2 | 7 9 0 | 0 0 0 | R7/12/25 | (株)ジェイアール東日本企画",
                142790000,
            ),
            142790000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text(
                "22 | 党勢拡大協力金 | 1 1 1 1 | 1 1 1 | 2 0 0 | R7/12/26 | 自由民主党氷見市支部",
                1111111200,
            ),
            1111111200,  # g2=='111' intentionally left for visual check (actual ¥111,200)
        )

        # 2. Reiwa kanji / LDP vertical-bar date parsing + ambiguous month anchor + form_16 recovery
        self.assertEqual(_parse_compact_reiwa_date("令 7. 1.31"), "R7/1/31")
        self.assertEqual(_parse_compact_reiwa_date("71 7 10"), "R7/7/10")
        p_j, a_j, d_j, _ad_j, _o_j, _i_j, st_j = _recover_legacy_detail_fields_from_raw(
            15,
            "支部交付金 | 5 3 6 | 3 9 5 | 令 7. 1.31 | 日本共産党東京都中央地区委員会 | 中央区入船3-4-2",
            None,
            536395,
            None,
            None,
            None,
            "支部交付金",
        )
        self.assertEqual((p_j, a_j, d_j, st_j), ("日本共産党東京都中央地区委員会", 536395, "R7/1/31", True))

        p_amb, a_amb, d_amb, _ad_amb, _o_amb, _i_amb, st_amb = _recover_legacy_detail_fields_from_raw(
            15,
            "遊説及び旅費交通費 | 1 | 2 9 6 | 1 1 0 | 7 111 28 | (株) 国会内店 | 東京都千代田区永田町1-7-1",
            None,
            1296110,
            None,
            None,
            None,
            "遊説及び旅費交通費",
        )
        self.assertEqual((p_amb, a_amb, d_amb, st_amb), ("(株) 国会内店", 1296110, "R7/11/28", True))  # Drop 188: fused vertical-rule month '111' -> '11'

        p_16, a_16, d_16, _ad_16, _o_16, _i_16, st_16 = _recover_legacy_detail_fields_from_raw(
            16,
            "寄附交付金 | 2 | 0 0 0 | 0 0 0 | 7 4 30 | 自由民主党東京都第十九選挙区支部 | 東京都小平市",
            None,
            None,
            None,
            None,
            None,
            "寄附交付金",
        )
        self.assertEqual((p_16, a_16, d_16, st_16), ("自由民主党東京都第十九選挙区支部", 2000000, "R7/4/30", True))

        # Date string must never be accepted as recovered payee
        p_dt, _a_dt, _d_dt, _ad_dt, _o_dt, _i_dt, st_dt = _recover_legacy_detail_fields_from_raw(
            15,
            "雑費 | 259,782 | R6/8/25 | R6/8/26 | 郵便局",
            "15",
            259782,
            None,
            None,
            None,
            "雑費",
        )
        self.assertEqual(p_dt, "郵便局")
        self.assertTrue(st_dt)
        p_dt2, _a_dt2, _d_dt2, _ad_dt2, _o_dt2, _i_dt2, st_dt2 = _recover_legacy_detail_fields_from_raw(
            15,
            "雑費 | 259,782 | R6/8/25 | R6/8/26",
            "15",
            259782,
            None,
            None,
            None,
            "雑費",
        )
        self.assertEqual(p_dt2, "15")
        self.assertFalse(st_dt2)

        # 3. Subtotal / instruction footer filter
        self.assertEqual(
            _classify_row_kind({"row_kind": "detail", "raw_text": "この頁のハ記 | 1 | 4 3 9 | 5 4 0"}),
            "page_subtotal",
        )
        self.assertEqual(
            _classify_row_kind({"row_kind": "detail", "payer_or_payee": "このの計", "amount": 1000}),
            "page_subtotal",
        )
        self.assertEqual(
            _classify_row_kind({"row_kind": "detail", "raw_text": "2 0 0 | 0 0 0 | 最後の頁に記載してください"}),
            "page_subtotal",
        )

        # 4. OCR typo fixes & place-name protection
        self.assertEqual(normalize_political_org_ocr_name("小明堂"), "公明党")
        self.assertEqual(normalize_political_org_ocr_name("自由元主党神奈川県第十九"), "自由民主党神奈川県第十九")
        self.assertEqual(normalize_political_org_ocr_name("比例又第七十九文部"), "比例区第七十九支部")
        self.assertEqual(normalize_political_org_ocr_name("自由民主党大阪府第四選挙区支望"), "自由民主党大阪府第四選挙区支部")
        self.assertEqual(normalize_political_org_ocr_name("自由民主党山口県支部連合公"), "自由民主党山口県支部連合会")
        self.assertEqual(normalize_political_org_ocr_name("大分県目田市"), "大分県目田市")

        # 5. form_15/form_16 dedup + misclassified その16 page dedup + commercial ad safety + bare-person leak guard
        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            conn.execute(
                """
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY,
                    file_id INTEGER,
                    page_no INTEGER,
                    address_raw TEXT,
                    row_kind TEXT
                )
                """
            )
            e_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党", entity_key="公明党", pref_code="13")
            e_br = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党東京都本部", entity_key="公明党東京都本部", pref_code="13")
            e_br2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党神奈川県本部", entity_key="公明党神奈川県本部", pref_code="14")
            e_br3 = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党千葉県本部", entity_key="公明党千葉県本部", pref_code="12")
            e_corp = register_or_get_entity(conn, entity_type="unidentified_corp", canonical_name="グーグル合同会社", entity_key="グーグル合同会社", pref_code="13")
            e_person_mistag = register_or_get_entity(conn, entity_type="political_org", canonical_name="大串正樹", entity_key="大串正樹", pref_code="00")
            sync_clusters_from_entities(conn)

            conn.executemany(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, parse_status) VALUES (?, ?, 'R7', '令和7年', 'ok')",
                [(1, e_hq), (2, e_br)],
            )
            conn.executemany(
                "INSERT INTO form_15_political_expenses(id, file_id, page_no, address_raw, row_kind) VALUES (?, ?, ?, ?, 'detail')",
                [
                    (1, 10, 1, "東京都新宿区",),
                    (2, 10, 2, "神奈川県横浜市",),
                    (3, 10, 3, "千葉県千葉市",),
                    (4, 10, 4, "東京都港区",),
                    # Page 20 is misclassified その16 duplicating rows 1..3
                    (11, 10, 20, "1",),
                    (12, 10, 20, "2",),
                    (13, 10, 20, "3",),
                    # Page 21 repeats commercial vendor グーグル合同会社 (must NOT be removed!)
                    (21, 10, 21, "東京都港区",),
                    (22, 10, 21, "東京都港区",),
                    (23, 10, 21, "東京都港区",),
                ],
            )
            conn.executemany(
                """
                INSERT INTO core_expense_lines(
                    line_uid, report_uid, form_no, expense_group, category, payee_name,
                    recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate
                ) VALUES (?, 1, ?, '政治活動費', '寄附・交付金', ?, ?, ?, ?, ?, ?, 0)
                """,
                [
                    ("1-15-1", 15, "公明党東京都本部", "政治団体", e_br, e_br, 1000000, "2025-02-14"),
                    ("1-15-2", 15, "公明党神奈川県本部", "政治団体", e_br2, e_br2, 2000000, "2025-02-14"),
                    ("1-15-3", 15, "公明党千葉県本部", "政治団体", e_br3, e_br3, 3000000, "2025-02-14"),
                    ("1-15-4", 15, "グーグル合同会社", "法人その他の団体", "", e_corp, 500000, "2025-03-01"),
                    # Overlapping form_16 (blank date!) -> deleted
                    ("1-16-101", 16, "公明党東京都本部", "政治団体", e_br, e_br, 1000000, ""),
                    # Genuine form_16-only -> preserved!
                    ("1-16-102", 16, "公明党東京都本部", "政治団体", e_br, e_br, 777000, "2025-09-01"),
                    # Misclassified その16 page inside form_15 -> deleted
                    ("1-15-11", 15, "公明党東京都本部", "政治団体", e_br, e_br, 1000000, "2025-02-14"),
                    ("1-15-12", 15, "公明党神奈川県本部", "政治団体", e_br2, e_br2, 2000000, ""),
                    ("1-15-13", 15, "公明党千葉県本部", "政治団体", e_br3, e_br3, 3000000, "2025-02-14"),
                    # Commercial ad repeats on page 21 -> preserved!
                    ("1-15-21", 15, "グーグル合同会社", "法人その他の団体", "", e_corp, 500000, "2025-03-01"),
                    ("1-15-22", 15, "グーグル合同会社", "法人その他の団体", "", e_corp, 500000, "2025-03-01"),
                    ("1-15-23", 15, "グーグル合同会社", "法人その他の団体", "", e_corp, 500000, "2025-03-01"),
                ],
            )
            conn.executemany(
                """
                INSERT INTO core_income_lines(
                    line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate
                ) VALUES (?, 2, ?, ?, ?, '交付金', ?, ?, '2025-02-14', 0)
                """,
                [
                    ("2-5-1", 5, e_hq, "政治団体", "公明党", 1000000),
                    ("2-5-2", 5, e_hq, "政治団体", "公明党", 777000),
                    # Mistagged personal name donor (must NOT leak into reconciliation!)
                    ("2-7-1", 7, e_person_mistag, "政治団体", "大串正樹", 500000),
                ],
            )
            dd = deduplicate_form16_and_grant_duplicates(conn, fiscal_year="R7")
            self.assertEqual(dd["form16_overlap_deleted"], 1)
            self.assertEqual(dd["form15_misclassified_f16_deleted"], 3)
            self.assertEqual(dd["misclassified_pages"], 1)
            kept = {r[0] for r in conn.execute("SELECT line_uid FROM core_expense_lines").fetchall()}
            self.assertIn("1-16-102", kept)
            self.assertIn("1-15-21", kept)
            self.assertIn("1-15-22", kept)
            self.assertIn("1-15-23", kept)
            self.assertNotIn("1-16-101", kept)
            self.assertNotIn("1-15-11", kept)

            rc = build_inter_org_reconciliation(conn, fiscal_year="R7")
            self.assertEqual(rc["matched"], 1)
            leaked_cnt = conn.execute(
                "SELECT COUNT(*) FROM core_inter_org_reconciliation WHERE sender_name = '大串正樹'"
            ).fetchone()[0]
            self.assertEqual(leaked_cnt, 0)
        finally:
            conn.close()

    def test_drop171_entity_guards_vr3grp_dedup_and_ocr_fixes(self) -> None:
        from pipeline.base_db.inserters import repair_vertical_rule_amount_from_raw_text
        from pipeline.base_db.metadata import _classify_row_kind
        from pipeline.core_etl import (
            _EntityIndex,
            _is_non_entity_reference_name,
            deduplicate_form16_and_grant_duplicates,
        )
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. Extended vertical-rule 4-group (unit-header/dot) & 3-group (1 1 1 / spaced 1 1d) repairs
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支出 | 十億 1 1 1 | 百万 6 | 干 7 8 2 | 円 2 9 6 | R7/4/25 | テスト", 1116782296),
            6_782_296,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支出 | 1. 1 1 | 1 | 0 0 0 | 0 0 0 | R7/4/25 | テスト", 1111000000),
            1_000_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支部交付金 | 1 1 1 | 6 5 0 | 0 0 0 | R7/5/1 | テスト", 111650000),
            650_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支部政党交付金 | 1 11 | 0 0 0 | 0 0 0 | R7/6/25 | テスト", 111000000),
            1_000_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支部交付金 | 1 12 | 1 6 9 | 5 1 0 | R7/6/25 | テスト", 112169510),
            2_169_510,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支部交付金 | 1 1 5 | 0 0 0 | 0 0 0 | R7/6/25 | テスト", 115000000),
            5_000_000,
        )
        # Compact '115' (no internal whitespace) MUST NOT be stripped!
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("支部交付金 | 115 | 0 0 0 | 0 0 0 | R7/6/25 | テスト", 115000000),
            115_000_000,
        )

        # 2. OCR normalization (連合令/連合合/garbage tails/zero-width) & place-name protection
        self.assertEqual(normalize_political_org_ocr_name("国民民主党香川県総支部連合令"), "国民民主党香川県総支部連合会")
        self.assertEqual(normalize_political_org_ocr_name("国民民主党和歌山県総支部連合合"), "国民民主党和歌山県総支部連合会")
        self.assertEqual(normalize_political_org_ocr_name("日本維新の会大阪府総支部口上砿ガハ人大白白鉛上角"), "日本維新の会大阪府総支部")
        self.assertEqual(normalize_political_org_ocr_name("日本維新の会衆議院大阪府第16選挙区支部製造館町の人"), "日本維新の会衆議院大阪府第16選挙区支部")
        self.assertEqual(normalize_political_org_ocr_name("れいわ新選組衆議院岐阜県第3区総支部\u200b"), "れいわ新選組衆議院岐阜県第3区総支部")
        self.assertEqual(normalize_political_org_ocr_name("立憲民主党埼玉県第3区総支部{"), "立憲民主党埼玉県第3区総支部")
        self.assertEqual(normalize_political_org_ocr_name("大分県目田市"), "大分県目田市")

        # 3. Form-title header leak guards
        self.assertTrue(_is_non_entity_reference_name("の15"))
        self.assertTrue(_is_non_entity_reference_name("その15"))
        self.assertEqual(_classify_row_kind({"row_kind": "detail", "payer_or_payee": "の15", "amount": 100}), "page_subtotal")
        self.assertEqual(_classify_row_kind({"row_kind": "detail", "payer_or_payee": "その15", "date_str": "R7/1/1", "amount": 100}), "detail")

        # 4. _EntityIndex structural conflict guards
        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)
            e_hokkaido = register_or_get_entity(conn, entity_type="political_org", canonical_name="参政党北海道支部連合会", entity_key="参政党北海道支部連合会", pref_code="01")
            e_ldp_1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党東京都第一選挙区支部", entity_key="自由民主党東京都第一選挙区支部", pref_code="13")
            e_ldp_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党東京都支部連合会", entity_key="自由民主党東京都支部連合会", pref_code="13")
            e_ldp_shugi = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党東京都衆議院比例区支部", entity_key="自由民主党東京都衆議院比例区支部", pref_code="13")
            e_dpfp_kagawa = register_or_get_entity(conn, entity_type="political_org", canonical_name="国民民主党香川県総支部連合会", entity_key="国民民主党香川県総支部連合会", pref_code="37")
            idx = _EntityIndex(conn)
            # Reject cross-prefecture, cross-ordinal, ordinal-vs-連合会, cross-house, cross-party
            self.assertFalse(idx.is_compatible_existing_entity(e_hokkaido, "political_org", "参政党神奈川県支部連合会"))
            self.assertFalse(idx.is_compatible_existing_entity(e_ldp_1, "political_org", "自由民主党東京都第二選挙区支部"))
            self.assertFalse(idx.is_compatible_existing_entity(e_ldp_hq, "political_org", "自由民主党東京都第十選挙区支部"))
            self.assertFalse(idx.is_compatible_existing_entity(e_ldp_shugi, "political_org", "自由民主党東京都参議院比例区支部"))
            self.assertFalse(idx.is_compatible_existing_entity(e_ldp_hq, "political_org", "立憲民主党東京都支部連合会"))
            # Accept same-org OCR variant
            self.assertTrue(idx.is_compatible_existing_entity(e_dpfp_kagawa, "political_org", "国民民主党香川県総支部連合令"))
        finally:
            conn.close()

        # 5. Enhanced deduplicate_form16_and_grant_duplicates
        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            conn.execute(
                """
                CREATE TABLE form_15_political_expenses (
                    id INTEGER PRIMARY KEY,
                    file_id INTEGER,
                    page_no INTEGER,
                    address_raw TEXT,
                    purpose_raw TEXT,
                    row_kind TEXT
                )
                """
            )
            e_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党", entity_key="自由民主党", pref_code="13")
            e_b1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党北海道第一選挙区支部", entity_key="自由民主党北海道第一選挙区支部", pref_code="01")
            e_b2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党北海道第二選挙区支部", entity_key="自由民主党北海道第二選挙区支部", pref_code="01")
            e_b3 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党北海道第三選挙区支部", entity_key="自由民主党北海道第三選挙区支部", pref_code="01")
            e_frag = register_or_get_entity(conn, entity_type="political_org", canonical_name="区支部", entity_key="区支部", pref_code="00")
            e_km = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党山梨県本部", entity_key="公明党山梨県本部", pref_code="19")
            e_km_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="公明党本部", entity_key="公明党本部", pref_code="13")
            sync_clusters_from_entities(conn)

            conn.executemany(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, parse_status) VALUES (?, ?, 'R7', '令和7年', 'ok')",
                [(1, e_hq), (2, e_km)],
            )
            conn.executemany(
                "INSERT INTO form_15_political_expenses(id, file_id, page_no, address_raw, purpose_raw, row_kind) VALUES (?, ?, ?, ?, ?, 'detail')",
                [
                    # Report 1: clean form_15 rows + truncated form_16 fragment + misclassified その16 with corrupted-amount copy
                    (1, 10, 1, "北海道札幌市", "交付金"),
                    (2, 10, 1, "北海道旭川市", "交付金"),
                    (3, 10, 1, "北海道函館市", "交付金"),
                    (4, 10, 2, "北海道小樽市", "交付金"),
                    # Page 20: misclassified その16 (rows 11-13 match exact; row 14 has corrupted amount 131M but addr='227' page ref!)
                    (11, 10, 20, "1", ""),
                    (12, 10, 20, "2", ""),
                    (13, 10, 20, "3", ""),
                    (14, 10, 20, "227", ""),
                    # Report 2: 2-row clean form_15 (25/09/01) + 2-row misclassified その16 (R7/9/1, NULL purpose)
                    (21, 20, 1, "東京都新宿区", "上納金"),
                    (22, 20, 1, "山梨県甲府市", "総支部交付金"),
                    (31, 20, 2, "1", ""),
                    (32, 20, 2, "2", ""),
                ],
            )
            conn.executemany(
                """
                INSERT INTO core_expense_lines(
                    line_uid, report_uid, form_no, expense_group, category, payee_name,
                    recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate
                ) VALUES (?, ?, ?, '政治活動費', '寄附・交付金', ?, '政治団体', ?, ?, ?, ?, 0)
                """,
                [
                    ("1-15-1", 1, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 1000000, "R7.5.12"),
                    ("1-15-2", 1, 15, "自由民主党北海道第二選挙区支部", e_b2, e_b2, 2000000, "R7.5.12"),
                    ("1-15-3", 1, 15, "自由民主党北海道第三選挙区支部", e_b3, e_b3, 3000000, "R7.5.12"),
                    ("1-15-4", 1, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 5000000, "R7.5.12"),
                    # Truncated form_16 fragment matching row 1-15-4 on (ruid, amt, norm_dt) + suffix '区支部'
                    ("1-16-99", 1, 16, "区支部", e_frag, e_frag, 5000000, "2025/05/12"),
                    # Misclassified その16 page (with corrupted row 1-15-14!)
                    ("1-15-11", 1, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 1000000, "2025-05-12"),
                    ("1-15-12", 1, 15, "自由民主党北海道第二選挙区支部", e_b2, e_b2, 2000000, "2025-05-12"),
                    ("1-15-13", 1, 15, "自由民主党北海道第三選挙区支部", e_b3, e_b3, 3000000, "2025-05-12"),
                    ("1-15-14", 1, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 131000000, "2025-05-12"),
                    # Report 2: 25/09/01 vs R7/9/1 + NULL purpose switch
                    ("2-15-21", 2, 15, "公明党本部", e_km_hq, e_km_hq, 3193300, "25/09/30"),
                    ("2-15-22", 2, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 240000, "25/09/01"),
                    ("2-15-31", 2, 15, "公明党本部", e_km_hq, e_km_hq, 3193300, "R7/9/30"),
                    ("2-15-32", 2, 15, "自由民主党北海道第一選挙区支部", e_b1, e_b1, 240000, "R7/9/1"),
                ],
            )
            dd = deduplicate_form16_and_grant_duplicates(conn, fiscal_year="R7")
            self.assertEqual(dd["form16_overlap_deleted"], 1)
            self.assertEqual(dd["form15_misclassified_f16_deleted"], 6)
            self.assertEqual(dd["misclassified_pages"], 2)
            kept = {r[0] for r in conn.execute("SELECT line_uid FROM core_expense_lines").fetchall()}
            self.assertEqual(kept, {"1-15-1", "1-15-2", "1-15-3", "1-15-4", "2-15-21", "2-15-22"})
        finally:
            conn.close()

    def test_drop172_comma_zero_leaked_year_vr5grp_form05_and_ocr(self) -> None:
        from pipeline.base_db.inserters import (
            _recover_legacy_detail_fields_from_raw,
            repair_comma_extra_zero_amount_from_raw_text,
            repair_leaked_reiwa_year_amount_from_raw_text,
            repair_vertical_rule_amount_from_raw_text,
        )
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. Comma extra-zero 10x repair
        self.assertEqual(
            repair_comma_extra_zero_amount_from_raw_text("705 | 寄附交付金 | 14,037,0000 | R7/12/5 | 国民民主党", 140_370_000),
            14_037_000,
        )
        self.assertEqual(
            repair_comma_extra_zero_amount_from_raw_text("128 | 寄附交付金 | 7,000,0000 | R7/8/14 | 自由民主党", 70_000_000),
            7_000_000,
        )
        self.assertEqual(
            repair_comma_extra_zero_amount_from_raw_text("16 | 寄附交付金 | 50,0000 | R7/10/11 | 自由民主党", 500_000),
            50_000,
        )
        self.assertEqual(
            repair_comma_extra_zero_amount_from_raw_text("1 | 寄附交付金 | 1,000,000 | R7/4/1 | テスト", 1_000_000),
            1_000_000,
        )

        # 2. Leaked Reiwa year repair (Shape A1 split boxed, Shape A2 inline, and genuine 1,750,007 protected)
        self.assertEqual(
            repair_leaked_reiwa_year_amount_from_raw_text("立憲民主党本部 | 2 | 5 | 0 0 | 0 0 | 0 | 07 | 04 18 | 東京都千代田区", 250_000_007),
            (2_500_000, "R7/4/18"),
        )
        self.assertEqual(
            repair_leaked_reiwa_year_amount_from_raw_text("耕隆会 | 150,000 R7 | 4 25 ビル3階 | 佐藤", 1_500_007),
            (150_000, None),
        )
        self.assertEqual(
            repair_leaked_reiwa_year_amount_from_raw_text("83 | 交付金 | 1,750,007 | R7/8/31 | 上同", 1_750_007),
            (1_750_007, None),
        )

        # 3. 5-group VR & PNG-verified spaced '1 d 1' VR
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("4 | 支部総会助成費 | 1 1 1 | 1 1 | 4 7 | 0 0 0 | R7/4/5 | テスト", 1_111_147_000),
            47_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("24 | 新幹線代 | 1 1 | 1 1 | 2 3 | 8 4 0 | R7/10/4 | 東海旅客鉄道", 111_123_840),
            23_840,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("416 | 交付金 | 1 6 1 | 4 5 0 | 9 8 1 | R7/9/30 | 日本共産党福岡県委員会", 161_450_981),
            6_450_981,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("716 | 支部活動費 | 1 5 1 | 0 0 0 | 0 0 0 | R7/5/30- | 立憲民主党神奈川県総支部連合会", 151_000_000),
            5_000_000,
        )

        # 4. form_05 date + leaked-date amount recovery & form_15 9-digit left-cell recovery
        _p5, a5, d5, _ad5, _o5, _i5, _st5 = _recover_legacy_detail_fields_from_raw(
            5,
            "01 | 立憲民主党本部 | 1.00000 | R | 7.1.31 | 東京都千代田区永田町1-11-1",
            "立憲民主党本部",
            7131,
            None,
            None,
            None,
            None,
        )
        self.assertEqual(d5, "R7/1/31")
        self.assertIsNone(a5)

        _p15, a15, d15, _ad15, _o15, _i15, _st15 = _recover_legacy_detail_fields_from_raw(
            15,
            "47 | 寄附金 | 1 1 1 | 1 4 0 | 0 0 0 | 0 0 0 | R7/12/1 | 日本維新の会国会議員団 | 東京都千代田区永田町2-17-3-503",
            "日本維新の会国会議員団",
            None,
            "R7/12/1",
            None,
            None,
            "寄附金",
        )
        self.assertEqual(a15, 140_000_000)
        self.assertEqual(d15, "R7/12/1")

        # 5. 国会議員団 OCR noise tail cleanup
        self.assertEqual(
            normalize_political_org_ocr_name("日本維新の会国会議員団 ロナル氏ハ人由技紳士士地球の組米工業"),
            "日本維新の会国会議員団",
        )
        self.assertEqual(
            normalize_political_org_ocr_name("日本維新の会国会議員団 口上泌部の人会議始し町中国以下第一部"),
            "日本維新の会国会議員団",
        )

    def test_drop173_pass4_loans_short_g2_vr_form07_boxed_and_footers(self) -> None:
        from pipeline.base_db.inserters import (
            _recover_legacy_detail_fields_from_raw,
            repair_comma_extra_zero_amount_from_raw_text,
            repair_vertical_rule_amount_from_raw_text,
        )
        from pipeline.base_db.metadata import _classify_row_kind
        from pipeline.core_etl import (
            build_inter_org_reconciliation,
            deduplicate_form16_and_grant_duplicates,
        )

        # 1. Middle-comma extra zero & short-g2 / 1d1 VR repairs
        self.assertEqual(
            repair_comma_extra_zero_amount_from_raw_text("163 | 寄附交付金 | 6,0000, 000 | R7/4/15 | テスト", 60_000_000),
            6_000_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("1 | 寄附 | 1 1 1 | 5 0 | 0 0 0 | R7/4/1 | テスト", 11_150_000),
            50_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("116 | 支部活動費 | 1 1 1 1 | 2 9 | 0 0 0 | R7/4/30 | テスト", 111_129_000),
            29_000,
        )
        self.assertEqual(
            repair_vertical_rule_amount_from_raw_text("496 | 支部活動費 | 12 1 | 5 0 0 | 0 0 0 | R7/4/18 | テスト", 121_500_000),
            2_500_000,
        )

        # 2. form_07 single-digit boxed recovery (8 cells -> 50,000,000)
        _p7, a7, _d7, _ad7, _o7, _i7, _st7 = _recover_legacy_detail_fields_from_raw(
            7,
            "石丸伸二後援会 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | R7.1.10 | 東京都港区高輪4-11-23 | 石丸伸二",
            "石丸伸二後援会",
            None,
            "R7.1.10",
            None,
            None,
            None,
        )
        self.assertEqual(a7, 50_000_000)

        # 3. Footer/instruction/bare-attachment reclassification
        self.assertEqual(_classify_row_kind({"row_kind": "detail", "raw_text": "このROTH | 570000 | からの年間5万円を超える寄附は個別に記載"}), "page_subtotal")
        self.assertEqual(_classify_row_kind({"row_kind": "detail", "raw_text": "50000000 | 万円以上の(国会議員関係政治団体"}), "page_subtotal")
        self.assertEqual(_classify_row_kind({"row_kind": "detail", "payer_or_payee": "別紙明細", "amount": 149000763}), "page_subtotal")

        # 4. Phase A Pass 4 corrupted-amount form_16 sweep + inter-org loan exclusion
        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            e_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト党", entity_key="テスト党", pref_code="13")
            e_b1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト党支部1", entity_key="テスト党支部1", pref_code="01")
            e_b2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト党支部2", entity_key="テスト党支部2", pref_code="02")
            e_b3 = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト党支部3", entity_key="テスト党支部3", pref_code="03")
            e_b4 = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト党支部4", entity_key="テスト党支部4", pref_code="04")
            sync_clusters_from_entities(conn)
            conn.executemany(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, parse_status) VALUES (?, ?, 'R7', '令和7年', 'ok')",
                [(1, e_hq), (2, e_b4)],
            )
            conn.executemany(
                """
                INSERT INTO core_expense_lines(
                    line_uid, report_uid, form_no, expense_group, category, purpose, payee_name,
                    recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate
                ) VALUES (?, 1, ?, '政治活動費', '寄附・交付金', ?, ?, '政治団体', ?, ?, ?, ?, 0)
                """,
                [
                    ("1-15-1", 15, "交付金", "テスト党支部1", e_b1, e_b1, 1000000, "R7/4/1"),
                    ("1-15-2", 15, "交付金", "テスト党支部2", e_b2, e_b2, 2000000, "R7/4/1"),
                    ("1-15-3", 15, "交付金", "テスト党支部3", e_b3, e_b3, 3000000, "R7/4/1"),
                    ("1-15-4", 15, "交付金", "テスト党支部4", e_b4, e_b4, 5000000, "R7/4/17"),
                    # Exact overlaps (3 -> triggers Pass 4)
                    ("1-16-1", 16, "交付金", "テスト党支部1", e_b1, e_b1, 1000000, "2025-04-01"),
                    ("1-16-2", 16, "交付金", "テスト党支部2", e_b2, e_b2, 2000000, "2025-04-01"),
                    ("1-16-3", 16, "交付金", "テスト党支部3", e_b3, e_b3, 3000000, "2025-04-01"),
                    # Corrupted-amount duplicate matching unconsumed 1-15-4 on (ruid=1, e_b4, R7/4/17) -> deleted by Pass 4!
                    ("1-16-4", 16, "交付金", "テスト党支部4", e_b4, e_b4, 151000000, "R7.4.17"),
                    # Genuine form_16-only on a different date -> preserved!
                    ("1-16-5", 16, "交付金", "テスト党支部4", e_b4, e_b4, 7000000, "R7.6.14"),
                    # Loan line -> kept in core_expense_lines, excluded from inter-org reconciliation!
                    ("1-15-99", 15, "貸付金", "テスト党支部4", e_b4, e_b4, 57000000, "R7.6.25"),
                ],
            )
            conn.execute(
                """
                INSERT INTO core_income_lines(
                    line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate
                ) VALUES ('2-5-1', 2, 5, ?, '政治団体', '交付金', 'テスト党', 12000000, 'R7/4/17', 0)
                """,
                (e_hq,),
            )
            dd = deduplicate_form16_and_grant_duplicates(conn, fiscal_year="R7")
            self.assertEqual(dd["form16_corrupted_amt_deleted"], 1)
            self.assertEqual(dd["form16_overlap_deleted"], 4)
            kept = {r[0] for r in conn.execute("SELECT line_uid FROM core_expense_lines").fetchall()}
            self.assertNotIn("1-16-4", kept)
            self.assertIn("1-16-5", kept)
            self.assertIn("1-15-99", kept)

            build_inter_org_reconciliation(conn, fiscal_year="R7")
            row_p = conn.execute(
                "SELECT sender_amount, receiver_amount, match_status FROM core_inter_org_reconciliation WHERE sender_unique_entity_id=? AND receiver_unique_entity_id=?",
                (e_hq, e_b4),
            ).fetchone()
            # 5M + 7M = 12M (loan 57M excluded!) == 12M receiver -> matched!
            self.assertEqual(row_p, (12_000_000, 12_000_000, "matched"))
        finally:
            conn.close()

    def test_drop176_step1_structural_reconciliation_and_homonym_guard(self) -> None:
        from pipeline.core_etl import (
            _extract_strict_clean_box_amount,
            build_inter_org_reconciliation,
            deduplicate_form16_and_grant_duplicates,
            reconcile_political_org_clusters,
        )
        from pipeline.core_schema import init_core_schema
        from pipeline.entity_id.registry import register_or_get_entity, sync_clusters_from_entities

        # 1. Strict clean box amount helper rejects 10/11/100/111 leading boxes
        self.assertEqual(_extract_strict_clean_box_amount("798 | 寄附交付金 | 6 2 | 5 0 0 | 0 0 0 | R7/6/2 | 立憲民主党東京都総支部連合会"), 62_500_000)
        self.assertIsNone(_extract_strict_clean_box_amount("1 | 交付金 | 1 11 | 2 0 0 | 0 0 0 | R7/1/17 | 支部"))
        self.assertIsNone(_extract_strict_clean_box_amount("1 | 交付金 | 10 | 5 0 0 | 0 0 0 | R7/1/17 | 支部"))

        conn = sqlite3.connect(":memory:")
        try:
            init_core_schema(conn)
            conn.execute(
                "CREATE TABLE form_15_political_expenses (id INTEGER PRIMARY KEY, file_id INTEGER, page_no INTEGER, address_raw TEXT, row_kind TEXT DEFAULT 'detail', raw_text TEXT)"
            )
            conn.execute("CREATE TABLE form_16_grants_detail (id INTEGER PRIMARY KEY, raw_text TEXT)")
            now = "2026-12-26T00:00:00Z"
            e_hq = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト中央党", entity_key="テスト中央党", pref_code="00")
            e_s1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党大和支部", entity_key="自由民主党大和支部#19", pref_code="19")
            e_s2 = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党大和支部", entity_key="自由民主党大和支部#32", pref_code="32")
            e_b1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="テスト東京都連", entity_key="テスト東京都連", pref_code="13")
            sync_clusters_from_entities(conn)
            conn.executemany(
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, '政党の支部', ?)",
                [(e_hq, "テスト中央党", "00"), (e_s1, "自由民主党大和支部", "19"), (e_s2, "自由民主党大和支部", "32"), (e_b1, "テスト東京都連", "13")],
            )
            # Simulate an unwanted cross-prefecture merge -> post-guard must split it back!
            conn.execute("UPDATE entity_clusters SET unique_entity_id = ?, reason = 'wave1_exact_norm_dedup' WHERE entity_id = ?", (e_s1, e_s2))
            conn.execute("INSERT INTO unique_entity_redirects(old_unique_entity_id, new_unique_entity_id, reason, merged_at) VALUES (?, ?, 'wave1_exact_norm_dedup', ?)", (e_s2, e_s1, now))
            rc_res = reconcile_political_org_clusters(conn, org_map={e_s1: (e_s1, "自由民主党大和支部", "19"), e_s2: (e_s2, "自由民主党大和支部", "32")})
            self.assertEqual(rc_res["cross_pref_homonym_split"], 1)
            self.assertEqual(conn.execute("SELECT unique_entity_id FROM entity_clusters WHERE entity_id=?", (e_s2,)).fetchone()[0], e_s2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM unique_entity_redirects WHERE old_unique_entity_id=?", (e_s2,)).fetchone()[0], 0)

            # Reports: e_b1 has superseded prior-year teiki03 report (uid=20) AND current R7 teiki07 report (uid=21)
            conn.executemany(
                "INSERT INTO core_reports(report_uid, org_entity_id, fiscal_year, fiscal_year_label, source_pdf_name, parse_status) VALUES (?, ?, 'R7', '令和7年', ?, 'ok')",
                [
                    (10, e_hq, "2025_総務省_テスト中央党.pdf"),
                    (20, e_b1, "2025_山梨県_テスト東京都連_001teiki03.pdf"),
                    (21, e_b1, "2025_山梨県_テスト東京都連_002teiki07.pdf"),
                ],
            )
            # Dirty form_15 (62,000) repaired from clean form_16 (62,500,000) + Pillar 1 filter checks
            conn.execute("INSERT INTO form_15_political_expenses(id, file_id, page_no, address_raw, row_kind, raw_text) VALUES (101, 1, 1, '', 'detail', '740 | 支部活動費 | 6 2 | 1 510 0 1 | 0 0 0 | R7/6/2 | テスト東京都連')")
            conn.execute("INSERT INTO form_16_grants_detail(id, raw_text) VALUES (201, '798 | 寄附交付金 | 6 2 | 5 0 0 | 0 0 0 | R7/6/2 | テスト東京都連')")
            conn.executemany(
                """
                INSERT INTO core_expense_lines(
                    line_uid, report_uid, form_no, expense_group, category, purpose, payee_name,
                    recipient_type, recipient_org_entity_id, payee_entity_id, amount, transaction_date, is_other_aggregate
                ) VALUES (?, 10, ?, '政治活動費', ?, ?, 'テスト東京都連', '政治団体', ?, ?, ?, ?, 0)
                """,
                [
                    ("10-15-101", 15, "寄附・交付金", "支部活動費", e_b1, e_b1, 62_000, "R7/6/2"),
                    ("10-16-201", 16, "寄附・交付金", "寄附・交付金", e_b1, e_b1, 62_500_000, "R7/6/2"),
                    # Misclassified JCP-style grant (purpose='交付金' under 機関紙誌...) -> MUST KEEP!
                    ("10-15-102", 15, "機関紙誌の発行その他の事業費", "交付金", e_b1, e_b1, 1_000_000, "R7/7/1"),
                    # Non-transfer commercial printing under 機関紙誌... -> MUST EXCLUDE from sender_agg!
                    ("10-15-103", 15, "機関紙誌の発行その他の事業費", "ポスター印刷代", e_b1, e_b1, 9_999_999, "R7/7/2"),
                    # Leaked aggregate row -> MUST EXCLUDE from sender_agg!
                    ("10-15-104", 15, "その他の経費", "その他のその他の経費", e_b1, e_b1, 8_888_888, "R7/7/3"),
                    # Ordinary expense form_14 -> MUST EXCLUDE from sender_agg!
                    ("10-14-105", 14, "事務所費", "家賃", e_b1, e_b1, 500_000, "R7/7/4"),
                ],
            )
            conn.executemany(
                """
                INSERT INTO core_income_lines(
                    line_uid, report_uid, form_no, donor_entity_id, donor_type, category, payer_name, amount, transaction_date, is_other_aggregate
                ) VALUES (?, ?, 5, ?, '政治団体', '交付金', 'テスト中央党', ?, ?, 0)
                """,
                [
                    ("20-5-1", 20, e_hq, 55_555_555, "R3/5/1"),  # superseded R3 report -> MUST EXCLUDE!
                    ("21-5-1", 21, e_hq, 63_500_000, "R7/6/2"),  # current R7 report -> MUST KEEP!
                ],
            )
            dd = deduplicate_form16_and_grant_duplicates(conn, fiscal_year="R7")
            self.assertEqual(dd["form15_repaired_from_clean_form16"], 1)
            self.assertEqual(conn.execute("SELECT amount FROM core_expense_lines WHERE line_uid='10-15-101'").fetchone()[0], 62_500_000)

            build_inter_org_reconciliation(conn, fiscal_year="R7")
            row = conn.execute(
                "SELECT sender_amount, receiver_amount, match_status FROM core_inter_org_reconciliation WHERE sender_unique_entity_id=? AND receiver_unique_entity_id=?",
                (e_hq, e_b1),
            ).fetchone()
            # 62.5M (repaired from f16) + 1.0M (交付金 kept!) == 63.5M (R7 only; R3 excluded!) -> matched!
            self.assertEqual(row, (63_500_000, 63_500_000, "matched"))
        finally:
            conn.close()

    def test_drop178_ocr_normalization_slot_er_and_source_error(self) -> None:
        from pipeline.core_etl import _evaluate_transfer_name_safety, reconcile_political_org_clusters
        from pipeline.exporters import compute_summary_discrepancy_metrics
        from pipeline.org_matching import normalize_political_org_ocr_name

        # 1. OCR typo normalization
        self.assertEqual(normalize_political_org_ocr_name("自由民三党神奈川県参議院比例区第七一五支部"), "自由民主党神奈川県参議院比例区第七一五支部")
        self.assertEqual(normalize_political_org_ocr_name("公明覚'"), "公明党")
        self.assertEqual(normalize_political_org_ocr_name("広島県蓮剤師連盟"), "広島県薬剤師連盟")
        self.assertEqual(normalize_political_org_ocr_name("東京税理土政治連盟"), "東京税理士政治連盟")
        self.assertEqual(normalize_political_org_ocr_name("自由民主党広島県部連合会"), "自由民主党広島県支部連合会")

        # 2. Truncated federation transfer safety pass
        reason, score = _evaluate_transfer_name_safety(
            "全日本電機・電子・情報関連産",
            False,
            {"org_name": "電機連合政治活動委員会", "rep_name": "", "trs_name": ""},
            set(),
        )
        self.assertEqual(reason, "PASS_TRUNCATED_FEDERATION")
        self.assertGreaterEqual(score, 0.85)

        # 3. Structured party-branch slot ER & source_error 3-way classification
        conn = sqlite3.connect(":memory:")
        try:
            init_base_db_schema(conn)
            init_core_schema(conn)
            e_fed = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党広島県支部連合会", entity_key="jimin_hiro_fed", pref_code="34")
            e_fed_typo = register_or_get_entity(conn, entity_type="political_org", canonical_name="自由民主党広島県部連合会", entity_key="jimin_hiro_fed_typo", pref_code="34")
            e_hr1 = register_or_get_entity(conn, entity_type="political_org", canonical_name="立憲民主党東京都第1区総支部", entity_key="cdp_t1", pref_code="13")
            e_hr1_alt = register_or_get_entity(conn, entity_type="political_org", canonical_name="立憲民主党東京都衆議院小選挙区第1総支部", entity_key="cdp_t1_alt", pref_code="00")
            e_hr2_diff = register_or_get_entity(conn, entity_type="political_org", canonical_name="立憲民主党東京都第2区総支部", entity_key="cdp_t2_diff", pref_code="13")
            e_stem_diff = register_or_get_entity(conn, entity_type="political_org", canonical_name="立憲民主党東京都第1区総支部青年局", entity_key="cdp_t1_youth", pref_code="13")
            sync_clusters_from_entities(conn)
            conn.executemany(
                "INSERT INTO core_organizations(entity_id, org_name, org_category, pref_code) VALUES (?, ?, '政党の支部', ?)",
                [(e_fed, "自由民主党広島県支部連合会", "34"), (e_hr1, "立憲民主党東京都第1区総支部", "13")],
            )
            reconcile_political_org_clusters(
                conn,
                org_map={
                    e_fed: (e_fed, "自由民主党広島県支部連合会", "34"),
                    e_hr1: (e_hr1, "立憲民主党東京都第1区総支部", "13"),
                },
            )
            self.assertEqual(resolve_unique_entity_id(conn, e_fed_typo), e_fed)
            self.assertEqual(resolve_unique_entity_id(conn, e_hr1_alt), e_hr1)
            # Different ordinal / non-empty remaining stem must NOT merge
            self.assertEqual(resolve_unique_entity_id(conn, e_hr2_diff), e_hr2_diff)
            self.assertEqual(resolve_unique_entity_id(conn, e_stem_diff), e_stem_diff)

            # source_error stored in core_reports & 3-way mutually exclusive classification in exporters.py
            from pipeline.exporters import populate_public_quality_org_coverage
            import tempfile

            conn.execute(
                """
                INSERT INTO core_reports(
                    report_uid, org_entity_id, fiscal_year, fiscal_year_label,
                    income_current_year, total_expense, dues_amount,
                    verified_status, source_error_note, parse_status
                ) VALUES (4911, ?, 'R7', '令和7年', 748456, 0, 700056, 'source_error', '公開原本上の不整合', 'ok')
                """,
                (e_hr1,),
            )
            conn.execute(
                """
                INSERT INTO core_reports(
                    report_uid, org_entity_id, fiscal_year, fiscal_year_label,
                    income_current_year, total_expense, dues_amount,
                    verified_status, source_error_note, parse_status
                ) VALUES (4912, ?, 'R7', '令和7年', 100000, 0, 100000, 'verified', '', 'ok')
                """,
                (e_fed,),
            )
            with tempfile.TemporaryDirectory() as td:
                src_p = str(Path(td) / "src.db")
                src_c = sqlite3.connect(src_p)
                try:
                    src_c.execute("CREATE TABLE core_prefectures(pref_code TEXT PRIMARY KEY, pref_name TEXT)")
                    src_c.execute("INSERT INTO core_prefectures VALUES ('13', '東京都')")
                    src_c.execute(
                        """
                        CREATE TABLE r7_org_catalog(
                            fiscal_year TEXT, org_key TEXT, pref_code TEXT, official_org_name TEXT,
                            org_category TEXT, is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                            status TEXT, report_uid INTEGER
                        )
                        """
                    )
                    src_c.executemany(
                        "INSERT INTO r7_org_catalog VALUES ('R7', ?, '13', ?, '政党の支部', 0, 0, 'digitized', ?)",
                        [("k1", "立憲民主党東京都第1区総支部", 4911), ("k2", "自由民主党広島県支部連合会", 4912)],
                    )
                    src_c.commit()
                finally:
                    src_c.close()

                dst_c = sqlite3.connect(":memory:")
                try:
                    dst_c.execute(
                        """
                        CREATE TABLE reports(
                            report_uid INTEGER PRIMARY KEY, org_unique_entity_id TEXT, fiscal_year TEXT,
                            income_current_year INTEGER, total_expense INTEGER,
                            dues_amount INTEGER, donation_individual INTEGER, donation_corp INTEGER,
                            donation_political_org INTEGER, donation_anonymous INTEGER,
                            business_income_total INTEGER, loan_income_total INTEGER,
                            grant_income_total INTEGER, other_income_total INTEGER,
                            ordinary_expense_total INTEGER, political_expense_total INTEGER,
                            verified_status TEXT
                        )
                        """
                    )
                    dst_c.executemany(
                        "INSERT INTO reports VALUES (?, ?, 'R7', ?, 0, ?, 0,0,0,0,0,0,0,0,0,0, ?)",
                        [(4911, e_hr1, 748456, 700056, "source_error"), (4912, e_fed, 100000, 100000, "verified")],
                    )
                    dst_c.execute(
                        "CREATE TABLE organizations(unique_entity_id TEXT PRIMARY KEY, pref_code TEXT, org_category TEXT, is_fund_management_org INTEGER, is_diet_member_related_org INTEGER)"
                    )
                    dst_c.executemany(
                        "INSERT INTO organizations VALUES (?, '13', '政党の支部', 0, 0)",
                        [(e_hr1,), (e_fed,)],
                    )
                    populate_public_quality_org_coverage(dst_c, src_p, fiscal_year="R7")
                    row_cov = dst_c.execute(
                        "SELECT total_orgs, matched_orgs, source_error_orgs, adjusting_orgs FROM quality_org_coverage WHERE fiscal_year='R7' AND dimension='category' AND dim_key='政党の支部'"
                    ).fetchone()
                    self.assertEqual(row_cov, (2, 1, 1, 0))
                finally:
                    dst_c.close()
        finally:
            conn.close()

    def test_drop196_catalog_html_overrides_cover_checkbox_and_skips_base_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            data_js = str(tdir / "data.js")
            member_db_js = str(tdir / "member_name_db.json")
            pages_csv = str(tdir / "pages.csv")
            Path(data_js).write_text('window.DIET_DATA = {"members": []};\n', encoding="utf-8")
            Path(member_db_js).write_text(json.dumps({"members": [], "lookup_index": {}}), encoding="utf-8")
            Path(pages_csv).write_text("page_url\n", encoding="utf-8")

            conn = sqlite3.connect(str(tdir / "base.db"))
            try:
                init_base_db_schema(conn)
                e1 = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="テスト税理士政治連盟", entity_key="テスト税理士政治連盟", pref_code="13"
                )
                e2 = register_or_get_entity(
                    conn, entity_type="political_org", canonical_name="既存検証済支部", entity_key="既存検証済支部", pref_code="13"
                )
                conn.executemany(
                    """
                    INSERT INTO base_reports(report_uid, fiscal_year, pref_code, jurisdiction_type, report_group_key, org_name_listed, org_entity_id, filing_type, revision_no, is_active, created_at, updated_at)
                    VALUES (?, 'R7', '13', 'prefecture', ?, ?, ?, 'regular', 0, 1, 'now', 'now')
                    """,
                    [
                        (101, "R7|13|テスト税理士政治連盟|regular|0", "テスト税理士政治連盟", e1),
                        (102, "R7|13|既存検証済支部|regular|0", "既存検証済支部", e2),
                    ],
                )
                conn.executemany(
                    "INSERT INTO pdf_files(file_id, report_uid, part_no, total_parts, file_path, file_hash, total_pages, source_pdf_url, registered_at) VALUES (?, ?, 1, 1, ?, 'h', 1, ?, 'now')",
                    [
                        (101, 101, r"D:\Reports\2025\2025_東京都_テスト税理士政治連盟.pdf", "https://example.com/101.pdf"),
                        (102, 102, r"D:\Reports\2025\2025_東京都_既存検証済支部.pdf", "https://example.com/102.pdf"),
                    ],
                )
                conn.executemany(
                    "INSERT INTO page_jobs(job_id, file_id, page_no, form_no, status, updated_at) VALUES (?, ?, 1, 1, 'done', 'now')",
                    [(101, 101), (102, 102)],
                )
                # Noisy form_01_cover checkbox OCR falsely marks 101 as 政党の支部 + fm=1 + dm=1
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_party_branch, is_fund_mgmt_org, is_diet_clause_1) VALUES (101, 101, 101, 1, 0, 'now', 'テスト税理士政治連盟', 1, 1, 1)"
                )
                conn.execute(
                    "INSERT INTO form_01_cover(report_uid, file_id, job_id, page_no, row_index, extracted_at, org_name_raw, is_cat_party_branch) VALUES (102, 102, 102, 1, 0, 'now', '既存検証済支部', 1)"
                )
                conn.executemany(
                    "INSERT INTO form_02_summary(report_uid, file_id, job_id, page_no, row_index, extracted_at, total_income, income_current_year, total_expense, carry_over_prev, carry_over_next) VALUES (?, ?, ?, 1, 0, 'now', 1000, 1000, 0, 0, 1000)",
                    [(101, 101, 101), (102, 102, 102)],
                )
                conn.execute(
                    """
                    CREATE TABLE r7_org_catalog(
                        fiscal_year TEXT, org_key TEXT, pref_code TEXT, official_org_name TEXT,
                        org_category TEXT, is_fund_management_org INTEGER, is_diet_member_related_org INTEGER,
                        category_source TEXT, status TEXT, report_uid INTEGER, sample_pdf_name TEXT
                    )
                    """
                )
                conn.executemany(
                    "INSERT INTO r7_org_catalog VALUES ('R7', ?, '13', ?, ?, 0, 0, ?, 'digitized', ?, ?)",
                    [
                        ("k101", "テスト税理士政治連盟", "その他の政治団体", "html_title", None, "2025_東京都_テスト税理士政治連盟.pdf"),
                        ("k102", "既存検証済支部", "その他の政治団体", "base_db", 102, "2025_東京都_既存検証済支部.pdf"),
                    ],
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
                got101 = conn.execute(
                    "SELECT org_category, is_fund_management_org, is_diet_member_related_org, law_clause FROM core_organizations WHERE entity_id=?",
                    (e1,),
                ).fetchone()
                got102 = conn.execute(
                    "SELECT org_category, is_fund_management_org, is_diet_member_related_org FROM core_organizations WHERE entity_id=?",
                    (e2,),
                ).fetchone()
                # html_title overrides noisy checkbox OCR and clears law_clause
                self.assertEqual(got101, ("その他の政治団体", 0, 0, ""))
                # base_db row is NOT overridden
                self.assertEqual(got102, ("政党の支部", 0, 0))
            finally:
                conn.close()

    def test_drop233_counterparty_dedup_and_ocr_rules(self) -> None:
        from pipeline.cleansing.name import repair_political_org_ocr_misreads
        from pipeline.core_etl import reconcile_political_org_clusters

        cases = [
            ("自由民主党党本部", "自由民主党本部"),
            ("自由民主党北海道岩見沢市第一古邦", "自由民主党北海道岩見沢市第一支部"),
            ("自由民主党北海道空知総合振興局第一方部", "自由民主党北海道空知総合振興局第一支部"),
            ("自由民主党北海道留萌振興局第一寺部", "自由民主党北海道留萌振興局第一支部"),
            ("自由民主党大阪府第十九選挙区古如 X", "自由民主党大阪府第十九選挙区支部"),
            ("自由民主党長崎県長崎市第一支都", "自由民主党長崎県長崎市第一支部"),
            ("自由民主党福島県支部連合八", "自由民主党福島県支部連合会"),
            ("自由民主党岡山県支部連任云", "自由民主党岡山県支部連合会"),
            ("自由民主党茨城県支部連ト", "自由民主党茨城県支部連合会"),
            ("日本共産党佐賀県北部地区千日人", "日本共産党佐賀県北部地区委員会"),
            ("日本共産党佐賀県北部地区禾目", "日本共産党佐賀県北部地区委員会"),
            ("日本共産党佐賀県北部地区八日壬", "日本共産党佐賀県北部地区委員会"),
            ("自由民主党福島県田村市・田村郡第二支部へ", "自由民主党福島県田村市・田村郡第二支部"),
            ("E本保守党福岡支部", "日本保守党福岡支部"),
            ("コ民主党北海道支部連合会", "自由民主党北海道支部連合会"),
            ("自由民主党北海道函館市第部支一", "自由民主党北海道函館市第一支部"),
            ("大分県目田市", "大分県目田市"),
        ]
        for raw, expected in cases:
            self.assertEqual(repair_political_org_ocr_misreads(raw), expected, raw)

        from pipeline.cleansing.name import is_explicit_non_political_corp_name
        self.assertTrue(is_explicit_non_political_corp_name("東京四社営業委員会"))
        self.assertTrue(is_explicit_non_political_corp_name("熊本県畳工業組合"))
        self.assertFalse(is_explicit_non_political_corp_name("広島県電気工事工業組合政治連盟"))
        self.assertFalse(is_explicit_non_political_corp_name("自由民主党茨城県塗装工業組合支部"))

        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                """
                CREATE TABLE entities(
                    entity_id TEXT PRIMARY KEY,
                    entity_type TEXT,
                    canonical_name TEXT,
                    entity_key TEXT,
                    pref_code TEXT,
                    status TEXT,
                    updated_at TEXT
                )
                """
            )
            conn.execute("CREATE TABLE core_organizations(entity_id TEXT PRIMARY KEY, org_name TEXT, pref_code TEXT)")
            conn.execute("CREATE TABLE core_reports(report_uid INTEGER PRIMARY KEY, org_entity_id TEXT, fiscal_year TEXT)")
            conn.execute("CREATE TABLE core_income_lines(donor_entity_id TEXT, report_uid INTEGER)")
            conn.execute("CREATE TABLE core_expense_lines(recipient_org_entity_id TEXT, payee_entity_id TEXT, report_uid INTEGER)")
            now = "2027-01-02T00:00:00Z"
            rows = [
                # Safe pref-anchored merge (00 -> 14)
                ("D0001", "political_org", "自由民主党神奈川県第二選挙区支部", "k1", "00", "active", now),
                ("D0002", "political_org", "自由民主党神奈川県第二選挙区支部", "k1", "14", "active", now),
                # Rejected cross-pref conflict even with pref in name (25 vs 33)
                ("D0003", "political_org", "立憲民主党滋賀県参議院選挙区第1総支部", "k2", "25", "active", now),
                ("D0004", "political_org", "立憲民主党滋賀県参議院選挙区第1総支部", "k2", "33", "active", now),
                # Safe non-pref merge len>=6 (00 -> 13)
                ("D0005", "political_org", "テスト政治経済研究会", "k3", "00", "active", now),
                ("D0006", "political_org", "テスト政治経済研究会", "k3", "13", "active", now),
                # Rejected short generic name (len < 6)
                ("D0007", "political_org", "新風会", "k4", "00", "active", now),
                ("D0008", "political_org", "新風会", "k4", "13", "active", now),
                # Rejected non-pref cross-pref conflict (13 vs 27)
                ("D0009", "political_org", "全国テスト政策連盟", "k5", "13", "active", now),
                ("D0010", "political_org", "全国テスト政策連盟", "k5", "27", "active", now),
            ]
            conn.executemany("INSERT INTO entities VALUES (?,?,?,?,?,?,?)", rows)
            conn.execute("CREATE TABLE entity_clusters(entity_id TEXT PRIMARY KEY, unique_entity_id TEXT, reason TEXT, updated_at TEXT)")
            conn.executemany("INSERT INTO entity_clusters VALUES (?,?,?,?)", [(r[0], r[0], "initial", now) for r in rows])
            stats = reconcile_political_org_clusters(conn, org_map={}, muni_full=set(), muni_stems=set())
            self.assertEqual(stats["counterparty_pol_org_dedup_merged"], 2)
            clusters = {
                eid: uid
                for eid, uid in conn.execute("SELECT entity_id, unique_entity_id FROM entity_clusters").fetchall()
            }
            self.assertEqual(clusters.get("D0001"), "D0002")
            self.assertEqual(clusters.get("D0005"), "D0006")
            self.assertEqual(clusters.get("D0003"), "D0003")
            self.assertEqual(clusters.get("D0004"), "D0004")
            self.assertEqual(clusters.get("D0007"), "D0007")
            self.assertEqual(clusters.get("D0008"), "D0008")
            self.assertEqual(clusters.get("D0009"), "D0009")
            self.assertEqual(clusters.get("D0010"), "D0010")
        finally:
            conn.close()

    def test_drop234_itaiji_and_wave10_ocr_rules(self) -> None:
        from pipeline.cleansing.name import (
            is_explicit_non_political_corp_name,
            repair_political_org_ocr_misreads,
        )
        from pipeline.org_matching import build_political_org_reconcile_key

        # 1. Safe itaiji / CJK compatibility unification
        itaiji_pairs = [
            ("髙橋文明連合後援会", "高橋文明連合後援会"),
            ("山﨑あきのりと共に歩む・紋別を愛する市民の会", "山崎あきのりと共に歩む・紋別を愛する市民の会"),
            ("淺海洋一郞後援会", "浅海洋一郎後援会"),
            ("橫井雄一後援会", "横井雄一後援会"),
            ("沖繩県薬剤師連盟", "沖縄県薬剤師連盟"),
            ("髙谷ひろし後援会", "高谷ひろし後援会"),
            ("渡邊弘樹後援会", "渡辺弘樹後援会"),
            ("眞實榮增寬惠隆福祥羽諸都飯飼館鶴", "真実栄増寛恵隆福祥羽諸都飯飼館鶴"),
        ]
        for a, b in itaiji_pairs:
            self.assertEqual(build_political_org_reconcile_key(a), build_political_org_reconcile_key(b), (a, b))

        # 2. Wave 10 context-gated OCR repairs
        ocr_cases = [
            ("J 日本共産党兵庫県委員会", "日本共産党兵庫県委員会"),
            ("C 日本共産党沖縄県委員会", "日本共産党沖縄県委員会"),
            ("Q 自由民主党東京都八王子市第三十六支部", "自由民主党東京都八王子市第三十六支部"),
            ("0, 自由民主党佐賀県伊万里市第六支部", "自由民主党佐賀県伊万里市第六支部"),
            ("E本共産党名古屋千種・名東・守山地区委員会", "日本共産党名古屋千種・名東・守山地区委員会"),
            ("首由民主党茨城県支部連合会", "自由民主党茨城県支部連合会"),
            ("自由主党札幌支部連合会", "自由民主党札幌支部連合会"),
            ("日本共産党頁京都委員会", "日本共産党東京都委員会"),
            ("自由民主党頁京都三多摩総支部", "自由民主党東京都三多摩総支部"),
            ("自由民主党北海道ポーツク総合振興局第一支部", "自由民主党北海道オホーツク総合振興局第一支部"),
            ("自由民主党大分国支部連合会", "自由民主党大分県支部連合会"),
            ("日本維新の会衆『義院兵庫県第7選挙区支部", "日本維新の会衆議院兵庫県第7選挙区支部"),
            ("自由民主党佐賀県支那連合会", "自由民主党佐賀県支部連合会"),
            ("自由民主党長崎県支郡連合会", "自由民主党長崎県支部連合会"),
            ("自由民主党埼玉県文部連合会", "自由民主党埼玉県支部連合会"),
            ("自由民主党茨城県支方及連合会", "自由民主党茨城県支部連合会"),
            ("自由民主党山梨県務所連合会", "自由民主党山梨県支部連合会"),
            ("自由民主党大分県を部連合会", "自由民主党大分県支部連合会"),
            ("自由民主党熊本県市部連合会", "自由民主党熊本県支部連合会"),
            ("自由民主宅:東京都葛飾区第三十七支部", "自由民主党東京都葛飾区第三十七支部"),
            ("自由民主見東京都葛飾区第三十四支部", "自由民主党東京都葛飾区第三十四支部"),
            ("自由民説茨城県支部連合会", "自由民主党茨城県支部連合会"),
            ("自由民境山梨県支部連合会", "自由民主党山梨県支部連合会"),
            ("自由民衆党宮城県参議院比例区第十七支部", "自由民主党宮城県参議院比例区第十七支部"),
            ("日本酪農政治運盟", "日本酪農政治連盟"),
            ("那覇軍用地主政治団体 V", "那覇軍用地主政治団体"),
            ("日本商工連盟 J", "日本商工連盟"),
            ("全国旅館政治連盟 →", "全国旅館政治連盟"),
            ("全日本不動産政治連盟大分県支 #", "全日本不動産政治連盟大分県支"),
            ("横畑和幸後援会連合会一", "横畑和幸後援会連合会"),
            ("自由民主党今別町支部ヘ", "自由民主党今別町支部"),
            # Negative protections
            ("大分県目田市", "大分県目田市"),
            ("自由民主党青森県支部連合会", "自由民主党青森県支部連合会"),
            ("国民政治協会", "国民政治協会"),
        ]
        for raw, expected in ocr_cases:
            self.assertEqual(repair_political_org_ocr_misreads(raw), expected, raw)

        # 3. Wave 10 explicit non-political corp / public-body guards
        for non_pol in (
            "(福)浦添市社会福祉協議会",
            "羽村市教育委員会",
            "参議院事務局庶務部会計課",
            "大隅地区生コンクリート協同組合鹿屋支部",
            "東京都LPガス協会足立支部",
            "愛媛経済同友会",
            "JA市原市梨共同選果部会",
        ):
            self.assertTrue(is_explicit_non_political_corp_name(non_pol), non_pol)

        for protected in (
            "広島東部政経同友会",
            "国民政治協会",
            "全国LPガス政治連盟千葉県支部",
            "自由民主党青森県支部連合会",
            "自由民主党茨城県塗装工業組合支部",
            "広島県電気工事工業組合政治連盟",
        ):
            self.assertFalse(is_explicit_non_political_corp_name(protected), protected)


if __name__ == "__main__":
    unittest.main()
