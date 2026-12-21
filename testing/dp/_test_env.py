# -*- coding: utf-8 -*-
"""Shared test environment helpers for Data Platform unit & integration tests."""

import os
import unittest


def skip_if_live_abr_disabled():
    """Skip a test when --skip-live-abr / GIIN_SKIP_LIVE_ABR=1 is set."""
    return unittest.skipIf(
        os.environ.get("GIIN_SKIP_LIVE_ABR") == "1",
        "Skipped live ABR test (--skip-live-abr / GIIN_SKIP_LIVE_ABR=1)",
    )
