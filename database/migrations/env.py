"""Entorno de Alembic (asíncrono). Usa DATABASE_URL del entorno/.env."""
import asyncio
import os

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from config import Config, normalize_database_url
from database.models import Base

target_metadata = Base.metadata


def _url() -> str:
    if os.environ.get("DATABASE_URL"):
        return normalize_database_url(os.environ["DATABASE_URL"])
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    return normalize_database_url(os.environ.get("DATABASE_URL", "sqlite:///megu.db"))


def _configure(connection=None, url=None):
    context.configure(connection=connection, url=url, target_metadata=target_metadata,
                      render_as_batch=True, compare_type=True, literal_binds=connection is None)


def run_migrations_offline() -> None:
    _configure(url=_url())
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as conn:
        await conn.run_sync(_do_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
