# -*- coding: utf-8 -*-
"""Package `pipeline.forms` split from `pipeline/forms.py` (Drop 99); preserves full public & private symbol compatibility."""

import itertools
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unicodedata
import numpy as np
from ..validator import extract_amount_candidates, normalize_text, split_unstruck_and_struck, strip_strikethrough_tags

from .classifier import (
    _DEFAULT_FORM_SPECS,
    _load_form_specs,
    FORM_SPECS,
    _SONO_X_RE,
    _STYLE_NO_RE,
    _DATE_CELL_RE,
    _ADDRESS_HINT_RE,
    _SUMMARY_ROW_RE,
    _ORG_CATEGORY_CHOICES,
    _SONO2_KEYWORDS,
    parse_sono_number_from_text,
    _match_form_by_title,
    detect_form_number,
)
from .amount_cells import (
    _EMPTY_MILLION_HDR_RE,
    _CELL_HEADER_NOISE_RE,
    _TRAILING_LABEL_OR_REMARK_RE,
    _MULTI_NUM_TOKEN_RE,
    _split_jammed_or_noisy_two_numbers,
    _is_trailing_remark_or_label_cell,
    _split_multi_number_cell_candidates,
    _extract_digits_from_cell,
    join_split_amount_cells,
    extract_row_amount_candidates,
    is_suspicious_multi_zero_cells,
    _is_row_index_token,
    _JP_CHARS_RE,
)
from .amount_repairs import (
    _parse_compact_reiwa_date,
    apply_l05_raw_text_amount_repairs,
    extract_form13_exp_grants_from_raw_text,
    parse_compact_reiwa_date,
    repair_comma_extra_zero_amount_from_raw_text,
    repair_dot_thousands_ymd_concat_from_raw_text,
    repair_glued_date_amount_from_raw_text,
    repair_leading_1_spaced_digits_from_raw_text,
    repair_leaked_reiwa_year_amount_from_raw_text,
    repair_middle_box_vertical_rule_from_raw_text,
    repair_unit_100_prefix_amount_from_raw_text,
    repair_vertical_rule_amount_from_raw_text,
)
from .legacy import (
    parse_son1_cover,
    _SON13_KEYWORDS,
    _SON2_DUAL_RIGHT_MARKERS,
    _KANAGAWA_CODE_RE,
    _KANAGAWA_ZERO_CODE_RE,
    _detect_pref_code_layout,
    _strip_pref_code_from_row,
    _extract_summary_half_row,
    _find_dual_column_split,
    parse_son2_summary,
    parse_son13_expense_summary,
    parse_style15_no_receipt,
    parse_style16_purpose,
)
from .details import (
    _TAIL_PUNCT_RE,
    _NAME_TAIL_BORDER_NOISE_RE,
    _UNMATCHED_TAIL_DELIM_RE,
    _NOISY_PAREN_NUM_RE,
    _ASCII_WORDS_RE,
    _clean_field_tail,
    _DITTO_ONLY_TOKENS,
    _DITTO_ONLY_RE,
    _is_standalone_ditto,
    _is_noisy_field_value,
    _same_entity_hint,
    _is_connected_entity_group,
    consolidate_subtotal_group,
    _first_row_amount,
    _expand_merged_detail_rows,
    _is_pure_noise_detail_label,
    extract_detail_header_text,
    classify_detail_page_category,
    parse_form_detail_grid,
)
from .cover import (
    _CHECKED_GLYPHS,
    _UNCHECKED_GLYPHS,
    _CHECKBOX_STRIP_CHARS,
    _clean_cover_person_name,
    _clean_cover_value,
    _extract_value_after_label,
    _detect_checkbox_in_texts,
    parse_son1_cover_structured,
)
from .summary import (
    parse_son2_summary_structured,
    reconcile_son2_with_identities,
    _SON13_KEY_MAP,
    parse_son13_expense_summary_structured,
    reconcile_son13_with_summary2,
)
from .assets import (
    _SON17_TEMPLATE_ITEMS,
    _SON17_EMPTY_BOX_TOKENS,
    _SON17_MARKED_BOX_OCR_TOKENS,
    parse_son17_asset_summary,
    parse_son20_oath,
)
