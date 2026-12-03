import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="手柄 测试 ")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            XDG_DATA_HOME=str(self.home / "data"),
            XDG_CONFIG_HOME=str(self.home / "config"),
            PAD_COMPANION_ALLOW_ROOT_TEST="1",
        )

    def run_install(self, *args, success=True):
        result = subprocess.run(
            ["bash", str(ROOT / "install.sh"), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_dry_run_no_writes(self):
        self.run_install("--dry-run", "--no-systemctl")
        self.run_install("--system", "--dry-run", "--destdir", str(self.home / "sys"))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_system_idempotent_and_uninstall(self):
        target = self.home / "sys"
        self.run_install("--system", "--destdir", str(target))
        rules = target / "etc/udev/rules.d/70-ubuntu-pad-companion.rules"
        first = rules.read_bytes()
        self.assertIn(b"ID_INPUT_JOYSTICK", first)
        self.assertNotIn(b"GROUP=", first)
        self.run_install("--system", "--destdir", str(target))
        self.assertEqual(rules.read_bytes(), first)
        self.run_install("--system", "--uninstall", "--destdir", str(target))
        self.run_install("--system", "--uninstall", "--destdir", str(target))
        self.assertFalse(rules.exists())

    def test_refuses_unowned_system_config(self):
        target = self.home / "sys"
        rules = target / "etc/udev/rules.d/70-ubuntu-pad-companion.rules"
        rules.parent.mkdir(parents=True)
        rules.write_text("# another project\n")
        self.run_install("--system", "--destdir", str(target), success=False)
        self.assertEqual(rules.read_text(), "# another project\n")

    def test_user_install_idempotent_and_preserves_config(self):
        try:
            import evdev  # noqa: F401
        except ImportError:
            self.skipTest("用户安装需要 evdev")
        self.run_install("--no-systemctl")
        config = self.home / "config/ubuntu-pad-companion/config.toml"
        config.write_text("[general]\nstart_paused=true\n")
        self.run_install("--no-systemctl")
        launcher = self.home / ".local/bin/ubuntu-pad-companion"
        desktop = (
            self.home / "data/applications/org.wwwppp0801.UbuntuPadCompanion.desktop"
        )
        icon = (
            self.home
            / "data/icons/hicolor/scalable/apps/org.wwwppp0801.UbuntuPadCompanion.svg"
        )
        self.assertTrue(icon.is_file())
        text = desktop.read_text()
        icon_value = next(
            line.removeprefix("Icon=")
            for line in text.splitlines()
            if line.startswith("Icon=")
        )
        self.assertEqual(icon_value, str(icon).replace(" ", r"\s"))
        self.assertNotIn('Icon="', text)
        self.assertEqual(Path(icon_value.replace(r"\s", " ")), icon)
        self.assertTrue(Path(icon_value.replace(r"\s", " ")).is_file())
        self.assertIn(f'Exec="{launcher}" --gui', text)
        self.assertIn("Terminal=false", text)
        self.assertNotIn("Exec=/usr/bin/", text)
        result = subprocess.run(
            [str(launcher), "--help"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--dry-run", result.stdout)
        self.run_install("--uninstall", "--no-systemctl")
        self.run_install("--uninstall", "--no-systemctl")
        self.assertTrue(config.exists())
        self.assertFalse(launcher.exists())
        self.assertFalse(desktop.exists())
        self.assertFalse(icon.exists())
        self.assertFalse((self.home / "data/ubuntu-pad-companion").exists())

    def test_refuses_unknown_app_directory(self):
        directory = self.home / "data/ubuntu-pad-companion"
        directory.mkdir(parents=True)
        (directory / "keep").write_text("keep")
        self.run_install("--no-systemctl", success=False)
        self.assertEqual((directory / "keep").read_text(), "keep")

    def test_refuses_unowned_desktop_entry(self):
        entry = (
            self.home / "data/applications/org.wwwppp0801.UbuntuPadCompanion.desktop"
        )
        entry.parent.mkdir(parents=True)
        entry.write_text("[Desktop Entry]\nName=其他应用\n")
        self.run_install("--no-systemctl", success=False)
        self.assertIn("其他应用", entry.read_text())


if __name__ == "__main__":
    unittest.main()
