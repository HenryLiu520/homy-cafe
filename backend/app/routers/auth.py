from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, HTTPException

from .. import config
from ..auth import AuthContext, create_session_token, generate_api_key, hash_api_key
from ..db import db_session, utc_now_iso, write_audit_log
from ..schemas import ApiKeyCreate, LoginRequest, ok_response

router = APIRouter(prefix="/api/v1", tags=["认证与密钥"])


@router.post("/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    if not hmac.compare_digest(payload.password, config.ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="后台密码错误")
    token = create_session_token(actor="owner")
    return ok_response({"token": token, "token_type": "Bearer", "actor": "admin:owner"})


@router.get("/auth/me")
def me(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    return ok_response(auth)


@router.get("/api-keys")
def list_api_keys(auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT id, name, key_prefix, role, is_active, created_at, last_used_at
            FROM api_keys
            ORDER BY id DESC
            """
        ).fetchall()
    return ok_response([dict(r) | {"is_active": bool(r["is_active"])} for r in rows])


@router.post("/api-keys", status_code=201)
def create_api_key(payload: ApiKeyCreate, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    raw_key = generate_api_key(prefix="homy")
    key_hash = hash_api_key(raw_key)
    key_prefix = raw_key[:10]
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO api_keys (name, key_prefix, key_hash, role, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (payload.name, key_prefix, key_hash, payload.role, now),
        )
        key_id = cur.lastrowid
        write_audit_log(conn, auth["actor"], "create", "api_key", key_id, {"name": payload.name, "role": payload.role})
    return ok_response(
        {
            "id": key_id,
            "name": payload.name,
            "key_prefix": key_prefix,
            "role": payload.role,
            "is_active": True,
            "api_key": raw_key,
            "created_at": now,
        }
    )


@router.delete("/api-keys/{key_id}")
def revoke_api_key(key_id: int, auth: dict[str, Any] = AuthContext) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, name FROM api_keys WHERE id = ?", (key_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="API Key 不存在")
        conn.execute("UPDATE api_keys SET is_active = 0 WHERE id = ?", (key_id,))
        write_audit_log(conn, auth["actor"], "revoke", "api_key", key_id, {"name": row["name"]})
    return ok_response({"id": key_id, "revoked": True})
