"""Rules: reglas independientes por grupo."""
from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.repositories import content as repo
from core.connection import dest_chat_id
from helpers.media import Saved, extract_saved, send_saved


async def send_rules(context, dest_chat_id: int, group_id: int, reply_to: int | None = None) -> bool:
    """Envía las reglas del grupo `group_id` a `dest_chat_id` (también usado por el deep-link /start rules_<id>)."""
    async with context.application.bot_data["db"].session() as s:
        from database.repositories.chats import is_module_enabled

        if not await is_module_enabled(s, group_id, "rules"):
            return False
        row = await repo.get_rules(s, group_id)
    if row is None:
        return False
    await send_saved(context.bot, dest_chat_id, Saved(row.text, "text", None, row.buttons or []), row.text, reply_to=reply_to)
    return True


async def cmd_rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    if not await send_rules(context, dest_chat_id(update), chat.id, msg.message_id):
        await msg.reply_text("Este grupo aún no tiene reglas. Los administradores pueden crearlas con /setrules.")


async def cmd_setrules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    saved = extract_saved(msg, context.raw_args)
    if saved.content_type != "text":
        raise MeguError("Las reglas solo admiten texto (con formato, enlaces y botones).")
    async with context.application.bot_data["db"].session() as s:
        await repo.set_rules(s, chat, saved.text, saved.buttons, update.effective_user.id)
    await msg.reply_text("Reglas guardadas. Se muestran con /rules.")


async def cmd_clearrules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        ok = await repo.clear_rules(s, update.effective_chat.id)
    await update.effective_message.reply_text("Reglas eliminadas." if ok else "Este grupo no tenía reglas.")


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="rules",
    title="Reglas",
    description="Reglas del grupo con Markdown, enlaces y botones. Cada grupo tiene las suyas; solo los "
                "administradores pueden cambiarlas. También se abren por privado con el enlace "
                "t.me/<bot>?start=rules_<id del grupo>.",
    commands=(
        CommandSpec("rules", cmd_rules, "Muestra las reglas del grupo.", "/rules", Permission.USER, scope=G),
        CommandSpec("setrules", cmd_setrules, "Define las reglas (texto o mensaje respondido).", "/setrules <texto>", A,
                    ("/setrules 1. Respeto\n2. Sin spam\n[Canal](buttonurl://t.me/micanal)",), scope=G),
        CommandSpec("clearrules", cmd_clearrules, "Elimina las reglas.", "/clearrules", A, scope=G),
    ),
)
