"""Registro persistente de usuarios y grupos (y de la presencia de Megu en ellos)."""
from __future__ import annotations

import logging
import time
from collections import Counter

from telegram import Chat, ChatMemberUpdated, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from database.repositories import chats as chats_repo
from database.repositories import stats as stats_repo
from database.repositories import users as users_repo

log = logging.getLogger(__name__)
REFRESH_SECONDS = 600  # no reescribir al mismo usuario/grupo más de una vez cada 10 min si nada cambió
GROUPS = (Chat.GROUP, Chat.SUPERGROUP)
STATS_MESSAGES = "messages_processed"


def _fresh(cache: dict, key, signature) -> bool:
    entry = cache.get(key)
    now = time.monotonic()
    if entry and entry[0] == signature and now - entry[1] < REFRESH_SECONDS:
        return True
    cache[key] = (signature, now)
    return False


async def track_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Se ejecuta en cada mensaje/callback. Escribe en BD solo si hay cambios o caducó la caché."""
    msg, user, chat = update.effective_message, update.effective_user, update.effective_chat
    if msg is None or chat is None:
        return
    bd = context.application.bot_data
    if update.message is not None:  # solo mensajes nuevos cuentan como "procesados"
        bd.setdefault("stats_buffer", Counter())[STATS_MESSAGES] += 1
    cache = bd.setdefault("track_cache", {})
    db = bd["db"]

    # Expulsión/salida detectada vía mensaje de servicio.
    left = msg.left_chat_member
    if left is not None and left.id == context.bot.id and chat.type in GROUPS:
        async with db.session() as s:
            await chats_repo.mark_left(s, chat.id, "left")
        cache.pop(("chat", chat.id), None)
        return

    needs_user = user is not None and not _fresh(
        cache, ("user", user.id), (user.first_name, user.last_name, user.username, user.language_code)
    )
    is_group = chat.type in GROUPS
    needs_chat = is_group and not _fresh(cache, ("chat", chat.id), (chat.title, chat.type, chat.username))
    needs_member = is_group and user is not None and not _fresh(cache, ("member", chat.id, user.id), None)
    if not (needs_user or needs_chat or needs_member):
        return
    async with db.session() as s:
        if needs_user:
            await users_repo.upsert_user(s, user)
        if needs_chat:
            # Si Megu recibe mensajes del grupo, está dentro (un botón antiguo pulsado no lo demuestra).
            await chats_repo.upsert_chat(s, chat, present=True if (update.message or update.edited_message) else None)
        if needs_member and user is not None:
            await chats_repo.upsert_chat(s, chat)  # garantiza la fila padre
            await chats_repo.touch_member(s, chat.id, user.id)


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Megu fue añadida, promovida, expulsada o salió de un grupo."""
    ev: ChatMemberUpdated = update.my_chat_member
    if ev is None or ev.chat.type not in GROUPS:
        return
    new = ev.new_chat_member.status
    db = context.application.bot_data["db"]
    cache = context.application.bot_data.setdefault("track_cache", {})
    async with db.session() as s:
        if new in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.RESTRICTED):
            if new == ChatMemberStatus.RESTRICTED and not getattr(ev.new_chat_member, "is_member", True):
                await chats_repo.upsert_chat(s, ev.chat)
                await chats_repo.mark_left(s, ev.chat.id, "left")
            else:
                await chats_repo.upsert_chat(s, ev.chat, present=True)
                log.info("Megu presente en %s (%s)", ev.chat.title, ev.chat.id)
        elif new in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
            await chats_repo.upsert_chat(s, ev.chat)
            await chats_repo.mark_left(s, ev.chat.id, "kicked" if new == ChatMemberStatus.BANNED else "left")
            log.info("Megu ya no está en %s (%s): %s", ev.chat.title, ev.chat.id, new)
    cache.pop(("chat", ev.chat.id), None)
    from core.permissions import invalidate_admin_cache

    invalidate_admin_cache(context, ev.chat.id)


async def on_migrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if msg is None:
        return
    old_id = msg.chat.id if msg.migrate_to_chat_id else msg.migrate_from_chat_id
    new_id = msg.migrate_to_chat_id or msg.chat.id
    if not old_id or not new_id or old_id == new_id:
        return
    db = context.application.bot_data["db"]
    async with db.session() as s:
        await chats_repo.migrate_chat(s, old_id, new_id)
    context.application.bot_data.setdefault("track_cache", {}).clear()


async def flush_stats(context_or_app) -> None:
    """Vuelca los contadores en memoria a la BD (periódico y al apagar)."""
    app = getattr(context_or_app, "application", context_or_app)
    try:
        for hook in list(app.bot_data.get("flush_hooks", ())):  # otros módulos con contadores en memoria
            await hook(app)
    except Exception:
        log.exception("Fallo al volcar contadores de un módulo")
    buf: Counter = app.bot_data.get("stats_buffer")
    if not buf:
        return
    pending = dict(buf)
    buf.clear()
    try:
        async with app.bot_data["db"].session() as s:
            for key, n in pending.items():
                await stats_repo.add_to_counter(s, key, n)
    except Exception:
        for k, n in pending.items():  # no perder los datos si falla la BD
            buf[k] += n
        raise
