"""Construcción de la Application: base de datos, módulos, errores y tareas periódicas."""
from __future__ import annotations

import logging
import time

from telegram import Update
from telegram.ext import Application, ApplicationBuilder

from config import Config
from core.database import Database
from core.errors import error_handler
from core.modules import ModuleRegistry

log = logging.getLogger(__name__)
STATS_FLUSH_SECONDS = 30


def build_application(config: Config, db: Database | None = None) -> Application:
    from modules.core.tracking import flush_stats

    database = db or Database(config.database_url)

    async def post_init(app: Application) -> None:
        app.bot_data.setdefault("started_at", time.time())
        if config.auto_create_tables:
            await database.create_all()
        if app.job_queue is not None:
            app.job_queue.run_repeating(flush_stats, interval=STATS_FLUSH_SECONDS, first=STATS_FLUSH_SECONDS, name="flush_stats")
        log.info("Megu iniciada como @%s", app.bot.username)

    async def post_shutdown(app: Application) -> None:
        try:
            await flush_stats(app)
        finally:
            from services.http import close_http

            await close_http(app)
            await database.dispose()

    app = ApplicationBuilder().token(config.token).post_init(post_init).post_shutdown(post_shutdown).build()
    app.bot_data.update(config=config, db=database)
    registry = ModuleRegistry(app)
    app.bot_data["registry"] = registry
    registry.load_all(config.load, config.no_load)
    app.add_error_handler(error_handler)
    return app


def run(config: Config) -> None:
    app = build_application(config)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)
