# -*- coding: utf-8 -*-
"""Column-specific vocabulary logit constraints for ndlocr-lite (PARSEQ ONNX) feasibility & decoding."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_OCCUPATIONS_JSON = (
    Path(__file__).resolve().parent / "cleansing" / "dictionaries" / "occupations.json"
)

_AMOUNT_CHARS = set(" 0123456789０１２３４５６７８９,.円¥￥千万百億拾壱弐参△▲-ー−")
_SINGLE_DIGIT_CHARS = set(" 0123456789０１２３４５６７８９")
_DATE_CHARS = set(" 0123456789０１２３４５６７８９RHSrhs令和平成昭和元年年月日/.-ー")
_OCCUPATION_EXTRA_CHARS = set(" 〃同上ー―、・")


def get_allowed_chars(profile: str) -> Optional[Set[str]]:
    """Return allowed character set for a column profile, or None for unconstrained ('free')."""
    p = (profile or "free").strip().lower()
    if p == "free":
        return None
    if p == "amount":
        return set(_AMOUNT_CHARS)
    if p == "single_digit":
        return set(_SINGLE_DIGIT_CHARS)
    if p == "date":
        return set(_DATE_CHARS)
    if p == "occupation":
        chars: Set[str] = set(_OCCUPATION_EXTRA_CHARS)
        if _OCCUPATIONS_JSON.exists():
            with open(_OCCUPATIONS_JSON, "r", encoding="utf-8") as f:
                for occ in json.load(f).get("occupations", []):
                    chars.update(str(occ))
        return chars
    raise ValueError(f"Unknown column constraint profile: {profile!r}")


def build_allowed_indices(charlist: Sequence[str], profile: str) -> Optional[List[int]]:
    """Build 1-based PARSEQ vocabulary indices allowed for profile (plus index 0 = EOS)."""
    allowed = get_allowed_chars(profile)
    if allowed is None:
        return None
    indices = [0]
    for zero_idx, ch in enumerate(charlist):
        if ch in allowed:
            indices.append(zero_idx + 1)
    return indices


def apply_logit_mask_and_decode(
    logits: Any,
    charlist: Sequence[str],
    profile: str,
) -> Tuple[str, float]:
    """Apply vocabulary mask to PARSEQ step logits (seq_len, vocab) and decode text + confidence."""
    import numpy as np

    logits_arr = np.asarray(logits, dtype=np.float32)
    if logits_arr.ndim == 3:
        logits_arr = logits_arr[0]

    allowed_idxs = build_allowed_indices(charlist, profile)
    if allowed_idxs is not None:
        vocab_size = logits_arr.shape[1]
        mask = np.zeros(vocab_size, dtype=bool)
        for idx in allowed_idxs:
            if 0 <= idx < vocab_size:
                mask[idx] = True
        masked = np.where(mask[None, :], logits_arr, np.float32(-1e9))
    else:
        masked = logits_arr

    step_indices = np.argmax(masked, axis=1)
    stop_pos = np.where(step_indices == 0)[0]
    end_pos = int(stop_pos[0]) if stop_pos.size > 0 else len(step_indices)
    kept = step_indices[:end_pos].tolist()
    text = "".join(charlist[i - 1] for i in kept if 1 <= i <= len(charlist))

    # Mean softmax probability across decoded steps
    if end_pos > 0:
        sub = masked[:end_pos]
        sub_max = np.max(sub, axis=1, keepdims=True)
        exps = np.exp(sub - sub_max)
        probs = exps / np.sum(exps, axis=1, keepdims=True)
        top_probs = [float(probs[t, idx]) for t, idx in enumerate(kept)]
        conf = sum(top_probs) / len(top_probs) if top_probs else 0.0
    else:
        conf = 1.0
    return text.strip(), round(conf, 4)


def apply_logit_mask_and_decode_topk(
    logits: Any,
    charlist: Sequence[str],
    profile: str,
    *,
    top_k: int = 3,
    low_conf_thresh: float = 0.85,
    max_ambiguous_steps: int = 3,
    max_candidates: int = 16,
) -> Tuple[str, float, List[Tuple[str, float]]]:
    """Decode PARSeq logits with top-K alternatives on low-confidence steps.

    Returns `(best_text, best_conf, candidates)` where `candidates` is a deduplicated
    list of `(text, geometric_mean_prob)` sorted descending by probability.
    """
    import itertools
    import math
    import numpy as np

    logits_arr = np.asarray(logits, dtype=np.float32)
    if logits_arr.ndim == 3:
        logits_arr = logits_arr[0]

    allowed_idxs = build_allowed_indices(charlist, profile)
    if allowed_idxs is not None:
        vocab_size = logits_arr.shape[1]
        mask = np.zeros(vocab_size, dtype=bool)
        for idx in allowed_idxs:
            if 0 <= idx < vocab_size:
                mask[idx] = True
        masked = np.where(mask[None, :], logits_arr, np.float32(-1e9))
    else:
        masked = logits_arr

    step_indices = np.argmax(masked, axis=1)
    stop_pos = np.where(step_indices == 0)[0]
    end_pos = int(stop_pos[0]) if stop_pos.size > 0 else len(step_indices)
    if end_pos == 0:
        return "", 1.0, []

    sub = masked[:end_pos]
    sub_max = np.max(sub, axis=1, keepdims=True)
    exps = np.exp(sub - sub_max)
    probs = exps / np.sum(exps, axis=1, keepdims=True)

    kept = step_indices[:end_pos].tolist()
    best_text = "".join(charlist[i - 1] for i in kept if 1 <= i <= len(charlist)).strip()
    top_probs = [float(probs[t, idx]) for t, idx in enumerate(kept)]
    best_conf = round(sum(top_probs) / len(top_probs), 4)

    # Identify up to `max_ambiguous_steps` lowest-confidence steps below `low_conf_thresh`.
    low_steps = sorted(
        (t for t, p in enumerate(top_probs) if p < float(low_conf_thresh)),
        key=lambda t: top_probs[t],
    )[: max(0, int(max_ambiguous_steps))]

    step_options: List[List[Tuple[int, float]]] = []
    low_set = set(low_steps)
    eff_k = max(1, int(top_k))
    for t in range(end_pos):
        if t in low_set:
            row_p = probs[t].copy()
            row_p[0] = -1.0  # exclude EOS from alternative digit/char candidates
            top_ids = np.argsort(-row_p)[:eff_k].tolist()
            opts = [(int(i), float(probs[t, i])) for i in top_ids if 1 <= int(i) <= len(charlist) and float(probs[t, i]) > 1e-6]
            step_options.append(opts or [(int(kept[t]), float(top_probs[t]))])
        else:
            step_options.append([(int(kept[t]), float(top_probs[t]))])

    best_by_text: Dict[str, float] = {}
    if best_text:
        gmean_best = math.exp(sum(math.log(max(p, 1e-9)) for p in top_probs) / len(top_probs))
        best_by_text[best_text] = round(gmean_best, 6)

    for combo in itertools.product(*step_options):
        txt = "".join(charlist[idx - 1] for idx, _ in combo if 1 <= idx <= len(charlist)).strip()
        if not txt:
            continue
        score = math.exp(sum(math.log(max(p, 1e-9)) for _, p in combo) / len(combo))
        score_r = round(score, 6)
        if txt not in best_by_text or score_r > best_by_text[txt]:
            best_by_text[txt] = score_r

    candidates = sorted(best_by_text.items(), key=lambda kv: (-kv[1], kv[0]))[: max(1, int(max_candidates))]
    return best_text, best_conf, candidates
