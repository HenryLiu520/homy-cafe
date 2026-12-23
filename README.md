# HOMY 後素 · 咖啡店数字菜单与 AI 后台管理系统

前后端分离的咖啡店模块化展示与运营系统，包含 **27 寸纯展示菜单大屏**、**固定侧栏 + 实时小屏预览后台管理页**、**DeepSeek AI 店长助手（自然语言改菜单/传图自动按比例裁剪）**、**CLI 命令行工具**，以及 **Windows / macOS 原生双窗口桌面壳**。

## 核心特性

- **27 寸纯展示菜单大屏（`display/`）**
  - 零滚动、零点击、SSE 秒级热更新 + 前端版本号自动热重载；
  - 顶部 **3 栏并排自动轮播**（`left` / `center` / `right` / `any`，图文独立管理）；
  - 下方 **4 列按权重平衡卡片排版**，支持分类后缀 Emoji、单线 SVG 线条画水印、每个分类自定义 0~6 个静态 **主打大格**；
  - 支持同品不同价子规格、套餐子类（同价自动共用价格+缩进多行展示）；
  - 品牌艺术字徽标（Cinzel + 马善政毛笔行楷 + 朱红小印）+ 站酷小薇体分类标题 + MiSans 菜品字体；
  - 售罄状态灰显且支持每日定时自动恢复，停售项自动隐藏；
  - Wi-Fi / 密码展示在页眉右侧，并支持 `localStorage` 离线缓存与 Screen Wake Lock 防熄屏。
- **后台管理 SPA（`admin/`）**
  - 固定左侧导航栏 + 独立滚动右侧工作区 + 左侧常驻 **16:9 实时大屏小窗预览**（支持点击弹出大图预览）；
  - **✨ AI 店长助手（DeepSeek）**：内置业务操作说明书与 22 项安全工具（仅限人类管理员业务操作，绝不触碰底层系统），支持对话里直接上传/粘贴照片并按槽位固定比例（`16:10` / `3:2` / `1:1`）从原图无损自动裁剪，实时同步大屏并记录审计日志；
  - 菜品与套餐 CRUD、多规格子分类、分类主打大格可视化配置、顶部三滚屏图文分离编辑、照片媒体库（自动生成 WebP 与缩略图）、屏幕与 Wi-Fi 设置、API Key 与审计日志。
- **双域名 / 权限隔离（`backend/` + `nginx/`）**
  - `MENU_HOST` 仅允许公开展示与 SSE，严格 `403` 拦截后台、文档、AI 接口与写接口；
  - 预留 Phase 2/3 扩展表（点单、加料组、会员），外键完整。
- **跨平台轻量桌面壳（`desktop-win-go/` & `desktop-macos/`）**
  - 单程序同时拉起「菜单大屏（无边框全屏 + 系统级防熄屏）」和「后台管理」双窗口；
  - 默认连接本地 `http://127.0.0.1:8000`，通过外置 `config.json` 随时切换服务器地址。

## 本地快速启动

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env

# 启动后端（默认 http://127.0.0.1:8000）
.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

启动后访问：
- 菜单大屏：http://127.0.0.1:8000/display/
- 管理后台：http://127.0.0.1:8000/admin/ （默认密码见 `.env.example`，建议上线前修改）
- Swagger API 文档：http://127.0.0.1:8000/docs

## Docker Compose 部署

```bash
cp .env.example .env
# 编辑 .env 设置 ADMIN_PASSWORD、HOMY_API_KEY、SESSION_SECRET（及可选 DEEPSEEK_API_KEY）
docker compose up -d --build
```

## 运行自动化测试

```bash
.venv/bin/pytest -v
```

## CLI 命令行工具

```bash
export HOMY_API_URL="http://127.0.0.1:8000"
export HOMY_API_KEY="homy-dev-key-change-me"

./bin/homy --json status
./bin/homy wifi set --ssid "Homy" --password "your-wifi-pass"
./bin/homy product status 3 sold_out
./bin/homy slide set-texts 1 --title "周末限定特调"
```
