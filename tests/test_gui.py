import unittest
from unittest.mock import Mock, patch
from concurrent.futures import Future

try:
    from pad_companion.gui import Application
except (ImportError, ValueError):
    Application = None


@unittest.skipIf(Application is None, "未安装 GTK4/libadwaita")
class GuiTests(unittest.TestCase):
    def queue_app(self):
        app = Application()
        app.pool.shutdown()
        app.pool = Mock()
        app.status = Mock()
        app.detail = Mock()
        app.window = Mock()
        app.scale = Mock()
        app.scale.has_focus.return_value = False
        self.addCleanup(app.pool.shutdown)
        return app

    def complete(self, app, state=None, error=None):
        future = Future()
        if error:
            future.set_exception(error)
        else:
            future.set_result(
                state or {"running": True, "paused": True, "device": "", "speed": 1100}
            )
        app.finished(future)

    def test_busy_tray_actions_run_without_second_click(self):
        app = self.queue_app()
        app.submit("status")
        app.tray_action(2)
        app.tray_action(3)
        for _ in range(5):
            app.submit("status")
        self.assertEqual(app.operations, [("start", None), ("toggle", None)])
        self.complete(app)
        self.assertEqual(app.active_operation, "start")
        self.complete(app)
        self.assertEqual(app.active_operation, "toggle")
        self.complete(app)
        self.assertEqual(
            [call.args[1] for call in app.pool.submit.call_args_list],
            ["status", "start", "toggle"],
        )

    def test_busy_tray_sensitivity_last_choice_wins(self):
        app = self.queue_app()
        app.submit("status")
        app.tray_action(7)
        app.tray_action(5)
        self.assertEqual(app.operations, [("speed", 600)])
        self.complete(app)
        self.assertEqual(app.pool.submit.call_args.args[1:], ("speed", 600))

    def test_quit_cancels_queue_and_rejects_later_start(self):
        app = self.queue_app()
        app.submit("status")
        app.submit("start")
        app.submit("toggle")
        app.tray_action(8)
        app.submit("start")
        app.submit("speed", 2000)
        app.submit("status")
        self.assertEqual(app.operations, [("quit", None)])
        self.complete(app)
        self.assertEqual(app.active_operation, "quit")
        with patch.object(app, "quit") as quit_app:
            self.complete(app, {"quit": True})
        quit_app.assert_called_once()
        app.submit("start")
        self.assertTrue(app.quitting)
        self.assertFalse(app.operations)
        self.assertEqual(app.pool.submit.call_count, 2)

    def test_failed_poll_still_dispatches_waiting_user_action(self):
        app = self.queue_app()
        app.submit("status")
        app.tray_action(2)
        self.complete(app, error=ValueError("后台未就绪"))
        self.assertEqual(app.active_operation, "start")

    def test_failed_quit_allows_retry_without_reviving_cancelled_start(self):
        app = self.queue_app()
        app.submit("status")
        app.submit("start")
        app.submit("quit")
        self.complete(app)
        self.complete(app, error=ValueError("停止失败"))
        self.assertFalse(app.exit_pending)
        self.assertFalse(app.operations)
        app.submit("quit")
        self.assertEqual(app.active_operation, "quit")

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
