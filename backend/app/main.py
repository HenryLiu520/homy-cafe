from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .db import init_db
from .routers import ai_assistant, auth, categories, media, products, public, screens, slides, system
from .scheduler import daily_reset_loop
from .seed import seed_db


class HostRoutingMiddleware:
    """Pure ASGI middleware (safe for SSE streaming without buffering).

    - Host == MENU_HOST (e.g. menu.local / menu.example.com):
      Allows ONLY public display, static assets, uploads, health & SSE.
      Blocks /admin, /docs, /openapi.json, and non-public /api/v1/* with 403.
    - Host == MANAGE_HOST (e.g. manage.local / manage.example.com):
      Rewrites root SPA requests (/, /index.html, /styles.css, /api.js, /app.js) to /admin/...
    - Any other host (127.0.0.1, localhost, LAN IP, Tailscale IP):
      Standard path routing (/display/ and /admin/).
    """

    MENU_ROOT_ASSETS = {"/", "/index.html", "/styles.css", "/app.js", "/favicon.ico"}
    MANAGE_ROOT_ASSETS = {"/", "/index.html", "/styles.css", "/api.js", "/app.js", "/favicon.ico"}

    def __init__(self, app):
        self.app = app

    @staticmethod
    def _extract_host(scope) -> str:
        for k, v in scope.get("headers") or ():
            if k.lower() == b"host":
                return v.decode("latin-1").split(":", 1)[0].strip().lower()
        return ""

    @staticmethod
    async def _send_forbidden(send, message: str):
        body = json.dumps(
            {"ok": False, "error": {"code": "FORBIDDEN_HOST", "message": message}},
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        host = self._extract_host(scope)
        path = scope.get("path", "/")

        if host in config.MENU_HOSTS:
            allowed = (
                path == "/health"
                or path == "/api/v1/events"
                or path.startswith("/api/v1/public/")
                or path.startswith("/uploads/")
                or path.startswith("/display/")
                or path == "/display"
                or path in self.MENU_ROOT_ASSETS
            )
            if not allowed:
                await self._send_forbidden(send, "菜单展示域名禁止访问后台管理接口")
                return
            if path in self.MENU_ROOT_ASSETS:
                new_path = "/display/index.html" if path == "/" else f"/display{path}"
                scope = dict(scope, path=new_path, raw_path=new_path.encode("utf-8"))

        elif host in config.MANAGE_HOSTS:
            if path in self.MANAGE_ROOT_ASSETS:
                new_path = "/admin/index.html" if path == "/" else f"/admin{path}"
                scope = dict(scope, path=new_path, raw_path=new_path.encode("utf-8"))

        final_path = scope.get("path", "/")
        no_cache = (
            final_path.startswith("/display/")
            or final_path.startswith("/admin/")
            or final_path in self.MENU_ROOT_ASSETS
            or final_path in self.MANAGE_ROOT_ASSETS
        )
        if not no_cache:
            await self.app(scope, receive, send)
            return

        async def send_with_no_cache(message):
            if message["type"] == "http.response.start":
                headers = [
                    (k, v)
                    for (k, v) in (message.get("headers") or [])
                    if k.lower() not in (b"cache-control", b"pragma", b"expires")
                ]
                headers.append((b"cache-control", b"no-store, no-cache, must-revalidate, max-age=0"))
                headers.append((b"pragma", b"no-cache"))
                message = dict(message, headers=headers)
            await send(message)

        await self.app(scope, receive, send_with_no_cache)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_directories()
    init_db()
    seed_db()
    stop_event = asyncio.Event()
    task = asyncio.create_task(daily_reset_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Homy Cafe Backend API",
    version="1.1.0",
    description="Homy 咖啡店模块化系统后端（前后端分离）：支持双域名隔离（menu.local / manage.local）、分类、菜品、多规格子分类、套餐、状态与每日自动刷新、照片库、滚动页图文分离管理、Wi-Fi 设置、CLI 与 DeepSeek AI 店长助手。",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(HostRoutingMiddleware)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": {"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"ok": False, "error": {"code": "VALIDATION_ERROR", "message": "请求参数校验失败", "details": exc.errors()}},
    )


@app.get("/health", tags=["健康检查"])
def health():
    return {"ok": True, "service": "homy-cafe-backend"}


@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/admin/")


# Register API routers
app.include_router(auth.router)
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(media.router)
app.include_router(slides.router)
app.include_router(screens.router)
app.include_router(public.router)
app.include_router(system.router)
app.include_router(ai_assistant.router)

# Static mounts (uploads, 27" menu display, and decoupled admin web UI)
config.ensure_directories()
app.mount("/uploads", StaticFiles(directory=str(config.UPLOAD_DIR)), name="uploads")
if config.DISPLAY_DIR.exists():
    app.mount("/display", StaticFiles(directory=str(config.DISPLAY_DIR), html=True), name="display")
if config.ADMIN_DIR.exists():
    app.mount("/admin", StaticFiles(directory=str(config.ADMIN_DIR), html=True), name="admin")
