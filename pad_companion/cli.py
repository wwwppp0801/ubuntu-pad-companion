"""中文命令行入口。"""

import argparse
import fcntl
import logging
import math
import os
from pathlib import Path
import signal
import threading

from . import __version__
from .config import ConfigError, load_config


def parser():
    result = argparse.ArgumentParser(
        prog="ubuntu-pad-companion",
        description="将手柄转换为鼠标和键盘，支持 Ubuntu Wayland/X11；默认暂停，Back + Start 恢复。",
        epilog="默认读取 $XDG_CONFIG_HOME/ubuntu-pad-companion/config.toml（不存在则使用内置默认值）。\n"
        "不独占手柄；玩游戏前请暂停。dry-run 绝不创建 uinput 设备。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=False,
    )
    result.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    result.add_argument(
        "--version", action="version", version=__version__, help="显示版本并退出"
    )
    result.add_argument(
        "--list-devices",
        action="store_true",
        help="列出可读的独立手柄、按钮及真实轴范围后退出",
    )
    result.add_argument(
        "--device",
        metavar="PATH",
        help="指定 /dev/input/eventN 或稳定的 by-id 路径；断连后等待同一路径",
    )
    result.add_argument(
        "--config", type=Path, metavar="TOML", help="指定 TOML 配置（找不到则报错）"
    )
    result.add_argument(
        "--dry-run",
        action="store_true",
        help="只读手柄并记录拟输出事件，不注入任何鼠标/键盘事件",
    )
    result.add_argument(
        "--duration",
        type=float,
        metavar="SECONDS",
        help="运行指定秒数后安全退出，便于只读诊断",
    )
    result.add_argument("--verbose", action="store_true", help="启用调试日志")
    result.add_argument(
        "--gui", action="store_true", help="打开图形界面及托盘（不自动启用映射）"
    )
    result.add_argument(
        "--desktop-launch",
        action="store_true",
        help="兼容旧桌面入口，打开图形界面及托盘",
    )
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    if args.desktop_launch or args.gui:
        try:
            from .gui import launch

            return launch()
        except (ImportError, ValueError) as exc:
            print(f"无法启动界面：{exc}；需要 python3-gi、GTK4 和 libadwaita。")
            return 2
    return execute(args)


def execute(args):
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    lock_fd = None
    previous_signals = {}
    control = None
    try:
        if args.duration is not None and (
            not math.isfinite(args.duration) or args.duration <= 0
        ):
            raise ConfigError("--duration 必须为有限正数")
        try:
            from .linux import list_gamepads, run, validate_names
        except ImportError as exc:
            raise ConfigError(
                "缺少 python-evdev；请安装 Ubuntu 的 python3-evdev 或执行 pip install ."
            ) from exc
        if args.list_devices:
            return list_gamepads()
        default = (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "ubuntu-pad-companion/config.toml"
        )
        cfg = load_config(
            args.config if args.config else (default if default.exists() else None)
        )
        from .control import Control, read_speed

        cfg.pointer_speed = read_speed(cfg.pointer_speed)
        validate_names(cfg)
        if os.geteuid() == 0:
            raise ConfigError(
                "拒绝以 root 运行；请以普通桌面用户运行并配置最小设备权限"
            )
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        if (
            not runtime.is_dir()
            or runtime.stat().st_uid != os.getuid()
            or runtime.stat().st_mode & 0o077
        ):
            raise ConfigError(
                "XDG_RUNTIME_DIR 必须是当前用户独占的目录；请在已登录桌面会话运行"
            )
        lock_fd = os.open(
            runtime / "ubuntu-pad-companion.lock",
            os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
            0o600,
        )
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ConfigError(
                "已有实例运行；先执行 systemctl --user stop ubuntu-pad-companion 或关闭已有进程"
            ) from exc
        stopped = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous_signals[sig] = signal.signal(sig, lambda *_: stopped.set())
        control = Control(cfg, stopped)
        return run(
            cfg, args.device, args.dry_run, stopped, args.duration, control=control
        )
    except (ConfigError, OSError, ValueError, KeyError) as exc:
        logging.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if control:
            control.close()
        for sig, handler in previous_signals.items():
            signal.signal(sig, handler)
        if lock_fd is not None:
            os.close(lock_fd)
