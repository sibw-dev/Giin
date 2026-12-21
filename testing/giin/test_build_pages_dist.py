# -*- coding: utf-8 -*-
"""Unit tests for scripts/build_pages_dist.py."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_pages_dist


class TestBuildPagesDist(unittest.TestCase):
    def _populate_assets(self, root: Path) -> None:
        for rel in build_pages_dist.PUBLIC_ASSETS:
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_bytes(b"ok")

    def test_build_dist_copies_all_public_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "src"
            dist = Path(td) / "dist"
            self._populate_assets(root)
            build_pages_dist.build_dist(root_dir=str(root), dist_dir=str(dist))
            copied = sorted(p.name for p in dist.iterdir())
            self.assertEqual(copied, sorted(build_pages_dist.PUBLIC_ASSETS))

    def test_build_dist_fails_fast_on_missing_asset(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "src"
            dist = Path(td) / "dist"
            self._populate_assets(root)
            (root / "ogp.png").unlink()
            with self.assertRaises(FileNotFoundError):
                build_pages_dist.build_dist(root_dir=str(root), dist_dir=str(dist))

    def test_build_dist_fails_fast_on_oversized_asset(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "src"
            dist = Path(td) / "dist"
            self._populate_assets(root)
            (root / "data.js").write_bytes(b"x" * 1024)
            with patch.object(build_pages_dist, "MAX_FILE_BYTES", 512):
                with self.assertRaises(ValueError):
                    build_pages_dist.build_dist(root_dir=str(root), dist_dir=str(dist))


if __name__ == "__main__":
    unittest.main()
