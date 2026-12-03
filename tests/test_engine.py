import unittest

from pad_companion.config import Config
from pad_companion.engine import AxisRange, Engine


class Sink:
    def __init__(self):
        self.events = []

    def key(self, key, down):
        self.events.append((key, down))

    def relative(self, name, value):
        self.events.append((name, value))

    def sync(self):
        pass

    def status(self, message):
        self.events.append(("status", message))


class AxisTests(unittest.TestCase):
    def test_real_ranges_and_flat(self):
        for axis in (AxisRange(-32768, 32767, 128), AxisRange(0, 255, 2)):
            self.assertAlmostEqual(axis.normalize(axis.minimum, 0.15), -1)
            self.assertAlmostEqual(axis.normalize(axis.maximum, 0.15), 1)
            self.assertEqual(
                axis.normalize((axis.minimum + axis.maximum) // 2, 0.15), 0
            )
        self.assertEqual(AxisRange(-100, 100, 30).normalize(29, 0.1), 0)
        self.assertEqual(AxisRange(5, 5).normalize(5, 0.1), 0)

    def test_clamping_and_deadzone(self):
        axis = AxisRange(-100, 100)
        self.assertEqual(axis.normalize(1000, 0.1), 1)
        self.assertEqual(axis.normalize(-10, 0.1), 0)
        self.assertAlmostEqual(axis.normalize(55, 0.1), 0.5)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.sink = Sink()
        self.cfg = Config(
            start_paused=False, smoothing_ms=0, pointer_speed=1000, acceleration=1
        )
        self.engine = Engine(
            self.cfg,
            {
                name: AxisRange(-100, 100)
                for name in ("ABS_X", "ABS_Y", "ABS_RX", "ABS_RY")
            },
            self.sink,
        )

    def test_buttons_hold_and_repeat(self):
        self.engine.button("BTN_SOUTH", True)
        self.engine.button("BTN_SOUTH", True)
        self.engine.button("BTN_SOUTH", False)
        self.assertEqual(self.sink.events, [("BTN_LEFT", True), ("BTN_LEFT", False)])

    def test_shared_modifier_reference_count(self):
        self.engine.button("BTN_TL", True)
        self.engine.button("BTN_TR", True)
        self.engine.button("BTN_TL", False)
        self.assertEqual(self.engine.held["KEY_LEFTCTRL"], 1)
        self.assertNotIn(("KEY_LEFTCTRL", False), self.sink.events)
        self.engine.button("BTN_TR", False)
        self.assertEqual(self.sink.events[-1], ("KEY_LEFTCTRL", False))
        self.assertFalse(self.engine.held)

    def test_pause_releases_and_latches(self):
        self.engine.button("BTN_SOUTH", True)
        self.engine.button("BTN_SELECT", True)
        self.engine.button("BTN_START", True)
        self.assertTrue(self.engine.paused)
        self.assertFalse(self.engine.held)
        self.assertIn(("BTN_LEFT", False), self.sink.events)
        self.engine.button("BTN_START", True)
        self.assertTrue(self.engine.paused)
        self.engine.button("BTN_START", False)
        self.engine.button("BTN_SELECT", False)
        self.engine.button("BTN_SELECT", True)
        self.engine.button("BTN_START", True)
        self.assertFalse(self.engine.paused)
        self.assertFalse(self.engine.held)
        self.engine.button("BTN_SOUTH", False)
        self.engine.button("BTN_SOUTH", True)
        self.assertEqual(self.engine.held["BTN_LEFT"], 1)

    def test_default_paused_no_output(self):
        self.engine.paused = True
        self.engine.axis("ABS_X", 100)
        self.engine.button("BTN_SOUTH", True)
        self.engine.tick(0.02)
        self.assertEqual(self.sink.events, [])

    def test_fractional_motion_scroll_and_elapsed_clamp(self):
        self.engine.axis("ABS_X", 100)
        self.engine.axis("ABS_RY", 100)
        self.engine.tick(5)
        self.assertIn(("REL_X", 50), self.sink.events)
        self.engine.tick(0.05)
        self.assertIn(("REL_WHEEL", -1), self.sink.events)

    def test_diagonal_speed_bounded(self):
        self.engine.axis("ABS_X", 100)
        self.engine.axis("ABS_Y", 100)
        self.engine.tick(0.05)
        self.assertIn(("REL_X", 35), self.sink.events)
        self.assertIn(("REL_Y", 35), self.sink.events)

    def test_hat_releases_on_direction_change(self):
        self.engine.axis("ABS_HAT0X", -1)
        self.engine.axis("ABS_HAT0X", 1)
        self.engine.axis("ABS_HAT0X", 0)
        self.assertEqual(
            self.sink.events,
            [
                ("KEY_LEFT", True),
                ("KEY_LEFT", False),
                ("KEY_RIGHT", True),
                ("KEY_RIGHT", False),
            ],
        )

    def test_reset_releases_everything_and_clears_motion(self):
        self.engine.button("BTN_TL", True)
        self.engine.axis("ABS_X", 100)
        self.engine.reset()
        self.assertFalse(self.engine.held)
        self.assertFalse(self.engine.values)
        self.assertFalse(self.engine.buttons)
        self.assertEqual(
            self.sink.events[-2:], [("KEY_PAGEUP", False), ("KEY_LEFTCTRL", False)]
        )

    def test_resync_inhibits_held_buttons(self):
        self.engine.inhibit({"BTN_SOUTH", "BTN_SELECT", "BTN_START"})
        self.engine.button("BTN_SOUTH", True)
        self.assertFalse(self.engine.held)
        self.engine.button("BTN_START", False)
        self.engine.button("BTN_START", True)
        self.assertFalse(self.engine.paused)
        self.engine.button("BTN_SOUTH", False)
        self.engine.button("BTN_SOUTH", True)
        self.assertEqual(self.engine.held["BTN_LEFT"], 1)

    def test_smoothing_converges(self):
        self.cfg.smoothing_ms = 35
        self.engine.axis("ABS_X", 100)
        self.engine.tick(0.01)
        self.assertGreater(self.engine.velocity[0], 0)
        self.assertLess(self.engine.velocity[0], 1000)
        self.engine.axis("ABS_X", 0)
        for _ in range(100):
            self.engine.tick(0.01)
        self.assertLess(self.engine.velocity[0], 0.001)


if __name__ == "__main__":
    unittest.main()
