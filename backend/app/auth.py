from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any

from fastapi import Depends, Header, HTTPException, Request

from . import config
from .db import db_session, utc_now_iso


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key(prefix: str = "homy") -> str:
    return f"{prefix}_{secrets.token_urlsafe(24)}"


def create_session_token(actor: str = "admin", ttl_seconds: int = 7 * 24 * 3600) -> str:
    exp = int(time.time()) + ttl_seconds
    payload = f"{actor}:{exp}"
    sig = hmac.new(config.SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"sess.{payload}.{sig}"


def verify_session_token(token: str) -> str | None:
    if not token.startswith("sess."):
        return None
    parts = token.split(".", 3)
    if len(parts) != 3:
        return None
    _, payload, sig = parts
    expected = hmac.new(config.SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        actor, exp_str = payload.rsplit(":", 1)
        if int(exp_str) < int(time.time()):
            return None
        return actor
    except Exception:
        return None


def _lookup_api_key(raw_key: str) -> dict[str, Any] | None:
    if not raw_key:
        return None
    key_hash = hash_api_key(raw_key)
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, name, key_prefix, role, is_active FROM api_keys WHERE key_hash = ?",
            (key_hash,),
        ).fetchone()
        if not row or not row["is_active"]:
            return None
        conn.execute(
            "UPDATE api_keys SET last_used_at = ? WHERE id = ?",
            (utc_now_iso(), row["id"]),
        )
        return {
            "actor": f"{row['role']}:{row['name']}",
            "role": row["role"],
            "key_id": row["id"],
            "auth_type": "api_key",
        }


def require_auth(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    # 1. Check X-API-Key header
    if x_api_key:
        if hmac.compare_digest(x_api_key, config.HOMY_API_KEY):
            return {"actor": "api_key:default", "role": "owner", "auth_type": "env_key"}
        info = _lookup_api_key(x_api_key)
        if info:
            return info
        raise HTTPException(status_code=401, detail="无效的 API Key")

    # 2. Check Authorization: Bearer <token-or-api-key>
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        actor = verify_session_token(token)
        if actor:
            return {"actor": f"admin:{actor}", "role": "owner", "auth_type": "session"}
        if hmac.compare_digest(token, config.HOMY_API_KEY):
            return {"actor": "api_key:default", "role": "owner", "auth_type": "env_key"}
        info = _lookup_api_key(token)
        if info:
            return info
        raise HTTPException(status_code=401, detail="无效或已过期的令牌")

    raise HTTPException(status_code=401, detail="需要认证：请提供 X-API-Key 或 Bearer Token")


AuthContext = Depends(require_auth)
