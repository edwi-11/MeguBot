"""Libres: usuarios de confianza exentos de las restricciones automáticas del grupo.

Un usuario libre no es sancionado por Anti-Flood, Lista Negra ni Bloqueos. Las sanciones manuales (/ban, /warn…) siguen funcionando.
"""
from __future__ import annotations

import html

from sqlalchemy import delete, select
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import FreeUser, User
from database.repositories.chats import upsert_chat
from database.repositories.settings import add_log
from helpers.targets import resolve_target
from services.free import free_ids, invalidate_free

E = html.escape
HTML = ParseMode.HTML
MAX_FREE = 200


async def cmd_free(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, me = update.effective_chat, update.effective_user
    target, _ = await resolve_target(update, context)
    if target.id == context.bot.id:
        raise MeguError("Yo ya no tengo restricciones. 😉")
    async with context.application.bot_data["db"].session() as s:
        await upsert_chat(s, chat)
        have = set((await s.execute(select(FreeUser.user_id).where(FreeUser.chat_id == chat.id))).scalars())
        if target.id in have:
            raise MeguError("Esa persona ya es libre en este grupo.")
        if len(have) >= MAX_FREE:
            raise MeguError(f"Se alcanzó el máximo de {MAX_FREE} usuarios libres por grupo.")
        s.add(FreeUser(chat_id=chat.id, user_id=target.id, created_by=me.id))
        await add_log(s, chat.id, me.id, target.id, "free")
    invalidate_free(context, chat.id)
    await update.effective_message.reply_text(
        f"🕊 {target.mention} ahora es <b>libre</b>: no se le aplicarán anti-flood, lista negra ni bloqueos.", parse_mode=HTML)


async def cmd_unfree(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, me = update.effective_chat, update.effective_user
    target, _ = await resolve_target(update, context)
    async with context.application.bot_data["db"].session() as s:
        n = (await s.execute(delete(FreeUser).where(FreeUser.chat_id == chat.id, FreeUser.user_id == target.id))).rowcount
        if not n:
            raise MeguError("Esa persona no estaba en la lista de libres.")
        await add_log(s, chat.id, me.id, target.id, "unfree")
    invalidate_free(context, chat.id)
    await update.effective_message.reply_text(f"{target.mention} ya no es libre: vuelven a aplicársele las reglas automáticas.", parse_mode=HTML)


async def cmd_frees(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    ids = sorted(await free_ids(context, chat.id))
    if not ids:
        await update.effective_message.reply_text("No hay usuarios libres en este grupo.")
        return
    async with context.application.bot_data["db"].session() as s:
        users = {u.id: u for u in (await s.execute(select(User).where(User.id.in_(ids)))).scalars()}
    lines = [f"<b>Usuarios libres</b> ({len(ids)})"]
    for i in ids:
        u = users.get(i)
        name = E(" ".join(x for x in (u.first_name, u.last_name) if x) or (f"@{u.username}" if u.username else str(i))) if u else str(i)
        lines.append(f"• {name} (<code>{i}</code>)")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="free",
    title="Libres",
    description="Lista de usuarios de confianza por grupo. Un usuario libre queda exento de Anti-Flood, Lista Negra y Bloqueos "
                "(los administradores ya lo están siempre). No impide sanciones manuales como /ban o /warn. "
                "Máx. 200 por grupo. (Nombre del módulo y de /free tomados de la Megu original; el comportamiento exacto es INFERIDO.)",
    commands=(
        CommandSpec("free", cmd_free, "Hace libre a un usuario (exento de las restricciones automáticas).", "/free [usuario]", A,
                    ("responde y /free", "/free 123456"), scope=G),
        CommandSpec("unfree", cmd_unfree, "Quita a un usuario de la lista de libres.", "/unfree [usuario]", A, scope=G),
        CommandSpec("frees", cmd_frees, "Lista los usuarios libres del grupo.", "/frees", A, aliases=("freelist",), scope=G),
    ),
)
