"""真实 session bus / GTK 冒烟；绝不启动或恢复映射后台。"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk
from pad_companion.tray import Tray, MENU
from pad_companion.gui import Application


def main():
    if not Gtk.init_check():
        print("跳过 GTK 冒烟：无显示服务")
        return 0
    loop = GLib.MainLoop()
    actions = []
    available = []
    tray = Tray(actions.append, available.append)
    client = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    failures = []
    completed = []

    def finish(connection, result, kind):
        try:
            value = connection.call_finish(result).unpack()
            if kind == "layout":
                assert len(value[1][2]) == 8, value
            if kind == "pixmap":
                assert value[0][0][0:2] == (32, 32), value
            completed.append(kind)
        except Exception as exc:
            failures.append(str(exc))

    def calls():
        name = tray.bus.get_unique_name()
        client.call(
            name,
            "/Menu",
            MENU,
            "GetLayout",
            GLib.Variant("(iias)", (0, -1, [])),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            lambda c, r: finish(c, r, "layout"),
        )
        # 仅触发“打开窗口”回调，不控制真实映射。
        client.call(
            name,
            "/Menu",
            MENU,
            "Event",
            GLib.Variant("(isvu)", (1, "clicked", GLib.Variant("s", ""), 0)),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            lambda c, r: finish(c, r, "event"),
        )
        client.call(
            name,
            "/StatusNotifierItem",
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "IconPixmap")),
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            lambda c, r: finish(c, r, "pixmap"),
        )
        return False

    GLib.timeout_add(200, calls)
    GLib.timeout_add(1800, lambda: (loop.quit(), False)[1])
    loop.run()
    tray.close()
    assert not failures, failures
    assert set(completed) == {"layout", "event", "pixmap"}, completed
    assert actions == [1], actions
    print(f"真实 D-Bus 菜单 GetLayout/Event 通过；watcher 注册结果：{available}")
    app = Application()

    def close():
        assert app.window is not None
        if app.tray:
            app.tray.close()
        app.quitting = True
        app.pool.shutdown(wait=True)
        app.quit()
        return False

    GLib.timeout_add(1000, close)
    assert app.run(["gui-smoke"]) == 0
    print("GTK4/libadwaita 窗口创建/状态读取/退出通过；未启动映射")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
