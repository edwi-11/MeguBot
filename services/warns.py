"""Lógica de advertencias compartida por los módulos Warnings y Blacklist."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, func, select

from database.models import Warning
from database.repositories.settings import add_log, get_settings
from helpers.duration import until_date
from helpers.moderation import apply_action


@dataclass
class WarnResult:
    warn_id: int | None
    count: int
    limit: int
    action: str | None      # acción aplicada al alcanzar el límite (None si aún no)
    duration: str | None


async def add_warning(context, tg_chat, user_id: int, by_id: int | None, reason: str | None) -> WarnResult:
    """Registra una advertencia; al llegar al límite aplica la acción y reinicia el contador.

    Si la acción falla (p. ej. falta de permisos) se propaga el error y NO se guarda nada.
    """
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, tg_chat)
        w = Warning(chat_id=tg_chat.id, user_id=user_id, reason=reason, warned_by=by_id)
        s.add(w)
        await s.flush()
        count = (await s.execute(select(func.count()).select_from(Warning).where(
            Warning.chat_id == tg_chat.id, Warning.user_id == user_id))).scalar_one()
        limit, action = st.warn_limit, st.warn_action
        dur = st.extra.get("warn_duration")
        await add_log(s, tg_chat.id, by_id, user_id, "warn", reason)
        if count < limit:
            return WarnResult(w.id, count, limit, None, None)
        until = until_date(dur) if action in ("tban", "tmute") and dur else None
        await apply_action(context.bot, tg_chat.id, user_id, action, until)
        await s.execute(delete(Warning).where(Warning.chat_id == tg_chat.id, Warning.user_id == user_id))
        await add_log(s, tg_chat.id, by_id, user_id, f"warn_{action}", f"limit={limit}")
        return WarnResult(None, count, limit, action, dur)
