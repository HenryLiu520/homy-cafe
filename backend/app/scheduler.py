from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from . import config
from .db import db_session, utc_now_iso, write_audit_log
from .events import event_bus


def local_now() -> datetime:
    try:
        tz = ZoneInfo(config.APP_TIMEZONE)
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz)


def run_daily_reset(actor: str = "scheduler:daily", force: bool = False) -> dict[str, Any]:
    """Reset status='sold_out' -> 'available' for products and variants with auto_reset_daily=1.
    Never touches status='discontinued'.
    """
    now = local_now()
    today_str = now.strftime("%Y-%m-%d")
    now_hhmm = now.strftime("%H:%M")

    with db_session() as conn:
        screen = conn.execute(
            "SELECT id, code, daily_reset_time, last_daily_reset_date FROM screens WHERE code = ?",
            (config.DEFAULT_SCREEN_CODE,),
        ).fetchone()

        if not force and screen:
            target_time = screen["daily_reset_time"] or "04:00"
            if screen["last_daily_reset_date"] == today_str:
                return {"skipped": True, "reason": "already_reset_today", "date": today_str}
            if now_hhmm < target_time:
                return {"skipped": True, "reason": "before_reset_time", "target_time": target_time}

        ts = utc_now_iso()
        cur_p = conn.execute(
            """
            UPDATE products
            SET status = 'available', updated_at = ?
            WHERE status = 'sold_out' AND auto_reset_daily = 1
            """,
            (ts,),
        )
        cur_v = conn.execute(
            """
            UPDATE product_variants
            SET status = 'available', updated_at = ?
            WHERE status = 'sold_out' AND auto_reset_daily = 1
            """,
            (ts,),
        )
        reset_products = cur_p.rowcount
        reset_variants = cur_v.rowcount

        conn.execute(
            "UPDATE screens SET last_daily_reset_date = ?, updated_at = ?",
            (today_str, ts),
        )

        result = {
            "skipped": False,
            "date": today_str,
            "reset_products": reset_products,
            "reset_variants": reset_variants,
            "executed_at": ts,
        }
        write_audit_log(conn, actor, "daily_reset", "system", today_str, result)

    event_bus.publish("daily.reset", result)
    return result


async def daily_reset_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            run_daily_reset(actor="scheduler:daily", force=False)
        except Exception:
            # Do not crash background loop on transient issues
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            continue
