from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Query

from .. import config
from ..auth import AuthContext
from ..db import db_session
from ..scheduler import local_now, run_daily_reset
from ..schemas import ok_response

router = APIRouter(prefix="/api/v1", tags=["系统、审计与 AI 工具"])


@router.get("/system/status")
def system_status(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        counts = {
            "categories": conn.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"],
            "products": conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"],
            "products_sold_out": conn.execute("SELECT COUNT(*) AS c FROM products WHERE status='sold_out'").fetchone()["c"],
            "products_discontinued": conn.execute("SELECT COUNT(*) AS c FROM products WHERE status='discontinued'").fetchone()["c"],
            "variants": conn.execute("SELECT COUNT(*) AS c FROM product_variants").fetchone()["c"],
            "slides": conn.execute("SELECT COUNT(*) AS c FROM slides").fetchone()["c"],
            "media_assets": conn.execute("SELECT COUNT(*) AS c FROM media_assets").fetchone()["c"],
        }
        screen = conn.execute(
            "SELECT code, wifi_ssid, daily_reset_time, last_daily_reset_date FROM screens WHERE code = ?",
            (config.DEFAULT_SCREEN_CODE,),
        ).fetchone()
    return ok_response(
        {
            "server_time": local_now().isoformat(),
            "timezone": config.APP_TIMEZONE,
            "db_path": str(config.DB_PATH),
            "counts": counts,
            "screen": dict(screen) if screen else None,
        }
    )


@router.post("/system/daily-reset")
def trigger_daily_reset(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    result = run_daily_reset(actor=auth["actor"], force=True)
    return ok_response(result)


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    items = []
    for r in rows:
        try:
            detail = json.loads(r["detail_json"] or "{}")
        except Exception:
            detail = {}
        items.append(
            {
                "id": r["id"],
                "actor": r["actor"],
                "action": r["action"],
                "resource_type": r["resource_type"],
                "resource_id": r["resource_id"],
                "detail": detail,
                "created_at": r["created_at"],
            }
        )
    return ok_response(items)


@router.get("/ai/tools")
def get_ai_tool_definitions() -> dict[str, Any]:
    """OpenAI / Gemini function-calling compatible tool definitions for AI automation."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "list_products",
                "description": "查询 Homy 咖啡店菜单中的所有菜品与套餐（含子规格与状态）",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "q": {"type": "string", "description": "按菜品名称搜索"},
                        "category_id": {"type": "integer", "description": "分类 ID"},
                        "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                    },
                },
            },
            "http": {"method": "GET", "path": "/api/v1/products"},
        },
        {
            "type": "function",
            "function": {
                "name": "create_product",
                "description": "新增菜品或套餐，可同时附带同品不同价子分类（如小杯/大杯或套餐选项）",
                "parameters": {
                    "type": "object",
                    "required": ["category_id", "name"],
                    "properties": {
                        "category_id": {"type": "integer"},
                        "name": {"type": "string"},
                        "item_type": {"type": "string", "enum": ["single", "combo"]},
                        "price": {"type": "number", "description": "价格（元）"},
                        "badge": {"type": "string"},
                        "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                        "variants": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["name", "price"],
                                "properties": {"name": {"type": "string"}, "price": {"type": "number"}},
                            },
                        },
                    },
                },
            },
            "http": {"method": "POST", "path": "/api/v1/products"},
        },
        {
            "type": "function",
            "function": {
                "name": "set_product_status",
                "description": "修改菜品/套餐状态：available(在售) / sold_out(售罄，大屏仍显示，每日自动刷新恢复) / discontinued(停售，大屏隐藏)",
                "parameters": {
                    "type": "object",
                    "required": ["product_id", "status"],
                    "properties": {
                        "product_id": {"type": "integer"},
                        "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                    },
                },
            },
            "http": {"method": "PATCH", "path": "/api/v1/products/{product_id}/status"},
        },
        {
            "type": "function",
            "function": {
                "name": "set_slide_texts",
                "description": "独立修改顶部滚动页的三种文字（角标 tag_text / 主标题 title_text / 副标题 subtitle_text），不影响照片",
                "parameters": {
                    "type": "object",
                    "required": ["slide_id"],
                    "properties": {
                        "slide_id": {"type": "integer"},
                        "tag_text": {"type": "string"},
                        "title_text": {"type": "string"},
                        "subtitle_text": {"type": "string"},
                    },
                },
            },
            "http": {"method": "PATCH", "path": "/api/v1/slides/{slide_id}/texts"},
        },
        {
            "type": "function",
            "function": {
                "name": "set_slide_media",
                "description": "独立修改顶部滚动页绑定的照片 media_id，不影响文字",
                "parameters": {
                    "type": "object",
                    "required": ["slide_id", "media_id"],
                    "properties": {
                        "slide_id": {"type": "integer"},
                        "media_id": {"type": ["integer", "null"]},
                    },
                },
            },
            "http": {"method": "PUT", "path": "/api/v1/slides/{slide_id}/media"},
        },
        {
            "type": "function",
            "function": {
                "name": "update_wifi",
                "description": "修改大屏底部展示的门店 Wi-Fi 名称与密码",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "wifi_ssid": {"type": "string"},
                        "wifi_password": {"type": "string"},
                    },
                },
            },
            "http": {"method": "PATCH", "path": "/api/v1/screens/homy-main-24"},
        },
        {
            "type": "function",
            "function": {
                "name": "trigger_daily_reset",
                "description": "手动执行每日状态刷新：将所有自动刷新项的 sold_out 恢复为 available，保留 discontinued 不变",
                "parameters": {"type": "object", "properties": {}},
            },
            "http": {"method": "POST", "path": "/api/v1/system/daily-reset"},
        },
    ]
    return ok_response({"tools": tools, "openapi_url": "/openapi.json"})
