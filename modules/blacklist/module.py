"""Blacklist: palabras y frases prohibidas por grupo."""
from __future__ import annotations

import html
import logging
import time

from sqlalchemy import delete
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.models import Blacklist
from database.repositories import content as repo
from database.repositories.chats import is_module_enabled, upsert_chat
from database.repositories.settings import add_log, get_settings
from helpers.duration import format_duration, parse_duration, until_date
from helpers.moderation import apply_action
from helpers.targets import mention_user
from helpers.text import compile_terms, parse_terms

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
CACHE_TTL = 60.0
MODES = ("delete", "warn", "ban", "kick", "mute", "tban", "tmute")


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("blacklist_cache", {}).pop(chat_id, None)


async def _load(context, chat):
    cache = context.application.bot_data.setdefault("blacklist_cache", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1], hit[2], hit[3]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "blacklist"):
            value = (None, "delete", None)
        else:
            terms = await repo.blacklist_terms(s, chat.id)
            st = await get_settings(s, chat)
            value = (compile_terms(terms), st.extra.get("bl_mode", "delete"), st.extra.get("bl_duration"))
    cache[chat.id] = (time.monotonic(), *value)
    return value


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or msg.sender_chat is not None:
        return
    text = msg.text or msg.caption
    if not text:
        return
    pattern, mode, dur = await _load(context, chat)
    if pattern is None or not pattern.search(text):
        return
    from services.free import is_free

    if await is_free(context, chat.id, user.id) or await get_permission(update, context) >= Permission.CHAT_ADMIN:
        return  # administradores y usuarios libres exentos
    hit = pattern.search(text).group(0).lower()
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("blacklist: no pude borrar en %s: %s", chat.id, exc)
        return
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, chat.id, context.bot.id, user.id, "blacklist_delete", hit)
    note = None
    try:
        if mode == "warn":
            from services.warns import add_warning
            from modules.warnings.module import warn_text

            res = await add_warning(context, chat, user.id, context.bot.id, f"Palabra prohibida: {hit}")
            note = warn_text(mention_user(user), res, f"palabra prohibida «{E(hit)}»")
        elif mode != "delete":
            until = until_date(dur) if mode in ("tban", "tmute") and dur else None
            await apply_action(context.bot, chat.id, user.id, mode, until)
            note = f"🚫 {mention_user(user)}: palabra prohibida, acción aplicada ({mode})."
    except TelegramError as exc:
        log.info("blacklist: acción %s fallida: %s", mode, exc)
    if note:
        await context.bot.send_message(chat.id, note, parse_mode=HTML)
    raise ApplicationHandlerStop  # no procesar triggers/notas de un mensaje borrado


async def cmd_blacklist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        terms = await repo.blacklist_terms(s, chat.id)
        st = await get_settings(s, chat)
        mode, dur = st.extra.get("bl_mode", "delete"), st.extra.get("bl_duration")
    if not terms:
        await update.effective_message.reply_text("La blacklist de este grupo está vacía.")
        return
    body = "\n".join(f"• <code>{E(t)}</code>" for t in terms)
    extra = f" ({format_duration(dur)})" if dur else ""
    await update.effective_message.reply_text(
        f"<b>Blacklist</b> ({len(terms)}) — acción: <b>{mode}</b>{extra}\n{body}", parse_mode=HTML)


async def cmd_addblacklist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    terms = parse_terms(context.raw_args)
    if not terms:
        raise MeguError('Uso: /addblacklist palabra "una frase" otra')
    added = []
    async with context.application.bot_data["db"].session() as s:
        await upsert_chat(s, update.effective_chat)
        have = set(await repo.blacklist_terms(s, update.effective_chat.id))
        for t in terms:
            if t not in have:
                s.add(Blacklist(chat_id=update.effective_chat.id, trigger=t, created_by=update.effective_user.id))
                added.append(t)
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "addblacklist", ", ".join(added) or None)
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(
        f"Añadidas a la blacklist: {', '.join(E(t) for t in added)}." if added else "Todas esas ya estaban en la blacklist.",
        parse_mode=HTML)


async def cmd_unblacklist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    terms = parse_terms(context.raw_args)
    if not terms:
        raise MeguError('Uso: /unblacklist palabra "una frase"')
    removed = 0
    async with context.application.bot_data["db"].session() as s:
        for t in terms:
            removed += (await s.execute(delete(Blacklist).where(
                Blacklist.chat_id == update.effective_chat.id, Blacklist.trigger == t))).rowcount
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "unblacklist", ", ".join(terms))
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(f"Eliminadas de la blacklist: {removed}.")


async def cmd_blacklistmode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or context.args[0].lower() not in MODES:
        raise MeguError("Uso: /blacklistmode <delete|warn|ban|kick|mute|tban|tmute> [duración]")
    mode = context.args[0].lower()
    dur = None
    if mode in ("tban", "tmute"):
        if len(context.args) < 2:
            raise MeguError(f"{mode} necesita una duración: 5m, 6h, 3d o 1w.")
        parse_duration(context.args[1])
        dur = context.args[1].lower()
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.extra = {**st.extra, "bl_mode": mode, "bl_duration": dur}
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(f"Al detectar una palabra prohibida: borrar el mensaje y {mode}."
                                              if mode != "delete" else "Al detectar una palabra prohibida: solo borrar el mensaje.")


def _handlers(app):
    return [(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND & filters.ChatType.GROUPS
                            & filters.UpdateType.MESSAGES, on_message), 3)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="blacklist",
    title="Lista Negra",
    description="Palabras y frases prohibidas. El mensaje se borra (también si se edita) y opcionalmente se advierte "
                "o sanciona al autor. Los administradores están exentos y cada acción queda registrada.",
    handlers=_handlers,
    commands=(
        CommandSpec("blacklist", cmd_blacklist, "Lista las palabras prohibidas y la acción configurada.", "/blacklist",
                    Permission.USER, scope=G),
        CommandSpec("addblacklist", cmd_addblacklist, "Añade palabras o frases (entre comillas) a la blacklist.",
                    '/addblacklist palabra "frase completa" ...', A, ('/addblacklist spam "compra ya"',), scope=G),
        CommandSpec("unblacklist", cmd_unblacklist, "Quita palabras o frases de la blacklist.",
                    '/unblacklist palabra "frase completa" ...', A, ("/unblacklist spam",), aliases=("rmblacklist",), scope=G),
        CommandSpec("blacklistmode", cmd_blacklistmode, "Acción ante una coincidencia: delete, warn, ban, kick, mute, tban, tmute.",
                    "/blacklistmode <modo> [duración]", A, ("/blacklistmode warn", "/blacklistmode tmute 1h"), scope=G),
    ),
)
