from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from .db import utc_now_iso


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        message = {
            "type": event_type,
            "timestamp": utc_now_iso(),
            "payload": payload or {},
        }
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    async def stream(self, request_disconnected) -> AsyncIterator[str]:
        q = self.subscribe()
        try:
            hello = {"type": "connected", "timestamp": utc_now_iso(), "payload": {}}
            yield f"event: connected\ndata: {json.dumps(hello, ensure_ascii=False)}\n\n"
            while True:
                if await request_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"event: {msg['type']}\ndata: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self.unsubscribe(q)


event_bus = EventBus()
