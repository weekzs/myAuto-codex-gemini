# -*- coding: utf-8 -*-
"""Offline summary-module smoke tests."""

import tempfile
import unittest
from pathlib import Path

from src.summarizer.ai_summarizer import AISummarizer


class DummySettings:
    api_key = ""
    api_base_url = "https://api.deepseek.com"
    model = "deepseek-chat"

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    def get(self, key, default=None):
        return default


class SummarySmokeTests(unittest.TestCase):
    def test_summarizer_reports_missing_api_key_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            summarizer = AISummarizer(DummySettings(Path(tmp)))

            self.assertFalse(summarizer._init_client())
            self.assertIsNone(summarizer.client)


if __name__ == "__main__":
    unittest.main()
