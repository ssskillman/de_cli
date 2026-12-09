"""BI Apps menu entry for gcloud Application Default Credentials."""

from __future__ import annotations

import unittest


class GcloudAuthApplicationDefaultTests(unittest.TestCase):
    def test_registry_lists_the_bi_apps_command(self):
        from de_cli.menu_groups import group_blurb, menu_group_for_tool
        from de_cli.registry import find_tool

        tool = find_tool("gcloud-adc")
        assert tool is not None
        self.assertEqual(tool.name, "gcloud-auth-application-default")
        self.assertEqual(menu_group_for_tool(tool), "bi_apps")
        self.assertEqual(
            tool.menu_summary,
            "Gcloud ADC login for SFDC→NetSuite sync logs",
        )
        self.assertIn("localhost", tool.description)
        self.assertIn("GCP", tool.description)
        self.assertIn("Salesforce", tool.description)
        self.assertIn("NetSuite", tool.description)
        self.assertFalse(tool.menu_requires_confirm)
        self.assertEqual(
            tool.resolve_command(),
            ["gcloud", "auth", "application-default", "login"],
        )
        blurb = group_blurb("bi_apps") or ""
        self.assertIn("Application Default Credentials", blurb)


if __name__ == "__main__":
    unittest.main()
