import errno
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    from evdev import ecodes as ec
    from pad_companion import linux
except ImportError:
    ec = None

from pad_companion.config import Config, ConfigError


@unittest.skipIf(ec is None, "未安装 evdev；纯逻辑测试不受影响")
class LinuxTests(unittest.TestCase):
    def test_device_filter(self):
        caps = {ec.EV_KEY: [ec.BTN_SOUTH], ec.EV_ABS: [ec.ABS_X, ec.ABS_Y]}
        self.assertTrue(linux.is_gamepad(caps))
        caps[ec.EV_KEY].append(ec.KEY_A)
        self.assertFalse(linux.is_gamepad(caps))
        caps[ec.EV_KEY] = [ec.BTN_SOUTH, ec.KEY_OK]
        self.assertFalse(linux.is_gamepad(caps))
        self.assertFalse(linux.is_gamepad({ec.EV_KEY: [ec.KEY_A]}))

    def test_default_output_and_invalid_names(self):
        self.assertIn(ec.BTN_LEFT, linux.validate_names(Config()))
        for cfg in (
            Config(buttons={"KEY_A": "KEY_B"}),
            Config(buttons={"BTN_SOUTH": "BTN_SOUTH"}),
            Config(buttons={"BTN_SOUTH": "KEY_A+KEY_A"}),
            Config(left_x="not-an-axis"),
        ):
            with self.assertRaises(ConfigError):
                linux.validate_names(cfg)

    def test_aliases_cannot_bypass_toggle_conflict(self):
        for cfg in (
            Config(toggle=("BTN_SOUTH", "BTN_A")),
            Config(toggle=("BTN_A", "BTN_START")),
            Config(buttons={"BTN_SOUTH": "BTN_LEFT", "BTN_A": "BTN_RIGHT"}),
            Config(buttons={"BTN_SOUTH": "KEY_MAX"}),
            Config(toggle=("HAT_LEFT", "HAT_RIGHT")),
        ):
            with self.assertRaises(ConfigError):
                linux.validate_names(cfg)

    def test_discovery_skips_permission_denied(self):
        with (
            patch.object(linux, "candidates", return_value=["/one", "/two"]),
            patch.object(
                linux,
                "open_gamepad",
                side_effect=[PermissionError(errno.EACCES, "拒绝"), "pad"],
            ),
        ):
            self.assertEqual(linux.discover(), "pad")

    def test_explicit_non_gamepad_rejected(self):
        with (
            patch.object(linux, "open_gamepad", return_value=None),
            self.assertRaises(ConfigError),
        ):
            linux.discover("/dev/not-pad")

    def test_dry_run_never_creates_uinput(self):
        with patch.object(linux, "UInput", side_effect=AssertionError("不允许注入")):
            sink = linux.Sink({ec.BTN_LEFT}, True)
            sink.key("BTN_LEFT", True)
            sink.relative("REL_X", 2)
            sink.sync()
            sink.close()

    def test_virtual_device_advertises_recognizable_keyboard_and_mouse(self):
        with patch.object(linux, "UInput") as factory:
            sink = linux.Sink(set(), False)
            capabilities = factory.call_args.args[0]
            self.assertIn(ec.KEY_A, capabilities[ec.EV_KEY])
            self.assertIn(ec.KEY_Z, capabilities[ec.EV_KEY])
            self.assertIn(ec.BTN_LEFT, capabilities[ec.EV_KEY])
            self.assertIn(ec.REL_X, capabilities[ec.EV_REL])
            sink.close()
            factory.return_value.close.assert_called_once()

    def test_invalid_candidate_closed(self):
        device = unittest.mock.Mock()
        device.capabilities.return_value = {}
        with patch.object(linux, "InputDevice", return_value=device):
            self.assertIsNone(linux.open_gamepad("/dev/not-pad"))
        device.close.assert_called_once()

    def test_missing_axis_rejected(self):
        device = unittest.mock.Mock()
        device.capabilities.return_value = {
            ec.EV_ABS: [(ec.ABS_X, SimpleNamespace(min=-1, max=1, flat=0))]
        }
        with self.assertRaises(ConfigError):
            linux.attach(device, Config(), unittest.mock.Mock())

    def test_disconnect_releases_and_closes(self):
        device = unittest.mock.Mock(fd=5, name="测试手柄", path="/dev/test")
        device.read.side_effect = OSError(errno.ENODEV, "已拔出")
        sink = unittest.mock.Mock()
        engine = unittest.mock.Mock(paused=False)
        stopped = threading.Event()

        def discover(unused):
            stopped.set()
            return device

        with (
            patch.object(linux, "Sink", return_value=sink),
            patch.object(linux, "discover", side_effect=discover),
            patch.object(linux, "attach", return_value=engine),
            patch.object(linux.select, "select", return_value=([5], [], [])),
        ):
            self.assertEqual(linux.run(Config(), None, True, stopped), 0)
        engine.reset.assert_called_once()
        device.close.assert_called_once()
        sink.close.assert_called_once()

    def test_dropped_events_resync_without_injecting_stale_press(self):
        device = unittest.mock.Mock(fd=5, name="测试手柄", path="/dev/test")
        device.read.return_value = [
            SimpleNamespace(type=ec.EV_SYN, code=ec.SYN_DROPPED, value=0),
            SimpleNamespace(type=ec.EV_KEY, code=ec.BTN_SOUTH, value=1),
            SimpleNamespace(type=ec.EV_SYN, code=ec.SYN_REPORT, value=0),
        ]
        sink = unittest.mock.Mock()
        engine = unittest.mock.Mock(paused=False)
        stopped = threading.Event()

        def discover(unused):
            stopped.set()
            return device

        with (
            patch.object(linux, "Sink", return_value=sink),
            patch.object(linux, "discover", side_effect=discover),
            patch.object(linux, "attach", return_value=engine),
            patch.object(linux, "sync_state") as sync,
            patch.object(linux.select, "select", return_value=([5], [], [])),
        ):
            self.assertEqual(linux.run(Config(), None, True, stopped), 0)
        engine.release_all.assert_called_once()
        engine.button.assert_not_called()
        sync.assert_called_once_with(device, engine, unittest.mock.ANY)
        engine.reset.assert_called_once()
        sink.close.assert_called_once()

    def test_exception_still_releases_and_closes(self):
        device = unittest.mock.Mock(fd=5, name="测试手柄", path="/dev/test")
        sink = unittest.mock.Mock()
        engine = unittest.mock.Mock(paused=False)
        with (
            patch.object(linux, "Sink", return_value=sink),
            patch.object(linux, "discover", return_value=device),
            patch.object(linux, "attach", return_value=engine),
            patch.object(
                linux.select, "select", side_effect=OSError(errno.EPERM, "失败")
            ),
            self.assertRaises(OSError),
        ):
            linux.run(Config(), None, True, threading.Event())
        engine.reset.assert_called_once()
        device.close.assert_called_once()
        sink.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
