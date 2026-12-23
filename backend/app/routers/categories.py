from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..auth import AuthContext
from ..db import db_session, utc_now_iso, write_audit_log
from ..events import event_bus
from ..schemas import CategoryCreate, CategoryUpdate, ok_response

router = APIRouter(prefix="/api/v1/categories", tags=["分类管理"])


def _parse_featured_ids(raw: Any) -> list[int]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [int(x) for x in raw if str(x).isdigit()]
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [int(x) for x in parsed if isinstance(x, int) or str(x).isdigit()]
    except Exception:
        pass
    return []


def _serialize_category(row: Any, product_count: int = 0) -> dict[str, Any]:
    return {
        "id": row["id"],
        "screen_id": row["screen_id"],
        "name": row["name"],
        "emoji": row["emoji"] if "emoji" in row.keys() else "",
        "category_type": row["category_type"],
        "featured_count": int(row["featured_count"]) if "featured_count" in row.keys() else 0,
        "featured_product_ids": _parse_featured_ids(row["featured_product_ids"]) if "featured_product_ids" in row.keys() else [],
        "sort_order": row["sort_order"],
        "is_active": bool(row["is_active"]),
        "product_count": product_count,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.get("")
def list_categories(
    category_type: str | None = Query(default=None),
    include_inactive: bool = Query(default=True),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if category_type:
        clauses.append("c.category_type = ?")
        params.append(category_type)
    if not include_inactive:
        clauses.append("c.is_active = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT c.*, COUNT(p.id) AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_id = c.id
            {where}
            GROUP BY c.id
            ORDER BY c.sort_order ASC, c.id ASC
            """,
            params,
        ).fetchall()
    return ok_response([_serialize_category(r, r["product_count"]) for r in rows])


@router.post("", status_code=201)
def create_category(payload: CategoryCreate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session() as conn:
        if payload.screen_id is not None:
            sc = conn.execute("SELECT id FROM screens WHERE id = ?", (payload.screen_id,)).fetchone()
            if not sc:
                raise HTTPException(status_code=404, detail="指定的屏幕不存在")
        cur = conn.execute(
            """
            INSERT INTO categories (screen_id, name, emoji, category_type, featured_count, featured_product_ids, sort_order, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.screen_id,
                payload.name.strip(),
                payload.emoji.strip(),
                payload.category_type,
                payload.featured_count,
                json.dumps([int(x) for x in payload.featured_product_ids]),
                payload.sort_order,
                1 if payload.is_active else 0,
                now,
                now,
            ),
        )
        cat_id = cur.lastrowid
        write_audit_log(conn, auth["actor"], "create", "category", cat_id, payload.model_dump())
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
    event_bus.publish("menu.updated", {"resource": "category", "action": "create", "id": cat_id})
    return ok_response(_serialize_category(row, 0))


@router.get("/{category_id}")
def get_category(category_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT c.*, COUNT(p.id) AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_id = c.id
            WHERE c.id = ?
            GROUP BY c.id
            """,
            (category_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="分类不存在")
    return ok_response(_serialize_category(row, row["product_count"]))


@router.patch("/{category_id}")
def update_category(category_id: int, payload: CategoryUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")
    with db_session() as conn:
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="分类不存在")
        if "name" in fields and fields["name"] is not None:
            fields["name"] = fields["name"].strip()
        if "emoji" in fields and fields["emoji"] is not None:
            fields["emoji"] = fields["emoji"].strip()
        if "featured_product_ids" in fields and fields["featured_product_ids"] is not None:
            fields["featured_product_ids"] = json.dumps([int(x) for x in fields["featured_product_ids"]])
        if "is_active" in fields and fields["is_active"] is not None:
            fields["is_active"] = 1 if fields["is_active"] else 0
        fields["updated_at"] = utc_now_iso()
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE categories SET {set_sql} WHERE id = ?", [*fields.values(), category_id])
        write_audit_log(conn, auth["actor"], "update", "category", category_id, fields)
        updated = conn.execute(
            """
            SELECT c.*, COUNT(p.id) AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_id = c.id
            WHERE c.id = ?
            GROUP BY c.id
            """,
            (category_id,),
        ).fetchone()
    event_bus.publish("menu.updated", {"resource": "category", "action": "update", "id": category_id})
    return ok_response(_serialize_category(updated, updated["product_count"]))


@router.delete("/{category_id}")
def delete_category(category_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, name FROM categories WHERE id = ?", (category_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="分类不存在")
        cnt = conn.execute("SELECT COUNT(*) AS c FROM products WHERE category_id = ?", (category_id,)).fetchone()["c"]
        if cnt > 0:
            raise HTTPException(status_code=409, detail=f"该分类下仍有 {cnt} 个菜品/套餐，请先移动或删除后再删分类")
        conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        write_audit_log(conn, auth["actor"], "delete", "category", category_id, {"name": row["name"]})
    event_bus.publish("menu.updated", {"resource": "category", "action": "delete", "id": category_id})
    return ok_response({"id": category_id, "deleted": True})
