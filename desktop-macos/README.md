# HomyCafe macOS 原生双窗口版（Swift + WKWebView）

与 Windows 轻量双窗口 `.exe` 功能**完全一致**，直接复用 macOS 系统自带 `WKWebView`（无 Chromium 冗余，仅几百 KB）。

## 功能特点
- 一个 `/Applications/HomyCafe.app` 启动后自动拉起两个独立窗口：
  - **`Homy · 27寸菜单大屏`**：有副屏时自动投到副屏，单屏时打开清爽 16:9 窗口，支持全屏切换。
  - **`Homy · 后台管理`**：完整密码/API Key 登录、增删改查、原生图片选择上传、删除确认弹窗、`Cmd+C / Cmd+V / Cmd+A` 快捷键。
- 顶部菜单栏常驻 **`☕ Homy`** 图标：关闭窗口只隐藏不退出，随时点菜单栏一键呼出或刷新两个页面。
- 配置文件位于 `~/Library/Application Support/HomyCafe/config.json`（也可在菜单栏点「打开配置文件」直接改）。

## 切换为正式群晖域名

把 `~/Library/Application Support/HomyCafe/config.json` 中的地址改为：
```json
{
  "displayFullscreen": true,
  "displayMonitorIndex": 1,
  "manageUrl": "http://127.0.0.1:8000/admin/",
  "menuUrl": "http://127.0.0.1:8000/display/",
  "openAdminOnStart": true,
  "openDisplayOnStart": true
}
```
然后在菜单栏点「重新加载配置并刷新」即可生效，无需重新编译。

## 重新编译安装
```bash
bash desktop-macos/build_and_install.sh
```
