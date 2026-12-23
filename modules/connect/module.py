"""Conexiones: administrar un grupo desde tu chat privado con Megu.

Una vez conectado, los comandos de grupo que escribas en privado se ejecutan sobre ese grupo (los permisos se siguen
comprobando en Telegram en cada comando) y las respuestas llegan a tu privado. Con IDs o @usuario puedes señalar
a las personas (en privado no se puede «responder» a sus mensajes).

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO.
"""
from __future__ import annotations

import html

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, ContextTypes

from core.connection import get_connected_row
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, is_sudo
from database.models import Chat, ChatMember, Connection
from database.repositories.users import upsert_user
from modules.settings.module import is_admin_of

E = html.escape
HTML = ParseMode.HTML
MAX_LISTED = 25


async def _connect(context, user, chat_row: Chat) -> None:
    async with context.application.bot_data["db"].session() as s:
        await upsert_user(s, user)
        conn = await s.get(Connection, user.id)
        if conn is None:
            s.add(Connection(user_id=user.id, chat_id=chat_row.id))
        else:
            conn.chat_id = chat_row.id


async def _find_chat(context, ref: str) -> Chat:
    async with context.application.bot_data["db"].session() as s:
        if ref.lstrip("-").isdigit():
            row = await s.get(Chat, int(ref))
        else:
            from sqlalchemy import func

            row = (await s.execute(select(Chat).where(func.lower(Chat.username) == ref.lstrip("@").lower()))).scalars().first()
    if row is None or not row.is_present:
        raise MeguError("No conozco ese grupo o ya no estoy en él.")
    return row


async def cmd_connect(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg, user = update.effective_chat, update.effective_message, update.effective_user
    if chat.type != "private":  # en el grupo: conecta al usuario con ESTE grupo
        if not await is_admin_of(context, chat.id, user.id):
            raise MeguError("Solo los administradores pueden conectarse a este grupo.")
        async with context.application.bot_data["db"].session() as s:
            row = await s.get(Chat, chat.id)
        if row is None:
            raise MeguError("Aún no tengo registrado este grupo; escribe algo y vuelve a intentarlo.")
        await _connect(context, user, row)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("💬 Abrir mi chat privado", url=f"https://t.me/{context.bot.username}")]])
        await msg.reply_text("🔗 Conectado. Ahora puedes administrar este grupo desde mi chat privado.", reply_markup=kb)
        return
    if context.args:
        row = await _find_chat(context, context.args[0])
        if not await is_admin_of(context, row.id, user.id):
            raise MeguError("Solo los administradores de ese grupo pueden conectarse a él.")
        await _connect(context, user, row)
        await msg.reply_text(f"🔗 Conectado a <b>{E(row.title or str(row.id))}</b>. Tus comandos de grupo se aplicarán allí. "
                             "Usa /disconnect para salir.", parse_mode=HTML)
        return
    cfg = context.application.bot_data["config"]
    async with context.application.bot_data["db"].session() as s:
        q = select(Chat.id, Chat.title).where(Chat.is_present.is_(True))
        if not is_sudo(cfg, user.id):
            q = q.join(ChatMember, ChatMember.chat_id == Chat.id).where(ChatMember.user_id == user.id)
        candidates = (await s.execute(q.order_by(Chat.title).limit(60))).all()
    mine = [(c, t) for c, t in candidates if await is_admin_of(context, c, user.id)][:MAX_LISTED]
    if not mine:
        await msg.reply_text("No encuentro grupos donde seas administrador y yo te haya visto. Escribe /connect dentro del grupo "
                             "o usa /connect <ID del grupo>.")
        return
    rows = [[InlineKeyboardButton(f"🔗 {t or c}", callback_data=f"cn:{c}")] for c, t in mine]
    await msg.reply_text("<b>¿A qué grupo te conectas?</b>", parse_mode=HTML, reply_markup=InlineKeyboardMarkup(rows))


async def on_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    chat_id = int(q.data.split(":")[1])
    if not await is_admin_of(context, chat_id, q.from_user.id):   # comprobación real en cada pulsación
        await q.answer("Solo los administradores de ese grupo pueden conectarse.", show_alert=True)
        return
    try:
        row = await _find_chat(context, str(chat_id))
    except MeguError as exc:
        await q.answer(str(exc), show_alert=True)
        return
    await _connect(context, q.from_user, row)
    await q.edit_message_text(f"🔗 Conectado a <b>{E(row.title or str(row.id))}</b>. Usa /disconnect para salir.", parse_mode=HTML)
    await q.answer()


async def cmd_disconnect(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        conn = await s.get(Connection, update.effective_user.id)
        if conn is None:
            raise MeguError("No estás conectado a ningún grupo.")
        await s.delete(conn)
    await update.effective_message.reply_text("Desconectado.")


async def cmd_connection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    row = await get_connected_row(context, update.effective_user.id)
    await update.effective_message.reply_text(
        f"Estás conectado a <b>{E(row.title or str(row.id))}</b> (<code>{row.id}</code>)." if row else
        "No estás conectado a ningún grupo. Usa /connect.", parse_mode=HTML)


def _handlers(app):
    return [(CallbackQueryHandler(on_pick, pattern=r"^cn:-?\d+$"), 0)]


U = Permission.USER
MODULE = Module(
    name="connect",
    title="Conexiones",
    description="Administra un grupo desde tu chat privado con Megu: conéctate con /connect y tus comandos de grupo "
                "(/addblacklist, /setrules, /free, /block, /settrigger…) se aplicarán allí; las respuestas llegan a tu privado. "
                "Los permisos se comprueban en Telegram en cada comando. Para señalar personas usa su ID o @usuario. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    can_disable=False,
    handlers=_handlers,
    commands=(
        CommandSpec("connect", cmd_connect, "Te conecta a un grupo para administrarlo desde el privado.", "/connect [ID o @grupo]", U,
                    ("/connect (en el grupo)", "/connect -1001234567890 (en privado)")),
        CommandSpec("disconnect", cmd_disconnect, "Termina tu conexión.", "/disconnect", U, scope="private"),
        CommandSpec("connection", cmd_connection, "Muestra a qué grupo estás conectado.", "/connection", U, scope="private"),
    ),
)
