# -*- coding: utf-8 -*-
"""Unit tests for shared [DP] / [GI] refactoring helpers (Drop 97)."""

from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from giin.storage import configure_utf8_stdio as giin_configure_utf8_stdio, load_party_colors_js
from pipeline.core_schema import (
    EXPENSE_BREAKDOWN_COLS,
    INCOME_BREAKDOWN_COLS,
    expense_breakdown_sum_sql,
    income_breakdown_sum_sql,
)
from pipeline.domain import PREFECTURE_NAMES, PREFECTURE_NAMES_BY_LEN, PREF_CODE_TO_NAME, PREF_NAME_TO_JIS_CODE
from pipeline.io_utils import configure_utf8_stdio, open_sqlite, sha256_file, table_exists
from pipeline.paths import get_default_public_db


class TestSharedHelpers(unittest.TestCase):
    def test_breakdown_sum_sql(self) -> None:
        self.assertEqual(len(INCOME_BREAKDOWN_COLS), 9)
        self.assertEqual(len(EXPENSE_BREAKDOWN_COLS), 2)
        sql_in = income_breakdown_sum_sql("r")
        sql_ex = expense_breakdown_sum_sql()
        for col in INCOME_BREAKDOWN_COLS:
            self.assertIn(f"COALESCE(r.{col}, 0)", sql_in)
        for col in EXPENSE_BREAKDOWN_COLS:
            self.assertIn(f"COALESCE({col}, 0)", sql_ex)

    def test_prefecture_constants_47(self) -> None:
        self.assertEqual(len(PREFECTURE_NAMES), 47)
        self.assertEqual(len(PREFECTURE_NAMES_BY_LEN), 47)
        self.assertEqual(len(PREF_CODE_TO_NAME), 47)
        self.assertEqual(len(PREF_NAME_TO_JIS_CODE), 47)
        self.assertNotIn("00", PREF_CODE_TO_NAME)
        self.assertEqual(PREF_NAME_TO_JIS_CODE["東京都"], "13")
        self.assertEqual(PREF_CODE_TO_NAME["47"], "沖縄県")

    def test_paths_io_utils_and_giin_storage(self) -> None:
        self.assertEqual(get_default_public_db().name, "political_funds_public.db")
        configure_utf8_stdio()
        giin_configure_utf8_stdio()
        colors = load_party_colors_js()
        self.assertIsInstance(colors, dict)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.bin"
            p.write_bytes(b"hello")
            self.assertEqual(len(sha256_file(p)), 64)
            dbp = Path(tmp) / "test.db"
            conn = open_sqlite(dbp, wal=True)
            try:
                conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
                conn.commit()
                self.assertTrue(table_exists(conn, "items"))
                self.assertFalse(table_exists(conn, "missing"))
            finally:
                conn.close()
            rconn = open_sqlite(dbp, readonly=True)
            try:
                self.assertTrue(table_exists(rconn, "items"))
            finally:
                rconn.close()


if __name__ == "__main__":
    unittest.main()
