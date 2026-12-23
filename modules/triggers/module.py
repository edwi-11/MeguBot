"""Triggers: respuestas automáticas a palabras clave o frases (texto, multimedia, botones y variables)."""
from __future__ import annotations

import html
import time

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import Trigger
from database.repositories import content as repo
from helpers.confirm import confirm_keyboard, owner_pressed
from helpers.formatting import render
from helpers.media import Saved, extract_saved, send_saved
from helpers.text import compile_terms, split_keyword

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 5.0     # segundos mínimos entre respuestas del mismo trigger en un grupo (anti-spam)
CACHE_TTL = 60.0


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("trigger_cache", {}).pop(chat_id, None)


async def _load(context, chat_id: int):
    cache = context.application.bot_data.setdefault("trigger_cache", {})
    hit = cache.get(chat_id)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1], hit[2]
    from database.repositories.chats import is_module_enabled

    async with context.application.bot_data["db"].session() as s:
        enabled = await is_module_enabled(s, chat_id, "triggers")
        rows = await repo.list_items(s, Trigger, chat_id) if enabled else []
    data = {r.keyword: Saved(r.text, r.content_type, r.file_id, r.buttons or []) for r in rows}
    pattern = compile_terms(data)
    cache[chat_id] = (time.monotonic(), pattern, data)
    return pattern, data


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None:
        return  # nunca responder a bots (evita bucles) ni a mensajes de canales
    text = msg.text or msg.caption
    if not text:
        return
    pattern, data = await _load(context, chat.id)
    if pattern is None:
        return
    # Un solo trigger por mensaje: el de la frase más larga que coincida.
    hits = {" ".join(m.group(0).lower().split()) for m in pattern.finditer(text)}
    hits = {h for h in hits if h in data}
    if not hits:
        return
    key = max(hits, key=len)
    cd = context.application.bot_data.setdefault("trigger_cd", {})
    now = time.monotonic()
    if now - cd.get((chat.id, key), -1e9) < COOLDOWN:
        return
    cd[(chat.id, key)] = now
    saved = data[key]
    count = None
    if "{count}" in (saved.text or ""):
        try:
            count = await context.bot.get_chat_member_count(chat.id)
        except Exception:
            count = None
    out = render(saved.text or "", user, chat, count)
    target = msg.reply_to_message.message_id if msg.reply_to_message else msg.message_id
    await send_saved(context.bot, chat.id, saved, out, reply_to=target,
                     thread_id=msg.message_thread_id if msg.is_topic_message else None)


async def cmd_settrigger(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    key, rest, consumed = split_keyword(context.raw_args)
    saved = extract_saved(msg, rest, skip_prefix=consumed)
    render(saved.text or "", update.effective_user, chat, 0)
    try:
        async with context.application.bot_data["db"].session() as s:
            new = await repo.save_item(s, Trigger, "keyword", chat, key, saved, update.effective_user.id, repo.MAX_TRIGGERS)
    except OverflowError as exc:
        raise MeguError(f"Se alcanzó el máximo de {exc.args[0]} triggers por grupo.") from None
    invalidate(context, chat.id)
    await msg.reply_text(f"Trigger «{E(key)}» {'creado' if new else 'actualizado'} ({saved.content_type}).", parse_mode=HTML)


async def cmd_triggers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        rows = await repo.list_items(s, Trigger, chat.id)
    if not rows:
        await update.effective_message.reply_text("No hay triggers en este grupo.")
        return
    body = "\n".join(f"• <code>{E(r.keyword)}</code>" for r in rows)
    await update.effective_message.reply_text(f"<b>Triggers en {E(chat.title or '')}</b> ({len(rows)}):\n{body}", parse_mode=HTML)


async def cmd_deltrigger(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key, _, _ = split_keyword(context.raw_args)
    async with context.application.bot_data["db"].session() as s:
        ok = await repo.delete_item(s, Trigger, "keyword", update.effective_chat.id, key)
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(
        f"Trigger «{E(key)}» eliminado." if ok else f"No existe el trigger «{E(key)}».", parse_mode=HTML)


async def cmd_rmalltriggers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("¿Eliminar TODOS los triggers de este grupo? No se puede deshacer.",
                                              reply_markup=confirm_keyboard("rmtriggers"))


async def on_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await owner_pressed(update, context):
        return
    if q.data.endswith(":no"):
        await q.edit_message_text("Cancelado.")
    else:
        async with context.application.bot_data["db"].session() as s:
            n = await repo.delete_all(s, Trigger, q.message.chat.id)
        invalidate(context, q.message.chat.id)
        await q.edit_message_text(f"Se eliminaron {n} triggers.")
    await q.answer()


def _handlers(app):
    return [
        (MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND & filters.ChatType.GROUPS
                        & filters.UpdateType.MESSAGE, on_text), 6),
        (CallbackQueryHandler(on_confirm, pattern=r"^cf:rmtriggers:(yes|no)$"), 0),
    ]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="triggers",
    title="Triggers",
    description="Respuestas automáticas a palabras o frases. Soportan Markdown, botones, variables y cualquier "
                "multimedia (imagen, GIF, vídeo, sticker, nota de voz). Máx. 1 respuesta por mensaje y pausa de "
                "5 s por trigger para evitar spam; nunca responden a bots.",
    handlers=_handlers,
    commands=(
        CommandSpec("triggers", cmd_triggers, "Lista los triggers activos del grupo.", "/triggers", Permission.USER, scope=G),
        CommandSpec("settrigger", cmd_settrigger, "Crea o actualiza un trigger (texto o multimedia respondida).",
                    '/settrigger <palabra | "frase"> <respuesta>', A,
                    ('/settrigger "Hola Megu" ¡Hola {first}! ¿Cómo estás?', "responde a un GIF y /settrigger risa"), scope=G),
        CommandSpec("deltrigger", cmd_deltrigger, "Elimina un trigger.", '/deltrigger <palabra | "frase">', A,
                    ('/deltrigger "Hola Megu"',), scope=G),
        CommandSpec("rmalltriggers", cmd_rmalltriggers, "Elimina todos los triggers (pide confirmación).",
                    "/rmalltriggers", Permission.CHAT_OWNER, scope=G, connectable=False),
    ),
)
