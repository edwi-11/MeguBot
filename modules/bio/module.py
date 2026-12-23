"""Biografías de usuario: texto corto asociado a un usuario, con registro de quién y cuándo lo creó."""
from __future__ import annotations

import html
from datetime import datetime, timezone

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.models import User, UserBio
from database.repositories.users import upsert_user
from helpers.targets import Target, resolve_target

E = html.escape
HTML = ParseMode.HTML
MAX_BIO = 300


async def _target_and_text(update, context) -> tuple[Target, str]:
    """(objetivo, texto). Con respuesta, el objetivo es el usuario respondido y el texto son todos los argumentos."""
    me = update.effective_user
    if update.effective_message.reply_to_message is not None:
        target, rest = await resolve_target(update, context)
        return target, " ".join(rest).strip()
    return Target(me.id, me.full_name), context.raw_args.strip()


async def cmd_usebio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, me = update.effective_message, update.effective_user
    target, text = await _target_and_text(update, context)
    db = context.application.bot_data["db"]
    if not text:  # consulta
        async with db.session() as s:
            row = await s.get(UserBio, target.id)
            author = await s.get(User, row.created_by) if row and row.created_by else None
        if row is None:
            await msg.reply_text(f"{target.mention} no tiene biografía." if target.id != me.id
                                 else "No tienes biografía. Crea una con /usebio tu texto.", parse_mode=HTML)
            return
        by = "" if row.created_by == target.id else f" — escrita por {E(author.first_name) if author and author.first_name else row.created_by}"
        await msg.reply_text(f"<b>Bio de {target.mention}</b>\n{E(row.bio)}\n<i>{row.created_at:%d/%m/%Y}{by}</i>", parse_mode=HTML)
        return
    if len(text) > MAX_BIO:
        raise MeguError(f"La biografía admite como máximo {MAX_BIO} caracteres (tienes {len(text)}).")
    if target.id != me.id:
        if await get_permission(update, context) < Permission.CHAT_ADMIN:
            raise MeguError("Solo los administradores pueden escribir la biografía de otra persona.")
        if target.id == context.bot.id:
            raise MeguError("Yo ya me conozco. 😉")
    async with db.session() as s:
        await upsert_user(s, me)
        if target.id != me.id:
            row = await s.get(User, target.id)
            if row is None:  # el objetivo debe existir por la clave foránea
                from types import SimpleNamespace as NS
                reply = msg.reply_to_message
                await upsert_user(s, reply.from_user if reply is not None and reply.from_user else
                                  NS(id=target.id, first_name=target.name, last_name=None, username=None,
                                     is_bot=False, language_code=None))
        bio = await s.get(UserBio, target.id)
        if bio is None:
            bio = UserBio(user_id=target.id, bio=text)
            s.add(bio)
        bio.bio, bio.created_by, bio.created_at = text, me.id, datetime.now(timezone.utc)
    await msg.reply_text(f"Biografía de {target.mention} guardada.", parse_mode=HTML)


async def cmd_clearbio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, me = update.effective_message, update.effective_user
    target, _ = await _target_and_text(update, context)
    if target.id != me.id and await get_permission(update, context) < Permission.CHAT_ADMIN:
        raise MeguError("Solo los administradores pueden borrar la biografía de otra persona.")
    async with context.application.bot_data["db"].session() as s:
        row = await s.get(UserBio, target.id)
        if row is None:
            raise MeguError("Esa persona no tiene biografía.")
        await s.delete(row)
    await msg.reply_text(f"Biografía de {target.mention} eliminada.", parse_mode=HTML)


MODULE = Module(
    name="bio",
    title="Biografías",
    description="Biografía corta (máx. 300 caracteres) asociada a un usuario. Se guarda quién la creó y cuándo. "
                "Cualquiera escribe la suya; escribir o borrar la de otra persona requiere ser administrador. "
                "También aparece en /info.",
    commands=(
        CommandSpec("usebio", cmd_usebio, "Guarda tu biografía; sin texto, muestra la tuya o la del usuario respondido.",
                    "/usebio [texto] (respondiendo: la de ese usuario)", Permission.USER,
                    ("/usebio Fan del anime y del café", "responde a alguien y /usebio"), aliases=("bio",)),
        CommandSpec("clearbio", cmd_clearbio, "Borra tu biografía (o la del usuario respondido, si eres admin).",
                    "/clearbio", Permission.USER, ("/clearbio", "responde y /clearbio")),
    ),
)
