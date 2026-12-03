"""当前用户私有 Unix socket；固定 JSON 操作，不接受命令或配置路径。"""

import json
import os
from pathlib import Path
import queue
import socket
import struct
import tempfile
import threading


def settings_path():
    return (
        Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        / "ubuntu-pad-companion/gui-settings.json"
    )


def read_speed(default):
    path = settings_path()
    if not path.exists():
        return default
    return validate_speed(json.loads(path.read_text())["pointer_speed"])


def validate_speed(value):
    if type(value) not in (int, float) or not 100 <= value <= 5000:
        raise ValueError("灵敏度必须在 100 到 5000 之间")
    return float(value)


def save_speed(value):
    value = validate_speed(value)
    path = settings_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".gui-settings-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump({"pointer_speed": value}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def socket_path():
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    info = runtime.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("运行目录必须由当前用户独占")
    return runtime / "ubuntu-pad-companion.sock"


def request(operation="status", value=None):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(socket_path()))
        client.sendall(json.dumps({"op": operation, "value": value}).encode() + b"\n")
        data = b""
        while b"\n" not in data:
            chunk = client.recv(4096)
            if not chunk or len(data) > 16384:
                raise ValueError("后台响应无效")
            data += chunk
    result = json.loads(data.split(b"\n")[0])
    if result.get("error"):
        raise ValueError(result["error"])
    return result


class Control:
    def __init__(self, cfg, stopped):
        self.cfg = cfg
        self.stopped = stopped
        self.pending = queue.Queue()
        self.state = {
            "running": True,
            "paused": cfg.start_paused,
            "device": "",
            "error": "",
            "speed": cfg.pointer_speed,
        }
        self.closed = threading.Event()
        self.path = socket_path()
        if self.path.exists():
            self.path.unlink()
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(self.path))
        self.path.chmod(0o600)
        self.server.listen(4)
        self.server.settimeout(0.2)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while not self.closed.is_set():
            try:
                client, _ = self.server.accept()
            except (TimeoutError, OSError):
                continue
            with client:
                client.settimeout(1)
                try:
                    _, uid, _ = struct.unpack(
                        "3i",
                        client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12),
                    )
                    if uid != os.getuid():
                        continue
                    data = b""
                    while b"\n" not in data and len(data) < 4096:
                        chunk = client.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    command = json.loads(data)
                    if not isinstance(command, dict):
                        continue
                    answer = queue.Queue(maxsize=1)
                    self.pending.put((command, answer))
                    result = answer.get(timeout=2)
                    client.sendall(json.dumps(result).encode() + b"\n")
                except (ValueError, OSError, queue.Empty):
                    continue

    def poll(self, engine, device):
        self.state.update(
            device=device.name if device else "",
            paused=engine.paused if engine else self.state["paused"],
            speed=self.cfg.pointer_speed,
        )
        while True:
            try:
                command, answer = self.pending.get_nowait()
            except queue.Empty:
                break
            try:
                operation = command.get("op")
                if operation == "toggle":
                    paused = not self.state["paused"]
                    if engine:
                        engine.release_all()
                        engine.blocked.update(engine.buttons)
                        engine.paused = paused
                    self.cfg.start_paused = paused
                    self.state["paused"] = paused
                elif operation == "speed":
                    speed = validate_speed(command.get("value"))
                    save_speed(speed)
                    self.cfg.pointer_speed = speed
                    self.state["speed"] = speed
                elif operation == "stop":
                    if engine:
                        engine.reset()
                    self.stopped.set()
                elif operation != "status":
                    raise ValueError("不支持的控制操作")
                answer.put(dict(self.state))
            except (ValueError, OSError, AttributeError) as exc:
                answer.put({"error": str(exc)})

    def close(self):
        self.closed.set()
        self.server.close()
        self.thread.join(timeout=1.5)
        self.path.unlink(missing_ok=True)
