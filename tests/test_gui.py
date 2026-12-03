import unittest
from unittest.mock import Mock, patch

try:
    from pad_companion.gui import Application
except (ImportError, ValueError):
    Application = None


@unittest.skipIf(Application is None, "未安装 GTK4/libadwaita")
class GuiTests(unittest.TestCase):
    def test_start_uses_fixed_user_service(self):
        app = Application()
        with (
            patch.object(app, "systemctl") as systemctl,
            patch(
                "pad_companion.gui.request",
                side_effect=[FileNotFoundError(), {"running": True}],
            ),
        ):
            self.assertTrue(app.work("start", None)["running"])
        systemctl.assert_called_once_with("start")
        app.pool.shutdown()

    def test_exit_stops_mapping_and_service(self):
        app = Application()
        with (
            patch.object(app, "systemctl") as systemctl,
            patch("pad_companion.gui.request") as request,
        ):
            self.assertTrue(app.work("quit", None)["quit"])
        request.assert_called_once_with("stop")
        systemctl.assert_called_once_with("stop")
        app.pool.shutdown()

    def test_start_reuses_existing_mapping(self):
        app = Application()
        with (
            patch.object(app, "systemctl") as systemctl,
            patch("pad_companion.gui.request", return_value={"running": True}),
        ):
            self.assertTrue(app.work("start", None)["running"])
        systemctl.assert_not_called()
        app.pool.shutdown()

    def test_no_tray_close_requests_exit_not_hide(self):
        app = Application()
        with patch.object(app, "submit") as submit:
            self.assertTrue(app.close_window())
        submit.assert_called_once_with("quit")
        app.pool.shutdown()

    def test_tray_close_hides_window(self):
        app = Application()
        app.tray_available = True
        app.window = Mock()
        self.assertTrue(app.close_window())
        app.window.set_visible.assert_called_once_with(False)
        app.pool.shutdown()

    def test_exit_without_installed_service_or_backend_is_allowed(self):
        app = Application()
        with (
            patch.object(app, "systemctl", side_effect=ValueError("未安装")),
            patch("pad_companion.gui.request", side_effect=FileNotFoundError),
        ):
            self.assertTrue(app.work("quit", None)["quit"])
        app.pool.shutdown()

    def test_speed_can_be_saved_while_backend_stopped(self):
        app = Application()
        with (
            patch("pad_companion.gui.request", side_effect=FileNotFoundError),
            patch("pad_companion.gui.save_speed") as save,
            patch("pad_companion.gui.read_speed", return_value=1600),
            patch("pad_companion.gui.subprocess.run") as process,
        ):
            process.return_value.stdout = "inactive"
            self.assertEqual(app.work("speed", 1600)["speed"], 1600)
        save.assert_called_once_with(1600)
        app.pool.shutdown()
