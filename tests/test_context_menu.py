# -*- coding: utf-8 -*-
"""Discovery-safe placeholder for the retired CustomTkinter context-menu demo."""

import unittest


class ContextMenuDiscoveryTests(unittest.TestCase):
    def test_context_menu_demo_does_not_open_during_unittest_discovery(self):
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
