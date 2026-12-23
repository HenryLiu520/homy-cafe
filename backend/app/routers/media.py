from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from ..auth import AuthContext
from ..db import db_session, utc_now_iso, write_audit_log
from ..events import event_bus
from ..media_service import delete_media_files, replace_uploaded_media, save_uploaded_media, serialize_media_row
from ..schemas import MediaUpdate, ok_response

router = APIRouter(prefix="/api/v1/media", tags=["照片媒体库"])


def _count_refs(conn, media_id: int) -> int:
    c1 = conn.execute("SELECT COUNT(*) AS c FROM products WHERE media_id = ?", (media_id,)).fetchone()["c"]
    c2 = conn.execute("SELECT COUNT(*) AS c FROM product_variants WHERE media_id = ?", (media_id,)).fetchone()["c"]
    c3 = conn.execute("SELECT COUNT(*) AS c FROM slides WHERE media_id = ?", (media_id,)).fetchone()["c"]
    return int(c1 + c2 + c3)


@router.get("")
def list_media(
    usage_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if usage_type:
        clauses.append("usage_type = ?")
        params.append(usage_type)
    if q:
        clauses.append("(title LIKE ? OR original_filename LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(f"SELECT * FROM media_assets {where} ORDER BY id DESC", params).fetchall()
        data = [serialize_media_row(r, _count_refs(conn, r["id"])) for r in rows]
    return ok_response(data, meta={"total": len(data)})


@router.post("", status_code=201)
async def upload_media(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    usage_type: str = Form(default="general"),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    if usage_type not in ("item", "slide", "general"):
        usage_type = "general"
    meta = await save_uploaded_media(file)
    now = utc_now_iso()
    final_title = title.strip() or meta["original_filename"]
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO media_assets
              (title, usage_type, original_filename, file_path, webp_path, thumb_path, mime_type, width, height, size_bytes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                final_title,
                usage_type,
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
        mid = cur.lastrowid
        write_audit_log(conn, auth["actor"], "upload", "media", mid, {"title": final_title, "usage_type": usage_type})
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (mid,)).fetchone()
    event_bus.publish("media.updated", {"action": "create", "id": mid})
    return ok_response(serialize_media_row(row, 0))


@router.get("/{media_id}")
def get_media(media_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="照片不存在")
        data = serialize_media_row(row, _count_refs(conn, media_id))
    return ok_response(data)


@router.patch("/{media_id}")
def update_media_meta(media_id: int, payload: MediaUpdate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=400, detail="未提供需要修改的字段")
    fields["updated_at"] = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="照片不存在")
        set_sql = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE media_assets SET {set_sql} WHERE id = ?", [*fields.values(), media_id])
        write_audit_log(conn, auth["actor"], "update", "media", media_id, fields)
        updated = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        data = serialize_media_row(updated, _count_refs(conn, media_id))
    event_bus.publish("media.updated", {"action": "update", "id": media_id})
    return ok_response(data)


@router.put("/{media_id}/file")
async def replace_media_file(
    media_id: int,
    file: UploadFile = File(...),
    auth: dict[str, Any] = AuthContext,
) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="照片不存在")
        old_file, old_webp, old_thumb = row["file_path"], row["webp_path"], row["thumb_path"]

    meta = await replace_uploaded_media(file, old_file, old_webp, old_thumb)
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            UPDATE media_assets
            SET original_filename = ?, file_path = ?, webp_path = ?, thumb_path = ?,
                mime_type = ?, width = ?, height = ?, size_bytes = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                meta["original_filename"],
                meta["file_path"],
                meta["webp_path"],
                meta["thumb_path"],
                meta["mime_type"],
                meta["width"],
                meta["height"],
                meta["size_bytes"],
                now,
                media_id,
            ),
        )
        write_audit_log(conn, auth["actor"], "replace_file", "media", media_id, {"filename": meta["original_filename"]})
        updated = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        data = serialize_media_row(updated, _count_refs(conn, media_id))
    event_bus.publish("media.updated", {"action": "replace", "id": media_id})
    event_bus.publish("menu.updated", {"resource": "media", "id": media_id})
    event_bus.publish("slides.updated", {"resource": "media", "id": media_id})
    return ok_response(data)


@router.delete("/{media_id}")
def delete_media(media_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="照片不存在")
        file_path, webp_path, thumb_path = row["file_path"], row["webp_path"], row["thumb_path"]
        refs = _count_refs(conn, media_id)
        conn.execute("DELETE FROM media_assets WHERE id = ?", (media_id,))
        write_audit_log(conn, auth["actor"], "delete", "media", media_id, {"title": row["title"], "cleared_refs": refs})
    delete_media_files(file_path, webp_path, thumb_path)
    event_bus.publish("media.updated", {"action": "delete", "id": media_id})
    event_bus.publish("menu.updated", {"resource": "media", "action": "delete", "id": media_id})
    event_bus.publish("slides.updated", {"resource": "media", "action": "delete", "id": media_id})
    return ok_response({"id": media_id, "deleted": True, "cleared_refs": refs})
