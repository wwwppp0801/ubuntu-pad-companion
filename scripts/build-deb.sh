#!/usr/bin/env bash
set -euo pipefail
umask 022

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
version=$(PYTHONPATH="$root" python3 -c 'from pad_companion import __version__; print(__version__)')
output=${1:-"$root/dist"}
[[ $output == /* ]] || output="$PWD/$output"
epoch=${SOURCE_DATE_EPOCH:-1796256000}
[[ $epoch =~ ^[0-9]+$ ]] || { printf '%s\n' 'SOURCE_DATE_EPOCH 必须是非负整数' >&2; exit 2; }
command -v dpkg-deb >/dev/null || { printf '%s\n' '需要 dpkg-deb（Ubuntu 的 dpkg 包）' >&2; exit 2; }
stage=$(mktemp -d)
chmod 0755 "$stage"
trap 'rm -rf -- "$stage"' EXIT

install -d -m 755 "$stage/DEBIAN" "$stage/usr/bin" "$stage/usr/lib/ubuntu-pad-companion" \
    "$stage/usr/lib/systemd/user" "$stage/usr/lib/udev/rules.d" \
    "$stage/usr/lib/modules-load.d" "$stage/usr/share/doc/ubuntu-pad-companion" \
    "$stage/usr/share/applications" "$stage/usr/share/icons/hicolor/scalable/apps" "$output"
cp -R "$root/pad_companion" "$stage/usr/lib/ubuntu-pad-companion/"
# 不把本机解释器生成的缓存打进架构无关的包。
python3 -c 'import pathlib,shutil,sys; [shutil.rmtree(p) for p in pathlib.Path(sys.argv[1]).rglob("__pycache__")]' "$stage"
install -m 755 "$root/packaging/ubuntu-pad-companion" "$stage/usr/bin/ubuntu-pad-companion"
install -m 644 "$root/packaging/ubuntu-pad-companion.service" "$stage/usr/lib/systemd/user/"
install -m 644 "$root/packaging/70-ubuntu-pad-companion.rules" "$stage/usr/lib/udev/rules.d/"
install -m 644 "$root/packaging/modules-load.conf" "$stage/usr/lib/modules-load.d/ubuntu-pad-companion.conf"
install -m 644 "$root/config.example.toml" "$stage/usr/share/doc/ubuntu-pad-companion/"
install -m 644 "$root/README.md" "$stage/usr/share/doc/ubuntu-pad-companion/"
install -m 644 "$root/LICENSE" "$stage/usr/share/doc/ubuntu-pad-companion/copyright"
install -m 755 "$root/packaging/preinst" "$stage/DEBIAN/preinst"
install -m 644 "$root/packaging/org.wwwppp0801.UbuntuPadCompanion.desktop" "$stage/usr/share/applications/"
install -m 644 "$root/packaging/org.wwwppp0801.UbuntuPadCompanion.svg" "$stage/usr/share/icons/hicolor/scalable/apps/"
cat > "$stage/DEBIAN/control" <<EOF
Package: ubuntu-pad-companion
Version: $version
Section: utils
Priority: optional
Architecture: all
Maintainer: wwwppp0801 <wwwppp0801@users.noreply.github.com>
Depends: python3 (>= 3.11), python3-evdev (>= 1.6), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, udev, systemd
Homepage: https://github.com/wwwppp0801/ubuntu-pad-companion
Description: Gamepad mouse and keyboard companion for Ubuntu
 Maps evdev gamepad input to a virtual uinput mouse and keyboard on
 Wayland and X11. Starts paused and runs as an unprivileged user service.
EOF
# 包管理器拥有全部系统文件，不在维护脚本中重载设备或自动启用用户服务。
export SOURCE_DATE_EPOCH="$epoch"
python3 -c 'import os,pathlib,sys; root=pathlib.Path(sys.argv[1]); epoch=int(sys.argv[2]); [os.utime(p,(epoch,epoch),follow_symlinks=False) for p in sorted(root.rglob("*"),reverse=True)]; os.utime(root,(epoch,epoch))' "$stage" "$epoch"
dpkg-deb --root-owner-group --build "$stage" "$output/ubuntu-pad-companion_${version}_all.deb"
