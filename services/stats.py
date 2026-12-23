"""Estadísticas globales de Megu (persisten tras reinicios: viven en la base de datos)."""
from __future__ import annotations

import time
from collections import Counter

from database.repositories import chats as chats_repo
from database.repositories import stats as stats_repo
from database.repositories import users as users_repo

MESSAGES_KEY = "messages_processed"


async def global_stats(app) -> dict:
    async with app.bot_data["db"].session() as s:
        groups = await chats_repo.count_present_groups(s)
        users = await users_repo.count_users(s)
        stored = await stats_repo.get_counter(s, MESSAGES_KEY)
    pending = app.bot_data.get("stats_buffer", Counter()).get(MESSAGES_KEY, 0)  # aún sin volcar a la BD
    return {
        "groups": groups,
        "users": users,
        "messages": stored + pending,
        "modules": len(app.bot_data["registry"].loaded_names()),
        "uptime": time.time() - app.bot_data.get("started_at", time.time()),
    }
