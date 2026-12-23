"""Eliminación: borrado automático de los mensajes del grupo pasado un tiempo.

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO. Límite de Telegram: solo se pueden borrar mensajes de
menos de 48 h, por eso el máximo es 46 h. Solo se guardan el ID y la hora de cada mensaje (nunca su contenido) mientras esperan.
"""
from __future__ import annotations

import html
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, TelegramError
from telegram.ext import ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import Chat, ChatSettings, TrackedMessage
from database.repositories.chats import is_module_enabled, mark_left
from database.repositories.settings import add_log, get_settings
from helpers.duration import format_duration, parse_duration

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
MIN_SECONDS, MAX_SECONDS = 300, 46 * 3600
TTL = 60.0
JOB_INTERVAL = 300
BATCH_LIMIT = 1000
WARN_EVERY = 6 * 3600
MEDIA_ATTRS = ("photo", "video", "sticker", "animation", "voice", "audio", "document", "video_note")


def _now() -> datetime:  # separado para fijar la hora en las pruebas
    return datetime.now(timezone.utc)


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("autodelete_cfg", {}).pop(chat_id, None)


async def _cfg(context, chat) -> dict | None:
    cache = context.application.bot_data.setdefault("autodelete_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        value = (await get_settings(s, chat)).extra.get("autodelete") if await is_module_enabled(s, chat.id, "autodelete") else None
    cache[chat.id] = (time.monotonic(), value)
    return value


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.message, update.effective_chat
    if msg is None:
        return
    cfg = await _cfg(context, chat)
    if not cfg:
        return
    media = any(getattr(msg, a, None) for a in MEDIA_ATTRS)
    if cfg.get("kind") == "media" and not media:
        return
    context.application.bot_data.setdefault("autodelete_buffer", []).append((chat.id, msg.message_id, _now(), media))


async def flush_tracked(app) -> None:
    buf: list = app.bot_data.get("autodelete_buffer")
    if not buf:
        return
    pending, buf[:] = list(buf), []
    try:
        async with app.bot_data["db"].session() as s:
            s.add_all(TrackedMessage(chat_id=c, message_id=m, sent_at=t, media=md) for c, m, t, md in pending)
    except Exception:
        log.exception("autodelete: no pude guardar %d mensajes pendientes", len(pending))
        buf[:0] = pending


async def sweep_job(context) -> None:
    app = context.application
    if "autodelete" not in app.bot_data["registry"].loaded_names():
        return
    await flush_tracked(app)
    now = _now()
    hard_limit = now - timedelta(hours=47, minutes=30)   # Telegram ya no deja borrar mensajes de ≥ 48 h
    async with app.bot_data["db"].session() as s:
        await s.execute(delete(TrackedMessage).where(TrackedMessage.sent_at < hard_limit))
        rows = (await s.execute(select(Chat.id, ChatSettings.extra).join(ChatSettings, ChatSettings.chat_id == Chat.id)
                                .where(Chat.is_present.is_(True)))).all()
        orphans = (await s.execute(select(TrackedMessage.chat_id).distinct())).scalars().all()
    configured = {cid: (extra or {}).get("autodelete") for cid, extra in rows}
    for cid in orphans:                                   # chats que ya no tienen el borrado activo: limpiar su cola
        if not configured.get(cid):
            async with app.bot_data["db"].session() as s:
                await s.execute(delete(TrackedMessage).where(TrackedMessage.chat_id == cid))
    for cid, cfg in configured.items():
        if cfg:
            await _sweep_chat(app, cid, cfg, now)


async def _sweep_chat(app, chat_id: int, cfg: dict, now: datetime) -> None:
    cutoff = now - timedelta(seconds=int(cfg["seconds"]))
    async with app.bot_data["db"].session() as s:
        due = (await s.execute(select(TrackedMessage).where(TrackedMessage.chat_id == chat_id, TrackedMessage.sent_at <= cutoff)
                               .order_by(TrackedMessage.id).limit(BATCH_LIMIT))).scalars().all()
    if not due:
        return
    pinned = None
    try:  # el mensaje fijado se conserva
        pinned = getattr(getattr(await app.bot.get_chat(chat_id), "pinned_message", None), "message_id", None)
    except TelegramError:
        pass
    ids = [r.message_id for r in due if r.message_id != pinned]
    done_ids = {r.id for r in due}
    try:
        for i in range(0, len(ids), 100):
            await app.bot.delete_messages(chat_id, ids[i:i + 100])
    except Forbidden:
        async with app.bot_data["db"].session() as s:
            await mark_left(s, chat_id, "kicked")
            await s.execute(delete(TrackedMessage).where(TrackedMessage.chat_id == chat_id))
        return
    except BadRequest as exc:
        low = exc.message.lower()
        if "rights" in low or "admin" in low:         # sin permiso de borrar: avisar (como mucho cada 6 h) y reintentar luego
            warned = app.bot_data.setdefault("autodelete_warned", {})
            if time.monotonic() - warned.get(chat_id, -1e9) > WARN_EVERY:
                warned[chat_id] = time.monotonic()
                try:
                    await app.bot.send_message(chat_id, "⚠️ El borrado automático está activo, pero no tengo permiso para borrar mensajes. "
                                                        "Dame el permiso de administrador «Eliminar mensajes».")
                except TelegramError:
                    pass
            return
        log.info("autodelete: lote omitido en %s: %s", chat_id, exc.message)
    except TelegramError as exc:                       # fallo transitorio: se reintenta en el próximo ciclo
        log.warning("autodelete: error en %s (se reintentará): %s", chat_id, exc)
        return
    async with app.bot_data["db"].session() as s:
        await s.execute(delete(TrackedMessage).where(TrackedMessage.id.in_(done_ids)))


async def cmd_autodelete(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    args = [a.lower() for a in context.args]
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, chat)
        cfg = st.extra.get("autodelete")
        if args:
            if args[0] in ("off", "no", "0"):
                extra = {k: v for k, v in st.extra.items() if k != "autodelete"}
                st.extra = extra
                await s.execute(delete(TrackedMessage).where(TrackedMessage.chat_id == chat.id))
                buf = context.application.bot_data.get("autodelete_buffer")
                if buf:  # también lo que aún no se había volcado a la base de datos
                    buf[:] = [x for x in buf if x[0] != chat.id]
                await add_log(s, chat.id, update.effective_user.id, None, "autodelete", "off")
                cfg = None
            else:
                secs = int(parse_duration(args[0]).total_seconds())
                if secs < MIN_SECONDS or secs > MAX_SECONDS:
                    raise MeguError("El tiempo debe estar entre 5 minutos y 46 horas: Telegram solo permite borrar mensajes de "
                                    "menos de 48 h. Ejemplos: 30m, 6h, 1d.")
                kind = "all"
                if len(args) > 1:
                    if args[1] in ("multimedia", "media"):
                        kind = "media"
                    elif args[1] not in ("todo", "all"):
                        raise MeguError("Uso: /autodelete <tiempo> [todo|multimedia] | off")
                cfg = {"seconds": secs, "kind": kind}
                st.extra = {**st.extra, "autodelete": cfg}
                await add_log(s, chat.id, update.effective_user.id, None, "autodelete", f"{args[0]} {kind}")
    invalidate(context, chat.id)
    if cfg:
        mins = cfg["seconds"] // 60
        human = format_duration(f"{mins // 60}h") if mins % 60 == 0 else format_duration(f"{mins}m")
        text = (f"🧹 Borrado automático: <b>{'solo multimedia' if cfg.get('kind') == 'media' else 'todos los mensajes'}</b> "
                f"tras <b>{human}</b>. Se conserva el mensaje fijado. Cambia con /autodelete tiempo, apaga con /autodelete off.")
    else:
        text = "Borrado automático <b>desactivado</b>. Actívalo con /autodelete 24h (mín. 5 min, máx. 46 h)."
    await msg.reply_text(text, parse_mode=HTML)


def _handlers(app):
    hooks = app.bot_data.setdefault("flush_hooks", [])
    if flush_tracked not in hooks:
        hooks.append(flush_tracked)
    if app.job_queue is not None:
        for old in app.job_queue.get_jobs_by_name("autodelete_sweep"):
            old.schedule_removal()
        app.job_queue.run_repeating(sweep_job, interval=JOB_INTERVAL, first=90, name="autodelete_sweep")
    return [(MessageHandler(filters.ChatType.GROUPS & filters.UpdateType.MESSAGE, on_message), 13)]


MODULE = Module(
    name="autodelete",
    title="Eliminación",
    description="Borra automáticamente los mensajes del grupo pasado un tiempo (de 5 min a 46 h; Telegram no permite borrar mensajes "
                "de 48 h o más), con opción de borrar solo multimedia. Se conserva el mensaje fijado. Solo se guardan el ID y la hora "
                "de cada mensaje, nunca su contenido, y solo mientras esperan su turno. Megu necesita el permiso «Eliminar mensajes». "
                "Los mensajes que Megu envía no se borran. (Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("autodelete", cmd_autodelete, "Activa, consulta o apaga el borrado automático.",
                    "/autodelete [<tiempo> [todo|multimedia] | off]", Permission.CHAT_ADMIN,
                    ("/autodelete", "/autodelete 24h", "/autodelete 6h multimedia", "/autodelete off"), scope="group"),
    ),
)
