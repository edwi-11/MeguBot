"""Cleaner: borra automáticamente los mensajes de comandos para mantener limpio el grupo.

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO (equivale a «clean command» y «clean bluetext»).
"""
from __future__ import annotations

import html
import logging
import time

from telegram import Update
from telegram.error import TelegramError
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, MessageHandler, filters

from core.command_handler import parse_command
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.repositories.chats import is_module_enabled
from database.repositories.settings import add_log, get_settings

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
TTL = 60.0


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("cleaner_cfg", {}).pop(chat_id, None)


async def _cfg(context, chat) -> tuple[bool, bool, frozenset[str]]:
    cache = context.application.bot_data.setdefault("cleaner_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "cleaner"):
            value = (False, False, frozenset())
        else:
            x = (await get_settings(s, chat)).extra
            value = (bool(x.get("clean_cmds")), bool(x.get("clean_blue")), frozenset(x.get("clean_ignore", [])))
    cache[chat.id] = (time.monotonic(), value)
    return value


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot:
        return
    parsed = parse_command(msg.text, context.bot.username)
    if parsed is None:
        return
    clean_cmds, clean_blue, ignore = await _cfg(context, chat)
    if not (clean_cmds or clean_blue):
        return
    known = parsed.name in context.application.bot_data["registry"].command_map()
    if known:
        if not clean_cmds:
            return
    else:
        # «Texto azul»: solo `/algo` desconocido; los administradores y la lista de ignorados quedan exentos
        # (puede ser el comando de otro bot del grupo).
        if not clean_blue or parsed.prefix != "/" or parsed.name in ignore:
            return
        if await get_permission(update, context) >= Permission.CHAT_ADMIN:
            return
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("cleaner: no pude borrar en %s: %s", chat.id, exc)


def _flag(arg: str) -> bool:
    a = arg.lower()
    if a in ("on", "si", "sí", "yes", "1"):
        return True
    if a in ("off", "no", "0"):
        return False
    raise MeguError("Usa «on» u «off».")


def _toggle(key: str, label: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        async with context.application.bot_data["db"].session() as s:
            st = await get_settings(s, update.effective_chat)
            if not context.args:
                await update.effective_message.reply_text(f"{label}: {'activado' if st.extra.get(key) else 'desactivado'}.")
                return
            on = _flag(context.args[0])
            st.extra = {**st.extra, key: on}
            await add_log(s, update.effective_chat.id, update.effective_user.id, None, "cleaner", f"{key}={'on' if on else 'off'}")
        invalidate(context, update.effective_chat.id)
        await update.effective_message.reply_text(f"{label}: {'activado' if on else 'desactivado'}.")

    return cmd


async def _edit_ignore(update, context, add: bool) -> None:
    names = [a.lower().lstrip("/!") for a in context.args]
    if not names:
        raise MeguError("Indica uno o más comandos, por ejemplo /cleanignore rank, p. ej. /cleanignore rank")
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cur = list(st.extra.get("clean_ignore", []))
        cur = cur + [n for n in names if n not in cur] if add else [n for n in cur if n not in names]
        st.extra = {**st.extra, "clean_ignore": cur}
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text("Comandos ignorados por la limpieza de texto azul: " + (", ".join(f"/{c}" for c in cur) or "ninguno") + ".")


async def cmd_cleanignore(update, context):
    await _edit_ignore(update, context, True)


async def cmd_cleanunignore(update, context):
    await _edit_ignore(update, context, False)


async def cmd_cleaner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    clean_cmds, clean_blue, ignore = await _cfg(context, update.effective_chat)
    await update.effective_message.reply_text(
        "<b>Cleaner</b>\n"
        f"Borrar comandos conocidos: <b>{'sí' if clean_cmds else 'no'}</b> (/cleancommands)\n"
        f"Borrar texto azul (comandos desconocidos): <b>{'sí' if clean_blue else 'no'}</b> (/cleanbluetext)\n"
        f"Ignorados: {E(', '.join('/' + i for i in sorted(ignore))) or 'ninguno'}\n"
        "Para los mensajes de servicio usa /cleanservice.", parse_mode=HTML)


def _handlers(app):
    return [(MessageHandler(filters.TEXT & filters.ChatType.GROUPS & filters.UpdateType.MESSAGE, on_text), 15)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="cleaner",
    title="Cleaner",
    description="Mantiene limpio el grupo: /cleancommands borra los mensajes de comandos de Megu después de ejecutarlos y "
                "/cleanbluetext borra comandos desconocidos («texto azul») de usuarios no administradores, salvo los de la lista "
                "de ignorados (por si hay otros bots). Para los mensajes de servicio existe /cleanservice. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("cleaner", cmd_cleaner, "Estado de la limpieza automática.", "/cleaner", A, scope=G),
        CommandSpec("cleancommands", _toggle("clean_cmds", "Borrar comandos"), "Borra los comandos de Megu tras ejecutarlos.",
                    "/cleancommands [on|off]", A, ("/cleancommands on",), scope=G),
        CommandSpec("cleanbluetext", _toggle("clean_blue", "Borrar texto azul"), "Borra comandos desconocidos de usuarios.",
                    "/cleanbluetext [on|off]", A, ("/cleanbluetext on",), scope=G),
        CommandSpec("cleanignore", cmd_cleanignore, "Excluye comandos de la limpieza de texto azul.", "/cleanignore <comando>…", A,
                    ("/cleanignore rank",), scope=G),
        CommandSpec("cleanunignore", cmd_cleanunignore, "Quita comandos de la lista de ignorados.", "/cleanunignore <comando>…", A, scope=G),
    ),
)
