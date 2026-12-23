from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..auth import AuthContext
from ..db import db_session, utc_now_iso, write_audit_log
from ..events import event_bus
from ..schemas import ScreenUpdate, ok_response

router = APIRouter(prefix="/api/v1/screens", tags=["屏幕与 Wi-Fi 设置"])


def serialize_screen(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "brand_title": row["brand_title"],
        "theme": row["theme"],
        "menu_columns": row["menu_columns"],
        "show_item_photos": bool(row["show_item_photos"]),
        "carousel_interval_sec": row["carousel_interval_sec"],
        "wifi_ssid": row["wifi_ssid"],
        "wifi_password": row["wifi_password"],
        "daily_reset_time": row["daily_reset_time"],
        "last_daily_reset_date": row["last_daily_reset_date"],
        "updated_at": row["updated_at"],
    }


@router.get("")
def list_screens(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM screens ORDER BY id ASC").fetchall()
    return ok_response([serialize_screen(r) for r in rows])


@router.get("/{code}")
def get_screen(code: str, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM screens WHERE code = ?", (code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="屏幕配置不存在")
    return ok_response(serialize_screen(row))


@router.patch("/{code}")
def update_screen(code: str, payload: ScreenUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")
    if "show_item_photos" in fields and fields["show_item_photos"] is not None:
        fields["show_item_photos"] = 1 if fields["show_item_photos"] else 0
    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM screens WHERE code = ?", (code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="屏幕配置不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE screens SET {set_sql} WHERE code = ?", [*fields.values(), code])
        write_audit_log(conn, auth["actor"], "update", "screen", code, fields)
        updated = conn.execute("SELECT * FROM screens WHERE code = ?", (code,)).fetchone()
    event_bus.publish("screen.updated", {"code": code})
    return ok_response(serialize_screen(updated))
