# -*- coding: utf-8 -*-
"""Package `pipeline.base_db` split from `pipeline/base_db.py` (Drop 99); preserves full public & private symbol compatibility."""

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

from .schema import (
    PREF_CODE_TO_NAME,
    BASE_FORM_TABLES,
    FORM_NO_TO_TABLE,
    ALL_BASE_EXPORT_OBJECTS,
    COLUMN_LOGICAL_NAMES,
    _COMMON_META_COLS_DDL,
    _ENTITY_LINK_8_COLS_DDL,
    connect_base_db,
    init_base_db_schema,
)
from .metadata import (
    _clean_val,
    _parse_era_to_iso,
    _strip_pdf_part_annotations,
    _SOUMU_INDEX_META_CACHE,
    _get_soumu_index_meta_by_filename,
    _DOWNLOAD_LIST_URL_CACHE,
    _get_download_list_url_by_filename,
    lookup_download_list_url,
    _parse_pdf_metadata,
    _form_to_ordinal,
    _ordinal_to_form,
    resolve_report_page_forms,
    _infer_form_no_from_section,
    _classify_row_kind,
)
from .reconcile_donations import (
    _FORM07_VALID_CATS,
    _normalize_form07_donor_category,
    _is_party_header_leaked_name,
    _resolve_statutory_category_from_row,
    _is_form07_impossible_amount,
    _append_flag,
    _strip_flags_by_prefix,
    _detail_row_candidates_from_raw,
    _dedup_superseded_duplicate_pages,
    _DONATION_FLAG_PREFIXES,
    _replace_prefixed_flags,
    _load_s7_totals_by_category,
    evaluate_donation_5checks,
    sanitize_form07_impossible_amounts,
    cleanup_form07_nonstandard_categories,
    _SPLIT_AMT_DATE_YMD_RE,
    _SPLIT_AMT_DATE_YM_JOINED_RE,
    _SPLIT_AMT_DATE_YM_SPACE_RE,
    _SPLIT_AMT_DATE_DOTTED_RE,
    _SPLIT_NEXT_CELL_DATE_RE,
    _PRE_DATE_TOKEN_RE,
    _LEAKED_ORG_SKIP_KW,
    _extract_western_date_split_from_raw,
    _extract_split_amount_date_from_raw,
    recover_form07_split_amount_date,
    reclassify_form07_leaked_subtotals,
    _dedup_form07_duplicate_pages_by_category,
    _reconcile_form07_category_subset_sum,
    _apply_party_row_guards,
    sanitize_form11_12_rows,
)
from .inserters import (
    _copy_entities_to_base,
    _insert_cover_row,
    validate_form02_consistency,
    validate_form13_consistency,
    _insert_summary2_row,
    _insert_expense_summary13_row,
    _insert_detail_row,
)
from .reconcile_summary import (
    repair_form02_summary_identities,
    _compute_income_form_total,
    rescue_misrouted_form13_from_income_tables,
    repair_income_detail_forms_from_raw,
    validate_income_breakdown_consistency,
    _DETAIL_DATE_STOP_RE,
    _recover_corrupted_detail_amount_from_raw,
    repair_and_sanitize_detail_outliers,
    sanitize_form02_impossible_amounts,
)
from .reconcile_cross_form import (
    reconcile_form02_and_form07_by_category,
    load_politician_name_map,
    verify_and_repair_diet_candidate_name,
    _reconcile_report_cross_forms,
)
from .sync import (
    sync_batch_db_to_base_db,
)
from .exports import (
    _atomic_write_csv,
    export_base_db_to_csv,
    deduplicate_pdf_files,
    _REMARKS_NON_OCCUPATION_RE,
    _merge_split_address,
    _is_valid_recovered_occupation,
    repair_split_address_occupation,
)
