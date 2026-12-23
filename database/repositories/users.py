from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import User


async def upsert_user(s: AsyncSession, tg_user) -> User:
    """Crea o actualiza un usuario a partir de un `telegram.User`."""
    row = await s.get(User, tg_user.id)
    if row is None:
        row = User(id=tg_user.id)
        s.add(row)
    row.first_name = tg_user.first_name
    row.last_name = tg_user.last_name
    row.username = tg_user.username
    row.is_bot = bool(tg_user.is_bot)
    row.language_code = tg_user.language_code
    await s.flush()
    return row


async def count_users(s: AsyncSession) -> int:
    from sqlalchemy import func, select

    return (await s.execute(select(func.count()).select_from(User).where(User.is_bot.is_(False)))).scalar_one()
