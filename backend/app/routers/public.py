from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..db import db_session
from ..events import event_bus
from ..schemas import ok_response
from .products import hydrate_products
from .screens import serialize_screen
from .slides import hydrate_slides

router = APIRouter(prefix="/api/v1", tags=["公开展示接口"])


@router.get("/public/display/{code}")
def get_public_display(code: str) -> dict[str, Any]:
    """Read-only display payload for the 24-inch Windows screen.
    - status == 'discontinued' products & variants are OMITTED
    - status == 'sold_out' products & variants ARE INCLUDED so display shows them as sold out
    """
    with db_session() as conn:
        screen_row = conn.execute("SELECT * FROM screens WHERE code = ?", (code,)).fetchone()
        if not screen_row:
            raise HTTPException(status_code=404, detail="屏幕配置不存在")

        screen_id = screen_row["id"]
        cat_rows = conn.execute(
            """
            SELECT * FROM categories
            WHERE is_active = 1 AND (screen_id IS NULL OR screen_id = ?)
            ORDER BY sort_order ASC, id ASC
            """,
            (screen_id,),
        ).fetchall()

        cat_ids = [c["id"] for c in cat_rows]
        products_by_cat: dict[int, list[dict[str, Any]]] = {}
        if cat_ids:
            ph = ",".join("?" for _ in cat_ids)
            prod_rows = conn.execute(
                f"""
                SELECT * FROM products
                WHERE category_id IN ({ph}) AND status != 'discontinued'
                ORDER BY sort_order ASC, id ASC
                """,
                cat_ids,
            ).fetchall()
            hydrated = hydrate_products(conn, prod_rows, hide_discontinued_variants=True)
            for p in hydrated:
                products_by_cat.setdefault(p["category_id"], []).append(p)

        def _parse_fids(raw: Any) -> list[int]:
            try:
                val = json.loads(str(raw or "[]"))
                return [int(x) for x in val if isinstance(x, int) or str(x).isdigit()]
            except Exception:
                return []

        categories_out = [
            {
                "id": c["id"],
                "name": c["name"],
                "emoji": c["emoji"] if "emoji" in c.keys() else "",
                "category_type": c["category_type"],
                "featured_count": int(c["featured_count"]) if "featured_count" in c.keys() else 0,
                "featured_product_ids": _parse_fids(c["featured_product_ids"]) if "featured_product_ids" in c.keys() else [],
                "sort_order": c["sort_order"],
                "products": products_by_cat.get(c["id"], []),
            }
            for c in cat_rows
        ]

        slide_rows = conn.execute(
            """
            SELECT * FROM slides
            WHERE is_active = 1 AND (screen_id IS NULL OR screen_id = ?)
            ORDER BY sort_order ASC, id ASC
            """,
            (screen_id,),
        ).fetchall()
        all_slides = hydrate_slides(conn, slide_rows)

        slides_grouped = {
            "left": [s for s in all_slides if s["slot"] in ("left", "any")],
            "center": [s for s in all_slides if s["slot"] in ("center", "any")],
            "right": [s for s in all_slides if s["slot"] in ("right", "any")],
            "all": all_slides,
        }

    return ok_response(
        {
            "ui_version": "20261223-17",
            "screen": serialize_screen(screen_row),
            "slides": slides_grouped,
            "categories": categories_out,
        }
    )


@router.get("/events")
async def sse_events(request: Request) -> StreamingResponse:
    return StreamingResponse(
        event_bus.stream(request.is_disconnected),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
