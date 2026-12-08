"""Chrome tab organizer in the Personal tools menu."""

from __future__ import annotations

import unittest
from pathlib import Path


class ChromeTabsMenuTests(unittest.TestCase):
    def test_registry_runs_chrome_tabs_in_personal(self):
        from de_cli.menu_groups import (
            group_blurb,
            menu_group_for_tool,
            menu_group_label,
        )
        from de_cli.registry import find_tool

        tool = find_tool("chrome-tabs")
        self.assertIsNotNone(tool)
        assert tool is not None
        self.assertEqual(tool.menu_summary, "Chrome tab organizer")
        self.assertEqual(tool.category, "personal")
        self.assertEqual(menu_group_for_tool(tool), "personal")
        self.assertEqual(menu_group_label("personal"), "Personal")
        self.assertFalse(tool.menu_requires_confirm)
        self.assertIsNone(tool.script)
        script = Path.home() / "chrome-tab-organizer" / "chrome-tabs.py"
        self.assertEqual(tool.resolve_command(), ["python3", str(script)])
        self.assertTrue(script.is_file())
        blurb = group_blurb("personal") or ""
        self.assertIn("Chrome tab organizer", blurb)
