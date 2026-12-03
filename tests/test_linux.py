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
from pad_companion.engine import AxisRange, Engine


class RecordingSink:
    """记录 run 循环实际写入的事件，用于验证暂停/重连的释放顺序。"""

    def __init__(self):
        self.events = []
        self.syncs = 0

    def key(self, key, down):
        self.events.append((key, down))

    def relative(self, name, value):
        self.events.append((name, value))

    def sync(self):
        self.syncs += 1

    def status(self, message):
        self.events.append(("status", message))

    def close(self):
        pass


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

    def test_reconnect_after_disconnect_reattaches_and_releases(self):
        first = unittest.mock.Mock(fd=5, name="手柄一", path="/dev/one")
        first.read.side_effect = OSError(errno.ENODEV, "已拔出")
        second = unittest.mock.Mock(fd=6, name="手柄二", path="/dev/two")
        second.read.return_value = []
        engine1 = unittest.mock.Mock(paused=False)
        engine2 = unittest.mock.Mock(paused=False)
        sink = unittest.mock.Mock()
        stopped = threading.Event()
        discovered = iter([first, second])
        select_calls = []

        def discover(unused):
            return next(discovered)

        def select(unused_read, unused_write, unused_error, unused_timeout):
            select_calls.append(1)
            if len(select_calls) == 1:
                return ([5], [], [])
            stopped.set()
            return ([], [], [])

        with (
            patch.object(linux, "Sink", return_value=sink),
            patch.object(linux, "discover", side_effect=discover),
            patch.object(linux, "attach", side_effect=[engine1, engine2]) as attach,
            patch.object(linux.select, "select", side_effect=select),
        ):
            self.assertEqual(linux.run(Config(), None, True, stopped), 0)

        self.assertEqual(attach.call_count, 2)
        self.assertIs(attach.call_args_list[0].args[0], first)
        self.assertIs(attach.call_args_list[1].args[0], second)
        engine1.reset.assert_called_once()
        engine2.reset.assert_called_once()
        first.close.assert_called_once()
        second.close.assert_called_once()
        sink.close.assert_called_once()

    def test_pause_chord_in_event_loop_releases_held_output(self):
        device = unittest.mock.Mock(fd=5, name="测试手柄", path="/dev/test")
        device.read.return_value = [
            SimpleNamespace(type=ec.EV_KEY, code=ec.BTN_SOUTH, value=1),
            SimpleNamespace(type=ec.EV_SYN, code=ec.SYN_REPORT, value=0),
            SimpleNamespace(type=ec.EV_KEY, code=ec.BTN_SELECT, value=1),
            SimpleNamespace(type=ec.EV_SYN, code=ec.SYN_REPORT, value=0),
            SimpleNamespace(type=ec.EV_KEY, code=ec.BTN_START, value=1),
            SimpleNamespace(type=ec.EV_SYN, code=ec.SYN_REPORT, value=0),
        ]
        sink = RecordingSink()
        cfg = Config(start_paused=False, smoothing_ms=0)
        engine = Engine(
            cfg,
            {
                name: AxisRange(-100, 100)
                for name in ("ABS_X", "ABS_Y", "ABS_RX", "ABS_RY")
            },
            sink,
        )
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
            self.assertEqual(linux.run(cfg, None, True, stopped), 0)

        self.assertTrue(engine.paused)
        self.assertFalse(engine.held)
        self.assertEqual(sink.events.count(("BTN_LEFT", True)), 1)
        self.assertEqual(sink.events.count(("BTN_LEFT", False)), 1)
        self.assertLess(
            sink.events.index(("BTN_LEFT", True)),
            sink.events.index(("BTN_LEFT", False)),
        )
        self.assertIn(("status", "已暂停"), sink.events)
        self.assertFalse(
            any(event[0] in {"BTN_SELECT", "BTN_START"} for event in sink.events)
        )

    def test_sync_state_inhibits_active_buttons_and_reads_hat(self):
        cfg = Config(start_paused=False)
        sink = unittest.mock.Mock()
        axes = {
            name: AxisRange(-32768, 32767, 128)
            for name in (
                "ABS_X",
                "ABS_Y",
                "ABS_RX",
                "ABS_RY",
                "ABS_HAT0X",
                "ABS_HAT0Y",
            )
        }
        engine = Engine(cfg, axes, sink)
        values = {
            ec.ABS_X: -32768,
            ec.ABS_Y: 0,
            ec.ABS_RX: 0,
            ec.ABS_RY: 32767,
            ec.ABS_HAT0X: -1,
            ec.ABS_HAT0Y: 1,
        }
        device = unittest.mock.Mock()
        device.active_keys.return_value = [ec.BTN_SOUTH]

        def absinfo(code):
            return SimpleNamespace(value=values[code])

        device.absinfo.side_effect = absinfo
        linux.sync_state(device, engine, cfg)

        self.assertEqual(engine.buttons, {"BTN_SOUTH", "HAT_LEFT", "HAT_DOWN"})
        self.assertEqual(engine.blocked, {"BTN_SOUTH", "HAT_LEFT", "HAT_DOWN"})
        self.assertEqual(engine.values["ABS_X"], -32768)
        self.assertEqual(engine.values["ABS_RY"], 32767)
        self.assertEqual(engine.values["ABS_HAT0X"], -1)
        self.assertEqual(engine.values["ABS_HAT0Y"], 1)
        engine.button("BTN_SOUTH", True)
        sink.key.assert_not_called()
        engine.button("BTN_SOUTH", False)
        engine.button("BTN_SOUTH", True)
        sink.key.assert_called_once_with("BTN_LEFT", True)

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
