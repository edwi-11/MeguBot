"""Anti-Flood: acción automática cuando un usuario envía N mensajes consecutivos."""
from __future__ import annotations

import html
import logging
import time

from telegram import Chat, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.repositories.chats import is_module_enabled
from database.repositories.settings import add_log, get_settings
from helpers.duration import format_duration, parse_duration, until_date
from helpers.moderation import ACTIONS, apply_action
from helpers.targets import mention_user

log = logging.getLogger(__name__)
E = html.escape
MIN_LIMIT = 3
CFG_TTL = 60  # segundos de caché de la configuración (se invalida al cambiarla)
HTML = "HTML"


def _state(context) -> dict:
    return context.application.bot_data.setdefault("flood_state", {})  # chat_id -> [user_id, count]


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("flood_cfg", {}).pop(chat_id, None)


async def _config(context, chat) -> tuple[int, str, str | None]:
    cache = context.application.bot_data.setdefault("flood_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < CFG_TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "antiflood"):
            value = (0, "mute", None)
        else:
            st = await get_settings(s, chat)
            value = (st.flood_limit, st.flood_mode, st.flood_duration)
    cache[chat.id] = (time.monotonic(), value)
    return value


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.message, update.effective_chat, update.effective_user
    if msg is None or user is None or chat is None or user.is_bot:
        return
    if msg.sender_chat is not None:  # canales / administradores anónimos
        return
    limit, mode, dur = await _config(context, chat)
    if limit <= 0:
        _state(context).pop(chat.id, None)
        return
    st = _state(context)
    cur = st.get(chat.id)
    if cur is None or cur[0] != user.id:
        st[chat.id] = [user.id, 1]
        return
    cur[1] += 1
    if cur[1] < limit:
        return
    st.pop(chat.id, None)
    # Solo ahora (al alcanzar el límite) se comprueba si el usuario está exento.
    from services.free import is_free

    if await is_free(context, chat.id, user.id) or await get_permission(update, context) >= Permission.CHAT_ADMIN:
        return
    until = until_date(dur) if mode in ("tban", "tmute") and dur else None
    try:
        await apply_action(context.bot, chat.id, user.id, mode, until)
    except TelegramError as exc:
        log.info("anti-flood: no pude aplicar %s en %s: %s", mode, chat.id, exc)
        await msg.reply_text("Detecté flood, pero no tengo permisos para sancionar. Dame permiso de restringir usuarios.")
        return
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, chat.id, context.bot.id, user.id, f"flood_{mode}", f"limit={limit}")
    verbs = {"ban": "bloqueado", "kick": "expulsado", "mute": "silenciado", "tban": "bloqueado", "tmute": "silenciado"}
    text = f"🌊 {mention_user(user)} fue {verbs[mode]}" + (f" durante {format_duration(dur)}" if until else "") \
        + f" por enviar {limit} mensajes seguidos."
    await context.bot.send_message(chat.id, text, parse_mode=HTML)


async def cmd_flood(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, chat)
        limit, mode, dur = st.flood_limit, st.flood_mode, st.flood_duration
    if limit <= 0:
        text = "El control de flood está <b>desactivado</b>. Actívalo con <code>/setflood 5</code>."
    else:
        extra = f" ({format_duration(dur)})" if mode in ("tban", "tmute") and dur else ""
        text = (f"Límite: <b>{limit}</b> mensajes seguidos.\nAcción: <b>{mode}</b>{extra}.\n"
                "Los administradores están exentos.")
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_setflood(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /setflood N (mínimo 3) o /setflood off")
    arg = context.args[0].lower()
    if arg in ("off", "no", "0", "false"):
        limit = 0
    elif arg.isdigit():
        limit = int(arg)
        if limit < MIN_LIMIT:
            raise MeguError(f"El mínimo es {MIN_LIMIT} mensajes (o «off» para desactivar).")
        if limit > 100:
            raise MeguError("El máximo es 100 mensajes.")
    else:
        raise MeguError("Uso: /setflood N (mínimo 3) o /setflood off")
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.flood_limit = limit
    invalidate(context, update.effective_chat.id)
    _state(context).pop(update.effective_chat.id, None)
    await update.effective_message.reply_text(
        "Control de flood desactivado." if limit == 0 else f"Control de flood activado: {limit} mensajes seguidos.")


async def cmd_setfloodmode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or context.args[0].lower() not in ACTIONS:
        raise MeguError("Uso: /setfloodmode <ban|kick|mute|tban|tmute> [duración]. Ej: /setfloodmode tmute 1h")
    mode = context.args[0].lower()
    dur = None
    if mode in ("tban", "tmute"):
        if len(context.args) < 2:
            raise MeguError(f"{mode} necesita una duración: 5m, 6h, 3d o 1w.")
        parse_duration(context.args[1])  # valida
        dur = context.args[1].lower()
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.flood_mode, st.flood_duration = mode, dur
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(
        f"Acción anti-flood: {mode}" + (f" ({format_duration(dur)})." if dur else "."))


def _handlers(app):
    return [(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND & filters.UpdateType.MESSAGE, on_message,
                            block=True), 5)]


A = Permission.CHAT_ADMIN
MODULE = Module(
    name="antiflood",
    title="Anti-Flood",
    description="Sanciona automáticamente a quien envía demasiados mensajes seguidos. Ignora a otros bots y "
                "exime a administradores y administradores globales.",
    handlers=_handlers,
    commands=(
        CommandSpec("flood", cmd_flood, "Muestra la configuración anti-flood.", "/flood", Permission.USER, scope="group"),
        CommandSpec("setflood", cmd_setflood, "Fija cuántos mensajes seguidos activan la acción (0/off desactiva).",
                    "/setflood N | off", A, ("/setflood 7", "/setflood off"), scope="group"),
        CommandSpec("setfloodmode", cmd_setfloodmode, "Elige la acción: ban, kick, mute, tban o tmute (con duración).",
                    "/setfloodmode <modo> [duración]", A, ("/setfloodmode mute", "/setfloodmode tban 3d"), scope="group"),
    ),
)
