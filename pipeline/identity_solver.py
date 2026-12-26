# -*- coding: utf-8 -*-
"""Uniqueness-guarded 6-identity solver over OCR top-K candidates (Priority 2 / Drop 180).

Strictly refuses to auto-resolve when 2 or more candidate combinations satisfy all 6
accounting identities at the minimum edit distance (`status="ambiguous"`), protecting
genuine source-document errors from silent overwriting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import re
from typing import Dict, List, Optional, Sequence, Tuple
import unicodedata

from scripts.sync_muse_sheet_overrides import validate_accounting_identities

_NEGATIVE_MARK_RE = re.compile(r"[△▲\-−]")
_STRIP_NON_DIGITS_RE = re.compile(r"[,\s円¥￥]")


@dataclass
class SolverResult:
    """Result of uniqueness-guarded identity solving."""

    status: str  # "already_valid" | "unique_solved" | "ambiguous" | "unsolved"
    resolved_values: Optional[Dict[str, int]] = None
    edits: List[Dict[str, object]] = field(default_factory=list)
    solution_count: int = 0
    min_edit_distance: int = 0
    score: float = 0.0


def parse_candidate_int(raw_text: str) -> Optional[int]:
    """Parse a non-negative integer from an OCR candidate string, or None if invalid."""
    if raw_text is None:
        return None
    s = unicodedata.normalize("NFKC", str(raw_text)).strip()
    if not s or _NEGATIVE_MARK_RE.search(s):
        return None
    cleaned = _STRIP_NON_DIGITS_RE.sub("", s)
    if not cleaned or not cleaned.isdigit():
        return None
    return int(cleaned)


def solve_summary_identities_from_candidates(
    base_values: Dict[str, int],
    field_candidates: Dict[str, Sequence[Tuple[int, float]]],
    *,
    max_fields_changed: int = 2,
    min_candidate_prob: float = 0.08,
) -> SolverResult:
    """Find the minimum-edit candidate assignment that satisfies all 6 identities.

    Returns:
    - `already_valid`: `base_values` already passes all 6 identities.
    - `unique_solved`: strictly 1 valid assignment exists at the smallest edit distance `d`.
    - `ambiguous`: 2+ valid assignments exist at the smallest `d` (`resolved_values=None`).
    - `unsolved`: no valid assignment exists within `max_fields_changed`.
    """
    base = {k: int(v) for k, v in base_values.items()}
    if not validate_accounting_identities(base):
        return SolverResult(
            status="already_valid",
            resolved_values=dict(base),
            edits=[],
            solution_count=1,
            min_edit_distance=0,
            score=1.0,
        )

    filtered: Dict[str, List[Tuple[int, float]]] = {}
    for field_name, cands in field_candidates.items():
        if field_name not in base:
            continue
        cur_val = base[field_name]
        best_by_val: Dict[int, float] = {}
        for val, prob in cands:
            iv = int(val)
            fp = float(prob)
            if iv < 0 or iv == cur_val or fp < float(min_candidate_prob):
                continue
            if iv not in best_by_val or fp > best_by_val[iv]:
                best_by_val[iv] = fp
        if best_by_val:
            filtered[field_name] = sorted(best_by_val.items(), key=lambda kv: (-kv[1], kv[0]))

    cand_fields = sorted(filtered.keys())
    max_d = max(0, min(int(max_fields_changed), len(cand_fields)))

    for d in range(1, max_d + 1):
        solutions: List[Tuple[Dict[str, int], List[Dict[str, object]], float]] = []
        for field_combo in itertools.combinations(cand_fields, d):
            option_lists = [filtered[f] for f in field_combo]
            for val_combo in itertools.product(*option_lists):
                trial = dict(base)
                edits: List[Dict[str, object]] = []
                score = 1.0
                for fname, (new_val, prob) in zip(field_combo, val_combo):
                    trial[fname] = int(new_val)
                    edits.append(
                        {
                            "field": fname,
                            "old_val": base[fname],
                            "new_val": int(new_val),
                            "prob": round(float(prob), 6),
                        }
                    )
                    score *= float(prob)
                if not validate_accounting_identities(trial):
                    solutions.append((trial, edits, round(score, 6)))
        if len(solutions) == 1:
            trial, edits, score = solutions[0]
            return SolverResult(
                status="unique_solved",
                resolved_values=trial,
                edits=edits,
                solution_count=1,
                min_edit_distance=d,
                score=score,
            )
        if len(solutions) >= 2:
            return SolverResult(
                status="ambiguous",
                resolved_values=None,
                edits=[],
                solution_count=len(solutions),
                min_edit_distance=d,
                score=0.0,
            )

    return SolverResult(status="unsolved", resolved_values=None, edits=[], solution_count=0, min_edit_distance=0, score=0.0)
