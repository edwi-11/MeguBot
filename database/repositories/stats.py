from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import BotStatistic


async def add_to_counter(s: AsyncSession, key: str, amount: int = 1) -> int:
    row = await s.get(BotStatistic, key)
    if row is None:
        row = BotStatistic(key=key, value=0)
        s.add(row)
    row.value = (row.value or 0) + amount
    await s.flush()
    return row.value


async def get_counter(s: AsyncSession, key: str) -> int:
    row = await s.get(BotStatistic, key)
    return row.value if row else 0
