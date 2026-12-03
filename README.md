# Ubuntu Pad Companion

[![检查与构建](https://github.com/wwwppp0801/ubuntu-pad-companion/actions/workflows/ci.yml/badge.svg)](https://github.com/wwwppp0801/ubuntu-pad-companion/actions/workflows/ci.yml)

用手柄操作 Ubuntu 桌面的开源小工具，灵感来自 Windows Controller Companion。**当前是 CLI + systemd 用户服务，不是 GUI 复刻版**。以普通用户读取 evdev 手柄，用 Linux uinput 输出虚拟鼠标和键盘，不依赖 X11 专属接口，适用于 GNOME Wayland 和 X11。

默认**暂停启动**，按 **Back + Start**（`BTN_SELECT + BTN_START`）恢复，再按暂停。没有自动游戏检测、屏幕键盘、应用专属配置、蓝牙配对工具或遥测；不会帮你启动或切换游戏。

## 安装：优先使用 deb

支持 Python **3.11+** 的 Ubuntu，CI 在 Ubuntu **24.04 / 26.04** 验证 deb，最低 Python 3.11 与当前 3.14 验证 Python 逻辑。不支持默认 Python 3.10 的 Ubuntu 22.04。软件包为 `Architecture: all`，不内置 evdev 二进制。

1. 打开 [Actions → 检查与构建](https://github.com/wwwppp0801/ubuntu-pad-companion/actions/workflows/ci.yml)，选择对应提交的**成功运行**。
2. 下载底部 `ubuntu-pad-companion-deb-ubuntu-24.04` 或 `ubuntu-pad-companion-deb-ubuntu-26.04` artifact，解压 ZIP。下载 artifact 通常需要登录 GitHub。
3. 在解压目录执行：

```bash
sudo apt install ./ubuntu-pad-companion_*.deb
# 安装后重启：加载 uinput，重新应用 udev 和登录会话 ACL。
# 重启回到桌面后，以普通用户执行：
ubuntu-pad-companion --help
ubuntu-pad-companion --list-devices
ubuntu-pad-companion --dry-run --duration 5
systemctl --user daemon-reload
systemctl --user enable --now ubuntu-pad-companion.service
journalctl --user -u ubuntu-pad-companion.service -f
```

`apt` 自动解决依赖：`python3 (>= 3.11)`、`python3-evdev (>= 1.6)`、`udev`、`systemd`。安装过程不联网执行 pip、不安装开发依赖、不修改用户 HOME、不自动启动服务，不自动重载所有输入设备。已有 Python 环境或源代码目录不受影响。维护脚本只检查是否存在冲突的源码系统配置。

不要混用 deb 与源码安装。切换到 deb 前先停止并卸载源码用户/系统部分（见下文）；残留的 `~/.local/bin` 启动器及 `~/.config/systemd/user` 服务会优先于系统版本。deb 不会擅自扫描、删除其他用户 HOME。源码安装器会拒绝覆盖 deb 的系统规则，deb 会拒绝存在源码 `/etc` 规则的安装。

首次使用先观察 dry-run 日志，确认设备及映射，再运行真实模式。服务初始暂停；暂停时不移动鼠标，也不输出按键。

## 默认操作

| 手柄操作 | 桌面动作 |
| --- | --- |
| 左摇杆 | 鼠标移动，带死区、指数速度曲线、平滑和小数累积 |
| 右摇杆上下 | 垂直滚轮（上推向上） |
| 右摇杆左右 | 水平滚轮 |
| A / `BTN_SOUTH` | 鼠标左键，可按住拖动 |
| B / `BTN_EAST` | 鼠标右键 |
| X / `BTN_WEST` | Enter |
| Y / `BTN_NORTH` | Escape |
| 左/右肩键 | Ctrl+PageUp / Ctrl+PageDown（常用于切换标签页） |
| 左/右摇杆按下 | 鼠标中键 / Space |
| 十字方向键 | 键盘方向键 |
| Back + Start | 暂停 / 恢复，不向桌面输出这两个键 |

ABXY 的字母位置随品牌而异，以 evdev 的位置名称为准；请不要仅凭壳上的字母判断。扳机轴、Guide 键默认不映射。肩键组合只在按住时保持，按释放时逆序松开；多个映射共用 Ctrl 等修饰键时计数管理，不会提前释放。

玩游戏前**手动暂停**。本工具不 `EVIOCGRAB` 独占手柄，所以原始手柄输入始终会传给游戏；暂停组合键也仍可能被游戏接收。暂停不是游戏输入拦截器。

## 配置和诊断

```bash
mkdir -p ~/.config/ubuntu-pad-companion
cp /usr/share/doc/ubuntu-pad-companion/config.example.toml \
   ~/.config/ubuntu-pad-companion/config.toml
# 修改后重启服务
systemctl --user restart ubuntu-pad-companion.service

# 手工运行前先停后台服务，避免双重输入；每用户只允许一个运行实例
systemctl --user stop ubuntu-pad-companion.service
ubuntu-pad-companion --device /dev/input/by-id/你的手柄-event-joystick \
  --config ~/.config/ubuntu-pad-companion/config.toml --dry-run --duration 10
```

默认配置路径为 `$XDG_CONFIG_HOME/ubuntu-pad-companion/config.toml`（通常 `~/.config/...`），不存在则使用内置默认值。显式 `--config` 路径缺失会报错。配置改动不热加载，需重启；每次连接/重连都会遵循 `start_paused`（默认 true）。禁用默认按钮映射用空字符串，不是删除示例中的那一行。暂停按钮不得同时配置输出映射。

- `--list-devices`：只读枚举支持的设备、按钮、ABS min/max/flat/fuzz。
- `--device PATH`：指定事件节点或稳定 by-id 链接；不指定时按路径排序选择首个可读独立手柄。不读传统 `/dev/input/jsN`。
- `--dry-run`：不创建、打开或写入 uinput，仅记录拟输出；仍遵守默认暂停，按组合键后才有动作日志。
- `--duration SECONDS`：限时运行并清理，便于诊断。`Ctrl+C` / SIGTERM 也正常退出。
- 不可读的普通键盘节点不会作为手柄打开后读取事件；设备筛选拒绝具备键盘按键能力的混合节点。无法读取所有输入节点不等于安装失败。

摇杆范围来自真实 `AbsInfo.min/max`，中心为区间中点，不假设固定 `±32767`；有效死区取配置与驱动 flat 的较大值。没有自动学习中心漂移；明显漂移请调大 `deadzone`。`pointer_speed` 单位是最大近似像素/秒，实际桌面加速仍可能改变体感；`scroll.speed` 单位是普通滚轮刻度/秒。

无设备时每秒重试，断开后释放所有合成按键并重连；指定 by-id 可避免 event 编号变化。未指定设备时重连可能选择另一只手柄。新连接时已按住的按钮须松开再按，防止意外点击；事件队列丢帧 `SYN_DROPPED` 时释放按键并查询设备当前状态。暂停、断连、正常退出均释放按键并清除运动累积；SIGKILL/断电不能执行 Python 清理，内核关闭 uinput 设备，但不应拿强杀代替正常停止。

## 权限与安全边界（请先读）

**uinput 访问权限等价于能够模拟任意键盘和鼠标输入。** 即使本项目仅映射手柄，持有 `/dev/uinput` 访问权的其他程序也能创建虚拟键鼠、操作当前桌面，包括输入命令。不要给不可信用户授权，不要把应用作为 root 运行。

规则只给 `ID_INPUT_JOYSTICK=1` 且不带 `ID_INPUT_KEYBOARD=1` / `ID_INPUT_KEY=1` 的 `event*` 节点加 `uaccess`，及单独的 `/dev/uinput` 节点加 `uaccess`。ACL 由 systemd/logind 授予当前活动本地会话，不使用 `MODE=0666`，不加入 `input` 组，**不授予所有真实键盘的读取权限**。现有系统规则可能已授予更宽权限；本项目不改动或撤销别的软件规则。

uinput 不能按「仅当前应用 / 仅鼠标移动」在内核节点级别细分权限。规则也不能防御恶意 USB 设备伪装；保守拒绝混合键盘节点可能使某些复合手柄无法使用，优先使用其独立 joystick 事件节点，不要通过开放全部 input 组来解决。仅通过 SSH、非活动会话或无 logind 环境不保证有 ACL；此设计面向已登录的本地桌面用户。

后台服务跟随 `graphical-session.target`，不启用 linger。退出桌面后应停止服务。权限失效时应用会报中文错误而非要求 sudo。桌面合成器/应用仍可拒绝虚拟输入，登录界面、安全输入区域及沙盒特殊策略不作承诺。

## 源码运行与可审阅安装器

```bash
# 仅用户明确执行系统依赖安装；脚本不会自行 sudo/apt
sudo apt install python3-evdev
python3 -m pad_companion --list-devices
python3 -m pad_companion --dry-run --duration 5

# 两部分分开审阅，均幂等
bash install.sh --dry-run
bash install.sh --system --dry-run
bash install.sh                    # 普通用户：复制应用及用户服务，不自动启用
sudo bash install.sh --system      # 仅规则和 modules-load 配置
# 重启后
systemctl --user enable --now ubuntu-pad-companion.service
```

用户部分位于 `~/.local/share/ubuntu-pad-companion`、`~/.local/bin/ubuntu-pad-companion`、`~/.config/systemd/user/ubuntu-pad-companion.service`；示例复制到用户配置目录，**不覆盖 config.toml**。修改源码后需重新安装用户部分。`--no-systemctl` 可用于离线安装；`--system --destdir /绝对/隔离目录` 仅生成系统配置，不影响宿主机。脚本拒绝覆盖没有本项目标记的同名文件/目录，不覆盖其他项目配置。安装器固定使用 `/usr/bin/python3` 及发行版 evdev，不依赖 shell 虚拟环境。

`pip install .` / `pipx install .` 也可安装 CLI，但**不会安装**系统权限规则或用户服务；有权限且依赖可用时可直接从项目目录 `python3 -m pad_companion`。

### 卸载

deb 安装：

```bash
systemctl --user disable --now ubuntu-pad-companion.service
sudo apt remove ubuntu-pad-companion
systemctl --user daemon-reload
```

源码安装（在原源码目录执行）：

```bash
bash install.sh --uninstall
sudo bash install.sh --system --uninstall
```

两种方式都保留用户 `config.toml`，如不再需要可自行删除 `~/.config/ubuntu-pad-companion`。停掉所有手动实例。**卸载规则不会立即撤销当前设备 ACL 或卸载正在使用的内核模块，请重启**；不通过重载所有输入设备打断用户桌面。原先已存在的其他系统权限不受本项目卸载影响。

## 开发、CI 与构建

```bash
python3 -m unittest discover -s tests -v  # 无需 pytest，无设备也能运行
bash -n install.sh scripts/build-deb.sh
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/ruff format --check .
shellcheck install.sh scripts/build-deb.sh
.venv/bin/python -m build
bash scripts/build-deb.sh
python3 scripts/check-deb.py dist/*.deb
```

CI 借鉴 clash-verge-rev 的检查组织方式，但只使用本项目所需的 Python/Linux 检查：push(main)、PR（文档路径过滤）及手动触发，最小 `contents: read`，并发取消旧运行，矩阵 `fail-fast: false`。执行 lint/格式、Shell 检查、单测、隔离安装/卸载、CLI 冒烟、wheel/sdist 构建及 twine 检查；deb 在两个 Ubuntu runner 构建、校验 Depends/文件布局、二次构建字节比较、真实 apt 安装与普通用户 dry-run、卸载检查，全部成功后才上传 artifact。CI 不做桌面注入、不自动发布 GitHub Release / PyPI，也没有部署或凭据需求。

deb 构建需要 `dpkg-deb`，默认固定时间戳保证同一源码/工具链可复现，可用 `SOURCE_DATE_EPOCH` 覆盖。架构无关的 Python 代码放 `/usr/lib/ubuntu-pad-companion`，入口 `/usr/bin`，规则和用户服务位于 `/usr/lib` 的标准位置；无 postinst 自动启动动作。wheel/sdist artifact 是面向 Python 开发者的分发包，桌面用户应选择 deb；仅下载附带的 `install.sh` 不能执行源码安装，它还需要完整源码（sdist 包含安装器及 packaging 文件）。

### 实测与尚未验证

开发机 Ubuntu 26.04 / GNOME Wayland / Python 3.14，已只读枚举并限时 dry-run：`Microsoft X-Box 360 pad`（045e:028e），摇杆范围 -32768..32767、flat 128、十字轴 -1..1。未为开发验证注入桌面点击或按键；真实 uinput 捕获闭环、实际桌面拖动/快捷键、热拔插、X11、其他品牌手柄需独立验证。CI 的成功与否以对应提交在 GitHub 的实际运行记录为准，不把本地语法检查等同于远程通过。

## 目录

```text
pad_companion/   配置、纯逻辑引擎、Linux 设备适配、CLI
tests/          unittest 单测和隔离安装测试
packaging/      udev、模块、systemd 用户服务、deb 入口及冲突检查
scripts/        deb 构建与内容校验
.github/        检查与构建工作流（无自动发布）
```

MIT License，Copyright © 2026 wwwppp0801。
