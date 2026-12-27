#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
testing/run_test_suite.py - 国会議員ダッシュボード 統合テストスイート
Design.md（統合デザインハーネス）第3層 Design Quality Gate および各種回帰テストを一括実行する。
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import io
import os
import sys
import re
import json
import py_compile
import subprocess
import time
import unittest

# Windows環境コンソール文字化け対策 (GLOBAL_RULES.md §2-2)
if sys.platform == 'win32':
    if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass
    if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
        try:
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTING_DIR = os.path.join(ROOT_DIR, 'testing')
GIIN_TEST_DIR = os.path.join(TESTING_DIR, 'giin')
DP_TEST_DIR = os.path.join(TESTING_DIR, 'dp')

GIIN_ROOT_SCRIPTS = (
    'scraper.py',
    os.path.join('scripts', 'build_pages_dist.py'),
    os.path.join('scripts', 'generate_ogp_image.py'),
)


def print_gate_header(title):
    print(f"\n{'='*70}\n[Design Quality Gate] {title}\n{'='*70}")


def _is_dist_up_to_date(root_dir=ROOT_DIR):
    """dist/ 内の全公開ファイルがソースと同一 (size, mtime_ns) なら True を返す。"""
    dist_dir = os.path.join(root_dir, 'dist')
    if not os.path.isdir(dist_dir):
        return False
    try:
        sys_path_added = False
        if root_dir not in sys.path:
            sys.path.insert(0, root_dir)
            sys_path_added = True
        try:
            from scripts.build_pages_dist import PUBLIC_ASSETS
        finally:
            if sys_path_added:
                sys.path.remove(root_dir)
        for rel_path in PUBLIC_ASSETS:
            src = os.path.join(root_dir, rel_path)
            dst = os.path.join(dist_dir, rel_path)
            if not (os.path.isfile(src) and os.path.isfile(dst)):
                return False
            s_st = os.stat(src)
            d_st = os.stat(dst)
            if s_st.st_size != d_st.st_size or int(s_st.st_mtime_ns) != int(d_st.st_mtime_ns):
                return False
        return True
    except Exception:
        return False


class _IndexHtmlInspector(HTMLParser):
    """Structured HTML inspector for Gate 1 static checks (tolerant of attr order & whitespace)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inline_style_count = 0
        self.elements_by_id = {}
        self.meta_tags = []
        self.link_tags = []
        self.anchor_hrefs = set()
        self._id_stack = []

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        attr_map = {k.lower(): (v if v is not None else '') for k, v in attrs}
        if tag_l == 'style':
            self.inline_style_count += 1
        elif tag_l == 'meta':
            self.meta_tags.append(attr_map)
        elif tag_l == 'link':
            self.link_tags.append(attr_map)
        elif tag_l == 'a' and attr_map.get('href'):
            self.anchor_hrefs.add(attr_map['href'])
        elem_id = attr_map.get('id')
        if elem_id:
            self.elements_by_id[elem_id] = {'tag': tag_l, 'attrs': attr_map, 'text_parts': []}
            self._id_stack.append((tag_l, elem_id))

    def handle_data(self, data):
        for _t, eid in self._id_stack:
            self.elements_by_id[eid]['text_parts'].append(data)

    def handle_endtag(self, tag):
        tag_l = tag.lower()
        for idx in range(len(self._id_stack) - 1, -1, -1):
            if self._id_stack[idx][0] == tag_l:
                self._id_stack.pop(idx)
                break

    def text_of(self, elem_id):
        info = self.elements_by_id.get(elem_id)
        if not info:
            return ''
        return ' '.join(''.join(info['text_parts']).split())


def inspect_index_html(html):
    """Parse index.html and return a list of Gate 1 error messages plus passed log lines."""
    inspector = _IndexHtmlInspector()
    inspector.feed(html)
    inspector.close()

    errors = []
    passed = []

    # BAN-09: inline <style> tags forbidden
    if inspector.inline_style_count:
        errors.append(f"[BAN-09] index.html にインライン <style> が検出されました ({inspector.inline_style_count} 件)")
    else:
        passed.append("[BAN-09] インライン <style> タグ 0件")

    # Required UI elements
    required_elements = [
        ('theme-toggle', 'テーマ切替ボタン'),
        ('status-bar', '件数ステータスバー (テーブル直上)'),
        ('pagination-info', '件数情報表示スパン'),
        ('members-table', '議員一覧テーブル'),
        ('sort-id', 'IDソートヘッダー'),
        ('member-detail-modal', '議員詳細ポップアップモーダル'),
        ('share-url-btn', 'URL共有コピーボタン'),
        ('share-toast', '共有トースト通知要素'),
        ('site-footer', 'フッター要素'),
    ]
    for elem_id, label in required_elements:
        if elem_id not in inspector.elements_by_id:
            errors.append(f"index.html に必須要素 '{elem_id}' ({label}) が見つかりません")
        else:
            passed.append(f"必須UI要素 '{elem_id}' ({label}) 存在確認")

    # Retired faculty column check (Drop 25)
    if 'sort-faculty' in inspector.elements_by_id:
        errors.append("index.html の一覧テーブルに削除対象の 'sort-faculty' が残っています")
    else:
        passed.append("一覧テーブル学部名列の非表示化 (sort-faculty 非存在) 確認")

    # Initial sort indicator check (whitespace/attribute-order tolerant)
    sort_id_text = inspector.text_of('sort-id')
    if 'ID' not in sort_id_text or '▲' not in sort_id_text:
        errors.append(f"index.html の IDソートヘッダー初期表示が 'ID ▲' を含んでいません: {sort_id_text!r}")
    else:
        passed.append("IDソートヘッダー初期表示 'ID ▲' 整合確認")

    # Canonical link check
    has_canonical = any(
        lk.get('rel') == 'canonical' and lk.get('href') == 'https://giin.sibw.dev/'
        for lk in inspector.link_tags
    )
    if not has_canonical:
        errors.append("index.html に canonical URL (https://giin.sibw.dev/) が見つかりません")
    else:
        passed.append("canonical URL (giin.sibw.dev) 存在確認")

    # OGP / Twitter meta tags
    meta_checks = [
        ('property', 'og:title', None, 'OGP og:title'),
        ('property', 'og:description', None, 'OGP og:description'),
        ('property', 'og:url', 'https://giin.sibw.dev/', 'OGP og:url (giin.sibw.dev)'),
        ('property', 'og:image', 'https://giin.sibw.dev/ogp.png', 'OGP og:image (giin.sibw.dev)'),
        ('name', 'twitter:card', 'summary_large_image', 'Twitter Card summary_large_image'),
    ]
    for key, val, expected_content, label in meta_checks:
        matched = any(
            m.get(key) == val and (expected_content is None or m.get('content') == expected_content)
            for m in inspector.meta_tags
        )
        if not matched:
            errors.append(f"index.html に '{label}' が見つかりません")
        else:
            passed.append(f"{label} 存在確認")

    # Footer / external portal links
    required_links = [
        ('https://sibw.dev', 'ポータル sibw.dev リンク'),
        ('https://github.com/m03k0103', '制作者ポートフォリオリンク'),
        ('https://pmhub.sibw.dev/', '姉妹ツール PMHub リンク'),
        ('https://blocs.sibw.dev/', '姉妹ツール World Blocs リンク'),
        ('https://mekuru.sibw.dev/', '姉妹ツール メクル (FundMesh) リンク'),
    ]
    for href_prefix, label in required_links:
        if not any(h == href_prefix or h.startswith(href_prefix + '/') or h.startswith(href_prefix) for h in inspector.anchor_hrefs):
            errors.append(f"index.html に '{label}' ({href_prefix}) が見つかりません")
        else:
            passed.append(f"{label} 存在確認")

    # Retired donor-lookup tab/modal check (Drop 98)
    retired_ids = ('tab-btn-donor-lookup', 'donor-lookup-section', 'donor-detail-modal')
    found_retired = [rid for rid in retired_ids if rid in inspector.elements_by_id]
    if found_retired:
        errors.append(f"index.html に撤去済みの要素が残存しています: {', '.join(found_retired)}")
    else:
        passed.append("寄附者別 寄附先参照タブ・モーダル撤去確認 (Drop 98)")

    return errors, passed


def run_gate1_static_checks(force_dist=False):
    """Gate 1: 静的ルール・DOM構造・CSSトークン・セキュリティ検査 (Design.md §3 Gate 1)"""
    print_gate_header("Gate 1: 静的CSS / DOM構造 / セキュリティ検査")
    errors = []

    # 1. index.html 検査 (構造化 HTMLParser)
    html_path = os.path.join(ROOT_DIR, 'index.html')
    if not os.path.exists(html_path):
        errors.append("index.html が存在しません")
    else:
        with open(html_path, 'r', encoding='utf-8') as f:
            html = f.read()
        html_errors, html_passed = inspect_index_html(html)
        errors.extend(html_errors)
        for msg in html_passed:
            print(f"  ✓ {msg}")

    # 1.4. _headers 検査 (pages.dev 検索インデックス防止)
    headers_path = os.path.join(ROOT_DIR, '_headers')
    if not os.path.exists(headers_path):
        errors.append("_headers が存在しません")
    else:
        with open(headers_path, 'r', encoding='utf-8') as f:
            headers_txt = f.read()
        if 'https://:project.pages.dev/*' not in headers_txt or 'X-Robots-Tag: noindex, nofollow' not in headers_txt:
            errors.append("_headers に https://:project.pages.dev/* の X-Robots-Tag: noindex, nofollow がありません")
        else:
            print("  ✓ _headers (:project.pages.dev noindex, nofollow) 存在確認")

    # 1.5. 静的 OGP 画像 (ogp.png) および dist/ ビルド (25 MiB 上限) 検査
    ogp_path = os.path.join(ROOT_DIR, 'ogp.png')
    if not os.path.exists(ogp_path):
        errors.append("静的OGP画像 ogp.png が存在しません")
    else:
        try:
            from PIL import Image
            with Image.open(ogp_path) as im:
                if im.size != (1200, 630):
                    errors.append(f"ogp.png のサイズが 1200x630 ではありません: {im.size}")
                else:
                    print("  ✓ 静的OGP画像 ogp.png (1200x630) 確認")
        except Exception as e:
            errors.append(f"ogp.png の検証に失敗しました: {e}")

    build_script = os.path.join(ROOT_DIR, 'scripts', 'build_pages_dist.py')
    if not os.path.exists(build_script):
        errors.append("scripts/build_pages_dist.py が存在しません")
    else:
        skipped_copy = (not force_dist) and _is_dist_up_to_date(ROOT_DIR)
        build_ok = True
        if not skipped_copy:
            build_res = subprocess.run(
                [sys.executable, build_script],
                capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT_DIR
            )
            if build_res.returncode != 0:
                errors.append(f"build_pages_dist.py 実行失敗: {build_res.stderr or build_res.stdout}")
                build_ok = False
        if build_ok:
            dist_dir = os.path.join(ROOT_DIR, 'dist')
            max_limit = 25 * 1024 * 1024
            oversized = []
            dist_count = 0
            for dp, _dn, fns in os.walk(dist_dir):
                for fn in fns:
                    dist_count += 1
                    fp = os.path.join(dp, fn)
                    sz = os.path.getsize(fp)
                    if sz >= max_limit:
                        oversized.append(f"{os.path.relpath(fp, dist_dir)} ({sz} bytes)")
            if oversized:
                errors.append(f"dist/ 内に 25 MiB 以上のファイルがあります: {', '.join(oversized)}")
            elif dist_count == 0:
                errors.append("dist/ 内に公開ファイルが出力されていません")
            else:
                suffix = " [差分なし・再コピースキップ]" if skipped_copy else ""
                print(f"  ✓ Cloudflare Pages dist/ ビルド検証 ({dist_count} ファイル全件 < 25 MiB){suffix} 合格")

    # 2. style.css 検査
    css_path = os.path.join(ROOT_DIR, 'style.css')
    if not os.path.exists(css_path):
        errors.append("style.css が存在しません")
    else:
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        # 標準 Slate & Blue トークン体系 (Design.md §1.1)
        required_tokens = [
            '--bg-primary', '--bg-secondary', '--bg-card', '--bg-glass',
            '--border-color', '--text-primary', '--text-secondary',
            '--accent-primary', '--color-wiki'
        ]
        for token in required_tokens:
            if token not in css:
                errors.append(f"style.css に標準デザイントークン '{token}' が定義されていません")
            else:
                print(f"  ✓ 標準デザイントークン '{token}' 存在確認")

        # ダークテーマ [data-theme="dark"] 定義確認
        if '[data-theme="dark"]' not in css:
            errors.append("style.css に [data-theme=\"dark\"] セレクタが定義されていません")
        else:
            print("  ✓ [data-theme=\"dark\"] セレクタおよびダークトークン定義確認")

        # Sticky グラスモーフィズムヘッダー (Design.md §1.4-1)
        if 'position: sticky' not in css or 'backdrop-filter' not in css:
            errors.append("style.css に Sticky グラスモーフィズムヘッダー定義が見つかりません")
        else:
            print("  ✓ Sticky グラスモーフィズムヘッダー定義確認")

    # 3. app.js 検査
    app_path = os.path.join(ROOT_DIR, 'app.js')
    if not os.path.exists(app_path):
        errors.append("app.js が存在しません")
    else:
        with open(app_path, 'r', encoding='utf-8') as f:
            js = f.read()

        # BAN-10: escapeHtml 定義および呼び出し確認
        if 'function escapeHtml(' not in js:
            errors.append("[BAN-10] app.js に escapeHtml 関数が定義されていません")
        else:
            escape_calls = len(re.findall(r'escapeHtml\(', js))
            if escape_calls < 5:
                errors.append(f"[BAN-10] escapeHtml の呼び出し箇所が不足しています ({escape_calls} 回)")
            else:
                print(f"  ✓ [BAN-10] escapeHtml 関数定義および呼出網羅確認 ({escape_calls} 箇所)")

        # DocumentFragment 一括描画確認
        if 'createDocumentFragment' not in js:
            errors.append("app.js に DocumentFragment 一括描画処理が見つかりません")
        else:
            print("  ✓ DocumentFragment 一括描画処理確認")

        # テーマ切替ロジック確認
        if 'initTheme' not in js or 'applyTheme' not in js:
            errors.append("app.js にテーマ切替ロジック (initTheme / applyTheme) が見つかりません")
        else:
            print("  ✓ テーマ切替および localStorage 永続化ロジック確認")

    if errors:
        for err in errors:
            print(f"  ✗ {err}", file=sys.stderr)
        return False
    print(">>> Gate 1 ALL CHECKS PASSED")
    return True


def _collect_active_python_files(scope='all'):
    """スコープ ('all' | 'giin' | 'dp') に応じたアクティブな Python ファイルを収集する。"""
    excluded_dirs = {'.git', '.venv', '.venv_npu', '__pycache__', 'Reports', 'seijishikin_reports', 'data', 'scratch', 'dist', 'node_modules', '.wrangler'}
    if scope == 'giin':
        py_files = []
        for fn in GIIN_ROOT_SCRIPTS:
            fp = os.path.join(ROOT_DIR, fn)
            if os.path.isfile(fp):
                py_files.append(fp)
        for sub_dir in (os.path.join(ROOT_DIR, 'giin'), GIIN_TEST_DIR):
            if os.path.isdir(sub_dir):
                for dirpath, dirnames, filenames in os.walk(sub_dir):
                    dirnames[:] = sorted([d for d in dirnames if d not in excluded_dirs])
                    for fn in sorted(filenames):
                        if fn.endswith('.py'):
                            py_files.append(os.path.join(dirpath, fn))
        return sorted(set(py_files))

    if scope == 'dp':
        py_files = []
        rb = os.path.join(ROOT_DIR, 'run_batch.py')
        if os.path.isfile(rb):
            py_files.append(rb)
        giin_script_basenames = {'build_pages_dist.py', 'generate_ogp_image.py'}
        scripts_dir = os.path.join(ROOT_DIR, 'scripts')
        if os.path.isdir(scripts_dir):
            for fn in sorted(os.listdir(scripts_dir)):
                if fn.endswith('.py') and fn not in giin_script_basenames:
                    py_files.append(os.path.join(scripts_dir, fn))
        for sub_dir in (os.path.join(ROOT_DIR, 'pipeline'), DP_TEST_DIR):
            if os.path.isdir(sub_dir):
                for dirpath, dirnames, filenames in os.walk(sub_dir):
                    dirnames[:] = sorted([d for d in dirnames if d not in excluded_dirs])
                    for fn in sorted(filenames):
                        if fn.endswith('.py'):
                            py_files.append(os.path.join(dirpath, fn))
        return sorted(set(py_files))

    py_files = []
    for dirpath, dirnames, filenames in os.walk(ROOT_DIR):
        dirnames[:] = sorted([d for d in dirnames if d not in excluded_dirs])
        for fn in sorted(filenames):
            if fn.endswith('.py'):
                py_files.append(os.path.join(dirpath, fn))
    return py_files


def _resolve_venv_python():
    """`.venv` 内の Python 実行パスが存在すれば返す。"""
    candidates = [
        os.path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe'),
        os.path.join(ROOT_DIR, '.venv', 'bin', 'python'),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _run_unittest_file(python_exe, test_path):
    """指定された Python インタプリタで単体テストファイルを実行する。"""
    rel_name = os.path.relpath(test_path, ROOT_DIR)
    res = subprocess.run(
        [python_exe, '-m', 'unittest', test_path],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        cwd=ROOT_DIR,
    )
    if res.returncode != 0:
        print(f"  ✗ {rel_name} 失敗:\n{res.stderr}\n{res.stdout}", file=sys.stderr)
        return False
    combined = (res.stderr or '') + '\n' + (res.stdout or '')
    ran_match = re.search(r'Ran (\d+) tests? in [\d.]+s', combined)
    cnt_str = f" ({ran_match.group(1)}件)" if ran_match else ""
    print(f"  ✓ {rel_name}{cnt_str}: 合格 (OK)")
    return True


def _compile_one_file(path):
    try:
        py_compile.compile(path, doraise=True)
        return None
    except py_compile.PyCompileError as e:
        return (os.path.relpath(path, ROOT_DIR), str(e))


def _run_unittest_files_in_process(test_paths):
    """単一プロセスで複数の test_*.py を順次読み込み・実行し、ファイル別結果を表示する。"""
    if ROOT_DIR not in sys.path:
        sys.path.insert(0, ROOT_DIR)
    loader = unittest.TestLoader()
    for test_path in test_paths:
        rel_name = os.path.relpath(test_path, ROOT_DIR)
        mod_rel = os.path.splitext(rel_name)[0].replace(os.sep, '.')
        stream = io.StringIO()
        try:
            suite = loader.loadTestsFromName(mod_rel)
        except Exception as exc:
            print(f"  ✗ {rel_name} ロード失敗: {exc}", file=sys.stderr)
            return False
        runner = unittest.TextTestRunner(stream=stream, verbosity=1)
        result = runner.run(suite)
        if not result.wasSuccessful():
            print(f"  ✗ {rel_name} 失敗:\n{stream.getvalue()}", file=sys.stderr)
            return False
        print(f"  ✓ {rel_name} ({result.testsRun}件): 合格 (OK)")
    return True


def _run_unittest_batch_subprocess(python_exe, test_paths, skip_live_abr=False, include_slow_ocr=False):
    """別 Python 環境 (.venv 等) 向け: 単一サブプロセスで全テストファイルを一括実行する。"""
    env = dict(os.environ)
    if skip_live_abr:
        env['GIIN_SKIP_LIVE_ABR'] = '1'
    if include_slow_ocr:
        env['GIIN_RUN_SLOW_OCR'] = '1'
    rel_paths = [os.path.relpath(p, ROOT_DIR) for p in test_paths]
    script = (
        "import io, os, sys, unittest\n"
        f"root = {ROOT_DIR!r}\n"
        "sys.path.insert(0, root)\n"
        "loader = unittest.TestLoader()\n"
        "for rel in sys.argv[1:]:\n"
        "    mod_rel = os.path.splitext(rel)[0].replace(os.sep, '.')\n"
        "    buf = io.StringIO()\n"
        "    suite = loader.loadTestsFromName(mod_rel)\n"
        "    res = unittest.TextTestRunner(stream=buf, verbosity=1).run(suite)\n"
        "    if not res.wasSuccessful():\n"
        "        print(f'  ✗ {rel} 失敗:\\n{buf.getvalue()}', file=sys.stderr, flush=True)\n"
        "        sys.exit(1)\n"
        "    print(f'  ✓ {rel} ({res.testsRun}件): 合格 (OK)', flush=True)\n"
    )
    proc = subprocess.run(
        [python_exe, '-c', script, *rel_paths],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        cwd=ROOT_DIR,
        env=env,
    )
    if proc.stdout:
        print(proc.stdout, end='')
    if proc.returncode != 0:
        if proc.stderr:
            print(proc.stderr, end='', file=sys.stderr)
        return False
    return True


def run_gate2_backend_and_parser_tests(scope='all', skip_live_abr=False, include_slow_ocr=False):
    """Gate 2: バックエンド並列構文コンパイル & 単一プロセス統合テスト (Design.md §3 Gate 2)"""
    print_gate_header(f"Gate 2: バックエンド構文コンパイル & 全単体・回帰テスト (scope={scope})")

    # 1. スコープ対象 Python ファイルの並列構文コンパイル検査
    py_files = _collect_active_python_files(scope=scope)
    max_w = max(1, min(8, os.cpu_count() or 4))
    with ThreadPoolExecutor(max_workers=max_w) as pool:
        compile_errors = [err for err in pool.map(_compile_one_file, py_files) if err is not None]
    if compile_errors:
        for rel_path, err_msg in compile_errors:
            print(f"  ✗ py_compile 構文エラー ({rel_path}): {err_msg}", file=sys.stderr)
        return False
    print(f"  ✓ py_compile (並列 {max_w} スレッド): 全 {len(py_files)} 件の Python ファイル構文正常 (scope={scope})")

    # 2. スコープに応じた単体・回帰テスト収集
    giin_tests = []
    dp_tests = []
    if scope in ('all', 'giin') and os.path.isdir(GIIN_TEST_DIR):
        giin_tests = sorted(
            os.path.join(GIIN_TEST_DIR, fn)
            for fn in os.listdir(GIIN_TEST_DIR)
            if fn.startswith('test_') and fn.endswith('.py')
        )
    if scope in ('all', 'dp') and os.path.isdir(DP_TEST_DIR):
        dp_tests = sorted(
            os.path.join(DP_TEST_DIR, fn)
            for fn in os.listdir(DP_TEST_DIR)
            if fn.startswith('test_') and fn.endswith('.py')
        )

    if skip_live_abr:
        os.environ['GIIN_SKIP_LIVE_ABR'] = '1'
        print("  ℹ --skip-live-abr 指定: ライブ ABR 依存テストをスキップします")
    if include_slow_ocr:
        os.environ['GIIN_RUN_SLOW_OCR'] = '1'
        print("  ℹ --include-slow-ocr 指定: 実 OCR モデル / NPU 推論テストを含めて実行します")
    elif os.environ.get('GIIN_RUN_SLOW_OCR') != '1' and dp_tests:
        print("  ℹ 低速な実 OCR / NPU 推論テストは既定でスキップします (--include-slow-ocr で実行)")

    venv_python = _resolve_venv_python()
    cur_norm = os.path.normcase(os.path.abspath(sys.executable))
    venv_norm = os.path.normcase(os.path.abspath(venv_python)) if venv_python else None
    same_env = (venv_norm is None) or (cur_norm == venv_norm)

    if giin_tests:
        if not _run_unittest_files_in_process(giin_tests):
            return False
    if dp_tests:
        if same_env:
            if not _run_unittest_files_in_process(dp_tests):
                return False
        else:
            if not _run_unittest_batch_subprocess(
                venv_python, dp_tests, skip_live_abr=skip_live_abr, include_slow_ocr=include_slow_ocr
            ):
                return False

    print(">>> Gate 2 ALL CHECKS PASSED")
    return True


def run_gate3_data_integrity():
    """Gate 3: データ整合性検査 (Design.md §3 Gate 2)"""
    print_gate_header("Gate 3: 国会議員データ整合性検査 (data.js)")
    data_path = os.path.join(ROOT_DIR, 'data.js')
    if not os.path.exists(data_path):
        print("  ✗ data.js が存在しません", file=sys.stderr)
        return False

    with open(data_path, 'r', encoding='utf-8') as f:
        content = f.read().strip()

    # window.DIET_DATA = { ... }; から JSON 部分を抽出
    m = re.search(r'window\.DIET_DATA\s*=\s*(\{[\s\S]*\});?\s*$', content)
    if not m:
        print("  ✗ data.js の window.DIET_DATA 宣言をパースできません", file=sys.stderr)
        return False

    try:
        data = json.loads(m.group(1))
    except Exception as e:
        print(f"  ✗ data.js の JSON パースに失敗しました: {e}", file=sys.stderr)
        return False

    members = data.get('members', [])
    member_count = len(members)
    print(f"  ✓ 総議員レコード数: {member_count} 名")

    if member_count < 700:
        print(f"  ✗ 議員レコード数が規定 (700名超) を下回っています ({member_count} 名)", file=sys.stderr)
        return False

    # 必須フィールドの検査
    required_keys = ['id', 'name', 'house', 'party', 'birthdate']
    missing_counts = {k: 0 for k in required_keys}
    for m in members:
        for k in required_keys:
            if not m.get(k):
                missing_counts[k] += 1

    for k, cnt in missing_counts.items():
        if cnt > 0:
            print(f"  ✗ 必須属性 '{k}' の欠損が {cnt} 件検出されました", file=sys.stderr)
            return False
        print(f"  ✓ 必須属性 '{k}' 欠損 0件 (100% 充足)")

    print(">>> Gate 3 ALL CHECKS PASSED")
    return True


def run_gate4_frontend_runtime_tests():
    """Gate 4: フロントエンド描画・計算回帰テスト (Node.js)"""
    print_gate_header("Gate 4: フロントエンド描画・計算回帰テスト (Node.js)")

    test_scripts = [
        os.path.join(GIIN_TEST_DIR, 'test_render_runtime.js'),
        os.path.join(GIIN_TEST_DIR, 'test_charts_and_date.js'),
        os.path.join(GIIN_TEST_DIR, 'test_ogp_middleware.js'),
    ]

    for script in test_scripts:
        if not os.path.exists(script):
            continue
        rel_name = os.path.basename(script)
        cmd = ['node', script]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT_DIR)
        if res.returncode != 0:
            print(f"  ✗ {rel_name} 実行時エラー:\n{res.stderr}\n{res.stdout}", file=sys.stderr)
            return False
        print(f"  ✓ {rel_name}: 実行時描画・回帰検証 合格")

    print(">>> Gate 4 ALL CHECKS PASSED")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Giin / DataPipeline 統合テストスイート")
    parser.add_argument(
        '--scope',
        choices=('all', 'giin', 'dp'),
        default='all',
        help='実行スコープ (all: Gate 1〜4 全件, giin: Giin のみ, dp: DataPipeline のみ)',
    )
    parser.add_argument(
        '--force-dist',
        action='store_true',
        help='dist/ が最新でも build_pages_dist.py を強制再実行する',
    )
    parser.add_argument(
        '--skip-live-abr',
        action='store_true',
        help='ライブ ABR サーバー (Port 8013) を要するテストをスキップする',
    )
    parser.add_argument(
        '--include-slow-ocr',
        action='store_true',
        help='実 OCR モデル / NPU 推論を伴う低速テストも含めて実行する',
    )
    args = parser.parse_args(argv)
    t_suite_start = time.perf_counter()

    print("\n======================================================================")
    print(f"  国会議員ダッシュボード (Giin) Design Quality Gate 統合テストスイート (scope={args.scope})")
    print("======================================================================")

    results = []
    if args.scope in ('all', 'giin'):
        results.append(run_gate1_static_checks(force_dist=args.force_dist))
    results.append(
        run_gate2_backend_and_parser_tests(
            scope=args.scope,
            skip_live_abr=args.skip_live_abr,
            include_slow_ocr=args.include_slow_ocr,
        )
    )
    if args.scope in ('all', 'giin'):
        results.append(run_gate3_data_integrity())
        results.append(run_gate4_frontend_runtime_tests())

    elapsed = time.perf_counter() - t_suite_start
    if all(results):
        print(f"\n{'#'*70}")
        print(f"  [PASS] Design Quality Gate (scope={args.scope}) に合格しました。 ({elapsed:.2f}s)")
        print(f"{'#'*70}\n")
        return 0
    print(f"\n{'!'*70}")
    print(f"  [FAIL] Design Quality Gate (scope={args.scope}) でエラーが検出されました。 ({elapsed:.2f}s)")
    print(f"{'!'*70}\n", file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
