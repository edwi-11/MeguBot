"""Notes: notas y mensajes guardados por grupo, recuperables con /get o #nombre."""
from __future__ import annotations

import html
import re

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import Note
from database.repositories import content as repo
from database.repositories.chats import is_module_enabled
from core.connection import dest_chat_id
from helpers.confirm import confirm_keyboard, owner_pressed
from helpers.formatting import render
from helpers.media import Saved, extract_saved, send_saved

E = html.escape
HTML = ParseMode.HTML
NAME_RE = re.compile(r"^[\w-]{1,64}$", re.U)


def _name(raw: str) -> str:
    name = raw.strip().lstrip("#").lower()
    if not NAME_RE.match(name):
        raise MeguError("El nombre de la nota admite letras, números, «_» y «-» (máx. 64).")
    return name


async def _send_note(update, context, name: str, noformat: bool = False) -> bool:
    msg, chat = update.effective_message, update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        row = await repo.get_item(s, Note, "name", chat.id, name)
    if row is None:
        return False
    saved = Saved(row.text, row.content_type, row.file_id, row.buttons or [])
    target = msg.reply_to_message.message_id if msg.reply_to_message else msg.message_id
    if noformat:
        raw = f"[{saved.content_type}] {saved.text or ''}"
        if saved.buttons:
            raw += "\n" + " ".join(f"[{b['text']}]({b['url']})" for r in saved.buttons for b in r)
        await msg.reply_text(raw, parse_mode=None)
        return True
    count = None
    if "{count}" in (saved.text or ""):
        count = await context.bot.get_chat_member_count(chat.id)
    text = render(saved.text or "", update.effective_user, chat, count)
    await send_saved(context.bot, dest_chat_id(update), saved, text, reply_to=target,
                     thread_id=msg.message_thread_id if msg.is_topic_message else None)
    return True


async def cmd_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    parts = context.raw_args.split(None, 1)
    if not parts:
        raise MeguError("Uso: /save nombre contenido (o responde a un mensaje con /save nombre).")
    name = _name(parts[0])
    saved = extract_saved(msg, parts[1] if len(parts) > 1 else "", skip_prefix=parts[0])
    render(saved.text or "", update.effective_user, chat, 0)
    try:
        async with context.application.bot_data["db"].session() as s:
            new = await repo.save_item(s, Note, "name", chat, name, saved, update.effective_user.id, repo.MAX_NOTES)
    except OverflowError as exc:
        raise MeguError(f"Se alcanzó el máximo de {exc.args[0]} notas por grupo.") from None
    await msg.reply_text(f"Nota <code>#{E(name)}</code> {'guardada' if new else 'actualizada'}. "
                         f"Úsala con /get {E(name)} o #{E(name)}.", parse_mode=HTML)


async def cmd_get(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /get nombre [noformat]")
    name = _name(context.args[0])
    noformat = len(context.args) > 1 and context.args[1].lower() == "noformat"
    if not await _send_note(update, context, name, noformat):
        await update.effective_message.reply_text(f"No encuentro la nota «{name}». Mira /notes.")


async def on_hashtag(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if user is None or user.is_bot:
        return
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "notes"):
            return
    name = msg.text.split()[0][1:].lower().rstrip(".,;:!?")
    if NAME_RE.match(name):
        await _send_note(update, context, name)  # si no existe, se ignora en silencio


async def cmd_notes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        rows = await repo.list_items(s, Note, chat.id)
    if not rows:
        await update.effective_message.reply_text("No hay notas guardadas en este grupo.")
        return
    body = "\n".join(f"• <code>#{E(r.name)}</code>" for r in rows)
    await update.effective_message.reply_text(
        f"<b>Notas en {E(chat.title or '')}</b> ({len(rows)}):\n{body}\n\nUsa /get nombre o #nombre.", parse_mode=HTML)


async def cmd_clear(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /clear nombre")
    name = _name(context.args[0])
    async with context.application.bot_data["db"].session() as s:
        ok = await repo.delete_item(s, Note, "name", update.effective_chat.id, name)
    await update.effective_message.reply_text(f"Nota «{name}» eliminada." if ok else f"No existe la nota «{name}».")


async def cmd_clearall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("¿Eliminar TODAS las notas de este grupo? No se puede deshacer.",
                                              reply_markup=confirm_keyboard("clearnotes"))


async def on_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not await owner_pressed(update, context):
        return
    if q.data.endswith(":no"):
        await q.edit_message_text("Cancelado.")
    else:
        async with context.application.bot_data["db"].session() as s:
            n = await repo.delete_all(s, Note, q.message.chat.id)
        await q.edit_message_text(f"Se eliminaron {n} notas.")
    await q.answer()


def _handlers(app):
    return [
        (MessageHandler(filters.Regex(r"^#[\w-]{1,64}") & filters.TEXT & filters.ChatType.GROUPS
                        & filters.UpdateType.MESSAGE, on_hashtag), 7),
        (CallbackQueryHandler(on_confirm, pattern=r"^cf:clearnotes:(yes|no)$"), 0),
    ]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="notes",
    title="Notas",
    description="Notas y mensajes guardados por grupo: texto, Markdown, botones, imágenes, GIF, vídeos, stickers y "
                "notas de voz. Se recuperan con /get nombre o escribiendo #nombre.",
    handlers=_handlers,
    commands=(
        CommandSpec("save", cmd_save, "Guarda una nota (texto o mensaje respondido).", "/save <nombre> <contenido>", A,
                    ("/save reglas No spam.", "responde a una imagen y /save logo"), aliases=("note",), scope=G),
        CommandSpec("get", cmd_get, "Muestra una nota («noformat» enseña el texto sin formato).", "/get <nombre> [noformat]",
                    Permission.USER, ("/get reglas", "#reglas"), scope=G),
        CommandSpec("notes", cmd_notes, "Lista las notas del grupo.", "/notes", Permission.USER, aliases=("saved",), scope=G),
        CommandSpec("clear", cmd_clear, "Elimina una nota.", "/clear <nombre>", A, ("/clear reglas",), scope=G),
        CommandSpec("clearall", cmd_clearall, "Elimina todas las notas (pide confirmación).", "/clearall",
                    Permission.CHAT_OWNER, scope=G, connectable=False),
    ),
)
