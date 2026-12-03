"""配置加载和严格校验，不依赖设备访问。"""

from dataclasses import dataclass, field
from pathlib import Path
import math
import tomllib


class ConfigError(ValueError):
    pass


DEFAULT_BUTTONS = {
    "BTN_SOUTH": "BTN_LEFT",
    "BTN_EAST": "BTN_RIGHT",
    "BTN_WEST": "KEY_ENTER",
    "BTN_NORTH": "KEY_ESC",
    "BTN_TL": "KEY_LEFTCTRL+KEY_PAGEUP",
    "BTN_TR": "KEY_LEFTCTRL+KEY_PAGEDOWN",
    "BTN_THUMBL": "BTN_MIDDLE",
    "BTN_THUMBR": "KEY_SPACE",
    "HAT_LEFT": "KEY_LEFT",
    "HAT_RIGHT": "KEY_RIGHT",
    "HAT_UP": "KEY_UP",
    "HAT_DOWN": "KEY_DOWN",
}


@dataclass
class Config:
    start_paused: bool = True
    tick_hz: int = 120
    deadzone: float = 0.15
    smoothing_ms: float = 35.0
    pointer_speed: float = 1100.0
    acceleration: float = 1.7
    scroll_speed: float = 10.0
    left_x: str = "ABS_X"
    left_y: str = "ABS_Y"
    right_x: str = "ABS_RX"
    right_y: str = "ABS_RY"
    toggle: tuple[str, ...] = ("BTN_SELECT", "BTN_START")
    buttons: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_BUTTONS))


def load_config(path: Path | None) -> Config:
    cfg = Config()
    if path is None:
        return cfg
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"无法读取配置 {path}：{exc}") from exc
    allowed = {"general", "pointer", "scroll", "axes", "buttons"}
    if unknown := data.keys() - allowed:
        raise ConfigError(f"未知配置段：{', '.join(sorted(unknown))}")
    schemas = {
        "general": {
            "start_paused": "start_paused",
            "tick_hz": "tick_hz",
            "toggle": "toggle",
        },
        "pointer": {
            k: k for k in ("deadzone", "smoothing_ms", "pointer_speed", "acceleration")
        },
        "scroll": {"speed": "scroll_speed"},
        "axes": {k: k for k in ("left_x", "left_y", "right_x", "right_y")},
    }
    for section, schema in schemas.items():
        table = data.get(section, {})
        if not isinstance(table, dict) or table.keys() - schema.keys():
            raise ConfigError(f"配置段 {section} 格式错误或包含未知选项")
        for key, value in table.items():
            setattr(cfg, schema[key], value)
    buttons = data.get("buttons", {})
    if not isinstance(buttons, dict):
        raise ConfigError("buttons 必须是映射表")
    cfg.buttons.update(buttons)
    if type(cfg.start_paused) is not bool:
        raise ConfigError("start_paused 必须是布尔值")
    if type(cfg.tick_hz) is not int or not 20 <= cfg.tick_hz <= 250:
        raise ConfigError("tick_hz 必须是 20 到 250 的整数")
    ranges = {
        "deadzone": (0.0, 0.95),
        "smoothing_ms": (0.0, 500.0),
        "pointer_speed": (1.0, 10000.0),
        "acceleration": (1.0, 4.0),
        "scroll_speed": (0.1, 100.0),
    }
    for key, (low, high) in ranges.items():
        value = getattr(cfg, key)
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or not low <= value <= high
        ):
            raise ConfigError(f"{key} 必须在 {low} 到 {high} 之间")
    if not isinstance(cfg.toggle, (list, tuple)) or not 2 <= len(cfg.toggle) <= 4:
        raise ConfigError("toggle 必须包含 2 到 4 个不同的手柄按钮")
    if any(not isinstance(key, str) for key in cfg.toggle) or len(
        set(cfg.toggle)
    ) != len(cfg.toggle):
        raise ConfigError("toggle 必须包含不同的字符串按钮名")
    cfg.toggle = tuple(cfg.toggle)
    for key in ("left_x", "left_y", "right_x", "right_y"):
        if not isinstance(getattr(cfg, key), str):
            raise ConfigError(f"{key} 必须为 ABS 轴名称")
    if len({cfg.left_x, cfg.left_y, cfg.right_x, cfg.right_y}) != 4:
        raise ConfigError("四个摇杆轴必须不同")
    if any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in cfg.buttons.items()
    ):
        raise ConfigError("buttons 的键和值必须是字符串；空字符串表示禁用")
    if set(cfg.toggle) & {key for key, value in cfg.buttons.items() if value}:
        raise ConfigError("暂停组合键不得同时配置输出映射，请将对应映射设为空字符串")
    return cfg
