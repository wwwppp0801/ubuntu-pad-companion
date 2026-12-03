# 开发约定

- 文档、注释和交流使用简体中文，标识符使用英文；版权归 wwwppp0801，MIT 许可。
- Python >= 3.11；运行时只依赖 python-evdev。`engine.py` 和 `config.py` 保持不依赖 evdev，便于无设备单测。
- 不以 root 运行应用，不读取键盘设备，不默认独占手柄；修改清理路径时覆盖暂停、断连、退出及 SYN_DROPPED。
- 运行 `python3 -m unittest discover -s tests -v`、`ruff check .`、`ruff format --check .`、`bash -n install.sh scripts/build-deb.sh packaging/preinst` 和 `shellcheck install.sh scripts/build-deb.sh packaging/preinst`。
- 用 `python3 -m pad_companion --dry-run --duration 3` 做只读硬件诊断；实际注入测试必须先取得桌面用户明确同意。
- 安装测试使用 `tests/test_install.py` 的隔离 HOME/DESTDIR，不运行 sudo，不修改真实系统配置。
- GitHub Actions 只检查和打包，不部署、不发布 GitHub Release 或 PyPI；修改 CI 后以远程实际结果为准。
