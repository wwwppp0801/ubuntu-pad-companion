import contextlib
import io
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from pad_companion import cli, desktop


class DesktopTests(unittest.TestCase):
    def invoke(self, status, run):
        output = io.StringIO()
        with (
            patch.object(desktop.subprocess, "run", return_value=status) as systemctl,
            patch("builtins.input", return_value="") as prompt,
            contextlib.redirect_stdout(output),
        ):
            result = desktop.launch(run)
        prompt.assert_called_once()
        self.assertNotIn("shell", systemctl.call_args.kwargs)
        self.assertIn("Back + Start", output.getvalue())
        return result, output.getvalue()

    def test_active_service_does_not_launch_second_instance(self):
        run = Mock()
        result, output = self.invoke(
            SimpleNamespace(returncode=0, stdout="active\n"), run
        )
        self.assertEqual(result, 0)
        run.assert_not_called()
        self.assertIn("关闭本窗口不会停止后台", output)

    def test_inactive_runs_foreground_and_preserves_error(self):
        run = Mock(return_value=2)
        result, output = self.invoke(
            SimpleNamespace(returncode=3, stdout="inactive\n"), run
        )
        self.assertEqual(result, 2)
        run.assert_called_once()
        self.assertIn("Ctrl+C", output)

    def test_unavailable_service_manager_falls_back_to_foreground(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("systemctl", 5)):
            with (
                patch.object(desktop.subprocess, "run", side_effect=error),
                patch("builtins.input", side_effect=EOFError),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(desktop.launch(lambda: 0), 0)

    def test_cli_desktop_option_uses_same_execution_path(self):
        with (
            patch.object(cli, "execute", return_value=0) as execute,
            patch.object(desktop, "launch", side_effect=lambda run: run()),
        ):
            self.assertEqual(cli.main(["--desktop-launch", "--dry-run"]), 0)
        self.assertTrue(execute.call_args.args[0].dry_run)
