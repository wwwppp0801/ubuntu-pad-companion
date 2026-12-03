from pathlib import Path
import tempfile
import unittest

from pad_companion.config import ConfigError, load_config

ROOT = Path(__file__).resolve().parents[1]


class ConfigTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text(text)
            return load_config(path)

    def test_example(self):
        cfg = load_config(ROOT / "config.example.toml")
        self.assertTrue(cfg.start_paused)
        self.assertEqual(cfg.buttons["BTN_SOUTH"], "BTN_LEFT")

    def test_partial_override(self):
        cfg = self.load('[buttons]\nBTN_SOUTH = ""\n')
        self.assertEqual(cfg.buttons["BTN_SOUTH"], "")
        self.assertEqual(cfg.buttons["BTN_EAST"], "BTN_RIGHT")

    def test_invalid_configs(self):
        for text in (
            "[unknown]",
            "[pointer]\ndeadzone=1",
            "[general]\ntick_hz=true",
            "[general]\nstart_paused=1",
            "[general]\ntoggle=[]",
            "[general]\ntoggle=[1,2]",
            '[general]\ntoggle=["BTN_START","BTN_START"]',
            '[general]\ntoggle=["BTN_SOUTH","BTN_START"]',
            "[pointer]\nacceleration=nan",
            '[axes]\nleft_x="ABS_Y"',
            "[buttons]\nBTN_SOUTH=1",
            "general=1",
            "[general]\nunknown=1",
            "[",
        ):
            with self.subTest(text=text), self.assertRaises(ConfigError):
                self.load(text)

    def test_missing_path(self):
        with self.assertRaises(ConfigError):
            load_config(Path("/does-not-exist/companion.toml"))


if __name__ == "__main__":
    unittest.main()
