from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection() -> sqlite3.Connection:
    config.ensure_directories()
    conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _run_migrations(conn: sqlite3.Connection) -> None:
    # 1. Add emoji, featured_count, featured_product_ids to categories if missing
    cat_cols = {r["name"] for r in conn.execute("PRAGMA table_info(categories)").fetchall()}
    if "emoji" not in cat_cols:
        conn.execute("ALTER TABLE categories ADD COLUMN emoji TEXT NOT NULL DEFAULT ''")
    if "featured_count" not in cat_cols:
        conn.execute("ALTER TABLE categories ADD COLUMN featured_count INTEGER NOT NULL DEFAULT 0")
    if "featured_product_ids" not in cat_cols:
        conn.execute("ALTER TABLE categories ADD COLUMN featured_product_ids TEXT NOT NULL DEFAULT '[]'")

    # 2. Rebuild slides table if CHECK constraint does not yet allow 'center'
    slide_ddl_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'slides'"
    ).fetchone()
    if slide_ddl_row and "'center'" not in (slide_ddl_row["sql"] or ""):
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.execute(
            """
            CREATE TABLE slides_new (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              screen_id INTEGER REFERENCES screens(id) ON DELETE SET NULL,
              slot TEXT NOT NULL DEFAULT 'left' CHECK (slot IN ('left', 'center', 'right', 'any')),
              media_id INTEGER REFERENCES media_assets(id) ON DELETE SET NULL,
              linked_product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
              tag_text TEXT NOT NULL DEFAULT '',
              title_text TEXT NOT NULL DEFAULT '',
              subtitle_text TEXT NOT NULL DEFAULT '',
              sort_order INTEGER NOT NULL DEFAULT 0,
              is_active INTEGER NOT NULL DEFAULT 1,
              start_at DATETIME,
              end_at DATETIME,
              created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
              updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            INSERT INTO slides_new
              (id, screen_id, slot, media_id, linked_product_id, tag_text, title_text, subtitle_text,
               sort_order, is_active, start_at, end_at, created_at, updated_at)
            SELECT
              id, screen_id, slot, media_id, linked_product_id, tag_text, title_text, subtitle_text,
              sort_order, is_active, start_at, end_at, created_at, updated_at
            FROM slides
            """
        )
        conn.execute("DROP TABLE slides")
        conn.execute("ALTER TABLE slides_new RENAME TO slides")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_slides_slot_active ON slides(slot, is_active, sort_order)")
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db() -> None:
    config.ensure_directories()
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with db_session() as conn:
        conn.executescript(sql)
        _run_migrations(conn)


def write_audit_log(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str | int = "",
    detail: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (actor, action, resource_type, resource_id, detail_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            actor,
            action,
            resource_type,
            str(resource_id),
            json.dumps(detail or {}, ensure_ascii=False),
            utc_now_iso(),
        ),
    )


def cents_to_yuan(cents: int) -> int | float:
    if cents % 100 == 0:
        return cents // 100
    return round(cents / 100.0, 2)


def resolve_price_cents(price: float | int | None, price_cents: int | None, *, default: int | None = None) -> int:
    if price_cents is not None:
        val = int(price_cents)
    elif price is not None:
        val = int(round(float(price) * 100))
    elif default is not None:
        val = default
    else:
        raise ValueError("必须提供 price 或 price_cents")
    if val < 0:
        raise ValueError("价格不能为负数")
    return val
