"""BL-Stickers: lista negra de stickers (por pack o individuales).

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO.
"""
from __future__ import annotations

import html
import logging
import time

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.repositories.chats import is_module_enabled
from database.repositories.settings import add_log, get_settings
from services.free import is_free
from services.sanction import parse_mode_args, sanction

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
TTL = 60.0
MAX_ENTRIES = 200


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("blsticker_cfg", {}).pop(chat_id, None)


async def _cfg(context, chat) -> dict | None:
    cache = context.application.bot_data.setdefault("blsticker_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "blsticker"):
            value = None
        else:
            raw = (await get_settings(s, chat)).extra.get("bl_stickers") or {}
            value = {"sets": frozenset(raw.get("sets", [])), "ids": frozenset(raw.get("ids", [])),
                     "mode": raw.get("mode", "delete"), "dur": raw.get("dur")} if (raw.get("sets") or raw.get("ids")) else None
    cache[chat.id] = (time.monotonic(), value)
    return value


async def on_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None or msg.sticker is None:
        return
    cfg = await _cfg(context, chat)
    if cfg is None:
        return
    st = msg.sticker
    if not ((st.set_name and st.set_name in cfg["sets"]) or st.file_unique_id in cfg["ids"]):
        return
    if await is_free(context, chat.id, user.id) or await get_permission(update, context) >= Permission.CHAT_ADMIN:
        return
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("blsticker: no pude borrar en %s: %s", chat.id, exc)
        return
    what = f"pack {st.set_name}" if st.set_name in cfg["sets"] else "sticker"
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, chat.id, context.bot.id, user.id, "blsticker", what)
    try:
        note = await sanction(context, chat, user, cfg["mode"], cfg["dur"], "sticker prohibido")
    except TelegramError as exc:
        log.info("blsticker: no pude sancionar en %s: %s", chat.id, exc)
        note = None
    if note:
        await context.bot.send_message(chat.id, note, parse_mode=HTML)
    raise ApplicationHandlerStop


def _target(update, context) -> tuple[str, str]:
    """(tipo, valor): ('set', nombre_pack) o ('id', file_unique_id)."""
    reply = update.effective_message.reply_to_message
    only_one = bool(context.args) and context.args[0].lower() in ("uno", "solo", "single", "id")
    if reply is not None and reply.sticker is not None:
        st = reply.sticker
        if st.set_name and not only_one:
            return "set", st.set_name
        return "id", st.file_unique_id
    if context.args and not only_one:
        return "set", context.args[0].split("/")[-1]
    raise MeguError("Responde a un sticker con /blsticker (bloquea su pack; con «uno», solo ese sticker) o indica el nombre del pack.")


async def _edit(update, context, add: bool) -> None:
    kind, value = _target(update, context)
    key = "sets" if kind == "set" else "ids"
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        raw = dict(st.extra.get("bl_stickers") or {})
        cur = list(raw.get(key, []))
        if add:
            if value in cur:
                raise MeguError("Ya estaba en la lista negra de stickers.")
            if len(cur) >= MAX_ENTRIES:
                raise MeguError(f"Máximo {MAX_ENTRIES} entradas.")
            cur.append(value)
        else:
            if value not in cur:
                raise MeguError("No estaba en la lista negra de stickers.")
            cur.remove(value)
        raw[key] = cur
        st.extra = {**st.extra, "bl_stickers": raw}
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "blsticker_" + ("add" if add else "remove"), f"{kind}:{value}")
    invalidate(context, update.effective_chat.id)
    label = f"pack «{E(value)}»" if kind == "set" else "sticker individual"
    await update.effective_message.reply_text(f"{'🚫 Añadido' if add else '✅ Quitado'}: {label}.", parse_mode=HTML)


async def cmd_blsticker(update, context):
    await _edit(update, context, True)


async def cmd_unblsticker(update, context):
    await _edit(update, context, False)


async def cmd_blstickers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        raw = (await get_settings(s, update.effective_chat)).extra.get("bl_stickers") or {}
    sets, ids = raw.get("sets", []), raw.get("ids", [])
    if not sets and not ids:
        await update.effective_message.reply_text("La lista negra de stickers está vacía.")
        return
    mode = raw.get("mode", "delete") + (f" {raw['dur']}" if raw.get("dur") else "")
    lines = [f"<b>Stickers prohibidos</b> — acción: <b>{E(mode)}</b>"]
    lines += [f"• pack <code>{E(x)}</code>" for x in sets]
    if ids:
        lines.append(f"• {len(ids)} sticker(s) individuales")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_blstickermode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    mode, dur = parse_mode_args(list(context.args))
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.extra = {**st.extra, "bl_stickers": {**(st.extra.get("bl_stickers") or {}), "mode": mode, "dur": dur}}
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(f"Acción ante un sticker prohibido: {mode}" + (f" {dur}" if dur else "") + ".")


def _handlers(app):
    return [(MessageHandler(filters.Sticker.ALL & filters.ChatType.GROUPS & filters.UpdateType.MESSAGES, on_sticker), -3)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="blsticker",
    title="BL-Stickers",
    description="Lista negra de stickers: responde a un sticker con /blsticker para prohibir todo su pack (o «uno» para solo ese "
                "sticker). Los mensajes con stickers prohibidos se borran y opcionalmente se advierte o sanciona. "
                "Administradores y usuarios Libres están exentos. (Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("blsticker", cmd_blsticker, "Prohíbe un pack de stickers (o un sticker concreto).", "/blsticker [uno] | /blsticker <pack>", A,
                    ("responde a un sticker y /blsticker", "responde y /blsticker uno", "/blsticker HotCherry"), scope=G),
        CommandSpec("unblsticker", cmd_unblsticker, "Quita un pack o sticker de la lista negra.", "/unblsticker [uno] | /unblsticker <pack>", A, scope=G),
        CommandSpec("blstickers", cmd_blstickers, "Lista los stickers prohibidos.", "/blstickers", Permission.USER, scope=G),
        CommandSpec("blstickermode", cmd_blstickermode, "Acción ante un sticker prohibido.", "/blstickermode <modo> [duración]", A,
                    ("/blstickermode warn", "/blstickermode tmute 1h"), scope=G),
    ),
)
