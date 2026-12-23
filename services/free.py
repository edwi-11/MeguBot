"""Consulta rápida (con caché) de usuarios «libres» de un grupo."""
from __future__ import annotations

import time

from sqlalchemy import select

from database.models import FreeUser

TTL = 60.0


def invalidate_free(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("free_cache", {}).pop(chat_id, None)


async def free_ids(context, chat_id: int) -> set[int]:
    cache = context.application.bot_data.setdefault("free_cache", {})
    hit = cache.get(chat_id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        ids = set((await s.execute(select(FreeUser.user_id).where(FreeUser.chat_id == chat_id))).scalars())
    cache[chat_id] = (time.monotonic(), ids)
    return ids


async def is_free(context, chat_id: int, user_id: int) -> bool:
    return user_id in await free_ids(context, chat_id)
