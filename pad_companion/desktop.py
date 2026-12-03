"""终端桌面启动入口；状态或错误停留可读，不自动接管后台实例。"""

import subprocess


def wait_for_close():
    try:
        input("\n按 Enter 关闭此窗口……")
    except (EOFError, KeyboardInterrupt):
        pass


def launch(run):
    print("Ubuntu 手柄桌面伴侣", flush=True)
    print("默认暂停；Back + Start 恢复/暂停（自定义配置以运行日志为准）。", flush=True)
    print("前台运行时按 Ctrl+C 安全退出；玩游戏前请暂停。", flush=True)
    try:
        status = subprocess.run(
            ["systemctl", "--user", "is-active", "ubuntu-pad-companion.service"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        active = status.returncode == 0 and status.stdout.strip() == "active"
    except (OSError, subprocess.TimeoutExpired):
        active = False
    if active:
        print("\n后台用户服务已运行，本窗口不会再启动第二个实例。", flush=True)
        print("运行中不代表已恢复；请按配置的组合键切换暂停状态。", flush=True)
        print(
            "查看日志：journalctl --user -u ubuntu-pad-companion.service -f", flush=True
        )
        print(
            "停止后台：systemctl --user stop ubuntu-pad-companion.service", flush=True
        )
        print("关闭本窗口不会停止后台服务。", flush=True)
        result = 0
    else:
        print("\n未检测到活动后台服务，开始前台运行。", flush=True)
        result = run()
        print(
            "\n前台运行已结束；若提示已有实例，请先关闭它或停止后台服务。", flush=True
        )
    wait_for_close()
    return result
