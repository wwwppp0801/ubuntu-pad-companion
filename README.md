# Ubuntu Pad Companion

[![检查与构建](https://github.com/wwwppp0801/ubuntu-pad-companion/actions/workflows/ci.yml/badge.svg)](https://github.com/wwwppp0801/ubuntu-pad-companion/actions/workflows/ci.yml)

用手柄操作 Ubuntu 桌面的开源小工具，灵感来自 Windows Controller Companion。**0.2.0 提供 GTK4/libadwaita 图形界面、托盘及独立 systemd 用户后台，打在同一个 deb 中**。以普通用户读取 evdev 手柄，用 Linux uinput 输出虚拟鼠标和键盘，不依赖 X11 专属接口，适用于 GNOME Wayland 和 X11。

默认**暂停启动**，按 **Back + Start**（`BTN_SELECT + BTN_START`）恢复，再按暂停。没有自动游戏检测、屏幕键盘、应用专属配置、蓝牙配对工具或遥测；不会帮你启动或切换游戏。

## 安装：优先使用 deb

支持 Python **3.11+** 的 Ubuntu，CI 在 Ubuntu **24.04 / 26.04** 验证 deb，最低 Python 3.11 与当前 3.14 验证 Python 逻辑。不支持默认 Python 3.10 的 Ubuntu 22.04。软件包为 `Architecture: all`，不内置 evdev 二进制。

1. 打开 **[pad.wangp.org 下载页](https://pad.wangp.org)**，优先选择稳定版；想试最新 main 可选择预览版。尚未发布的频道会明确显示为空。
2. 下载 `.deb` 和 `SHA256SUMS` 到同一目录，运行 `sha256sum --ignore-missing -c SHA256SUMS` 校验完整性。页面同时展示每个文件的大小、SHA256 及版本 manifest。
3. 在下载目录执行：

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

`apt` 自动解决依赖：`python3 (>= 3.11)`、`python3-evdev (>= 1.6)`、`python3-gi`、`gir1.2-gtk-4.0`、`gir1.2-adw-1`、`udev`、`systemd`。安装过程不联网执行 pip、不安装开发依赖、不修改用户 HOME、不自动启动服务，不自动重载所有输入设备。已有 Python 环境或源代码目录不受影响。维护脚本只检查是否存在冲突的源码系统配置。

不要混用 deb 与源码安装。切换到 deb 前先停止并卸载源码用户/系统部分（见下文）；残留的 `~/.local/bin` 启动器及 `~/.config/systemd/user` 服务会优先于系统版本。deb 不会擅自扫描、删除其他用户 HOME。源码安装器会拒绝覆盖 deb 的系统规则，deb 会拒绝存在源码 `/etc` 规则的安装。

首次使用先观察 dry-run 日志，确认设备及映射，再运行真实模式。服务初始暂停；暂停时不移动鼠标，也不输出按键。

### 应用菜单与桌面启动器

系统和源码用户安装的 desktop 均直接引用实际 SVG **绝对路径**，不依赖图标主题缓存是否刷新。用户路径中的空格按 Desktop Entry 字符串规范保存为 `\s`，Icon 不是 Exec 参数，不加 shell 引号。复制到桌面时请沿用下述已安装入口，不另写主题名；重装后如桌面仍是旧副本，重新复制并设置信任即可。

deb 安装应用菜单入口和项目 SVG 图标，名称为「Ubuntu 手柄桌面伴侣」，`Terminal=false`、`Exec=... --gui`。旧 `--desktop-launch` 兼容跳转 GUI。界面显示运行/暂停、设备及故障状态，提供启动、停止、暂停/恢复、灵敏度滑杆和使用说明。多次点击只唤回同一窗口，不创建第二份映射。界面启动只查询状态，**不自动启动或恢复映射**。

托盘通过 Gio 原生实现 StatusNotifierItem + dbusmenu，不需要 Ayatana 或 GTK3。GNOME 需要 AppIndicator 扩展提供 `org.kde.StatusNotifierWatcher`（开发机已实测可注册）。关闭窗口保留托盘；菜单可打开窗口、启动/停止、暂停/恢复、选择慢/标准/快灵敏度，**退出菜单会停止映射并退出界面**。没有 watcher 或 watcher 消失时显示窗口解释，关闭窗口执行停止退出，不会隐形常驻。托盘用 ARGB IconPixmap，不依赖未安装的图标主题路径。界面仅适用于本地桌面会话，不启用 root 或 linger。

界面通过 `$XDG_RUNTIME_DIR/ubuntu-pad-companion.sock` 控制既有后台：0600 权限、独占运行目录、SO_PEERCRED 校验同 UID，仅接受 status/toggle/speed/stop 固定操作；启动/停止 systemd 使用固定参数，没有任意命令接口。socket 工作线程只排队，映射循环执行状态变更/释放操作。GUI 每秒同步状态，手柄 Back+Start 同步显示；无手柄仍可设置状态。旧 0.1 后台没有 IPC，升级后请重启服务。故障区域展示服务状态与 journalctl 指引，缺失 uinput 权限时不会要求以 root 运行。

灵敏度动态生效并原子保存到 `~/.config/ubuntu-pad-companion/gui-settings.json`（遵循 XDG_CONFIG_HOME），优先于 TOML 的 pointer_speed；**不重写 TOML，保留所有自定义映射和注释**。删除此独立文件可恢复 TOML 灵敏度。按“应用并保存”提交滑杆值，其他按钮/轴映射仍在 TOML 配置。退出/暂停/停止/断连释放合成按键。

源码 `bash install.sh --no-systemctl` 同样安装用户应用菜单和图标，不修改系统权限，也不启用服务；菜单入口使用实际安装路径，支持带空格的 HOME。之后可按需 `systemctl --user daemon-reload`、`systemctl --user enable --now ubuntu-pad-companion.service`。

如需桌面上也有图标，**以桌面用户手动执行**，不需要 sudo，安装包维护脚本不会写用户 HOME：

```bash
desktop_dir=$(xdg-user-dir DESKTOP)
# deb 安装使用系统入口；源码安装则选用户入口
entry=/usr/share/applications/org.wwwppp0801.UbuntuPadCompanion.desktop
user_entry="${XDG_DATA_HOME:-$HOME/.local/share}/applications/org.wwwppp0801.UbuntuPadCompanion.desktop"
if [ -f "$user_entry" ]; then entry=$user_entry; fi
install -m 755 "$entry" "$desktop_dir/org.wwwppp0801.UbuntuPadCompanion.desktop"
gio set "$desktop_dir/org.wwwppp0801.UbuntuPadCompanion.desktop" metadata::trusted true
```

桌面目录由 `xdg-user-dir DESKTOP` 查询（中文系统可能为 `~/桌面`），不要硬编码 `~/Desktop`。若 `gio` 提示不支持信任元数据，可在 GNOME 桌面右键选择「允许启动」；没有桌面图标扩展的环境请从应用菜单启动。卸载只清理安装器拥有的菜单入口和图标；手工复制的桌面快捷方式请自行删除，避免留下失效入口。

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
sudo apt install python3-evdev python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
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
python3 scripts/gui-smoke.py       # 真实 GTK / session bus，仅查询，不启动映射
```

CI 借鉴 clash-verge-rev 的检查组织方式，运行 push(main / v* 标签)、PR（文档路径过滤）及手动检查，最小 `contents: read`、矩阵 `fail-fast: false`。执行 lint/格式、Shell 检查、单测、隔离安装/卸载、CLI 冒烟、wheel/sdist 及 twine 检查；deb 在两个 Ubuntu runner 构建、检查 Depends/目录权限、可复现比较、真实 apt 安装/普通用户 dry-run/卸载。下载 Worker 也执行无网络单测和打包 dry-run。

全部检查 job 成功后，受信 main / v* 标签才进入 `cloudflare-publish` environment，重建唯一一套最终分发包并再次验证，再上传到 Cloudflare R2。PR（包括 fork PR）没有上传步骤或 secrets；手动运行非 main/版本标签也不发布。检查矩阵的中间包在 runner 销毁，不持久存储；最终 deb、wheel、sdist、SHA256SUMS 和 manifest **只保存在 R2**，不使用 GitHub artifact、GitHub Releases（包括空 Release）或 PyPI。CI 不做桌面注入。

deb 构建需要 `dpkg-deb`，默认固定时间戳及 0755 目录权限保证同一源码/工具链不受宿主 umask 影响，可用 `SOURCE_DATE_EPOCH` 覆盖。架构无关的 Python 代码放 `/usr/lib/ubuntu-pad-companion`，入口 `/usr/bin`，规则和用户服务位于 `/usr/lib` 的标准位置；无 postinst 自动启动动作。wheel/sdist 是面向 Python 开发者的分发包，桌面用户应选择 deb；源码安装需要完整源码，sdist 包含安装器及 packaging 文件。

## Cloudflare 下载站与发布运维

独立 Worker **ubuntu-pad-companion-downloads** 绑定独立私有 R2 bucket **ubuntu-pad-companion**，不修改 clash 下载站、bucket 或 DNS。Worker 从 R2 只读流式返回文件，支持 GET/HEAD、Range、ETag，静态页面自带 CSP，无外部脚本或 CDN 依赖。页面只通过同源 API 读取频道 manifest，所以发布后不必重新部署页面：

HTTP 约定：频道 API 的 GET/HEAD 始终全量 `200`、`no-store`，忽略 Range 和 If-None-Match；不可变下载支持 If-None-Match（含弱标签/列表/星号）返回 304。只有下载 GET 的有效单段字节 Range 返回 206；后缀和开放终点可用，终点超界裁剪，多段/格式错误/起点越界返回 416 与 `Content-Range: bytes */大小`。HEAD 忽略 Range，返回全量大小；If-Range 仅强 ETag 匹配时使用范围，否则返回全量 200（不支持日期验证）。R2 全量响应即使携带 range 元数据，也不据此生成 206。

```text
https://pad.wangp.org/api/stable.json      → channels/stable.json
https://pad.wangp.org/api/preview.json     → channels/preview.json
https://pad.wangp.org/downloads/...        → 对应 R2 对象

releases/0.2.0/{*.deb,*.whl,*.tar.gz,SHA256SUMS,manifest.json}
previews/<40位提交SHA>/{同上}
```

- main 成功构建 → `previews/<sha>/` → 更新预览指针。
- `v0.2.0` 标签必须与 `pad_companion.__version__` 相同且不带预发布后缀 → `releases/0.2.0/` → 更新稳定指针。
- `v0.2.0-rc.1` 这样的预发布标签只更新预览频道，不污染稳定版。
- 先写完包、SHA256SUMS、版本 manifest，最后单对象 PUT 原子更新频道指针；缓存策略为频道 `no-store`、不可变版本一年缓存。
- 相同版本/提交禁止不同内容覆盖；同内容重试不改不可变 manifest。旧运行不能回退更新的频道，较低稳定版本也不会覆盖较高稳定版本。
- 发布 job 共用不可取消的 concurrency 锁，可信 push 不取消中途上传；PR 仍取消旧检查。锁只覆盖本仓库 CI，**不要并发手工调用发布脚本**。GitHub 同组排队可能合并待运行任务；每个已开始发布的构建都串行推进。
- 每次主版本发布前先更新代码版本号并通过 main，再推匹配 tag；不要移动已有标签。main 同一提交的重跑如因上游构建工具变化产生不同文件会安全拒绝，应该使用新提交，而不是强行覆盖。

### 一次性资源与 secrets（由管理员执行）

本仓库不存储、不打印真实 token。现有 clash token 可经安全流程设置到目标仓库，但须先确认它有目标资源权限；建议之后拆分最小权限 token。

GitHub environment `cloudflare-publish`：

| 名称 | 类型 | 用途 |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN` | Secret | R2 Object Read/Write；站点部署还需 Workers Scripts Edit / Workers Routes 或自定义域名及对应 Zone 权限 |
| `CLOUDFLARE_ACCOUNT_ID` | Secret | 目标 Cloudflare Account，不在日志输出 |
| `R2_BUCKET` | Repository variable，可省略 | 默认 `ubuntu-pad-companion`，如更改须同步 wrangler.jsonc 绑定 |

environment 可限制只允许 main 和匹配版本 tag，并启用审批（自动更新是否需审批由管理员决定）。不要用 pull_request_target 或把 secrets 暴露给 PR。R2 bucket 保持私有，无需公开 r2.dev；下载只经过 Worker，后者不包含 API token。

推荐首次在 GitHub 手动运行「部署下载站」，勾选 `bootstrap`。该任务用 API 验证 bucket：只有明确 NoSuchBucket 才允许创建，权限失败或未知 404 均停止；随后重新确认资源存在再部署。普通站点部署只验证既有 bucket，不自行创建。API / Wrangler 失败仅打印 HTTP 状态或退出码，不转发原始响应和账号值；这会牺牲部分诊断细节，避免凭据意外进入日志。

在授权的管理员终端安全注入上述环境变量（不要将 token 写命令历史/文件），然后：

```bash
cd web
npm ci
WRANGLER_SEND_METRICS=false npx wrangler r2 bucket create ubuntu-pad-companion
npm test
npm run check                 # 仅 dry-run，不需要凭据
npm run deploy                # 实际部署并绑定 pad.wangp.org；确认该域名空闲后再执行
```

`web/wrangler.jsonc` 管理 Worker、R2 绑定和 `pad.wangp.org` 自定义域名。首次部署、资源创建与 DNS 须管理员确认；正常后 `.github/workflows/site.yml` 在 main 的 web 变动或手动触发时先检查后部署。构建工作流不会重部署站点，发布只更新 R2。

检查与发布脚本：

```bash
python3 -m unittest discover -s tests -v
(cd web && npm ci && npm test && npm run check)
# 预演，不访问 R2、不需要 token；dist 必须有三种最终包
python3 scripts/publish.py --version 0.2.0 --sha <40位SHA> \
  --ref refs/heads/main --run-number 1 --run-id 123 --dry-run
```

实际发布由 CI 完成，不建议本地上传未经矩阵检查的包。故障恢复：保持已成功频道不变，先修复并重跑失败 CI；若版本前缀已存在而内容冲突，使用新版本/提交。不要删频道后再发布，不要覆盖旧包。SHA256 是完整性校验，不等于独立的代码签名。预览对象默认保留，需要生命周期清理时只清理不再被频道引用的旧前缀，不给当前版本设置盲目到期策略。

### 实测与尚未验证

开发机 Ubuntu 26.04 / GNOME Wayland / Python 3.14，已只读枚举并限时 dry-run：`Microsoft X-Box 360 pad`（045e:028e），摇杆范围 -32768..32767、flat 128、十字轴 -1..1。未为开发验证注入桌面点击或按键；真实 uinput 捕获闭环、实际桌面拖动/快捷键、热拔插、X11、其他品牌手柄需独立验证。CI 的成功与否以对应提交在 GitHub 的实际运行记录为准，不把本地语法检查等同于远程通过。

## 目录

```text
pad_companion/   配置、引擎、设备适配、私有 IPC、GTK4 界面及 SNI 托盘
tests/          unittest 单测和隔离安装测试
packaging/      udev、模块、systemd 用户服务、deb 入口及冲突检查
scripts/        deb 构建/校验与 R2 发布脚本
web/            pad.wangp.org 下载页、只读 R2 Worker 及测试
.github/        检查、R2 发布与 Cloudflare 站点部署工作流
```

MIT License，Copyright © 2026 wwwppp0801。
