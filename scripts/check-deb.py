"""不安装软件，仅检查 deb 元数据及包内文件。"""

from pathlib import PurePosixPath
import subprocess
import sys
import tarfile


def main():
    package = sys.argv[1]
    fields = subprocess.check_output(
        ["dpkg-deb", "--field", package, "Package", "Architecture", "Depends"],
        text=True,
    )
    for expected in (
        "Package: ubuntu-pad-companion",
        "Architecture: all",
        "python3 (>= 3.11)",
        "python3-evdev (>= 1.6)",
        "udev",
        "systemd",
        "python3-gi",
        "gir1.2-gtk-4.0",
        "gir1.2-adw-1",
    ):
        if expected not in fields:
            raise SystemExit(f"缺失元数据：{expected}")
    with subprocess.Popen(
        ["dpkg-deb", "--fsys-tarfile", package], stdout=subprocess.PIPE
    ) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            entries = {}
            desktop = ""
            for item in archive:
                name = str(PurePosixPath(item.name))
                entries[name] = item
                if (
                    name
                    == "usr/share/applications/org.wwwppp0801.UbuntuPadCompanion.desktop"
                ):
                    desktop = archive.extractfile(item).read().decode("utf-8")
        if proc.wait():
            raise SystemExit("无法读取 deb 内容")
    for name in (
        "usr/bin/ubuntu-pad-companion",
        "usr/lib/ubuntu-pad-companion/pad_companion/cli.py",
        "usr/lib/systemd/user/ubuntu-pad-companion.service",
        "usr/lib/udev/rules.d/70-ubuntu-pad-companion.rules",
        "usr/lib/modules-load.d/ubuntu-pad-companion.conf",
        "usr/share/doc/ubuntu-pad-companion/copyright",
        "usr/share/applications/org.wwwppp0801.UbuntuPadCompanion.desktop",
        "usr/share/icons/hicolor/scalable/apps/org.wwwppp0801.UbuntuPadCompanion.svg",
        "usr/lib/ubuntu-pad-companion/pad_companion/desktop.py",
        "usr/lib/ubuntu-pad-companion/pad_companion/gui.py",
        "usr/lib/ubuntu-pad-companion/pad_companion/tray.py",
        "usr/lib/ubuntu-pad-companion/pad_companion/control.py",
    ):
        if name not in entries:
            raise SystemExit(f"deb 缺少文件：{name}")
    if any("__pycache__" in name or name.startswith("home/") for name in entries):
        raise SystemExit("deb 混入运行时缓存或用户目录")
    if any(item.isdir() and item.mode != 0o755 for item in entries.values()):
        raise SystemExit("deb 目录权限必须固定为 0755（包括 tar 根目录）")
    if entries["usr/bin/ubuntu-pad-companion"].mode & 0o111 != 0o111:
        raise SystemExit("deb 入口缺少执行权限")
    if (
        "Exec=/usr/bin/ubuntu-pad-companion --gui\n" not in desktop
        or "Terminal=false\n" not in desktop
    ):
        raise SystemExit("deb 桌面入口必须启动固定的 GUI 模式")
    if (
        "Icon=/usr/share/icons/hicolor/scalable/apps/org.wwwppp0801.UbuntuPadCompanion.svg\n"
        not in desktop
    ):
        raise SystemExit("deb 桌面入口必须引用包内 SVG 绝对路径，避免依赖主题缓存")
    print("deb 元数据、依赖和文件布局检查通过")


if __name__ == "__main__":
    main()
