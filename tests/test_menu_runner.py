import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

try:
    from de_cli.menu_confirm import confirm_menu_run, slack_bot_token_in_env
    from de_cli.menu_pick import _fzf_pick
    from de_cli.registry import Tool
    from de_cli.runner import pause_after_tool
except ImportError:
    pause_after_tool = None
    _fzf_pick = None
    confirm_menu_run = None
    slack_bot_token_in_env = None
    Tool = None


class MenuRunnerTests(unittest.TestCase):
    def setUp(self):
        if pause_after_tool is None or _fzf_pick is None:
            raise unittest.SkipTest("de_cli requires .venv dependencies (rich, typer)")

    def test_pause_after_tool_enter_continues(self):
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value=""):
            self.assertTrue(pause_after_tool())

    def test_pause_after_tool_q_exits(self):
        with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", return_value="q"):
            self.assertFalse(pause_after_tool())

    def test_pause_after_tool_non_tty(self):
        with patch("sys.stdin.isatty", return_value=False):
            self.assertTrue(pause_after_tool())

    def test_slack_token_present_skips_confirm(self):
        tool = Tool(
            name="daily-pulse-smoke-est",
            description="smoke",
            script="scripts/run-local.sh",
            root="bi_applications",
            menu_requires_confirm=True,
        )
        with (
            patch("de_cli.menu_confirm.daily_pulse_smoke_ready", return_value=True),
            patch("builtins.input", side_effect=AssertionError("should not prompt")),
        ):
            self.assertTrue(confirm_menu_run(tool))

    def test_slack_token_missing_still_confirms(self):
        tool = Tool(
            name="daily-pulse-smoke-est",
            description="smoke",
            script="scripts/run-local.sh",
            root="bi_applications",
            menu_requires_confirm=True,
        )
        with (
            patch("de_cli.menu_confirm.daily_pulse_smoke_ready", return_value=False),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="n"),
        ):
            self.assertFalse(confirm_menu_run(tool))

    def test_slack_bot_token_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("# comment\nexport SLACK_BOT_TOKEN='xoxb-1'\n")
            self.assertTrue(slack_bot_token_in_env(env_file))
            env_file.write_text("SLACK_BOT_TOKEN=\n")
            self.assertFalse(slack_bot_token_in_env(env_file))
            env_file.write_text("OTHER=1\n")
            self.assertFalse(slack_bot_token_in_env(env_file))

    def test_run_tool_uses_de_venv_python_for_py_scripts(self):
        from de_cli.runner import run_tool

        tool = Tool(
            name="opp-formula-refresh",
            description="test",
            script=str(Path.home() / "de" / "scripts" / "opp_formula_refresh_menu.py"),
        )
        with patch("de_cli.runner.subprocess.call", return_value=0) as mock_call:
            run_tool(tool, ["--help"])
        cmd = mock_call.call_args[0][0]
        self.assertEqual(cmd[0], sys.executable)
        self.assertTrue(cmd[1].endswith("opp_formula_refresh_menu.py"))
        self.assertEqual(cmd[2], "--help")

    def test_pulse_smoke_waits_for_sigma_publish_before_running(self):
        from de_cli.registry import TOOLS
        from de_cli.runner import run_tool

        tool = next(tool for tool in TOOLS if tool.name == "daily-pulse-smoke-est")
        target = f"gui/{os.getuid()}/com.shawn.daily-pulse-sigma-publish"
        timeline = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run-local.sh"
            script.touch(mode=0o700)
            with (
                patch.object(Tool, "resolve_command", return_value=[str(script)]),
                patch("de_cli.runner.sys.platform", "darwin"),
                patch("de_cli.runner.subprocess.run") as launchctl,
                patch("de_cli.runner.subprocess.call", return_value=0) as smoke,
                patch("time.sleep"),
            ):
                timeline.attach_mock(launchctl, "launchctl")
                timeline.attach_mock(smoke, "smoke")
                launchctl.side_effect = [
                    subprocess.CompletedProcess([], 0, stdout="1234\n"),
                    subprocess.CompletedProcess(
                        [], 0, stdout="\tstate = running\n\tlast exit code = 0\n"
                    ),
                    subprocess.CompletedProcess(
                        [], 0, stdout="\tstate = not running\n\tlast exit code = 0\n"
                    ),
                ]
                self.assertEqual(run_tool(tool), 0)

        self.assertEqual(
            [(entry[0], entry.args[0]) for entry in timeline.mock_calls],
            [
                ("launchctl", ["/bin/launchctl", "kickstart", "-kp", target]),
                ("launchctl", ["/bin/launchctl", "print", target]),
                ("launchctl", ["/bin/launchctl", "print", target]),
                ("smoke", [str(script), "--smoke-est", "--hours", "24"]),
            ],
        )

    def test_failed_or_hung_sigma_publish_warns(self):
        from de_cli.runner import _refresh_sigma_snapshot

        for state, exit_code in [("not running", 1), ("running", 0)]:
            with (
                self.subTest(state=state),
                patch("de_cli.runner.subprocess.run") as launchctl,
                patch("de_cli.runner.time") as clock,
                patch("de_cli.runner.console") as output,
            ):
                clock.monotonic.side_effect = [0, 119, 119.5, 120]
                launchctl.side_effect = [
                    subprocess.CompletedProcess([], 0),
                    subprocess.CompletedProcess(
                        [], 0, stdout=f"\tstate = {state}\n\tlast exit code = {exit_code}\n"
                    ),
                ]
                _refresh_sigma_snapshot()
                self.assertEqual(launchctl.call_args.kwargs["timeout"], 1)
                if state == "running":
                    clock.sleep.assert_called_once_with(0.5)
                self.assertIn("may use an older snapshot", output.print.call_args.args[0])

    def test_smoke_help_does_not_refresh_sigma(self):
        from de_cli.registry import TOOLS
        from de_cli.runner import run_tool

        tool = next(tool for tool in TOOLS if tool.name == "daily-pulse-smoke-est")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "run-local.sh"
            script.touch(mode=0o700)
            with (
                patch.object(Tool, "resolve_command", return_value=[str(script)]),
                patch("de_cli.runner.sys.platform", "darwin"),
                patch("de_cli.runner.subprocess.run") as launchctl,
                patch("de_cli.runner.subprocess.call", return_value=0) as smoke,
            ):
                self.assertEqual(run_tool(tool, ["--smoke-est", "--help"]), 0)
                launchctl.assert_not_called()
                self.assertEqual(
                    smoke.call_args,
                    call([str(script), "--smoke-est", "--help"], cwd=None),
                )

    def test_fzf_pick_uses_no_mouse(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = "key\tdisplay\n"
            result = _fzf_pick(
                ["key\tdisplay"],
                header="hdr",
                prompt="prompt> ",
                border_label="Fivetran",
            )
            self.assertEqual(result, "key")
            cmd = mock_run.call_args[0][0]
            self.assertIn("--no-mouse", cmd)
            self.assertIn("--info=inline-right", cmd)
            self.assertIn("--header-border=bottom", cmd)
            self.assertIn("--border-label= Fivetran ", cmd)

    def test_single_group_menu_aligns_actions_without_repeating_the_group(self):
        from de_cli.runner import tool_menu_view

        tools = [
            Tool(
                name="fivetran",
                description="run",
                menu_summary="Run a dbt selector",
                argv=("fivetran",),
            ),
            Tool(
                name="fivetran-running",
                description="live",
                menu_summary="Show what is running",
                argv=("fivetran-running",),
            ),
            Tool(
                name="fivetran-transformations",
                description="jobs",
                menu_summary="Run a saved transformation",
                argv=("fivetran-transformations",),
            ),
        ]
        header, rows = tool_menu_view(tools, show_group=False, group_key="fivetran")
        self.assertIn("command", header.splitlines()[1])
        self.assertNotIn("fivetran-running", "\n".join(rows))
        self.assertNotIn("fivetran-transformations", "\n".join(rows))
        action_at = {
            row.index("  Run") if "  Run" in row else row.index("  Show") for row in rows
        }
        self.assertEqual(len(action_at), 1)
        self.assertIn("transformations  Run a saved transformation", rows)
        self.assertTrue(any(row.startswith("fivetran ") for row in rows))

    def test_sigma_menu_drops_the_prefix_and_aligns_actions(self):
        from de_cli.runner import tool_menu_view

        tools = [
            Tool(name="sigma", description="cli", menu_summary="Mint a token, then open the CLI", argv=("sigma",)),
            Tool(name="sigma-gtm-team", description="gtm", menu_summary="GTM Team (Teri Hatfield)", argv=("gtm",)),
            Tool(
                name="sigma-swap-data-model-connection",
                description="swap",
                menu_summary="Swap a connection or transfer a model",
                argv=("swap",),
            ),
        ]
        _header, rows = tool_menu_view(tools, show_group=False, group_key="sigma")
        text = "\n".join(rows)
        self.assertIn("sigma  ", text)
        self.assertIn("gtm-team", text)
        self.assertIn("swap-data-model-connection", text)
        self.assertNotIn("sigma-", text)
        action_column = len("swap-data-model-connection") + 2
        self.assertTrue(all(row[action_column - 2 : action_column] == "  " for row in rows))
        self.assertTrue(all(row[action_column] != " " for row in rows))


if __name__ == "__main__":
    unittest.main()
