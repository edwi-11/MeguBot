"""Comandos desactivados por grupo (módulo Desactivados). Se consulta con caché corta."""
from __future__ import annotations

import time

from database.models import ChatSettings
from database.repositories.chats import is_module_enabled

TTL = 60.0
# Nunca se pueden desactivar: sin ellos un grupo quedaría sin ayuda ni forma de revertirlo.
PROTECTED = frozenset({"start", "help", "about", "settings", "disable", "enable", "disabled", "disabledel",
                       "connect", "disconnect", "connection"})


def invalidate_disabled(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("disabled_cache", {}).pop(chat_id, None)


async def disabled_info(context, chat) -> tuple[frozenset[str], bool]:
    """(nombres de comando desactivados, ¿borrar el mensaje del comando?)"""
    cache = context.application.bot_data.setdefault("disabled_cache", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "disable"):
            value = (frozenset(), False)
        else:
            st = await s.get(ChatSettings, chat.id)
            extra = (st.extra if st else None) or {}
            value = (frozenset(extra.get("disabled_cmds", [])), bool(extra.get("disabled_del", False)))
    cache[chat.id] = (time.monotonic(), value)
    return value


async def is_disabled(context, chat, command_name: str) -> bool:
    if command_name in PROTECTED:
        return False
    return command_name in (await disabled_info(context, chat))[0]
