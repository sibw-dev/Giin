# -*- coding: utf-8 -*-
"""4-step PDF page extractor using commercial OSS only (pypdfium2, pdfplumber, OpenCV, ndlocr-lite)."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Protocol, Tuple
import unicodedata

import cv2
import numpy as np
import pdfplumber
import pypdfium2 as pdfium

from .forms import (
    _match_form_by_title,
    classify_detail_page_category,
    detect_form_number,
    parse_form_detail_grid,
    parse_son1_cover,
    parse_son1_cover_structured,
    parse_son2_summary,
    parse_son2_summary_structured,
    parse_son13_expense_summary,
    parse_son13_expense_summary_structured,
    parse_son17_asset_summary,
    parse_son20_oath,
    parse_sono_number_from_text,
    parse_style15_no_receipt,
    parse_style16_purpose,
)
from .validator import extract_amount_candidates, normalize_text

FUNDMESH_FORM_NOS = frozenset({1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 15, 16})


class OcrEngineProtocol(Protocol):
    def recognize_region(self, img_bgr: np.ndarray) -> Tuple[str, float]:
        ...


@dataclass
class PageExtractionResult:
    source_type: str  # 'text' | 'ocr'
    raw_rows: List[Dict[str, Any]] = field(default_factory=list)
    page_total: Optional[int] = None
    has_red_stamp: bool = False
    cell_count: int = 0
    detected_form_no: Optional[int] = None
    is_attachment: bool = False
    structured_data: Optional[Dict[str, Any]] = None
    is_skipped: bool = False


_SON2_NONZERO_GUARD_KEYS = (
    "dues_amount",
    "dues_member_count",
    "donation_individual",
    "donation_specified",
    "donation_corp",
    "donation_political_org",
    "donation_subtotal",
    "donation_mediated",
    "donation_anonymous",
    "donation_total",
    "business_income_total",
    "specified_party_income",
    "party_over200k_income",
    "party_mediated_income",
    "loan_income_total",
    "grant_income_total",
    "other_income_total",
    "other_income_under100k",
    "other_income_over100k",
    "ordinary_expense_total",
    "exp_personnel",
    "exp_utility",
    "exp_supplies",
    "exp_office",
    "political_expense_total",
    "exp_org_activity",
    "exp_election",
    "exp_business_total",
    "exp_business_media",
    "exp_business_pr",
    "exp_business_party",
    "exp_business_other",
    "exp_research",
    "exp_grants",
    "exp_other",
)
_SON2_COMMA_AMOUNT_RE = re.compile(r"(?<!\d)(\d{1,3}(?:,\d{3})+)(?!\d)")
_SON2_REC_NO_RE = re.compile(r"REC\s*No\.?", re.IGNORECASE)
_SON2_HIROSHIMA_FALSE_ZERO_RE = re.compile(r"(?:^|[\s|｜])0\s*[|｜]\s*[34]\s*[|｜]\s*0(?:$|[\s|｜])")


def is_son2_zero_activity(
    structured_data: Optional[Dict[str, Any]],
    *,
    total_pages: Optional[int] = None,
    raw_rows: Optional[List[Dict[str, Any]]] = None,
    raw_text: Optional[str] = None,
) -> bool:
    """Return True iff Son-2 explicitly confirms 0 current-year income, 0 total expense, and all safety checks pass."""
    if total_pages is not None and not isinstance(total_pages, bool) and int(total_pages) >= 6:
        return False
    if not isinstance(structured_data, dict):
        return False
    cur_inc = structured_data.get("income_current_year")
    tot_exp = structured_data.get("total_expense")
    if cur_inc is None or tot_exp is None or isinstance(cur_inc, bool) or isinstance(tot_exp, bool):
        return False
    if int(cur_inc) != 0 or int(tot_exp) != 0:
        return False
    for key in _SON2_NONZERO_GUARD_KEYS:
        val = structured_data.get(key)
        if val is not None and not isinstance(val, bool) and int(val) != 0:
            return False
    co_prev = structured_data.get("carry_over_prev")
    co_next = structured_data.get("carry_over_next")
    tot_inc = structured_data.get("total_income")
    if co_prev is not None and isinstance(co_prev, bool):
        return False
    if co_next is not None and isinstance(co_next, bool):
        return False
    if tot_inc is not None and isinstance(tot_inc, bool):
        return False
    if co_prev is not None and co_next is not None and int(co_prev) != int(co_next):
        return False
    if tot_inc is not None:
        expected_tot = int(co_prev) if co_prev is not None else 0
        if int(tot_inc) != expected_tot:
            return False

    allowed_carryover = {
        int(v) for v in (co_prev, co_next, tot_inc) if v is not None and not isinstance(v, bool) and int(v) > 0
    }
    text_to_check = raw_text if raw_text is not None else str(structured_data.get("raw_text") or "")
    if text_to_check:
        norm_text = unicodedata.normalize("NFKC", str(text_to_check))
        if _SON2_REC_NO_RE.search(norm_text) or _SON2_HIROSHIMA_FALSE_ZERO_RE.search(norm_text):
            return False
        for m in _SON2_COMMA_AMOUNT_RE.finditer(norm_text):
            amt = int(m.group(1).replace(",", ""))
            if amt > 0 and amt not in allowed_carryover:
                return False

    if raw_rows:
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            label = str(row.get("item") or row.get("label") or row.get("name") or row.get("raw_text") or "")
            if any(k in label for k in ("繰越", "収入総額")):
                continue
            val = row.get("amount")
            if val is not None and not isinstance(val, bool):
                try:
                    if int(val) > 0:
                        return False
                except (TypeError, ValueError):
                    pass
    return True


class PdfDocumentCache:
    """Reuse open pypdfium2 / pdfplumber handles across consecutive pages of the same file."""

    def __init__(self) -> None:
        self._file_id: Optional[int] = None
        self._pdfium_doc: Optional[pdfium.PdfDocument] = None
        self._plumber_doc: Optional[pdfplumber.PDF] = None

    def _switch_if_needed(self, file_id: int, file_path: str) -> None:
        if self._file_id == file_id:
            return
        self.close()
        self._file_id = file_id
        self._pdfium_doc = pdfium.PdfDocument(file_path)
        self._plumber_doc = pdfplumber.open(file_path)

    def get_pdfium_doc(self, file_id: int, file_path: str) -> pdfium.PdfDocument:
        self._switch_if_needed(file_id, file_path)
        assert self._pdfium_doc is not None
        return self._pdfium_doc

    def get_plumber_doc(self, file_id: int, file_path: str) -> pdfplumber.PDF:
        self._switch_if_needed(file_id, file_path)
        assert self._plumber_doc is not None
        return self._plumber_doc

    def close(self) -> None:
        if self._pdfium_doc is not None:
            try:
                self._pdfium_doc.close()
            finally:
                self._pdfium_doc = None
        if self._plumber_doc is not None:
            try:
                self._plumber_doc.close()
            finally:
                self._plumber_doc = None
        self._file_id = None


def _preprocess_horizontal_ltr(recognizer: Any, img_bgr: np.ndarray) -> np.ndarray:
    """Resize crop for PARSEQ strictly in horizontal left-to-right orientation (never 90deg vertical)."""
    in_w = getattr(recognizer, "input_width", None)
    in_h = getattr(recognizer, "input_height", None)
    if in_w is None or in_h is None:
        return recognizer.preprocess(img_bgr)
    resized = cv2.resize(img_bgr, (int(in_w), int(in_h)), interpolation=cv2.INTER_LINEAR)
    input_image = np.ascontiguousarray(resized[:, :, ::-1]).astype(np.float32)
    input_image /= 127.5
    input_image -= 1.0
    input_image = input_image.transpose(2, 0, 1)
    return input_image[np.newaxis, :, :, :]


def _softmax_prob_and_text(
    recognizer: Any,
    img_bgr: np.ndarray,
    column_profile: str = "free",
) -> Tuple[str, float]:
    """Run PARSEQ ONNX/OpenVINO session with horizontal LTR orientation & optional column constraints."""
    if img_bgr is None or img_bgr.size == 0:
        return "", 1.0
    if img_bgr.ndim == 2:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_GRAY2BGR)
    input_tensor = _preprocess_horizontal_ltr(recognizer, img_bgr)
    outputs = recognizer.session.run(recognizer.output_names, {recognizer.input_names[0]: input_tensor})[0]
    logits = outputs[0]

    profile = (column_profile or "free").strip().lower()
    if profile != "free":
        from .column_constraints import apply_logit_mask_and_decode

        resstr, mean_conf = apply_logit_mask_and_decode(logits, recognizer.charlist, profile)
        # Safety fallback: protect rare dictionary-out Japanese occupation terms
        if profile == "occupation" and mean_conf < 0.70:
            free_txt, free_conf = apply_logit_mask_and_decode(logits, recognizer.charlist, "free")
            if free_conf >= 0.80 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", free_txt):
                resstr, mean_conf = free_txt, free_conf
        for punct in ("、", "。"):
            resstr = resstr.replace(f" {punct}", punct).replace(f"{punct} ", punct)
        return resstr.strip(), float(mean_conf)

    indices = np.argmax(logits, axis=1)
    stop_idx = np.where(indices == 0)[0]
    end_pos = int(stop_idx[0]) if stop_idx.size > 0 else len(indices)
    if end_pos == 0:
        return "", 1.0

    # Numerically stable softmax on logits[:end_pos]
    sub_logits = logits[:end_pos]
    shifted = sub_logits - np.max(sub_logits, axis=1, keepdims=True)
    exp_vals = np.exp(shifted)
    probs = exp_vals / np.sum(exp_vals, axis=1, keepdims=True)
    token_probs = probs[np.arange(end_pos), indices[:end_pos]]
    mean_conf = float(np.mean(token_probs))

    resval = indices[:end_pos].tolist()
    resstr = "".join(recognizer.charlist[i - 1] for i in resval)
    for punct in ("、", "。"):
        resstr = resstr.replace(f" {punct}", punct).replace(f"{punct} ", punct)
    return resstr.strip(), mean_conf


def _softmax_topk_from_recognizer(
    recognizer: Any,
    img_bgr: np.ndarray,
    column_profile: str = "amount",
    top_k: int = 3,
) -> List[Tuple[str, float]]:
    """Run PARSeq ONNX/OpenVINO recognizer and return top-K `(text, prob)` candidates."""
    if img_bgr is None or img_bgr.size == 0:
        return []
    if img_bgr.ndim == 2:
        img_bgr = cv2.cvtColor(img_bgr, cv2.COLOR_GRAY2BGR)
    input_tensor = _preprocess_horizontal_ltr(recognizer, img_bgr)
    outputs = recognizer.session.run(recognizer.output_names, {recognizer.input_names[0]: input_tensor})[0]
    logits = outputs[0]
    from .column_constraints import apply_logit_mask_and_decode_topk

    _best_txt, _best_conf, cands = apply_logit_mask_and_decode_topk(
        logits, recognizer.charlist, column_profile, top_k=top_k
    )
    return [(t.strip(), float(p)) for t, p in cands if t and t.strip()]


def _has_dark_ink(img_bgr: np.ndarray, min_pixels: int = 18) -> bool:
    if img_bgr is None or img_bgr.size == 0:
        return False
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    return int(np.sum(gray < 210)) >= min_pixels


def _has_interior_dark_ink(img_bgr: np.ndarray, margin: int = 4, min_pixels: int = 18) -> bool:
    """Return True if the interior of a cell crop (excluding outer border frame pixels) has dark ink."""
    if img_bgr is None or img_bgr.size == 0:
        return False
    h, w = img_bgr.shape[:2]
    target = (
        img_bgr[margin : h - margin, margin : w - margin]
        if (h > 2 * margin + 6 and w > 2 * margin + 6)
        else img_bgr
    )
    return _has_dark_ink(target, min_pixels=min_pixels)


def _crop_tight_ink_box(img_bgr: np.ndarray, pad: int = 4) -> Optional[np.ndarray]:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    ys, xs = np.where(gray < 215)
    if xs.size < 12 or ys.size < 12:
        return None
    h, w = img_bgr.shape[:2]
    x1 = max(0, int(xs.min()) - pad)
    y1 = max(0, int(ys.min()) - pad)
    x2 = min(w, int(xs.max()) + pad + 1)
    y2 = min(h, int(ys.max()) + pad + 1)
    if x2 <= x1 or y2 <= y1:
        return None
    return img_bgr[y1:y2, x1:x2]


def _split_horizontal_text_bands(img_bgr: np.ndarray, pad: int = 4) -> List[np.ndarray]:
    """Split a cropped cell into tight horizontal text line bands using fast OpenCV ink projection.

    Filters out isolated scanner dust specks (1-3px) and dotted leader lines before tight-cropping X bounds.
    """
    work_bgr = img_bgr.copy()
    gray = cv2.cvtColor(work_bgr, cv2.COLOR_BGR2GRAY) if work_bgr.ndim == 3 else work_bgr
    raw_ink = (gray < 210).astype(np.uint8)
    h, w = gray.shape[:2]

    # Pre-filter isolated 1-6px dust specks and outer border-line remnants before horizontal band projection
    n_lbl, lbl_map, pre_stats, _ = cv2.connectedComponentsWithStats(raw_ink)
    clean_ink = np.zeros_like(raw_ink)
    for lbl in range(1, n_lbl):
        cx = int(pre_stats[lbl, cv2.CC_STAT_LEFT])
        cy = int(pre_stats[lbl, cv2.CC_STAT_TOP])
        cw = int(pre_stats[lbl, cv2.CC_STAT_WIDTH])
        ch = int(pre_stats[lbl, cv2.CC_STAT_HEIGHT])
        area = int(pre_stats[lbl, cv2.CC_STAT_AREA])
        is_border_vline = (cx <= 4 or cx + cw >= w - 4) and ch >= int(h * 0.72) and cw <= max(14, int(w * 0.12))
        is_border_hline = (cy <= 4 or cy + ch >= h - 4) and cw >= int(w * 0.35) and ch <= max(10, int(h * 0.20))
        if is_border_vline or is_border_hline:
            work_bgr[lbl_map == lbl] = 255
            continue
        if area >= 7 or (cw >= 3 and ch >= 3):
            clean_ink[lbl_map == lbl] = 1

    ink_mask = clean_ink > 0
    row_counts = np.sum(ink_mask, axis=1)
    # Suppress near-full-width solid horizontal ruling-line remnants along top/bottom edges
    text_row_mask = (row_counts >= 2) & (row_counts < int(w * 0.88))

    bands: List[Tuple[int, int]] = []
    in_band = False
    start_y = 0
    blank_run = 0
    for y in range(h):
        if text_row_mask[y]:
            if not in_band:
                start_y = y
                in_band = True
            blank_run = 0
        elif in_band:
            blank_run += 1
            if blank_run >= 4:
                end_y = y - blank_run + 1
                if end_y - start_y >= 10:
                    bands.append((start_y, end_y))
                in_band = False
    if in_band:
        end_y = h
        if end_y - start_y >= 10:
            bands.append((start_y, end_y))

    # Split tall fused bands:
    # (a) internal horizontal strikethrough line (>=75% of tight text X span) joining 2 text lines
    # (b) narrow-gap (1-3px) standard 2-line printed cell (e.g. LDP HQ '自由民主党岩手県第一選挙 / 区支部')
    refined_bands: List[Tuple[int, int]] = []
    for y1, y2 in bands:
        bh = y2 - y1
        if bh >= 36 and w >= 48:
            sub_gray = gray[y1:y2, :]
            sub_bw = (sub_gray < 200).astype(np.uint8) * 255
            col_hits = np.where(np.sum(sub_bw > 0, axis=0) >= 2)[0]
            if col_hits.size >= 2 and int(col_hits[-1] - col_hits[0] + 1) >= 32:
                x0_t, x1_t = int(col_hits[0]), int(col_hits[-1]) + 1
                roi_bw = sub_bw[:, x0_t:x1_t]
            else:
                roi_bw = sub_bw
            bridged = cv2.morphologyEx(roi_bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
            mid_a, mid_b = int(bh * 0.18), int(bh * 0.88)
            row_dens = np.mean(bridged[mid_a:mid_b, :] > 0, axis=1) if mid_b > mid_a else np.array([])
            did_split = False
            if row_dens.size > 0 and float(np.max(row_dens)) >= 0.75:
                y_strike_rel = mid_a + int(np.argmax(row_dens))
                if y_strike_rel >= bh * 0.45:
                    s_a, s_b = y1 + 11, min(y2 - 11, y1 + y_strike_rel - 4)
                else:
                    s_a, s_b = max(y1 + 11, y1 + y_strike_rel + 4), y2 - 11
                if s_b > s_a:
                    win = row_counts[s_a:s_b]
                    if int(np.min(win)) <= max(5, int(w * 0.06)):
                        y_split = s_a + int(np.argmin(win))
                        if (
                            y_split - y1 >= 11
                            and y2 - (y_split + 1) >= 11
                            and int(np.max(row_counts[y1:y_split])) >= 5
                            and int(np.max(row_counts[y_split + 1 : y2])) >= 5
                        ):
                            refined_bands.append((y1, y_split))
                            refined_bands.append((y_split + 1, y2))
                            did_split = True
            if not did_split:
                v_a = y1 + max(12, int(bh * 0.28))
                v_b = y2 - max(10, int(bh * 0.22))
                if v_b > v_a:
                    val_win = row_counts[v_a:v_b]
                    y_val = v_a + int(np.argmin(val_win))
                    if (
                        int(row_counts[y_val]) <= max(2, int(w * 0.02))
                        and (y_val - y1) >= 11
                        and (y2 - (y_val + 1)) >= 11
                        and int(np.max(row_counts[y1:y_val])) >= max(6, int(w * 0.08))
                        and int(np.max(row_counts[y_val + 1 : y2])) >= max(6, int(w * 0.08))
                    ):
                        refined_bands.append((y1, y_val))
                        refined_bands.append((y_val + 1, y2))
                        did_split = True
            if did_split:
                continue
        refined_bands.append((y1, y2))
    bands = refined_bands

    crops: List[np.ndarray] = []
    for y1, y2 in bands:
        sub_mask = clean_ink[y1:y2, :]
        num_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(sub_mask)
        if num_labels <= 1:
            continue
        # Exclude dotted-leader rows where every component is tiny (< 9px tall)
        comp_heights = stats[1:, cv2.CC_STAT_HEIGHT]
        if int(np.max(comp_heights)) < 9:
            continue

        # Identify major character components and discard far-away tiny stray specks
        major_spans: List[Tuple[int, int]] = []
        all_comps: List[Tuple[int, int, int, int, int]] = []
        for lbl in range(1, num_labels):
            cx = int(stats[lbl, cv2.CC_STAT_LEFT])
            cy = int(stats[lbl, cv2.CC_STAT_TOP])
            cw = int(stats[lbl, cv2.CC_STAT_WIDTH])
            ch = int(stats[lbl, cv2.CC_STAT_HEIGHT])
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            all_comps.append((cx, cx + cw, cy, cy + ch, area))
            if ch >= 9 or area >= 22:
                major_spans.append((cx, cx + cw))

        if not major_spans:
            continue

        kept_x1: List[int] = []
        kept_x2: List[int] = []
        for x1_c, x2_c, _y1_c, _y2_c, area_c in all_comps:
            ch_c = _y2_c - _y1_c
            if ch_c >= 9 or area_c >= 22:
                kept_x1.append(x1_c)
                kept_x2.append(x2_c)
            else:
                # Keep small punctuation/accents only if within 14px of a major glyph
                near_major = any(max(0, max(mx1 - x2_c, x1_c - mx2)) <= 14 for mx1, mx2 in major_spans)
                if near_major:
                    kept_x1.append(x1_c)
                    kept_x2.append(x2_c)

        if not kept_x1:
            continue
        cx1 = max(0, min(kept_x1) - pad)
        cx2 = min(w, max(kept_x2) + pad + 1)
        cy1 = max(0, y1 - pad)
        cy2 = min(h, y2 + pad)
        if cx2 - cx1 >= 8 and cy2 - cy1 >= 10:
            crops.append(work_bgr[cy1:cy2, cx1:cx2])
    return crops


_UNIT_ONLY_BAND_RE = re.compile(
    r"^[\s\|｜\(\)（）'\"`\-ー―]*(?:千億|十億|十例|百万|万百|日力|日\)|自力|白力|白カ|白人|白!|白石|西天|日方|日乃|自分|日本|西|[百千万干チ円])[\s\|｜\(\)（）'\"`\-ー―]*$"
)


def compute_band_strikethrough_score(band_bgr: np.ndarray) -> float:
    """Measure max horizontal ink density across the middle vertical band (over tight ink X span) to detect strikethrough lines."""
    if band_bgr is None or band_bgr.size == 0:
        return 0.0
    bh, bw = band_bgr.shape[:2]
    if bh < 10 or bw < 24:
        return 0.0
    y_a, y_b = max(1, int(bh * 0.22)), min(bh - 1, int(bh * 0.82))
    roi = band_bgr[y_a:y_b, :]
    if roi.size == 0:
        return 0.0
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    bw_mask = (gray < 200).astype(np.uint8) * 255
    xs = np.where(np.sum(bw_mask > 0, axis=0) >= 2)[0]
    if xs.size >= 2 and int(xs[-1] - xs[0] + 1) >= 28:
        bw_span = bw_mask[:, int(xs[0]) : int(xs[-1]) + 1]
    else:
        bw_span = bw_mask
    bridged = cv2.morphologyEx(bw_span, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
    row_density = np.mean(bridged > 0, axis=1)
    return float(np.max(row_density)) if row_density.size else 0.0


def _merge_cell_bands_with_strikethrough(
    valid_items: List[Tuple[str, float, np.ndarray]],
    cell_width: int,
) -> Tuple[str, float]:
    """Merge recognized cell bands, tagging struck-through lines with `⟦STRIKE:...⟧` when >=2 content bands exist."""
    is_struck = [False] * len(valid_items)
    if cell_width >= 48 and len(valid_items) >= 2:
        content_indices = [
            i
            for i, (t, _, _) in enumerate(valid_items)
            if not _UNIT_ONLY_BAND_RE.match(unicodedata.normalize("NFKC", t))
        ]
        if len(content_indices) >= 2:
            scores = [compute_band_strikethrough_score(c) for _, _, c in valid_items]
            c_scores = [scores[i] for i in content_indices]
            min_sc = min(c_scores)
            max_sc = max(c_scores)
            max_cw = max(valid_items[i][2].shape[1] for i in content_indices)
            if max_sc >= 0.72 and (max_sc - min_sc) >= 0.22:
                for i in content_indices:
                    cw_i = valid_items[i][2].shape[1]
                    if max_cw >= 200 and cw_i < max_cw * 0.25 and cw_i < 110 and scores[i] < 0.88:
                        continue
                    if scores[i] >= 0.72 and (scores[i] - min_sc) >= 0.22:
                        is_struck[i] = True
                if all(is_struck[i] for i in content_indices):
                    is_struck = [False] * len(valid_items)

    unstruck_lines: List[str] = []
    unstruck_confs: List[float] = []
    struck_lines: List[str] = []
    all_confs: List[float] = []
    for (txt, conf, _), struck_flag in zip(valid_items, is_struck):
        all_confs.append(conf)
        if struck_flag:
            struck_lines.append(f"⟦STRIKE:{txt}⟧")
        else:
            unstruck_lines.append(txt)
            unstruck_confs.append(conf)

    if any(is_struck):
        ordered_lines = unstruck_lines + struck_lines
        final_conf = float(min(unstruck_confs)) if unstruck_confs else float(min(all_confs))
        return "\n".join(ordered_lines), final_conf
    return "\n".join(unstruck_lines), float(min(all_confs))


def remove_dashed_vertical_lines(img_bgr: np.ndarray) -> np.ndarray:
    """Erase full-height thin dashed vertical dividers inside a cell while keeping digits intact."""
    if img_bgr is None or img_bgr.size == 0:
        return img_bgr
    h, w = img_bgr.shape[:2]
    if h < 20 or w < 12:
        return img_bgr

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    ink_mask = (gray < 210).astype(np.uint8) * 255

    # Exclude wide horizontal glyph strokes before bridging vertical dashes
    wide_horiz = cv2.morphologyEx(ink_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 1)))
    thin_vert = cv2.subtract(ink_mask, wide_horiz)
    bridged = cv2.morphologyEx(thin_vert, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(7, h // 4))))

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(bridged)
    erase_mask = np.zeros((h, w), dtype=np.uint8)
    min_line_h = max(16, int(h * 0.75))
    found = False
    for lbl in range(1, num_labels):
        comp_w = int(stats[lbl, cv2.CC_STAT_WIDTH])
        comp_h = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        if comp_w <= 7 and comp_h >= min_line_h:
            erase_mask[labels == lbl] = 255
            found = True

    # Second pass: catch 3-segment short vertical dashed dividers (e.g., Nagasaki 4┆0┆2┆0┆0┆0)
    # Require >= 3 disconnected vertical segments and non-solid ink ratio so digit '1' is never erased.
    bridged2 = cv2.morphologyEx(thin_vert, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(9, h // 3))))
    num_labels2, labels2, stats2, _ = cv2.connectedComponentsWithStats(bridged2)
    min_line_h2 = max(14, int(h * 0.58))
    for lbl in range(1, num_labels2):
        comp_w = int(stats2[lbl, cv2.CC_STAT_WIDTH])
        comp_h = int(stats2[lbl, cv2.CC_STAT_HEIGHT])
        if comp_w <= 5 and comp_h >= min_line_h2:
            cx = int(stats2[lbl, cv2.CC_STAT_LEFT])
            cy = int(stats2[lbl, cv2.CC_STAT_TOP])
            sub_orig = thin_vert[cy : cy + comp_h, cx : cx + comp_w]
            n_segs = cv2.connectedComponents(sub_orig)[0] - 1
            ink_rows = int(np.sum(np.any(sub_orig > 0, axis=1))) / max(1, comp_h)
            if n_segs >= 3 and ink_rows <= 0.78:
                erase_mask[labels2 == lbl] = 255
                found = True

    if not found:
        return img_bgr

    # Dilate slightly horizontally to cover anti-aliased border fringes of the dashed line
    erase_mask = cv2.dilate(erase_mask, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1)))
    out = img_bgr.copy()
    out[erase_mask > 0] = 255
    return out


def _clean_parseq_tail_loops(text: str) -> str:
    """Remove repetitive tail-loop hallucinations emitted by PARSEQ on stretched inputs."""
    s = (text or "").strip()
    if not s:
        return ""
    # Strip English/nonsense hallucination word runs (3+ repeats)
    s = re.sub(
        r"(?:\b(?:the|and|Comple|CON|COT|TO|ING|TONATION|PROND|COND|CONT|DATAL|TOTAL|TON)\b[\s,.;:]*){3,}",
        " ",
        s,
        flags=re.IGNORECASE,
    )
    # Strip dollar/comma artifacts and repeated '-'/kanji-one hallucination runs
    s = re.sub(r"\$\d*,{2,}", " ", s)
    s = re.sub(r"(?:一一\s*){2,}", " ", s)
    s = re.sub(r"(?:0\.0\s+)+(?:一一\s*)*", " ", s)
    # Strip trailing or embedded long zero/dot/brace hallucinations
    s = re.sub(r"0{8,}", "", s)
    s = re.sub(r"[}\]]{5,}", "", s)
    s = re.sub(r"\.{6,}", "", s)
    # Collapse adjacent duplicate spaced single-kanji tokens (e.g. '額 額' -> '額', '總 總 總' -> '總')
    s = re.sub(r"([\u4e00-\u9fff])(?:\s+\1)+", r"\1", s)
    # Collapse repeated spaced kanji phrases (e.g. '總 額 總 額 總 額' -> '總 額')
    s = re.sub(r"((?:[\u4e00-\u9fff]\s+){1,4}[\u4e00-\u9fff])(?:\s+\1)+", r"\1", s)
    # Collapse 3+ repetitions of any 2-8 char pattern (e.g. '將藤近藤近藤近' -> '將藤近', '-17-17-17' -> '-17')
    s = re.sub(r"(\(\s*\)\s*){3,}", "", s)
    s = re.sub(r"(.{2,8}?)\1{2,}", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Drop pure non-Japanese 3+ ASCII word hallucinations (e.g. 'State Pred Cond of Conter')
    if s and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        if len(re.findall(r"\b[A-Za-z]{2,}\b", s)) >= 3:
            return ""
    return s


def _is_ocr_hallucination(text: str, conf: float) -> bool:
    """Detect repetitive PARSEQ hallucinations triggered by non-character lines/dots."""
    s = (text or "").strip()
    if not s:
        return True
    if re.search(r"\$\d*,{2,}", s) or re.search(r",{3,}", s) or re.search(r"(?:一一\s*){3,}", s):
        return True
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s) and conf < 0.75:
        if len(re.findall(r"\b[A-Za-z]{2,}\b", s)) >= 3:
            return True
    if conf < 0.55:
        if re.search(r"(.)\1{6,}", s):
            return True
        if re.search(r"(?:COT|CON|TIR|TONATION|ING|Comple|PROND)(?:\s+(?:TO|CON|COT|ING|TIR|the|and)){2,}", s):
            return True
    if re.fullmatch(r"0{8,}", s) or re.fullmatch(r"[\s\-_=~\.\,\;\:\|\[\]\(\)\{\}Iil]+", s):
        return True
    return False


class NdlOcrEngine:
    """Lazy-loaded ONNX/OpenVINO wrapper around ndlocr-lite (v2.0) DEIM + PARSEQ."""

    def __init__(
        self,
        device: str = "auto",
        ov_cache_dir: Optional[str] = None,
        intra_threads: Optional[int] = None,
    ) -> None:
        self.device = (device or "auto").strip().lower()
        self.ov_cache_dir = ov_cache_dir
        self.intra_threads = intra_threads
        self.active_device = self.device
        self._initialized = False
        self._detector = None
        self._rec30 = None
        self._rec50 = None
        self._rec100 = None

    def _ensure_loaded(self) -> None:
        if self._initialized:
            return
        import ocr as ndl_ocr
        from model_download import resolve_model_paths

        base_dir = Path(ndl_ocr.__file__).resolve().parent
        ns = argparse.Namespace(
            det_weights=None,
            det_classes=str(base_dir / "config" / "ndl.yaml"),
            det_score_threshold=0.2,
            det_conf_threshold=0.25,
            det_iou_threshold=0.2,
            det_overlap_threshold=0.9,
            rec_weights=None,
            rec_weights30=None,
            rec_weights50=None,
            rec_classes=str(base_dir / "config" / "NDLmoji.yaml"),
            device="cpu" if self.device in ("auto", "npu", "gpu", "dgpu", "cuda", "dml") else self.device,
            enable_tcy=False,
        )
        resolve_model_paths(ns, base_dir / "model")
        for req_attr in ("det_weights", "det_classes", "rec_weights", "rec_weights30", "rec_weights50", "rec_classes"):
            req_val = getattr(ns, req_attr, None)
            if not req_val or not Path(str(req_val)).exists():
                raise FileNotFoundError(
                    f"[FAIL-FAST] Required OCR model/config file missing ({req_attr}): {req_val}"
                )

        if self.device == "npu":
            from .ov_backend import build_hybrid_npu_models

            self._detector, self._rec30, self._rec50, self._rec100 = build_hybrid_npu_models(
                ns, cache_dir=self.ov_cache_dir
            )
            self.active_device = "npu_hybrid"
            self._initialized = True
            return

        if self.device == "gpu":
            from .ov_backend import build_hybrid_gpu_models, is_openvino_gpu_available

            if is_openvino_gpu_available():
                try:
                    self._detector, self._rec30, self._rec50, self._rec100 = build_hybrid_gpu_models(
                        ns, cache_dir=self.ov_cache_dir
                    )
                    self.active_device = "gpu_hybrid"
                    self._initialized = True
                    return
                except Exception as exc:
                    print(
                        f"[WARN] OpenVINO GPU initialization failed ({exc}); falling back to ORT CPU.",
                        file=sys.stderr,
                        flush=True,
                    )
            else:
                print(
                    "[INFO] OpenVINO GPU unavailable; using ORT CPU backend.",
                    file=sys.stderr,
                    flush=True,
                )
            self.active_device = "cpu"

        if self.device in ("dgpu", "cuda", "dml"):
            from .ov_backend import detect_dgpu_ort_provider

            dgpu_spec = detect_dgpu_ort_provider()
            if self.device == "cuda" and (dgpu_spec is None or dgpu_spec[0] != "CUDAExecutionProvider"):
                try:
                    import onnxruntime as _ort_c
                    dgpu_spec = ("CUDAExecutionProvider", {"device_id": 0}) if "CUDAExecutionProvider" in _ort_c.get_available_providers() else None
                except Exception:
                    dgpu_spec = None
            elif self.device == "dml" and (dgpu_spec is None or dgpu_spec[0] != "DmlExecutionProvider"):
                try:
                    import onnxruntime as _ort_d
                    if "DmlExecutionProvider" in _ort_d.get_available_providers():
                        dgpu_spec = ("DmlExecutionProvider", {"device_id": 0})
                except Exception:
                    dgpu_spec = None

            if dgpu_spec is not None:
                try:
                    import onnxruntime as _ort

                    prov_name, prov_opts = dgpu_spec
                    self._detector = ndl_ocr.get_detector(ns)
                    self._rec30 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights30)
                    self._rec50 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights50)
                    self._rec100 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights)

                    cpu_opts = _ort.SessionOptions()
                    cpu_opts.graph_optimization_level = _ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                    if self.intra_threads is not None and int(self.intra_threads) >= 1:
                        cpu_opts.intra_op_num_threads = int(self.intra_threads)
                    cpu_opts.inter_op_num_threads = 1
                    self._detector.session = _ort.InferenceSession(
                        ns.det_weights, cpu_opts, providers=["CPUExecutionProvider"]
                    )

                    dgpu_opts = _ort.SessionOptions()
                    dgpu_opts.graph_optimization_level = _ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                    if prov_name == "DmlExecutionProvider":
                        dgpu_opts.enable_mem_pattern = False
                        dgpu_opts.execution_mode = _ort.ExecutionMode.ORT_SEQUENTIAL
                    dgpu_provs = [(prov_name, prov_opts), "CPUExecutionProvider"]
                    for rec_obj, w_path in (
                        (self._rec30, ns.rec_weights30),
                        (self._rec50, ns.rec_weights50),
                        (self._rec100, ns.rec_weights),
                    ):
                        rec_obj.session = _ort.InferenceSession(w_path, dgpu_opts, providers=dgpu_provs)

                    self.active_device = "dgpu_hybrid"
                    self._initialized = True
                    return
                except Exception as exc:
                    print(
                        f"[WARN] Discrete GPU initialization failed ({exc}); falling back to ORT CPU.",
                        file=sys.stderr,
                        flush=True,
                    )
            else:
                print(
                    "[INFO] Discrete GPU provider unavailable; using ORT CPU backend.",
                    file=sys.stderr,
                    flush=True,
                )
            self.active_device = "cpu"

        if self.device == "auto":
            from .ov_backend import build_hybrid_npu_models, is_openvino_npu_available

            if is_openvino_npu_available():
                try:
                    self._detector, self._rec30, self._rec50, self._rec100 = build_hybrid_npu_models(
                        ns, cache_dir=self.ov_cache_dir
                    )
                    self.active_device = "npu_hybrid"
                    self._initialized = True
                    return
                except Exception as exc:
                    raise RuntimeError(
                        f"[FAIL-FAST] OpenVINO NPU device is detected but hybrid NPU initialization failed: {exc}"
                    ) from exc
            else:
                print(
                    "[INFO] OpenVINO NPU unavailable; using ORT CPU backend.",
                    file=sys.stderr,
                    flush=True,
                )
            self.active_device = "cpu"
        elif self.device not in ("gpu", "dgpu", "cuda", "dml"):
            self.active_device = self.device

        self._detector = ndl_ocr.get_detector(ns)
        self._rec30 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights30)
        self._rec50 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights50)
        self._rec100 = ndl_ocr.get_recognizer(ns, weights_path=ns.rec_weights)
        if self.intra_threads is not None and int(self.intra_threads) >= 1:
            try:
                import onnxruntime as _ort

                opts = _ort.SessionOptions()
                opts.graph_optimization_level = _ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                opts.intra_op_num_threads = int(self.intra_threads)
                opts.inter_op_num_threads = 1
                for obj, w_path in (
                    (self._detector, ns.det_weights),
                    (self._rec30, ns.rec_weights30),
                    (self._rec50, ns.rec_weights50),
                    (self._rec100, ns.rec_weights),
                ):
                    if hasattr(obj, "session"):
                        obj.session = _ort.InferenceSession(
                            w_path, opts, providers=["CPUExecutionProvider"]
                        )
            except Exception:
                pass
        self._initialized = True

    def _pick_recognizer(self, pred_char_cnt: float) -> Any:
        if pred_char_cnt <= 28:
            return self._rec30
        if pred_char_cnt <= 48:
            return self._rec50
        return self._rec100

    def detect_page_lines(self, img_bgr: np.ndarray) -> List[Dict[str, Any]]:
        """Run DEIM text-line detection ONCE per page and return deduplicated detections."""
        if img_bgr is None or img_bgr.size == 0 or not _has_dark_ink(img_bgr):
            return []
        self._ensure_loaded()
        assert self._detector is not None

        h, w = img_bgr.shape[:2]
        detections = self._detector.detect(img_bgr[:, :, ::-1])
        if not detections:
            return []

        detections_sorted = sorted(
            detections,
            key=lambda d: (round(float(d["box"][1]) / 12.0), float(d["box"][0])),
        )
        kept: List[Dict[str, Any]] = []
        for det in detections_sorted:
            x1, y1, x2, y2 = [int(v) for v in det["box"]]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 - x1 < 4 or y2 - y1 < 4:
                continue
            dup = False
            for prev in kept:
                kx1, ky1, kx2, ky2 = prev["box"]
                ix = max(0, min(x2, kx2) - max(x1, kx1))
                iy = max(0, min(y2, ky2) - max(y1, ky1))
                inter = ix * iy
                area_min = max(1, min((x2 - x1) * (y2 - y1), (kx2 - kx1) * (ky2 - ky1)))
                if inter / area_min > 0.7:
                    dup = True
                    break
            if dup:
                continue
            kept.append(
                {
                    "box": (x1, y1, x2, y2),
                    "confidence": float(det.get("confidence", 0.9)),
                    "pred_char_count": float(det.get("pred_char_count", 30.0)),
                }
            )
        return kept

    def recognize_crop(
        self,
        crop_bgr: np.ndarray,
        pred_char_cnt: float = 30.0,
        det_conf: float = 1.0,
    ) -> Tuple[str, float]:
        """Recognize an already-detected DEIM text-line crop using PARSEQ."""
        if crop_bgr is None or crop_bgr.size == 0 or not _has_dark_ink(crop_bgr, min_pixels=8):
            return "", 1.0
        self._ensure_loaded()
        rec = self._pick_recognizer(pred_char_cnt)
        txt, rec_conf = _softmax_prob_and_text(rec, crop_bgr)
        if not txt:
            return "", 1.0
        return txt, float(0.35 * det_conf + 0.65 * rec_conf)

    def recognize_cell(self, img_bgr: np.ndarray, column_profile: str = "free") -> Tuple[str, float]:
        """Fast OCR for an already-cropped table cell without running full DEIM per cell."""
        if img_bgr is None or img_bgr.size == 0 or not _has_dark_ink(img_bgr):
            return "", 1.0

        self._ensure_loaded()
        assert self._rec30 is not None
        assert self._rec50 is not None
        assert self._rec100 is not None

        clean_cell = remove_dashed_vertical_lines(img_bgr)
        line_crops = _split_horizontal_text_bands(clean_cell)
        if not line_crops:
            return "", 1.0

        valid_items: List[Tuple[str, float, np.ndarray]] = []
        for crop in line_crops:
            ch, cw = crop.shape[:2]
            aspect = cw / max(1.0, float(ch))
            rec = self._rec30 if aspect <= 14.0 else (self._rec50 if aspect <= 24.0 else self._rec100)
            raw_txt, conf = _softmax_prob_and_text(rec, crop, column_profile=column_profile)
            if _is_ocr_hallucination(raw_txt, conf):
                continue
            txt = _clean_parseq_tail_loops(raw_txt)
            if txt and not _is_ocr_hallucination(txt, conf):
                valid_items.append((txt, float(conf), crop))
        if not valid_items:
            return "", 1.0

        return _merge_cell_bands_with_strikethrough(valid_items, img_bgr.shape[1])

    def recognize_cell_topk(
        self,
        img_bgr: np.ndarray,
        column_profile: str = "amount",
        top_k: int = 3,
    ) -> List[Tuple[str, float]]:
        """Return top-K `(text, prob)` candidates for a cropped amount/digit cell via PARSeq."""
        if img_bgr is None or img_bgr.size == 0 or not _has_interior_dark_ink(img_bgr):
            return []
        self._ensure_loaded()
        assert self._rec30 is not None
        assert self._rec50 is not None
        assert self._rec100 is not None
        clean_cell = remove_dashed_vertical_lines(img_bgr)
        line_crops = _split_horizontal_text_bands(clean_cell)
        if not line_crops:
            tight = _crop_tight_ink_box(clean_cell)
            if tight is None:
                return []
            line_crops = [tight]
        crop = line_crops[0]
        ch, cw = crop.shape[:2]
        aspect = cw / max(1.0, float(ch))
        rec = self._rec30 if aspect <= 14.0 else (self._rec50 if aspect <= 24.0 else self._rec100)
        return _softmax_topk_from_recognizer(rec, crop, column_profile=column_profile, top_k=top_k)

    def recognize_region(self, img_bgr: np.ndarray) -> Tuple[str, float]:
        """Recognize text inside a cropped cell or region image (BGR).

        Returns (recognized_text, confidence_score).
        """
        if img_bgr is None or img_bgr.size == 0 or not _has_dark_ink(img_bgr):
            return "", 1.0

        self._ensure_loaded()
        assert self._detector is not None
        assert self._rec50 is not None

        h, w = img_bgr.shape[:2]
        img_rgb = img_bgr[:, :, ::-1]
        detections = self._detector.detect(img_rgb)

        if detections:
            # Sort detected lines top-to-bottom, then left-to-right; deduplicate overlapping IoU boxes
            detections_sorted = sorted(detections, key=lambda d: (round(float(d["box"][1]) / 12.0), float(d["box"][0])))
            lines: List[str] = []
            confs: List[float] = []
            kept_boxes: List[Tuple[int, int, int, int]] = []
            for det in detections_sorted:
                x1, y1, x2, y2 = [int(v) for v in det["box"]]
                x1 = max(0, x1)
                y1 = max(0, y1)
                x2 = min(w, x2)
                y2 = min(h, y2)
                if x2 - x1 < 4 or y2 - y1 < 4:
                    continue
                # Skip duplicate overlapping boxes from DEIM
                dup = False
                for kx1, ky1, kx2, ky2 in kept_boxes:
                    ix = max(0, min(x2, kx2) - max(x1, kx1))
                    iy = max(0, min(y2, ky2) - max(y1, ky1))
                    inter = ix * iy
                    area_min = max(1, min((x2 - x1) * (y2 - y1), (kx2 - kx1) * (ky2 - ky1)))
                    if inter / area_min > 0.7:
                        dup = True
                        break
                if dup:
                    continue
                kept_boxes.append((x1, y1, x2, y2))

                crop_bgr = img_bgr[y1:y2, x1:x2]
                rec = self._pick_recognizer(float(det.get("pred_char_count", 30.0)))
                txt, rec_conf = _softmax_prob_and_text(rec, crop_bgr)
                if txt:
                    lines.append(txt)
                    det_conf = float(det.get("confidence", rec_conf))
                    confs.append(0.35 * det_conf + 0.65 * rec_conf)

            if lines:
                return "\n".join(lines), float(min(confs))

        # Fallback for single short cell lines where DEIM returns no box
        tight = _crop_tight_ink_box(img_bgr)
        if tight is None:
            return "", 1.0
        txt, rec_conf = _softmax_prob_and_text(self._rec50, tight)
        return txt, rec_conf


class RapidOcrEngine:
    """Lazy-loaded CPU ONNX wrapper preferring modern `rapidocr` (Japanese PP-OCRv6 small).

    Falls back to legacy `rapidocr-onnxruntime` only when `rapidocr` is unavailable.
    """

    def __init__(
        self,
        *,
        lang: str = "japan",
        ocr_version: str = "PPOCRV6",
        model_type: str = "small",
        intra_threads: Optional[int] = None,
    ) -> None:
        self.lang = (lang or "japan").strip().lower()
        self.ocr_version = (ocr_version or "PPOCRV6").strip().upper()
        self.model_type = (model_type or "small").strip().lower()
        self.intra_threads = intra_threads
        self._backend: str = ""
        self._ocr_rec = None
        self._ocr_full = None

    def _ensure_loaded(self) -> None:
        if self._ocr_rec is not None:
            return
        try:
            from rapidocr import EngineType, LangRec, ModelType, OCRVersion, RapidOCR

            ver_map = {
                "PPOCRV6": getattr(OCRVersion, "PPOCRV6", getattr(OCRVersion, "PPOCRV5", OCRVersion.PPOCRV4)),
                "PPOCRV5": getattr(OCRVersion, "PPOCRV5", OCRVersion.PPOCRV4),
                "PPOCRV4": OCRVersion.PPOCRV4,
            }
            mtype_map = {
                "tiny": getattr(ModelType, "TINY", ModelType.MOBILE),
                "small": getattr(ModelType, "SMALL", ModelType.MOBILE),
                "medium": getattr(ModelType, "MEDIUM", ModelType.SERVER),
                "mobile": ModelType.MOBILE,
                "server": ModelType.SERVER,
            }
            lang_val = getattr(LangRec, self.lang.upper(), self.lang)
            ocr_ver = ver_map.get(self.ocr_version, getattr(OCRVersion, "PPOCRV6", OCRVersion.PPOCRV4))
            default_mt = getattr(ModelType, "SMALL", ModelType.MOBILE) if self.ocr_version == "PPOCRV6" else ModelType.MOBILE
            m_type = mtype_map.get(self.model_type, default_mt)
            if self.ocr_version == "PPOCRV6" and self.model_type not in ("tiny", "small", "medium"):
                m_type = default_mt
            common_params = {
                "Rec.engine_type": EngineType.ONNXRUNTIME,
                "Rec.lang_type": lang_val,
                "Rec.ocr_version": ocr_ver,
                "Rec.model_type": m_type,
                "Det.engine_type": EngineType.ONNXRUNTIME,
            }
            if self.ocr_version == "PPOCRV6":
                common_params["Det.ocr_version"] = ocr_ver
                common_params["Det.model_type"] = m_type
            if self.intra_threads is not None:
                common_params["EngineConfig.onnxruntime.intra_op_num_threads"] = max(1, int(self.intra_threads))
                common_params["EngineConfig.onnxruntime.inter_op_num_threads"] = 1
            self._ocr_rec = RapidOCR(params={**common_params, "Global.use_det": False, "Global.use_cls": False, "Global.use_rec": True})
            self._ocr_full = RapidOCR(params={**common_params, "Global.use_det": True, "Global.use_cls": False, "Global.use_rec": True})
            self._backend = "rapidocr"
            return
        except ImportError:
            pass

        from rapidocr_onnxruntime import RapidOCR as LegacyRapidOCR

        print(
            "[WARN] Using legacy rapidocr-onnxruntime (default model may be Chinese/English). Install `rapidocr` for Japanese PP-OCRv5/v4.",
            file=sys.stderr,
            flush=True,
        )
        self._ocr_rec = LegacyRapidOCR(use_det=False, use_cls=False, use_rec=True)
        self._ocr_full = LegacyRapidOCR(use_det=True, use_cls=False, use_rec=True)
        self._backend = "rapidocr_onnxruntime"

    def _run_rec_crop(self, crop: np.ndarray) -> List[Tuple[str, float]]:
        assert self._ocr_rec is not None
        if self._backend == "rapidocr":
            out = self._ocr_rec(crop, use_det=False, use_cls=False, use_rec=True)
            txts = getattr(out, "txts", None) or ()
            scores = getattr(out, "scores", None) or ()
            return [(str(t or "").strip(), float(s)) for t, s in zip(txts, scores)]
        res, _ = self._ocr_rec(crop, use_det=False, use_cls=False, use_rec=True)
        if not res:
            return []
        return [(str(res[0][0] or "").strip(), float(res[0][1]))]

    def _run_full_region(self, img_bgr: np.ndarray) -> List[Tuple[Tuple[float, float], str, float]]:
        assert self._ocr_full is not None
        if self._backend == "rapidocr":
            out = self._ocr_full(img_bgr, use_det=True, use_cls=False, use_rec=True)
            txts = getattr(out, "txts", None) or ()
            scores = getattr(out, "scores", None) or ()
            boxes = getattr(out, "boxes", None)
            items: List[Tuple[Tuple[float, float], str, float]] = []
            for idx, (txt, sc) in enumerate(zip(txts, scores)):
                if boxes is not None and idx < len(boxes):
                    y0 = float(boxes[idx][0][1])
                    x0 = float(boxes[idx][0][0])
                else:
                    y0, x0 = float(idx * 20), 0.0
                items.append(((y0, x0), str(txt or "").strip(), float(sc)))
            return items
        res, _ = self._ocr_full(img_bgr, use_det=True, use_cls=False, use_rec=True)
        if not res:
            return []
        return [((float(box[0][1]), float(box[0][0])), str(txt or "").strip(), float(conf)) for box, txt, conf in res]

    def recognize_cell(self, img_bgr: np.ndarray) -> Tuple[str, float]:
        """Recognize text inside an OpenCV-cropped cell using RapidOCR rec-only mode."""
        if img_bgr is None or img_bgr.size == 0 or not _has_dark_ink(img_bgr):
            return "", 1.0

        self._ensure_loaded()
        clean_cell = remove_dashed_vertical_lines(img_bgr)
        line_crops = _split_horizontal_text_bands(clean_cell)
        if not line_crops:
            return "", 1.0

        valid_items: List[Tuple[str, float, np.ndarray]] = []
        for crop in line_crops:
            for raw_txt, conf in self._run_rec_crop(crop):
                if raw_txt and not _is_ocr_hallucination(raw_txt, conf):
                    valid_items.append((raw_txt, float(conf), crop))
        if not valid_items:
            return "", 1.0
        return _merge_cell_bands_with_strikethrough(valid_items, img_bgr.shape[1])

    def recognize_region(self, img_bgr: np.ndarray) -> Tuple[str, float]:
        """Recognize text on a borderless region/page using RapidOCR det+rec."""
        if img_bgr is None or img_bgr.size == 0 or not _has_dark_ink(img_bgr):
            return "", 1.0

        self._ensure_loaded()
        items = self._run_full_region(img_bgr)
        if not items:
            return "", 1.0

        items_sorted = sorted(items, key=lambda item: (round(item[0][0] / 12.0), item[0][1]))
        lines: List[str] = []
        confs: List[float] = []
        for _pos, txt, conf in items_sorted:
            if txt:
                lines.append(txt)
                confs.append(conf)
        if not lines:
            return "", 1.0
        return "\n".join(lines), float(min(confs))


def detect_red_stamp(
    img_bgr: np.ndarray,
    ratio_threshold: float = 0.008,
    min_red_pixels: int = 45,
) -> Tuple[bool, float]:
    """Detect red correction stamps (訂正印) in a cell/region image via HSV masking."""
    if img_bgr is None or img_bgr.size == 0:
        return False, 0.0
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    mask1 = cv2.inRange(hsv, np.array([0, 70, 60]), np.array([10, 255, 255]))
    mask2 = cv2.inRange(hsv, np.array([170, 70, 60]), np.array([180, 255, 255]))
    red_mask = cv2.bitwise_or(mask1, mask2)
    red_pixels = int(cv2.countNonZero(red_mask))
    total_pixels = max(1, img_bgr.shape[0] * img_bgr.shape[1])
    ratio = red_pixels / float(total_pixels)
    detected = red_pixels >= min_red_pixels and ratio >= ratio_threshold
    return detected, float(ratio)


def remove_red_stamp_ink(img_bgr: np.ndarray) -> np.ndarray:
    """Replace red correction-stamp ink pixels with white via HSV masking (preserves dark ink)."""
    if img_bgr is None or img_bgr.size == 0 or img_bgr.ndim != 3:
        return img_bgr
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    mask1 = cv2.inRange(hsv, np.array([0, 70, 60]), np.array([10, 255, 255]))
    mask2 = cv2.inRange(hsv, np.array([170, 70, 60]), np.array([180, 255, 255]))
    red_mask = cv2.bitwise_or(mask1, mask2)
    if int(cv2.countNonZero(red_mask)) == 0:
        return img_bgr
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    dilated = cv2.dilate(red_mask, kernel, iterations=1)
    out = img_bgr.copy()
    out[dilated > 0] = (255, 255, 255)
    return out


def _cluster_line_coords(coords: np.ndarray, tol: int = 6) -> List[int]:
    """Cluster 1D pixel indices of detected grid lines into sorted single representative centers."""
    if coords.size == 0:
        return []
    sorted_c = np.sort(coords)
    clusters: List[List[int]] = [[int(sorted_c[0])]]
    for val in sorted_c[1:]:
        ival = int(val)
        if ival - clusters[-1][-1] <= tol:
            clusters[-1].append(ival)
        else:
            clusters.append([ival])
    return [int(sum(c) / len(c)) for c in clusters]


def _deskew_small_angle(img_bgr: np.ndarray, max_deg: float = 2.5) -> Tuple[np.ndarray, float]:
    """Detect and correct small scan tilt (0.20..max_deg deg) via horizontal projection-profile sweep."""
    if img_bgr is None or img_bgr.size == 0:
        return img_bgr, 0.0
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    # Downscale for fast projection sweep (~30-60ms on 300 DPI pages)
    scale = min(1.0, 1400.0 / float(max(h, w)))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1.0 else gray
    sh, sw = small.shape[:2]
    bw = cv2.adaptiveThreshold(cv2.bitwise_not(small), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -4)

    def _proj_peak(deg: float) -> float:
        m = cv2.getRotationMatrix2D((sw * 0.5, sh * 0.5), deg, 1.0)
        rot = cv2.warpAffine(bw, m, (sw, sh), flags=cv2.INTER_NEAREST)
        row_sum = np.sum(rot > 0, axis=1).astype(np.float64)
        # Reward sharp horizontal rules across the page (top-k peak concentration)
        top_k = np.sort(row_sum)[-min(10, row_sum.size):]
        return float(np.sum(top_k * top_k))

    base_score = _proj_peak(0.0)
    best_deg = 0.0
    best_score = base_score
    # Coarse sweep (0.2 deg steps) then fine sweep (0.05 deg steps)
    for deg in np.arange(-max_deg, max_deg + 0.001, 0.2):
        d = round(float(deg), 2)
        if abs(d) < 0.15:
            continue
        sc = _proj_peak(d)
        if sc > best_score:
            best_score = sc
            best_deg = d
    if abs(best_deg) >= 0.15:
        for deg in np.arange(best_deg - 0.2, best_deg + 0.201, 0.05):
            d = round(float(deg), 2)
            if abs(d) > max_deg:
                continue
            sc = _proj_peak(d)
            if sc > best_score:
                best_score = sc
                best_deg = d

    if abs(best_deg) < 0.20 or best_score <= base_score * 1.15:
        return img_bgr, 0.0
    mat = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), best_deg, 1.0)
    rotated = cv2.warpAffine(
        img_bgr,
        mat,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )
    return rotated, best_deg


def compact_wide_digit_cell(crop: np.ndarray) -> Tuple[np.ndarray, int]:
    """Pack widely spaced 1-digit-per-box glyphs inside a wide dotted amount cell for line OCR."""
    if crop is None or crop.size == 0:
        return crop, 0
    ch, cw = crop.shape[:2]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    # Use strict dark-ink threshold (175) so faint grey dotted digit-box lines do not turn into spurious '1's.
    _, bw = cv2.threshold(gray, 175, 255, cv2.THRESH_BINARY_INV)
    num_lbl, _lbls, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    boxes: List[Tuple[int, int, int, int]] = []
    for i in range(1, num_lbl):
        x, y, bw_c, bh_c, area = [int(v) for v in stats[i]]
        if bh_c < max(16, int(ch * 0.24)) or bh_c > int(ch * 0.85):
            continue
        if bw_c < 4 or bw_c > max(65, int(ch * 0.75)):
            continue
        if area < 35:
            continue
        # Skip tiny unit headers ('十億', '百万', '千', '円') near top of row 0
        if y + bh_c < int(ch * 0.36) and bh_c < int(ch * 0.34):
            continue
        # Skip thin vertical dotted/solid rule fragments (or faint '十億' border ticks)
        if (bw_c <= 5 and bh_c >= int(ch * 0.52) and area < bh_c * 3.2) or (bw_c <= 3 and bh_c >= int(ch * 0.48)):
            continue
        boxes.append((x, y, bw_c, bh_c))
    if not boxes:
        return crop, 0
    boxes.sort(key=lambda b: b[0])
    merged: List[List[int]] = [list(boxes[0])]
    for x, y, bw_c, bh_c in boxes[1:]:
        px, py, pbw, pbh = merged[-1]
        if x <= px + pbw + 3:
            nx1, ny1 = min(px, x), min(py, y)
            nx2, ny2 = max(px + pbw, x + bw_c), max(py + pbh, y + bh_c)
            merged[-1] = [nx1, ny1, nx2 - nx1, ny2 - ny1]
        else:
            merged.append([x, y, bw_c, bh_c])
    digits = [b for b in merged if b[3] >= max(18, int(ch * 0.26)) and b[2] <= max(70, int(ch * 0.80))]
    if len(digits) < 2:
        return crop, len(digits)
    gaps = [digits[i + 1][0] - (digits[i][0] + digits[i][2]) for i in range(len(digits) - 1)]
    if float(np.median(gaps)) < 14.0:
        return crop, len(digits)
    pad_x, pad_y, gap_px = 18, 14, 7
    max_dh = max(b[3] for b in digits)
    out_w = 2 * pad_x + sum(b[2] for b in digits) + gap_px * (len(digits) - 1)
    out_h = max_dh + 2 * pad_y
    canvas = np.full((out_h, out_w, 3), 255, dtype=np.uint8)
    src = crop if crop.ndim == 3 else cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
    cur_x = pad_x
    for x, y, bw_c, bh_c in digits:
        sub = src[y : y + bh_c, x : x + bw_c].copy()
        sub_g = gray[y : y + bh_c, x : x + bw_c]
        sub[sub_g >= 185] = 255
        y_off = pad_y + (max_dh - bh_c) // 2
        canvas[y_off : y_off + bh_c, cur_x : cur_x + bw_c] = sub
        cur_x += bw_c + gap_px
    return canvas, len(digits)


def _maybe_orient_90deg_page(
    page_no: int,
    img_bgr: np.ndarray,
    ocr_engine: Any,
) -> Tuple[np.ndarray, Optional[int]]:
    """Detect and restore 90-degree rotated landscape pages (e.g. Gunma) inside portrait PDFs.

    Only runs when 0-degree `detect_form_number` returned None and ruling-line energy or
    aspect ratio suggests a sideways landscape sheet. Accepts rotation ONLY when a valid
    form number is detected AND detected table cell row count does not regress.
    """
    if img_bgr is None or img_bgr.size == 0 or ocr_engine is None:
        return img_bgr, None
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    scale = min(1.0, 1000.0 / float(max(h, w)))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1.0 else gray
    sh, sw = small.shape[:2]
    bw = cv2.adaptiveThreshold(cv2.bitwise_not(small), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -4)
    horiz_open = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, sw // 20), 1)))
    vert_open = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, sh // 20))))
    horiz_energy = int(np.sum(horiz_open > 0))
    vert_energy = int(np.sum(vert_open > 0))

    is_candidate = (vert_energy > horiz_energy * 1.25) or (h > w * 1.12)
    if not is_candidate:
        return img_bgr, None

    # Order 90° CW vs 90° CCW using ink mass along left vs right margin strips
    strip_w = max(8, int(sw * 0.22))
    left_ink = int(np.sum(bw[:, :strip_w] > 0))
    right_ink = int(np.sum(bw[:, sw - strip_w :] > 0))
    rot_order = (
        (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE)
        if left_ink >= right_ink
        else (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE)
    )
    base_rows = len(detect_table_cells(img_bgr))
    for rot_code in rot_order:
        cand_img = cv2.rotate(img_bgr, rot_code)
        cand_fn, _ = detect_form_number(page_no, cand_img, page_text="", ocr_engine=ocr_engine)
        if cand_fn is not None:
            cand_rows = len(detect_table_cells(cand_img))
            if cand_rows >= base_rows:
                return cand_img, cand_fn
    return img_bgr, None


def detect_table_cells(
    img_bgr: np.ndarray,
    *,
    subdivide_tall_bands: bool = False,
) -> List[List[Tuple[int, int, int, int]]]:
    """Detect table grid lines via OpenCV morphology and return rows of (x1, y1, x2, y2) cells."""
    if img_bgr is None or img_bgr.size == 0:
        return []
    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    binary = cv2.adaptiveThreshold(
        cv2.bitwise_not(gray),
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY,
        15,
        -4,
    )

    horiz_len = max(25, w // 25)
    vert_len = max(25, h // 25)
    horiz_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (horiz_len, 1))
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, vert_len))

    horiz_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horiz_kernel)
    vert_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vert_kernel)

    # Identify row/column coordinates that span significant portions of the table
    row_proj = np.sum(horiz_lines > 0, axis=1)
    col_proj = np.sum(vert_lines > 0, axis=0)

    y_indices = np.where(row_proj >= max(40, int(w * 0.18)))[0]
    x_indices = np.where(col_proj >= max(40, int(h * 0.12)))[0]

    ys = _cluster_line_coords(y_indices, tol=max(5, h // 250))
    xs = _cluster_line_coords(x_indices, tol=max(5, w // 250))

    # Recover faint/dashed internal horizontal row dividers inside abnormally tall multi-column body bands
    # When subdivide_tall_bands=True, use valley-scored integer k subdivision directly on solid ys
    # (handles 5-row JCP form_05 blocks where headers=108px and data rows=95px).
    solid_ys = list(ys)
    used_uniform_subdivision = False
    if subdivide_tall_bands and len(xs) >= 4 and len(solid_ys) >= 4:
        hs = [solid_ys[i + 1] - solid_ys[i] for i in range(len(solid_ys) - 1)]
        normal_hs = [rh for rh in hs if int(h * 0.020) <= rh <= int(h * 0.060)]
        if len(normal_hs) >= 2:
            std_h = float(np.median(normal_hs))
            table_x1, table_x2 = xs[0], xs[-1]
            col_mask = np.ones(max(1, table_x2 - table_x1), dtype=bool)
            for gx in xs:
                mx1 = max(0, gx - table_x1 - 6)
                mx2 = min(col_mask.size, gx - table_x1 + 7)
                if mx2 > mx1:
                    col_mask[mx1:mx2] = False
            if int(np.count_nonzero(col_mask)) >= max(30, int(col_mask.size * 0.30)):
                row_ink = np.sum(gray[:, table_x1:table_x2][:, col_mask] < 185, axis=1)
                extra_sub_ys: List[int] = []
                for idx_y in range(len(solid_ys) - 1):
                    ya, yb = solid_ys[idx_y], solid_ys[idx_y + 1]
                    bh = yb - ya
                    if bh < 1.75 * std_h:
                        continue
                    k_min = max(2, int(np.floor(bh / (std_h * 1.15))))
                    k_max = min(15, int(np.ceil(bh / (std_h * 0.72))))
                    best_split: Optional[Tuple[Tuple[float, float], int, List[int]]] = None
                    for k in range(k_min, k_max + 1):
                        sub_h = bh / float(k)
                        if not (int(h * 0.024) <= sub_h <= int(h * 0.058)):
                            continue
                        pad = max(5, int(round(sub_h * 0.12)))
                        splits: List[int] = []
                        ink_scores: List[int] = []
                        for j in range(1, k):
                            y_est = ya + int(round(j * sub_h))
                            y_lo = max(ya + 8, y_est - pad)
                            y_hi = min(yb - 8, y_est + pad)
                            if y_hi <= y_lo:
                                break
                            window = row_ink[y_lo : y_hi + 1]
                            min_val = int(window.min())
                            tied = np.where(window == min_val)[0] + y_lo
                            y_best = int(tied[np.argmin(np.abs(tied - y_est))])
                            splits.append(y_best)
                            ink_scores.append(min_val)
                        if len(splits) != k - 1:
                            continue
                        sc = (float(np.mean(ink_scores)), abs(sub_h - std_h * 0.90))
                        if best_split is None or sc < best_split[0]:
                            best_split = (sc, k, splits)
                    if best_split is not None:
                        extra_sub_ys.extend(best_split[2])
                if extra_sub_ys:
                    ys = sorted(set(solid_ys) | set(extra_sub_ys))
                    used_uniform_subdivision = True

    if (not used_uniform_subdivision) and len(xs) >= 4 and len(ys) >= 2:
        table_x1, table_x2 = xs[0], xs[-1]
        table_w = max(1, table_x2 - table_x1)
        tall_gap = max(105, int(h * 0.032))
        min_sub_h = max(28, int(h * 0.011))
        # Suppress tall vertical character strokes before bridging dashed horizontal rules
        tall_chars = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 16)))
        thin_bin = cv2.subtract(binary, tall_chars)
        bridged_h = cv2.morphologyEx(thin_bin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1)))
        dashed_h = cv2.morphologyEx(
            bridged_h,
            cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, table_w // 28), 1)),
        )
        extra_ys: List[int] = []
        for idx_y in range(len(ys) - 1):
            ya, yb = ys[idx_y], ys[idx_y + 1]
            if yb - ya <= tall_gap:
                continue
            band = dashed_h[ya + 12 : yb - 12, table_x1:table_x2]
            if band.size == 0:
                continue
            proj = np.sum(band > 0, axis=1)
            cand_rel = np.where(proj >= int(table_w * 0.45))[0]
            if cand_rel.size == 0:
                continue
            sub_ys = _cluster_line_coords(cand_rel + ya + 12, tol=max(6, h // 220))
            last_kept = ya
            for sy in sub_ys:
                if sy - last_kept >= min_sub_h and yb - sy >= min_sub_h:
                    extra_ys.append(sy)
                    last_kept = sy
        if extra_ys:
            ys = sorted(set(ys) | set(extra_ys))

    if len(ys) < 2 or len(xs) < 2:
        return []

    grid: List[List[Tuple[int, int, int, int]]] = []
    inset = max(4, min(h, w) // 350)
    for r in range(len(ys) - 1):
        y1, y2 = ys[r] + inset, ys[r + 1] - inset
        if y2 - y1 < 12:
            continue
        row_cells: List[Tuple[int, int, int, int]] = []
        for c in range(len(xs) - 1):
            x1, x2 = xs[c] + inset, xs[c + 1] - inset
            if x2 - x1 < 12:
                continue
            row_cells.append((x1, y1, x2, y2))
        if row_cells:
            grid.append(row_cells)
    return grid


_DATE_RE = re.compile(r"(?:令和|平成|昭和|[RHS])\s*\d{1,2}\s*[年./]\s*\d{1,2}\s*[月./]\s*\d{1,2}\s*日?")
_HEADER_KEYWORDS = (
    ("amount_raw", ("金額", "支出額", "寄附額", "収入額")),
    ("date_str", ("年月日", "日付", "月日")),
    ("payer_or_payee", ("氏名", "名称", "寄附者", "支出を受けた者", "相手方")),
    ("address", ("住所", "所在地")),
    ("occupation", ("職業", "役職")),
    ("item_name", ("目的", "支出の目的", "項目", "種別")),
    ("remarks", ("備考", "摘要")),
)


def _infer_header_mapping(row_texts: List[str]) -> Optional[Dict[int, str]]:
    mapping: Dict[int, str] = {}
    for idx, txt in enumerate(row_texts):
        norm = normalize_text(txt) or ""
        if not norm:
            continue
        for field_name, kws in _HEADER_KEYWORDS:
            if any(kw in norm for kw in kws):
                mapping[idx] = field_name
                break
    return mapping if len(mapping) >= 2 else None


def _is_total_row(row_texts: List[str]) -> bool:
    joined = "".join((normalize_text(t) or "") for t in row_texts[:3]).replace(" ", "")
    return ("合計" in joined) or ("ページ計" in joined) or (joined in ("計", "小計", "この頁の小計"))


_FORM_NOISE_RE = re.compile(
    r"^(?:[\(（]?その\d+[\)）]?|[\(（]?単位[：:]円[\)）]?|記載要領|別紙|様式第?\d+号.*)$"
)


def _is_boilerplate_row(non_empty: List[str]) -> bool:
    joined = "".join(non_empty).replace(" ", "")
    if _FORM_NOISE_RE.match(joined):
        return True
    if "十億" in joined and any(k in joined for k in ("百万", "千", "円")):
        return True
    if joined in ("(その7)", "(その14)", "(その15)", "年月日", "金額", "氏名", "住所", "職業"):
        return True
    return False


def _find_digit_box_span(table_rows: List[List[Tuple[str, float]]], scan_rows: int = 4) -> Optional[Tuple[int, int]]:
    """Detect column index span (c_start, c_end) for 1-digit-per-box '十億|百万|千|円' amount columns."""
    for row in table_rows[:scan_rows]:
        unit_cols = [
            idx
            for idx, (txt, _conf) in enumerate(row)
            if any(u in (normalize_text(txt) or "") for u in ("十億", "億", "百万", "千", "円"))
            and len((normalize_text(txt) or "")) <= 6
        ]
        if len(unit_cols) >= 3:
            return min(unit_cols), max(unit_cols)
    return None


def _merge_digit_cells_in_row(texts: List[str], digit_span: Optional[Tuple[int, int]]) -> Optional[str]:
    """Merge contiguous single-digit boxes (e.g. ['1','0','0','0','0','0']) into one numeric string."""
    if digit_span is not None:
        c1, c2 = digit_span
        sub = texts[c1 : min(len(texts), c2 + 1)]
        parts: List[str] = []
        started = False
        for t in sub:
            norm = (normalize_text(t) or "").replace("¥", "").replace("￥", "").replace("円", "").strip()
            if not norm:
                continue
            # If cell has compact digits only, append them; handle 'l'/'I' -> '1' inside digit column
            clean = norm.replace("I", "1").replace("l", "1").replace(",", "").replace(" ", "")
            if clean.isdigit():
                parts.append(clean)
                started = True
            elif started:
                break
        if parts:
            return "".join(parts)

    # Heuristic fallback: contiguous run of >= 4 single-digit cells in the row
    run: List[str] = []
    best_run: List[str] = []
    for t in texts:
        norm = (normalize_text(t) or "").strip()
        if len(norm) == 1 and norm.isdigit():
            run.append(norm)
            if len(run) > len(best_run):
                best_run = list(run)
        else:
            run = []
    if len(best_run) >= 4:
        return "".join(best_run)
    return None


def _parse_grid_rows(
    table_rows: List[List[Tuple[str, float]]],
    section_type: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """Map cell grids (text, conf) into raw row dicts and extract page_total if present."""
    if not table_rows:
        return [], None

    col_map: Optional[Dict[int, str]] = None
    start_idx = 0
    for idx in range(min(3, len(table_rows))):
        texts = [c[0] for c in table_rows[idx]]
        inferred = _infer_header_mapping(texts)
        if inferred is not None:
            col_map = inferred
            start_idx = idx + 1
            break

    digit_span = _find_digit_box_span(table_rows)
    raw_rows: List[Dict[str, Any]] = []
    page_total: Optional[int] = None

    for row in table_rows[start_idx:]:
        texts = [c[0] for c in row]
        confs = [c[1] for c in row if (normalize_text(c[0]) is not None)]
        norm_texts = [normalize_text(t) for t in texts]
        non_empty = [t for t in norm_texts if t is not None]
        if not non_empty:
            continue

        if _is_boilerplate_row(non_empty):
            continue

        merged_digit_str = _merge_digit_cells_in_row(texts, digit_span)

        row_conf = float(min(confs)) if confs else 1.0
        raw_joined = " | ".join(non_empty)

        if _is_total_row(texts):
            if merged_digit_str:
                cands = extract_amount_candidates(merged_digit_str)
                if cands:
                    page_total = cands[-1]
                    continue
            for t in reversed(texts):
                cands = extract_amount_candidates(t, require_currency_or_hundreds=True)
                if cands:
                    page_total = cands[-1]
                    break
            continue

        record: Dict[str, Any] = {
            "section_type": section_type,
            "item_name": None,
            "amount_candidates": [],
            "date_str": None,
            "payer_or_payee": None,
            "address": None,
            "occupation": None,
            "remarks": None,
            "raw_text": raw_joined,
            "confidence": row_conf,
        }

        if col_map:
            for cidx, field_name in col_map.items():
                if cidx >= len(texts):
                    continue
                val = texts[cidx]
                if field_name == "amount_raw":
                    record["amount_candidates"] = extract_amount_candidates(val)
                else:
                    record[field_name] = normalize_text(val)
            if not record["amount_candidates"] and merged_digit_str:
                record["amount_candidates"] = extract_amount_candidates(merged_digit_str)
        else:
            if merged_digit_str:
                record["amount_candidates"] = extract_amount_candidates(merged_digit_str)
            # Heuristic mapping when header is absent
            for t in non_empty:
                cands = extract_amount_candidates(t, require_currency_or_hundreds=True)
                if cands and not record["amount_candidates"]:
                    record["amount_candidates"] = cands
                elif _DATE_RE.search(t) and record["date_str"] is None:
                    record["date_str"] = t
                elif any(t.endswith(suf) for suf in ("都", "道", "府", "県", "市", "区", "町", "村")) and record["address"] is None:
                    record["address"] = t
                elif record["item_name"] is None:
                    record["item_name"] = t
                elif record["payer_or_payee"] is None:
                    record["payer_or_payee"] = t
                elif record["remarks"] is None:
                    record["remarks"] = t

        raw_rows.append(record)

    return raw_rows, page_total


def is_garbled_scanner_text(text: str) -> bool:
    """Detect scanner-embedded OCR text layers corrupted by ruling lines ('I'/'l'/'＇') or replacement symbols."""
    if not text:
        return False
    norm = unicodedata.normalize("NFKC", text)
    grid_hits = len(re.findall(r"(?:^|\s)[Iil｜|](?:\s+[Iil｜|]){2,}", norm))
    standalone_pipes = len(re.findall(r"(?:^|\s)[Iil｜|](?=\s|$)", norm))
    quote_hits = len(re.findall(r"['＇’`]{2,}|(?:^|\s)['＇’](?:\s+['＇’]){2,}", text))
    digit_grid_hits = len(re.findall(r"(?=\d\s*[Iil｜|]\s*\d)", norm))
    cid_hits = len(re.findall(r"\(cid:\d+\)", text))
    is_non_checkbox_form = not re.search(
        r"その\s*(?:1\b|2\b|17|20)|収支の総括表|政治団体の区分|資産等の有無|宣誓書|第15号|第16号",
        re.sub(r"\s+", "", norm),
    )
    broken_box_lines = 0
    for ln in norm.splitlines():
        lns = ln.strip()
        if "■" in lns and not re.search(r"政党|支部|団体|区域|法第|有|無|領収書|監査|確認書|第\d号", lns):
            if is_non_checkbox_form or re.search(r"[ぁ-んァ-ン0-9「」\s]■|■[ぁ-んァ-ン0-9「」\s]", lns):
                broken_box_lines += 1
    broken_glyph_hits = len(re.findall(r"[′'＇][lIi1][ヽヾ]|月[ヽヾ]|一ユ|ヨ■", text))
    return (
        grid_hits >= 2
        or standalone_pipes >= 3
        or quote_hits >= 2
        or digit_grid_hits >= 3
        or cid_hits >= 1
        or broken_box_lines >= (1 if is_non_checkbox_form else 2)
        or broken_glyph_hits >= 2
    )


def _looks_like_usable_text(text: str) -> bool:
    cleaned = (text or "").strip()
    if len(cleaned) < 12:
        return False
    if is_garbled_scanner_text(cleaned):
        return False
    # Ignore PDFs that only contain "(cid:123)" placeholders
    without_cid = re.sub(r"\(cid:\d+\)", "", cleaned).strip()
    return len(without_cid) >= 10


def _detect_section_type(text: str) -> Optional[str]:
    norm = normalize_text(text) or ""
    for kw in ("政治活動費", "経常経費", "寄附", "機関紙誌", "組織活動費", "選挙関係費", "調査研究費", "事務所費"):
        if kw in norm:
            return kw
    return None


def _is_non_form_attachment(text: str) -> bool:
    """Return True for audit reports, confirmations, and free-form attachments excluded from 様式 tables."""
    norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    if not norm:
        return False
    # その20 (宣誓書) / 第15号様式 / 第16号様式 must never be discarded as attachments
    if any(
        k in norm
        for k in (
            "宣誓書",
            "その20",
            "真実に相違ありません",
            "政治資金規正法に従",
            "記入もれ注意",
            "領収書等を徴し",
            "潮収書等を",
            "支出の目的書",
            "第15号様式",
            "第16号様式",
        )
    ) or ("添付書類" in norm and "領収書等の写し" in norm):
        return False
    if any(k in norm for k in ("政治資金監査報告書", "政治資金監査意見書", "監査意見書")):
        return True
    if ("(別紙)" in norm or re.search(r"別紙[1-9０-９]", norm)) and "第16号様式" not in norm:
        return True
    if "確認書" in norm and "宣誓書" not in norm and "国会議員関係政治団体" in norm and "収入総額" not in norm:
        return True
    # Errata / correction sheets listing multiple distinct そのX form sections (e.g. "上段が訂正後、下段が訂正前")
    distinct_sono = set(re.findall(r"その(1?\d)", norm))
    if "訂正後" in norm or "訂正前" in norm:
        return True
    if len(distinct_sono) >= 3 and "収入総額" not in norm and "経常経費" not in norm:
        return True
    return False


def _inspect_checkbox_fill(crop: np.ndarray) -> Optional[int]:
    """Detect whether a leading solid checkbox square (■) in a compact option cell is filled (1) or hollow (0)."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    if h < 12 or h > 90 or w < 12:
        return None
    scan_w = min(w, 60)
    roi = crop[:, :scan_w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
    _, bin_inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    num_labels, _lbls, stats, _ = cv2.connectedComponentsWithStats(bin_inv, connectivity=8)
    best_score: Optional[int] = None
    best_area = 0
    for lbl in range(1, num_labels):
        x, y, bw, bh, area = stats[lbl]
        if bw < 15 or bh < 15 or bw > 44 or bh > 44:
            continue
        aspect = bw / float(max(1, bh))
        if not (0.75 <= aspect <= 1.35):
            continue
        box_area = bw * bh
        pad_x = max(3, bw // 5)
        pad_y = max(3, bh // 5)
        interior = bin_inv[y + pad_y : y + bh - pad_y, x + pad_x : x + bw - pad_x]
        if interior.size == 0:
            continue
        fill_ratio = float(np.count_nonzero(interior)) / float(interior.size)
        if fill_ratio >= 0.55 and box_area > best_area:
            best_area = box_area
            best_score = 1
        elif fill_ratio <= 0.08 and box_area > best_area:
            best_area = box_area
            best_score = 0
    return best_score


def _build_2d_text_grid_from_plumber_page(p_page: Any) -> List[List[Tuple[str, float]]]:
    """Reconstruct a 2D row-and-column text grid using pdfplumber word bounding boxes."""
    try:
        words = p_page.extract_words(x_tolerance=3, y_tolerance=3, keep_blank_chars=False) or []
    except Exception:
        words = []
    if not words:
        return []

    # Detect vector horizontal strikethrough rules crossing middle glyph height on text-layer PDFs
    strike_rules: List[Tuple[float, float, float]] = []
    try:
        for ln in getattr(p_page, "lines", None) or []:
            lx0 = float(ln.get("x0", 0.0))
            lx1 = float(ln.get("x1", lx0))
            ltop = float(ln.get("top", 0.0))
            lbot = float(ln.get("bottom", ltop))
            if abs(lbot - ltop) <= 2.5 and (lx1 - lx0) >= 12.0:
                strike_rules.append((lx0, lx1, (ltop + lbot) * 0.5))
        for rc in getattr(p_page, "rects", None) or []:
            rx0 = float(rc.get("x0", 0.0))
            rx1 = float(rc.get("x1", rx0))
            rtop = float(rc.get("top", 0.0))
            rbot = float(rc.get("bottom", rtop))
            if abs(rbot - rtop) <= 2.8 and (rx1 - rx0) >= 12.0:
                strike_rules.append((rx0, rx1, (rtop + rbot) * 0.5))
    except Exception:
        strike_rules = []

    items = []
    for w in words:
        txt = normalize_text(w.get("text"))
        if not txt:
            continue
        x0 = float(w.get("x0", 0.0))
        x1 = float(w.get("x1", x0))
        top = float(w.get("top", 0.0))
        bot = float(w.get("bottom", top))
        cy = (top + bot) * 0.5
        h = max(4.0, bot - top)
        w_len = x1 - x0
        if strike_rules and w_len >= 10.0 and h >= 5.0:
            for lx0, lx1, ly in strike_rules:
                if (top + 0.25 * h) <= ly <= (bot - 0.25 * h):
                    overlap = min(x1, lx1) - max(x0, lx0)
                    if overlap >= 0.70 * w_len:
                        txt = f"⟦STRIKE:{txt}⟧"
                        break
        items.append((cy, x0, x1, h, txt))
    if not items:
        return []

    items.sort(key=lambda t: (t[0], t[1]))
    bands: List[Tuple[float, float, List[Tuple[float, float, str]]]] = []
    for cy, x0, x1, h, txt in items:
        if bands:
            anchor_cy, b_h, b_words = bands[-1]
            x_overlaps = any(not (x1 <= bx0 + 2.0 or x0 >= bx1 - 2.0) for bx0, bx1, _ in b_words)
            y_tol = max(4.2, max(b_h, h) * 0.42) if x_overlaps else max(6.2, max(b_h, h) * 0.60)
            if abs(cy - anchor_cy) <= y_tol:
                bands[-1] = (anchor_cy, max(b_h, h), b_words + [(x0, x1, txt)])
                continue
        bands.append((cy, h, [(x0, x1, txt)]))

    grid: List[List[Tuple[str, float]]] = []
    for _cy, _h, b_words in bands:
        b_words.sort(key=lambda t: t[0])
        cells: List[Tuple[str, float]] = []
        cur_txt = b_words[0][2]
        prev_x1 = b_words[0][1]
        for x0, x1, txt in b_words[1:]:
            split_on_date = (
                (_DATE_RE.search(txt) and not re.search(r"[RSH令和平成昭和]\s*$", cur_txt))
                or (_DATE_RE.search(cur_txt) and not re.match(r"^\d{1,2}\s*[./月日]", txt))
            )
            if (x0 - prev_x1 < 7.5) and not split_on_date:
                cur_txt = f"{cur_txt} {txt}"
            else:
                cells.append((cur_txt, 1.0))
                cur_txt = txt
            prev_x1 = max(prev_x1, x1)
        cells.append((cur_txt, 1.0))
        grid.append(cells)
    return grid


def _inspect_son17_asset_hints(
    img_bgr: Optional[np.ndarray],
    cells_grid: List[List[Tuple[int, int, int, int]]],
    recognized_grid: List[List[Tuple[str, float]]],
) -> Dict[str, int]:
    """Detect 有 (1) vs 無 (0) marks in その17 rows by comparing OpenCV cell pixel densities."""
    hints: Dict[str, int] = {}
    if img_bgr is None or img_bgr.size == 0 or not cells_grid or not recognized_grid:
        return hints

    h, w = img_bgr.shape[:2]
    col_yes: Optional[int] = None
    col_no: Optional[int] = None
    for row_texts in recognized_grid:
        comp_cells = [re.sub(r"\s+", "", unicodedata.normalize("NFKC", c[0] or "")) for c in row_texts]
        if "有" in comp_cells and "無" in comp_cells:
            col_yes = comp_cells.index("有")
            col_no = comp_cells.index("無")
            break

    if col_yes is None:
        min_w = max(16, int(w * 0.015))
        max_w = int(w * 0.26)
        for r_boxes in cells_grid:
            if len(r_boxes) >= 3:
                w0 = r_boxes[0][2] - r_boxes[0][0]
                for c_idx in range(1, len(r_boxes) - 1):
                    w1 = r_boxes[c_idx][2] - r_boxes[c_idx][0]
                    w2 = r_boxes[c_idx + 1][2] - r_boxes[c_idx + 1][0]
                    if w0 > max(w1, w2) and min_w <= w1 <= max_w and min_w <= w2 <= max_w and abs(w1 - w2) <= max(30, int(w * 0.025)):
                        col_yes, col_no = c_idx, c_idx + 1
                        break
            if col_yes is not None:
                break

    if col_yes is None or col_no is None:
        return hints

    son17_pats: Tuple[Tuple[str, str], ...] = (
        ("ア", r"^(?:\(ア\)|ア[\s　.])|土地(?!の賃借権)"),
        ("イ", r"^(?:\(イ\)|イ[\s　.])|建物(?!の所有)"),
        ("ウ", r"^(?:\(ウ\)|ウ[\s　.])|地上権|賃借権"),
        ("エ", r"^(?:\(エ\)|[エ工][\s　.]|[エ工]取)|動産"),
        ("オ", r"^(?:\(オ\)|[オォす][\s　.]|[オォす]預)|預金|貯金"),
        ("カ", r"^(?:\(カ\)|[カ力][\s　.])|金銭信託|金.*信託|[カ力]金"),
        ("キ", r"^(?:\(キ\)|キ[\s　.])|有価証券|証\s*券"),
        ("ク", r"^(?:\(ク\)|ク[\s　.])|出資による権利"),
        ("ケ", r"^(?:\(ケ\)|ケ[\s　.])|貸付金"),
        ("コ", r"^(?:\(コ\)|コ[\s　.])|敷金"),
        ("サ", r"^(?:\(サ\)|サ[\s　.])|施設の利用|利用に関する[権程]|政科の価値"),
        ("シ", r"^(?:\(シ\)|シ[\s　.])|借入金"),
    )

    def _checkbox_hole_fill(crop: np.ndarray) -> Optional[float]:
        ch_c, cw_c = crop.shape[:2]
        if ch_c < 16 or cw_c < 16:
            return None
        pad = min(4, ch_c // 6, cw_c // 6)
        roi = crop[pad : ch_c - pad, pad : cw_c - pad]
        if roi.size == 0:
            return None
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
        _, bin_inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        num_labels, _lbls, stats, _ = cv2.connectedComponentsWithStats(bin_inv, connectivity=8)
        best_area = 0
        best_fill: Optional[float] = None
        for lbl in range(1, num_labels):
            x, y, bw, bh, _area = stats[lbl]
            if bw < 14 or bh < 14 or bw > min(ch_c, 68) or bh > min(ch_c, 68):
                continue
            aspect = bw / float(max(1, bh))
            if not (0.65 <= aspect <= 1.50):
                continue
            ix1 = x + max(3, bw // 4)
            ix2 = x + bw - max(3, bw // 4)
            iy1 = y + max(3, bh // 4)
            iy2 = y + bh - max(3, bh // 4)
            if ix2 <= ix1 or iy2 <= iy1:
                continue
            inner = bin_inv[iy1:iy2, ix1:ix2]
            box_area = bw * bh
            if box_area > best_area:
                best_area = box_area
                best_fill = float(np.count_nonzero(inner)) / float(inner.size)
        return best_fill

    def _interior_ink_stats(crop: np.ndarray) -> Tuple[float, int]:
        ch_c, cw_c = crop.shape[:2]
        if ch_c < 10 or cw_c < 10:
            return 0.0, 0
        pad_x = max(6, min(20, cw_c // 10))
        pad_y = max(4, min(14, ch_c // 6))
        if cw_c - 2 * pad_x < 4 or ch_c - 2 * pad_y < 4:
            return 0.0, 0
        roi = crop[pad_y : ch_c - pad_y, pad_x : cw_c - pad_x]
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
        _, bin_inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        nz = int(np.count_nonzero(bin_inv))
        return float(nz) / float(bin_inv.size), nz

    for r_boxes, r_texts in zip(cells_grid, recognized_grid):
        if max(col_yes, col_no) >= len(r_boxes):
            continue
        row_label = re.sub(r"\s+", "", unicodedata.normalize("NFKC", " ".join(c[0] or "" for c in r_texts[:col_yes])))
        matched_key: Optional[str] = None
        for ikey, pat in son17_pats:
            if re.search(pat, row_label):
                matched_key = ikey
                break
        if matched_key is None or matched_key in hints:
            continue

        x1y, y1y, x2y, y2y = r_boxes[col_yes]
        x1n, y1n, x2n, y2n = r_boxes[col_no]
        crop_y = img_bgr[y1y:y2y, x1y:x2y]
        crop_n = img_bgr[y1n:y2n, x1n:x2n]
        sy = _inspect_checkbox_fill(crop_y)
        sn = _inspect_checkbox_fill(crop_n)
        if sy == 1 and sn != 1:
            hints[matched_key] = 1
            continue
        if sn == 1 and sy != 1:
            hints[matched_key] = 0
            continue

        hy = _checkbox_hole_fill(crop_y)
        hn = _checkbox_hole_fill(crop_n)
        if hy is not None and hn is not None:
            if hy >= 0.07 and hy >= max(hn * 2.0, hn + 0.04):
                hints[matched_key] = 1
                continue
            if hn >= 0.07 and hn >= max(hy * 2.0, hy + 0.04):
                hints[matched_key] = 0
                continue

        ry, cnt_y = _interior_ink_stats(crop_y)
        rn, cnt_n = _interior_ink_stats(crop_n)
        if max(ry, rn) >= 0.0055 and abs(cnt_y - cnt_n) >= 35:
            if ry >= max(rn * 1.25, rn + 0.0025):
                hints[matched_key] = 1
            elif rn >= max(ry * 1.25, ry + 0.0025):
                hints[matched_key] = 0
    return hints


def _extract_cover_left_lines_and_checkbox_hints(
    img_bgr: np.ndarray,
    cells_grid: List[List[Tuple[int, int, int, int]]],
    recognized_grid: List[List[Tuple[str, float]]],
    ocr_engine: OcrEngineProtocol,
) -> Tuple[List[str], Dict[str, int]]:
    """Recover open-layout left-half lines (address, rep, treasurer) & checkbox states on その1表紙."""
    left_lines: List[str] = []
    checkbox_hints: Dict[str, int] = {}
    if img_bgr is None or img_bgr.size == 0:
        return left_lines, checkbox_hints

    h, w = img_bgr.shape[:2]
    all_x1 = [box[0] for row in (cells_grid or []) for box in row]
    mid_cands = [x for x in all_x1 if w * 0.35 <= x <= w * 0.65]
    if mid_cands:
        left_end_x = int(min(mid_cands))
    else:
        raw_min = min(all_x1) if all_x1 else 0
        left_end_x = int(raw_min) if raw_min > w * 0.35 else int(w * 0.54)
    cell_fn = getattr(ocr_engine, "recognize_cell", ocr_engine.recognize_region)

    # 1. Left-half line extraction with label/value vertical-divider splitting
    if left_end_x > w * 0.30:
        left_crop = img_bgr[:, :left_end_x].copy()
        gray = cv2.cvtColor(left_crop, cv2.COLOR_BGR2GRAY)
        _, bin_inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        h_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (90, 1)))
        v_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 70)))

        # Locate an inner vertical border separating printed field labels (e.g. '1政治団体の名称') from values
        label_div_x: Optional[int] = None
        v_col_sums = (v_lines > 0).sum(axis=0)
        x_lo = int(left_end_x * 0.22)
        x_hi = int(left_end_x * 0.46)
        if x_hi > x_lo:
            best_rel = int(np.argmax(v_col_sums[x_lo:x_hi]))
            if int(v_col_sums[x_lo + best_rel]) >= int(h * 0.20):
                label_div_x = x_lo + best_rel

        line_mask = cv2.bitwise_or(h_lines, v_lines)
        line_mask = cv2.dilate(line_mask, np.ones((3, 3), np.uint8), iterations=1)
        clean_bin = cv2.bitwise_and(bin_inv, cv2.bitwise_not(line_mask))

        # Suppress isolated 1-2px specks before band projection
        clean_bin = cv2.morphologyEx(clean_bin, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        row_proj = (clean_bin > 0).sum(axis=1)
        in_band = False
        y_start = 0
        bands: List[Tuple[int, int]] = []
        for y_idx, val in enumerate(row_proj):
            if val >= 8 and not in_band:
                in_band = True
                y_start = max(0, y_idx - 4)
            elif val < 4 and in_band:
                y_end = min(h, y_idx + 4)
                if y_end - y_start >= 12:
                    bands.append((y_start, y_end))
                in_band = False
        if in_band:
            bands.append((y_start, h))

        clean_bgr = left_crop.copy()
        clean_bgr[line_mask > 0] = (255, 255, 255)

        for y1, y2 in bands:
            band_bin = clean_bin[y1:y2, :]
            col_proj = (band_bin > 0).sum(axis=0)
            xs_active = np.where(col_proj >= 2)[0]
            if len(xs_active) == 0:
                continue
            segments: List[Tuple[int, int]] = []
            seg_start = int(xs_active[0])
            prev_x = int(xs_active[0])
            for x_val in xs_active[1:]:
                xi = int(x_val)
                if xi - prev_x >= 16:
                    segments.append((max(0, seg_start - 5), min(left_end_x, prev_x + 5)))
                    seg_start = xi
                prev_x = xi
            segments.append((max(0, seg_start - 5), min(left_end_x, prev_x + 5)))

            # Split any segment straddling label/value vertical border or exceeding 6x height for PARSEQ clarity
            split_segments: List[Tuple[int, int]] = []
            max_seg_w = max(280, (y2 - y1) * 6)
            for sx1, sx2 in segments:
                if label_div_x is not None and sx1 + 12 < label_div_x < sx2 - 12:
                    halves_sx = [
                        (sx1, max(sx1 + 4, label_div_x - 3)),
                        (min(sx2 - 4, label_div_x + 4), sx2),
                    ]
                else:
                    halves_sx = [(sx1, sx2)]
                for hx1, hx2 in halves_sx:
                    if hx2 - hx1 <= max_seg_w:
                        split_segments.append((hx1, hx2))
                    else:
                        sub_cp = col_proj[hx1:hx2]
                        zero_runs = np.where(sub_cp <= 1)[0]
                        if len(zero_runs) > 0:
                            # Find widest gap nearest midpoint
                            mid_rel = (hx2 - hx1) // 2
                            best_gap_x = int(zero_runs[int(np.argmin(np.abs(zero_runs - mid_rel)))]) + hx1
                            if best_gap_x - hx1 >= 12 and hx2 - best_gap_x >= 12:
                                split_segments.append((hx1, best_gap_x))
                                split_segments.append((best_gap_x, hx2))
                            else:
                                split_segments.append((hx1, hx2))
                        else:
                            split_segments.append((hx1, hx2))

            seg_texts: List[str] = []
            for sx1, sx2 in split_segments:
                if sx2 - sx1 < 8:
                    continue
                seg_crop = clean_bgr[y1:y2, sx1:sx2]
                txt, _cf = _call_cell_ocr(cell_fn, seg_crop, "free")
                nt = normalize_text(txt)
                if nt:
                    seg_texts.append(nt)
            if seg_texts:
                left_lines.append(" ".join(seg_texts))

    # 2. Pixel inspection on right-side cover checkbox cells
    hint_rules = (
        ("is_area_multi_pref", r"2以上の都道府県"),
        ("is_area_single_pref", r"(?:同一の|一の|司一の)?都道府県の区域内"),
        ("fund_yes", r"^有$"),
        ("fund_no", r"^無$"),
        ("is_diet_clause_1", r"第1号に係る国会議員関係"),
        ("is_diet_clause_2", r"第2号に係る国会議員関係"),
        ("is_diet_clause_3", r"第3号に係る国会議員関係"),
        ("is_diet_deemed", r"みなし国会議員関係|第19条の7第2項|第19条の16の3"),
        ("is_cat_other_branch", r"その他の政治団体の支部"),
        ("is_cat_party_branch", r"(?:政党の)?支部$"),
        ("is_cat_party", r"^政党$"),
        ("is_cat_fund_org", r"政治資金団体"),
        ("is_cat_law18_2", r"第18条の2"),
        ("is_cat_other", r"その他の政治団体(?!の支部)"),
    )
    for row_boxes, row_texts in zip(cells_grid or [], recognized_grid or []):
        for c_idx, ((x1, y1, x2, y2), (txt, _cf)) in enumerate(zip(row_boxes, row_texts)):
            comp = re.sub(r"[\s□■☑☐●◆◇図回四区レL\.]+", "", unicodedata.normalize("NFKC", txt or ""))
            if not comp:
                continue
            matched_keys = [key for key, pat in hint_rules if re.search(pat, comp)]
            if not matched_keys:
                continue
            state = _inspect_checkbox_fill(img_bgr[y1:y2, x1:x2])
            if state is None and c_idx > 0:
                px1, py1, px2, py2 = row_boxes[c_idx - 1]
                if (px2 - px1) <= 85:
                    state = _inspect_checkbox_fill(img_bgr[py1:py2, px1:px2])
            if state is None and len(matched_keys) == 1 and x1 > 0:
                wx1 = max(0, x1 - 45)
                wx2 = min(w, x1 + 45)
                if wx2 > wx1:
                    state = _inspect_checkbox_fill(img_bgr[y1:y2, wx1:wx2])
            if state is None:
                continue
            checkbox_hints[matched_keys[0]] = state

    return left_lines, checkbox_hints


def _route_grid_by_form(
    form_no: Optional[int],
    grid: List[List[Tuple[str, float]]],
    fallback_text: str = "",
    left_lines: Optional[List[str]] = None,
    checkbox_hints: Optional[Dict[str, int]] = None,
    asset_hints: Optional[Dict[str, int]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    if _is_non_form_attachment(fallback_text):
        return [], None
    if form_no == 1:
        rows = parse_son1_cover(grid, fallback_text=fallback_text)
        for r in rows:
            if r.get("remarks"):
                r["remarks"] = str(r["remarks"]).replace("一の都道府県の区域内", "同一の都道府県の区域内")
        structured = parse_son1_cover_structured(
            grid,
            fallback_text=fallback_text,
            left_lines=left_lines,
            checkbox_hints=checkbox_hints,
        )
        # Ensure structured summary details (name/address/rep/treasurer/area/diet) are visible in rows if missing
        existing_items = {str(r.get("item_name") or "") for r in rows}
        if structured.get("org_name_raw") and "政治団体の名称" not in existing_items:
            rows.insert(0, {
                "section_type": "その1(表紙)",
                "item_name": "政治団体の名称",
                "amount_candidates": [],
                "date_str": None,
                "payer_or_payee": structured["org_name_raw"],
                "address": structured.get("office_address_raw"),
                "occupation": None,
                "remarks": structured.get("phone_number_raw"),
                "raw_text": structured["org_name_raw"],
                "confidence": structured.get("confidence"),
            })
        else:
            for r in rows:
                if r.get("item_name") == "政治団体の名称":
                    if not r.get("address") and structured.get("office_address_raw"):
                        r["address"] = structured["office_address_raw"]
                    if not r.get("remarks") and structured.get("phone_number_raw"):
                        r["remarks"] = structured["phone_number_raw"]
        for lbl, key in (
            ("代表者の氏名", "representative_name_raw"),
            ("会計責任者の氏名", "treasurer_name_raw"),
            ("事務担当者の氏名", "clerk_name_raw"),
        ):
            if structured.get(key) and lbl not in existing_items:
                rows.append({
                    "section_type": "その1(表紙)",
                    "item_name": lbl,
                    "amount_candidates": [],
                    "date_str": None,
                    "payer_or_payee": structured[key],
                    "address": None,
                    "occupation": None,
                    "remarks": None,
                    "raw_text": f"{lbl}: {structured[key]}",
                    "confidence": structured.get("confidence"),
                })
        return rows, None
    if form_no == 2:
        return parse_son2_summary(grid)
    if form_no == 13:
        return parse_son13_expense_summary(grid)
    if form_no == 17:
        return parse_son17_asset_summary(grid, fallback_text=fallback_text, asset_hints=asset_hints)
    if form_no == 20:
        return parse_son20_oath(grid, fallback_text=fallback_text)
    if form_no == 1015:
        return parse_style15_no_receipt(grid)
    if form_no == 1016:
        return parse_style16_purpose(grid, fallback_text=fallback_text)
    if form_no is not None and 3 <= form_no <= 20:
        return parse_form_detail_grid(form_no, grid)
    section_type = _detect_section_type(fallback_text or " ".join(c[0] for r in grid[:2] for c in r))
    return _parse_grid_rows(grid, section_type=section_type)


def _infer_column_profiles(header_rows: List[List[Tuple[str, float]]]) -> Dict[int, str]:
    """Infer per-column vocabulary constraint profiles ('amount'|'date'|'occupation') from top table header rows."""
    by_col: Dict[int, str] = {}
    for row in header_rows:
        for c_idx, (txt, _conf) in enumerate(row):
            if c_idx < 2:
                continue
            cleaned = re.sub(r"\s+", "", normalize_text(txt) or "")
            if cleaned:
                by_col[c_idx] = by_col.get(c_idx, "") + cleaned

    profiles: Dict[int, str] = {}
    for c_idx, hdr in by_col.items():
        if any(k in hdr for k in ("氏名", "名称", "住所", "所在地", "備考")):
            continue
        if "職業" in hdr:
            profiles[c_idx] = "occupation"
        elif "年月日" in hdr or "年月" in hdr:
            profiles[c_idx] = "date"
        elif any(k in hdr for k in ("金額", "十億", "百万", "千", "円")):
            profiles[c_idx] = "amount"
    return profiles


def _infer_summary_column_profiles(
    header_rows: List[List[Tuple[str, float]]],
    cells_grid: List[List[Tuple[int, int, int, int]]],
    img_w: int,
) -> Dict[int, str]:
    """Infer column profiles ('single_digit'|'amount') for form_02 / form_13 summary tables."""
    by_col: Dict[int, str] = {}
    for row in header_rows:
        for c_idx, (txt, _conf) in enumerate(row):
            if c_idx < 1:
                continue
            cleaned = re.sub(r"\s+", "", normalize_text(txt) or "")
            if cleaned:
                by_col[c_idx] = by_col.get(c_idx, "") + cleaned

    skip_keys = ("氏名", "名称", "住所", "所在地", "備考", "項目", "区分", "摘要")
    digit_keys = ("十億", "億", "千万", "百万", "十万", "万", "千", "百", "十", "円")
    narrow_thresh = max(72, int(img_w * 0.042))
    profiles: Dict[int, str] = {}
    for c_idx, hdr in by_col.items():
        if any(k in hdr for k in skip_keys):
            continue
        if "金額" in hdr or any(k in hdr for k in digit_keys):
            widths = sorted(
                r[c_idx][2] - r[c_idx][0]
                for r in cells_grid
                if c_idx < len(r)
            )
            med_w = widths[len(widths) // 2] if widths else (narrow_thresh + 1)
            if med_w <= narrow_thresh and "金額" not in hdr and any(k in hdr for k in digit_keys):
                profiles[c_idx] = "single_digit"
            else:
                profiles[c_idx] = "amount"
    return profiles


def _call_cell_ocr(cell_fn: Any, crop: np.ndarray, column_profile: str = "free") -> Tuple[str, float]:
    """Call recognize_cell(..., column_profile=...) while remaining compatible with 1-arg mocks."""
    if column_profile != "free":
        try:
            return cell_fn(crop, column_profile=column_profile)
        except TypeError:
            pass
    return cell_fn(crop)


def _build_structured_data(
    form_no: Optional[int],
    grid: List[List[Tuple[str, float]]],
    fallback_text: str,
    *,
    left_lines: Optional[List[str]] = None,
    checkbox_hints: Optional[Dict[str, int]] = None,
    asset_hints: Optional[Dict[str, int]] = None,
    has_red_stamp: bool = False,
    cell_topk_map: Optional[Dict[Tuple[int, int], List[Tuple[str, float]]]] = None,
) -> Optional[Dict[str, Any]]:
    if form_no == 1:
        return parse_son1_cover_structured(
            grid,
            fallback_text=fallback_text,
            left_lines=left_lines,
            checkbox_hints=checkbox_hints,
        )
    if form_no == 2:
        return parse_son2_summary_structured(
            grid,
            fallback_text=fallback_text,
            cell_topk_map=cell_topk_map,
        )
    if form_no == 13:
        return parse_son13_expense_summary_structured(grid, fallback_text=fallback_text)
    if form_no == 17:
        rows17, _ = parse_son17_asset_summary(grid, fallback_text=fallback_text, asset_hints=asset_hints)
        return {"rows": rows17}
    if form_no == 20:
        rows20, _ = parse_son20_oath(grid, fallback_text=fallback_text)
        s20 = dict(rows20[0].get("_structured_son20") or {}) if rows20 else {}
        if has_red_stamp and s20:
            s20.setdefault("has_red_stamp", 1)
        return s20 or None
    return None


def extract_page_raw(
    doc_cache: PdfDocumentCache,
    ocr_engine: OcrEngineProtocol,
    file_id: int,
    file_path: str,
    page_no: int,
    dpi: int = 300,
    enable_column_constraints: bool = True,
    forms_mode: str = "all",
    subdivide_tall_bands: bool = False,
    force_form_no: Optional[int] = None,
    enable_table_centernet_fallback: bool = False,
) -> PageExtractionResult:
    """Execute Steps 1-3 on a single PDF page (1-indexed page_no)."""
    is_fundmesh_mode = (forms_mode or "all").strip().lower() == "fundmesh"

    # Step 1a: Check text layer via pdfplumber
    plumber_doc = doc_cache.get_plumber_doc(file_id, file_path)
    p_page = plumber_doc.pages[page_no - 1]
    page_text = p_page.extract_text() or ""

    if _looks_like_usable_text(page_text):
        form_no, _ = detect_form_number(page_no, None, page_text, ocr_engine=None)
        is_att = _is_non_form_attachment(page_text)
        if is_fundmesh_mode and (is_att or (form_no is not None and form_no not in FUNDMESH_FORM_NOS)):
            return PageExtractionResult(
                source_type="text",
                raw_rows=[],
                page_total=None,
                has_red_stamp=False,
                cell_count=0,
                detected_form_no=form_no,
                is_attachment=is_att,
                is_skipped=True,
            )

        tables = p_page.extract_tables() or []
        all_raw_rows: List[Dict[str, Any]] = []
        page_total: Optional[int] = None
        active_grid: List[List[Tuple[str, float]]] = []
        checkbox_hints: Optional[Dict[str, int]] = None

        grid_2d = _build_2d_text_grid_from_plumber_page(p_page)
        if grid_2d and (not tables or form_no in (1, 2, 13, 17, 20)):
            active_grid = grid_2d
            cell_count = sum(len(r) for r in grid_2d)
            rows, tbl_total = _route_grid_by_form(form_no, grid_2d, fallback_text=page_text)
            all_raw_rows.extend(rows)
            page_total = tbl_total
        elif tables:
            cell_count = sum(len(r) for tbl in tables for r in tbl)
            for tbl in tables:
                grid = [[((cell or ""), 1.0) for cell in r] for r in tbl]
                active_grid.extend(grid)
                rows, tbl_total = _route_grid_by_form(form_no, grid, fallback_text=page_text)
                all_raw_rows.extend(rows)
                if tbl_total is not None:
                    page_total = tbl_total
        else:
            lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
            cell_count = len(lines)
            active_grid = [[(ln, 1.0) for ln in re.split(r"\s{2,}", line)] for line in lines]
            rows, tbl_total = _route_grid_by_form(form_no, active_grid, fallback_text=page_text)
            all_raw_rows.extend(rows)
            page_total = tbl_total

        if form_no == 1 and ocr_engine is not None:
            try:
                pdfium_doc = doc_cache.get_pdfium_doc(file_id, file_path)
                page = pdfium_doc[page_no - 1]
                bitmap = page.render(scale=dpi / 72.0)
                img_bgr = np.ascontiguousarray(np.array(bitmap.to_pil().convert("RGB"))[:, :, ::-1])
                cells_grid = detect_table_cells(img_bgr)
                _ign_lines, checkbox_hints = _extract_cover_left_lines_and_checkbox_hints(
                    img_bgr, cells_grid, active_grid, ocr_engine
                )
            except Exception:
                checkbox_hints = None

        if form_no in (7, 8, 11, 12, 14, 15) and any(not r.get("page_category") for r in all_raw_rows):
            try:
                _top_txt = p_page.crop((0, 0, p_page.width, p_page.height * 0.28)).extract_text() or ""
                _pcat_t = classify_detail_page_category(form_no, _top_txt)
                if _pcat_t:
                    for _r_t in all_raw_rows:
                        if not _r_t.get("page_category"):
                            _r_t["page_category"] = _pcat_t
            except Exception:
                pass

        structured_data = _build_structured_data(
            form_no,
            active_grid,
            page_text,
            checkbox_hints=checkbox_hints,
            has_red_stamp=False,
        )

        return PageExtractionResult(
            source_type="text",
            raw_rows=all_raw_rows,
            page_total=page_total,
            has_red_stamp=False,
            cell_count=cell_count,
            detected_form_no=form_no,
            is_attachment=is_att,
            structured_data=structured_data,
        )

    # Step 1b: Scanned image page -> render at 300 DPI via cached pypdfium2
    pdfium_doc = doc_cache.get_pdfium_doc(file_id, file_path)
    page = pdfium_doc[page_no - 1]
    bitmap = page.render(scale=dpi / 72.0)
    pil_img = bitmap.to_pil().convert("RGB")
    img_bgr = np.ascontiguousarray(np.array(pil_img)[:, :, ::-1])

    # Detect form type (表紙 その1 / 総括表 その2 / 左上 そのX) before grid routing
    if force_form_no is not None:
        form_no = int(force_form_no)
    else:
        form_no, _ = detect_form_number(page_no, img_bgr, page_text="", ocr_engine=ocr_engine)
        if form_no is None:
            img_bgr, rot_form_no = _maybe_orient_90deg_page(page_no, img_bgr, ocr_engine)
            if rot_form_no is not None:
                form_no = rot_form_no
    if is_fundmesh_mode and form_no is not None and form_no not in FUNDMESH_FORM_NOS:
        return PageExtractionResult(
            source_type="ocr",
            raw_rows=[],
            page_total=None,
            has_red_stamp=False,
            cell_count=0,
            detected_form_no=form_no,
            is_attachment=False,
            is_skipped=True,
        )

    # Step 2: OpenCV table cell detection + small-angle deskew retry + red stamp check
    use_subdivide = subdivide_tall_bands or (form_no == 5)
    cells_grid = detect_table_cells(img_bgr, subdivide_tall_bands=use_subdivide)
    if len(cells_grid) < 3:
        rot_img, skew_deg = _deskew_small_angle(img_bgr)
        if abs(skew_deg) >= 0.20:
            rot_grid = detect_table_cells(rot_img, subdivide_tall_bands=use_subdivide)
            if len(rot_grid) >= 3:
                img_bgr = rot_img
                cells_grid = rot_grid
                if form_no is None:
                    form_no, _ = detect_form_number(page_no, img_bgr, page_text="", ocr_engine=ocr_engine)
                    if form_no == 5 and not use_subdivide:
                        use_subdivide = True
                        cells_grid = detect_table_cells(img_bgr, subdivide_tall_bands=True)
    if enable_table_centernet_fallback and not cells_grid:
        try:
            from .table_centernet_fallback import detect_table_cells_centernet

            cells_grid = detect_table_cells_centernet(img_bgr)
        except Exception as exc:
            print(f"[WARN] TableCenterNet fallback failed on page {page_no}: {exc}", file=sys.stderr, flush=True)
    has_red_stamp = False

    if cells_grid and len(cells_grid) <= 80 and max(len(r) for r in cells_grid) <= 25:
        cell_fn = getattr(ocr_engine, "recognize_cell", ocr_engine.recognize_region)
        recognized_grid: List[List[Tuple[str, float]]] = []
        cell_count = 0
        header_rows_limit = min(3, len(cells_grid))
        col_profiles: Dict[int, str] = {}
        wide_f5_amount_cols: Set[int] = set()
        cell_topk_map: Dict[Tuple[int, int], List[Tuple[str, float]]] = {}
        inferred_form: Optional[int] = form_no
        topk_fn = getattr(ocr_engine, "recognize_cell_topk", None)

        for r_idx, row_boxes in enumerate(cells_grid):
            # On 2-row-header form_05 sheets (row 0 = title, row 1 = column headers, row 2 = data row 1),
            # detect wide amount columns right after row 1 so data row 1 also gets digit-box compaction.
            if r_idx == 2 and (use_subdivide or form_no == 5) and len(recognized_grid) >= 2:
                for _ci, (_ctxt, _cconf) in enumerate(recognized_grid[1]):
                    _cn = re.sub(r"\s+", "", unicodedata.normalize("NFKC", _ctxt or ""))
                    if _ci < len(row_boxes) and (row_boxes[_ci][2] - row_boxes[_ci][0]) >= 400:
                        if any(k in _cn for k in ("金額", "金頼", "金領", "額")):
                            wide_f5_amount_cols.add(_ci)
            if r_idx == header_rows_limit:
                header_preview_tmp = " ".join(c[0] for r in recognized_grid[:header_rows_limit] for c in r)
                inferred_form = form_no or parse_sono_number_from_text(header_preview_tmp) or _match_form_by_title(header_preview_tmp)
                hdr_is_att = _is_non_form_attachment(header_preview_tmp)
                if is_fundmesh_mode and (
                    hdr_is_att or (inferred_form is not None and inferred_form not in FUNDMESH_FORM_NOS)
                ):
                    return PageExtractionResult(
                        source_type="ocr",
                        raw_rows=[],
                        page_total=None,
                        has_red_stamp=has_red_stamp,
                        cell_count=cell_count,
                        detected_form_no=inferred_form,
                        is_attachment=hdr_is_att,
                        is_skipped=True,
                    )
                if enable_column_constraints and form_no not in (1, 2, 13, 1016):
                    if inferred_form not in (1, 2, 13, 1016):
                        col_profiles = _infer_column_profiles(recognized_grid[:header_rows_limit])

            row_res: List[Tuple[str, float]] = []
            for c_idx, (x1, y1, x2, y2) in enumerate(row_boxes):
                cell_count += 1
                crop = img_bgr[y1:y2, x1:x2]
                stamped, _ = detect_red_stamp(crop)
                if stamped:
                    has_red_stamp = True
                prof = col_profiles.get(c_idx, "free") if (enable_column_constraints and r_idx >= header_rows_limit) else "free"
                txt = ""
                conf = 0.0
                is_wide_f5_amt = (
                    (use_subdivide or form_no == 5)
                    and crop.shape[1] >= 400
                    and (
                        (r_idx >= 2 and c_idx in wide_f5_amount_cols)
                        or (r_idx >= header_rows_limit and prof == "amount")
                    )
                )
                if is_wide_f5_amt:
                    comp_crop, nd_c = compact_wide_digit_cell(crop)
                    if nd_c >= 2 and comp_crop.shape[1] < crop.shape[1] * 0.75:
                        txt, conf = _call_cell_ocr(cell_fn, comp_crop, column_profile="single_digit")
                if not txt:
                    txt, conf = _call_cell_ocr(cell_fn, crop, column_profile=prof)
                # Priority 4: 2-pass decode with HSV red-stamp ink removal on stamped amount cells
                if stamped and (prof in ("amount", "single_digit") or is_wide_f5_amt):
                    cleaned_crop = remove_red_stamp_ink(crop)
                    if is_wide_f5_amt:
                        comp_clean, nd_clean = compact_wide_digit_cell(cleaned_crop)
                        if nd_clean >= 2 and comp_clean.shape[1] < cleaned_crop.shape[1] * 0.75:
                            txt2, conf2 = _call_cell_ocr(cell_fn, comp_clean, column_profile="single_digit")
                        else:
                            txt2, conf2 = _call_cell_ocr(cell_fn, cleaned_crop, column_profile=prof)
                    else:
                        txt2, conf2 = _call_cell_ocr(cell_fn, cleaned_crop, column_profile=prof)
                    has_digits_1 = bool(re.search(r"[0-9０-９]", txt or ""))
                    has_digits_2 = bool(re.search(r"[0-9０-９]", txt2 or ""))
                    if has_digits_2 and (not has_digits_1 or float(conf2) > float(conf) + 0.02):
                        txt, conf = txt2, conf2
                if "⟦STRIKE:" in (txt or ""):
                    has_red_stamp = True
                if (
                    topk_fn is not None
                    and (form_no == 2 or inferred_form == 2)
                    and re.search(r"[0-9０-９]", txt or "")
                    and float(conf) < 0.985
                ):
                    try:
                        _tk_cands = topk_fn(crop, column_profile="amount", top_k=3)
                        if _tk_cands:
                            cell_topk_map[(r_idx, c_idx)] = _tk_cands
                    except Exception:
                        pass
                row_res.append((txt, conf))
            recognized_grid.append(row_res)

        header_preview = " ".join(c[0] for r in recognized_grid[:3] for c in r)
        full_grid_preview = " ".join(c[0] for r in recognized_grid for c in r if c[0])
        if form_no is None:
            form_no = (
                parse_sono_number_from_text(header_preview)
                or _match_form_by_title(header_preview)
                or _match_form_by_title(full_grid_preview)
            )
        if form_no is None:
            _hp_comp = re.sub(r"\s+", "", unicodedata.normalize("NFKC", header_preview + " " + full_grid_preview))
            if (
                any(k in _hp_comp for k in ("本部又は支部から供与", "交付金に係", "交付金を供与した"))
                and "支出" not in _hp_comp[:120]
            ):
                form_no = 5
        is_att = _is_non_form_attachment(full_grid_preview or header_preview)
        if is_fundmesh_mode and (is_att or (form_no is not None and form_no not in FUNDMESH_FORM_NOS)):
            return PageExtractionResult(
                source_type="ocr",
                raw_rows=[],
                page_total=None,
                has_red_stamp=has_red_stamp,
                cell_count=cell_count,
                detected_form_no=form_no,
                is_attachment=is_att,
                is_skipped=True,
            )

        left_lines: Optional[List[str]] = None
        checkbox_hints: Optional[Dict[str, int]] = None
        asset_hints: Optional[Dict[str, int]] = None
        if form_no == 1:
            left_lines, checkbox_hints = _extract_cover_left_lines_and_checkbox_hints(
                img_bgr, cells_grid, recognized_grid, ocr_engine
            )
        elif form_no == 17:
            asset_hints = _inspect_son17_asset_hints(img_bgr, cells_grid, recognized_grid)
        raw_rows, page_total = _route_grid_by_form(
            form_no,
            recognized_grid,
            fallback_text=full_grid_preview or header_preview,
            left_lines=left_lines,
            checkbox_hints=checkbox_hints,
            asset_hints=asset_hints,
        )
        if form_no in (7, 8, 11, 12, 14, 15) and any(not r.get("page_category") for r in raw_rows):
            try:
                _ih, _iw = img_bgr.shape[:2]
                _hdr_txt, _ = ocr_engine.recognize_region(img_bgr[int(_ih * 0.04) : int(_ih * 0.25), int(_iw * 0.35) : _iw])
                _pcat_o = classify_detail_page_category(form_no, _hdr_txt)
                if _pcat_o:
                    for _r_o in raw_rows:
                        if not _r_o.get("page_category"):
                            _r_o["page_category"] = _pcat_o
            except Exception:
                pass
        structured_data = _build_structured_data(
            form_no,
            recognized_grid,
            full_grid_preview or header_preview,
            left_lines=left_lines,
            checkbox_hints=checkbox_hints,
            asset_hints=asset_hints,
            has_red_stamp=has_red_stamp,
            cell_topk_map=cell_topk_map or None,
        )
        return PageExtractionResult(
            source_type="ocr",
            raw_rows=raw_rows,
            page_total=page_total,
            has_red_stamp=has_red_stamp,
            cell_count=cell_count,
            detected_form_no=form_no,
            is_attachment=is_att,
            structured_data=structured_data,
        )

    # Fallback when no table borders exist: full-page stamp check + region OCR
    page_stamped, _ = detect_red_stamp(img_bgr, ratio_threshold=0.0005, min_red_pixels=120)
    full_txt, full_conf = ocr_engine.recognize_region(img_bgr)
    if form_no is None:
        form_no, _ = detect_form_number(page_no, None, full_txt, ocr_engine=None)
    is_att = _is_non_form_attachment(full_txt)
    if is_fundmesh_mode and (is_att or (form_no is not None and form_no not in FUNDMESH_FORM_NOS)):
        return PageExtractionResult(
            source_type="ocr",
            raw_rows=[],
            page_total=None,
            has_red_stamp=page_stamped,
            cell_count=0,
            detected_form_no=form_no,
            is_attachment=is_att,
            is_skipped=True,
        )
    lines = [ln.strip() for ln in full_txt.splitlines() if ln.strip()]
    grid = [[(ln, full_conf) for ln in re.split(r"\s{2,}", line)] for line in lines]
    raw_rows, page_total = _route_grid_by_form(form_no, grid, fallback_text=full_txt)
    if form_no in (7, 8, 11, 12, 14, 15) and any(not r.get("page_category") for r in raw_rows):
        _pcat_f = classify_detail_page_category(form_no, full_txt)
        if _pcat_f:
            for _r_f in raw_rows:
                if not _r_f.get("page_category"):
                    _r_f["page_category"] = _pcat_f
    structured_data = _build_structured_data(form_no, grid, full_txt, has_red_stamp=page_stamped)
    return PageExtractionResult(
        source_type="ocr",
        raw_rows=raw_rows,
        page_total=page_total,
        has_red_stamp=page_stamped,
        cell_count=len(lines),
        detected_form_no=form_no,
        is_attachment=is_att,
        structured_data=structured_data,
    )


def extract_structured_form_page(
    file_path: str,
    page_no: int,
    form_no: int,
    ocr_engine: Optional[OcrEngineProtocol] = None,
    dpi: int = 300,
    trim_cell_border: bool = False,
) -> Dict[str, Any]:
    """Re-parse a single page into a structured dictionary/list for Base DB fixed forms (1, 2, 13, 17, 20)."""
    from .forms import (
        parse_son1_cover_structured,
        parse_son2_summary_structured,
        parse_son13_expense_summary_structured,
        parse_son17_asset_summary,
        parse_son20_oath,
    )

    page_text = ""
    tables: List[List[List[Optional[str]]]] = []
    with pdfplumber.open(file_path) as pdoc:
        if 1 <= page_no <= len(pdoc.pages):
            p_page = pdoc.pages[page_no - 1]
            page_text = p_page.extract_text() or ""
            tables = p_page.extract_tables() or []

    has_text = _looks_like_usable_text(page_text)
    recognized_grid: List[List[Tuple[str, float]]] = []
    left_lines: Optional[List[str]] = None
    checkbox_hints: Optional[Dict[str, int]] = None
    asset_hints: Optional[Dict[str, int]] = None

    if has_text:
        with pdfplumber.open(file_path) as pdoc:
            if 1 <= page_no <= len(pdoc.pages):
                grid_2d = _build_2d_text_grid_from_plumber_page(pdoc.pages[page_no - 1])
                if grid_2d and (not tables or form_no in (1, 2, 13, 17, 20)):
                    recognized_grid = grid_2d
    if has_text and not recognized_grid and tables:
        for tbl in tables:
            recognized_grid.extend([[((c or ""), 1.0) for c in r] for r in tbl])
    elif has_text and not recognized_grid:
        lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
        recognized_grid = [[(ln, 1.0) for ln in re.split(r"\s{2,}", line)] for line in lines]

    # Render image only when PDF lacks usable text OR to inspect vector checkboxes / 有無 boxes
    if not has_text or form_no in (1, 17):
        pdoc_img = pdfium.PdfDocument(file_path)
        try:
            if 1 <= page_no <= len(pdoc_img):
                bitmap = pdoc_img[page_no - 1].render(scale=dpi / 72.0)
                pil_img = bitmap.to_pil().convert("RGB")
                img_bgr = np.ascontiguousarray(np.array(pil_img)[:, :, ::-1])
                cells_grid = detect_table_cells(img_bgr)
                ocr_img_grid: List[List[Tuple[str, float]]] = []
                if cells_grid and ocr_engine is not None:
                    cell_fn = getattr(ocr_engine, "recognize_cell", ocr_engine.recognize_region)
                    ocr_img_grid = []
                    use_summary_profiles = form_no in (2, 13)
                    header_rows_limit = min(3, len(cells_grid))
                    col_profiles: Dict[int, str] = {}
                    narrow_thresh = max(72, int(img_bgr.shape[1] * 0.042))
                    mid_hdr_keys = ("区分", "項目", "金額", "収入項目別", "支出項目別")

                    for r_idx, rboxes in enumerate(cells_grid):
                        if use_summary_profiles and r_idx == header_rows_limit:
                            col_profiles = _infer_summary_column_profiles(
                                ocr_img_grid[:header_rows_limit], cells_grid, img_bgr.shape[1]
                            )
                        row_cells: List[Tuple[str, float]] = []
                        is_mid_hdr = False
                        col0_norm = ""
                        for c_idx, (x1, y1, x2, y2) in enumerate(rboxes):
                            crop = img_bgr[y1:y2, x1:x2]
                            if trim_cell_border:
                                if not _has_interior_dark_ink(crop):
                                    row_cells.append(("", 1.0))
                                    continue
                                ch, cw = crop.shape[:2]
                                if ch > 14 and cw > 14:
                                    crop = crop[3 : ch - 3, 3 : cw - 3]
                            prof = "free"
                            if use_summary_profiles and r_idx >= header_rows_limit and c_idx >= 1 and not is_mid_hdr:
                                prof = col_profiles.get(c_idx, "free")
                                if prof == "amount" and ("党費" in col0_norm or "会費" in col0_norm):
                                    prof = "free"
                                elif prof == "single_digit" and (x2 - x1) > narrow_thresh:
                                    prof = "amount"
                            txt_c, conf_c = _call_cell_ocr(cell_fn, crop, prof)
                            if use_summary_profiles and r_idx >= header_rows_limit and c_idx == 0:
                                col0_norm = re.sub(r"\s+", "", normalize_text(txt_c) or "")
                                if any(k in col0_norm for k in mid_hdr_keys):
                                    is_mid_hdr = True
                            row_cells.append((txt_c, conf_c))
                        ocr_img_grid.append(row_cells)
                if not has_text and ocr_img_grid:
                    recognized_grid = ocr_img_grid

                if form_no == 1 and ocr_engine is not None:
                    grid_for_hints = ocr_img_grid or recognized_grid
                    if not has_text:
                        left_lines, checkbox_hints = _extract_cover_left_lines_and_checkbox_hints(
                            img_bgr, cells_grid, grid_for_hints, ocr_engine
                        )
                    else:
                        # Text-layer PDF: preserve crisp embedded left text; only extract checkbox fill states
                        _ignored_lines, checkbox_hints = _extract_cover_left_lines_and_checkbox_hints(
                            img_bgr, cells_grid, grid_for_hints, ocr_engine
                        )
                elif form_no == 17 and cells_grid:
                    asset_hints = _inspect_son17_asset_hints(img_bgr, cells_grid, ocr_img_grid or recognized_grid)
                if not has_text and ocr_engine is not None and (not cells_grid or form_no == 20):
                    full_txt, full_conf = ocr_engine.recognize_region(img_bgr)
                    page_text = full_txt
                    if not cells_grid:
                        recognized_grid = [[(ln.strip(), full_conf)] for ln in full_txt.splitlines() if ln.strip()]
        finally:
            try:
                pdoc_img.close()
            except Exception:
                pass

    if form_no == 1:
        return {
            "form_no": 1,
            "data": parse_son1_cover_structured(
                recognized_grid,
                fallback_text=page_text,
                left_lines=left_lines,
                checkbox_hints=checkbox_hints,
            ),
        }
    if form_no == 2:
        return {"form_no": 2, "data": parse_son2_summary_structured(recognized_grid, fallback_text=page_text)}
    if form_no == 13:
        return {"form_no": 13, "data": parse_son13_expense_summary_structured(recognized_grid, fallback_text=page_text)}
    if form_no == 17:
        rows17, _ = parse_son17_asset_summary(recognized_grid, fallback_text=page_text, asset_hints=asset_hints)
        return {"form_no": 17, "data": rows17}
    if form_no == 20:
        rows20, _ = parse_son20_oath(recognized_grid, fallback_text=page_text)
        return {"form_no": 20, "data": rows20[0].get("_structured_son20", {}) if rows20 else {}}
    return {"form_no": form_no, "data": None}


def render_page_bgr(file_path: str, page_no: int, dpi: int = 300) -> Optional[np.ndarray]:
    """Render a 1-indexed PDF page to BGR ndarray at the requested DPI."""
    doc = pdfium.PdfDocument(file_path)
    try:
        if page_no < 1 or page_no > len(doc):
            return None
        bmp = doc[page_no - 1].render(scale=dpi / 72.0)
        pil_img = bmp.to_pil().convert("RGB")
        return np.ascontiguousarray(np.array(pil_img)[:, :, ::-1])
    finally:
        try:
            doc.close()
        except Exception:
            pass


def build_deim_row_grid(
    img_bgr: np.ndarray,
    ocr_engine: Any,
    y_tol: int = 18,
) -> Tuple[List[List[Tuple[str, float]]], str]:
    """Pass B: Run DEIM page line detection and cluster crops into horizontal row cells."""
    dets = ocr_engine.detect_page_lines(img_bgr)
    if not dets:
        return [], ""

    enriched: List[Tuple[float, int, int, int, int, float, float]] = []
    for d in dets:
        x1, y1, x2, y2 = [int(v) for v in d["box"]]
        cy = (y1 + y2) / 2.0
        enriched.append((cy, x1, y1, x2, y2, float(d.get("pred_char_count", 30.0)), float(d.get("confidence", 0.9))))
    enriched.sort(key=lambda item: (item[0], item[1]))

    rows_clusters: List[List[Tuple[float, int, int, int, int, float, float]]] = []
    row_cys: List[float] = []
    for item in enriched:
        cy = item[0]
        if rows_clusters and abs(cy - row_cys[-1]) <= y_tol:
            cl = rows_clusters[-1]
            cl.append(item)
            row_cys[-1] = sum(x[0] for x in cl) / len(cl)
        else:
            rows_clusters.append([item])
            row_cys.append(cy)

    grid: List[List[Tuple[str, float]]] = []
    lines: List[str] = []
    for cl in rows_clusters:
        cl_sorted = sorted(cl, key=lambda x: x[1])
        row_cells: List[Tuple[str, float]] = []
        row_txts: List[str] = []
        for _cy, x1, y1, x2, y2, pcc, dconf in cl_sorted:
            crop = img_bgr[y1:y2, x1:x2]
            txt, conf = ocr_engine.recognize_crop(crop, pred_char_cnt=pcc, det_conf=dconf)
            if txt and txt.strip():
                row_cells.append((txt.strip(), float(conf)))
                row_txts.append(txt.strip())
        if row_cells:
            grid.append(row_cells)
            lines.append(" | ".join(row_txts))
    return grid, "\n".join(lines)
