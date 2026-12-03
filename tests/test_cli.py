import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pad_companion import cli


class CliTests(unittest.TestCase):
    def test_help_does_not_require_evdev(self):
        stream = io.StringIO()
        with (
            contextlib.redirect_stdout(stream),
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("--dry-run", stream.getvalue())
        self.assertIn("默认暂停", stream.getvalue())

    def test_bad_duration_is_clean_error(self):
        for value in ("0", "-1", "nan", "inf"):
            with self.subTest(value=value), self.assertLogs(level="ERROR") as logs:
                self.assertEqual(cli.main(["--duration", value]), 2)
            self.assertIn("--duration", logs.output[0])

    def test_missing_config_is_clean_error(self):
        try:
            import evdev  # noqa: F401
        except ImportError:
            self.skipTest("未安装 evdev")
        with self.assertLogs(level="ERROR") as logs:
            self.assertEqual(cli.main(["--config", "/does-not-exist/pad.toml"]), 2)
        self.assertIn("无法读取配置", logs.output[0])

    def test_single_instance_and_signal_cleanup(self):
        try:
            from pad_companion import linux
        except ImportError:
            self.skipTest("未安装 evdev")
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            runtime.chmod(0o700)
            config = runtime / "config.toml"
            config.write_text("[general]\nstart_paused=true\n")
            args = ["--config", str(config), "--dry-run", "--duration", "0.01"]

            def nested(*unused, **kwargs):
                with self.assertLogs(level="ERROR") as logs:
                    self.assertEqual(cli.main(args), 2)
                self.assertIn("已有实例", logs.output[0])
                return 0

            with (
                patch.dict("os.environ", {"XDG_RUNTIME_DIR": folder}),
                patch.object(cli.os, "geteuid", return_value=1000),
                patch.object(linux, "run", side_effect=nested),
            ):
                self.assertEqual(cli.main(args), 0)
            with (
                patch.dict("os.environ", {"XDG_RUNTIME_DIR": folder}),
                patch.object(cli.os, "geteuid", return_value=1000),
                patch.object(linux, "run", return_value=0) as run,
            ):
                self.assertEqual(cli.main(args), 0)
                run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
