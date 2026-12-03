#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf '%s\n' '用法：bash install.sh [--user | --system] [--dry-run] [--uninstall]' \
        '  --user           默认：复制应用、启动器、示例配置和 systemd 用户服务，不自动启动' \
        '  --system         仅部署最小 udev 权限及 uinput 开机模块配置，需要显式 sudo' \
        '  --dry-run        只打印计划，不创建、修改、删除文件，也不调用 systemctl' \
        '  --uninstall      卸载所选部分，保留用户的 config.toml' \
        '  --no-systemctl   用户安装不调用 systemctl（用于离线/隔离验证）' \
        '  --destdir DIR    仅 --system：写入隔离绝对路径，不需 root，不触发系统命令'
}

mode=user dry_run=0 uninstall=0 no_systemctl=0 destdir=''
while (($#)); do
    case "$1" in
        --user) mode=user ;;
        --system) mode=system ;;
        --dry-run) dry_run=1 ;;
        --uninstall) uninstall=1 ;;
        --no-systemctl) no_systemctl=1 ;;
        --destdir) shift; [[ $# -gt 0 ]] || { usage >&2; exit 2; }; destdir=$1 ;;
        -h|--help) usage; exit 0 ;;
        *) printf '未知参数：%s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
fail() { printf '错误：%s\n' "$*" >&2; exit 2; }
run() {
    printf '  '; printf '%q ' "$@"; printf '\n'
    if (( ! dry_run )); then "$@"; fi
}

safe_path() {
    [[ $1 == /* && $1 != *'%'* && $1 != *'"'* && $1 != *\\* && $1 != *$'\n'* && $1 != *$'\r'* ]] \
        || fail '安装路径必须是绝对路径，且不能包含百分号、引号、反斜线或换行'
}

owned_system_file() {
    if [[ -e $1 || -L $1 ]]; then
        [[ -f $1 && ! -L $1 ]] || fail "拒绝替换非普通文件：$1"
        IFS= read -r first < "$1" || true
        [[ $first == '# ubuntu-pad-companion 管理'* ]] || fail "拒绝覆盖其他项目配置：$1"
    fi
}

if [[ $mode == system ]]; then
    if [[ -n $destdir ]]; then
        safe_path "$destdir"
        [[ $destdir != / && $destdir != */../* && $destdir != */.. ]] || fail 'destdir 不得为根目录或包含 ..'
    elif (( EUID != 0 && ! dry_run )); then
        fail '系统部分需要用户明确运行 sudo bash install.sh --system；本脚本不会自行提权'
    fi
    rules="$destdir/etc/udev/rules.d/70-ubuntu-pad-companion.rules"
    modules="$destdir/etc/modules-load.d/ubuntu-pad-companion.conf"
    if [[ -z $destdir && -e /usr/lib/udev/rules.d/70-ubuntu-pad-companion.rules ]]; then
        fail '检测到 deb 安装的系统规则；请使用 apt 管理，不要混用源码系统安装'
    fi
    owned_system_file "$rules"
    owned_system_file "$modules"
    if (( uninstall )); then
        run rm -f -- "$rules" "$modules"
    else
        run install -d -m 755 -- "$(dirname -- "$rules")" "$(dirname -- "$modules")"
        run install -m 644 -- "$source_dir/packaging/70-ubuntu-pad-companion.rules" "$rules"
        run install -m 644 -- "$source_dir/packaging/modules-load.conf" "$modules"
    fi
    printf '%s\n' '未触发全局 udev 重载。实际系统安装/卸载后请重启；当前会话的旧 ACL 不会立即撤销。'
    exit 0
fi

[[ -z $destdir ]] || fail '--destdir 只能与 --system 一起使用'
if [[ -e /usr/lib/ubuntu-pad-companion/pad_companion/cli.py ]] && (( ! uninstall )); then
    fail '检测到 deb 安装；直接使用 /usr/bin/ubuntu-pad-companion，不要同时安装用户副本'
fi
(( EUID != 0 )) || [[ ${PAD_COMPANION_ALLOW_ROOT_TEST:-0} == 1 && $no_systemctl == 1 ]] \
    || fail '用户安装不要使用 sudo，请回到普通桌面用户'
data_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/ubuntu-pad-companion
config_dir=${XDG_CONFIG_HOME:-"$HOME/.config"}/ubuntu-pad-companion
bin_dir="$HOME/.local/bin"
service_dir=${XDG_CONFIG_HOME:-"$HOME/.config"}/systemd/user
launcher="$bin_dir/ubuntu-pad-companion"
service="$service_dir/ubuntu-pad-companion.service"
applications_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/applications
icons_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/icons/hicolor/scalable/apps
desktop="$applications_dir/org.wwwppp0801.UbuntuPadCompanion.desktop"
icon="$icons_dir/org.wwwppp0801.UbuntuPadCompanion.svg"
for path in "$data_dir" "$config_dir" "$bin_dir" "$service_dir" "$applications_dir" "$icons_dir"; do safe_path "$path"; done
[[ ! -L $data_dir ]] || fail "拒绝操作符号链接目录：$data_dir"
if [[ -d $data_dir && ! -f $data_dir/.ubuntu-pad-companion-owned ]]; then
    fail "拒绝覆盖未知应用目录：$data_dir"
fi
for path in "$launcher" "$service" "$desktop" "$icon"; do
    if [[ -e $path || -L $path ]]; then
        [[ ! -L $path ]] || fail "拒绝覆盖符号链接：$path"
        if ! /usr/bin/python3 -c 'import pathlib,sys; sys.exit("# ubuntu-pad-companion 管理" not in pathlib.Path(sys.argv[1]).read_text())' "$path"; then
            fail "拒绝覆盖其他文件：$path"
        fi
    fi
done
if (( uninstall )); then
    if (( ! no_systemctl )); then
        # 未启用的服务可能返回非零，但不能在停止失败时删除仍运行的应用。
        if (( dry_run )); then
            run systemctl --user disable --now ubuntu-pad-companion.service
        else
            load_state=$(systemctl --user show --property=LoadState --value ubuntu-pad-companion.service) \
                || fail '无法访问用户服务管理器；离线卸载可用 --no-systemctl'
            if [[ $load_state != not-found ]]; then
                systemctl --user stop ubuntu-pad-companion.service || fail '无法停止服务；请先手动停止'
                systemctl --user disable ubuntu-pad-companion.service
            fi
        fi
    fi
    run rm -f -- "$launcher" "$service" "$desktop" "$icon"
    run rm -rf -- "$data_dir"
    printf '%s\n' '保留用户配置目录；运行中的手动实例请自行停止。'
else
    if (( ! dry_run )); then
        /usr/bin/python3 -c 'import evdev,tomllib,gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk,Adw' || fail '请先安装 python3-evdev、python3-gi、gir1.2-gtk-4.0、gir1.2-adw-1'
    fi
    run install -d -m 755 -- "$data_dir" "$config_dir" "$bin_dir" "$service_dir" "$applications_dir" "$icons_dir"
    run cp -R -- "$source_dir/pad_companion" "$data_dir/"
    run install -m 644 -- "$source_dir/LICENSE" "$data_dir/LICENSE"
    run install -m 644 -- "$source_dir/config.example.toml" "$config_dir/config.example.toml"
    run install -m 644 -- "$source_dir/packaging/org.wwwppp0801.UbuntuPadCompanion.svg" "$icon"
    if (( ! dry_run )); then
        printf '%s\n' '# ubuntu-pad-companion 管理' > "$data_dir/.ubuntu-pad-companion-owned"
        {
            printf '%s\n' '#!/usr/bin/python3' '# ubuntu-pad-companion 管理' 'import sys'
            /usr/bin/python3 -c 'import sys; print("sys.path.insert(0, " + repr(sys.argv[1]) + ")")' "$data_dir"
            printf '%s\n' 'from pad_companion.cli import main' 'raise SystemExit(main())'
        } > "$launcher"
        chmod 755 "$launcher"
        # Desktop Entry 规范要求引号内的 $ / 反引号经两层反斜线转义，不让 shell 展开。
        # shellcheck disable=SC2016
        /usr/bin/python3 -c 'import pathlib,sys; source=pathlib.Path(sys.argv[1]).read_text(); executable=sys.argv[2].replace("$", r"\\$").replace("`", r"\\`"); source=source.replace("Exec=/usr/bin/ubuntu-pad-companion --gui", "Exec=\""+executable+"\" --gui"); icon=sys.argv[4].replace("\\", r"\\").replace(" ", r"\s").replace("\t", r"\t"); source=source.replace("Icon=/usr/share/icons/hicolor/scalable/apps/org.wwwppp0801.UbuntuPadCompanion.svg", "Icon="+icon); pathlib.Path(sys.argv[3]).write_text(source)' \
            "$source_dir/packaging/org.wwwppp0801.UbuntuPadCompanion.desktop" "$launcher" "$desktop" "$icon"
        chmod 644 "$desktop"
        cat > "$service" <<EOF
# ubuntu-pad-companion 管理
[Unit]
Description=Ubuntu 手柄桌面伴侣（默认暂停）
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart="$launcher"
Restart=on-failure
RestartSec=3
TimeoutStopSec=5
UMask=0077
NoNewPrivileges=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictRealtime=yes

[Install]
WantedBy=graphical-session.target
EOF
    else
        printf '  写入受管理的启动器 %q 和用户服务 %q；保留 config.toml\n' "$launcher" "$service"
    fi
    printf '%s\n' '安装完成后按需执行：systemctl --user enable --now ubuntu-pad-companion.service'
fi
if (( ! no_systemctl )); then run systemctl --user daemon-reload; fi
