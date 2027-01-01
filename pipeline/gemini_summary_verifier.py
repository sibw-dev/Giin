# -*- coding: utf-8 -*-
"""Gemini API (v1beta) structured summary verifier replacing/automating Muse checks.

Design invariants (v2 + Drop 134 Muse SOP & Description sheet integration):
- Current models only: Tier 1 `gemini-3.5-flash-lite` -> Tier 2 `gemini-helium`.
  Never references shut-down `gemini-2.5-*` models.
- Explicit `thinkingConfig.thinkingLevel` and `mediaResolution`; omits `temperature`
  by default (Gemini 3/4 family convention).
- Bills `thoughtsTokenCount` together with `candidatesTokenCount` at output rate.
- Zero same-model arithmetic-feedback retry (prevents silent fudging); failed Tier 1
  escalates directly to Tier 2 (`MEDIA_RESOLUTION_HIGH`) without yen-shortfall hints.
- Deterministic 6-accounting-identity gate plus `all_zero_guard` and
  `order_of_magnitude_guard`; any unresolved or guard-rejected row routes to Muse.
- Incorporates Muse's 15 strict rules + 6 concrete misread/original-error patterns
  and dynamically injects ONLY the target prefecture's format notes loaded from
  `pipeline/cleansing/dictionaries/prefecture_format_notes.json`.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import random
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pypdfium2 as pdfium

from .domain import PREF_NAME_TO_CODE
from .io_utils import safe_replace, utc_now_iso
from scripts.sync_muse_sheet_overrides import (
    DEFAULT_SPREADSHEET_ID,
    NUMERIC_COL_KEYS,
    read_muse_rows,
    validate_accounting_identities,
)

JST = timezone(timedelta(hours=9))

_REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PREF_NOTES_PATH = (
    _REPO_ROOT / "pipeline" / "cleansing" / "dictionaries" / "prefecture_format_notes.json"
)

GEMINI_GENERATE_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
GEMINI_FILES_UPLOAD_ENDPOINT = (
    "https://generativelanguage.googleapis.com/upload/v1beta/files"
)
GEMINI_BATCH_CREATE_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchGenerateContent"
)
GEMINI_BATCH_GET_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/{batch_name}"
)
GEMINI_FILES_DOWNLOAD_ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/download/v1beta/{file_name}:download?alt=media"
)
BATCH_TERMINAL_STATES: Tuple[str, ...] = (
    "JOB_STATE_SUCCEEDED",
    "JOB_STATE_FAILED",
    "JOB_STATE_CANCELLED",
    "JOB_STATE_EXPIRED",
    "BATCH_STATE_SUCCEEDED",
    "BATCH_STATE_FAILED",
    "BATCH_STATE_CANCELLED",
    "BATCH_STATE_EXPIRED",
)
BATCH_SUCCEEDED_STATES: Tuple[str, ...] = (
    "JOB_STATE_SUCCEEDED",
    "BATCH_STATE_SUCCEEDED",
)

_PDFIUM_LOCK = threading.Lock()


class BillingOrAuthStop(RuntimeError):
    """Raised on HTTP 401/402/403 so batch execution stops immediately."""

DEFAULT_TIER1_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIER1_THINKING = "minimal"
DEFAULT_TIER1_RESOLUTION = "MEDIA_RESOLUTION_MEDIUM"

DEFAULT_TIER2_MODEL = "gemini-helium"
DEFAULT_TIER2_THINKING = "medium"
DEFAULT_TIER2_RESOLUTION = "MEDIA_RESOLUTION_HIGH"

# Paid Tier standard pricing (USD / 1M tokens) as of 2026-12-22.
# Output pricing covers both `candidatesTokenCount` and `thoughtsTokenCount`.
MODEL_PRICING_USD_PER_M: Dict[str, Dict[str, float]] = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-helium": {"input": 1.50, "output": 7.50},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75},
    "gemini-4-neon": {"input": 3.00, "output": 15.00},
    "gemini-4-carbon": {"input": 4.00, "output": 20.00},
}

PILOT_CONFIGS: Dict[str, Dict[str, str]] = {
    "A": {
        "model": "gemini-3.5-flash-lite",
        "thinking_level": "minimal",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "A: 3.5-flash-lite / minimal / MEDIUM",
    },
    "B": {
        "model": "gemini-3.5-flash-lite",
        "thinking_level": "low",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "B: 3.5-flash-lite / low / MEDIUM",
    },
    "C": {
        "model": "gemini-helium",
        "thinking_level": "minimal",
        "media_resolution": "MEDIA_RESOLUTION_MEDIUM",
        "label": "C: gemini-helium / minimal / MEDIUM",
    },
}

ALL_18_KEYS: Tuple[str, ...] = tuple(k for _, k in NUMERIC_COL_KEYS)

_MULTI_PART_NAME_RE = re.compile(
    r"(?:\(その\s*\d+\)|（その\s*\d+）|\(\s*\d+\s*_\s*\d+\s*\)|（\s*[PpＰ]\s*\d+\s*[〜~\-ー]|\(\s*[PpＰ]\s*\d+\s*[〜~\-ー]|[（\(]\s*[0-9０-９]+\s*[／/]\s*[0-9０-９]+\s*[）\)])"
)
_INCOME_ONLY_PART_RE = re.compile(r"収入\s*[（\(]\s*[0-9０-９]+")

_PREF_NAMES_SORTED: Tuple[str, ...] = tuple(
    sorted(list(PREF_NAME_TO_CODE.keys()) + ["総務省"], key=len, reverse=True)
)

SYSTEM_INSTRUCTION = """\
あなたは日本の政治資金収支報告書PDF（スキャン画像）から18項目（E〜V）を抽出する厳密な監査員です。
添付されたページ画像から、以下の18金額項目（単位：円、非負整数）を厳密に読み取り JSON のみ返してください。

厳守ルール（Muse 1,188 団体実務 SOP 準拠）:
1. ページ位置を前提にしない。訂正願・差し替えページの有無を最初に確認し、全面斜線・取消線の旧ページは不採用とし、同名様式が複数あれば取消線のない後出ページ（差し替え）を採用する。取消線＋訂正印や手書き書き換えは訂正後の値のみ採用する。
2. その2（収支の状況）からE〜P、その3〜その6の合計からQ〜T、その13（支出項目別金額の内訳）の小計からU・Vを読む。島根県・奈良県などその2に党費・寄附までしかない様式ではQ〜Tをその3・その5・その6の各合計から読む。
3. 東京都「都団体用」・鳥取県「県団体用」はその2の左右2欄で読み（右列=支出総額H・経常経費合計U・政治活動費合計V、右下C=翌年繰越I）、その13を探さない。都道府県名ではなくその2の表題で判別する（東京都にも通常様式がある）。
4. 様式番号（第7号／第14号）でレイアウトを決めつけない。同一県内に混在するため、実際の配置（左右2欄・行コード・符号・横向き90度回転）で確認する。回転ページは向きを補正して読む。
5. その3〜その6が複数ページの場合、「この頁の小計」「本頁上記の小計」は最終合計ではない。「累計型」なら最終ページの「合計」のみ採用し、「合算型」（各ページに合計があり累計になっていない）なら各ページの「合計」を合算し検算式5で裏を取る。その5の供与元ごとの「計」を二重に足さない。
6. 様式の省略は「次に来る様式番号」またはプロンプトの `[省略確認]` 注記で確定する。単に見つからないだけで0にしない。根拠のない未添付様式は推測せず null を返す。
7. party_dues (J: dues_amount) は「金額」欄のみ。右隣または下の「員数（人）」欄を読まない（広島県は同一行左が金額・右が員数）。
8. 「うち特定寄附」は K の内数、「寄附のうち寄附のあっせんによるもの」は N の内数であり加算しない。
9. K個人・L法人・M政治団体は行見出し((ア)/(イ)/(ウ))を1行ずつ追い、空欄行は0として飛ばさない。寄附合計 P は「小計（ア＋イ）」「合計（小計＋イ）」表記でも位置（政党匿名寄附の次の合計行）で P と判定し N と混同しない。
10. Uは経常経費小計、Vは政治活動費小計。政治活動費(3)機関紙誌等の内訳ア〜エ、および備考欄の交付金内訳小欄は内数・再掲であり V に加算しない。
11. 桁マス目（十億｜百万｜千｜円）は数字が書かれたマスの位置で桁を確定し、空きマスを詰めない。縦罫線(|)を「1」と誤読せず、「円」「人」「算式符号（①②、A/B、(A)/(B)、⑤⑯、05/16、8000/8010 等）」を数字に含めない。カンマなし印字は桁数を数える。
12. その6の T（その他の収入）は「1件10万円未満のもの」行および数十円〜数百円の預金利子を含めた最終合計。年月日欄・備考欄の年月日の数字を金額と誤認しない。
13. 抽出後、必ず6式を検算する:
    - E+F=G (carried_over_prev + income_current_year == income_total)
    - G-H=I (income_total - expenditure_total == carried_over_next)
    - K+L+M=N (donation_individual + donation_corp + donation_political_org == donation_subtotal)
    - N+O=P (donation_subtotal + donation_anonymous == donation_total)
    - F=J+P+Q+R+S+T (income_current_year == dues + donation_total + business + loan + grant + other)
    - U+V=H (ordinary_expense_total + political_expense_total == expenditure_total)
14. 検算を合わせるための推測・帳尻合わせは絶対禁止。再読しても不一致な場合で、かつ原本自体の誤記・空欄（記載漏れ）と確定でき「内訳合計が他の総額と一致する」場合のみ内訳合計を採用し（例外: 小計記載値が他合計と一致し内訳側が合わない場合は他合計一致の記載値を採用）、誤り箇所・記載値・内訳合計・採用値を必ず `source_error_note` に記録する。
15. 空欄・「ー」・斜線は原則0（ただし小計欄・合計欄の空欄は記載漏れとして内訳で裏取りする）。全項目0の報告書はその2全行0・その3〜6省略または0・その13省略を確認できた場合のみ0を返す。また、その13が見当たらず都団体用・県団体用・千葉県その13-1・支出総額0のいずれでも説明できない場合は分冊（`needs_part2`）と判定し、`ordinary_expense_total` (U) と `political_expense_total` (V) は null とし（支出総額 H からの逆算禁止）、後半参照要の理由を `confidence_notes` に記録する。

過去に実際に起きた誤読・原本誤りパターン（必読）:
- その13政治活動費小計欄に合計と同額が誤記 → 内訳(1)〜(6)合計を V とし `source_error_note` に記録。
- その2寄附合計欄に党費込みの本年収入額が誤記 → 寄附小計＋匿名寄附を P とし `source_error_note` に記録。
- その1下部と その2 で前年繰越額が不一致 → E はその2の値を採用し `source_error_note` に記録。
- その2寄附欄が全て空欄 → 添付にその7等があれば明細合計を K〜P に裏取りして記録（未添付なら推測しない）。
- その5明細の1桁右ずれ印字 → 合計欄で検算式5が一致すれば合計欄を S とし桁ずれを `source_error_note` に記録。
- その13合計欄の桁誤り → 小計合計が その2 支出総額 H と一致すれば小計記載値を U/V とし `source_error_note` に記録。

出力ステータス規約（Muse 出力形式補足準拠）:
- `status` は次の4値から選択する:
  - `ok`: 6式すべて一致し、原本誤りなし
  - `source_error_corrected`: 原本自体の誤り・記載漏れを内訳合計等で修正して記入（`source_error_note` に誤り箇所・記載値・採用値を必須記載）
  - `needs_part2`: 分冊の前半等でその13が別ファイルにある（U/V は null とし推測で埋めない）
  - `unreadable`: 判読不能・ページ欠落で確定できない項目がある（該当項目は null 可、`confidence_notes` に項目名と理由を必須記載）
- `source_pages` には実際に値を読んだ PDF ページ番号（1始まり整数）を様式別（`sono2`, `sono3`, `sono4`, `sono5`, `sono6`, `sono13`）に格納し、未収録・省略様式は null とする。
- `checks` には6会計恒等式の自己検算結果（真偽値）を格納する。
"""

FIELD_DESCRIPTIONS: Dict[str, str] = {
    "carried_over_prev": "その2 前年からの繰越額（その1下部と不一致ならその2を採用）",
    "income_current_year": "その2 本年の収入額",
    "income_total": "その2 収入総額 (A)",
    "expenditure_total": "その2 支出総額 (B)（都団体用・県団体用は右列 II 支出総額）",
    "carried_over_next": "その2 翌年への繰越額 (A-B)（都団体用・県団体用は右下 C）",
    "dues_amount": "その2 (1) 個人の負担する党費又は会費「金額」欄（員数と混同禁止）",
    "donation_individual": "その2 (2) ア(ア) 個人からの寄附（うち特定寄附は内数）",
    "donation_corp": "その2 (2) ア(イ) 法人その他の団体からの寄附",
    "donation_political_org": "その2 (2) ア(ウ) 政治団体からの寄附",
    "donation_subtotal": "その2 (2) 寄附 小計 (ア)（あっせんは内数）",
    "donation_anonymous": "その2 (2) イ 政党匿名寄附",
    "donation_total": "その2 (2) 寄附 合計 (ア+イ)（「小計(ア+イ)」「合計(小計+イ)」表記も P）",
    "business_income_total": "その2/その3 機関紙誌の発行その他の事業による収入 合計（省略時0）",
    "loan_income_total": "その2/その4 借入金 合計（省略時0）",
    "grant_income_total": "その2/その5 本部又は支部から供与された交付金に係る収入 最終合計（省略時0）",
    "other_income_total": "その2/その6 その他の収入 最終合計（1件10万円未満・預金利子を含む、省略時0）",
    "ordinary_expense_total": "その13 1. 経常経費 小計/合計（都団体用・県団体用は右列）",
    "political_expense_total": "その13 2. 政治活動費 小計/合計（(3)ア〜エや備考欄交付金内訳を加算しない）",
}


def load_prefecture_format_notes(
    path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load local prefecture format notes dictionary synced from Muse Description sheet."""
    target = Path(path) if path else DEFAULT_PREF_NOTES_PATH
    if not target.is_file():
        return {"by_prefecture": {}, "general_notes": [], "total_entries": 0}
    return json.loads(target.read_text(encoding="utf-8"))


def sync_prefecture_format_notes_from_sheet(
    *,
    spreadsheet_id: str = DEFAULT_SPREADSHEET_ID,
    output_path: Optional[Path] = None,
    service_account_json: Optional[str] = None,
) -> Dict[str, Any]:
    """Refresh `prefecture_format_notes.json` from Muse `Description!A31:H300`."""
    rows = read_muse_rows(
        spreadsheet_id,
        "Description",
        "A31:H300",
        service_account_json=service_account_json,
    )
    by_pref: Dict[str, List[Dict[str, str]]] = {}
    general_notes: List[Dict[str, str]] = []
    in_notes = False
    total_entries = 0
    for r in rows:
        if not r or len(r) < 4:
            continue
        col_a = str(r[0] or "").strip()
        title = str(r[1] or "").strip()
        key = str(r[2] or "").strip()
        desc = str(r[3] or "").strip()
        ex = str(r[4] or "").strip() if len(r) > 4 else ""
        if key == "prefecture_format_notes":
            in_notes = True
            continue
        if not in_notes:
            continue
        if not (col_a == "—" or key.endswith("_format") or any(p in title for p in _PREF_NAMES_SORTED)):
            continue
        matched_pref: Optional[str] = None
        for p in _PREF_NAMES_SORTED:
            if p in title:
                matched_pref = p
                break
        if matched_pref is None and "全国" in title:
            matched_pref = "総務省"
        entry = {"key": key, "title": title, "description": desc, "examples": ex}
        if matched_pref:
            by_pref.setdefault(matched_pref, []).append(entry)
        else:
            general_notes.append(entry)
        total_entries += 1

    out = {
        "synced_at": utc_now_iso(),
        "source_sheet": f"{spreadsheet_id} / Description!A31:H300",
        "total_entries": total_entries,
        "prefecture_count": len(by_pref),
        "general_notes": general_notes,
        "by_prefecture": dict(sorted(by_pref.items())),
    }
    dst = Path(output_path) if output_path else DEFAULT_PREF_NOTES_PATH
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    safe_replace(tmp, dst)
    return out


def extract_prefecture_from_report(source_pdf_name: str, entity_prefecture: str = "") -> str:
    """Resolve filing authority ('総務省' or canonical prefecture name) from filename first."""
    name = str(source_pdf_name or "")
    for p in _PREF_NAMES_SORTED:
        if f"_{p}_" in name or name.startswith(p):
            return p
    for p in _PREF_NAMES_SORTED:
        if p in name:
            return p
    ep = str(entity_prefecture or "").strip()
    if ep in PREF_NAME_TO_CODE or ep == "総務省":
        return ep
    return ""


def format_prefecture_hint_block(
    prefecture: str,
    notes_dict: Optional[Dict[str, Any]],
) -> str:
    """Format ONLY the matching prefecture's layout hints (never dumps all 47)."""
    if not prefecture or not notes_dict:
        return ""
    entries = (notes_dict.get("by_prefecture") or {}).get(prefecture) or []
    if not entries:
        return ""
    lines = [f"[自治体様式ヒント: {prefecture}]"]
    for e in entries:
        title = str(e.get("title") or "").strip()
        desc = str(e.get("description") or "").strip()
        if desc:
            lines.append(f"- {title}: {desc}")
    return "\n".join(lines)


def build_response_schema() -> Dict[str, Any]:
    """Strict Gemini JSON schema mirroring Muse 18 numeric columns + column AG note."""
    props: Dict[str, Any] = {
        "org_name_detected": {"type": "STRING", "description": "画像から読み取れた政治団体名"},
        "form_layout": {
            "type": "STRING",
            "enum": ["national", "tokyo_org", "tottori_org", "other"],
            "description": "様式種別",
        },
        "source_error_note": {
            "type": "STRING",
            "nullable": True,
            "description": "原本（公表PDF）自体に記載誤り・空欄（記載漏れ）がある場合のみ、誤り箇所・記載値・内訳合計・採用値を記入（なければ空文字またはnull）",
        },
        "confidence_notes": {
            "type": "STRING",
            "description": "判読困難箇所・複数頁合計型判別（累計型/合算型）・訂正印反映の簡潔なメモ",
        },
        "status": {
            "type": "STRING",
            "enum": ["ok", "source_error_corrected", "needs_part2", "unreadable"],
            "nullable": True,
            "description": "抽出結果ステータス（ok / source_error_corrected / needs_part2 / unreadable）",
        },
        "source_pages": {
            "type": "OBJECT",
            "nullable": True,
            "description": "値を読んだPDFページ番号（1始まり、未収録・省略はnull）",
            "properties": {
                k: {"type": "INTEGER", "nullable": True}
                for k in ("sono2", "sono3", "sono4", "sono5", "sono6", "sono13")
            },
        },
        "checks": {
            "type": "OBJECT",
            "nullable": True,
            "description": "6会計恒等式の自己検算結果",
            "properties": {
                k: {"type": "BOOLEAN"}
                for k in ("E+F=G", "G-H=I", "K+L+M=N", "N+O=P", "F=J+P+Q+R+S+T", "U+V=H")
            },
        },
    }
    for key in ALL_18_KEYS:
        props[key] = {
            "type": "INTEGER",
            "nullable": True,
            "description": FIELD_DESCRIPTIONS[key],
        }
    return {
        "type": "OBJECT",
        "properties": props,
        "required": list(ALL_18_KEYS) + ["form_layout"],
    }


def _distinct_pages(conn: sqlite3.Connection, table_name: str, report_uid: int) -> List[int]:
    try:
        rows = conn.execute(
            f"SELECT DISTINCT page_no FROM {table_name} WHERE report_uid = ? AND page_no IS NOT NULL ORDER BY page_no ASC",
            (int(report_uid),),
        ).fetchall()
        return [int(r[0]) for r in rows if int(r[0]) >= 1]
    except sqlite3.OperationalError:
        return []


def _is_multi_part_pdf(file_path: str, total_parts: int) -> bool:
    if int(total_parts or 1) > 1:
        return True
    name = Path(file_path).name if file_path else ""
    return bool(_MULTI_PART_NAME_RE.search(name))


def _is_income_only_part_name(file_path: str) -> bool:
    name = Path(file_path).name if file_path else ""
    return bool(_INCOME_ONLY_PART_RE.search(name) and "支出" not in name)


def _page_jobs_by_form(conn: sqlite3.Connection, file_id: int) -> Tuple[Dict[int, List[int]], List[int]]:
    """Read `(form_no -> sorted page_nos, unclassified_page_nos)` from `page_jobs`."""
    by_form: Dict[int, List[int]] = {}
    unclassified: List[int] = []
    try:
        rows = conn.execute(
            "SELECT page_no, form_no FROM page_jobs WHERE file_id = ? ORDER BY page_no ASC",
            (int(file_id),),
        ).fetchall()
    except sqlite3.OperationalError:
        return by_form, unclassified
    for pno, fno in rows:
        pno_i = int(pno)
        if fno is None or int(fno) == 0:
            unclassified.append(pno_i)
        else:
            by_form.setdefault(int(fno), []).append(pno_i)
    return by_form, unclassified


def select_summary_pages(
    base_conn: sqlite3.Connection,
    report_uid: int,
    *,
    max_pages: int = 10,
    side_mode: str = "full",
) -> Dict[str, Any]:
    """Select compact summary pages using `page_jobs.form_no` + `form_*` tables.

    Upgrades:
    - Uses `page_jobs.form_no` merged with `form_*` row tables so zero-row `form_03..06`
      or `form_13` pages (e.g. `UID=9408`) are NEVER skipped.
    - Excludes already-classified non-13 `page_jobs` pages from `form_13` fallback candidates.
    - Supports `side_mode` in `("full", "inc_only", "exp_only")`:
      * `"inc_only"`: omits `form_13` and `form_13` fallback.
      * `"exp_only"`: omits `form_03..06` and leaves `omitted_forms=[]`.
    - Tracks `unclassified_pages` (`form_no IS NULL OR 0`) for gap-free omission proof.
    - Detects income-only split parts as `multi_part_pdf=True`.
    """
    if side_mode not in ("full", "inc_only", "exp_only"):
        raise ValueError(f"Unsupported side_mode: {side_mode}")
    pf_rows = base_conn.execute(
        "SELECT file_id, file_path, total_pages, total_parts FROM pdf_files "
        "WHERE report_uid = ? ORDER BY part_no ASC, file_id ASC",
        (int(report_uid),),
    ).fetchall()
    if not pf_rows:
        return {
            "report_uid": int(report_uid),
            "file_path": "",
            "total_pages": 0,
            "total_parts": 0,
            "page_nos": [],
            "unclassified_pages": [],
            "form13_missing": True,
            "multi_part_pdf": False,
            "fallback_used": "no_pdf_file",
            "omitted_forms": [],
            "exceeded_max_pages": False,
            "side_mode": side_mode,
        }

    primary_file_id = int(pf_rows[0][0])
    file_path = str(pf_rows[0][1] or "")
    total_pages = int(pf_rows[0][2] or 0)
    total_parts = max(len(pf_rows), int(pf_rows[0][3] or 1))

    pj_by_form, unclassified_pages = _page_jobs_by_form(base_conn, primary_file_id)
    known_non_13_pages: set[int] = {
        p
        for fno_k, plist_k in pj_by_form.items()
        if fno_k > 0 and fno_k != 13
        for p in plist_k
    }

    def _merged(fno: int, table_name: str) -> List[int]:
        tbl_pages = _distinct_pages(base_conn, table_name, report_uid)
        return sorted(set(pj_by_form.get(fno, ())) | set(tbl_pages))

    p2 = _merged(2, "form_02_summary")
    p3 = _merged(3, "form_03_business_income")
    p4 = _merged(4, "form_04_loans")
    p5 = _merged(5, "form_05_grant_income")
    p6 = _merged(6, "form_06_other_income")
    p7 = _merged(7, "form_07_donations")
    p13 = _merged(13, "form_13_expense_summary")
    p14 = _merged(14, "form_14_ordinary_expenses")
    p15 = _merged(15, "form_15_political_expenses")

    chosen: set[int] = set()
    chosen.update(p2)
    if side_mode != "exp_only":
        # Include all pages of form_03..06 when <= 3 (supports both 累計型 and 合算型).
        for plist in (p3, p4, p5, p6):
            if not plist:
                continue
            if len(plist) <= 3:
                chosen.update(plist)
            else:
                chosen.add(min(plist))
                chosen.add(max(plist))
    if side_mode != "inc_only":
        chosen.update(p13)

    if not p2 and total_pages >= 2:
        chosen.add(2)

    max_p2 = max(p2) if p2 else (2 if total_pages >= 2 else 1)
    form13_missing = len(p13) == 0
    is_multipart = _is_multi_part_pdf(file_path, total_parts)
    multipart_incomplete = bool(
        is_multipart and (form13_missing or _is_income_only_part_name(file_path))
    )
    fallback_used = ""

    # Determine omitted forms among その3..その6 using full page_jobs map.
    omitted_forms: List[str] = []
    if p2 and side_mode != "exp_only":
        form_page_map: List[Tuple[str, List[int]]] = [
            ("その3", p3),
            ("その4", p4),
            ("その5", p5),
            ("その6", p6),
        ]
        all_known_later: List[int] = []
        for fno_k, plist_k in pj_by_form.items():
            if fno_k >= 3:
                all_known_later.extend(plist_k)
        all_known_later.extend(p3 + p4 + p5 + p6 + p7 + p13 + p14 + p15)
        later_pages = sorted(p for p in set(all_known_later) if p > max_p2)
        first_major_after = sorted(p for p in set(p7 + p13 + p14 + p15) if p > max_p2)
        if later_pages:
            # Check that every page strictly between max_p2 and first_major_after (or first later page)
            # is already classified in page_jobs (zero unclassified gap pages).
            bound = first_major_after[0] if first_major_after else later_pages[0]
            unclass_set = set(unclassified_pages)
            has_unclass_in_gap = any(p in unclass_set for p in range(max_p2 + 1, bound))
            if not has_unclass_in_gap and bound >= max_p2 + 1:
                for label, plist in form_page_map:
                    if not plist:
                        omitted_forms.append(label)

    if side_mode != "inc_only" and form13_missing and total_pages >= 2 and not multipart_incomplete:
        fb_pages: List[int] = []
        if p14:
            m14 = min(p14)
            cand14 = [
                p for p in (m14 - 1, m14 - 2)
                if max_p2 < p <= total_pages and p not in known_non_13_pages
            ]
            if cand14:
                fb_pages = cand14
                fallback_used = "before_form14"
        if not fb_pages and p15:
            m15 = min(p15)
            cand15 = [
                p for p in (m15 - 1, m15 - 2)
                if max_p2 < p <= total_pages and p not in known_non_13_pages
            ]
            if cand15:
                fb_pages = cand15
                fallback_used = "before_form15"
        if not fb_pages:
            inc_all: List[int] = []
            for t in (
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
            ):
                inc_all.extend(_distinct_pages(base_conn, t, report_uid))
            for fno_inc in range(3, 13):
                inc_all.extend(pj_by_form.get(fno_inc, ()))
            if inc_all:
                last_inc = max(inc_all)
                cand_inc = [
                    p for p in (last_inc + 1, last_inc + 2, last_inc + 3)
                    if max_p2 < p <= total_pages and p not in known_non_13_pages
                ]
                if cand_inc:
                    fb_pages = cand_inc
                    fallback_used = "after_last_income"
        if not fb_pages:
            center = max(max_p2 + 1, round(total_pages * 0.50))
            cand_mid = [
                p for p in (center - 1, center, center + 1, center + 2)
                if max_p2 < p <= total_pages and p not in known_non_13_pages
            ][:4]
            if cand_mid:
                fb_pages = cand_mid
                fallback_used = "mid_window"
        chosen.update(fb_pages[:4])

    valid_pages = sorted(p for p in chosen if 1 <= p <= max(total_pages, p))
    if total_pages > 0:
        valid_pages = [p for p in valid_pages if p <= total_pages]
    exceeded = len(valid_pages) > max_pages
    return {
        "report_uid": int(report_uid),
        "file_path": file_path,
        "total_pages": total_pages,
        "total_parts": total_parts,
        "page_nos": valid_pages,
        "unclassified_pages": unclassified_pages,
        "form13_missing": form13_missing,
        "multi_part_pdf": multipart_incomplete,
        "fallback_used": ("multi_part_pdf" if multipart_incomplete else fallback_used),
        "omitted_forms": omitted_forms,
        "exceeded_max_pages": exceeded,
        "side_mode": side_mode,
    }


def determine_side_mode(
    db_context: Optional[Dict[str, Any]],
    *,
    enable_side_specific: bool = False,
) -> Tuple[str, Dict[str, int]]:
    """Return `(side_mode, db_known_fields)` for optional side-specific verification."""
    if not enable_side_specific or not db_context:
        return "full", {}
    inc_diff = db_context.get("inc_diff")
    exp_diff = db_context.get("exp_diff")
    if inc_diff is None or exp_diff is None:
        return "full", {}
    inc_d = int(inc_diff)
    exp_d = int(exp_diff)
    if inc_d > 0 and exp_d == 0:
        u = db_context.get("ordinary_expense_total")
        v = db_context.get("political_expense_total")
        h = db_context.get("total_expense")
        if (
            all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in (u, v, h))
            and int(u) + int(v) == int(h)
        ):
            return "inc_only", {
                "ordinary_expense_total": int(u),
                "political_expense_total": int(v),
            }
    if exp_d > 0 and inc_d == 0:
        inc_keys = (
            "business_income_total",
            "loan_income_total",
            "grant_income_total",
            "other_income_total",
        )
        vals = [db_context.get(k) for k in inc_keys]
        if all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in vals):
            return "exp_only", {k: int(db_context[k]) for k in inc_keys}
    return "full", {}


def merge_side_specific_fields(
    parsed_obj: Optional[Dict[str, Any]],
    db_known_fields: Optional[Dict[str, int]],
    *,
    side_mode: str = "full",
) -> Optional[Dict[str, Any]]:
    """Merge deterministically verified DB fields back into a side-specific Gemini output."""
    if not parsed_obj or not db_known_fields or side_mode == "full":
        return parsed_obj
    merged = dict(parsed_obj)
    layout = str(merged.get("form_layout") or "")
    for k, v in db_known_fields.items():
        if (
            side_mode == "inc_only"
            and layout in ("tokyo_org", "tottori_org")
            and isinstance(merged.get(k), int)
            and not isinstance(merged.get(k), bool)
            and int(merged[k]) >= 0
        ):
            continue
        merged[k] = int(v)
    return merged


def _crop_page_table_region(pil_img: Any, *, margin_ratio: float = 0.03) -> Any:
    """Tight-crop outer whitespace around dark ink bbox (no-op if bbox covers >85%)."""
    import numpy as np

    arr = np.array(pil_img.convert("L"))
    h, w = arr.shape[:2]
    if h == 0 or w == 0:
        return pil_img
    ys, xs = np.where(arr < 220)
    if xs.size < 20 or ys.size < 20:
        return pil_img
    x1, x2 = int(xs.min()), int(xs.max())
    y1, y2 = int(ys.min()), int(ys.max())
    if (x2 - x1 + 1) * (y2 - y1 + 1) > int(0.85 * h * w):
        return pil_img
    mx = max(8, int(w * float(margin_ratio)))
    my = max(8, int(h * float(margin_ratio)))
    return pil_img.crop((max(0, x1 - mx), max(0, y1 - my), min(w, x2 + mx + 1), min(h, y2 + my + 1)))


def render_pages_image_b64(
    pdf_path: str,
    page_nos: Sequence[int],
    *,
    dpi: int = 160,
    image_format: str = "jpeg",
    quality: int = 85,
    crop_table: bool = False,
) -> List[Tuple[int, str, str]]:
    """Render 1-based PDF pages into `(page_no, mime_type, base64_data)` tuples (thread-safe)."""
    fmt = (image_format or "jpeg").strip().lower()
    if fmt == "jpg":
        fmt = "jpeg"
    if fmt not in ("jpeg", "png"):
        raise ValueError(f"Unsupported image_format: {image_format!r}")
    mime = "image/png" if fmt == "png" else "image/jpeg"

    with _PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf_path)
        out: List[Tuple[int, str, str]] = []
        try:
            n_pages = len(doc)
            scale = dpi / 72.0
            for pno in page_nos:
                idx = int(pno) - 1
                if idx < 0 or idx >= n_pages:
                    continue
                pil = doc[idx].render(scale=scale).to_pil().convert("RGB")
                if crop_table:
                    pil = _crop_page_table_region(pil)
                buf = io.BytesIO()
                if fmt == "png":
                    pil.save(buf, format="PNG", optimize=True)
                else:
                    pil.save(buf, format="JPEG", quality=quality)
                out.append((int(pno), mime, base64.b64encode(buf.getvalue()).decode("ascii")))
        finally:
            doc.close()
        return out


def render_pages_jpeg_b64(
    pdf_path: str,
    page_nos: Sequence[int],
    *,
    dpi: int = 160,
    quality: int = 85,
) -> List[Tuple[int, str]]:
    """Render 1-based PDF pages into `(page_no, base64_jpeg)` pairs (thread-safe)."""
    return [
        (pno, b64)
        for pno, _mime, b64 in render_pages_image_b64(
            pdf_path,
            page_nos,
            dpi=dpi,
            image_format="jpeg",
            quality=quality,
        )
    ]


def build_gemini_request_payload(
    images_b64: Sequence[Tuple[Any, ...]],
    *,
    thinking_level: str,
    media_resolution: str,
    temperature: Optional[float] = None,
    max_output_tokens: Optional[int] = 8192,
    prefecture_hint: str = "",
    omitted_forms: Sequence[str] = (),
    side_mode: str = "full",
) -> Dict[str, Any]:
    """Build Gemini 3/4 REST `generateContent` payload ordered for Implicit Caching prefix reuse."""
    norm_images: List[Tuple[int, str, str]] = []
    for item in images_b64:
        if len(item) == 3:
            norm_images.append((int(item[0]), str(item[1]), str(item[2])))
        elif len(item) == 2:
            norm_images.append((int(item[0]), "image/jpeg", str(item[1])))
        else:
            raise ValueError(f"Expected 2- or 3-tuple image entry, got len={len(item)}")

    page_label = ", ".join(f"p.{pno}" for pno, _, _ in norm_images)
    # Fixed instruction first, then shared prefecture hint, then per-report variables.
    header_lines = [
        "以下の政治資金収支報告書ページ画像から 18 項目を厳密に読み取り JSON で返してください。"
    ]
    if prefecture_hint:
        header_lines.append("")
        header_lines.append(prefecture_hint)
    header_lines.append("")
    header_lines.append(f"[対象ページ: {page_label}]")
    if omitted_forms:
        header_lines.append("")
        header_lines.append(
            f"[省略確認] DB上の様式配列（その2の直後に次様式が連続）より、"
            f"「{'・'.join(omitted_forms)}」は該当なし省略（= 0）と確認されています。"
            "ただし添付画像上に記載があれば必ず画像値を優先してください。"
        )
    if side_mode == "inc_only":
        header_lines.append("")
        header_lines.append(
            "[片側限定モード: 収入側のみ検証] 支出側（その13）は既存DB上で0円一致済のため添付を省略しています。"
            "添付画像から E〜I（支出総額 H を含む）、J〜P、Q〜T を厳密に読み取ってください。"
            "ordinary_expense_total (U) と political_expense_total (V) は都団体用・県団体用で"
            "その2右列に記載がある場合のみ読み取り、なければ null を返してください（システム側で H=U+V を厳密検算します）。"
            "その13が添付省略されていることだけを理由に status=\"needs_part2\" にせず、収入側ページが判読できていれば status=\"ok\" を返してください。"
        )
    elif side_mode == "exp_only":
        header_lines.append("")
        header_lines.append(
            "[片側限定モード: 支出側のみ検証] 収入側（その3〜その6）は既存DB上で0円一致済のため添付を省略しています。"
            "添付画像から E〜I、J〜P、U、V を厳密に読み取ってください。"
            "business_income_total (Q), loan_income_total (R), grant_income_total (S), other_income_total (T) は"
            "添付画像上に記載がない場合 null を返してください（システム側で検算式5を厳密検算します）。"
        )

    parts: List[Dict[str, Any]] = [{"text": "\n".join(header_lines)}]
    for pno, mime, b64 in norm_images:
        parts.append({"text": f"[ページ p.{pno}]"})
        parts.append({"inlineData": {"mimeType": mime, "data": b64}})

    gen_cfg: Dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": build_response_schema(),
        "thinkingConfig": {
            "thinkingLevel": str(thinking_level),
        },
        "mediaResolution": str(media_resolution),
    }
    if max_output_tokens is not None:
        gen_cfg["maxOutputTokens"] = int(max_output_tokens)
    if temperature is not None:
        gen_cfg["temperature"] = float(temperature)

    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": gen_cfg,
    }


def compute_usage_cost_usd(
    model: str,
    usage_metadata: Optional[Dict[str, Any]],
    *,
    batch_discount: bool = False,
    zero_cost_override: bool = False,
) -> Dict[str, Any]:
    """Compute exact USD cost including `thoughtsTokenCount` in output tokens."""
    if not zero_cost_override and model not in MODEL_PRICING_USD_PER_M:
        raise ValueError(f"[FAIL-FAST] Unknown Gemini model pricing: {model}")
    usage = usage_metadata or {}
    prompt_tokens = int(usage.get("promptTokenCount") or 0)
    cand_tokens = int(usage.get("candidatesTokenCount") or 0)
    thought_tokens = int(usage.get("thoughtsTokenCount") or 0)
    billable_output = cand_tokens + thought_tokens
    if zero_cost_override:
        cost_usd = 0.0
    else:
        rates = MODEL_PRICING_USD_PER_M[model]
        mult = 0.5 if batch_discount else 1.0
        cost_usd = (
            prompt_tokens * rates["input"] + billable_output * rates["output"]
        ) * mult / 1_000_000.0
    return {
        "prompt_tokens": prompt_tokens,
        "candidates_tokens": cand_tokens,
        "thoughts_tokens": thought_tokens,
        "billable_output_tokens": billable_output,
        "cost_usd": cost_usd,
    }


def estimate_run_cost(
    targets: Sequence[Dict[str, Any]],
    base_conn: sqlite3.Connection,
    *,
    tier1_model: str = DEFAULT_TIER1_MODEL,
    tier1_thinking: str = DEFAULT_TIER1_THINKING,
    tier1_resolution: str = DEFAULT_TIER1_RESOLUTION,
    tier2_model: Optional[str] = DEFAULT_TIER2_MODEL,
    tier2_thinking: str = DEFAULT_TIER2_THINKING,
    tier2_resolution: str = DEFAULT_TIER2_RESOLUTION,
    escalation_rate: float = 0.15,
    tokens_per_page_medium: int = 560,
    tokens_per_page_high: int = 1120,
    system_tokens: int = 1500,
    output_tokens: int = 360,
    thought_tokens_by_level: Optional[Dict[str, int]] = None,
    max_pages: int = 10,
    batch_mode: bool = False,
    side_specific: bool = False,
    zero_cost_override: bool = False,
) -> Dict[str, Any]:
    """Estimate total pages, tokens (incl. thinking), and USD cost with zero API calls."""
    t_map = thought_tokens_by_level or {
        "minimal": 0,
        "low": 350,
        "medium": 1000,
        "high": 2000,
        "xhigh": 3500,
    }
    tpp1 = tokens_per_page_high if tier1_resolution == "MEDIA_RESOLUTION_HIGH" else tokens_per_page_medium
    tpp2 = tokens_per_page_high if tier2_resolution == "MEDIA_RESOLUTION_HIGH" else tokens_per_page_medium

    total_pages = 0
    full_pages_total = 0
    exceeded_count = 0
    missing_f13_count = 0
    multi_part_skipped = 0
    billable_n = 0
    side_mode_counts: Dict[str, int] = {"full": 0, "inc_only": 0, "exp_only": 0}
    for t in targets:
        sm, _ = determine_side_mode(t.get("db_context"), enable_side_specific=side_specific)
        info = select_summary_pages(base_conn, int(t["report_uid"]), max_pages=max_pages, side_mode=sm)
        if info["form13_missing"]:
            missing_f13_count += 1
        if info["multi_part_pdf"]:
            multi_part_skipped += 1
            continue
        if info["exceeded_max_pages"]:
            exceeded_count += 1
            continue
        billable_n += 1
        side_mode_counts[sm] = side_mode_counts.get(sm, 0) + 1
        total_pages += len(info["page_nos"])
        if side_specific and sm != "full":
            finfo = select_summary_pages(base_conn, int(t["report_uid"]), max_pages=max_pages, side_mode="full")
            full_pages_total += len(finfo["page_nos"])
        else:
            full_pages_total += len(info["page_nos"])

    avg_pages = (total_pages / billable_n) if billable_n else 0.0
    in_tok1 = total_pages * tpp1 + billable_n * system_tokens
    out_tok1 = billable_n * (output_tokens + t_map.get(tier1_thinking, 500))
    c1 = compute_usage_cost_usd(
        tier1_model,
        {
            "promptTokenCount": in_tok1,
            "candidatesTokenCount": billable_n * output_tokens,
            "thoughtsTokenCount": billable_n * t_map.get(tier1_thinking, 500),
        },
        batch_discount=batch_mode,
        zero_cost_override=zero_cost_override,
    )["cost_usd"]

    c2 = 0.0
    in_tok2 = 0
    out_tok2 = 0
    if tier2_model:
        eff_n2 = billable_n * escalation_rate
        # Tier 2 escalates on full summary pages for safety when side-specific was used.
        eff_p2 = full_pages_total * escalation_rate
        in_tok2 = int(round(eff_p2 * tpp2 + eff_n2 * system_tokens))
        th2 = int(round(eff_n2 * t_map.get(tier2_thinking, 1000)))
        ca2 = int(round(eff_n2 * output_tokens))
        out_tok2 = ca2 + th2
        c2 = compute_usage_cost_usd(
            tier2_model,
            {"promptTokenCount": in_tok2, "candidatesTokenCount": ca2, "thoughtsTokenCount": th2},
            batch_discount=batch_mode,
            zero_cost_override=zero_cost_override,
        )["cost_usd"]

    return {
        "target_count": len(targets),
        "billable_target_count": billable_n,
        "multi_part_skipped_count": multi_part_skipped,
        "total_pages": total_pages,
        "full_pages_total": full_pages_total,
        "avg_pages": round(avg_pages, 2),
        "form13_missing_count": missing_f13_count,
        "exceeded_max_pages_count": exceeded_count,
        "batch_mode": bool(batch_mode),
        "side_specific": bool(side_specific),
        "side_mode_counts": side_mode_counts,
        "tier1": {
            "model": tier1_model,
            "thinking_level": tier1_thinking,
            "media_resolution": tier1_resolution,
            "est_input_tokens": in_tok1,
            "est_output_tokens_incl_thinking": out_tok1,
            "est_cost_usd": round(c1, 5),
        },
        "tier2": (
            {
                "model": tier2_model,
                "thinking_level": tier2_thinking,
                "media_resolution": tier2_resolution,
                "assumed_escalation_rate": escalation_rate,
                "est_input_tokens": in_tok2,
                "est_output_tokens_incl_thinking": out_tok2,
                "est_cost_usd": round(c2, 5),
            }
            if tier2_model
            else None
        ),
        "est_total_cost_usd": round(c1 + c2, 5),
    }


def parse_gemini_json_response(resp_json: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Extract parsed JSON dict from Gemini `generateContent` response."""
    candidates = resp_json.get("candidates") or []
    if not candidates:
        return None, "no_candidates"
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought")]
    raw = "".join(texts).strip()
    if not raw:
        return None, "empty_text"
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as e:
        msg = e.msg if isinstance(e, json.JSONDecodeError) else str(e)[:200]
        return None, f"json_decode_error:{msg}"
    if not isinstance(obj, dict):
        return None, "json_not_object"
    return obj, ""


def extract_guard_types(
    guard_errors: Sequence[str],
    explicit_types: Optional[Sequence[str]] = None,
) -> List[str]:
    """Return deduplicated guard type tags, inferring from legacy `guard_errors` strings when omitted."""
    raw: List[str] = []
    if explicit_types:
        raw.extend(str(t) for t in explicit_types if t)
    else:
        for err in guard_errors:
            s = str(err or "")
            if s.startswith("all_zero_guard"):
                raw.append("all_zero")
            elif s.startswith("order_of_magnitude_guard"):
                if "_zero_vs_db_" in s:
                    raw.append("zero_vs_positive_db")
                else:
                    raw.append("magnitude_ratio")
            elif s == "model_status_guard:needs_part2":
                raw.append("model_status_needs_part2")
            elif s == "model_status_guard:unreadable":
                raw.append("model_status_unreadable")
    seen: set[str] = set()
    out: List[str] = []
    for t in raw:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def should_skip_tier2_for_guard(
    status: str,
    guard_errors: Sequence[str],
    guard_types: Optional[Sequence[str]] = None,
) -> bool:
    """Return True when Tier 1 hit `all_zero`, `zero_vs_positive_db`, or `model_status_needs_part2` (skip Tier 2, send to Muse)."""
    if status != "guard_reject":
        return False
    gtypes = extract_guard_types(guard_errors, guard_types)
    return any(t in ("all_zero", "zero_vs_positive_db", "model_status_needs_part2") for t in gtypes)


def can_promote_crosschecked_magnitude(
    tier1_nums: Optional[Dict[str, int]],
    tier2_nums: Optional[Dict[str, int]],
    *,
    tier1_status: str,
    tier2_status: str,
    tier1_guard_errors: Sequence[str],
    tier2_guard_errors: Sequence[str],
    tier1_guard_types: Optional[Sequence[str]] = None,
    tier2_guard_types: Optional[Sequence[str]] = None,
) -> bool:
    """Option-A guard promotion: allow pure `magnitude_ratio` ONLY when independent Tier 1 & 2 match on all 18 fields."""
    if tier1_status != "guard_reject" or tier2_status != "guard_reject":
        return False
    gt1 = set(extract_guard_types(tier1_guard_errors, tier1_guard_types))
    gt2 = set(extract_guard_types(tier2_guard_errors, tier2_guard_types))
    if gt1 != {"magnitude_ratio"} or gt2 != {"magnitude_ratio"}:
        return False
    if not isinstance(tier1_nums, dict) or not isinstance(tier2_nums, dict):
        return False
    if validate_accounting_identities(tier1_nums) or validate_accounting_identities(tier2_nums):
        return False
    for key in ALL_18_KEYS:
        v1 = tier1_nums.get(key)
        v2 = tier2_nums.get(key)
        if not isinstance(v1, int) or isinstance(v1, bool) or not isinstance(v2, int) or isinstance(v2, bool):
            return False
        if int(v1) != int(v2):
            return False
    return True


def evaluate_safety_guards(
    parsed_obj: Optional[Dict[str, Any]],
    db_context: Optional[Dict[str, Any]] = None,
    *,
    side_mode: str = "full",
) -> Dict[str, Any]:
    """Run deterministic 6-identity gate plus `all_zero_guard` and `order_of_magnitude_guard`."""
    if not parsed_obj:
        return {
            "status": "parse_fail",
            "parsed_nums": None,
            "identity_errors": [],
            "guard_errors": ["empty_or_invalid_json"],
            "guard_types": [],
        }

    parsed_nums: Dict[str, int] = {}
    bad_fields: List[str] = []
    for key in ALL_18_KEYS:
        val = parsed_obj.get(key)
        if val is None or isinstance(val, bool) or not isinstance(val, int) or val < 0:
            bad_fields.append(f"{key}={val!r}")
        else:
            parsed_nums[key] = int(val)

    if bad_fields:
        return {
            "status": "parse_fail",
            "parsed_nums": None,
            "identity_errors": [],
            "guard_errors": [f"missing_or_invalid:{','.join(bad_fields)}"],
            "guard_types": [],
        }

    id_errors = validate_accounting_identities(parsed_nums)
    if id_errors:
        return {
            "status": "identity_fail",
            "parsed_nums": parsed_nums,
            "identity_errors": id_errors,
            "guard_errors": [],
            "guard_types": [],
        }

    guard_errors: List[str] = []
    guard_types_raw: List[str] = []
    if parsed_nums["income_total"] == 0 and parsed_nums["expenditure_total"] == 0:
        guard_errors.append("all_zero_guard:income_total==0_and_expenditure_total==0")
        guard_types_raw.append("all_zero")

    model_status = str(parsed_obj.get("status") or "").strip()
    if model_status == "needs_part2" and side_mode != "inc_only":
        guard_errors.append("model_status_guard:needs_part2")
        guard_types_raw.append("model_status_needs_part2")
    elif model_status == "unreadable":
        guard_errors.append("model_status_guard:unreadable")
        guard_types_raw.append("model_status_unreadable")

    if db_context:
        checks = (
            ("income_current_year", int(db_context.get("income_current_year") or 0)),
            ("expenditure_total", int(db_context.get("total_expense") or 0)),
        )
        for ext_key, db_val in checks:
            ext_val = parsed_nums[ext_key]
            if db_val > 0 and ext_val == 0:
                guard_errors.append(f"order_of_magnitude_guard:{ext_key}_zero_vs_db_{db_val}")
                guard_types_raw.append("zero_vs_positive_db")
            elif db_val > 0 and ext_val > 0:
                ratio = max(ext_val / db_val, db_val / ext_val)
                if ratio >= 10.0 and abs(ext_val - db_val) >= 1_000_000:
                    guard_errors.append(
                        f"order_of_magnitude_guard:{ext_key}_ext_{ext_val}_vs_db_{db_val}_ratio_{ratio:.1f}x"
                    )
                    guard_types_raw.append("magnitude_ratio")

    if guard_errors:
        return {
            "status": "guard_reject",
            "parsed_nums": parsed_nums,
            "identity_errors": [],
            "guard_errors": guard_errors,
            "guard_types": extract_guard_types(guard_errors, guard_types_raw),
        }

    return {
        "status": "pass",
        "parsed_nums": parsed_nums,
        "identity_errors": [],
        "guard_errors": [],
        "guard_types": [],
    }


def call_gemini_generate_content(
    api_key: str,
    model: str,
    payload: Dict[str, Any],
    *,
    client: Optional[Any] = None,
    timeout_sec: float = 120.0,
    max_retries: int = 4,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    """Call Gemini REST `generateContent` with exponential backoff on 429/5xx only."""
    import httpx

    url = GEMINI_GENERATE_ENDPOINT_TMPL.format(model=model)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    try:
        for attempt in range(max_retries + 1):
            t0 = time.time()
            try:
                resp = sess.post(url, headers=headers, json=payload, timeout=timeout_sec)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if attempt >= max_retries:
                    raise RuntimeError(f"Gemini transport error after {max_retries + 1} attempts: {e}") from e
                sleep_fn((2 ** attempt) + random.uniform(0.1, 0.6))
                continue

            latency = time.time() - t0
            if resp.status_code in (401, 403):
                raise RuntimeError(f"[FAIL-FAST] Gemini auth error HTTP {resp.status_code}: {resp.text[:300]}")
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt >= max_retries:
                    raise RuntimeError(f"Gemini HTTP {resp.status_code} after retries: {resp.text[:300]}")
                sleep_fn((2 ** attempt) + random.uniform(0.2, 0.8))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:400]}")
            data = resp.json()
            data["_latency_sec"] = round(latency, 3)
            return data
        raise RuntimeError("Unexpected retry exit")
    finally:
        if owns_client:
            sess.close()


def verify_single_report(
    *,
    report_meta: Dict[str, Any],
    images_b64: Sequence[Tuple[Any, ...]],
    api_key: str,
    tier1_cfg: Dict[str, Any],
    tier2_cfg: Optional[Dict[str, Any]] = None,
    temperature: Optional[float] = None,
    prefecture_hint: str = "",
    omitted_forms: Sequence[str] = (),
    side_mode: str = "full",
    db_known_fields: Optional[Dict[str, int]] = None,
    full_images_b64: Optional[Sequence[Tuple[Any, ...]]] = None,
    full_images_loader: Optional[Callable[[], Sequence[Tuple[Any, ...]]]] = None,
    tier2_images_loader: Optional[Callable[[], Sequence[Tuple[Any, ...]]]] = None,
    crosscheck_promote_magnitude: bool = True,
    client: Optional[Any] = None,
    call_fn: Callable[..., Dict[str, Any]] = call_gemini_generate_content,
) -> Dict[str, Any]:
    """Run Tier 1 -> 6-identity+safety gate -> direct Tier 2 escalation (NO shortfall hint)."""
    uid = int(report_meta["report_uid"])
    attempts: List[Dict[str, Any]] = []
    total_cost = 0.0
    tiers: List[Tuple[str, Dict[str, Any]]] = [("tier1", tier1_cfg)]
    if tier2_cfg is not None:
        tiers.append(("tier2", tier2_cfg))

    final_verdict: Dict[str, Any] = {
        "status": "parse_fail",
        "parsed_nums": None,
        "identity_errors": [],
        "guard_errors": ["no_attempt"],
        "guard_types": [],
    }
    final_tier = ""
    final_model = ""
    final_obj: Optional[Dict[str, Any]] = None
    used_images: Sequence[Tuple[Any, ...]] = images_b64
    guard_promoted = False
    tier1_verdict: Optional[Dict[str, Any]] = None

    for tier_name, cfg in tiers:
        model = str(cfg["model"])
        thinking = str(cfg["thinking_level"])
        resolution = str(cfg["media_resolution"])
        if tier_name == "tier2" and tier2_images_loader is not None:
            cur_images = tier2_images_loader()
            cur_side_mode = "full"
            cur_known = None
        elif tier_name == "tier2" and side_mode != "full":
            if full_images_b64 is not None:
                cur_images = full_images_b64
                cur_side_mode = "full"
                cur_known = None
            elif full_images_loader is not None:
                cur_images = full_images_loader()
                cur_side_mode = "full"
                cur_known = None
            else:
                cur_images = images_b64
                cur_side_mode = side_mode
                cur_known = db_known_fields
        else:
            cur_images = images_b64
            cur_side_mode = side_mode if tier_name == "tier1" else "full"
            cur_known = db_known_fields if tier_name == "tier1" else None

        payload = build_gemini_request_payload(
            cur_images,
            thinking_level=thinking,
            media_resolution=resolution,
            temperature=temperature,
            prefecture_hint=prefecture_hint,
            omitted_forms=(omitted_forms if cur_side_mode != "exp_only" else ()),
            side_mode=cur_side_mode,
        )
        resp = call_fn(api_key, model, payload, client=client)
        billing_mode = str(resp.get("_billing_mode") or "")
        is_cli_oauth = billing_mode == "cli_oauth"
        usage_cost = compute_usage_cost_usd(
            model,
            resp.get("usageMetadata"),
            zero_cost_override=is_cli_oauth,
        )
        parsed_obj, parse_err = parse_gemini_json_response(resp)
        if parse_err:
            verdict = {
                "status": "parse_fail",
                "parsed_nums": None,
                "identity_errors": [],
                "guard_errors": [parse_err],
                "guard_types": [],
            }
        else:
            merged_obj = merge_side_specific_fields(parsed_obj, cur_known, side_mode=cur_side_mode)
            verdict = evaluate_safety_guards(
                merged_obj, report_meta.get("db_context"), side_mode=cur_side_mode
            )

        total_cost += usage_cost["cost_usd"]
        attempts.append({
            "tier": tier_name,
            "backend": ("cli" if billing_mode.startswith("cli") else "api"),
            "model": model,
            "thinking_level": thinking,
            "media_resolution": resolution,
            "side_mode": cur_side_mode,
            "page_nos": [int(item[0]) for item in cur_images],
            "status": verdict["status"],
            "identity_errors": verdict["identity_errors"],
            "guard_errors": verdict["guard_errors"],
            "guard_types": verdict.get("guard_types", []),
            "latency_sec": resp.get("_latency_sec", 0.0),
            "form_layout": (parsed_obj or {}).get("form_layout", ""),
            "model_status": str((parsed_obj or {}).get("status") or ""),
            "source_pages": (parsed_obj or {}).get("source_pages"),
            "source_error_note": str((parsed_obj or {}).get("source_error_note") or ""),
            "confidence_notes": str((parsed_obj or {}).get("confidence_notes") or ""),
            **usage_cost,
        })
        final_verdict = verdict
        final_tier = tier_name
        final_model = model
        final_obj = parsed_obj
        used_images = cur_images

        if verdict["status"] == "pass":
            break
        if tier_name == "tier1":
            tier1_verdict = verdict
            if should_skip_tier2_for_guard(
                verdict["status"],
                verdict["guard_errors"],
                verdict.get("guard_types"),
            ):
                break
        elif (
            tier_name == "tier2"
            and crosscheck_promote_magnitude
            and tier1_verdict is not None
            and can_promote_crosschecked_magnitude(
                tier1_verdict.get("parsed_nums"),
                verdict.get("parsed_nums"),
                tier1_status=str(tier1_verdict.get("status") or ""),
                tier2_status=str(verdict.get("status") or ""),
                tier1_guard_errors=tier1_verdict.get("guard_errors") or (),
                tier2_guard_errors=verdict.get("guard_errors") or (),
                tier1_guard_types=tier1_verdict.get("guard_types"),
                tier2_guard_types=verdict.get("guard_types"),
            )
        ):
            final_verdict = {
                **verdict,
                "status": "pass",
                "guard_errors": [],
                "guard_types": verdict.get("guard_types", []),
            }
            guard_promoted = True

    return {
        "report_uid": uid,
        "org_unique_entity_id": str(report_meta.get("org_unique_entity_id") or ""),
        "source_pdf_name": str(report_meta.get("source_pdf_name") or ""),
        "canonical_name": str(report_meta.get("canonical_name") or ""),
        "page_nos": [int(item[0]) for item in used_images],
        "final_status": final_verdict["status"],
        "final_tier": final_tier,
        "final_model": final_model,
        "parsed_nums": final_verdict["parsed_nums"],
        "identity_errors": final_verdict["identity_errors"],
        "guard_errors": final_verdict["guard_errors"],
        "guard_types": final_verdict.get("guard_types", []),
        "guard_promoted": guard_promoted,
        "form_layout": str((final_obj or {}).get("form_layout") or ""),
        "model_status": str((final_obj or {}).get("status") or ""),
        "source_pages": (final_obj or {}).get("source_pages"),
        "org_name_detected": str((final_obj or {}).get("org_name_detected") or ""),
        "source_error_note": str((final_obj or {}).get("source_error_note") or ""),
        "confidence_notes": str((final_obj or {}).get("confidence_notes") or ""),
        "total_cost_usd": round(total_cost, 6),
        "attempts": attempts,
        "verified_at": utc_now_iso(),
    }


def build_batch_jsonl_file(
    entries: Sequence[Dict[str, Any]],
    output_path: Path,
) -> Dict[str, Any]:
    """Atomically write Gemini Batch API JSONL (`{"key": ..., "request": ...}`)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_suffix(".jsonl.tmp")
    line_count = 0
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for entry in entries:
            row = {"key": str(entry["key"]), "request": entry["request"]}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            line_count += 1
    safe_replace(tmp, output_path)
    return {
        "path": str(output_path),
        "line_count": line_count,
        "size_bytes": output_path.stat().st_size,
    }


def upload_file_resumable(
    api_key: str,
    file_path: Path,
    *,
    display_name: str,
    mime_type: str = "application/jsonl",
    client: Optional[Any] = None,
    timeout_sec: float = 300.0,
) -> str:
    """Upload a JSONL file to Gemini Files API via 2-step resumable upload."""
    import httpx

    raw_bytes = file_path.read_bytes()
    num_bytes = len(raw_bytes)
    start_headers = {
        "x-goog-api-key": api_key,
        "X-Goog-Upload-Protocol": "resumable",
        "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(num_bytes),
        "X-Goog-Upload-Header-Content-Type": mime_type,
        "Content-Type": "application/json",
    }
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    try:
        r_start = sess.post(
            GEMINI_FILES_UPLOAD_ENDPOINT,
            headers=start_headers,
            json={"file": {"display_name": display_name}},
            timeout=timeout_sec,
        )
        if r_start.status_code in (401, 402, 403):
            raise BillingOrAuthStop(f"Files upload start HTTP {r_start.status_code}: {r_start.text[:300]}")
        if r_start.status_code >= 400:
            raise RuntimeError(f"Files upload start HTTP {r_start.status_code}: {r_start.text[:400]}")

        upload_url = ""
        for hk, hv in r_start.headers.items():
            if hk.lower() == "x-goog-upload-url":
                upload_url = str(hv).strip()
                break
        if not upload_url:
            raise RuntimeError("Files upload start missing x-goog-upload-url header")

        put_headers = {
            "x-goog-api-key": api_key,
            "Content-Length": str(num_bytes),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
            "Content-Type": mime_type,
        }
        r_put = sess.post(upload_url, headers=put_headers, content=raw_bytes, timeout=timeout_sec)
        if r_put.status_code in (401, 402, 403):
            raise BillingOrAuthStop(f"Files upload finalize HTTP {r_put.status_code}: {r_put.text[:300]}")
        if r_put.status_code >= 400:
            raise RuntimeError(f"Files upload finalize HTTP {r_put.status_code}: {r_put.text[:400]}")

        meta = r_put.json()
        file_name = str((meta.get("file") or {}).get("name") or meta.get("name") or "").strip()
        if not file_name:
            raise RuntimeError(f"Files upload response missing file.name: {str(meta)[:300]}")
        return file_name
    finally:
        if owns_client:
            sess.close()


def create_batch_job(
    api_key: str,
    model: str,
    input_file_name: str,
    *,
    display_name: str,
    client: Optional[Any] = None,
    timeout_sec: float = 120.0,
) -> Dict[str, Any]:
    """Create a Gemini Batch API job via `:batchGenerateContent`."""
    import httpx

    url = GEMINI_BATCH_CREATE_ENDPOINT_TMPL.format(model=model)
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    body = {
        "batch": {
            "displayName": display_name,
            "inputConfig": {
                "fileName": input_file_name,
            },
        }
    }
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    try:
        resp = sess.post(url, headers=headers, json=body, timeout=timeout_sec)
        if resp.status_code in (401, 402, 403):
            raise BillingOrAuthStop(f"Batch create HTTP {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400:
            raise RuntimeError(f"Batch create HTTP {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        if not data.get("name"):
            raise RuntimeError(f"Batch create response missing name: {str(data)[:400]}")
        return data
    finally:
        if owns_client:
            sess.close()


def extract_batch_state(job_status: Dict[str, Any]) -> str:
    """Extract normalized `JOB_STATE_*` string from batch status JSON."""
    meta = job_status.get("metadata")
    if isinstance(meta, dict) and meta.get("state"):
        return str(meta["state"])
    return str(job_status.get("state") or "")


def poll_batch_job(
    api_key: str,
    batch_name: str,
    *,
    client: Optional[Any] = None,
    poll_interval_sec: float = 15.0,
    max_poll_interval_sec: float = 30.0,
    timeout_sec: float = 7200.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    now_fn: Callable[[], float] = time.monotonic,
    on_poll: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Poll `GET /v1beta/{batch_name}` until terminal state or timeout."""
    import httpx

    url = GEMINI_BATCH_GET_ENDPOINT_TMPL.format(batch_name=batch_name.lstrip("/"))
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    owns_client = client is None
    sess = client or httpx.Client(timeout=60.0)
    t_start = now_fn()
    cur_interval = max(0.0, float(poll_interval_sec))
    consecutive_errors = 0
    try:
        while True:
            try:
                resp = sess.get(url, headers=headers, timeout=60.0)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                consecutive_errors += 1
                if consecutive_errors >= 10:
                    raise RuntimeError(f"Batch poll transport error after 10 retries: {e}") from e
                sleep_fn(min(max_poll_interval_sec, max(1.0, cur_interval)))
                continue

            if resp.status_code in (401, 402, 403):
                raise BillingOrAuthStop(f"Batch poll HTTP {resp.status_code}: {resp.text[:300]}")
            if resp.status_code == 429 or resp.status_code >= 500:
                consecutive_errors += 1
                if consecutive_errors >= 10:
                    raise RuntimeError(f"Batch poll HTTP {resp.status_code} after 10 retries: {resp.text[:300]}")
                sleep_fn(min(max_poll_interval_sec, max(1.0, cur_interval)))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Batch poll HTTP {resp.status_code}: {resp.text[:400]}")

            consecutive_errors = 0
            data = resp.json()
            state = extract_batch_state(data)
            if on_poll is not None:
                on_poll(data)
            if state in BATCH_TERMINAL_STATES or data.get("done") is True:
                return data
            if now_fn() - t_start >= timeout_sec:
                raise TimeoutError(f"Batch job {batch_name} timed out after {timeout_sec:.0f}s (last state={state})")
            sleep_fn(cur_interval)
            cur_interval = min(max_poll_interval_sec, cur_interval * 1.2 if cur_interval > 0 else 0.0)
    finally:
        if owns_client:
            sess.close()


def download_batch_results(
    api_key: str,
    job_status: Dict[str, Any],
    *,
    output_path: Optional[Path] = None,
    client: Optional[Any] = None,
    timeout_sec: float = 300.0,
) -> List[Dict[str, Any]]:
    """Download and parse JSONL output rows (or inline responses) from a completed batch job."""
    import httpx

    resp_block = job_status.get("response") or {}
    inlined = (resp_block.get("inlinedResponses") or {}).get("inlinedResponses")
    if isinstance(inlined, list) and inlined:
        rows: List[Dict[str, Any]] = []
        for item in inlined:
            if isinstance(item, dict):
                if "metadata" in item and isinstance(item["metadata"], dict) and "key" not in item:
                    item = {"key": item["metadata"].get("key", ""), **item}
                rows.append(item)
        return rows

    dest_block = job_status.get("dest") or {}
    meta_output = (job_status.get("metadata") or {}).get("output") or {}
    responses_file = str(
        resp_block.get("responsesFile")
        or dest_block.get("fileName")
        or meta_output.get("responsesFile")
        or ""
    ).strip()
    if not responses_file:
        raise RuntimeError(f"Batch job succeeded but no responsesFile found: {str(job_status)[:500]}")

    url = GEMINI_FILES_DOWNLOAD_ENDPOINT_TMPL.format(file_name=responses_file.lstrip("/"))
    headers = {"x-goog-api-key": api_key}
    owns_client = client is None
    sess = client or httpx.Client(timeout=timeout_sec)
    try:
        r = sess.get(url, headers=headers, timeout=timeout_sec)
        if r.status_code in (401, 402, 403):
            raise BillingOrAuthStop(f"Batch download HTTP {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise RuntimeError(f"Batch download HTTP {r.status_code}: {r.text[:400]}")
        text = r.text
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = output_path.with_suffix(".jsonl.tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            safe_replace(tmp, output_path)
        parsed: List[Dict[str, Any]] = []
        for ln in text.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            obj = json.loads(ln)
            if isinstance(obj, dict):
                parsed.append(obj)
        return parsed
    finally:
        if owns_client:
            sess.close()


def evaluate_batch_output_rows(
    raw_rows: Sequence[Dict[str, Any]],
    meta_by_key: Dict[str, Dict[str, Any]],
    *,
    model: str,
    tier_name: str,
    thinking_level: str,
    media_resolution: str,
    prior_records_by_uid: Optional[Dict[int, Dict[str, Any]]] = None,
    crosscheck_promote_magnitude: bool = True,
) -> Dict[int, Dict[str, Any]]:
    """Evaluate Gemini Batch API output lines with 50% batch discount and safety guards."""
    out: Dict[int, Dict[str, Any]] = {}
    seen_keys: set[str] = set()
    now_iso = utc_now_iso()

    for row in raw_rows:
        key = str(row.get("key") or "").strip()
        if not key or key not in meta_by_key:
            continue
        seen_keys.add(key)
        meta = meta_by_key[key]
        uid = int(meta["report_uid"])
        report_meta = meta.get("report_meta") or meta
        side_mode = str(meta.get("side_mode") or "full")
        db_known = meta.get("db_known_fields")
        page_nos = list(meta.get("page_nos") or [])

        err_block = row.get("error") or row.get("status")
        if err_block and "response" not in row:
            err_msg = str(err_block.get("message") if isinstance(err_block, dict) else err_block)[:300]
            verdict = {
                "status": "parse_fail",
                "parsed_nums": None,
                "identity_errors": [],
                "guard_errors": [f"batch_row_error:{err_msg}"],
                "guard_types": [],
            }
            usage_cost = compute_usage_cost_usd(model, None, batch_discount=True)
            parsed_obj = None
        else:
            resp_json = row.get("response") or {}
            usage_cost = compute_usage_cost_usd(model, resp_json.get("usageMetadata"), batch_discount=True)
            parsed_obj, parse_err = parse_gemini_json_response(resp_json)
            if parse_err:
                verdict = {
                    "status": "parse_fail",
                    "parsed_nums": None,
                    "identity_errors": [],
                    "guard_errors": [parse_err],
                    "guard_types": [],
                }
            else:
                merged_obj = merge_side_specific_fields(parsed_obj, db_known, side_mode=side_mode)
                verdict = evaluate_safety_guards(
                    merged_obj, report_meta.get("db_context"), side_mode=side_mode
                )

        attempt = {
            "tier": tier_name,
            "model": model,
            "thinking_level": thinking_level,
            "media_resolution": media_resolution,
            "side_mode": side_mode,
            "page_nos": page_nos,
            "batch_mode": True,
            "status": verdict["status"],
            "identity_errors": verdict["identity_errors"],
            "guard_errors": verdict["guard_errors"],
            "guard_types": verdict.get("guard_types", []),
            "latency_sec": 0.0,
            "form_layout": (parsed_obj or {}).get("form_layout", ""),
            "model_status": str((parsed_obj or {}).get("status") or ""),
            "source_pages": (parsed_obj or {}).get("source_pages"),
            "source_error_note": str((parsed_obj or {}).get("source_error_note") or ""),
            "confidence_notes": str((parsed_obj or {}).get("confidence_notes") or ""),
            **usage_cost,
        }
        prior = (prior_records_by_uid or {}).get(uid)
        prior_attempts = list(prior.get("attempts") or []) if prior else []
        prior_cost = float(prior.get("total_cost_usd") or 0.0) if prior else 0.0

        final_status = verdict["status"]
        final_guard_errors = list(verdict["guard_errors"])
        final_guard_types = list(verdict.get("guard_types", []))
        guard_promoted = False
        if (
            tier_name == "tier2"
            and crosscheck_promote_magnitude
            and prior is not None
            and can_promote_crosschecked_magnitude(
                prior.get("parsed_nums"),
                verdict.get("parsed_nums"),
                tier1_status=str(prior.get("final_status") or ""),
                tier2_status=str(verdict.get("status") or ""),
                tier1_guard_errors=prior.get("guard_errors") or (),
                tier2_guard_errors=verdict.get("guard_errors") or (),
                tier1_guard_types=prior.get("guard_types"),
                tier2_guard_types=verdict.get("guard_types"),
            )
        ):
            final_status = "pass"
            final_guard_errors = []
            guard_promoted = True

        out[uid] = {
            "report_uid": uid,
            "org_unique_entity_id": str(report_meta.get("org_unique_entity_id") or ""),
            "source_pdf_name": str(report_meta.get("source_pdf_name") or ""),
            "canonical_name": str(report_meta.get("canonical_name") or ""),
            "page_nos": page_nos,
            "final_status": final_status,
            "final_tier": tier_name,
            "final_model": model,
            "parsed_nums": verdict["parsed_nums"],
            "identity_errors": verdict["identity_errors"],
            "guard_errors": final_guard_errors,
            "guard_types": final_guard_types,
            "guard_promoted": guard_promoted,
            "form_layout": str((parsed_obj or {}).get("form_layout") or ""),
            "model_status": str((parsed_obj or {}).get("status") or ""),
            "source_pages": (parsed_obj or {}).get("source_pages"),
            "org_name_detected": str((parsed_obj or {}).get("org_name_detected") or ""),
            "source_error_note": str((parsed_obj or {}).get("source_error_note") or ""),
            "confidence_notes": str((parsed_obj or {}).get("confidence_notes") or ""),
            "total_cost_usd": round(prior_cost + float(usage_cost["cost_usd"]), 6),
            "attempts": prior_attempts + [attempt],
            "verified_at": now_iso,
        }

    # Any submitted key missing from output JSONL is marked parse_fail so it's never silently dropped.
    for key, meta in meta_by_key.items():
        if key in seen_keys:
            continue
        uid = int(meta["report_uid"])
        report_meta = meta.get("report_meta") or meta
        prior = (prior_records_by_uid or {}).get(uid)
        prior_attempts = list(prior.get("attempts") or []) if prior else []
        prior_cost = float(prior.get("total_cost_usd") or 0.0) if prior else 0.0
        out[uid] = {
            "report_uid": uid,
            "org_unique_entity_id": str(report_meta.get("org_unique_entity_id") or ""),
            "source_pdf_name": str(report_meta.get("source_pdf_name") or ""),
            "canonical_name": str(report_meta.get("canonical_name") or ""),
            "page_nos": list(meta.get("page_nos") or []),
            "final_status": "parse_fail",
            "final_tier": tier_name,
            "final_model": model,
            "parsed_nums": None,
            "identity_errors": [],
            "guard_errors": ["missing_from_batch_output"],
            "form_layout": "",
            "model_status": "",
            "source_pages": None,
            "org_name_detected": "",
            "source_error_note": "",
            "confidence_notes": "",
            "total_cost_usd": round(prior_cost, 6),
            "attempts": prior_attempts + [{
                "tier": tier_name,
                "model": model,
                "thinking_level": thinking_level,
                "media_resolution": media_resolution,
                "side_mode": str(meta.get("side_mode") or "full"),
                "page_nos": list(meta.get("page_nos") or []),
                "batch_mode": True,
                "status": "parse_fail",
                "identity_errors": [],
                "guard_errors": ["missing_from_batch_output"],
                "latency_sec": 0.0,
                "model_status": "",
                "source_pages": None,
                "prompt_tokens": 0,
                "candidates_tokens": 0,
                "thoughts_tokens": 0,
                "billable_output_tokens": 0,
                "cost_usd": 0.0,
            }],
            "verified_at": now_iso,
        }
    return out


def apply_passed_to_verified_json(
    passed_records: Sequence[Dict[str, Any]],
    verified_json_path: Path,
) -> int:
    """Atomically write passed & guard-clean records into `R7_verified.json`."""
    verified_data: Dict[str, Any] = {}
    if verified_json_path.exists():
        verified_data = json.loads(verified_json_path.read_text(encoding="utf-8"))

    today_str = datetime.now(JST).strftime("%Y-%m-%d")
    applied = 0
    for rec in passed_records:
        if rec.get("final_status") != "pass":
            continue
        pdf_name = str(rec.get("source_pdf_name") or "").strip()
        nums = rec.get("parsed_nums")
        if not pdf_name or not isinstance(nums, dict):
            continue
        if validate_accounting_identities(nums):
            continue
        entry: Dict[str, Any] = {
            "report_uid": int(rec["report_uid"]),
            "name": str(rec.get("canonical_name") or rec.get("org_name_detected") or ""),
        }
        for key in ALL_18_KEYS:
            entry[key] = int(nums[key])
        note = f"Gemini API ({rec.get('final_model')}) 読取確定・1円完全一致 ({today_str})"
        if rec.get("guard_promoted"):
            note = f"{note} / 2段階独立一致昇格(magnitude_ratio)"
        src_err = str(rec.get("source_error_note") or "").strip()
        if src_err:
            note = f"{note} / 原本注記: {src_err}"
        entry["note"] = note
        verified_data[pdf_name] = entry
        applied += 1

    if applied > 0:
        tmp = verified_json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(verified_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        safe_replace(tmp, verified_json_path)
    return applied


def stratified_select_pilot_targets(
    verified_json_path: Path,
    public_conn: sqlite3.Connection,
    base_conn: sqlite3.Connection,
    *,
    n: int = 30,
) -> List[Dict[str, Any]]:
    """Select diverse ground-truth reports from `R7_verified.json` for model benchmarking."""
    ver_data = json.loads(verified_json_path.read_text(encoding="utf-8"))
    by_uid: Dict[int, Dict[str, Any]] = {}
    for pdf_name, entry in ver_data.items():
        if not isinstance(entry, dict) or not str(entry.get("report_uid", "")).isdigit():
            continue
        uid = int(entry["report_uid"])
        if any(entry.get(k) is None for k in ALL_18_KEYS):
            continue
        r = public_conn.execute(
            "SELECT r.org_unique_entity_id, r.source_pdf_name, e.canonical_name, e.prefecture, "
            "r.income_current_year, r.total_expense, o.org_category "
            "FROM reports r "
            "JOIN entities e ON e.unique_entity_id = r.org_unique_entity_id "
            "JOIN organizations o ON o.unique_entity_id = r.org_unique_entity_id "
            "WHERE r.report_uid = ?",
            (uid,),
        ).fetchone()
        if r is None:
            continue
        pinfo = select_summary_pages(base_conn, uid)
        if not pinfo["file_path"] or not Path(pinfo["file_path"]).is_file() or pinfo["exceeded_max_pages"]:
            continue
        has_multipage_56 = (
            len(_distinct_pages(base_conn, "form_05_grant_income", uid)) >= 2
            or len(_distinct_pages(base_conn, "form_06_other_income", uid)) >= 2
        )
        truth = {k: int(entry[k]) for k in ALL_18_KEYS}
        by_uid[uid] = {
            "report_uid": uid,
            "org_unique_entity_id": str(r[0] or ""),
            "source_pdf_name": str(r[1] or pdf_name),
            "canonical_name": str(r[2] or entry.get("name") or ""),
            "prefecture": str(r[3] or ""),
            "org_category": str(r[6] or ""),
            "has_multipage_56": has_multipage_56,
            "form13_missing": bool(pinfo["form13_missing"]),
            "db_context": {
                "income_current_year": int(r[4] or 0),
                "total_expense": int(r[5] or 0),
            },
            "truth": truth,
        }

    all_items = sorted(by_uid.values(), key=lambda x: x["report_uid"])
    buckets: List[List[Dict[str, Any]]] = [
        [x for x in all_items if "東京都" in x["source_pdf_name"] or x["prefecture"] == "東京都"],
        [x for x in all_items if "総務省" in x["source_pdf_name"]],
        [x for x in all_items if x["has_multipage_56"]],
        [x for x in all_items if x["form13_missing"]],
        [x for x in all_items if "東京都" not in x["source_pdf_name"] and "総務省" not in x["source_pdf_name"]],
    ]
    quotas = [max(1, n // 5)] * 5
    selected: List[Dict[str, Any]] = []
    seen: set[int] = set()
    for b, q in zip(buckets, quotas):
        for item in b:
            if len(selected) >= n:
                break
            if item["report_uid"] in seen:
                continue
            selected.append(item)
            seen.add(item["report_uid"])
            q -= 1
            if q <= 0:
                break
    for item in all_items:
        if len(selected) >= n:
            break
        if item["report_uid"] not in seen:
            selected.append(item)
            seen.add(item["report_uid"])
    return selected[:n]


def compare_record_against_truth(
    parsed_nums: Optional[Dict[str, int]],
    truth_nums: Dict[str, int],
) -> Dict[str, Any]:
    """Cell-by-cell audit with explicit `U/V` and `K/L/M` swap detection."""
    if not parsed_nums:
        return {"exact_all18": False, "mismatch_keys": list(ALL_18_KEYS), "uv_swap": False, "klm_swap": False}
    mismatch = [k for k in ALL_18_KEYS if int(parsed_nums.get(k, -1)) != int(truth_nums[k])]
    uv_swap = (
        parsed_nums["ordinary_expense_total"] == truth_nums["political_expense_total"]
        and parsed_nums["political_expense_total"] == truth_nums["ordinary_expense_total"]
        and truth_nums["ordinary_expense_total"] != truth_nums["political_expense_total"]
    )
    p_klm = sorted([parsed_nums["donation_individual"], parsed_nums["donation_corp"], parsed_nums["donation_political_org"]])
    t_klm = sorted([truth_nums["donation_individual"], truth_nums["donation_corp"], truth_nums["donation_political_org"]])
    klm_keys = ("donation_individual", "donation_corp", "donation_political_org")
    klm_swap = (p_klm == t_klm) and any(parsed_nums[k] != truth_nums[k] for k in klm_keys)
    return {
        "exact_all18": len(mismatch) == 0,
        "mismatch_keys": mismatch,
        "uv_swap": uv_swap,
        "klm_swap": klm_swap,
    }


def summarize_pilot_results(
    config_key: str,
    cfg: Dict[str, str],
    records: Sequence[Dict[str, Any]],
    truth_by_uid: Dict[int, Dict[str, int]],
) -> Dict[str, Any]:
    """Aggregate accuracy, silent false-positives, swaps, tokens, and costs for one config."""
    n = len(records)
    passed = 0
    exact_on_passed = 0
    silent_mismatch = 0
    uv_swaps = 0
    klm_swaps = 0
    sum_prompt = 0
    sum_cand = 0
    sum_thought = 0
    sum_cost = 0.0
    for r in records:
        uid = int(r["report_uid"])
        truth = truth_by_uid[uid]
        att = (r.get("attempts") or [{}])[0]
        sum_prompt += int(att.get("prompt_tokens") or 0)
        sum_cand += int(att.get("candidates_tokens") or 0)
        sum_thought += int(att.get("thoughts_tokens") or 0)
        sum_cost += float(r.get("total_cost_usd") or 0.0)
        if r.get("final_status") == "pass":
            passed += 1
            cmp = compare_record_against_truth(r.get("parsed_nums"), truth)
            if cmp["exact_all18"]:
                exact_on_passed += 1
            else:
                silent_mismatch += 1
            if cmp["uv_swap"]:
                uv_swaps += 1
            if cmp["klm_swap"]:
                klm_swaps += 1
    return {
        "config": config_key,
        "label": cfg.get("label", config_key),
        "model": cfg["model"],
        "thinking_level": cfg["thinking_level"],
        "media_resolution": cfg["media_resolution"],
        "total": n,
        "passed": passed,
        "pass_rate": round(passed / n, 4) if n else 0.0,
        "exact_all18_on_passed": exact_on_passed,
        "silent_mismatch_count": silent_mismatch,
        "uv_swap_count": uv_swaps,
        "klm_swap_count": klm_swaps,
        "avg_prompt_tokens": round(sum_prompt / n, 1) if n else 0.0,
        "avg_cand_tokens": round(sum_cand / n, 1) if n else 0.0,
        "avg_thoughts_tokens": round(sum_thought / n, 1) if n else 0.0,
        "avg_cost_usd": round(sum_cost / n, 6) if n else 0.0,
        "total_cost_usd": round(sum_cost, 6),
    }
