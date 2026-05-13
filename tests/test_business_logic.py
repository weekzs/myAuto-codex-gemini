# -*- coding: utf-8 -*-
"""Legacy business-logic smoke test placeholder.

The old Tkinter-era business layer imported top-level modules such as
``database`` and ``core.note_manager``. Those modules are not part of the
current PyQt video-note application, so unittest discovery should not fail when
the legacy layer is absent.
"""

import importlib
import unittest


class LegacyBusinessLogicAvailabilityTests(unittest.TestCase):
    def test_legacy_business_modules_are_optional(self):
        missing = []
        for module_name in (
            "database",
            "core.note_manager",
            "core.tag_manager",
            "core.search_engine",
            "core.version_manager",
        ):
            try:
                importlib.import_module(module_name)
            except ModuleNotFoundError:
                missing.append(module_name)

        if missing:
            self.skipTest(
                "Legacy business modules are not included in this application: "
                + ", ".join(missing)
            )


if __name__ == "__main__":
    unittest.main()
