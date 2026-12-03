# 开发约定

- 文档、注释和交流使用简体中文，标识符使用英文；版权归 wwwppp0801，MIT 许可。
- Python >= 3.11；核心依赖 python-evdev，GUI 使用发行版 python3-gi + GTK4/libadwaita；Gio 实现 SNI/dbusmenu，不混用 GTK3/Ayatana。`engine.py` 和 `config.py` 保持不依赖 evdev，便于无设备单测。
- 后台 IPC 使用用户独占运行目录的 0600 Unix socket，SO_PEERCRED 校验 UID；固定操作必须在映射循环执行，不在 socket 线程触碰引擎。图形界面不自动启动/恢复映射。测试 `python3 scripts/gui-smoke.py` 只注册托盘/显示窗口并查询状态，不启动服务。
- 不以 root 运行应用，不读取键盘设备，不默认独占手柄；修改清理路径时覆盖暂停、断连、退出及 SYN_DROPPED。
- 运行 `python3 -m unittest discover -s tests -v`、`ruff check .`、`ruff format --check .`、`bash -n install.sh scripts/build-deb.sh packaging/preinst` 和 `shellcheck install.sh scripts/build-deb.sh packaging/preinst`。
- 用 `python3 -m pad_companion --dry-run --duration 3` 做只读硬件诊断；实际注入测试必须先取得桌面用户明确同意。
- 安装测试使用 `tests/test_install.py` 的隔离 HOME/DESTDIR，不运行 sudo，不修改真实系统配置。
- 用户已授权 Cloudflare R2 分发及 pad.wangp.org 下载站；main 只更新预览频道，版本标签发布稳定版，手动发布也必须通过全部检查。禁止 GitHub Release / PyPI，禁止输出或提交 token。实际部署和 DNS 变更仍需由负责凭据的主代理执行。
- 下载站运行 `cd web && npm ci && npm test && npm run check`，发布逻辑由 unittest 覆盖；发布上传共用不可取消的串行锁，先写不可变对象、最后原子更新频道 manifest。PR 不允许接触发布 secrets。
