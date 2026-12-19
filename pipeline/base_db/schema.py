# -*- coding: utf-8 -*-
"""Submodule `pipeline.base_db.schema` split from `pipeline/base_db.py` (Drop 99)."""

from __future__ import annotations

import csv
import json
import ntpath
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata
from .. import keys
from ..cleansing.address import clean_address
from ..cleansing.name import clean_name
from ..cleansing.occupation import clean_occupation, is_address_like_occupation
from ..diet_members_db import init_diet_members_schema
from ..domain import PREF_NAME_TO_CODE, strip_pdf_noise
from ..entity_id.registry import init_entity_schema, register_or_get_entity
from ..extractor import OcrEngineProtocol, _is_non_form_attachment, _looks_like_usable_text, extract_structured_form_page
from ..forms import (
    _DATE_CELL_RE,
    _match_form_by_title,
    classify_detail_page_category,
    detect_form_number,
    extract_row_amount_candidates,
)
from ..io_utils import safe_replace, utc_now_iso as _utc_now
from ..validator import resolve_amounts_subset_sum

PREF_CODE_TO_NAME: Dict[str, str] = {code: name for name, code in PREF_NAME_TO_CODE.items() if code != "00"}


BASE_FORM_TABLES: Tuple[str, ...] = (
    "form_01_cover",
    "form_02_summary",
    "form_03_business_income",
    "form_04_loans",
    "form_05_grant_income",
    "form_06_other_income",
    "form_07_donations",
    "form_08_donation_mediation",
    "form_09_anonymous_donations",
    "form_10_specified_parties",
    "form_11_party_payments",
    "form_12_party_mediation",
    "form_13_expense_summary",
    "form_14_ordinary_expenses",
    "form_15_political_expenses",
    "form_16_grants_detail",
    "form_17_asset_summary",
    "form_18_asset_details",
    "form_19_asset_usage",
    "form_20_oath",
    "form_1015_no_receipt",
    "form_1016_transfer_purpose",
)


FORM_NO_TO_TABLE: Dict[int, str] = {
    1: "form_01_cover",
    2: "form_02_summary",
    3: "form_03_business_income",
    4: "form_04_loans",
    5: "form_05_grant_income",
    6: "form_06_other_income",
    7: "form_07_donations",
    8: "form_08_donation_mediation",
    9: "form_09_anonymous_donations",
    10: "form_10_specified_parties",
    11: "form_11_party_payments",
    12: "form_12_party_mediation",
    13: "form_13_expense_summary",
    14: "form_14_ordinary_expenses",
    15: "form_15_political_expenses",
    16: "form_16_grants_detail",
    17: "form_17_asset_summary",
    18: "form_18_asset_details",
    19: "form_19_asset_usage",
    20: "form_20_oath",
    1015: "form_1015_no_receipt",
    1016: "form_1016_transfer_purpose",
}


ALL_BASE_EXPORT_OBJECTS: Tuple[str, ...] = (
    "base_reports",
    "pdf_files",
    "page_jobs",
    "base_diet_members",
    "base_diet_member_aliases",
    "base_diet_meta",
    "entities",
    "entity_id_aliases",
    "entity_sequences",
) + BASE_FORM_TABLES + ("v_base_report_summary",)


COLUMN_LOGICAL_NAMES: Dict[str, str] = {
    "id": "固有ID",
    "report_uid": "論理報告書ID",
    "file_id": "物理PDFファイルID",
    "job_id": "ページジョブID",
    "page_no": "ページ番号",
    "row_index": "ページ内行連番",
    "confidence": "OCR信頼度",
    "confidence_flags": "異常値警告フラグJSON",
    "raw_text": "原本認識テキスト",
    "extracted_at": "抽出日時",
    "fiscal_year": "対象会計年度",
    "fiscal_year_era": "対象年表記",
    "pref_code": "JIS都道府県コード",
    "jurisdiction_type": "届出先区分",
    "report_group_key": "分冊グルーピングキー",
    "org_name_listed": "公表一覧団体名",
    "org_entity_id": "政治団体13桁統合ID",
    "filing_type": "届出種別",
    "revision_no": "版番号",
    "is_active": "有効版フラグ",
    "published_batch_id": "公表バッチ識別子",
    "created_at": "登録日時",
    "updated_at": "最終更新日時",
    "part_no": "分冊番号",
    "total_parts": "分冊総数",
    "part_label": "分冊内訳ラベル",
    "file_path": "PDFファイルパス",
    "file_hash": "SHA-256ハッシュ",
    "total_pages": "総ページ数",
    "source_pdf_url": "公表PDF_URL",
    "registered_at": "登録日時",
    "form_no": "判定様式番号",
    "layout_variant": "レイアウト種別",
    "status": "処理状態",
    "retry_count": "再実行回数",
    "needs_review": "要目視確認フラグ",
    "error_message": "エラー詳細",
    "entity_id": "13桁統合エンティティID",
    "entity_type": "エンティティ種別",
    "canonical_name": "正規化代表名称",
    "entity_key": "名寄せ照合キー",
    "prefecture": "都道府県",
    "occupation": "職業",
    "diet_member_id": "国会議員ID",
    "corporate_number": "13桁法人番号",
    "private_address_key": "個人住所照合キー",
    "merged_into_id": "統合先ID",
    "old_entity_id": "旧エンティティID",
    "new_entity_id": "新エンティティID",
    "prefix": "IDプレフィックス",
    "next_seq": "次期採番値",
    "row_kind": "行種別",
    "org_name_raw": "政治団体の名称",
    "org_name_furigana": "ふりがな",
    "postal_code": "郵便番号",
    "office_address_raw": "主たる事務所の所在地",
    "cleaned_office_address": "正規化事務所所在地",
    "office_prefecture": "所在地都道府県",
    "representative_name_raw": "代表者の氏名",
    "treasurer_name_raw": "会計責任者の氏名",
    "org_code": "団体コード",
    "carry_over_prev_cover": "前年繰越額_表紙",
    "clerk_name_raw": "事務担当者の氏名",
    "phone_number_raw": "電話番号",
    "is_cat_party": "区分_政党",
    "is_cat_party_branch": "区分_政党の支部",
    "is_cat_fund_org": "区分_政治資金団体",
    "is_cat_law18_2": "区分_法第18条の2第1項団体",
    "is_cat_other": "区分_その他の政治団体",
    "is_cat_other_branch": "区分_その他の政治団体の支部",
    "is_area_multi_pref": "活動区域_2以上の都道府県の区域等",
    "is_area_single_pref": "活動区域_同一の都道府県の区域内",
    "is_fund_mgmt_org": "資金管理団体の指定の有無",
    "fund_mgmt_public_office": "資金管理団体_公職の種類",
    "fund_mgmt_office_status": "資金管理団体_現職候補者別",
    "fund_mgmt_notifier_name": "資金管理団体_届出者氏名",
    "fund_mgmt_period_start": "資金管理団体_指定開始年月日",
    "fund_mgmt_period_end": "資金管理団体_指定終了年月日",
    "is_diet_clause_1": "国会議員関係_1項1号",
    "is_diet_clause_2": "国会議員関係_1項2号",
    "is_diet_clause_3": "国会議員関係_1項3号",
    "is_diet_deemed": "国会議員関係_みなし団体",
    "diet_candidate_name": "公職の候補者の氏名",
    "diet_public_office": "公職の候補者_公職の種類",
    "diet_office_status": "公職の候補者_現職候補者別",
    "diet_candidates_json": "公職の候補者一覧JSON",
    "diet_special_period_start": "特例適用期間_開始",
    "diet_special_period_end": "特例適用期間_終了",
    "admin_stamps_json": "選管受付印情報JSON",
    "total_income": "収入総額",
    "carry_over_prev": "前年からの繰越額",
    "income_current_year": "本年の収入額",
    "total_expense": "支出総額",
    "carry_over_next": "翌年への繰越額",
    "dues_amount": "党費・会費金額",
    "dues_member_count": "党費・会費納入員数",
    "donation_individual": "個人からの寄附",
    "donation_specified": "うち特定寄附",
    "donation_corp": "法人その他の団体からの寄附",
    "donation_political_org": "政治団体からの寄附",
    "donation_subtotal": "寄附小計",
    "donation_mediated": "うちあっせんに係るもの",
    "donation_anonymous": "政党匿名寄附",
    "donation_total": "寄附合計",
    "donation_remarks": "収入・寄附備考",
    "business_income_total": "機関紙誌等事業収入合計",
    "specified_party_income": "特定パーティー対価収入",
    "party_over200k_income": "政治資金パーティー対価収入",
    "party_mediated_income": "パーティー対価あっせん収入",
    "loan_income_total": "借入金合計",
    "grant_income_total": "本部支部交付金収入合計",
    "other_income_total": "その他の収入合計",
    "other_income_under100k": "その他の収入_10万円未満計",
    "other_income_over100k": "その他の収入_10万円以上計",
    "ordinary_expense_total": "経常経費合計",
    "exp_personnel": "人件費",
    "exp_utility": "光熱水費",
    "exp_supplies": "備品・消耗品費",
    "exp_office": "事務所費",
    "political_expense_total": "政治活動費合計",
    "exp_org_activity": "組織活動費",
    "exp_election": "選挙関係費",
    "exp_business_total": "機関紙誌の発行その他の事業費合計",
    "exp_business_media": "機関紙誌の発行事業費",
    "exp_business_pr": "宣伝事業費",
    "exp_business_party": "政治資金パーティー開催事業費",
    "exp_business_other": "その他の事業費",
    "exp_research": "調査研究費",
    "exp_grants": "寄附・交付金",
    "exp_other": "その他の経費",
    "expense_remarks": "支出総括備考",
    "expense_grand_total": "支出合計",
    "remarks_json": "備考JSON",
    "business_type": "事業の種類",
    "amount": "金額",
    "remarks": "備考",
    "lender_name_raw": "借入先",
    "cleaned_name": "正規化氏名・名称",
    "name_entity_key": "氏名照合キー",
    "grantor_name_raw": "交付金供与本部支部名",
    "date_str": "年月日",
    "date_iso": "西暦正規化日",
    "cleaned_address": "正規化住所",
    "address_entity_key": "住所照合キー",
    "cleaned_occupation": "正規化職業",
    "summary_text": "摘要",
    "donor_category": "寄附者区分",
    "donor_name_raw": "寄附者の氏名又は名称",
    "address_raw": "住所又は所在地",
    "occupation_raw": "職業又は代表者氏名",
    "mediator_category": "あっせん者区分",
    "mediator_name_raw": "あっせん者の氏名又は名称",
    "provided_date_str": "提供年月日",
    "provided_date_iso": "提供西暦日",
    "collection_period": "集めた期間",
    "location_raw": "寄附を受けた場所",
    "party_name": "特定パーティーの名称",
    "payer_count": "対価支払者数",
    "event_date_str": "開催年月日",
    "event_date_iso": "開催西暦日",
    "venue_raw": "開催場所",
    "payer_category": "対価支払者区分",
    "payer_name_raw": "対価支払者氏名又は名称",
    "item_category": "費目区分",
    "sub_category": "補助細目区分",
    "purpose_raw": "支出の目的",
    "payee_name_raw": "支出を受けた者の氏名又は名称",
    "expense_item_raw": "支出項目",
    "recipient_name_raw": "交付金供与先本部支部名",
    "asset_code": "資産記号区分",
    "asset_category_name": "資産項目別区分",
    "has_asset": "資産有無_0無_1有",
    "asset_category": "資産区分",
    "usage_purpose": "利用の現況用途",
    "user_relationship": "使用者との関係",
    "user_purpose": "使用者ごとの用途",
    "user_area_text": "使用者ごとの使用面積",
    "user_consideration_text": "使用者ごとの対価価格",
    "attach_receipts": "添付_領収書等の写し",
    "attach_audit_opinion": "添付_監査意見書",
    "attach_political_audit_report": "添付_政治資金監査報告書",
    "attach_confirmation_doc": "添付_確認書",
    "oath_date_str": "宣誓年月日",
    "oath_date_iso": "宣誓西暦日",
    "has_treasurer_seal": "会計責任者押印有無",
    "has_representative_seal": "代表者押印有無",
    "reason_no_receipt": "領収書を徴し難かった事情",
    "expense_group": "支出大区分",
    "part_count": "登録分冊数",
    "expected_parts": "想定分冊数",
    "pending_page_count": "未完了ページ数",
    "form02_consistency_flags": "その2検算不整合フラグ",
    "form13_consistency_flags": "その13検算不整合フラグ",
    "diet_member_id": "国会議員ID",
    "furigana": "ふりがな",
    "house": "議院",
    "party": "会派",
    "gender": "性別",
    "elections": "当選回数",
    "birthdate": "生年月日",
    "birthplace": "出身地",
    "school": "出身校",
    "faculty": "学部",
    "profile_url": "公式プロフィールURL",
    "secondary_source": "二次情報源",
    "secondary_fields_json": "二次補完項目一覧JSON",
    "alias_name": "通称・別表記名",
    "meta_key": "メタキー",
    "meta_value": "メタ値",
}


_COMMON_META_COLS_DDL = """
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_uid INTEGER NOT NULL REFERENCES base_reports(report_uid) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES pdf_files(file_id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES page_jobs(job_id) ON DELETE CASCADE,
    page_no INTEGER NOT NULL,
    row_index INTEGER NOT NULL DEFAULT 0,
    confidence REAL DEFAULT NULL,
    confidence_flags TEXT DEFAULT NULL,
    raw_text TEXT DEFAULT NULL,
    extracted_at TEXT NOT NULL"""


_ENTITY_LINK_8_COLS_DDL = """
    cleaned_name TEXT DEFAULT NULL,
    name_entity_key TEXT DEFAULT NULL,
    cleaned_address TEXT DEFAULT NULL,
    address_entity_key TEXT DEFAULT NULL,
    postal_code TEXT DEFAULT NULL,
    prefecture TEXT DEFAULT NULL,
    cleaned_occupation TEXT DEFAULT NULL,
    entity_id TEXT DEFAULT NULL"""


def connect_base_db(db_path: str) -> sqlite3.Connection:
    """Open SQLite connection with WAL mode and foreign keys enabled."""
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_base_db_schema(conn: sqlite3.Connection) -> None:
    """Initialize all Base DB tables (including Diet member SSoT) and v_base_report_summary view."""
    init_entity_schema(conn, is_private=True)
    init_diet_members_schema(conn)

    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS base_reports (
            report_uid INTEGER PRIMARY KEY AUTOINCREMENT,
            fiscal_year TEXT NOT NULL,
            pref_code TEXT NOT NULL DEFAULT '00',
            jurisdiction_type TEXT NOT NULL DEFAULT 'national'
                CHECK (jurisdiction_type IN ('national', 'prefecture')),
            report_group_key TEXT NOT NULL UNIQUE,
            org_name_listed TEXT DEFAULT NULL,
            org_entity_id TEXT DEFAULT NULL,
            filing_type TEXT NOT NULL DEFAULT 'regular'
                CHECK (filing_type IN ('regular', 'dissolution', 'amendment')),
            revision_no INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            published_batch_id TEXT DEFAULT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_base_reports_year_pref ON base_reports(fiscal_year, pref_code);

        CREATE TABLE IF NOT EXISTS pdf_files (
            file_id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_uid INTEGER NOT NULL REFERENCES base_reports(report_uid) ON DELETE CASCADE,
            part_no INTEGER NOT NULL DEFAULT 1,
            total_parts INTEGER NOT NULL DEFAULT 1,
            part_label TEXT DEFAULT NULL,
            file_path TEXT NOT NULL UNIQUE,
            file_hash TEXT NOT NULL,
            total_pages INTEGER NOT NULL,
            source_pdf_url TEXT DEFAULT NULL,
            registered_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS page_jobs (
            job_id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id INTEGER NOT NULL REFERENCES pdf_files(file_id) ON DELETE CASCADE,
            page_no INTEGER NOT NULL,
            form_no INTEGER DEFAULT NULL,
            layout_variant TEXT DEFAULT 'standard'
                CHECK (layout_variant IN ('standard', 'single_column', 'dual_column')),
            status TEXT NOT NULL DEFAULT 'done'
                CHECK (status IN ('pending', 'processing', 'done', 'error')),
            retry_count INTEGER NOT NULL DEFAULT 0,
            needs_review INTEGER NOT NULL DEFAULT 0,
            error_message TEXT DEFAULT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (file_id, page_no)
        );

        CREATE TABLE IF NOT EXISTS form_01_cover ({_COMMON_META_COLS_DDL},
            org_name_raw TEXT DEFAULT NULL,
            org_name_furigana TEXT DEFAULT NULL,
            postal_code TEXT DEFAULT NULL,
            office_address_raw TEXT DEFAULT NULL,
            cleaned_office_address TEXT DEFAULT NULL,
            office_prefecture TEXT DEFAULT NULL,
            representative_name_raw TEXT DEFAULT NULL,
            treasurer_name_raw TEXT DEFAULT NULL,
            fiscal_year_era TEXT DEFAULT NULL,
            fiscal_year TEXT DEFAULT NULL,
            org_code TEXT DEFAULT NULL,
            carry_over_prev_cover INTEGER DEFAULT NULL,
            clerk_name_raw TEXT DEFAULT NULL,
            phone_number_raw TEXT DEFAULT NULL,
            is_cat_party INTEGER DEFAULT NULL CHECK (is_cat_party IN (0, 1)),
            is_cat_party_branch INTEGER DEFAULT NULL CHECK (is_cat_party_branch IN (0, 1)),
            is_cat_fund_org INTEGER DEFAULT NULL CHECK (is_cat_fund_org IN (0, 1)),
            is_cat_law18_2 INTEGER DEFAULT NULL CHECK (is_cat_law18_2 IN (0, 1)),
            is_cat_other INTEGER DEFAULT NULL CHECK (is_cat_other IN (0, 1)),
            is_cat_other_branch INTEGER DEFAULT NULL CHECK (is_cat_other_branch IN (0, 1)),
            is_area_multi_pref INTEGER DEFAULT NULL CHECK (is_area_multi_pref IN (0, 1)),
            is_area_single_pref INTEGER DEFAULT NULL CHECK (is_area_single_pref IN (0, 1)),
            is_fund_mgmt_org INTEGER DEFAULT NULL CHECK (is_fund_mgmt_org IN (0, 1)),
            fund_mgmt_public_office TEXT DEFAULT NULL,
            fund_mgmt_office_status TEXT DEFAULT NULL,
            fund_mgmt_notifier_name TEXT DEFAULT NULL,
            fund_mgmt_period_start TEXT DEFAULT NULL,
            fund_mgmt_period_end TEXT DEFAULT NULL,
            is_diet_clause_1 INTEGER DEFAULT NULL CHECK (is_diet_clause_1 IN (0, 1)),
            is_diet_clause_2 INTEGER DEFAULT NULL CHECK (is_diet_clause_2 IN (0, 1)),
            is_diet_clause_3 INTEGER DEFAULT NULL CHECK (is_diet_clause_3 IN (0, 1)),
            is_diet_deemed INTEGER DEFAULT NULL CHECK (is_diet_deemed IN (0, 1)),
            diet_candidate_name TEXT DEFAULT NULL,
            diet_public_office TEXT DEFAULT NULL,
            diet_office_status TEXT DEFAULT NULL,
            diet_candidates_json TEXT DEFAULT NULL,
            diet_special_period_start TEXT DEFAULT NULL,
            diet_special_period_end TEXT DEFAULT NULL,
            admin_stamps_json TEXT DEFAULT NULL,
            org_entity_id TEXT DEFAULT NULL,
            UNIQUE (report_uid)
        );
        CREATE INDEX IF NOT EXISTS idx_f01_job ON form_01_cover(job_id);

        CREATE TABLE IF NOT EXISTS form_02_summary ({_COMMON_META_COLS_DDL},
            layout_variant TEXT NOT NULL DEFAULT 'national'
                CHECK (layout_variant IN ('national', 'prefecture')),
            total_income INTEGER DEFAULT NULL,
            carry_over_prev INTEGER DEFAULT NULL,
            income_current_year INTEGER DEFAULT NULL,
            total_expense INTEGER DEFAULT NULL,
            carry_over_next INTEGER DEFAULT NULL,
            dues_amount INTEGER DEFAULT NULL,
            dues_member_count INTEGER DEFAULT NULL,
            donation_individual INTEGER DEFAULT NULL,
            donation_specified INTEGER DEFAULT NULL,
            donation_corp INTEGER DEFAULT NULL,
            donation_political_org INTEGER DEFAULT NULL,
            donation_subtotal INTEGER DEFAULT NULL,
            donation_mediated INTEGER DEFAULT NULL,
            donation_anonymous INTEGER DEFAULT NULL,
            donation_total INTEGER DEFAULT NULL,
            donation_remarks TEXT DEFAULT NULL,
            business_income_total INTEGER DEFAULT NULL,
            specified_party_income INTEGER DEFAULT NULL,
            party_over200k_income INTEGER DEFAULT NULL,
            party_mediated_income INTEGER DEFAULT NULL,
            loan_income_total INTEGER DEFAULT NULL,
            grant_income_total INTEGER DEFAULT NULL,
            other_income_total INTEGER DEFAULT NULL,
            other_income_under100k INTEGER DEFAULT NULL,
            other_income_over100k INTEGER DEFAULT NULL,
            ordinary_expense_total INTEGER DEFAULT NULL,
            exp_personnel INTEGER DEFAULT NULL,
            exp_utility INTEGER DEFAULT NULL,
            exp_supplies INTEGER DEFAULT NULL,
            exp_office INTEGER DEFAULT NULL,
            political_expense_total INTEGER DEFAULT NULL,
            exp_org_activity INTEGER DEFAULT NULL,
            exp_election INTEGER DEFAULT NULL,
            exp_business_total INTEGER DEFAULT NULL,
            exp_business_media INTEGER DEFAULT NULL,
            exp_business_pr INTEGER DEFAULT NULL,
            exp_business_party INTEGER DEFAULT NULL,
            exp_business_other INTEGER DEFAULT NULL,
            exp_research INTEGER DEFAULT NULL,
            exp_grants INTEGER DEFAULT NULL,
            exp_other INTEGER DEFAULT NULL,
            expense_remarks TEXT DEFAULT NULL,
            UNIQUE (report_uid)
        );
        CREATE INDEX IF NOT EXISTS idx_f02_job ON form_02_summary(job_id);

        CREATE TABLE IF NOT EXISTS form_03_business_income ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            business_type TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f03_job ON form_03_business_income(job_id);

        CREATE TABLE IF NOT EXISTS form_04_loans ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            lender_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            cleaned_name TEXT DEFAULT NULL,
            name_entity_key TEXT DEFAULT NULL,
            entity_id TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f04_job ON form_04_loans(job_id);

        CREATE TABLE IF NOT EXISTS form_05_grant_income ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            grantor_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            office_address_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f05_job ON form_05_grant_income(job_id);

        CREATE TABLE IF NOT EXISTS form_06_other_income ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'other_aggregate', 'total')),
            summary_text TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f06_job ON form_06_other_income(job_id);

        CREATE TABLE IF NOT EXISTS form_07_donations ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'other_aggregate', 'total')),
            donor_category TEXT DEFAULT NULL,
            donor_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            occupation_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f07_job ON form_07_donations(job_id);
        CREATE INDEX IF NOT EXISTS idx_f07_report_uid ON form_07_donations(report_uid);

        CREATE TABLE IF NOT EXISTS form_08_donation_mediation ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'other_aggregate', 'total')),
            mediator_category TEXT DEFAULT NULL,
            mediator_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            provided_date_str TEXT DEFAULT NULL,
            provided_date_iso TEXT DEFAULT NULL,
            collection_period TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            occupation_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f08_job ON form_08_donation_mediation(job_id);

        CREATE TABLE IF NOT EXISTS form_09_anonymous_donations ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            location_raw TEXT DEFAULT NULL,
            cleaned_address TEXT DEFAULT NULL,
            prefecture TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f09_job ON form_09_anonymous_donations(job_id);
        CREATE INDEX IF NOT EXISTS idx_f09_report_uid ON form_09_anonymous_donations(report_uid);

        CREATE TABLE IF NOT EXISTS form_10_specified_parties ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            party_name TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            payer_count INTEGER DEFAULT NULL,
            event_date_str TEXT DEFAULT NULL,
            event_date_iso TEXT DEFAULT NULL,
            venue_raw TEXT DEFAULT NULL,
            cleaned_address TEXT DEFAULT NULL,
            prefecture TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f10_job ON form_10_specified_parties(job_id);

        CREATE TABLE IF NOT EXISTS form_11_party_payments ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            party_name TEXT DEFAULT NULL,
            payer_category TEXT DEFAULT NULL,
            payer_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            occupation_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f11_job ON form_11_party_payments(job_id);

        CREATE TABLE IF NOT EXISTS form_12_party_mediation ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            party_name TEXT DEFAULT NULL,
            mediator_category TEXT DEFAULT NULL,
            mediator_name_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            provided_date_str TEXT DEFAULT NULL,
            provided_date_iso TEXT DEFAULT NULL,
            collection_period TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            occupation_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f12_job ON form_12_party_mediation(job_id);

        CREATE TABLE IF NOT EXISTS form_13_expense_summary ({_COMMON_META_COLS_DDL},
            ordinary_expense_total INTEGER DEFAULT NULL,
            exp_personnel INTEGER DEFAULT NULL,
            exp_utility INTEGER DEFAULT NULL,
            exp_supplies INTEGER DEFAULT NULL,
            exp_office INTEGER DEFAULT NULL,
            political_expense_total INTEGER DEFAULT NULL,
            exp_org_activity INTEGER DEFAULT NULL,
            exp_election INTEGER DEFAULT NULL,
            exp_business_total INTEGER DEFAULT NULL,
            exp_business_media INTEGER DEFAULT NULL,
            exp_business_pr INTEGER DEFAULT NULL,
            exp_business_party INTEGER DEFAULT NULL,
            exp_business_other INTEGER DEFAULT NULL,
            exp_research INTEGER DEFAULT NULL,
            exp_grants INTEGER DEFAULT NULL,
            exp_other INTEGER DEFAULT NULL,
            expense_grand_total INTEGER DEFAULT NULL,
            remarks_json TEXT DEFAULT NULL,
            UNIQUE (report_uid)
        );
        CREATE INDEX IF NOT EXISTS idx_f13_job ON form_13_expense_summary(job_id);

        CREATE TABLE IF NOT EXISTS form_14_ordinary_expenses ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'other_aggregate', 'total')),
            item_category TEXT DEFAULT NULL,
            purpose_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            payee_name_raw TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f14_job ON form_14_ordinary_expenses(job_id);

        CREATE TABLE IF NOT EXISTS form_15_political_expenses ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'other_aggregate', 'total')),
            item_category TEXT DEFAULT NULL,
            sub_category TEXT DEFAULT NULL,
            purpose_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            payee_name_raw TEXT DEFAULT NULL,
            address_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f15_job ON form_15_political_expenses(job_id);

        CREATE TABLE IF NOT EXISTS form_16_grants_detail ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            expense_item_raw TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            recipient_name_raw TEXT DEFAULT NULL,
            office_address_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL,
            {_ENTITY_LINK_8_COLS_DDL}
        );
        CREATE INDEX IF NOT EXISTS idx_f16_job ON form_16_grants_detail(job_id);

        CREATE TABLE IF NOT EXISTS form_17_asset_summary ({_COMMON_META_COLS_DDL},
            asset_code TEXT NOT NULL CHECK (asset_code IN ('ア','イ','ウ','エ','オ','カ','キ','ク','ケ','コ','サ','シ')),
            asset_category_name TEXT DEFAULT NULL,
            has_asset INTEGER DEFAULT NULL CHECK (has_asset IN (0, 1)),
            remarks TEXT DEFAULT NULL,
            UNIQUE (report_uid, asset_code)
        );
        CREATE INDEX IF NOT EXISTS idx_f17_job ON form_17_asset_summary(job_id);

        CREATE TABLE IF NOT EXISTS form_18_asset_details ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            asset_category TEXT DEFAULT NULL,
            summary_text TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f18_job ON form_18_asset_details(job_id);

        CREATE TABLE IF NOT EXISTS form_19_asset_usage ({_COMMON_META_COLS_DDL},
            asset_category TEXT DEFAULT NULL,
            summary_text TEXT DEFAULT NULL,
            usage_purpose TEXT DEFAULT NULL,
            user_relationship TEXT DEFAULT NULL,
            user_purpose TEXT DEFAULT NULL,
            user_area_text TEXT DEFAULT NULL,
            user_consideration_text TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f19_job ON form_19_asset_usage(job_id);

        CREATE TABLE IF NOT EXISTS form_20_oath ({_COMMON_META_COLS_DDL},
            attach_receipts INTEGER DEFAULT NULL CHECK (attach_receipts IN (0, 1)),
            attach_audit_opinion INTEGER DEFAULT NULL CHECK (attach_audit_opinion IN (0, 1)),
            attach_political_audit_report INTEGER DEFAULT NULL CHECK (attach_political_audit_report IN (0, 1)),
            attach_confirmation_doc INTEGER DEFAULT NULL CHECK (attach_confirmation_doc IN (0, 1)),
            oath_date_str TEXT DEFAULT NULL,
            oath_date_iso TEXT DEFAULT NULL,
            org_name_raw TEXT DEFAULT NULL,
            treasurer_name_raw TEXT DEFAULT NULL,
            has_treasurer_seal INTEGER DEFAULT NULL CHECK (has_treasurer_seal IN (0, 1)),
            representative_name_raw TEXT DEFAULT NULL,
            has_representative_seal INTEGER DEFAULT NULL CHECK (has_representative_seal IN (0, 1)),
            UNIQUE (report_uid)
        );
        CREATE INDEX IF NOT EXISTS idx_f20_job ON form_20_oath(job_id);

        CREATE TABLE IF NOT EXISTS form_1015_no_receipt ({_COMMON_META_COLS_DDL},
            row_kind TEXT NOT NULL DEFAULT 'detail' CHECK (row_kind IN ('detail', 'page_subtotal', 'total')),
            item_category TEXT DEFAULT NULL,
            summary_text TEXT DEFAULT NULL,
            amount INTEGER DEFAULT NULL,
            date_str TEXT DEFAULT NULL,
            date_iso TEXT DEFAULT NULL,
            reason_no_receipt TEXT DEFAULT NULL,
            org_name_raw TEXT DEFAULT NULL,
            treasurer_name_raw TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f1015_job ON form_1015_no_receipt(job_id);

        CREATE TABLE IF NOT EXISTS form_1016_transfer_purpose ({_COMMON_META_COLS_DDL},
            expense_group TEXT DEFAULT NULL,
            item_category TEXT DEFAULT NULL,
            summary_text TEXT DEFAULT NULL,
            org_name_raw TEXT DEFAULT NULL,
            remarks TEXT DEFAULT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_f1016_job ON form_1016_transfer_purpose(job_id);

        DROP VIEW IF EXISTS v_base_report_summary;
        CREATE VIEW IF NOT EXISTS v_base_report_summary AS
        SELECT
            r.report_uid,
            r.jurisdiction_type,
            r.pref_code,
            r.fiscal_year,
            r.filing_type,
            r.revision_no,
            r.is_active,
            r.org_name_listed,
            COALESCE(NULLIF(f1.org_entity_id, ''), r.org_entity_id) AS org_entity_id,
            f1.org_name_raw,
            f1.is_cat_party,
            f1.is_cat_party_branch,
            f1.is_cat_fund_org,
            f1.is_cat_law18_2,
            f1.is_cat_other,
            f1.is_cat_other_branch,
            f1.is_area_multi_pref,
            f1.is_area_single_pref,
            f1.is_fund_mgmt_org,
            f1.is_diet_clause_1,
            f1.is_diet_clause_2,
            f1.is_diet_clause_3,
            f1.is_diet_deemed,
            f1.representative_name_raw,
            f1.treasurer_name_raw,
            (SELECT COUNT(*) FROM pdf_files pf WHERE pf.report_uid = r.report_uid) AS part_count,
            (SELECT COALESCE(MAX(pf.total_parts), 1) FROM pdf_files pf WHERE pf.report_uid = r.report_uid) AS expected_parts,
            (
                SELECT COUNT(*)
                FROM page_jobs pj
                JOIN pdf_files pf ON pf.file_id = pj.file_id
                WHERE pf.report_uid = r.report_uid AND pj.status != 'done'
            ) AS pending_page_count,
            COALESCE(f2.carry_over_prev, f1.carry_over_prev_cover) AS carry_over_prev,
            f2.income_current_year,
            f2.total_income,
            COALESCE(f13.expense_grand_total, f2.total_expense) AS total_expense,
            f2.carry_over_next,
            COALESCE(f13.ordinary_expense_total, f2.ordinary_expense_total) AS ordinary_expense_total,
            COALESCE(f13.exp_personnel, f2.exp_personnel) AS exp_personnel,
            COALESCE(f13.exp_utility, f2.exp_utility) AS exp_utility,
            COALESCE(f13.exp_supplies, f2.exp_supplies) AS exp_supplies,
            COALESCE(f13.exp_office, f2.exp_office) AS exp_office,
            COALESCE(f13.political_expense_total, f2.political_expense_total) AS political_expense_total,
            COALESCE(f13.exp_org_activity, f2.exp_org_activity) AS exp_org_activity,
            COALESCE(f13.exp_election, f2.exp_election) AS exp_election,
            COALESCE(f13.exp_business_total, f2.exp_business_total) AS exp_business_total,
            COALESCE(f13.exp_business_media, f2.exp_business_media) AS exp_business_media,
            COALESCE(f13.exp_business_pr, f2.exp_business_pr) AS exp_business_pr,
            COALESCE(f13.exp_business_party, f2.exp_business_party) AS exp_business_party,
            COALESCE(f13.exp_business_other, f2.exp_business_other) AS exp_business_other,
            COALESCE(f13.exp_research, f2.exp_research) AS exp_research,
            COALESCE(f13.exp_grants, f2.exp_grants) AS exp_grants,
            COALESCE(f13.exp_other, f2.exp_other) AS exp_other,
            f2.confidence_flags AS form02_consistency_flags,
            f13.confidence_flags AS form13_consistency_flags
        FROM base_reports r
        LEFT JOIN form_01_cover f1 ON f1.report_uid = r.report_uid
        LEFT JOIN form_02_summary f2 ON f2.report_uid = r.report_uid
        LEFT JOIN form_13_expense_summary f13 ON f13.report_uid = r.report_uid;
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pdf_files_report_uid ON pdf_files(report_uid)")
    dup_pdf_row = conn.execute(
        """
        SELECT 1 FROM pdf_files
        WHERE COALESCE(file_hash, '') <> ''
        GROUP BY report_uid, file_hash
        HAVING COUNT(*) > 1
        LIMIT 1
        """
    ).fetchone()
    if not dup_pdf_row:
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_pdf_files_report_hash_unique
            ON pdf_files(report_uid, file_hash)
            WHERE COALESCE(file_hash, '') <> ''
            """
        )
    for tbl in BASE_FORM_TABLES:
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{tbl}_report_uid ON {tbl}(report_uid)")

    conn.commit()
