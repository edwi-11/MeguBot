"""Caché en memoria con caducidad para respuestas de APIs externas."""
from __future__ import annotations

import time
from typing import Awaitable, Callable

MAX_ENTRIES = 500


async def cached(app, key, ttl: float, factory: Callable[[], Awaitable]):
    store: dict = app.bot_data.setdefault("api_cache", {})
    hit = store.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = await factory()
    if len(store) >= MAX_ENTRIES:
        for k in sorted(store, key=lambda k: store[k][0])[: MAX_ENTRIES // 5]:
            store.pop(k, None)
    store[key] = (now, value)
    return value
