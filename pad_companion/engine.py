"""确定性的映射状态机；时间、输入和输出均由调用方提供。"""

from collections import Counter
from dataclasses import dataclass
import math

from .config import Config


@dataclass(frozen=True)
class AxisRange:
    minimum: int
    maximum: int
    flat: int = 0

    def normalize(self, value: int, deadzone: float) -> float:
        center = (self.minimum + self.maximum) / 2
        half = (self.maximum - self.minimum) / 2
        if half <= 0:
            return 0.0
        raw = max(-1.0, min(1.0, (value - center) / half))
        zone = min(0.99, max(deadzone, self.flat / half))
        return math.copysign(max(0.0, (abs(raw) - zone) / (1 - zone)), raw)


class Engine:
    def __init__(self, config: Config, axes: dict[str, AxisRange], sink):
        self.config = config
        self.axes = axes
        self.sink = sink
        self.paused = config.start_paused
        self.buttons: set[str] = set()
        self.blocked: set[str] = set()
        self.values: dict[str, int] = {}
        self.held: Counter[str] = Counter()
        self.active: dict[str, tuple[str, ...]] = {}
        self.toggle_latched = False
        self.velocity = [0.0, 0.0]
        self.remainder = [0.0] * 4

    def release_all(self):
        for key in reversed(list(self.held)):
            self.sink.key(key, False)
        self.held.clear()
        self.active.clear()
        self.velocity = [0.0, 0.0]
        self.remainder = [0.0] * 4
        self.sink.sync()

    def reset(self):
        self.release_all()
        self.buttons.clear()
        self.blocked.clear()
        self.values.clear()
        self.toggle_latched = False

    def inhibit(self, pressed):
        """重连或丢帧后，已按住的按钮必须先松开才能触发。"""
        self.reset()
        self.buttons = set(pressed)
        self.blocked = set(pressed)
        self.toggle_latched = set(self.config.toggle) <= self.buttons

    def button(self, name: str, down: bool):
        if down:
            if name in self.buttons:
                return
            self.buttons.add(name)
        else:
            self.buttons.discard(name)
            self.blocked.discard(name)
        chord = set(self.config.toggle) <= self.buttons
        if (
            chord
            and not self.toggle_latched
            and not (set(self.config.toggle) & self.blocked)
        ):
            self.paused = not self.paused
            self.release_all()
            self.blocked.update(self.buttons)
            self.sink.status("已暂停" if self.paused else "已恢复")
        self.toggle_latched = chord
        if name in self.config.toggle or self.paused or name in self.blocked:
            return
        if down:
            mapped = tuple(filter(None, self.config.buttons.get(name, "").split("+")))
            self.active[name] = mapped
            for key in mapped:
                if not self.held[key]:
                    self.sink.key(key, True)
                self.held[key] += 1
        else:
            for key in reversed(self.active.pop(name, ())):
                self.held[key] -= 1
                if not self.held[key]:
                    del self.held[key]
                    self.sink.key(key, False)
        self.sink.sync()

    def axis(self, name: str, value: int):
        self.values[name] = value
        if name in ("ABS_HAT0X", "ABS_HAT0Y"):
            negative, positive = (
                ("HAT_LEFT", "HAT_RIGHT")
                if name.endswith("X")
                else ("HAT_UP", "HAT_DOWN")
            )
            self.button(negative, value < 0)
            self.button(positive, value > 0)

    def tick(self, elapsed: float):
        if self.paused:
            return
        dt = max(0.0, min(elapsed, 0.05))
        cfg = self.config

        def normalized(name):
            if name not in self.values or name not in self.axes:
                return 0.0
            return self.axes[name].normalize(self.values[name], cfg.deadzone)

        xy = [normalized(cfg.left_x), normalized(cfg.left_y)]
        magnitude = math.hypot(*xy)
        if magnitude > 1:
            xy = [value / magnitude for value in xy]
        blend = (
            1.0 if cfg.smoothing_ms == 0 else -math.expm1(-dt * 1000 / cfg.smoothing_ms)
        )
        motion = []
        for index, value in enumerate(xy):
            target = (
                math.copysign(abs(value) ** cfg.acceleration, value) * cfg.pointer_speed
            )
            self.velocity[index] += blend * (target - self.velocity[index])
            motion.append(self.velocity[index] * dt)
        motion += [
            normalized(cfg.right_x) * cfg.scroll_speed * dt,
            -normalized(cfg.right_y) * cfg.scroll_speed * dt,
        ]
        changed = False
        for index, (name, amount) in enumerate(
            zip(("REL_X", "REL_Y", "REL_HWHEEL", "REL_WHEEL"), motion)
        ):
            self.remainder[index] += amount
            whole = math.trunc(self.remainder[index])
            if whole:
                self.remainder[index] -= whole
                self.sink.relative(name, whole)
                changed = True
        if changed:
            self.sink.sync()
