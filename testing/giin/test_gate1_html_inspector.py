# -*- coding: utf-8 -*-
"""Unit tests for Gate 1 structured HTML inspector in testing/run_test_suite.py."""

import unittest

from testing.run_test_suite import inspect_index_html

VALID_HTML = """<!doctype html>
<html lang="ja">
<head>
  <link href="https://giin.sibw.dev/" rel="canonical">
  <meta content="テスト" property="og:title">
  <meta content="説明" property="og:description">
  <meta content="https://giin.sibw.dev/" property="og:url">
  <meta content="https://giin.sibw.dev/ogp.png" property="og:image">
  <meta content="summary_large_image" name="twitter:card">
</head>
<body>
  <button id="theme-toggle"></button>
  <div id="status-bar"><span id="pagination-info"></span></div>
  <table id="members-table"><thead><tr><th class="sortable" id="sort-id" data-sort="id">  ID   ▲  </th></tr></thead></table>
  <div id="member-detail-modal" hidden></div>
  <button id="share-url-btn"></button>
  <div id="share-toast" hidden></div>
  <footer id="site-footer">
    <a href="https://sibw.dev">Portal</a>
    <a href="https://github.com/m03k0103">GitHub</a>
    <a href="https://pmhub.sibw.dev/">PMHub</a>
    <a href="https://blocs.sibw.dev/">Blocs</a>
    <a href="https://fundmesh.sibw.dev/">FundMesh</a>
  </footer>
</body>
</html>
"""


class TestGate1HtmlInspector(unittest.TestCase):
    def test_accepts_valid_html_with_reordered_attrs_and_whitespace(self):
        errors, _passed = inspect_index_html(VALID_HTML)
        self.assertEqual(errors, [])

    def test_detects_inline_style_missing_id_and_retired_elements(self):
        broken = (
            VALID_HTML
            .replace("</head>", "<style>body{color:red;}</style></head>")
            .replace('id="theme-toggle"', 'id="other-btn"')
            .replace("</body>", '<div id="donor-detail-modal"></div></body>')
        )
        errors, _passed = inspect_index_html(broken)
        joined = "\n".join(errors)
        self.assertIn("BAN-09", joined)
        self.assertIn("theme-toggle", joined)
        self.assertIn("donor-detail-modal", joined)

    def test_detects_missing_meta_canonical_and_footer_link(self):
        broken = (
            VALID_HTML
            .replace('property="og:title"', 'property="other:title"')
            .replace('rel="canonical"', 'rel="alternate"')
            .replace('href="https://fundmesh.sibw.dev/"', 'href="https://example.com/"')
        )
        errors, _passed = inspect_index_html(broken)
        joined = "\n".join(errors)
        self.assertIn("og:title", joined)
        self.assertIn("canonical", joined)
        self.assertIn("FundMesh", joined)


if __name__ == "__main__":
    unittest.main()
