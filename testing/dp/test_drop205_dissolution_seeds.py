# -*- coding: utf-8 -*-
"""Offline unit tests for Drop 205 (CR-P5-04): 17 verified official dissolution seed prefectures & CSV audit."""

from __future__ import annotations

import unittest
from scripts import collect_r7_dissolution_reports as col


class TestDrop205DissolutionSeeds(unittest.TestCase):
    def test_extra_known_seeds_cover_17_drop205_prefectures(self) -> None:
        expected = {
            "長野県", "愛媛県", "大分県", "宮城県", "京都府", "静岡県",
            "神奈川県", "滋賀県", "福島県", "和歌山県", "愛知県", "青森県",
            "香川県", "千葉県", "広島県", "沖縄県", "岡山県",
        }
        missing = expected - set(col._EXTRA_KNOWN_SEEDS.keys())
        self.assertEqual(missing, set(), f"Missing prefectures in _EXTRA_KNOWN_SEEDS: {missing}")
        for pref in expected:
            urls = col._EXTRA_KNOWN_SEEDS[pref]
            self.assertTrue(len(urls) >= 1, f"{pref} should have at least one official seed URL")
            for u in urls:
                self.assertTrue(u.startswith("https://"), f"Non-HTTPS seed URL for {pref}: {u}")
                self.assertIn(".jp", u, f"Unexpected domain for {pref}: {u}")
