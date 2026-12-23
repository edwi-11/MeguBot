"""Desactivados: apagar comandos concretos en un grupo (los administradores siguen pudiendo usarlos).

Nombre del módulo tomado de la Megu original; el comportamiento exacto es INFERIDO.
"""
from __future__ import annotations

import html

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core.disabling import PROTECTED, invalidate_disabled
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.repositories.settings import add_log, get_settings

E = html.escape
HTML = ParseMode.HTML


def _resolve(context, names: list[str]) -> list[str]:
    cmap = context.application.bot_data["registry"].command_map()
    out = []
    for raw in names:
        n = raw.lower().lstrip("/!")
        if n not in cmap:
            raise MeguError(f"No existe el comando «{n}».")
        primary = cmap[n][1].name
        if primary in PROTECTED:
            raise MeguError(f"El comando /{primary} no se puede desactivar.")
        if primary not in out:
            out.append(primary)
    return out


async def cmd_disable(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /disable <comando>… (ejemplo: /disable hug slap)")
    names = _resolve(context, list(context.args))
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cur = list(st.extra.get("disabled_cmds", []))
        cur += [n for n in names if n not in cur]
        st.extra = {**st.extra, "disabled_cmds": cur}
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "disable", ",".join(names))
    invalidate_disabled(context, update.effective_chat.id)
    await update.effective_message.reply_text("🔕 Desactivados para los usuarios: " + ", ".join(f"/{n}" for n in names) +
                                              ". Los administradores pueden seguir usándolos.")


async def cmd_enable(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /enable <comando>… o /enable todo")
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cur = list(st.extra.get("disabled_cmds", []))
        names = list(cur) if context.args[0].lower() in ("todo", "all") else _resolve(context, list(context.args))
        st.extra = {**st.extra, "disabled_cmds": [n for n in cur if n not in names]}
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "enable", ",".join(names))
    invalidate_disabled(context, update.effective_chat.id)
    await update.effective_message.reply_text("🔔 Activados de nuevo: " + (", ".join(f"/{n}" for n in names) or "nada que activar") + ".")


async def cmd_disabled(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        extra = (await get_settings(s, update.effective_chat)).extra
    cur = extra.get("disabled_cmds", [])
    text = ("<b>Comandos desactivados</b>\n" + "\n".join(f"• /{E(n)}" for n in cur)) if cur else "No hay comandos desactivados en este grupo."
    if cur:
        text += f"\n\nBorrar el mensaje al usarlos: {'sí' if extra.get('disabled_del') else 'no'} (/disabledel on|off)"
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_disabledel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    arg = context.args[0].lower() if context.args else ""
    if arg not in ("on", "off"):
        raise MeguError("Uso: /disabledel on|off (borrar el mensaje cuando alguien usa un comando desactivado)")
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.extra = {**st.extra, "disabled_del": arg == "on"}
    invalidate_disabled(context, update.effective_chat.id)
    await update.effective_message.reply_text(f"Borrado del comando desactivado: {'activado' if arg == 'on' else 'desactivado'}.")


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="disable",
    title="Desactivados",
    description="Apaga comandos concretos en un grupo para los usuarios normales (los administradores siguen pudiendo usarlos). "
                "Sirve para evitar spam de comandos como /hug o /anime. Opcionalmente se borra el mensaje del comando. "
                "No se pueden desactivar /start, /help, /about, /settings ni los propios comandos de gestión. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    commands=(
        CommandSpec("disable", cmd_disable, "Desactiva comandos para los usuarios del grupo.", "/disable <comando>…", A,
                    ("/disable hug slap",), scope=G),
        CommandSpec("enable", cmd_enable, "Vuelve a activar comandos (o «todo»).", "/enable <comando>… | todo", A, scope=G),
        CommandSpec("disabled", cmd_disabled, "Lista los comandos desactivados.", "/disabled", A, scope=G),
        CommandSpec("disabledel", cmd_disabledel, "Borrar o no el mensaje cuando alguien usa un comando desactivado.",
                    "/disabledel on|off", A, scope=G),
    ),
)
