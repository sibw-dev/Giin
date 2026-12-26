# -*- coding: utf-8 -*-
"""Lazy TableCenterNet-S fallback wrapper bundled in `ndlocr-lite 2.0.0` (Priority 6 / Drop 180).

Never loads ONNX weights or downloads models at import time; invoked strictly when
`enable_table_centernet_fallback=True` and OpenCV `detect_table_cells()` yields no grid.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


def _extract_cell_bbox(
    cell: Dict[str, Any],
    img_w: int,
    img_h: int,
) -> Optional[Tuple[int, int, int, int]]:
    bbox = cell.get("bbox")
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        x1, y1, x2, y2 = [int(round(float(v))) for v in bbox]
    else:
        poly = cell.get("polygon") or cell.get("points")
        if not poly:
            return None
        xs = [float(pt[0]) for pt in poly]
        ys = [float(pt[1]) for pt in poly]
        x1, y1, x2, y2 = int(round(min(xs))), int(round(min(ys))), int(round(max(xs))), int(round(max(ys)))

    x1 = max(0, min(img_w - 1, x1))
    y1 = max(0, min(img_h - 1, y1))
    x2 = max(0, min(img_w, x2))
    y2 = max(0, min(img_h, y2))
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    return (x1, y1, x2, y2)


def cells_to_grid_boxes(
    cells: Sequence[Dict[str, Any]],
    img_shape: Tuple[int, ...],
) -> List[List[Tuple[int, int, int, int]]]:
    """Convert `tablecenternet` cell dicts into row-major `cells_grid` boxes."""
    if not cells or len(img_shape) < 2:
        return []
    img_h, img_w = int(img_shape[0]), int(img_shape[1])
    rows_map: Dict[int, List[Tuple[int, Tuple[int, int, int, int]]]] = {}
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        box = _extract_cell_bbox(cell, img_w, img_h)
        if box is None:
            continue
        r_idx = int(cell.get("row_start", cell.get("row", 0)))
        c_idx = int(cell.get("col_start", cell.get("col", 0)))
        rows_map.setdefault(r_idx, []).append((c_idx, box))

    if not rows_map:
        return []
    grid: List[List[Tuple[int, int, int, int]]] = []
    for r_idx in sorted(rows_map.keys()):
        row_items = sorted(rows_map[r_idx], key=lambda item: (item[0], item[1][0]))
        grid.append([box for _, box in row_items])
    return grid


class TableCenterNetFallback:
    """Lazy wrapper around `ndlocr-lite` bundled `tablecenternet.TableCenterNetRecognizer`."""

    def __init__(self, *, device: str = "cpu", decoder: str = "official") -> None:
        self.device = device
        self.decoder = decoder
        self._recognizer: Any = None

    def _ensure_loaded(self) -> Any:
        if self._recognizer is not None:
            return self._recognizer
        import model_download
        import ocr as ndl_ocr
        import tablecenternet

        bundled_dir = Path(ndl_ocr.__file__).resolve().parent / "model"
        filename, expected_hash = model_download.TABLE_MODEL
        weights_path = model_download.get_model_path(filename, expected_hash, bundled_dir)
        self._recognizer = tablecenternet.TableCenterNetRecognizer(
            model_path=weights_path,
            device=self.device,
            decoder=self.decoder,
        )
        return self._recognizer

    def detect_grid(self, img_bgr: np.ndarray) -> List[List[Tuple[int, int, int, int]]]:
        """Run TableCenterNet on the full page image and return row-major cell boxes."""
        if img_bgr is None or img_bgr.size == 0:
            return []
        import tablecenternet

        rec = self._ensure_loaded()
        img_rgb = np.ascontiguousarray(img_bgr[:, :, ::-1])
        h, w = img_rgb.shape[:2]
        page_result = {"blocks": [{"type": tablecenternet.TABLE_BLOCK_TYPE, "bbox": [0, 0, w, h]}]}
        _updated, tables = tablecenternet.infer_tables_from_page(img_rgb, page_result, rec)
        if not tables:
            return []
        # Pick the largest detected table by cell count.
        best = max(tables, key=lambda t: len(t.get("cells") or []))
        return cells_to_grid_boxes(best.get("cells") or [], img_bgr.shape)


_DEFAULT_FALLBACK: Optional[TableCenterNetFallback] = None


def detect_table_cells_centernet(
    img_bgr: np.ndarray,
    recognizer: Optional[Any] = None,
) -> List[List[Tuple[int, int, int, int]]]:
    """Convenience helper matching `detect_table_cells(img_bgr)` return shape."""
    global _DEFAULT_FALLBACK
    if recognizer is not None:
        return recognizer.detect_grid(img_bgr)
    if _DEFAULT_FALLBACK is None:
        _DEFAULT_FALLBACK = TableCenterNetFallback()
    return _DEFAULT_FALLBACK.detect_grid(img_bgr)
