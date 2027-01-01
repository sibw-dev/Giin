# -*- coding: utf-8 -*-
"""Gemini CLI (`@google/gemini-cli`) ヘッドレス実行アダプタ。

既存の `pipeline/gemini_summary_verifier.py` の `verify_single_report(..., call_fn=...)`
注入点にそのまま接続し、Google アカウント OAuth 枠を使って PDF 総括表目視検算を
行うための変換層（API キー課金の暗黙フォールバックを既定で遮断）。

設計上の主な不変条件:
- 既定では `GEMINI_API_KEY` / `GOOGLE_API_KEY` / `GOOGLE_GENAI_USE_VERTEXAI` を
  サブプロセス環境変数から物理削除し、従量課金ルートへの誤フォールバックを防止する。
- Windows の `cmd.exe` 引数長上限・改行ハングを避けるため、プロンプト全文は必ず
  UTF-8 `stdin` 経由で渡し、`-p` には短い ASCII 指示のみを渡す。
- `inlineData` 画像は一時ディレクトリへデコード出力して `@<filename>` 参照で渡し、
  `finally` で Windows NTFS 属性/ロックリトライ付きで確実に削除する。
- `429` / `RESOURCE_EXHAUSTED` / `401` / `403` / 認証未設定（exit code 41）等は
  リトライせず即座に `BillingOrAuthStop` を送出する。
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .gemini_summary_verifier import BillingOrAuthStop, build_response_schema

CLI_DEFAULT_MODEL_SENTINEL = "gemini-cli-default"
_SHORT_TRIGGER_PROMPT = "Follow the prompt from stdin and output ONLY a single valid JSON object."

_STRIPPED_BILLING_ENV_KEYS: Tuple[str, ...] = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_GENAI_USE_VERTEXAI",
)

_PAGE_MARKER_RE = re.compile(r"\[ページ\s*p\.(\d+)\]")
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)

_QUOTA_AUTH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b429\b"),
    re.compile(r"RESOURCE_EXHAUSTED", re.IGNORECASE),
    re.compile(r"rateLimitExceeded", re.IGNORECASE),
    re.compile(r"Too Many Requests", re.IGNORECASE),
    re.compile(r"quota\s*(?:exceeded|exhausted|limit)", re.IGNORECASE),
    re.compile(r"\b401\b"),
    re.compile(r"\b403\b"),
    re.compile(r"UNAUTHENTICATED", re.IGNORECASE),
    re.compile(r"PERMISSION_DENIED", re.IGNORECASE),
    re.compile(r"Login required", re.IGNORECASE),
    re.compile(r"Please login", re.IGNORECASE),
    re.compile(r"Please set an Auth method", re.IGNORECASE),
    re.compile(r"GOOGLE_GENAI_USE_GCA", re.IGNORECASE),
    re.compile(r"authentication\s*(?:failed|required|error)", re.IGNORECASE),
    re.compile(r"API key not valid", re.IGNORECASE),
)

_AUTH_QUOTA_EXIT_CODES: Dict[int, str] = {
    41: "cli_auth_not_configured",
    53: "cli_turn_or_quota_limit_exceeded",
}


def resolve_gemini_cli_bin(explicit_bin: str = "") -> str:
    """Resolve `gemini` CLI executable path (Fail-Fast if not installed)."""
    raw = str(explicit_bin or "").strip()
    if raw:
        candidate = Path(raw)
        if candidate.is_file():
            return str(candidate.resolve())
        found = shutil.which(raw)
        if found:
            return str(Path(found).resolve())
        raise RuntimeError(f"[FAIL-FAST] Specified Gemini CLI binary not found: {raw}")

    candidates: Tuple[str, ...] = ("gemini.cmd", "gemini") if os.name == "nt" else ("gemini",)
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found

    if os.name == "nt":
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            fallback = Path(appdata) / "npm" / "gemini.cmd"
            if fallback.is_file():
                return str(fallback.resolve())

    raise RuntimeError(
        "[FAIL-FAST] Gemini CLI binary not found. Install via: npm install -g @google/gemini-cli"
    )


def sanitize_cli_env(
    base_env: Optional[Mapping[str, str]] = None,
    *,
    allow_api_key: bool = False,
) -> Dict[str, str]:
    """Copy env and strip paid API billing variables unless explicitly allowed."""
    env = dict(os.environ if base_env is None else base_env)
    if not allow_api_key:
        for key in _STRIPPED_BILLING_ENV_KEYS:
            env.pop(key, None)
    env["NO_COLOR"] = "1"
    return env


def _mime_to_ext(mime_type: str) -> str:
    norm = str(mime_type or "").lower().strip()
    if "png" in norm:
        return ".png"
    if "webp" in norm:
        return ".webp"
    return ".jpg"


def extract_images_and_build_cli_prompt(
    payload: Dict[str, Any],
    tmp_dir: Path,
) -> Tuple[str, List[Path]]:
    """Decode `inlineData` images into `tmp_dir` and build `@file` CLI prompt text."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    sections: List[str] = []

    sys_parts = ((payload.get("systemInstruction") or {}).get("parts")) or []
    sys_texts = [str(p.get("text") or "").strip() for p in sys_parts if isinstance(p, dict)]
    sys_block = "\n\n".join(t for t in sys_texts if t)
    if sys_block:
        sections.append(f"[SYSTEM INSTRUCTION]\n{sys_block}")

    contents = payload.get("contents") or []
    written_files: List[Path] = []
    img_idx = 0
    last_page_no = 0
    body_lines: List[str] = []

    for content in contents:
        if not isinstance(content, dict):
            continue
        for part in content.get("parts") or []:
            if not isinstance(part, dict):
                continue
            if "text" in part and part["text"] is not None:
                txt = str(part["text"]).strip()
                if txt:
                    body_lines.append(txt)
                    m = _PAGE_MARKER_RE.search(txt)
                    if m:
                        last_page_no = int(m.group(1))
            inline = part.get("inlineData")
            if isinstance(inline, dict) and inline.get("data"):
                img_idx += 1
                pno = last_page_no if last_page_no > 0 else img_idx
                ext = _mime_to_ext(str(inline.get("mimeType") or "image/jpeg"))
                filename = f"img_{img_idx:03d}_p{pno:03d}{ext}"
                out_path = tmp_dir / filename
                raw_bytes = base64.b64decode(str(inline["data"]))
                out_path.write_bytes(raw_bytes)
                written_files.append(out_path)
                body_lines.append(f"@{filename}")

    if body_lines:
        sections.append("\n\n".join(body_lines))

    gen_cfg = payload.get("generationConfig") or {}
    schema = gen_cfg.get("responseSchema") or build_response_schema()
    schema_json = json.dumps(schema, ensure_ascii=False, indent=2)
    sections.append(
        "[OUTPUT FORMAT — STRICT JSON ONLY]\n"
        "添付画像の内容を直接読み取り、以下の JSON スキーマに完全準拠した JSON オブジェクト 1 個のみを出力してください。\n"
        "- Markdown コードフェンス（```json ... ```）や前後の説明文は一切含めないこと。\n"
        "- ツールによるファイル編集・シェル実行は行わないこと。\n"
        "- 整数項目はカンマなし整数、不明・未収録時は null を返すこと。\n"
        f"\n{schema_json}"
    )

    return "\n\n".join(sections) + "\n", written_files


def _try_raw_decode_object(text: str) -> Optional[str]:
    """Extract the first valid JSON object substring using `JSONDecoder.raw_decode`."""
    if not text:
        return None
    decoder = json.JSONDecoder()
    pos = text.find("{")
    while pos != -1:
        try:
            obj, end = decoder.raw_decode(text, pos)
            if isinstance(obj, dict):
                return text[pos:end]
        except (json.JSONDecodeError, ValueError):
            pass
        pos = text.find("{", pos + 1)
    return None


def _isolate_model_json_text(raw_response: str) -> Optional[str]:
    """Strip Markdown fences / surrounding prose and return a single JSON object string."""
    s = str(raw_response or "").strip()
    if not s:
        return None
    # Fast path: clean JSON object
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            return s
    except (json.JSONDecodeError, ValueError):
        pass
    # Fenced code blocks
    for m in _CODE_FENCE_RE.finditer(s):
        block = m.group(1).strip()
        try:
            parsed = json.loads(block)
            if isinstance(parsed, dict):
                return block
        except (json.JSONDecodeError, ValueError):
            found = _try_raw_decode_object(block)
            if found is not None:
                return found
    return _try_raw_decode_object(s)


def _extract_usage_metadata(stats_obj: Any) -> Dict[str, int]:
    """Aggregate Gemini CLI `stats.models.<model>.tokens` into REST `usageMetadata` shape."""
    prompt_total = 0
    cand_total = 0
    thought_total = 0

    def _walk(node: Any) -> None:
        nonlocal prompt_total, cand_total, thought_total
        if not isinstance(node, dict):
            return
        models = node.get("models")
        if isinstance(models, dict) and models:
            for mval in models.values():
                if not isinstance(mval, dict):
                    continue
                tok = mval.get("tokens")
                if not isinstance(tok, dict):
                    continue
                p_val = int(tok.get("prompt") or 0)
                if p_val == 0:
                    p_val = int(tok.get("input") or 0)
                prompt_total += p_val
                cand_total += int(tok.get("candidates") or 0)
                thought_total += int(tok.get("thoughts") or 0)
            return
        tok = node.get("tokens")
        if isinstance(tok, dict):
            p_val = int(tok.get("prompt") or 0)
            if p_val == 0:
                p_val = int(tok.get("input") or 0)
            prompt_total += p_val
            cand_total += int(tok.get("candidates") or 0)
            thought_total += int(tok.get("thoughts") or 0)

    _walk(stats_obj)
    return {
        "promptTokenCount": prompt_total,
        "candidatesTokenCount": cand_total,
        "thoughtsTokenCount": thought_total,
    }


def extract_json_from_cli_stdout(
    stdout_text: str,
) -> Tuple[Optional[str], Dict[str, int], Optional[str]]:
    """Parse Gemini CLI `--output-format json` stdout into `(json_text, usage_metadata, error)`."""
    empty_usage = {
        "promptTokenCount": 0,
        "candidatesTokenCount": 0,
        "thoughtsTokenCount": 0,
    }
    raw = str(stdout_text or "").strip()
    if not raw:
        return None, empty_usage, "empty_cli_stdout"

    wrapper_str = _isolate_model_json_text(raw)
    if wrapper_str is not None:
        try:
            wrapper = json.loads(wrapper_str)
        except (json.JSONDecodeError, ValueError):
            wrapper = None
        if isinstance(wrapper, dict) and (
            "response" in wrapper or "stats" in wrapper or "error" in wrapper
        ):
            err_val = wrapper.get("error")
            if err_val:
                if isinstance(err_val, dict):
                    msg = str(err_val.get("message") or err_val.get("type") or err_val)
                else:
                    msg = str(err_val)
                return None, _extract_usage_metadata(wrapper.get("stats")), msg
            usage = _extract_usage_metadata(wrapper.get("stats"))
            resp_val = wrapper.get("response")
            if isinstance(resp_val, dict):
                return json.dumps(resp_val, ensure_ascii=False), usage, None
            resp_str = str(resp_val or "")
            isolated = _isolate_model_json_text(resp_str)
            if isolated is not None:
                return isolated, usage, None
            return None, usage, f"non_json_response:{resp_str[:200]}"
        # Stdout itself was already the direct model JSON payload.
        return wrapper_str, empty_usage, None

    return None, empty_usage, f"unparseable_cli_stdout:{raw[:200]}"


def classify_cli_auth_or_quota_error(
    returncode: int,
    stdout_text: str,
    stderr_text: str,
) -> Optional[str]:
    """Return non-empty reason when CLI hit auth/permission/quota failure (stop immediately)."""
    combined = f"{stderr_text or ''}\n{stdout_text or ''}"
    if returncode in _AUTH_QUOTA_EXIT_CODES:
        snippet = combined.strip().replace("\n", " ")[:300]
        return f"{_AUTH_QUOTA_EXIT_CODES[returncode]} (exit={returncode}): {snippet}"

    # Inspect structured JSON error object in stdout/stderr even if exit code is 1.
    has_error_context = returncode != 0
    if not has_error_context:
        wrapper_str = _isolate_model_json_text(stdout_text or "")
        if wrapper_str:
            try:
                wrapper = json.loads(wrapper_str)
                if isinstance(wrapper, dict) and wrapper.get("error"):
                    has_error_context = True
                    combined = str(wrapper["error"])
            except (json.JSONDecodeError, ValueError):
                pass
    if not has_error_context:
        return None

    for pat in _QUOTA_AUTH_PATTERNS:
        if pat.search(combined):
            snippet = combined.strip().replace("\n", " ")[:300]
            return f"cli_auth_or_quota_stop (exit={returncode}, match={pat.pattern}): {snippet}"
    return None


def _rmtree_resilient(path: Path, retries: int = 3) -> None:
    """Remove temporary directory safely on Windows NTFS (ReadOnly/transient locks)."""
    def _on_err(func: Any, target: str, _exc: Any) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
        except OSError:
            pass
        func(target)

    for attempt in range(max(1, int(retries))):
        if not path.exists():
            return
        try:
            shutil.rmtree(path, onerror=_on_err)
            return
        except OSError:
            if attempt + 1 >= retries:
                return
            time.sleep(0.1 * (attempt + 1))


def call_gemini_cli_generate_content(
    api_key: str,
    model: str,
    payload: Dict[str, Any],
    *,
    client: Optional[Any] = None,
    cli_bin: str = "",
    timeout_sec: float = 180.0,
    allow_api_key: bool = False,
    extra_args: Sequence[str] = (),
    run_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Dict[str, Any]:
    """Invoke Gemini CLI headless mode and return REST `generateContent`-compatible dict."""
    del api_key, client  # Unused; auth comes from Gemini CLI OAuth (or env if allow_api_key).
    resolved_bin = resolve_gemini_cli_bin(cli_bin)
    tmp_dir = Path(tempfile.mkdtemp(prefix="giin_gcli_"))
    try:
        prompt_text, _img_paths = extract_images_and_build_cli_prompt(payload, tmp_dir)
        cmd: List[str] = [
            resolved_bin,
            "-p",
            _SHORT_TRIGGER_PROMPT,
            "--output-format",
            "json",
            "--skip-trust",
            "--approval-mode",
            "plan",
        ]
        model_norm = str(model or "").strip()
        if model_norm and model_norm != CLI_DEFAULT_MODEL_SENTINEL:
            cmd.extend(["-m", model_norm])
        if extra_args:
            cmd.extend(str(a) for a in extra_args)

        env = sanitize_cli_env(allow_api_key=allow_api_key)
        t0 = time.time()
        try:
            proc = run_fn(
                cmd,
                input=prompt_text,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                cwd=str(tmp_dir),
                env=env,
                timeout=float(timeout_sec),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Gemini CLI timed out after {timeout_sec}s") from exc
        latency = time.time() - t0

        stdout_text = str(proc.stdout or "")
        stderr_text = str(proc.stderr or "")
        stop_reason = classify_cli_auth_or_quota_error(proc.returncode, stdout_text, stderr_text)
        if stop_reason:
            raise BillingOrAuthStop(stop_reason)

        if proc.returncode != 0:
            err_snippet = (stderr_text or stdout_text).strip().replace("\n", " ")[:400]
            raise RuntimeError(f"Gemini CLI exited with code {proc.returncode}: {err_snippet}")

        json_text, usage_meta, parse_err = extract_json_from_cli_stdout(stdout_text)
        if json_text is None:
            # CLI exited 0 with non-JSON wrapper/response; pass raw text so
            # `parse_gemini_json_response()` records `parse_fail` and allows Tier 2 escalation.
            text_out = str(parse_err or stdout_text or "")
            if parse_err and parse_err.startswith("non_json_response:"):
                text_out = parse_err[len("non_json_response:"):]
            elif parse_err and parse_err.startswith("unparseable_cli_stdout:"):
                text_out = parse_err[len("unparseable_cli_stdout:"):]
            elif parse_err == "empty_cli_stdout":
                text_out = ""
            else:
                raise RuntimeError(f"Gemini CLI returned error payload: {parse_err}")
        else:
            text_out = json_text

        return {
            "candidates": [{"content": {"parts": [{"text": text_out}]}}],
            "usageMetadata": usage_meta,
            "_latency_sec": round(latency, 3),
            "_billing_mode": "cli_api_key" if allow_api_key else "cli_oauth",
        }
    finally:
        _rmtree_resilient(tmp_dir)
