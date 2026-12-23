"""AFK / BRB: ausencias de usuarios con aviso a quien los menciona y detección de regreso."""
from __future__ import annotations

import html
import logging
import re
import time
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from telegram import MessageEntity, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, MessageHandler, filters

from core.command_handler import parse_command
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import AFK, User
from database.repositories.chats import is_module_enabled
from database.repositories.users import upsert_user
from helpers.timefmt import format_elapsed

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
NOTIFY_COOLDOWN = 300.0   # no repetir el aviso del mismo ausente en el mismo chat durante 5 min
MAX_REASON = 200


async def _afk(context) -> dict[int, tuple[datetime, str | None]]:
    """Caché en memoria de ausentes (se carga una vez desde la BD y se mantiene al día)."""
    bd = context.application.bot_data
    if "afk_cache" not in bd:
        async with bd["db"].session() as s:
            rows = (await s.execute(select(AFK))).scalars().all()
        bd["afk_cache"] = {r.user_id: (r.since, r.reason) for r in rows}
    return bd["afk_cache"]


# «brb» / «afk» escritos como primera palabra del mensaje, sin barra (p. ej. "brb comiendo").
_PLAIN = re.compile(r"^\s*(?:brb|afk)\b[\s:,.;\-–—]*(?P<reason>.*)$", re.I | re.S)


async def cmd_brb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _set_afk(update, context, context.raw_args.strip() or None)


async def _set_afk(update: Update, context: ContextTypes.DEFAULT_TYPE, reason: str | None) -> None:
    user, msg = update.effective_user, update.effective_message
    if reason and len(reason) > MAX_REASON:
        raise MeguError(f"El motivo admite como máximo {MAX_REASON} caracteres.")
    cache = await _afk(context)
    now = datetime.now(timezone.utc)
    async with context.application.bot_data["db"].session() as s:
        await upsert_user(s, user)
        row = await s.get(AFK, user.id)
        if row is None:
            row = AFK(user_id=user.id)
            s.add(row)
        row.since, row.reason = now, reason
    cache[user.id] = (now, reason)
    text = f"😴 <b>{E(user.first_name)}</b> ahora está ausente."
    if reason:
        text += f"\nMotivo: {E(reason)}"
    await msg.reply_text(text, parse_mode=HTML)


async def _mentioned_ids(update: Update, context, afk_ids: set[int]) -> set[int]:
    msg = update.effective_message
    found: set[int] = set()
    reply = msg.reply_to_message
    if reply is not None and reply.from_user is not None and reply.sender_chat is None:
        found.add(reply.from_user.id)
    usernames = []
    for ent in (msg.entities or ()) + (msg.caption_entities or ()):
        if ent.type == MessageEntity.TEXT_MENTION and ent.user is not None:
            found.add(ent.user.id)
        elif ent.type == MessageEntity.MENTION:
            usernames.append(msg.parse_entity(ent) if msg.text else msg.parse_caption_entity(ent))
    if usernames:
        names = [u.lstrip("@").lower() for u in usernames]
        async with context.application.bot_data["db"].session() as s:
            q = select(User.id).where(func.lower(User.username).in_(names), User.id.in_(afk_ids))
            found.update((await s.execute(q)).scalars().all())
    return found & afk_ids


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, user, chat = update.effective_message, update.effective_user, update.effective_chat
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None:
        return
    plain = _PLAIN.match(msg.text) if msg.text and not parse_command(msg.text) else None
    if plain:  # "brb ..." sin barra
        if chat.type != "private":
            async with context.application.bot_data["db"].session() as s:
                if not await is_module_enabled(s, chat.id, "afk"):
                    return
        await _set_afk(update, context, plain.group("reason").strip() or None)
        return
    cache = await _afk(context)
    if not cache:
        return
    parsed = parse_command(msg.text)
    # 1) Regreso: cualquier mensaje del ausente (salvo el propio /brb) lo marca como de vuelta.
    if user.id in cache and not (parsed and parsed.name in ("brb", "afk")):
        async with context.application.bot_data["db"].session() as s:
            if chat.type != "private" and not await is_module_enabled(s, chat.id, "afk"):
                return
            await s.execute(delete(AFK).where(AFK.user_id == user.id))
        since, _ = cache.pop(user.id)
        await msg.reply_text(f"¡{E(user.first_name)} ha vuelto!\nEstuvo ausente durante {format_elapsed(datetime.now(timezone.utc) - since)}.",
                             parse_mode=HTML)
    # 2) Menciones o respuestas a ausentes (los comandos, p. ej. /info @usuario, no avisan).
    if parsed:
        return
    targets = await _mentioned_ids(update, context, set(cache) - {user.id})
    if not targets:
        return
    if chat.type != "private":
        async with context.application.bot_data["db"].session() as s:
            if not await is_module_enabled(s, chat.id, "afk"):
                return
    notified = context.application.bot_data.setdefault("afk_notified", {})
    now = time.monotonic()
    blocks = []
    for uid in sorted(targets):
        if now - notified.get((chat.id, uid), -1e9) < NOTIFY_COOLDOWN:
            continue
        notified[(chat.id, uid)] = now
        since, reason = cache[uid]
        block = "Este usuario está ausente."
        if reason:
            block += f"\nMotivo: {E(reason)}"
        block += f"\nTiempo: {format_elapsed(datetime.now(timezone.utc) - since)}."
        if len(targets) > 1:
            block = f'<a href="tg://user?id={uid}">usuario {uid}</a>\n' + block
        blocks.append(block)
    if blocks:
        await msg.reply_text("\n\n".join(blocks), parse_mode=HTML)


def _handlers(app):
    return [(MessageHandler(filters.UpdateType.MESSAGE & ~filters.StatusUpdate.ALL, on_message), 4)]


MODULE = Module(
    name="afk",
    title="AFK",
    description="Marca tu ausencia con /brb (o escribiendo simplemente brb o afk al inicio del mensaje). Si alguien te menciona o responde mientras estás fuera, Megu avisa "
                "(motivo y tiempo, sin repetirse); cuando vuelvas a escribir, anuncia tu regreso y cuánto estuviste ausente. "
                "El estado se guarda y sobrevive a reinicios.",
    handlers=_handlers,
    commands=(
        CommandSpec("brb", cmd_brb, "Te marca como ausente (motivo opcional).", "/brb [motivo] · brb [motivo]", Permission.USER,
                    ("/brb Estoy ocupado.", "!afk comiendo", "brb comiendo"), aliases=("afk",)),
    ),
)
