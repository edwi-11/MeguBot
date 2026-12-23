from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import AdminLog, ChatSettings, GoodbyeSettings, WelcomeSettings
from database.repositories.chats import upsert_chat


async def get_settings(s: AsyncSession, tg_chat) -> ChatSettings:
    """Ajustes del grupo (crea el grupo y sus valores por defecto si hace falta)."""
    st = await s.get(ChatSettings, tg_chat.id)
    if st is None:
        await upsert_chat(s, tg_chat)
        st = await s.get(ChatSettings, tg_chat.id)
    return st


def _model(kind: str):
    return WelcomeSettings if kind == "welcome" else GoodbyeSettings


async def get_greeting(s: AsyncSession, tg_chat, kind: str, create: bool = False):
    row = await s.get(_model(kind), tg_chat.id)
    if row is None and create:
        await upsert_chat(s, tg_chat)
        row = _model(kind)(chat_id=tg_chat.id, enabled=True)
        s.add(row)
        await s.flush()
    return row


async def add_log(s: AsyncSession, chat_id: int | None, actor_id: int | None, target_id: int | None,
                  action: str, details: str | None = None) -> None:
    s.add(AdminLog(chat_id=chat_id, actor_id=actor_id, target_id=target_id, action=action, details=details))
    await s.flush()


async def recent_logs(s: AsyncSession, chat_id: int, limit: int = 20):
    q = select(AdminLog).where(AdminLog.chat_id == chat_id).order_by(AdminLog.id.desc()).limit(limit)
    return (await s.execute(q)).scalars().all()
