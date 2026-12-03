"""evdev/uinput 适配层；从不独占抓取或读取键盘设备。"""

import errno
import logging
import select
import time

from evdev import InputDevice, UInput, ecodes as ec, list_devices

from .config import ConfigError
from .engine import AxisRange, Engine

LOG = logging.getLogger(__name__)
HATS = {"HAT_LEFT", "HAT_RIGHT", "HAT_UP", "HAT_DOWN"}
KEYBOARD_CODES = {
    value
    for name, value in vars(ec).items()
    if name.startswith("KEY_")
    and name not in {"KEY_RESERVED", "KEY_MAX", "KEY_CNT"}
    and isinstance(value, int)
}


def code(name, kind):
    value = getattr(ec, name, None)
    if not isinstance(value, int) or not name.startswith(kind):
        raise ConfigError(f"无效的事件名称：{name}")
    return value


def validate_names(cfg):
    for name in (cfg.left_x, cfg.left_y, cfg.right_x, cfg.right_y):
        code(name, "ABS_")
    for name in (*cfg.toggle, *cfg.buttons):
        if name not in HATS:
            value = code(name, "BTN_")
            if (
                not ec.BTN_JOYSTICK <= value < ec.BTN_DIGI
                and not ec.BTN_DPAD_UP <= value <= ec.BTN_DPAD_RIGHT
            ):
                raise ConfigError(f"输入映射只接受手柄按钮：{name}")
    if any(name in HATS for name in cfg.toggle):
        raise ConfigError("暂停组合键必须使用实际 BTN_ 按钮，不能使用 HAT_ 方向")
    toggle_codes = [getattr(ec, name) for name in cfg.toggle]
    if len(set(toggle_codes)) != len(toggle_codes):
        raise ConfigError("暂停组合键包含同一个物理按钮的别名")
    mapped_codes = [
        getattr(ec, name)
        for name, output in cfg.buttons.items()
        if name not in HATS and output
    ]
    if set(toggle_codes) & set(mapped_codes):
        raise ConfigError("暂停组合键与输出映射的物理按钮冲突（包括按钮别名）")
    input_codes = [getattr(ec, name) for name in cfg.buttons if name not in HATS]
    if len(set(input_codes)) != len(input_codes):
        raise ConfigError("buttons 包含同一个物理按钮的多个别名，请只保留一个名称")
    outputs = set()
    for mapping in cfg.buttons.values():
        if not mapping:
            continue
        names = mapping.split("+")
        if len(set(names)) != len(names):
            raise ConfigError(f"组合键中有重复键：{mapping}")
        for name in names:
            value = code(name, ("KEY_", "BTN_"))
            if name.startswith("BTN_") and name not in {
                "BTN_LEFT",
                "BTN_RIGHT",
                "BTN_MIDDLE",
                "BTN_SIDE",
                "BTN_EXTRA",
            }:
                raise ConfigError(f"输出只接受键盘键和鼠标按钮：{name}")
            if value == ec.KEY_RESERVED:
                raise ConfigError("不能输出 KEY_RESERVED")
            if value in {ec.KEY_MAX, ec.KEY_CNT}:
                raise ConfigError(f"不能输出事件边界常量：{name}")
            outputs.add(value)
    return outputs


def is_gamepad(capabilities):
    keys = set(capabilities.get(ec.EV_KEY, []))
    axes = {
        item[0] if isinstance(item, tuple) else item
        for item in capabilities.get(ec.EV_ABS, [])
    }
    # 拒绝混合键盘节点，防止显式 --device 绕过自动发现的安全边界。
    return (
        any(ec.BTN_JOYSTICK <= key < ec.BTN_DIGI for key in keys)
        and not keys & KEYBOARD_CODES
        and {ec.ABS_X, ec.ABS_Y} <= axes
    )


def open_gamepad(path):
    device = InputDevice(path)
    try:
        if not is_gamepad(device.capabilities()):
            device.close()
            return None
        return device
    except BaseException:
        device.close()
        raise


def candidates(explicit=None):
    return [explicit] if explicit else sorted(list_devices())


def discover(explicit=None):
    for path in candidates(explicit):
        try:
            device = open_gamepad(path)
            if device is not None:
                return device
            if explicit:
                raise ConfigError(
                    f"{path} 不是支持的独立手柄节点（拒绝键盘/混合输入节点）"
                )
        except OSError as exc:
            if explicit and exc.errno not in (errno.ENOENT, errno.ENODEV):
                raise ConfigError(
                    f"无法读取 {path}：{exc.strerror}；请检查手柄 ACL/udev 权限"
                ) from exc
    return None


def list_gamepads():
    count = 0
    denied = 0
    for path in candidates():
        try:
            device = open_gamepad(path)
        except PermissionError:
            denied += 1
            continue
        except OSError:
            continue
        if device is None:
            continue
        try:
            print(
                f"{device.path}: {device.name} (USB {device.info.vendor:04x}:{device.info.product:04x})"
            )
            for axis, info in device.capabilities().get(ec.EV_ABS, []):
                name = ec.ABS.get(axis, str(axis))
                print(
                    f"  {name}: min={info.min} max={info.max} flat={info.flat} fuzz={info.fuzz}"
                )
            keys = [
                ec.BTN.get(key, str(key))
                for key in device.capabilities().get(ec.EV_KEY, [])
            ]
            print(f"  按钮: {keys}")
            count += 1
        finally:
            device.close()
    print(
        f"找到 {count} 个可读手柄；{denied} 个输入节点不可读（可能是键盘，无需为此放宽权限）。"
    )
    return 0


class Sink:
    def __init__(self, outputs, dry_run):
        self.ui = None
        if not dry_run:
            try:
                self.ui = UInput(
                    {
                        # libinput 依据完整字母键区域识别键盘，不能只声明 Enter/Esc。
                        ec.EV_KEY: sorted(
                            outputs
                            | KEYBOARD_CODES
                            | {ec.BTN_LEFT, ec.BTN_RIGHT, ec.BTN_MIDDLE}
                        ),
                        ec.EV_REL: [
                            ec.REL_X,
                            ec.REL_Y,
                            ec.REL_WHEEL,
                            ec.REL_HWHEEL,
                        ],
                    },
                    name="Ubuntu Pad Companion",
                    bustype=ec.BUS_VIRTUAL,
                )
            except OSError as exc:
                raise ConfigError(
                    f"无法创建 uinput 设备：{exc}；请检查 /dev/uinput 权限，不要以 root 运行应用"
                ) from exc

    def key(self, name, down):
        if self.ui:
            self.ui.write(ec.EV_KEY, getattr(ec, name), int(down))
        else:
            LOG.info("[模拟] %s %s", name, "按下" if down else "释放")

    def relative(self, name, value):
        if self.ui:
            self.ui.write(ec.EV_REL, getattr(ec, name), value)
        else:
            LOG.info("[模拟] %s %+d", name, value)

    def sync(self):
        if self.ui:
            self.ui.syn()

    def status(self, message):
        LOG.info(message)

    def close(self):
        if self.ui:
            self.ui.close()


def attach(device, cfg, sink):
    capabilities = device.capabilities()
    ranges = {
        ec.ABS[axis]: AxisRange(info.min, info.max, info.flat)
        for axis, info in capabilities.get(ec.EV_ABS, [])
        if isinstance(ec.ABS.get(axis), str)
    }
    required = {cfg.left_x, cfg.left_y, cfg.right_x, cfg.right_y}
    if missing := required - ranges.keys():
        raise ConfigError(
            f"手柄缺少配置轴：{', '.join(sorted(missing))}；请用 --config 调整"
        )
    if any(ranges[name].minimum >= ranges[name].maximum for name in required):
        raise ConfigError("手柄轴范围无效")
    keycodes = set(capabilities.get(ec.EV_KEY, []))
    if any(
        getattr(ec, name) not in keycodes for name in cfg.toggle if name not in HATS
    ):
        raise ConfigError("手柄不支持配置的暂停组合键，请调整 general.toggle")
    if any(name in HATS for name in cfg.toggle):
        raise ConfigError("暂停组合键必须使用实际 BTN_ 按钮，不能使用 HAT_ 方向")
    engine = Engine(cfg, ranges, sink)
    sync_state(device, engine, cfg)
    return engine


def sync_state(device, engine, cfg):
    keycodes = set(device.active_keys())
    pressed = {
        name
        for name in set(cfg.buttons) | set(cfg.toggle)
        if name not in HATS and getattr(ec, name) in keycodes
    }
    hat_values = {}
    for name, negative, positive in (
        ("ABS_HAT0X", "HAT_LEFT", "HAT_RIGHT"),
        ("ABS_HAT0Y", "HAT_UP", "HAT_DOWN"),
    ):
        if name not in engine.axes:
            continue
        info = device.absinfo(getattr(ec, name))
        if info is not None:
            hat_values[name] = info.value
            if info.value:
                pressed.add(negative if info.value < 0 else positive)
    engine.inhibit(pressed)
    for name in (cfg.left_x, cfg.left_y, cfg.right_x, cfg.right_y):
        engine.values[name] = device.absinfo(getattr(ec, name)).value
    engine.values.update(hat_values)


def run(cfg, explicit, dry_run, stopped, duration=None, control=None):
    outputs = validate_names(cfg)
    sink = Sink(outputs, dry_run)
    device = None
    engine = None
    deadline = time.monotonic() + duration if duration else float("inf")
    warned = False
    dropping = False
    last = time.monotonic()
    try:
        LOG.info(
            "%s；暂停/恢复组合键：%s%s",
            "启动时暂停" if cfg.start_paused else "启动时启用",
            " + ".join(cfg.toggle),
            "；dry-run 不创建或写入 uinput" if dry_run else "",
        )
        while not stopped.is_set() and time.monotonic() < deadline:
            if control:
                control.poll(engine, device)
                if stopped.is_set():
                    break
            if device is None:
                device = discover(explicit)
                if device is None:
                    if not warned:
                        LOG.warning(
                            "未找到可读手柄，等待热插拔；检查 --list-devices 或 udev 权限"
                        )
                        warned = True
                    stopped.wait(
                        min(
                            0.1 if control else 1.0,
                            max(0.0, deadline - time.monotonic()),
                        )
                    )
                    continue
                try:
                    engine = attach(device, cfg, sink)
                except OSError as exc:
                    device.close()
                    device = None
                    if exc.errno in (errno.ENODEV, errno.ENOENT, errno.EIO):
                        LOG.warning("手柄在初始化时断开，等待重连")
                        stopped.wait(0.2)
                        continue
                    raise
                except BaseException:
                    device.close()
                    device = None
                    raise
                warned = False
                dropping = False
                last = time.monotonic()
                LOG.info(
                    "已连接 %s (%s)，%s",
                    device.name,
                    device.path,
                    "已暂停" if engine.paused else "已启用",
                )
            try:
                ready, _, _ = select.select([device.fd], [], [], 1 / cfg.tick_hz)
                if ready:
                    for event in device.read():
                        if event.type == ec.EV_SYN and event.code == ec.SYN_DROPPED:
                            engine.release_all()
                            dropping = True
                            continue
                        if dropping:
                            if event.type == ec.EV_SYN and event.code == ec.SYN_REPORT:
                                sync_state(device, engine, cfg)
                                dropping = False
                            continue
                        if event.type == ec.EV_KEY and event.value != 2:
                            for name in set(cfg.buttons) | set(cfg.toggle):
                                if name not in HATS and getattr(ec, name) == event.code:
                                    engine.button(name, event.value == 1)
                        elif event.type == ec.EV_ABS:
                            name = ec.ABS.get(event.code)
                            if isinstance(name, str):
                                engine.axis(name, event.value)
                now = time.monotonic()
                if not dropping:
                    engine.tick(now - last)
                last = now
            except OSError as exc:
                if exc.errno not in (errno.ENODEV, errno.ENOENT, errno.EIO):
                    raise
                LOG.warning("手柄已断开，释放输出并等待重连")
                engine.reset()
                engine = None
                device.close()
                device = None
    finally:
        try:
            if engine:
                engine.reset()
        finally:
            if device:
                device.close()
            sink.close()
    return 0
