# HomyCafe Windows 轻量双窗口 `.exe` 壳（Tauri v2 + WebView2）

一个 `.exe`（约 5MB，复用 Windows 自带 Edge WebView2 内核）启动后拉起两个**完全独立**的窗口：
- `menu-display`：加载 `menuUrl`（默认 `http://127.0.0.1:8000/display/`），自动投放到第 2 块 27 寸副屏无边框全屏。
- `admin-panel`：加载 `manageUrl`（默认 `http://127.0.0.1:8000/admin/`），打开在主屏；点关闭自动缩到系统托盘，不影响菜单展示。

## 免重新打包配置

把 `config.example.json` 复制为 `config.json` 放在 `HomyCafe.exe` 同目录下，修改地址即可：
- **本地联调**：`"menuUrl": "http://127.0.0.1:8000/display/"`，`"manageUrl": "http://127.0.0.1:8000/admin/"`
- **部署域名示例**：`"menuUrl": "https://menu.example.com"`，`"manageUrl": "https://manage.example.com"`
- **纯挂墙单屏机**：把 `"openAdminOnStart"` 改为 `false`，`"displayMonitorIndex"` 改为 `0`

## Windows 构建命令

在安装了 Rust 和 Tauri CLI 的 Windows 电脑上执行：

```bash
cd desktop
cargo tauri build
```

产物位于 `desktop/src-tauri/target/release/bundle/`。
