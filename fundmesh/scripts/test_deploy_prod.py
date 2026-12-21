#!/usr/bin/env python3
"""Unit tests for scripts/deploy_prod.py plan construction."""

import os
import sys
import unittest

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import deploy_prod  # noqa: E402


class TestDeployProd(unittest.TestCase):
    def test_no_db_plan_excludes_all_d1_steps(self) -> None:
        plan = deploy_prod.build_deploy_plan(no_db=True, dry_run=False)
        names = [s["name"] for s in plan]
        self.assertEqual(names, ["export_public", "build", "swap_dist_data", "verify_public", "wrangler_deploy"])

        export_cmd = [str(x) for x in plan[0]["cmd"]]
        self.assertIn("--target", export_cmd)
        self.assertIn("public", export_cmd)
        self.assertIn("--static-only", export_cmd)

        joined_all = " ".join(
            " ".join(str(x) for x in s["cmd"])
            for s in plan
            if "cmd" in s
        )
        self.assertNotIn("seed_d1.py", joined_all)
        self.assertNotIn("d1 execute", joined_all)

    def test_with_db_diff_plan_includes_remote_seed(self) -> None:
        plan = deploy_prod.build_deploy_plan(no_db=False, full_db=False, dry_run=False)
        names = [s["name"] for s in plan]
        self.assertEqual(
            names,
            ["export_public", "build", "swap_dist_data", "verify_public", "wrangler_deploy", "seed_d1_remote"],
        )
        export_cmd = [str(x) for x in plan[0]["cmd"]]
        self.assertIn("--diff", export_cmd)
        self.assertNotIn("--static-only", export_cmd)

        seed_cmd = [str(x) for x in plan[-1]["cmd"]]
        self.assertIn("--remote", seed_cmd)
        self.assertIn("--diff", seed_cmd)

    def test_dry_run_skips_deploy_and_seed(self) -> None:
        plan = deploy_prod.build_deploy_plan(no_db=False, dry_run=True)
        names = [s["name"] for s in plan]
        self.assertNotIn("wrangler_deploy", names)
        self.assertNotIn("seed_d1_remote", names)


if __name__ == "__main__":
    unittest.main()
