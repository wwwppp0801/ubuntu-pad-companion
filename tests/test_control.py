import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from pad_companion.config import Config
from pad_companion.control import Control, read_speed, request, save_speed


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(
            os.environ, XDG_RUNTIME_DIR=str(self.root), XDG_CONFIG_HOME=str(self.root)
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_settings_preserve_toml_and_validate(self):
        toml = self.root / "ubuntu-pad-companion/config.toml"
        toml.parent.mkdir()
        toml.write_text('[buttons]\nBTN_SOUTH="KEY_ENTER"\n')
        before = toml.read_bytes()
        save_speed(1600)
        self.assertEqual(read_speed(1100), 1600)
        self.assertEqual(toml.read_bytes(), before)
        self.assertEqual(
            (toml.parent / "gui-settings.json").stat().st_mode & 0o777, 0o600
        )
        for bad in (True, 0, 5001, float("nan"), "1000"):
            with self.assertRaises(ValueError):
                save_speed(bad)

    def test_poll_releases_toggle_and_stop_and_updates_from_engine(self):
        cfg = Config()
        stop = threading.Event()
        control = Control(cfg, stop)
        self.addCleanup(control.close)
        engine = Mock(paused=True, buttons={"BTN_SOUTH"}, blocked=set())
        answer = queue.Queue()
        control.pending.put(({"op": "toggle"}, answer))
        control.poll(engine, None)
        engine.release_all.assert_called_once()
        self.assertFalse(answer.get()["paused"])
        self.assertIn("BTN_SOUTH", engine.blocked)
        control.pending.put(({"op": "speed", "value": 2000}, answer))
        control.poll(engine, None)
        self.assertEqual(answer.get()["speed"], 2000)
        control.pending.put(({"op": "stop"}, answer))
        control.poll(engine, None)
        engine.reset.assert_called_once()
        self.assertTrue(stop.is_set())

    def test_real_socket_and_cleanup(self):
        control = Control(Config(), threading.Event())
        path = control.path
        done = threading.Event()

        def poll():
            while not done.wait(0.01):
                control.poll(None, None)

        thread = threading.Thread(target=poll)
        thread.start()
        try:
            self.assertTrue(request()["paused"])
            self.assertEqual(request("speed", 1500)["speed"], 1500)
            with self.assertRaises(ValueError):
                request("arbitrary-command")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        finally:
            done.set()
            thread.join()
            control.close()
        self.assertFalse(path.exists())

    @unittest.skipIf(os.geteuid() == 0, "CLI 拒绝 root")
    def test_backend_process_ipc_without_input_injection(self):
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "pad_companion",
                "--dry-run",
                "--device",
                "/dev/input/pad-test-missing",
                "--duration",
                "8",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 4
            while (
                not (self.root / "ubuntu-pad-companion.sock").exists()
                and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            self.assertTrue(request()["paused"])
            self.assertFalse(request("toggle")["paused"])
            self.assertEqual(request("speed", 1800)["speed"], 1800)
            request("stop")
            self.assertEqual(process.wait(timeout=4), 0)
            self.assertFalse((self.root / "ubuntu-pad-companion.sock").exists())
        finally:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=5)
