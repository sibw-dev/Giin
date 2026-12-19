# -*- coding: utf-8 -*-
"""High-precision page-1 checkbox re-OCR for 国会議員関係政治団体の区分 (law_clause).

Locates the right-hand 国会議員関係政治団体の区分 outer rectangle on page 1, scans
only its left edge strip for square checkboxes (handles both crisp scans and light grey
scans via adaptive/Otsu thresholding), splits each checkbox's adjacent label into exact
1-line strips via horizontal ink projection for clean NdlOcrEngine recognition, and
measures interior pixel fill ratio (checked >= 0.13 for ☑/✓/レ/✔/■; unchecked <= 0.08).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from pipeline.extractor import NdlOcrEngine  # noqa: E402
from pipeline.paths import get_default_base_db  # noqa: E402

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


CLAUSE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("is_diet_clause_1", re.compile(r"(?:第\s*[1一]\s*号|1号に係|第1号に)")),
    ("is_diet_clause_2", re.compile(r"(?:第\s*[2二]\s*号|2号に係|第2号に)")),
    ("is_diet_clause_3", re.compile(r"(?:第\s*[3三]\s*号|3号に係|第3号に)")),
    ("is_diet_deemed", re.compile(r"(?:みなされ|みなし|19条の16の3|19条の7第2項)")),
)

_CHECKED_CHAR_RE = re.compile(r"[☑■✔✓√]")


def _binarize_adaptive(gray: np.ndarray) -> np.ndarray:
    """Binarize preserving thin light-grey scan borders (like Kyoto PDFs)."""
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    # On light-grey forms, Otsu can sit around ~220-235; clamp threshold floor to 200.
    thr = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[0]
    if thr < 200:
        _, bin_inv = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
        return bin_inv
    return otsu


def _find_clause_outer_rect(gray: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    """Find the outer rectangle of 国会議員関係政治団体の区分 in the right-hand region."""
    h, w = gray.shape[:2]
    rx1, ry1, rx2, ry2 = int(w * 0.62), int(h * 0.28), int(w * 0.97), int(h * 0.86)
    roi = gray[ry1:ry2, rx1:rx2]
    bin_inv = _binarize_adaptive(roi)
    cnts, _ = cv2.findContours(bin_inv, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    # Expected width ~18-32% of page width, height ~18-52% of page height
    cands: List[Tuple[int, int, int, int]] = []
    for c in cnts:
        x, y, bw, bh = cv2.boundingRect(c)
        if 0.16 * w <= bw <= 0.34 * w and 0.18 * h <= bh <= 0.55 * h:
            cands.append((rx1 + x, ry1 + y, bw, bh))
    if not cands:
        return None
    # Prefer the largest rectangle inside the expected right-side band
    cands.sort(key=lambda r: (r[2] * r[3], -r[0]), reverse=True)
    return cands[0]


def _find_left_strip_checkboxes(
    box_gray: np.ndarray,
    page_h: int,
) -> List[Tuple[int, int, int, int, float]]:
    """Find square checkboxes along the left strip of the outer clause rectangle."""
    rbh, rbw = box_gray.shape[:2]
    min_sq = max(13, int(page_h * 0.011))
    max_sq = max(36, int(page_h * 0.032))
    y_off = int(rbh * 0.05)
    strip_w = min(rbw, max(65, int(rbw * 0.20)))
    l_gray = box_gray[y_off : rbh - 4, 2:strip_w]
    if l_gray.size == 0:
        return []
    l_bin = _binarize_adaptive(l_gray)
    # Also compute a darker ink map for interior check detection (suppresses faint scan speckles)
    _, ink_bin = cv2.threshold(l_gray, 195, 255, cv2.THRESH_BINARY_INV)
    cnts, _ = cv2.findContours(l_bin, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    raw_cands: List[Tuple[int, int, int, int, float, float]] = []
    for c in cnts:
        x, y, bw, bh = cv2.boundingRect(c)
        if not (min_sq <= bw <= max_sq and min_sq <= bh <= max_sq):
            continue
        asp = bw / float(max(1, bh))
        if not (0.72 <= asp <= 1.38):
            continue
        t_s = l_bin[y : y + 3, x : x + bw]
        b_s = l_bin[y + bh - 3 : y + bh, x : x + bw]
        l_s = l_bin[y : y + bh, x : x + 3]
        r_s = l_bin[y : y + bh, x + bw - 3 : x + bw]
        ed = [float(np.count_nonzero(s)) / float(max(1, s.size)) for s in (t_s, b_s, l_s, r_s)]
        if sum(1 for d in ed if d >= 0.45) < 3 or (sum(ed) / 4.0) < 0.50:
            continue
        px = max(3, bw // 5)
        py = max(3, bh // 5)
        inner = ink_bin[y + py : y + bh - py, x + px : x + bw - px]
        if inner.size == 0:
            continue
        fill = float(np.count_nonzero(inner)) / float(inner.size)
        raw_cands.append((2 + x, y_off + y, bw, bh, fill, sum(ed) / 4.0))

    raw_cands.sort(key=lambda t: (-(t[2] * t[3]), -t[5]))
    kept: List[Tuple[int, int, int, int, float]] = []
    for x, y, bw, bh, fill, _ in raw_cands:
        cx, cy = x + bw * 0.5, y + bh * 0.5
        if any(abs(cx - (kx + kw * 0.5)) <= 10 and abs(cy - (ky + kh * 0.5)) <= 10 for kx, ky, kw, kh, _ in kept):
            continue
        kept.append((x, y, bw, bh, fill))
    kept.sort(key=lambda t: (t[1], t[0]))

    # Keep only the dominant vertical x-column of checkboxes (ignore stray kanji blobs)
    if len(kept) >= 2:
        col_buckets: List[List[Tuple[int, int, int, int, float]]] = []
        for item in kept:
            placed = False
            for cb in col_buckets:
                if abs(item[0] - cb[0][0]) <= 12:
                    cb.append(item)
                    placed = True
                    break
            if not placed:
                col_buckets.append([item])
        # Prefer the leftmost bucket with >= 2 boxes (or most boxes)
        multi = [cb for cb in col_buckets if len(cb) >= 2]
        if multi:
            multi.sort(key=lambda cb: (cb[0][0], -len(cb)))
            kept = sorted(multi[0], key=lambda t: t[1])
    return kept


def _ocr_label_lines(
    box_img: np.ndarray,
    sq: Tuple[int, int, int, int, float],
    engine: NdlOcrEngine,
) -> Tuple[List[str], float]:
    """Split the 1-2 line label to the right of a checkbox into individual 1-line strips and OCR them."""
    bx, by, bbw, bbh, _ = sq
    rbh, rbw = box_img.shape[:2]
    lx1 = min(rbw - 1, bx + bbw + 6)
    y1 = max(0, by - int(bbh * 0.35))
    y2 = min(rbh, by + int(bbh * 2.45))
    strip = box_img[y1:y2, lx1 : max(lx1 + 1, rbw - 4)]
    if strip.shape[0] < 10 or strip.shape[1] < 40:
        return [], 0.0

    lg = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    lb = _binarize_adaptive(lg)
    proj = np.count_nonzero(lb, axis=1)
    min_ink = max(6, int(strip.shape[1] * 0.02))
    lines_y: List[Tuple[int, int]] = []
    in_ln = False
    st = 0
    for yy, v in enumerate(proj):
        if v >= min_ink and not in_ln:
            in_ln = True
            st = yy
        elif v < min_ink and in_ln:
            in_ln = False
            if yy - st >= 8:
                lines_y.append((max(0, st - 2), min(strip.shape[0], yy + 2)))
    if in_ln and strip.shape[0] - st >= 8:
        lines_y.append((max(0, st - 2), strip.shape[0]))

    txts: List[str] = []
    confs: List[float] = []
    for ly0, ly1 in lines_y[:3]:
        t, cf = engine.recognize_crop(strip[ly0:ly1, :], pred_char_cnt=20.0)
        nt = unicodedata.normalize("NFKC", t or "").strip()
        if nt:
            txts.append(nt)
            confs.append(cf)
    return txts, (sum(confs) / len(confs) if confs else 0.0)


def detect_cover_diet_clauses(
    pdf_path: str,
    engine: NdlOcrEngine,
    dpi: int = 180,
    fill_checked_thr: float = 0.13,
    fill_unchecked_thr: float = 0.08,
) -> Dict[str, Any]:
    """Inspect page 1 of pdf_path and return detected diet-clause flags and diagnostics."""
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        if len(pdf) == 0:
            return {"flags": {}, "boxes": 0, "details": []}
        scale = dpi / 72.0
        pil = pdf[0].render(scale=scale).to_pil().convert("RGB")
    finally:
        pdf.close()

    img_bgr = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    h, _w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)

    outer = _find_clause_outer_rect(gray)
    if outer is None:
        return {"flags": {}, "boxes": 0, "details": []}

    ax1, ay1, rbw, rbh = outer
    box_img = img_bgr[ay1 : ay1 + rbh, ax1 : ax1 + rbw]
    box_gray = gray[ay1 : ay1 + rbh, ax1 : ax1 + rbw]
    squares = _find_left_strip_checkboxes(box_gray, h)

    flags: Dict[str, Optional[int]] = {
        "is_diet_clause_1": None,
        "is_diet_clause_2": None,
        "is_diet_clause_3": None,
        "is_diet_deemed": None,
    }
    details: List[Dict[str, Any]] = []

    for sq in squares:
        bx, by, bbw, bbh, fill_ratio = sq
        txts, conf = _ocr_label_lines(box_img, sq, engine)
        joined_comp = re.sub(r"[\s\u3000]+", "", "".join(txts))
        if not joined_comp:
            continue
        # Reject stray kanji inside the checkbox area (real checkbox fill is <= 0.45 for checkmarks or >= 0.85 for solid ■)
        if 0.48 <= fill_ratio < 0.85:
            continue

        matched_key: Optional[str] = None
        for key, pat in CLAUSE_PATTERNS:
            if pat.search(joined_comp):
                matched_key = key
                break
        if not matched_key:
            continue

        if fill_ratio >= fill_checked_thr or _CHECKED_CHAR_RE.search("".join(txts)[:2]):
            state = 1
        elif fill_ratio <= fill_unchecked_thr:
            state = 0
        else:
            sub_g = box_gray[by : by + bbh, bx : bx + bbw]
            _, dark = cv2.threshold(sub_g, 160, 255, cv2.THRESH_BINARY_INV)
            px = max(3, bbw // 4)
            py = max(3, bbh // 4)
            inner = dark[py : bbh - py, px : bbw - px]
            dark_ratio = float(np.count_nonzero(inner)) / float(max(1, inner.size))
            state = 1 if dark_ratio >= 0.12 else 0

        if flags[matched_key] is None or state == 1:
            flags[matched_key] = state
        details.append(
            {
                "key": matched_key,
                "state": state,
                "fill": round(fill_ratio, 3),
                "box": [ax1 + bx, ay1 + by, bbw, bbh],
                "lines": txts[:2],
                "conf": round(conf, 3),
            }
        )

    return {"flags": flags, "boxes": len(squares), "details": details}


def find_target_reports(
    conn: sqlite3.Connection,
    uids_filter: Optional[Sequence[int]] = None,
) -> List[Dict[str, Any]]:
    if uids_filter:
        ph = ",".join("?" * len(uids_filter))
        rows = conn.execute(
            f"""
            SELECT r.report_uid, o.org_name, r.local_pdf_path,
                   f1.id AS f1_id, f1.is_diet_clause_1, f1.is_diet_clause_2, f1.is_diet_clause_3, f1.is_diet_deemed
              FROM core_reports r
              JOIN core_organizations o ON o.entity_id = r.org_entity_id
              LEFT JOIN form_01_cover f1 ON f1.report_uid = r.report_uid
             WHERE r.report_uid IN ({ph})
             ORDER BY r.report_uid ASC
            """,
            [int(u) for u in uids_filter],
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT r.report_uid, o.org_name, r.local_pdf_path,
                   f1.id AS f1_id, f1.is_diet_clause_1, f1.is_diet_clause_2, f1.is_diet_clause_3, f1.is_diet_deemed
              FROM core_reports r
              JOIN core_organizations o ON o.entity_id = r.org_entity_id
              LEFT JOIN form_01_cover f1 ON f1.report_uid = r.report_uid
             WHERE COALESCE(o.is_diet_member_related_org, 0) = 1
               AND (o.law_clause IS NULL OR TRIM(o.law_clause) = '')
             ORDER BY r.report_uid ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def _format_clause_tuple(flags: Dict[str, Optional[int]]) -> str:
    parts: List[str] = []
    if flags.get("is_diet_clause_1") == 1:
        parts.append("1号")
    if flags.get("is_diet_clause_2") == 1:
        parts.append("2号")
    if flags.get("is_diet_clause_3") == 1:
        parts.append("3号")
    if flags.get("is_diet_deemed") == 1:
        parts.append("みなし1号")
    return "・".join(parts) if parts else "(未チェック)"


def run(args: argparse.Namespace) -> int:
    t0 = time.time()
    conn = sqlite3.connect(args.base_db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")

    uids_filter = [int(x.strip()) for x in args.uids.split(",") if x.strip()] if args.uids else None
    targets = find_target_reports(conn, uids_filter=uids_filter)
    print(f"[INIT] Targets={len(targets)} device={args.device} dpi={args.dpi} dry_run={args.dry_run}", flush=True)

    engine = NdlOcrEngine(device=args.device)
    clause_dist: Counter[str] = Counter()
    stats: Dict[str, Any] = {
        "targets_total": len(targets),
        "processed": 0,
        "detected_any_clause": 0,
        "all_unchecked_on_cover": 0,
        "no_clause_box_found": 0,
        "missing_pdf": 0,
        "f1_updated": 0,
        "errors": 0,
    }
    pending = 0
    verbose = bool(uids_filter and len(uids_filter) <= 20)

    try:
        for idx, tgt in enumerate(targets, 1):
            uid = int(tgt["report_uid"])
            fp = str(tgt["local_pdf_path"] or "")
            if not fp or not os.path.exists(fp):
                stats["missing_pdf"] += 1
                continue

            try:
                res = detect_cover_diet_clauses(fp, engine, dpi=args.dpi)
                stats["processed"] += 1
                fl = res["flags"]
                found_any_box = any(v is not None for v in fl.values())
                found_any_1 = any(v == 1 for v in fl.values())

                if not found_any_box:
                    stats["no_clause_box_found"] += 1
                    clause_label = "(枠未検出)"
                elif found_any_1:
                    stats["detected_any_clause"] += 1
                    clause_label = _format_clause_tuple(fl)
                else:
                    stats["all_unchecked_on_cover"] += 1
                    clause_label = "(未チェック)"
                clause_dist[clause_label] += 1

                if verbose:
                    tup = tuple(fl[k] for k in ("is_diet_clause_1", "is_diet_clause_2", "is_diet_clause_3", "is_diet_deemed"))
                    print(f"  uid={uid} ({tgt['org_name']}): flags={tup} label={clause_label} boxes={res['boxes']} details={res['details']}", flush=True)

                if not args.dry_run and tgt["f1_id"] is not None and found_any_box:
                    updates: Dict[str, int] = {}
                    for k in ("is_diet_clause_1", "is_diet_clause_2", "is_diet_clause_3", "is_diet_deemed"):
                        old_v = tgt[k]
                        new_v = fl[k]
                        if new_v is None:
                            continue
                        if old_v == 1 and new_v != 1:
                            continue
                        if old_v != new_v:
                            updates[k] = int(new_v)
                    if updates:
                        set_sql = ", ".join(f"{k} = ?" for k in updates)
                        conn.execute(
                            f"UPDATE form_01_cover SET {set_sql} WHERE id = ?",
                            list(updates.values()) + [int(tgt["f1_id"])],
                        )
                        stats["f1_updated"] += 1
                        pending += 1
                        if pending >= 50:
                            conn.commit()
                            pending = 0
            except Exception as exc:
                stats["errors"] += 1
                print(f"[ERR] uid={uid}: {exc}", flush=True)

            if idx % 100 == 0 or idx == len(targets):
                print(
                    f"[CLAUSE_REOCR] {idx}/{len(targets)} ({100.0 * idx / len(targets):.1f}%) "
                    f"detected={stats['detected_any_clause']} unchecked={stats['all_unchecked_on_cover']} "
                    f"no_box={stats['no_clause_box_found']} updated={stats['f1_updated']} "
                    f"elapsed={time.time() - t0:.1f}s",
                    flush=True,
                )

        if not args.dry_run and pending > 0:
            conn.commit()
    finally:
        conn.close()

    stats["clause_distribution"] = dict(clause_dist.most_common())
    stats["elapsed_sec"] = round(time.time() - t0, 1)
    print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="High-precision page-1 diet clause checkbox re-OCR.")
    parser.add_argument("--base-db", default=str(get_default_base_db()))
    parser.add_argument("--device", default="npu")
    parser.add_argument("--dpi", type=int, default=180)
    parser.add_argument("--uids", default="")
    parser.add_argument("--dry-run", action="store_true")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
