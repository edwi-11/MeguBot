from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Base, Chat, ChatMember, ChatSettings, Module

GROUP_TYPES = {"group", "supergroup"}


async def upsert_chat(s: AsyncSession, tg_chat, *, present: bool | None = None) -> Chat:
    """Registra o actualiza un grupo. `present` fija la pertenencia de Megu (None = no tocar)."""
    row = await s.get(Chat, tg_chat.id)
    now = datetime.now(timezone.utc)
    if row is None:
        row = Chat(id=tg_chat.id, is_present=True if present is None else present, joined_at=now)
        s.add(row)
        row.settings = ChatSettings(chat_id=tg_chat.id)
    row.title = tg_chat.title
    row.type = tg_chat.type
    row.username = tg_chat.username
    if present is True and not row.is_present:
        row.is_present, row.joined_at, row.left_at, row.left_reason = True, now, None, None
    elif present is False and row.is_present:
        row.is_present, row.left_at = False, now
    await s.flush()
    return row


async def mark_left(s: AsyncSession, chat_id: int, reason: str) -> None:
    row = await s.get(Chat, chat_id)
    if row is not None and row.is_present:
        row.is_present, row.left_at, row.left_reason = False, datetime.now(timezone.utc), reason
        await s.flush()


async def count_present_groups(s: AsyncSession) -> int:
    """Grupos donde Megu está AHORA (no los históricos)."""
    q = select(func.count()).select_from(Chat).where(Chat.is_present.is_(True))
    return (await s.execute(q)).scalar_one()


async def touch_member(s: AsyncSession, chat_id: int, user_id: int) -> None:
    row = (
        await s.execute(select(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id))
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row is None:
        s.add(ChatMember(chat_id=chat_id, user_id=user_id, first_seen=now, last_seen=now))
    else:
        row.last_seen = now
    await s.flush()


async def is_module_enabled(s: AsyncSession, chat_id: int, name: str) -> bool:
    row = (await s.execute(select(Module.enabled).where(Module.chat_id == chat_id, Module.name == name))).scalar_one_or_none()
    return True if row is None else bool(row)


async def set_module_enabled(s: AsyncSession, chat_id: int, name: str, enabled: bool) -> None:
    row = (await s.execute(select(Module).where(Module.chat_id == chat_id, Module.name == name))).scalar_one_or_none()
    if row is None:
        s.add(Module(chat_id=chat_id, name=name, enabled=enabled))
    else:
        row.enabled = enabled
    await s.flush()


async def migrate_chat(s: AsyncSession, old_id: int, new_id: int) -> None:
    """Grupo -> supergrupo: mueve TODOS los datos al nuevo ID (genérico sobre el metadata)."""
    old = await s.get(Chat, old_id)
    if old is None or await s.get(Chat, new_id) is not None:
        return
    s.add(
        Chat(id=new_id, title=old.title, type="supergroup", username=old.username, is_present=old.is_present,
             joined_at=old.joined_at)
    )
    await s.flush()
    for table in Base.metadata.sorted_tables:
        if table.name != "chats" and "chat_id" in table.c:
            await s.execute(update(table).where(table.c.chat_id == old_id).values(chat_id=new_id))
    await s.delete(old)
    await s.flush()
