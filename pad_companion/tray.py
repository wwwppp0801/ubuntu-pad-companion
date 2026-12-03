"""用 Gio 导出 StatusNotifierItem 与 dbusmenu，无 Ayatana 依赖。"""

import struct
import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

ITEM = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
XML = """<node>
<interface name="org.kde.StatusNotifierItem">
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/><property name="IconPixmap" type="a(iiay)" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/><property name="Menu" type="o" access="read"/>
<signal name="NewIcon"/><signal name="NewStatus"><arg type="s"/></signal>
</interface>
<interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/><arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>"""


class Tray:
    def __init__(self, callback, availability):
        self.callback = callback
        self.availability = availability
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.info = Gio.DBusNodeInfo.new_for_xml(XML)
        self.labels = {
            1: "打开主窗口",
            2: "启动映射",
            3: "暂停 / 恢复",
            4: "停止映射",
            5: "灵敏度：慢速",
            6: "灵敏度：标准",
            7: "灵敏度：快速",
            8: "退出并停止映射",
        }
        self.revision = 1
        self.registrations = [
            self.bus.register_object(
                "/StatusNotifierItem",
                self.info.interfaces[0],
                self.method,
                self.property,
                None,
            ),
            self.bus.register_object(
                "/Menu", self.info.interfaces[1], self.method, self.property, None
            ),
        ]
        self.watch = Gio.bus_watch_name_on_connection(
            self.bus,
            "org.kde.StatusNotifierWatcher",
            Gio.BusNameWatcherFlags.NONE,
            self.appeared,
            lambda *_: availability(False),
        )

    def appeared(self, *_):
        self.bus.call(
            "org.kde.StatusNotifierWatcher",
            "/StatusNotifierWatcher",
            "org.kde.StatusNotifierWatcher",
            "RegisterStatusNotifierItem",
            GLib.Variant("(s)", ("/StatusNotifierItem",)),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
            self.registered,
        )

    def registered(self, connection, result):
        try:
            connection.call_finish(result)
            self.availability(True)
        except GLib.Error:
            self.availability(False)

    def properties(self, item):
        return {
            "label": GLib.Variant("s", self.labels[item]),
            "enabled": GLib.Variant("b", True),
            "visible": GLib.Variant("b", True),
        }

    def layout(self, item=0):
        children = (
            [
                GLib.Variant("(ia{sv}av)", (key, self.properties(key), []))
                for key in self.labels
            ]
            if item == 0
            else []
        )
        return (
            item,
            {"children-display": GLib.Variant("s", "submenu")}
            if item == 0
            else self.properties(item),
            children,
        )

    def method(
        self, connection, sender, path, interface, method, parameters, invocation
    ):
        values = parameters.unpack()
        if interface == ITEM:
            self.callback(1)
            invocation.return_value(None)
        elif method == "GetLayout":
            invocation.return_value(
                GLib.Variant("(u(ia{sv}av))", (self.revision, self.layout(values[0])))
            )
        elif method == "GetGroupProperties":
            ids = values[0] or list(self.labels)
            invocation.return_value(
                GLib.Variant(
                    "(a(ia{sv}))",
                    (
                        [
                            (key, self.properties(key))
                            for key in ids
                            if key in self.labels
                        ],
                    ),
                )
            )
        elif method == "GetProperty":
            value = self.properties(values[0]).get(values[1], GLib.Variant("s", ""))
            invocation.return_value(GLib.Variant("(v)", (value,)))
        elif method in ("Event", "EventGroup"):
            events = [values] if method == "Event" else values[0]
            for event in events:
                if event[1] == "clicked" and event[0] in self.labels:
                    self.callback(event[0])
            invocation.return_value(
                None if method == "Event" else GLib.Variant("(ai)", ([],))
            )
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))

    def property(self, connection, sender, path, interface, name):
        if interface == MENU:
            return {
                "Version": GLib.Variant("u", 3),
                "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"),
                "IconThemePath": GLib.Variant("as", []),
            }[name]
        # 原生 ARGB32 pixmap 不依赖安装位置或桌面主题查找。
        pixels = b"".join(
            struct.pack(
                ">I", 0xFF91E5C3 if (5 <= x < 27 and 9 <= y < 24) else 0xFF152333
            )
            for y in range(32)
            for x in range(32)
        )
        return {
            "Category": GLib.Variant("s", "Hardware"),
            "Id": GLib.Variant("s", "ubuntu-pad-companion"),
            "Title": GLib.Variant("s", "Ubuntu 手柄桌面伴侣"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", ""),
            "IconPixmap": GLib.Variant("a(iiay)", [(32, 32, pixels)]),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/Menu"),
        }[name]

    def update(self, state):
        self.labels[3] = "恢复映射" if state.get("paused", True) else "暂停映射"
        self.revision += 1
        self.bus.emit_signal(
            None,
            "/Menu",
            MENU,
            "LayoutUpdated",
            GLib.Variant("(ui)", (self.revision, 0)),
        )

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        for registration in self.registrations:
            self.bus.unregister_object(registration)
