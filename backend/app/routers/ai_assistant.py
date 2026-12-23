from __future__ import annotations

import json
import sqlite3
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import config
from ..ai_manual import AI_OPERATOR_MANUAL
from ..auth import AuthContext
from ..db import cents_to_yuan, db_session, resolve_price_cents, utc_now_iso, write_audit_log
from ..events import event_bus
from ..media_service import crop_media_to_preset, delete_media_files, describe_aspect, serialize_media_row
from ..scheduler import run_daily_reset
from ..schemas import ok_response
from .products import hydrate_products
from .screens import serialize_screen
from .slides import hydrate_slides

router = APIRouter(prefix="/api/v1/ai", tags=["AI 店长助手 (DeepSeek)"])

ACTOR = "ai:deepseek"


class ChatMessage(BaseModel):
    role: str = Field(pattern=r"^(user|assistant)$")
    content: str


class AttachedMedia(BaseModel):
    id: int
    title: str = ""
    thumb_url: str = ""
    width: int = 0
    height: int = 0


class AiChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    attached_media: list[AttachedMedia] = Field(default_factory=list)


# ============================================================
# OpenAI / DeepSeek Tool Definitions (Strictly Admin-Level)
# ============================================================
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_menu_overview",
            "description": "获取门店当前完整状态概览：屏幕与Wi-Fi设置、所有分类（含Emoji与主打大格配置）、所有菜品与套餐（含ID/价格/状态/子规格）、顶部滚屏列表。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_media",
            "description": "查看照片媒体库中已上传的所有照片（ID、标题、用途、缩略图地址）。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_category",
            "description": "新增一个菜单分类。",
            "parameters": {
                "type": "object",
                "required": ["name"],
                "properties": {
                    "name": {"type": "string", "description": "分类名称"},
                    "emoji": {"type": "string", "description": "显示在分类名称后的 Emoji，如 ☕"},
                    "category_type": {"type": "string", "enum": ["normal", "combo"]},
                    "sort_order": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_category",
            "description": "修改分类名称、Emoji、排序、启用状态，或设置该分类的主打大格数量(featured_count)与指定菜品(featured_product_ids)。",
            "parameters": {
                "type": "object",
                "required": ["category_id"],
                "properties": {
                    "category_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "emoji": {"type": "string"},
                    "category_type": {"type": "string", "enum": ["normal", "combo"]},
                    "featured_count": {"type": "integer", "minimum": 0, "maximum": 6},
                    "featured_product_ids": {"type": "array", "items": {"type": "integer"}},
                    "sort_order": {"type": "integer"},
                    "is_active": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_category",
            "description": "删除一个空分类（若分类下还有菜品会拒绝删除）。",
            "parameters": {
                "type": "object",
                "required": ["category_id"],
                "properties": {"category_id": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_product",
            "description": "新增菜品或套餐，可选绑定照片 media_id、角标、备注以及子规格 variants。",
            "parameters": {
                "type": "object",
                "required": ["category_id", "name", "price"],
                "properties": {
                    "category_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "price": {"type": "number", "description": "价格（元）"},
                    "item_type": {"type": "string", "enum": ["single", "combo"]},
                    "badge": {"type": "string"},
                    "description": {"type": "string"},
                    "media_id": {"type": ["integer", "null"]},
                    "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                    "sort_order": {"type": "integer"},
                    "variants": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["name", "price"],
                            "properties": {
                                "name": {"type": "string"},
                                "price": {"type": "number"},
                            },
                        },
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_product",
            "description": "修改菜品/套餐的名称、价格、所属分类、角标、备注、照片 media_id、状态或排序号。",
            "parameters": {
                "type": "object",
                "required": ["product_id"],
                "properties": {
                    "product_id": {"type": "integer"},
                    "category_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "price": {"type": "number"},
                    "item_type": {"type": "string", "enum": ["single", "combo"]},
                    "badge": {"type": "string"},
                    "description": {"type": "string"},
                    "media_id": {"type": ["integer", "null"]},
                    "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                    "sort_order": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_product_status",
            "description": "快速切换菜品/套餐状态：available(在售) / sold_out(售罄，显示但灰掉，每日自动恢复) / discontinued(停售，大屏隐藏)。",
            "parameters": {
                "type": "object",
                "required": ["product_id", "status"],
                "properties": {
                    "product_id": {"type": "integer"},
                    "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_product",
            "description": "删除一个菜品或套餐。",
            "parameters": {
                "type": "object",
                "required": ["product_id"],
                "properties": {"product_id": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_variant",
            "description": "给指定菜品或套餐新增一个子规格/子类（如 大杯、拿铁+可颂）。",
            "parameters": {
                "type": "object",
                "required": ["product_id", "name", "price"],
                "properties": {
                    "product_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "price": {"type": "number"},
                    "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_variant",
            "description": "修改子规格的名称、价格或状态。",
            "parameters": {
                "type": "object",
                "required": ["variant_id"],
                "properties": {
                    "variant_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "price": {"type": "number"},
                    "status": {"type": "string", "enum": ["available", "sold_out", "discontinued"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_variant",
            "description": "删除一个子规格。",
            "parameters": {
                "type": "object",
                "required": ["variant_id"],
                "properties": {"variant_id": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_slide",
            "description": "新增一条顶部滚屏（支持 left 左侧第1屏 / center 中间第2屏 / right 右侧第3屏 / any 混播）。",
            "parameters": {
                "type": "object",
                "required": ["slot", "title_text"],
                "properties": {
                    "slot": {"type": "string", "enum": ["left", "center", "right", "any"]},
                    "tag_text": {"type": "string"},
                    "title_text": {"type": "string"},
                    "subtitle_text": {"type": "string"},
                    "media_id": {"type": ["integer", "null"]},
                    "is_active": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_slide_texts",
            "description": "独立修改顶部滚屏的三种文字（tag_text 角标 / title_text 主标题 / subtitle_text 副标题），不影响照片。",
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
    },
    {
        "type": "function",
        "function": {
            "name": "set_slide_media",
            "description": "独立修改顶部滚屏绑定的照片 media_id，不影响文字。",
            "parameters": {
                "type": "object",
                "required": ["slide_id", "media_id"],
                "properties": {
                    "slide_id": {"type": "integer"},
                    "media_id": {"type": ["integer", "null"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_slide",
            "description": "修改顶部滚屏的槽位(slot: left/center/right/any)、排序或启用状态。",
            "parameters": {
                "type": "object",
                "required": ["slide_id"],
                "properties": {
                    "slide_id": {"type": "integer"},
                    "slot": {"type": "string", "enum": ["left", "center", "right", "any"]},
                    "sort_order": {"type": "integer"},
                    "is_active": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_slide",
            "description": "删除一条顶部滚屏。",
            "parameters": {
                "type": "object",
                "required": ["slide_id"],
                "properties": {"slide_id": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crop_media_for_slot",
            "description": "按大屏固定比例从原图重新居中/靠上/靠下裁剪照片（slide=16:10 1200x750 顶部滚屏；featured=3:2 960x640 主打大格；item=1:1 600x600 小菜品图），不损原图、实时刷新大屏。",
            "parameters": {
                "type": "object",
                "required": ["media_id", "preset"],
                "properties": {
                    "media_id": {"type": "integer"},
                    "preset": {"type": "string", "enum": ["slide", "featured", "item"]},
                    "focus_y": {"type": "string", "enum": ["top", "center", "bottom"], "description": "取景焦点：top 偏上 / center 居中(默认) / bottom 偏下"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_media",
            "description": "修改媒体库中某张照片的标题或用途(item/slide/general)。",
            "parameters": {
                "type": "object",
                "required": ["media_id"],
                "properties": {
                    "media_id": {"type": "integer"},
                    "title": {"type": "string"},
                    "usage_type": {"type": "string", "enum": ["item", "slide", "general"]},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_media",
            "description": "从媒体库删除一张照片（会自动清空关联引用）。",
            "parameters": {
                "type": "object",
                "required": ["media_id"],
                "properties": {"media_id": {"type": "integer"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_screen_settings",
            "description": "修改屏幕与门店 Wi-Fi 设置：brand_title、wifi_ssid、wifi_password、theme(oat-light/espresso-dark)、menu_columns、show_item_photos、carousel_interval_sec、daily_reset_time。",
            "parameters": {
                "type": "object",
                "properties": {
                    "brand_title": {"type": "string"},
                    "wifi_ssid": {"type": "string"},
                    "wifi_password": {"type": "string"},
                    "theme": {"type": "string", "enum": ["oat-light", "espresso-dark"]},
                    "menu_columns": {"type": "integer", "minimum": 1, "maximum": 8},
                    "show_item_photos": {"type": "boolean"},
                    "carousel_interval_sec": {"type": "integer", "minimum": 2, "maximum": 120},
                    "daily_reset_time": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trigger_daily_reset",
            "description": "立即执行每日状态刷新：将所有自动刷新项的 sold_out 恢复为 available，保留 discontinued 不变。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# ============================================================
# Tool Executor (Direct DB + Audit Log + Real-time SSE Push)
# ============================================================
def _get_overview_data() -> dict[str, Any]:
    with db_session() as conn:
        screen = conn.execute("SELECT * FROM screens WHERE code = ?", (config.DEFAULT_SCREEN_CODE,)).fetchone()
        cats = conn.execute("SELECT * FROM categories ORDER BY sort_order ASC, id ASC").fetchall()
        prods = conn.execute("SELECT * FROM products ORDER BY category_id ASC, sort_order ASC, id ASC").fetchall()
        hydrated_prods = hydrate_products(conn, prods)
        slides = hydrate_slides(conn, conn.execute("SELECT * FROM slides ORDER BY slot ASC, sort_order ASC, id ASC").fetchall())

    prods_by_cat: dict[int, list[dict[str, Any]]] = {}
    for p in hydrated_prods:
        prods_by_cat.setdefault(p["category_id"], []).append({
            "id": p["id"],
            "name": p["name"],
            "price": p["price"],
            "item_type": p["item_type"],
            "badge": p["badge"],
            "description": p["description"],
            "status": p["status"],
            "media_id": p["media_id"],
            "sort_order": p["sort_order"],
            "variants": [{"id": v["id"], "name": v["name"], "price": v["price"], "status": v["status"]} for v in p["variants"]],
        })

    cats_out = []
    for c in cats:
        try:
            fids = json.loads(c["featured_product_ids"] or "[]")
        except Exception:
            fids = []
        cats_out.append({
            "id": c["id"],
            "name": c["name"],
            "emoji": c["emoji"],
            "category_type": c["category_type"],
            "featured_count": c["featured_count"],
            "featured_product_ids": fids,
            "sort_order": c["sort_order"],
            "is_active": bool(c["is_active"]),
            "products": prods_by_cat.get(c["id"], []),
        })

    slides_out = [
        {
            "id": s["id"],
            "slot": s["slot"],
            "tag_text": s["tag_text"],
            "title_text": s["title_text"],
            "subtitle_text": s["subtitle_text"],
            "media_id": s["media_id"],
            "is_active": s["is_active"],
            "sort_order": s["sort_order"],
        }
        for s in slides
    ]

    return {
        "screen": serialize_screen(screen) if screen else None,
        "categories": cats_out,
        "slides": slides_out,
    }


def _auto_fit_media(conn: sqlite3.Connection, media_id: int | None, preset: str, now: str) -> dict[str, Any] | None:
    """Automatically crop media from untouched raw original to target slot aspect ratio."""
    if media_id is None:
        return None
    row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
    if not row:
        return None
    try:
        info = crop_media_to_preset(row["file_path"], row["webp_path"], row["thumb_path"], preset=preset, focus_y="center")
        usage = "slide" if preset == "slide" else "item"
        conn.execute(
            "UPDATE media_assets SET usage_type = ?, updated_at = ? WHERE id = ?",
            (usage, now, media_id),
        )
        return info
    except Exception:
        return None


def execute_tool(name: str, args: dict[str, Any]) -> tuple[bool, Any, str]:
    now = utc_now_iso()
    try:
        if name == "get_menu_overview":
            data = _get_overview_data()
            return True, data, f"已查询门店状态（{len(data['categories'])} 个分类，{len(data['slides'])} 条滚屏）"

        if name == "list_media":
            with db_session() as conn:
                rows = conn.execute("SELECT * FROM media_assets ORDER BY id DESC").fetchall()
                items = [
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "usage_type": r["usage_type"],
                        "width": r["width"],
                        "height": r["height"],
                        "aspect": describe_aspect(r["width"], r["height"]),
                    }
                    for r in rows
                ]
            return True, items, f"媒体库共有 {len(items)} 张照片"

        if name == "create_category":
            cname = str(args["name"]).strip()
            emoji = str(args.get("emoji") or "").strip()
            ctype = args.get("category_type") or "normal"
            sort_order = int(args.get("sort_order") or 0)
            with db_session() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO categories (name, emoji, category_type, featured_count, featured_product_ids, sort_order, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, 0, '[]', ?, 1, ?, ?)
                    """,
                    (cname, emoji, ctype, sort_order, now, now),
                )
                cid = cur.lastrowid
                write_audit_log(conn, ACTOR, "create", "category", cid, {"name": cname, "emoji": emoji})
            event_bus.publish("menu.updated", {"resource": "category", "action": "create", "id": cid})
            return True, {"id": cid, "name": cname, "emoji": emoji}, f"新增分类「{cname} {emoji}」(#{cid})"

        if name == "update_category":
            cid = int(args["category_id"])
            allowed = ("name", "emoji", "category_type", "featured_count", "featured_product_ids", "sort_order", "is_active")
            fields = {k: args[k] for k in allowed if k in args and args[k] is not None}
            if not fields:
                return False, {"error": "未提供要修改的字段"}, "未提供修改字段"
            if "name" in fields:
                fields["name"] = str(fields["name"]).strip()
            if "emoji" in fields:
                fields["emoji"] = str(fields["emoji"]).strip()
            if "featured_product_ids" in fields:
                fields["featured_product_ids"] = json.dumps([int(x) for x in fields["featured_product_ids"]])
            if "is_active" in fields:
                fields["is_active"] = 1 if fields["is_active"] else 0
            fields["updated_at"] = now
            with db_session() as conn:
                row = conn.execute("SELECT name FROM categories WHERE id = ?", (cid,)).fetchone()
                if not row:
                    return False, {"error": f"分类 #{cid} 不存在"}, f"分类 #{cid} 不存在"
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE categories SET {set_sql} WHERE id = ?", [*fields.values(), cid])
                write_audit_log(conn, ACTOR, "update", "category", cid, fields)
                cat_name = fields.get("name", row["name"])
            event_bus.publish("menu.updated", {"resource": "category", "action": "update", "id": cid})
            return True, {"id": cid, "updated": list(fields.keys())}, f"更新分类「{cat_name}」"

        if name == "delete_category":
            cid = int(args["category_id"])
            with db_session() as conn:
                row = conn.execute("SELECT name FROM categories WHERE id = ?", (cid,)).fetchone()
                if not row:
                    return False, {"error": f"分类 #{cid} 不存在"}, f"分类 #{cid} 不存在"
                cnt = conn.execute("SELECT COUNT(*) AS c FROM products WHERE category_id = ?", (cid,)).fetchone()["c"]
                if cnt > 0:
                    return False, {"error": f"该分类下仍有 {cnt} 个菜品，请先移动或删除"}, f"分类「{row['name']}」非空"
                conn.execute("DELETE FROM categories WHERE id = ?", (cid,))
                write_audit_log(conn, ACTOR, "delete", "category", cid, {"name": row["name"]})
            event_bus.publish("menu.updated", {"resource": "category", "action": "delete", "id": cid})
            return True, {"id": cid, "deleted": True}, f"删除分类「{row['name']}」"

        if name == "create_product":
            cid = int(args["category_id"])
            pname = str(args["name"]).strip()
            price_cents = resolve_price_cents(args.get("price"), None, default=0)
            item_type = args.get("item_type") or "single"
            badge = str(args.get("badge") or "").strip()
            desc = str(args.get("description") or "").strip()
            media_id = args.get("media_id")
            status = args.get("status") or "available"
            sort_order = int(args.get("sort_order") or 0)
            variants = args.get("variants") or []
            with db_session() as conn:
                if not conn.execute("SELECT id FROM categories WHERE id = ?", (cid,)).fetchone():
                    return False, {"error": f"分类 #{cid} 不存在"}, f"分类 #{cid} 不存在"
                if media_id is not None:
                    _auto_fit_media(conn, int(media_id), "featured", now)
                cur = conn.execute(
                    """
                    INSERT INTO products
                      (category_id, media_id, name, item_type, price_cents, badge, description, status, auto_reset_daily, sort_order, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (cid, media_id, pname, item_type, price_cents, badge, desc, status, sort_order, now, now),
                )
                pid = cur.lastrowid
                for idx, v in enumerate(variants):
                    v_cents = resolve_price_cents(v.get("price"), None, default=price_cents)
                    conn.execute(
                        """
                        INSERT INTO product_variants (product_id, name, price_cents, status, auto_reset_daily, sort_order, created_at, updated_at)
                        VALUES (?, ?, ?, 'available', 1, ?, ?, ?)
                        """,
                        (pid, str(v["name"]).strip(), v_cents, idx + 1, now, now),
                    )
                write_audit_log(conn, ACTOR, "create", "product", pid, {"name": pname, "price": cents_to_yuan(price_cents)})
            event_bus.publish("menu.updated", {"resource": "product", "action": "create", "id": pid})
            return True, {"id": pid, "name": pname, "price": cents_to_yuan(price_cents)}, f"新增「{pname}」¥{cents_to_yuan(price_cents)}"

        if name == "update_product":
            pid = int(args["product_id"])
            fields: dict[str, Any] = {}
            for k in ("category_id", "name", "item_type", "badge", "description", "status", "sort_order"):
                if k in args and args[k] is not None:
                    fields[k] = str(args[k]).strip() if isinstance(args[k], str) else args[k]
            if "media_id" in args:
                fields["media_id"] = int(args["media_id"]) if args["media_id"] is not None else None
            if "price" in args and args["price"] is not None:
                fields["price_cents"] = resolve_price_cents(args["price"], None)
            if not fields:
                return False, {"error": "未提供要修改的字段"}, "未提供修改字段"
            fields["updated_at"] = now
            with db_session() as conn:
                row = conn.execute("SELECT name FROM products WHERE id = ?", (pid,)).fetchone()
                if not row:
                    return False, {"error": f"菜品 #{pid} 不存在"}, f"菜品 #{pid} 不存在"
                if fields.get("media_id") is not None:
                    if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (fields["media_id"],)).fetchone():
                        return False, {"error": f"照片 #{fields['media_id']} 不存在"}, f"照片 #{fields['media_id']} 不存在"
                    _auto_fit_media(conn, fields["media_id"], "featured", now)
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE products SET {set_sql} WHERE id = ?", [*fields.values(), pid])
                write_audit_log(conn, ACTOR, "update", "product", pid, fields)
                pname = fields.get("name", row["name"])
            event_bus.publish("menu.updated", {"resource": "product", "action": "update", "id": pid})
            return True, {"id": pid, "name": pname, "updated": list(fields.keys())}, f"更新「{pname}」（图片已按 3:2 适配）" if fields.get("media_id") is not None else f"更新「{pname}」"

        if name == "set_product_status":
            pid = int(args["product_id"])
            st = str(args["status"])
            with db_session() as conn:
                row = conn.execute("SELECT name FROM products WHERE id = ?", (pid,)).fetchone()
                if not row:
                    return False, {"error": f"菜品 #{pid} 不存在"}, f"菜品 #{pid} 不存在"
                conn.execute("UPDATE products SET status = ?, updated_at = ? WHERE id = ?", (st, now, pid))
                write_audit_log(conn, ACTOR, "status", "product", pid, {"status": st})
            event_bus.publish("menu.updated", {"resource": "product", "action": "status", "id": pid, "status": st})
            st_cn = {"available": "在售", "sold_out": "售罄", "discontinued": "停售"}.get(st, st)
            return True, {"id": pid, "name": row["name"], "status": st}, f"「{row['name']}」设为{st_cn}"

        if name == "delete_product":
            pid = int(args["product_id"])
            with db_session() as conn:
                row = conn.execute("SELECT name FROM products WHERE id = ?", (pid,)).fetchone()
                if not row:
                    return False, {"error": f"菜品 #{pid} 不存在"}, f"菜品 #{pid} 不存在"
                try:
                    conn.execute("DELETE FROM products WHERE id = ?", (pid,))
                except sqlite3.IntegrityError:
                    return False, {"error": "该菜品被套餐引用，请先解除套餐关联"}, "无法删除（被套餐引用）"
                write_audit_log(conn, ACTOR, "delete", "product", pid, {"name": row["name"]})
            event_bus.publish("menu.updated", {"resource": "product", "action": "delete", "id": pid})
            return True, {"id": pid, "deleted": True}, f"删除「{row['name']}」"

        if name == "create_variant":
            pid = int(args["product_id"])
            vname = str(args["name"]).strip()
            vcents = resolve_price_cents(args.get("price"), None)
            st = args.get("status") or "available"
            with db_session() as conn:
                if not conn.execute("SELECT id FROM products WHERE id = ?", (pid,)).fetchone():
                    return False, {"error": f"菜品 #{pid} 不存在"}, f"菜品 #{pid} 不存在"
                cur = conn.execute(
                    """
                    INSERT INTO product_variants (product_id, name, price_cents, status, auto_reset_daily, sort_order, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 1, 0, ?, ?)
                    """,
                    (pid, vname, vcents, st, now, now),
                )
                vid = cur.lastrowid
                write_audit_log(conn, ACTOR, "create", "variant", vid, {"product_id": pid, "name": vname})
            event_bus.publish("menu.updated", {"resource": "variant", "action": "create", "id": vid})
            return True, {"id": vid, "name": vname, "price": cents_to_yuan(vcents)}, f"新增子规格「{vname}」¥{cents_to_yuan(vcents)}"

        if name == "update_variant":
            vid = int(args["variant_id"])
            fields = {}
            if "name" in args and args["name"] is not None:
                fields["name"] = str(args["name"]).strip()
            if "price" in args and args["price"] is not None:
                fields["price_cents"] = resolve_price_cents(args["price"], None)
            if "status" in args and args["status"] is not None:
                fields["status"] = str(args["status"])
            if not fields:
                return False, {"error": "未提供要修改的字段"}, "未提供修改字段"
            fields["updated_at"] = now
            with db_session() as conn:
                row = conn.execute("SELECT name FROM product_variants WHERE id = ?", (vid,)).fetchone()
                if not row:
                    return False, {"error": f"子规格 #{vid} 不存在"}, f"子规格 #{vid} 不存在"
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE product_variants SET {set_sql} WHERE id = ?", [*fields.values(), vid])
                write_audit_log(conn, ACTOR, "update", "variant", vid, fields)
            event_bus.publish("menu.updated", {"resource": "variant", "action": "update", "id": vid})
            return True, {"id": vid, "updated": list(fields.keys())}, f"更新子规格「{fields.get('name', row['name'])}」"

        if name == "delete_variant":
            vid = int(args["variant_id"])
            with db_session() as conn:
                row = conn.execute("SELECT name FROM product_variants WHERE id = ?", (vid,)).fetchone()
                if not row:
                    return False, {"error": f"子规格 #{vid} 不存在"}, f"子规格 #{vid} 不存在"
                conn.execute("DELETE FROM product_variants WHERE id = ?", (vid,))
                write_audit_log(conn, ACTOR, "delete", "variant", vid, {"name": row["name"]})
            event_bus.publish("menu.updated", {"resource": "variant", "action": "delete", "id": vid})
            return True, {"id": vid, "deleted": True}, f"删除子规格「{row['name']}」"

        if name == "create_slide":
            slot = args.get("slot") or "left"
            tag_text = str(args.get("tag_text") or "").strip()
            title_text = str(args.get("title_text") or "").strip()
            subtitle_text = str(args.get("subtitle_text") or "").strip()
            media_id = args.get("media_id")
            is_active = 1 if args.get("is_active", True) else 0
            with db_session() as conn:
                if media_id is not None:
                    _auto_fit_media(conn, int(media_id), "slide", now)
                cur = conn.execute(
                    """
                    INSERT INTO slides (slot, media_id, tag_text, title_text, subtitle_text, sort_order, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
                    """,
                    (slot, media_id, tag_text, title_text, subtitle_text, is_active, now, now),
                )
                sid = cur.lastrowid
                write_audit_log(conn, ACTOR, "create", "slide", sid, {"slot": slot, "title_text": title_text})
            event_bus.publish("slides.updated", {"action": "create", "id": sid})
            return True, {"id": sid, "slot": slot, "title_text": title_text}, f"新增滚屏「{title_text}」({slot})"

        if name == "set_slide_texts":
            sid = int(args["slide_id"])
            fields = {}
            for k in ("tag_text", "title_text", "subtitle_text"):
                if k in args and args[k] is not None:
                    fields[k] = str(args[k]).strip()
            if not fields:
                return False, {"error": "未提供文字字段"}, "未提供文字字段"
            fields["updated_at"] = now
            with db_session() as conn:
                if not conn.execute("SELECT id FROM slides WHERE id = ?", (sid,)).fetchone():
                    return False, {"error": f"滚屏 #{sid} 不存在"}, f"滚屏 #{sid} 不存在"
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE slides SET {set_sql} WHERE id = ?", [*fields.values(), sid])
                write_audit_log(conn, ACTOR, "set_texts", "slide", sid, fields)
            event_bus.publish("slides.updated", {"action": "texts", "id": sid})
            return True, {"id": sid, "updated": list(fields.keys())}, f"更新滚屏 #{sid} 文字"

        if name == "set_slide_media":
            sid = int(args["slide_id"])
            mid = int(args["media_id"]) if args.get("media_id") is not None else None
            with db_session() as conn:
                if not conn.execute("SELECT id FROM slides WHERE id = ?", (sid,)).fetchone():
                    return False, {"error": f"滚屏 #{sid} 不存在"}, f"滚屏 #{sid} 不存在"
                if mid is not None and not conn.execute("SELECT id FROM media_assets WHERE id = ?", (mid,)).fetchone():
                    return False, {"error": f"照片 #{mid} 不存在"}, f"照片 #{mid} 不存在"
                fit_info = _auto_fit_media(conn, mid, "slide", now)
                conn.execute("UPDATE slides SET media_id = ?, updated_at = ? WHERE id = ?", (mid, now, sid))
                write_audit_log(conn, ACTOR, "set_media", "slide", sid, {"media_id": mid, "auto_crop": fit_info})
            event_bus.publish("slides.updated", {"action": "media", "id": sid})
            return True, {"id": sid, "media_id": mid, "crop": fit_info}, f"更新滚屏 #{sid} 照片 -> #{mid}（已按 16:10 适配）"

        if name == "update_slide":
            sid = int(args["slide_id"])
            fields = {}
            if "slot" in args and args["slot"] is not None:
                fields["slot"] = str(args["slot"])
            if "sort_order" in args and args["sort_order"] is not None:
                fields["sort_order"] = int(args["sort_order"])
            if "is_active" in args and args["is_active"] is not None:
                fields["is_active"] = 1 if args["is_active"] else 0
            if not fields:
                return False, {"error": "未提供修改字段"}, "未提供修改字段"
            fields["updated_at"] = now
            with db_session() as conn:
                if not conn.execute("SELECT id FROM slides WHERE id = ?", (sid,)).fetchone():
                    return False, {"error": f"滚屏 #{sid} 不存在"}, f"滚屏 #{sid} 不存在"
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE slides SET {set_sql} WHERE id = ?", [*fields.values(), sid])
                write_audit_log(conn, ACTOR, "update", "slide", sid, fields)
            event_bus.publish("slides.updated", {"action": "update", "id": sid})
            return True, {"id": sid, "updated": list(fields.keys())}, f"更新滚屏 #{sid} 配置"

        if name == "delete_slide":
            sid = int(args["slide_id"])
            with db_session() as conn:
                row = conn.execute("SELECT title_text FROM slides WHERE id = ?", (sid,)).fetchone()
                if not row:
                    return False, {"error": f"滚屏 #{sid} 不存在"}, f"滚屏 #{sid} 不存在"
                conn.execute("DELETE FROM slides WHERE id = ?", (sid,))
                write_audit_log(conn, ACTOR, "delete", "slide", sid, {"title_text": row["title_text"]})
            event_bus.publish("slides.updated", {"action": "delete", "id": sid})
            return True, {"id": sid, "deleted": True}, f"删除滚屏「{row['title_text']}」"

        if name == "crop_media_for_slot":
            mid = int(args["media_id"])
            preset = str(args["preset"])
            focus_y = str(args.get("focus_y") or "center")
            with db_session() as conn:
                row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (mid,)).fetchone()
                if not row:
                    return False, {"error": f"照片 #{mid} 不存在"}, f"照片 #{mid} 不存在"
                info = crop_media_to_preset(row["file_path"], row["webp_path"], row["thumb_path"], preset=preset, focus_y=focus_y)
                usage = "slide" if preset == "slide" else "item"
                conn.execute("UPDATE media_assets SET usage_type = ?, updated_at = ? WHERE id = ?", (usage, now, mid))
                write_audit_log(conn, ACTOR, "crop", "media", mid, info)
            event_bus.publish("media.updated", {"action": "crop", "id": mid})
            event_bus.publish("menu.updated", {"resource": "media", "action": "crop", "id": mid})
            event_bus.publish("slides.updated", {"action": "crop", "id": mid})
            return True, info, f"照片 #{mid} 已按 {preset}({info['width']}×{info['height']}, {focus_y}) 裁剪"

        if name == "update_media":
            mid = int(args["media_id"])
            fields = {}
            if "title" in args and args["title"] is not None:
                fields["title"] = str(args["title"]).strip()
            if "usage_type" in args and args["usage_type"] is not None:
                fields["usage_type"] = str(args["usage_type"])
            if not fields:
                return False, {"error": "未提供修改字段"}, "未提供修改字段"
            fields["updated_at"] = now
            with db_session() as conn:
                if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (mid,)).fetchone():
                    return False, {"error": f"照片 #{mid} 不存在"}, f"照片 #{mid} 不存在"
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE media_assets SET {set_sql} WHERE id = ?", [*fields.values(), mid])
                write_audit_log(conn, ACTOR, "update", "media", mid, fields)
            event_bus.publish("media.updated", {"action": "update", "id": mid})
            return True, {"id": mid, "updated": list(fields.keys())}, f"更新照片 #{mid} 信息"

        if name == "delete_media":
            mid = int(args["media_id"])
            with db_session() as conn:
                row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (mid,)).fetchone()
                if not row:
                    return False, {"error": f"照片 #{mid} 不存在"}, f"照片 #{mid} 不存在"
                conn.execute("DELETE FROM media_assets WHERE id = ?", (mid,))
                write_audit_log(conn, ACTOR, "delete", "media", mid, {"title": row["title"]})
            delete_media_files(row["file_path"], row["webp_path"], row["thumb_path"])
            event_bus.publish("media.updated", {"action": "delete", "id": mid})
            event_bus.publish("menu.updated", {"resource": "media", "action": "delete", "id": mid})
            return True, {"id": mid, "deleted": True}, f"删除照片 #{mid}（{row['title']}）"

        if name == "update_screen_settings":
            allowed = (
                "brand_title",
                "wifi_ssid",
                "wifi_password",
                "theme",
                "menu_columns",
                "show_item_photos",
                "carousel_interval_sec",
                "daily_reset_time",
            )
            fields = {k: args[k] for k in allowed if k in args and args[k] is not None}
            if not fields:
                return False, {"error": "未提供修改字段"}, "未提供修改字段"
            if "show_item_photos" in fields:
                fields["show_item_photos"] = 1 if fields["show_item_photos"] else 0
            fields["updated_at"] = now
            with db_session() as conn:
                set_sql = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(
                    f"UPDATE screens SET {set_sql} WHERE code = ?",
                    [*fields.values(), config.DEFAULT_SCREEN_CODE],
                )
                write_audit_log(conn, ACTOR, "update", "screen", config.DEFAULT_SCREEN_CODE, fields)
            event_bus.publish("screen.updated", {"code": config.DEFAULT_SCREEN_CODE})
            return True, {"updated": list(fields.keys())}, "更新屏幕与 Wi-Fi 设置"

        if name == "trigger_daily_reset":
            res = run_daily_reset(actor=ACTOR, force=True)
            return True, res, f"每日刷新完成（恢复 {res['reset_products']} 个菜品、{res['reset_variants']} 个子规格）"

        return False, {"error": f"未知工具: {name}"}, f"未知工具: {name}"
    except Exception as exc:
        return False, {"error": str(exc)}, f"执行失败: {exc}"


# ============================================================
# Endpoints
# ============================================================
@router.get("/status")
def ai_status(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    key = config.DEEPSEEK_API_KEY
    masked = f"{key[:6]}...{key[-4:]}" if len(key) >= 12 else ("已配置" if key else "")
    return ok_response(
        {
            "configured": bool(key),
            "provider": "DeepSeek",
            "model": config.DEEPSEEK_MODEL,
            "base_url": config.DEEPSEEK_BASE_URL,
            "api_key_masked": masked,
            "tool_count": len(TOOL_SCHEMAS),
        }
    )


@router.post("/chat")
async def ai_chat(payload: AiChatRequest, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    if not config.DEEPSEEK_API_KEY:
        raise HTTPException(status_code=503, detail="后端尚未配置 DEEPSEEK_API_KEY 环境变量")

    # Build conversation with operator manual + attached media hint on latest user message
    llm_messages: list[dict[str, Any]] = [
        {"role": "system", "content": AI_OPERATOR_MANUAL},
    ]
    for idx, m in enumerate(payload.messages):
        content = m.content
        if idx == len(payload.messages) - 1 and m.role == "user" and payload.attached_media:
            note_lines = []
            with db_session() as conn:
                for am in payload.attached_media:
                    w, h = am.width, am.height
                    if not (w and h):
                        mr = conn.execute("SELECT width, height FROM media_assets WHERE id = ?", (am.id,)).fetchone()
                        if mr:
                            w, h = mr["width"], mr["height"]
                    aspect_desc = describe_aspect(w, h)
                    note_lines.append(f"[用户刚上传了照片: media_id={am.id}, 标题={am.title or '未命名'}, 原图尺寸={aspect_desc}]")
            notes = "\n".join(note_lines)
            content = f"{notes}\n{content}"
        llm_messages.append({"role": m.role, "content": content})

    actions_log: list[dict[str, Any]] = []
    endpoint = f"{config.DEEPSEEK_BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        final_reply = ""
        for _step in range(8):
            body = {
                "model": config.DEEPSEEK_MODEL,
                "messages": llm_messages,
                "tools": TOOL_SCHEMAS,
                "tool_choice": "auto",
                "temperature": 0.2,
            }
            try:
                resp = await client.post(endpoint, headers=headers, json=body)
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail=f"连接 DeepSeek 接口失败: {exc}") from exc

            if resp.status_code >= 400:
                detail = resp.text[:300]
                raise HTTPException(status_code=502, detail=f"DeepSeek 返回错误 ({resp.status_code}): {detail}")

            data = resp.json()
            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            tool_calls = msg.get("tool_calls") or []

            if not tool_calls:
                final_reply = (msg.get("content") or "").strip() or "已完成操作。"
                break

            # Append assistant tool_calls turn
            llm_messages.append(
                {
                    "role": "assistant",
                    "content": msg.get("content") or "",
                    "tool_calls": tool_calls,
                }
            )

            # Execute each tool call safely in backend
            for tc in tool_calls:
                fn = tc.get("function") or {}
                fn_name = fn.get("name", "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except Exception:
                    parsed_args = {}

                ok, result, summary = execute_tool(fn_name, parsed_args)
                actions_log.append(
                    {
                        "tool": fn_name,
                        "args": parsed_args,
                        "ok": ok,
                        "summary": summary,
                    }
                )
                llm_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", ""),
                        "content": json.dumps({"ok": ok, "result": result}, ensure_ascii=False),
                    }
                )
        else:
            final_reply = "已执行多步操作，请查看上方操作记录确认结果。"

    return ok_response({"reply": final_reply, "actions": actions_log})
