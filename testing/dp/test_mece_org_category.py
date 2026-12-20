# -*- coding: utf-8 -*-
"""Unit tests for Track [DP-FM-MECE-Org-Category]: MIC registry & MECE 4-way classification."""

import sqlite3
import unittest

from pipeline.core_schema import init_core_schema
from pipeline.domain import MECE_4_ORG_CATEGORIES
from pipeline.mic_registry import (
    load_mic_registry,
    merge_clause_strings,
    normalize_clause_token,
    normalize_registry_name,
)
from pipeline.org_matching import (
    infer_org_category_and_clause,
    infer_org_classification,
    is_noise_diet_candidate_name,
    is_noise_fund_mgmt_notifier_name,
)


class TestMeceOrgCategory(unittest.TestCase):
    def test_registry_cache_loaded_with_expected_counts(self) -> None:
        reg = load_mic_registry()
        self.assertGreaterEqual(reg["raw_counts"].get("政党", 0), 14)
        self.assertEqual(reg["raw_counts"].get("政治資金団体", 0), 3)
        self.assertGreaterEqual(reg["raw_counts"].get("政党の支部", 0), 150)
        self.assertGreaterEqual(reg["raw_counts"].get("その他の政治団体", 0), 2800)
        self.assertGreaterEqual(reg["raw_counts"].get("資金管理団体", 0), 500)
        self.assertGreaterEqual(reg["raw_counts"].get("国会議員関係_資金管理団体", 0), 590)
        self.assertGreaterEqual(reg["raw_counts"].get("国会議員関係_政治団体（総務省）", 0), 800)
        self.assertGreaterEqual(reg["raw_counts"].get("国会議員関係_政治団体（都道府県）_総務", 0), 500)
        self.assertGreaterEqual(reg["raw_counts"].get("国会議員関係_政治団体（都道府県）_都道府県", 0), 1300)
        self.assertIn(normalize_registry_name("一般財団法人国民政治協会"), reg["political_fund_orgs"])
        self.assertIn(normalize_registry_name("自由民主党本部"), reg["parties"])

    def test_clause_normalization_and_merge(self) -> None:
        self.assertEqual(normalize_clause_token("１"), "1号")
        self.assertEqual(normalize_clause_token("１・２"), "1号・2号")
        self.assertEqual(normalize_clause_token("１・３（主）"), "1号・3号")
        self.assertEqual(normalize_clause_token("３（構）"), "3号")
        self.assertEqual(merge_clause_strings("2号", "1号", "みなし1号"), "1号・2号・みなし1号")

    def test_ocr_misclassified_party_and_fund_org_blocked(self) -> None:
        reg = load_mic_registry()
        # Branch mistakenly flagged is_cat_party=1 by OCR must NOT become 政党
        cat, fm, diet, clause = infer_org_classification(
            {"is_cat_party": 1},
            org_name="自由民主党那須烏山支部",
            mic_registry=reg,
        )
        self.assertEqual(cat, "政党の支部")
        self.assertIn(cat, MECE_4_ORG_CATEGORIES)

        # Kōenkai mistakenly flagged is_cat_fund_org=1 by OCR must NOT become 政治資金団体
        cat2, fm2, diet2, clause2 = infer_org_classification(
            {"is_cat_fund_org": 1, "is_fund_mgmt_org": 1, "is_diet_clause_1": 1},
            org_name="うるま又衛門後援会",
            mic_registry=reg,
        )
        self.assertEqual(cat2, "その他の政治団体")
        self.assertEqual(fm2, 1)
        self.assertEqual(diet2, 1)
        self.assertEqual(clause2, "1号")

        # Law 18-2 checkbox maps cleanly to その他の政治団体 (MECE 4)
        cat3, fm3, diet3, _ = infer_org_classification(
            {"is_cat_law18_2": 1},
            org_name="長崎県医師連盟",
            mic_registry=reg,
        )
        self.assertEqual(cat3, "その他の政治団体")
        self.assertIn(cat3, MECE_4_ORG_CATEGORIES)

    def test_official_party_and_political_fund_org_and_diet_clauses(self) -> None:
        reg = load_mic_registry()
        cat_p, _, _, _ = infer_org_classification(None, org_name="自由民主党本部", is_party_hq=True, mic_registry=reg)
        self.assertEqual(cat_p, "政党")

        cat_f, _, _, _ = infer_org_classification(None, org_name="一般財団法人国民政治協会", mic_registry=reg)
        self.assertEqual(cat_f, "政治資金団体")

        # From MIC 国会議員関係_政治団体.pdf: 志公会 is 3号
        cat_s, _, diet_s, clause_s = infer_org_classification(None, org_name="志公会", mic_registry=reg)
        self.assertEqual(cat_s, "その他の政治団体")
        self.assertEqual(diet_s, 1)
        self.assertEqual(clause_s, "3号")

        # Backward-compat wrapper
        w_cat, w_cl = infer_org_category_and_clause(None, org_name="志公会", mic_registry=reg)
        self.assertEqual(w_cat, "その他の政治団体")
        self.assertEqual(w_cl, "3号")

        # Prefectural diet-related org list entries
        cat_ok, _, diet_ok, cl_ok = infer_org_classification(None, org_name="自由民主党岡山県第一選挙区支部", mic_registry=reg)
        self.assertEqual((cat_ok, diet_ok, cl_ok), ("政党の支部", 1, "1号"))

        cat_21, fm_21, diet_21, cl_21 = infer_org_classification(None, org_name="二十一世紀・政経懇話会", mic_registry=reg)
        self.assertEqual((cat_21, fm_21, diet_21, cl_21), ("その他の政治団体", 1, 1, "1号・2号"))

        # Parenthetical distinguisher must not falsely match official party name
        cat_ish, _, _, _ = infer_org_classification(None, org_name="日本保守党(石濱 哲信)", mic_registry=reg)
        self.assertEqual(cat_ish, "その他の政治団体")

    def test_core_organizations_schema_migration(self) -> None:
        conn = sqlite3.connect(":memory:")
        init_core_schema(conn)
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(core_organizations)").fetchall()}
        self.assertIn("is_fund_management_org", cols)
        self.assertIn("is_diet_member_related_org", cols)
        vcols = {str(r[1]) for r in conn.execute("PRAGMA table_info(v_public_organizations)").fetchall()}
        self.assertIn("is_fund_management_org", vcols)
        self.assertIn("is_diet_member_related_org", vcols)
        conn.close()

    def test_noise_diet_candidate_name_filter(self) -> None:
        for noisy in ("名比の", "氏の", "( の長名等(((", "氏 等 簿 等", "指名", "", "あ"):
            self.assertTrue(is_noise_diet_candidate_name(noisy), f"expected noise: {noisy!r}")
        for real in ("米内紘正", "井坂信彦", "さとうしゅういち -", "久坂くにえ"):
            self.assertFalse(is_noise_diet_candidate_name(real), f"expected real: {real!r}")

    def test_diet_flag_excludes_noise_local_hq_and_unchecked_pol_link(self) -> None:
        reg = load_mic_registry()
        # Noise candidate name + diet_candidates_json must NOT set is_diet=1
        _, _, diet_noise, _ = infer_org_classification(
            {
                "diet_candidate_name": "( の長名等(((",
                "diet_candidates_json": '[{"name": "( の長名等(((", "office": null}]',
            },
            org_name="自由民主党京都府京都市左京区第三支部",
            has_politician_link=False,
            mic_registry=reg,
        )
        self.assertEqual(diet_noise, 0)

        # Explicit local office must NOT set is_diet=1
        _, _, diet_local, _ = infer_org_classification(
            {
                "diet_candidate_name": "磯野勝",
                "diet_public_office": "京都府議会議員",
                "diet_candidates_json": '[{"name": "磯野勝", "office": "京都府議会議員"}]',
            },
            org_name="京都さざえ会",
            has_politician_link=False,
            mic_registry=reg,
        )
        self.assertEqual(diet_local, 0)

        # Party HQ must always be is_diet=0, law_clause=""
        self.assertEqual(
            infer_org_classification(
                {"is_diet_clause_1": 1},
                org_name="自由民主党本部",
                has_politician_link=True,
                is_party_hq=True,
                mic_registry=reg,
            ),
            ("政党", 0, 0, ""),
        )

        # Unchecked has_politician_link=True org (no registry entry, no cover clause/cand) -> is_diet=0
        _, _, diet_link_only, cl_link_only = infer_org_classification(
            {"is_diet_clause_1": 0, "is_diet_clause_2": 0},
            org_name="税理士による前原誠司後援会",
            has_politician_link=True,
            mic_registry=reg,
        )
        self.assertEqual((diet_link_only, cl_link_only), (0, ""))

        # Valid Diet candidate on cover -> is_diet=1
        _, _, diet_valid, _ = infer_org_classification(
            {
                "diet_candidate_name": "西川将人",
                "diet_public_office": "衆議院議員",
            },
            org_name="立憲民主党北海道第6区総支部",
            has_politician_link=False,
            mic_registry=reg,
        )
        self.assertEqual(diet_valid, 1)

    def test_fund_management_org_statutory_and_noise_filter(self) -> None:
        reg = load_mic_registry()
        for noisy in ("者 名", "名氏の者たし", "住所", "無 圖", "愛知県", "", "あ"):
            self.assertTrue(is_noise_fund_mgmt_notifier_name(noisy), f"expected fm noise: {noisy!r}")
        for real in ("矢野博之", "若井敦子", "鈴木 雅貴"):
            self.assertFalse(is_noise_fund_mgmt_notifier_name(real), f"expected real notifier: {real!r}")

        # Statutory rule: 政党の支部 cannot be a 資金管理団体
        cat_b, fm_b, _, _ = infer_org_classification(
            {"is_fund_mgmt_org": 1, "fund_mgmt_notifier_name": "鈴木 雅貴"},
            org_name="自由民主党岡山県第一選挙区支部",
            mic_registry=reg,
        )
        self.assertEqual((cat_b, fm_b), ("政党の支部", 0))

        # Statutory rule: 政党 cannot be a 資金管理団体
        cat_p, fm_p, _, _ = infer_org_classification(
            {"is_fund_mgmt_org": 1, "fund_mgmt_notifier_name": "玉木 雄一郎"},
            org_name="国民民主党",
            is_party_hq=True,
            mic_registry=reg,
        )
        self.assertEqual((cat_p, fm_p), ("政党", 0))

        # Noise notifier with is_fund_mgmt_org=0 -> is_fm == 0
        _, fm_noise, _, _ = infer_org_classification(
            {"is_fund_mgmt_org": 0, "fund_mgmt_notifier_name": "名氏の者たし"},
            org_name="テスト一般団体",
            mic_registry=reg,
        )
        self.assertEqual(fm_noise, 0)

        # Real notifier on その他の政治団体 -> is_fm == 1
        _, fm_real, _, _ = infer_org_classification(
            {"is_fund_mgmt_org": 0, "fund_mgmt_notifier_name": "鈴木 雅貴"},
            org_name="テスト後援会",
            mic_registry=reg,
        )
        self.assertEqual(fm_real, 1)


if __name__ == "__main__":
    unittest.main()
