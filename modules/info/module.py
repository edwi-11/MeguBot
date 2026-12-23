"""Info: datos de un usuario (/info) y estadísticas globales de Megu (/stats)."""
from __future__ import annotations

import html
import logging

from sqlalchemy import select
from telegram import Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import config as cfg
from core.modules import CommandSpec, Module
from core.permissions import Permission, is_sudo
from database.models import Chat, ChatMember, User, UserBio
from helpers.targets import real_reply, resolve_target
from helpers.timefmt import format_elapsed
from services.stats import global_stats

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
MAX_GROUPS = 15
ROLE = {ChatMemberStatus.OWNER: "propietario", ChatMemberStatus.ADMINISTRATOR: "administrador",
        ChatMemberStatus.MEMBER: "miembro", ChatMemberStatus.RESTRICTED: "restringido",
        ChatMemberStatus.LEFT: "ya no está en el grupo", ChatMemberStatus.BANNED: "bloqueado"}


async def _is_in(context, chat_id: int, user_id: int) -> bool:
    try:
        m = await context.bot.get_chat_member(chat_id, user_id)
    except TelegramError:
        return False
    return m.status not in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED) and getattr(m, "is_member", True)


async def _shared_groups(context, target_id: int, requester_id: int) -> tuple[list[str], int]:
    """Grupos donde están Megu y el usuario. Para no revelar la pertenencia a grupos privados, quien consulta solo ve
    los grupos en los que también está él (los administradores globales ven todos)."""
    async with context.application.bot_data["db"].session() as s:
        def ids_of(uid):
            return select(ChatMember.chat_id).where(ChatMember.user_id == uid)

        q = select(Chat.id, Chat.title).where(Chat.is_present.is_(True), Chat.id.in_(ids_of(target_id)))
        if requester_id != target_id and not is_sudo(context.application.bot_data["config"], requester_id):
            q = q.where(Chat.id.in_(ids_of(requester_id)))
        rows = (await s.execute(q.order_by(Chat.title))).all()
    shown, checked = [], 0
    for cid, title in rows[:MAX_GROUPS * 2]:               # se confirma en Telegram que siguen dentro
        checked += 1
        if not await _is_in(context, cid, target_id):
            continue
        if requester_id != target_id and not is_sudo(context.application.bot_data["config"], requester_id) \
                and not await _is_in(context, cid, requester_id):
            continue
        shown.append(title or str(cid))
        if len(shown) == MAX_GROUPS:
            break
    return shown, max(0, len(rows) - checked)


async def _description(context, target_id: int, bio_row) -> str | None:
    if bio_row is not None:                                  # biografía guardada con /usebio
        return bio_row.bio
    try:                                                     # descripción de Telegram (solo si la persona ya habló con Megu)
        return getattr(await context.bot.get_chat(target_id), "bio", None)
    except TelegramError:
        return None


async def cmd_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, me, chat = update.effective_message, update.effective_user, update.effective_chat
    if real_reply(msg) or context.args:
        target, _ = await resolve_target(update, context)
        tid, fallback = target.id, target.name
    else:
        tid, fallback = me.id, me.full_name
    async with context.application.bot_data["db"].session() as s:
        u = await s.get(User, tid)
        bio_row = await s.get(UserBio, tid)
    name = " ".join(x for x in ((u.first_name, u.last_name) if u else (fallback, None)) if x) or fallback or str(tid)
    lines = [f"👤 <b>{E(name)}</b>", f"@{E(u.username)}" if u and u.username else "Sin @usuario", f"ID: <code>{tid}</code>"]
    if chat.type != "private":
        try:
            m = await chat.get_member(tid)
            lines.append(f"En este grupo: {ROLE.get(m.status, m.status)}")
        except TelegramError:
            lines.append("En este grupo: no disponible")
    groups, more = await _shared_groups(context, tid, me.id)
    if groups:
        lines.append("Grupos en común con Megu: " + E(", ".join(groups)) + (f" y {more} más" if more else ""))
    else:
        lines.append("Grupos en común con Megu: ninguno que yo conozca")
    desc = await _description(context, tid, bio_row)
    lines.append(f"Descripción: {E(desc)}" if desc else "Descripción: —")
    await msg.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    st = await global_stats(context.application)
    await update.effective_message.reply_text("\n".join([
        f"🤖 <b>{cfg.BOT_NAME}</b> v{cfg.VERSION}",
        f"Tiempo activo: {format_elapsed(st['uptime'])}",
        f"Grupos donde estoy: {st['groups']}",
        f"Usuarios registrados: {st['users']}",
        f"Mensajes procesados: {st['messages']}",
        f"Módulos activos: {st['modules']}",
    ]), parse_mode=HTML)


MODULE = Module(
    name="info",
    title="Info",
    description="/info muestra los datos de una persona (la tuya, o la del mensaje al que respondes / ID indicado): nombre, @usuario, ID, "
                "su rol en el grupo, los grupos en común con Megu y su descripción (la biografía de /usebio o, si no hay, la de Telegram "
                "cuando está disponible). Para no revelar grupos privados, solo ves los grupos en los que también estás tú. "
                "/stats muestra las estadísticas globales de Megu: tiempo activo, grupos donde está ahora, usuarios, mensajes y módulos; "
                "se guardan y no se pierden al reiniciar.",
    commands=(
        CommandSpec("info", cmd_info, "Información de un usuario.", "/info [usuario]", Permission.USER,
                    ("/info", "responde a alguien y /info", "/info 123456")),
        CommandSpec("stats", cmd_stats, "Estadísticas globales de Megu.", "/stats", Permission.USER, aliases=("botinfo",)),
    ),
)
