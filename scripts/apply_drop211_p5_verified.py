"""Atomically apply Drop 211 visually verified P5 summary overrides to R7_verified.json.

Strict safety gates:
  - Every ``verdict == "verified"`` record must carry all 18 ``ALL_18_KEYS`` as
    non-negative ints and satisfy ``validate_accounting_identities(nums) == []``.
  - Every ``verdict == "source_error"`` record must set ``source_error: True`` and
    a non-empty ``source_error_note``; exact printed numbers are preserved.
  - ``unreadable`` records are skipped (never guessed).
  - Writes via temporary file + ``safe_replace`` for NTFS-safe atomic update.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.gemini_summary_verifier import (  # noqa: E402
    ALL_18_KEYS,
    safe_replace,
    validate_accounting_identities,
)

DEFAULT_CONSOLIDATED = Path(
    r"D:\local_data\Giin\private\phase1_r7_refresh\drop211_results_consolidated.json"
)
DEFAULT_VERIFIED_JSON = REPO_ROOT / "seijishikin_overrides" / "R7_verified.json"


def _validate_nums(nums: Any) -> Tuple[Dict[str, int] | None, List[str]]:
    if not isinstance(nums, dict):
        return None, ["nums_not_dict"]
    clean: Dict[str, int] = {}
    errors: List[str] = []
    for key in ALL_18_KEYS:
        val = nums.get(key)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            errors.append(f"invalid_field:{key}={val!r}")
        else:
            clean[key] = int(val)
    return (clean if not errors else None), errors


def apply_verified_results(
    records: Sequence[Dict[str, Any]],
    verified_json_path: Path,
    *,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """Validate and optionally merge visually verified records into ``R7_verified.json``."""
    existing: Dict[str, Any] = {}
    if verified_json_path.exists():
        existing = json.loads(verified_json_path.read_text(encoding="utf-8"))

    verified_count = 0
    source_error_count = 0
    skipped_unreadable = 0
    rejected: List[Dict[str, Any]] = []
    updates: Dict[str, Dict[str, Any]] = {}

    for rec in records:
        uid = rec.get("report_uid")
        pdf_name = str(rec.get("source_pdf_name") or "").strip()
        verdict = str(rec.get("verdict") or "").strip()
        name = str(rec.get("name") or "").strip()
        note = str(rec.get("note") or "").strip()

        if not pdf_name or uid is None:
            rejected.append({"report_uid": uid, "reason": "missing_uid_or_pdf_name"})
            continue

        if verdict == "unreadable":
            skipped_unreadable += 1
            continue

        clean_nums, field_errors = _validate_nums(rec.get("nums"))
        if field_errors or clean_nums is None:
            rejected.append({"report_uid": uid, "reason": ",".join(field_errors)})
            continue

        if verdict == "verified":
            id_errors = validate_accounting_identities(clean_nums)
            if id_errors:
                rejected.append(
                    {"report_uid": uid, "reason": f"identity_fail:{','.join(id_errors)}"}
                )
                continue
            entry: Dict[str, Any] = {
                "report_uid": int(uid),
                "name": name,
            }
            for key in ALL_18_KEYS:
                entry[key] = clean_nums[key]
            entry["note"] = note or "Drop 211 原本PDF直接目視確定・6会計恒等式完全一致"
            updates[pdf_name] = entry
            verified_count += 1
        elif verdict == "source_error":
            se_flag = bool(rec.get("source_error"))
            se_note = str(rec.get("source_error_note") or "").strip()
            if not se_flag or not se_note:
                rejected.append(
                    {"report_uid": uid, "reason": "source_error_missing_flag_or_note"}
                )
                continue
            entry = {
                "report_uid": int(uid),
                "name": name,
            }
            for key in ALL_18_KEYS:
                entry[key] = clean_nums[key]
            entry["note"] = note or "Drop 211 原本PDF全頁目視確認・原本記載不整合"
            entry["source_error"] = True
            entry["source_error_note"] = se_note
            updates[pdf_name] = entry
            source_error_count += 1
        else:
            rejected.append({"report_uid": uid, "reason": f"unknown_verdict:{verdict}"})

    if not dry_run and updates:
        merged = dict(existing)
        merged.update(updates)
        tmp = verified_json_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        safe_replace(tmp, verified_json_path)

    return {
        "dry_run": dry_run,
        "existing_count": len(existing),
        "new_total_count": len(set(existing.keys()) | set(updates.keys())),
        "verified": verified_count,
        "source_error": source_error_count,
        "skipped_unreadable": skipped_unreadable,
        "rejected": rejected,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply Drop 211 visually verified P5 overrides to R7_verified.json"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_CONSOLIDATED)
    parser.add_argument("--verified-json", type=Path, default=DEFAULT_VERIFIED_JSON)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    records = json.loads(args.input.read_text(encoding="utf-8"))
    summary = apply_verified_results(
        records, args.verified_json, dry_run=bool(args.dry_run)
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["rejected"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
