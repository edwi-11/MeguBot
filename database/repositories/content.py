from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Blacklist, Note, Rule, Trigger, Warning
from database.repositories.chats import upsert_chat

MAX_TRIGGERS = 200
MAX_NOTES = 500


async def _ensure(s: AsyncSession, tg_chat) -> None:
    await upsert_chat(s, tg_chat)


async def _count(s, model, chat_id) -> int:
    return (await s.execute(select(func.count()).select_from(model).where(model.chat_id == chat_id))).scalar_one()


# ---- triggers y notas (misma forma: clave + contenido) ------------------------------
async def save_item(s: AsyncSession, model, key_field: str, tg_chat, key: str, saved, user_id: int, limit: int) -> bool:
    """Crea o reemplaza. Devuelve True si era nuevo."""
    await _ensure(s, tg_chat)
    row = (await s.execute(select(model).where(model.chat_id == tg_chat.id, getattr(model, key_field) == key))).scalar_one_or_none()
    new = row is None
    if new:
        if await _count(s, model, tg_chat.id) >= limit:
            raise OverflowError(limit)
        row = model(chat_id=tg_chat.id, **{key_field: key})
        s.add(row)
    row.text, row.content_type, row.file_id, row.buttons, row.created_by = (
        saved.text, saved.content_type, saved.file_id, saved.buttons, user_id)
    await s.flush()
    return new


async def list_items(s: AsyncSession, model, chat_id: int):
    return (await s.execute(select(model).where(model.chat_id == chat_id).order_by(model.id))).scalars().all()


async def get_item(s: AsyncSession, model, key_field: str, chat_id: int, key: str):
    return (await s.execute(select(model).where(model.chat_id == chat_id, getattr(model, key_field) == key))).scalar_one_or_none()


async def delete_item(s: AsyncSession, model, key_field: str, chat_id: int, key: str) -> bool:
    res = await s.execute(delete(model).where(model.chat_id == chat_id, getattr(model, key_field) == key))
    return res.rowcount > 0


async def delete_all(s: AsyncSession, model, chat_id: int) -> int:
    return (await s.execute(delete(model).where(model.chat_id == chat_id))).rowcount


# ---- reglas ------------------------------------------------------------------------
async def set_rules(s: AsyncSession, tg_chat, text: str, buttons, user_id: int) -> None:
    await _ensure(s, tg_chat)
    row = await s.get(Rule, tg_chat.id)
    if row is None:
        row = Rule(chat_id=tg_chat.id)
        s.add(row)
    row.text, row.buttons, row.updated_by = text, buttons, user_id
    await s.flush()


async def get_rules(s: AsyncSession, chat_id: int) -> Rule | None:
    row = await s.get(Rule, chat_id)
    return row if row and row.text else None


async def clear_rules(s: AsyncSession, chat_id: int) -> bool:
    row = await s.get(Rule, chat_id)
    if row is None:
        return False
    await s.delete(row)
    return True


# ---- advertencias ------------------------------------------------------------------
async def user_warnings(s: AsyncSession, chat_id: int, user_id: int):
    q = select(Warning).where(Warning.chat_id == chat_id, Warning.user_id == user_id).order_by(Warning.id)
    return (await s.execute(q)).scalars().all()


# ---- blacklist ---------------------------------------------------------------------
async def blacklist_terms(s: AsyncSession, chat_id: int) -> list[str]:
    return list((await s.execute(select(Blacklist.trigger).where(Blacklist.chat_id == chat_id).order_by(Blacklist.id))).scalars())
