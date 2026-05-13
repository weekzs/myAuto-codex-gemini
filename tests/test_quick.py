# -*- coding: utf-8 -*-
"""Quick offline sanity checks for test discovery."""

import unittest


class QuickSanityTests(unittest.TestCase):
    def test_unittest_discovery_is_offline(self):
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
