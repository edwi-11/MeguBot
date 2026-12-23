"""Warnings: advertencias por usuario con límite y acción configurables."""
from __future__ import annotations

import html

from sqlalchemy import delete, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.models import Warning
from database.repositories import content as repo
from database.repositories.settings import add_log, get_settings
from helpers.duration import format_duration, parse_duration
from helpers.moderation import ACTIONS, check_actionable, require_right
from helpers.targets import resolve_target
from services.warns import add_warning

E = html.escape
HTML = ParseMode.HTML
VERBS = {"ban": "bloqueado", "tban": "bloqueado", "kick": "expulsado", "mute": "silenciado", "tmute": "silenciado"}


def warn_text(target_mention: str, res, reason: str | None) -> str:
    if res.action:
        extra = f" durante {format_duration(res.duration)}" if res.action in ("tban", "tmute") and res.duration else ""
        text = (f"⛔ {target_mention} alcanzó {res.count}/{res.limit} advertencias y fue "
                f"{VERBS[res.action]}{extra}.")
    else:
        text = f"⚠️ {target_mention} tiene {res.count}/{res.limit} advertencias."
    if reason:
        text += f"\n<b>Motivo:</b> {E(reason)}"
    return text


async def cmd_warn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_restrict_members")
    target, rest = await resolve_target(update, context)
    await check_actionable(update, context, target.id)
    reason = " ".join(rest).strip() or None
    res = await add_warning(context, update.effective_chat, target.id, update.effective_user.id, reason)
    markup = None
    if res.warn_id:
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("🗑 Quitar advertencia (admin)", callback_data=f"unwarn:{res.warn_id}")]])
    await update.effective_message.reply_text(warn_text(target.mention, res, reason), parse_mode=HTML, reply_markup=markup)


async def on_unwarn_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    chat = q.message.chat
    member = await chat.get_member(q.from_user.id)
    cfg = context.application.bot_data["config"]
    from core.permissions import is_sudo

    allowed = is_sudo(cfg, q.from_user.id) or member.status == "creator" or (
        member.status == "administrator" and getattr(member, "can_restrict_members", False))
    if not allowed:
        await q.answer("Solo los administradores pueden quitar advertencias.", show_alert=True)
        return
    wid = int(q.data.split(":")[1])
    async with context.application.bot_data["db"].session() as s:
        row = await s.get(Warning, wid)
        if row is None or row.chat_id != chat.id:
            await q.answer("Esa advertencia ya no existe.", show_alert=True)
            return
        uid = row.user_id
        await s.delete(row)
        await add_log(s, chat.id, q.from_user.id, uid, "unwarn", "botón")
    await q.edit_message_text(f"✅ Advertencia retirada por {E(q.from_user.full_name)}.", parse_mode=HTML)
    await q.answer()


async def cmd_unwarn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_restrict_members")
    target, _ = await resolve_target(update, context)
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        rows = await repo.user_warnings(s, chat.id, target.id)
        if not rows:
            raise MeguError("Ese usuario no tiene advertencias.")
        await s.delete(rows[-1])
        await add_log(s, chat.id, update.effective_user.id, target.id, "unwarn")
        left = len(rows) - 1
        limit = (await get_settings(s, chat)).warn_limit
    await update.effective_message.reply_text(f"✅ Se quitó una advertencia a {target.mention}. Ahora tiene {left}/{limit}.",
                                              parse_mode=HTML)


async def cmd_warns(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, me = update.effective_message, update.effective_chat, update.effective_user
    if msg.reply_to_message or context.args:
        target, _ = await resolve_target(update, context)
        if target.id != me.id and await get_permission(update, context) < Permission.CHAT_ADMIN:
            raise MeguError("Solo los administradores pueden ver las advertencias de otros usuarios.")
    else:
        from helpers.targets import Target

        target = Target(me.id, me.full_name)
    async with context.application.bot_data["db"].session() as s:
        rows = await repo.user_warnings(s, chat.id, target.id)
        limit = (await get_settings(s, chat)).warn_limit
    if not rows:
        await msg.reply_text(f"{target.mention} no tiene advertencias.", parse_mode=HTML)
        return
    lines = [f"{target.mention} tiene <b>{len(rows)}/{limit}</b> advertencias:"]
    lines += [f"{i}. {E(r.reason) if r.reason else '<i>sin motivo</i>'} — {r.created_at:%d/%m/%Y}" for i, r in enumerate(rows, 1)]
    await msg.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_resetwarns(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_restrict_members")
    target, _ = await resolve_target(update, context)
    chat = update.effective_chat
    async with context.application.bot_data["db"].session() as s:
        n = (await s.execute(delete(Warning).where(Warning.chat_id == chat.id, Warning.user_id == target.id))).rowcount
        await add_log(s, chat.id, update.effective_user.id, target.id, "resetwarns", str(n))
    await update.effective_message.reply_text(f"Advertencias de {target.mention} reiniciadas ({n}).", parse_mode=HTML)


async def cmd_setwarnlimit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or not context.args[0].isdigit() or not 2 <= int(context.args[0]) <= 100:
        raise MeguError("Uso: /setwarnlimit N (entre 2 y 100)")
    async with context.application.bot_data["db"].session() as s:
        (await get_settings(s, update.effective_chat)).warn_limit = int(context.args[0])
    await update.effective_message.reply_text(f"Límite de advertencias: {context.args[0]}.")


async def cmd_setwarnmode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or context.args[0].lower() not in ACTIONS:
        raise MeguError("Uso: /setwarnmode <ban|kick|mute|tban|tmute> [duración]")
    mode = context.args[0].lower()
    dur = None
    if mode in ("tban", "tmute"):
        if len(context.args) < 2:
            raise MeguError(f"{mode} necesita una duración: 5m, 6h, 3d o 1w.")
        parse_duration(context.args[1])
        dur = context.args[1].lower()
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        st.warn_action = mode
        st.extra = {**st.extra, "warn_duration": dur}
    await update.effective_message.reply_text(
        f"Al alcanzar el límite: {mode}" + (f" ({format_duration(dur)})." if dur else "."))


def _handlers(app):
    return [(CallbackQueryHandler(on_unwarn_button, pattern=r"^unwarn:\d+$"), 0)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="warnings",
    title="Advertencias",
    description="Sistema de advertencias por usuario. Al alcanzar el límite (3 por defecto) se aplica la acción "
                "configurada y el contador se reinicia. Cada grupo tiene su propia configuración y las acciones "
                "quedan registradas.",
    handlers=_handlers,
    commands=(
        CommandSpec("warn", cmd_warn, "Advierte a un usuario.", "/warn [usuario] [motivo]", A,
                    ("responde y /warn spam", "/warn 123456 insultos"), scope=G, connectable=False),
        CommandSpec("unwarn", cmd_unwarn, "Quita la última advertencia de un usuario.", "/unwarn [usuario]", A, scope=G),
        CommandSpec("warns", cmd_warns, "Muestra las advertencias (las tuyas, o las de otro si eres admin).",
                    "/warns [usuario]", Permission.USER, aliases=("warnings",), scope=G),
        CommandSpec("resetwarns", cmd_resetwarns, "Reinicia las advertencias de un usuario.", "/resetwarns [usuario]", A,
                    scope=G),
        CommandSpec("setwarnlimit", cmd_setwarnlimit, "Fija el límite de advertencias (2-100).", "/setwarnlimit N", A,
                    ("/setwarnlimit 5",), scope=G),
        CommandSpec("setwarnmode", cmd_setwarnmode, "Acción al alcanzar el límite: ban, kick, mute, tban, tmute.",
                    "/setwarnmode <modo> [duración]", A, ("/setwarnmode tmute 1d",), scope=G),
    ),
)
