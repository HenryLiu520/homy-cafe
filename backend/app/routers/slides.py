from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from ..auth import AuthContext
from ..db import db_session, utc_now_iso, write_audit_log
from ..events import event_bus
from ..media_service import save_uploaded_media, serialize_media_row
from ..schemas import SlideCreate, SlideMediaPatch, SlideTextsPatch, SlideUpdate, ok_response

router = APIRouter(prefix="/api/v1/slides", tags=["顶部滚动页管理"])


def hydrate_slides(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    if not rows:
        return []
    media_ids = {r["media_id"] for r in rows if r["media_id"] is not None}
    media_map: dict[int, dict[str, Any]] = {}
    if media_ids:
        ph = ",".join("?" for _ in media_ids)
        m_rows = conn.execute(f"SELECT * FROM media_assets WHERE id IN ({ph})", list(media_ids)).fetchall()
        media_map = {r["id"]: serialize_media_row(r) for r in m_rows}

    return [
        {
            "id": r["id"],
            "screen_id": r["screen_id"],
            "slot": r["slot"],
            "media_id": r["media_id"],
            "media": media_map.get(r["media_id"]) if r["media_id"] else None,
            "linked_product_id": r["linked_product_id"],
            "tag_text": r["tag_text"],
            "title_text": r["title_text"],
            "subtitle_text": r["subtitle_text"],
            "sort_order": r["sort_order"],
            "is_active": bool(r["is_active"]),
            "start_at": r["start_at"],
            "end_at": r["end_at"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


@router.get("")
def list_slides(
    slot: str | None = Query(default=None),
    include_inactive: bool = Query(default=True),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if slot:
        clauses.append("slot = ?")
        params.append(slot)
    if not include_inactive:
        clauses.append("is_active = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(f"SELECT * FROM slides {where} ORDER BY slot ASC, sort_order ASC, id ASC", params).fetchall()
        data = hydrate_slides(conn, rows)
    return ok_response(data)


@router.post("", status_code=201)
def create_slide(payload: SlideCreate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session() as conn:
        if payload.media_id is not None:
            if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (payload.media_id,)).fetchone():
                raise HTTPException(status_code=404, detail="指定的照片不存在")
        cur = conn.execute(
            """
            INSERT INTO slides
              (screen_id, slot, media_id, linked_product_id, tag_text, title_text, subtitle_text, sort_order, is_active, start_at, end_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.screen_id,
                payload.slot,
                payload.media_id,
                payload.linked_product_id,
                payload.tag_text.strip(),
                payload.title_text.strip(),
                payload.subtitle_text.strip(),
                payload.sort_order,
                1 if payload.is_active else 0,
                payload.start_at,
                payload.end_at,
                now,
                now,
            ),
        )
        sid = cur.lastrowid
        write_audit_log(conn, auth["actor"], "create", "slide", sid, {"slot": payload.slot, "title_text": payload.title_text})
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (sid,)).fetchone()
        data = hydrate_slides(conn, [row])[0]
    event_bus.publish("slides.updated", {"action": "create", "id": sid})
    return ok_response(data)


@router.get("/{slide_id}")
def get_slide(slide_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (slide_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="滚动页不存在")
        data = hydrate_slides(conn, [row])[0]
    return ok_response(data)


@router.patch("/{slide_id}")
def update_slide(slide_id: int, payload: SlideUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")
    if "is_active" in fields and fields["is_active"] is not None:
        fields["is_active"] = 1 if fields["is_active"] else 0
    for tk in ("tag_text", "title_text", "subtitle_text"):
        if tk in fields and fields[tk] is not None:
            fields[tk] = fields[tk].strip()
    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM slides WHERE id = ?", (slide_id,)).fetchone():
            raise HTTPException(status_code=404, detail="滚动页不存在")
        if fields.get("media_id") is not None:
            if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (fields["media_id"],)).fetchone():
                raise HTTPException(status_code=404, detail="指定的照片不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE slides SET {set_sql} WHERE id = ?", [*fields.values(), slide_id])
        write_audit_log(conn, auth["actor"], "update", "slide", slide_id, fields)
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (slide_id,)).fetchone()
        data = hydrate_slides(conn, [row])[0]
    event_bus.publish("slides.updated", {"action": "update", "id": slide_id})
    return ok_response(data)


@router.put("/{slide_id}/media")
def set_slide_media(slide_id: int, payload: SlideMediaPatch, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    """Update ONLY the photo binding of a slide without touching any of the 3 texts."""
    with db_session() as conn:
        if not conn.execute("SELECT id FROM slides WHERE id = ?", (slide_id,)).fetchone():
            raise HTTPException(status_code=404, detail="滚动页不存在")
        if payload.media_id is not None:
            if not conn.execute("SELECT id FROM media_assets WHERE id = ?", (payload.media_id,)).fetchone():
                raise HTTPException(status_code=404, detail="指定的照片不存在")
        conn.execute(
            "UPDATE slides SET media_id = ?, updated_at = ? WHERE id = ?",
            (payload.media_id, utc_now_iso(), slide_id),
        )
        write_audit_log(conn, auth["actor"], "set_media", "slide", slide_id, {"media_id": payload.media_id})
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (slide_id,)).fetchone()
        data = hydrate_slides(conn, [row])[0]
    event_bus.publish("slides.updated", {"action": "media", "id": slide_id})
    return ok_response(data)


@router.post("/{slide_id}/upload-media")
async def upload_and_bind_slide_media(
    slide_id: int,
    file: UploadFile = File(...),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    """Upload a new image directly into media_assets and bind it to this slide without touching texts."""
    meta = await save_uploaded_media(file)
    now = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM slides WHERE id = ?", (slide_id,)).fetchone():
            raise HTTPException(status_code=404, detail="滚动页不存在")
        cur = conn.execute(
            """
            INSERT INTO media_assets
              (title, usage_type, original_filename, file_path, webp_path, thumb_path, mime_type, width, height, size_bytes, created_at, updated_at)
            VALUES (?, 'slide', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                meta["original_filename"],
                meta["original_filename"],
                meta["file_path"],
                meta["webp_path"],
                meta["thumb_path"],
                meta["mime_type"],
                meta["width"],
                meta["height"],
                meta["size_bytes"],
                now,
                now,
            ),
        )
        media_id = cur.lastrowid
        conn.execute("UPDATE slides SET media_id = ?, updated_at = ? WHERE id = ?", (media_id, now, slide_id))
        write_audit_log(conn, auth["actor"], "upload_media", "slide", slide_id, {"media_id": media_id})
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (slide_id,)).fetchone()
        data = hydrate_slides(conn, [row])[0]
    event_bus.publish("media.updated", {"action": "create", "id": media_id})
    event_bus.publish("slides.updated", {"action": "media", "id": slide_id})
    return ok_response(data)


@router.patch("/{slide_id}/texts")
def set_slide_texts(slide_id: int, payload: SlideTextsPatch, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    """Update any subset of the 3 separated texts (tag_text, title_text, subtitle_text) without touching the photo."""
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="请至少提供一个文字字段（tag_text / title_text / subtitle_text）")
    for k, v in list(fields.items()):
        fields[k] = (v or "").strip()
    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM slides WHERE id = ?", (slide_id,)).fetchone():
            raise HTTPException(status_code=404, detail="滚动页不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE slides SET {set_sql} WHERE id = ?", [*fields.values(), slide_id])
        write_audit_log(conn, auth["actor"], "set_texts", "slide", slide_id, fields)
        row = conn.execute("SELECT * FROM slides WHERE id = ?", (slide_id,)).fetchone()
        data = hydrate_slides(conn, [row])[0]
    event_bus.publish("slides.updated", {"action": "texts", "id": slide_id})
    return ok_response(data)


@router.delete("/{slide_id}")
def delete_slide(slide_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, title_text FROM slides WHERE id = ?", (slide_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="滚动页不存在")
        conn.execute("DELETE FROM slides WHERE id = ?", (slide_id,))
        write_audit_log(conn, auth["actor"], "delete", "slide", slide_id, {"title_text": row["title_text"]})
    event_bus.publish("slides.updated", {"action": "delete", "id": slide_id})
    return ok_response({"id": slide_id, "deleted": True})
