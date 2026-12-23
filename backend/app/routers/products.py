from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..auth import AuthContext
from ..db import cents_to_yuan, db_session, resolve_price_cents, utc_now_iso, write_audit_log
from ..events import event_bus
from ..media_service import serialize_media_row
from ..schemas import (
    ComboItemsReplace,
    ProductCreate,
    ProductUpdate,
    StatusPatch,
    VariantCreate,
    VariantUpdate,
    ok_response,
)

router = APIRouter(prefix="/api/v1/products", tags=["菜品、规格与套餐"])


def _fetch_media_map(conn: sqlite3.Connection, media_ids: set[int]) -> dict[int, dict[str, Any]]:
    if not media_ids:
        return {}
    placeholders = ",".join("?" for _ in media_ids)
    rows = conn.execute(f"SELECT * FROM media_assets WHERE id IN ({placeholders})", list(media_ids)).fetchall()
    return {r["id"]: serialize_media_row(r) for r in rows}


def hydrate_products(conn: sqlite3.Connection, rows: list[sqlite3.Row], *, hide_discontinued_variants: bool = False) -> list[dict[str, Any]]:
    if not rows:
        return []
    product_ids = [r["id"] for r in rows]
    placeholders = ",".join("?" for _ in product_ids)

    v_sql = f"SELECT * FROM product_variants WHERE product_id IN ({placeholders})"
    if hide_discontinued_variants:
        v_sql += " AND status != 'discontinued'"
    v_sql += " ORDER BY sort_order ASC, id ASC"
    v_rows = conn.execute(v_sql, product_ids).fetchall()

    ci_rows = conn.execute(
        f"""
        SELECT ci.*, p.name AS component_name, pv.name AS component_variant_name
        FROM combo_items ci
        JOIN products p ON p.id = ci.component_product_id
        LEFT JOIN product_variants pv ON pv.id = ci.component_variant_id
        WHERE ci.combo_product_id IN ({placeholders})
        ORDER BY ci.id ASC
        """,
        product_ids,
    ).fetchall()

    cat_ids = {r["category_id"] for r in rows}
    cat_ph = ",".join("?" for _ in cat_ids)
    cat_rows = conn.execute(f"SELECT id, name, category_type FROM categories WHERE id IN ({cat_ph})", list(cat_ids)).fetchall()
    cat_map = {r["id"]: dict(r) for r in cat_rows}

    media_ids = {r["media_id"] for r in rows if r["media_id"] is not None} | {
        v["media_id"] for v in v_rows if v["media_id"] is not None
    }
    media_map = _fetch_media_map(conn, media_ids)

    variants_by_pid: dict[int, list[dict[str, Any]]] = {}
    for v in v_rows:
        variants_by_pid.setdefault(v["product_id"], []).append(
            {
                "id": v["id"],
                "product_id": v["product_id"],
                "name": v["name"],
                "media_id": v["media_id"],
                "media": media_map.get(v["media_id"]) if v["media_id"] else None,
                "price_cents": v["price_cents"],
                "price": cents_to_yuan(v["price_cents"]),
                "status": v["status"],
                "auto_reset_daily": bool(v["auto_reset_daily"]),
                "sort_order": v["sort_order"],
                "created_at": v["created_at"],
                "updated_at": v["updated_at"],
            }
        )

    combo_by_pid: dict[int, list[dict[str, Any]]] = {}
    for ci in ci_rows:
        combo_by_pid.setdefault(ci["combo_product_id"], []).append(
            {
                "id": ci["id"],
                "component_product_id": ci["component_product_id"],
                "component_name": ci["component_name"],
                "component_variant_id": ci["component_variant_id"],
                "component_variant_name": ci["component_variant_name"],
                "quantity": ci["quantity"],
            }
        )

    result: list[dict[str, Any]] = []
    for r in rows:
        cat = cat_map.get(r["category_id"], {"name": "", "category_type": "normal"})
        result.append(
            {
                "id": r["id"],
                "category_id": r["category_id"],
                "category_name": cat["name"],
                "category_type": cat["category_type"],
                "media_id": r["media_id"],
                "media": media_map.get(r["media_id"]) if r["media_id"] else None,
                "name": r["name"],
                "item_type": r["item_type"],
                "price_cents": r["price_cents"],
                "price": cents_to_yuan(r["price_cents"]),
                "badge": r["badge"],
                "description": r["description"],
                "status": r["status"],
                "auto_reset_daily": bool(r["auto_reset_daily"]),
                "sort_order": r["sort_order"],
                "variants": variants_by_pid.get(r["id"], []),
                "combo_items": combo_by_pid.get(r["id"], []),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return result


@router.get("")
def list_products(
    q: str | None = Query(default=None),
    category_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    item_type: str | None = Query(default=None),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if q:
        clauses.append("(name LIKE ? OR description LIKE ? OR badge LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like, like])
    if category_id is not None:
        clauses.append("category_id = ?")
        params.append(category_id)
    if status:
        clauses.append("status = ?")
        params.append(status)
    if item_type:
        clauses.append("item_type = ?")
        params.append(item_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(f"SELECT * FROM products {where} ORDER BY sort_order ASC, id ASC", params).fetchall()
        data = hydrate_products(conn, rows)
    return ok_response(data, meta={"total": len(data)})


@router.post("", status_code=201)
def create_product(payload: ProductCreate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    try:
        price_cents = resolve_price_cents(payload.price, payload.price_cents, default=0)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM categories WHERE id = ?", (payload.category_id,)).fetchone():
            raise HTTPException(status_code=404, detail="所属分类不存在")
        if payload.media_id is not None:
            if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (payload.media_id,)).fetchone():
                raise HTTPException(status_code=404, detail="指定的照片不存在")

        cur = conn.execute(
            """
            INSERT INTO products
              (category_id, media_id, name, item_type, price_cents, badge, description, status, auto_reset_daily, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.category_id,
                payload.media_id,
                payload.name.strip(),
                payload.item_type,
                price_cents,
                payload.badge.strip(),
                payload.description.strip(),
                payload.status,
                1 if payload.auto_reset_daily else 0,
                payload.sort_order,
                now,
                now,
            ),
        )
        product_id = cur.lastrowid

        for idx, v in enumerate(payload.variants):
            v_cents = resolve_price_cents(v.price, v.price_cents)
            conn.execute(
                """
                INSERT INTO product_variants
                  (product_id, name, media_id, price_cents, status, auto_reset_daily, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    product_id,
                    v.name.strip(),
                    v.media_id,
                    v_cents,
                    v.status,
                    1 if v.auto_reset_daily else 0,
                    v.sort_order if v.sort_order else idx + 1,
                    now,
                    now,
                ),
            )

        for ci in payload.combo_items:
            conn.execute(
                """
                INSERT INTO combo_items (combo_product_id, component_product_id, component_variant_id, quantity)
                VALUES (?, ?, ?, ?)
                """,
                (product_id, ci.component_product_id, ci.component_variant_id, ci.quantity),
            )

        write_audit_log(conn, auth["actor"], "create", "product", product_id, {"name": payload.name, "item_type": payload.item_type})
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        data = hydrate_products(conn, [row])[0]
    event_bus.publish("menu.updated", {"resource": "product", "action": "create", "id": product_id})
    return ok_response(data)


@router.get("/{product_id}")
def get_product(product_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        data = hydrate_products(conn, [row])[0]
    return ok_response(data)


@router.patch("/{product_id}")
def update_product(product_id: int, payload: ProductUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    raw = payload.model_dump(exclude_unset=True)
    if not raw:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")

    fields: dict[str, Any] = {}
    if "price" in raw or "price_cents" in raw:
        try:
            fields["price_cents"] = resolve_price_cents(raw.get("price"), raw.get("price_cents"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    for key in ("category_id", "media_id", "name", "item_type", "badge", "description", "status", "auto_reset_daily", "sort_order"):
        if key in raw:
            val = raw[key]
            if isinstance(val, str) and key in ("name", "badge", "description"):
                val = val.strip()
            if key == "auto_reset_daily":
                val = 1 if val else 0
            fields[key] = val

    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone():
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        if "category_id" in fields:
            if not conn.execute("SELECT id FROM categories WHERE id = ?", (fields["category_id"],)).fetchone():
                raise HTTPException(status_code=404, detail="所属分类不存在")
        if fields.get("media_id") is not None:
            if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (fields["media_id"],)).fetchone():
                raise HTTPException(status_code=404, detail="指定的照片不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE products SET {set_sql} WHERE id = ?", [*fields.values(), product_id])
        write_audit_log(conn, auth["actor"], "update", "product", product_id, fields)
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        data = hydrate_products(conn, [row])[0]
    event_bus.publish("menu.updated", {"resource": "product", "action": "update", "id": product_id})
    return ok_response(data)


@router.patch("/{product_id}/status")
def set_product_status(product_id: int, payload: StatusPatch, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, name FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        conn.execute(
            "UPDATE products SET status = ?, updated_at = ? WHERE id = ?",
            (payload.status, utc_now_iso(), product_id),
        )
        write_audit_log(conn, auth["actor"], "set_status", "product", product_id, {"name": row["name"], "status": payload.status})
        updated = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        data = hydrate_products(conn, [updated])[0]
    event_bus.publish("menu.updated", {"resource": "product", "action": "status", "id": product_id, "status": payload.status})
    return ok_response(data)


@router.delete("/{product_id}")
def delete_product(product_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, name FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        try:
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="该菜品正被某个套餐或历史订单引用，请先移出或改用「停售」状态") from exc
        write_audit_log(conn, auth["actor"], "delete", "product", product_id, {"name": row["name"]})
    event_bus.publish("menu.updated", {"resource": "product", "action": "delete", "id": product_id})
    return ok_response({"id": product_id, "deleted": True})


# ---------- Variants (同品不同价 / 套餐子类) ----------
@router.get("/{product_id}/variants")
def list_variants(product_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        data = hydrate_products(conn, [row])[0]["variants"]
    return ok_response(data)


@router.post("/{product_id}/variants", status_code=201)
def create_variant(product_id: int, payload: VariantCreate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    try:
        price_cents = resolve_price_cents(payload.price, payload.price_cents)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    now = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone():
            raise HTTPException(status_code=404, detail="菜品/套餐不存在")
        cur = conn.execute(
            """
            INSERT INTO product_variants
              (product_id, name, media_id, price_cents, status, auto_reset_daily, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product_id,
                payload.name.strip(),
                payload.media_id,
                price_cents,
                payload.status,
                1 if payload.auto_reset_daily else 0,
                payload.sort_order,
                now,
                now,
            ),
        )
        vid = cur.lastrowid
        write_audit_log(conn, auth["actor"], "create", "variant", vid, {"product_id": product_id, "name": payload.name, "price_cents": price_cents})
        v = conn.execute("SELECT * FROM product_variants WHERE id = ?", (vid,)).fetchone()
    event_bus.publish("menu.updated", {"resource": "variant", "action": "create", "product_id": product_id, "id": vid})
    return ok_response(
        {
            "id": v["id"],
            "product_id": v["product_id"],
            "name": v["name"],
            "media_id": v["media_id"],
            "price_cents": v["price_cents"],
            "price": cents_to_yuan(v["price_cents"]),
            "status": v["status"],
            "auto_reset_daily": bool(v["auto_reset_daily"]),
            "sort_order": v["sort_order"],
            "created_at": v["created_at"],
            "updated_at": v["updated_at"],
        }
    )


@router.patch("/{product_id}/variants/{variant_id}")
def update_variant(product_id: int, variant_id: int, payload: VariantUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    raw = payload.model_dump(exclude_unset=True)
    if not raw:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")
    fields: dict[str, Any] = {}
    if "price" in raw or "price_cents" in raw:
        try:
            fields["price_cents"] = resolve_price_cents(raw.get("price"), raw.get("price_cents"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    for key in ("name", "media_id", "status", "auto_reset_daily", "sort_order"):
        if key in raw:
            val = raw[key]
            if key == "name" and isinstance(val, str):
                val = val.strip()
            if key == "auto_reset_daily":
                val = 1 if val else 0
            fields[key] = val
    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM product_variants WHERE id = ? AND product_id = ?", (variant_id, product_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="子规格/子类不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE product_variants SET {set_sql} WHERE id = ?", [*fields.values(), variant_id])
        write_audit_log(conn, auth["actor"], "update", "variant", variant_id, fields)
        v = conn.execute("SELECT * FROM product_variants WHERE id = ?", (variant_id,)).fetchone()
    event_bus.publish("menu.updated", {"resource": "variant", "action": "update", "product_id": product_id, "id": variant_id})
    return ok_response(
        {
            "id": v["id"],
            "product_id": v["product_id"],
            "name": v["name"],
            "media_id": v["media_id"],
            "price_cents": v["price_cents"],
            "price": cents_to_yuan(v["price_cents"]),
            "status": v["status"],
            "auto_reset_daily": bool(v["auto_reset_daily"]),
            "sort_order": v["sort_order"],
            "created_at": v["created_at"],
            "updated_at": v["updated_at"],
        }
    )


@router.patch("/{product_id}/variants/{variant_id}/status")
def set_variant_status(product_id: int, variant_id: int, payload: StatusPatch, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name FROM product_variants WHERE id = ? AND product_id = ?", (variant_id, product_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="子规格/子类不存在")
        conn.execute(
            "UPDATE product_variants SET status = ?, updated_at = ? WHERE id = ?",
            (payload.status, utc_now_iso(), variant_id),
        )
        write_audit_log(conn, auth["actor"], "set_status", "variant", variant_id, {"name": row["name"], "status": payload.status})
        v = conn.execute("SELECT * FROM product_variants WHERE id = ?", (variant_id,)).fetchone()
    event_bus.publish("menu.updated", {"resource": "variant", "action": "status", "product_id": product_id, "id": variant_id, "status": payload.status})
    return ok_response(
        {
            "id": v["id"],
            "product_id": v["product_id"],
            "name": v["name"],
            "price_cents": v["price_cents"],
            "price": cents_to_yuan(v["price_cents"]),
            "status": v["status"],
            "auto_reset_daily": bool(v["auto_reset_daily"]),
            "sort_order": v["sort_order"],
        }
    )


@router.delete("/{product_id}/variants/{variant_id}")
def delete_variant(product_id: int, variant_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name FROM product_variants WHERE id = ? AND product_id = ?", (variant_id, product_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="子规格/子类不存在")
        conn.execute("DELETE FROM product_variants WHERE id = ?", (variant_id,))
        write_audit_log(conn, auth["actor"], "delete", "variant", variant_id, {"product_id": product_id, "name": row["name"]})
    event_bus.publish("menu.updated", {"resource": "variant", "action": "delete", "product_id": product_id, "id": variant_id})
    return ok_response({"id": variant_id, "deleted": True})


# ---------- Combo Items ----------
@router.put("/{product_id}/combo-items")
def replace_combo_items(product_id: int, payload: ComboItemsReplace, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="套餐不存在")
        conn.execute("DELETE FROM combo_items WHERE combo_product_id = ?", (product_id,))
        for ci in payload.items:
            conn.execute(
                """
                INSERT INTO combo_items (combo_product_id, component_product_id, component_variant_id, quantity)
                VALUES (?, ?, ?, ?)
                """,
                (product_id, ci.component_product_id, ci.component_variant_id, ci.quantity),
            )
        write_audit_log(conn, auth["actor"], "update", "combo_items", product_id, {"count": len(payload.items)})
        data = hydrate_products(conn, [row])[0]["combo_items"]
    event_bus.publish("menu.updated", {"resource": "combo_items", "product_id": product_id})
    return ok_response(data)
