"""GTK 主线程只绘制界面；设备控制和 systemd 操作在工作线程执行。"""

from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from .control import read_speed, request, save_speed
from .tray import Tray


class Application(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id="org.wwwppp0801.UbuntuPadCompanion",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.exit_pending = False
        self.operations = []
        self.active_operation = None
        self.quitting = False
        self.tray = None
        self.tray_available = False
        self.state = {}
        self.window = None
        self.connect("activate", self.activate_window)

    def activate_window(self, *_):
        if self.window:
            self.window.present()
            return
        self.hold()
        self.window = Adw.ApplicationWindow(
            application=self,
            title="Ubuntu 手柄桌面伴侣",
            default_width=600,
            default_height=650,
        )
        self.window.connect("close-request", self.close_window)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        outer.append(header)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=18,
            margin_start=28,
            margin_end=28,
            margin_top=18,
            margin_bottom=24,
        )
        scroll.set_child(box)
        outer.append(scroll)
        self.status = Gtk.Label(label="正在连接后台…", wrap=True, xalign=0)
        self.status.add_css_class("title-2")
        box.append(self.status)
        self.detail = Gtk.Label(wrap=True, xalign=0, selectable=True)
        box.append(self.detail)
        actions = Gtk.Box(spacing=10)
        for text, action in (
            ("启动", "start"),
            ("停止", "stop"),
            ("暂停 / 恢复", "toggle"),
        ):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _, op=action: self.submit(op))
            actions.append(button)
        box.append(actions)
        box.append(Gtk.Label(label="鼠标灵敏度（像素/秒）", xalign=0))
        self.scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 100, 5000, 100
        )
        self.scale.set_draw_value(True)
        self.scale.set_value(1100)
        box.append(self.scale)
        apply = Gtk.Button(label="应用并保存灵敏度")
        apply.connect(
            "clicked", lambda *_: self.submit("speed", self.scale.get_value())
        )
        box.append(apply)
        self.tray_note = Gtk.Label(wrap=True, xalign=0)
        box.append(self.tray_note)
        group = Adw.PreferencesGroup(
            title="简单使用说明",
            description="默认暂停启动；玩游戏前请暂停，不独占原始手柄输入。",
        )
        for title, subtitle in (
            ("左摇杆 / 右摇杆", "移动鼠标 / 上下及左右滚轮"),
            ("A / B / X / Y", "左键（可拖动）/ 右键 / Enter / Escape"),
            ("肩键 / 十字键", "Ctrl+PageUp、Ctrl+PageDown / 方向键"),
            ("Back + Start", "暂停或恢复，自定义映射以 TOML 为准"),
        ):
            group.add(Adw.ActionRow(title=title, subtitle=subtitle))
        box.append(group)
        quit_button = Gtk.Button(label="退出界面并停止映射")
        quit_button.connect("clicked", lambda *_: self.submit("quit"))
        box.append(quit_button)
        self.window.set_content(outer)
        try:
            self.tray = Tray(self.tray_action, self.availability)
        except GLib.Error:
            self.availability(False)
        self.window.present()
        self.submit("status")
        GLib.timeout_add(1000, self.refresh)

    def availability(self, available):
        self.tray_available = available
        self.tray_note.set_label(
            "关闭窗口后保留托盘；托盘“退出”会停止映射。"
            if available
            else "未发现可用托盘：关闭窗口将停止映射并退出。GNOME 需要 AppIndicator 扩展。"
        )
        if not available and self.window:
            self.window.present()

    def close_window(self, *_):
        if self.tray_available:
            self.window.set_visible(False)
        else:
            self.submit("quit")
        return True

    def tray_action(self, action):
        if action == 1:
            self.window.present()
        elif action in (5, 6, 7):
            self.submit("speed", {5: 600, 6: 1100, 7: 2000}[action])
        else:
            self.submit({2: "start", 3: "toggle", 4: "stop", 8: "quit"}[action])

    def refresh(self):
        if not self.quitting:
            self.submit("status")
        return not self.quitting

    @staticmethod
    def systemctl(operation):
        result = subprocess.run(
            ["systemctl", "--user", operation, "ubuntu-pad-companion.service"],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if result.returncode:
            raise ValueError(
                "用户服务操作失败，请检查是否已安装服务：" + result.stderr.strip()
            )

    def work(self, operation, value):
        if operation == "start":
            try:
                return request()
            except (OSError, ValueError):
                pass
            self.systemctl("start")
        elif operation == "quit":
            ipc_stopped = False
            try:
                request("stop")
                ipc_stopped = True
            except (OSError, ValueError):
                pass
            try:
                self.systemctl("stop")
            except (OSError, ValueError):
                if not ipc_stopped:
                    # 未安装服务且无后台时也应允许退出；有控制接口但不能停止则保留窗口。
                    try:
                        request()
                    except (OSError, ValueError):
                        return {"quit": True}
                    raise
            return {"quit": True}
        elif operation == "stop":
            try:
                request("stop")
            except (OSError, ValueError):
                pass
            self.systemctl("stop")
        elif operation == "speed":
            try:
                return request("speed", value)
            except (FileNotFoundError, ConnectionRefusedError):
                save_speed(value)
        elif operation == "toggle":
            return request("toggle")
        try:
            return request()
        except (OSError, ValueError):
            status = subprocess.run(
                [
                    "systemctl",
                    "--user",
                    "show",
                    "ubuntu-pad-companion.service",
                    "--property=ActiveState,SubState,Result",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            journal = subprocess.run(
                [
                    "journalctl",
                    "--user",
                    "-u",
                    "ubuntu-pad-companion.service",
                    "-n",
                    "8",
                    "--no-pager",
                    "-o",
                    "cat",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return {
                "running": False,
                "paused": True,
                "device": "",
                "speed": read_speed(1100),
                "error": "后台未运行或控制接口尚未就绪。"
                + status.stdout.strip()
                + "\n"
                + journal.stdout[-2000:]
                + "\n故障详情：journalctl --user -u ubuntu-pad-companion.service -n 30",
            }

    def submit(self, operation, value=None):
        if self.quitting or self.exit_pending:
            return
        if operation == "status":
            if self.busy or self.operations:
                return
        else:
            if operation == "quit":
                self.exit_pending = True
                self.operations.clear()
            elif operation == "speed":
                # 未执行的灵敏度选择只保留最新值，已经执行的操作不打断。
                self.operations = [
                    (op, arg) for op, arg in self.operations if op != "speed"
                ]
            self.operations.append((operation, value))
            self.dispatch_next()
            return
        self.start_operation(operation, value)

    def dispatch_next(self):
        if not self.busy and not self.quitting and self.operations:
            self.start_operation(*self.operations.pop(0))

    def start_operation(self, operation, value):
        self.busy = True
        self.active_operation = operation
        self.pool.submit(self.work, operation, value).add_done_callback(
            lambda future: GLib.idle_add(self.finished, future)
        )

    def finished(self, future):
        self.busy = False
        operation = self.active_operation
        self.active_operation = None
        try:
            state = future.result()
            if state.get("quit"):
                self.quitting = True
                self.operations.clear()
                if self.tray:
                    self.tray.close()
                self.pool.shutdown(wait=False)
                self.quit()
                return False
            self.state = state
            self.status.set_label(
                "已停止"
                if not state["running"]
                else ("已暂停" if state["paused"] else "映射已启用")
            )
            self.detail.set_label(
                ("手柄：" + (state["device"] or "未发现手柄，等待连接"))
                + "\n"
                + state.get("error", "")
            )
            self.window.set_title(
                "Ubuntu 手柄桌面伴侣 · "
                + (
                    "已停止"
                    if not state["running"]
                    else ("已暂停" if state["paused"] else "已启用")
                )
            )
            if not self.scale.has_focus():
                self.scale.set_value(state["speed"])
            if self.tray:
                self.tray.update(state)
        except Exception as exc:
            if operation == "quit":
                self.exit_pending = False
            self.status.set_label("操作失败")
            self.detail.set_label(str(exc))
            self.window.present()
        finally:
            self.dispatch_next()
        return False


def launch():
    if os.geteuid() == 0:
        raise ValueError("界面不能以 root 运行")
    if not Gtk.init_check():
        raise ValueError("没有可用显示服务，请在桌面会话中启动")
    return Application().run([sys.argv[0]])
