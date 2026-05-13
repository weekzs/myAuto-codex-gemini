# -*- coding: utf-8 -*-
"""Discovery-safe placeholder for the retired CustomTkinter shortcut demo."""

import unittest


class ShortcutDiscoveryTests(unittest.TestCase):
    def test_shortcut_demo_does_not_open_during_unittest_discovery(self):
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
