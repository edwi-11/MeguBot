"""Módulo Admin: gestión de administradores, mensajes fijados, grupo y sanciones."""
from __future__ import annotations

import asyncio
import html
import logging

from sqlalchemy import select
from telegram import Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, invalidate_admin_cache, _admins
from database.models import ChatMember
from database.repositories.settings import add_log
from helpers.duration import format_duration, is_duration, until_date
from helpers.moderation import apply_action, check_actionable, lift_restrictions, require_right
from helpers.targets import mention_user, resolve_target

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
PURGE_MAX = 1000


async def _log(context, update, target_id, action, details=None):
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, update.effective_chat.id, update.effective_user.id, target_id, action, details)


async def _autodelete(context, message, seconds: int = 6) -> None:
    async def _later(ctx):
        try:
            await message.delete()
        except TelegramError:
            pass

    if context.job_queue is not None and message is not None:
        context.job_queue.run_once(_later, seconds)


# ---------------------------------------------------------------- administradores
async def cmd_admins(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    members = await chat.get_administrators()
    lines = [f"<b>Administradores de {E(chat.title or '')}</b>"]
    owner = [m for m in members if m.status == ChatMemberStatus.OWNER and not m.user.is_bot]
    admins = [m for m in members if m.status == ChatMemberStatus.ADMINISTRATOR and not m.user.is_bot]
    for m in owner:
        lines.append(f"👑 {mention_user(m.user)}" + (f" — <i>{E(m.custom_title)}</i>" if getattr(m, "custom_title", None) else ""))
    for m in sorted(admins, key=lambda m: (m.user.full_name or "").lower()):
        lines.append(f"• {mention_user(m.user)}" + (f" — <i>{E(m.custom_title)}</i>" if getattr(m, "custom_title", None) else ""))
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_admincache(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    invalidate_admin_cache(context, update.effective_chat.id)
    admins = await _admins(update.effective_chat, context, fresh=True)
    await update.effective_message.reply_text(f"Lista de administradores actualizada ({len(admins)}).")


async def cmd_promote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_promote_members")
    target, rest = await resolve_target(update, context)
    if target.id == context.bot.id:
        raise MeguError("Ya soy administradora. 😉")
    me = await update.effective_chat.get_member(context.bot.id)
    if me.status != ChatMemberStatus.ADMINISTRATOR or not getattr(me, "can_promote_members", False):
        raise MeguError("Necesito el permiso de añadir administradores para promover.")
    # Solo se conceden derechos que Megu posee (Telegram no permite más).
    rights = {k: bool(getattr(me, k, False)) for k in (
        "can_delete_messages", "can_restrict_members", "can_invite_users", "can_pin_messages",
        "can_manage_video_chats", "can_change_info")}
    await context.bot.promote_chat_member(update.effective_chat.id, target.id, can_manage_chat=True, **rights)
    invalidate_admin_cache(context, update.effective_chat.id)
    title = " ".join(rest)[:16]
    note = ""
    if title:
        try:
            await context.bot.set_chat_administrator_custom_title(update.effective_chat.id, target.id, title)
            note = f" con el título «{E(title)}»"
        except BadRequest:
            note = " (no pude poner el título)"
    await _log(context, update, target.id, "promote", title or None)
    await update.effective_message.reply_text(f"✅ {target.mention} ahora es administrador{note}.", parse_mode=HTML)


async def cmd_demote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_promote_members")
    target, _ = await resolve_target(update, context)
    if target.id == context.bot.id:
        raise MeguError("No voy a degradarme a mí misma.")
    member = await update.effective_chat.get_member(target.id)
    if member.status == ChatMemberStatus.OWNER:
        raise MeguError("No puedo degradar al propietario del grupo.")
    if member.status != ChatMemberStatus.ADMINISTRATOR:
        raise MeguError("Ese usuario no es administrador.")
    await context.bot.promote_chat_member(
        update.effective_chat.id, target.id, can_manage_chat=False, can_delete_messages=False,
        can_restrict_members=False, can_invite_users=False, can_pin_messages=False, can_promote_members=False,
        can_manage_video_chats=False, can_change_info=False)
    invalidate_admin_cache(context, update.effective_chat.id)
    await _log(context, update, target.id, "demote")
    await update.effective_message.reply_text(f"⬇️ {target.mention} ya no es administrador.", parse_mode=HTML)


async def cmd_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_promote_members")
    target, rest = await resolve_target(update, context)
    title = " ".join(rest).strip()
    if not title:
        raise MeguError("Indica el título: /title [usuario] título (máx. 16 caracteres).")
    if len(title) > 16:
        raise MeguError("El título admite como máximo 16 caracteres.")
    member = await update.effective_chat.get_member(target.id)
    if member.status != ChatMemberStatus.ADMINISTRATOR:
        raise MeguError("Solo se puede poner título a administradores (que yo haya promovido).")
    await context.bot.set_chat_administrator_custom_title(update.effective_chat.id, target.id, title)
    invalidate_admin_cache(context, update.effective_chat.id)
    await update.effective_message.reply_text(f"Título de {target.mention} establecido: «{E(title)}».", parse_mode=HTML)


# ---------------------------------------------------------------- mensajes fijados
async def cmd_pin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_pin_messages")
    reply = update.effective_message.reply_to_message
    if reply is None:
        raise MeguError("Responde al mensaje que quieres fijar. Añade «loud» para notificar al grupo.")
    loud = any(a.lower() in ("loud", "notify", "violent") for a in context.args)
    await context.bot.pin_chat_message(update.effective_chat.id, reply.message_id, disable_notification=not loud)
    await _log(context, update, None, "pin", str(reply.message_id))


async def cmd_unpin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_pin_messages")
    reply = update.effective_message.reply_to_message
    await context.bot.unpin_chat_message(update.effective_chat.id, reply.message_id if reply else None)
    await update.effective_message.reply_text("Mensaje desfijado." if reply else "Desfijado el último mensaje fijado.")


async def cmd_unpinall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await context.bot.unpin_all_chat_messages(update.effective_chat.id)
    await _log(context, update, None, "unpinall")
    await update.effective_message.reply_text("Todos los mensajes fijados fueron eliminados.")


# ---------------------------------------------------------------- grupo
async def cmd_setchattitle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_change_info")
    title = " ".join(context.args).strip()
    if not title and update.effective_message.reply_to_message:
        title = (update.effective_message.reply_to_message.text or "").strip()
    if not title:
        raise MeguError("Indica el nuevo título: /setchattitle título")
    if len(title) > 128:
        raise MeguError("El título admite como máximo 128 caracteres.")
    await context.bot.set_chat_title(update.effective_chat.id, title)
    await _log(context, update, None, "setchattitle", title)


async def cmd_setchatphoto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_change_info")
    reply = update.effective_message.reply_to_message
    file_id = None
    if reply is not None:
        if reply.photo:
            file_id = reply.photo[-1].file_id
        elif reply.document and (reply.document.mime_type or "").startswith("image/"):
            file_id = reply.document.file_id
    if file_id is None:
        raise MeguError("Responde a una foto con /setchatphoto.")
    data = bytes(await (await context.bot.get_file(file_id)).download_as_bytearray())
    await context.bot.set_chat_photo(update.effective_chat.id, data)
    await _log(context, update, None, "setchatphoto")
    await update.effective_message.reply_text("Foto del grupo actualizada.")


async def cmd_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_invite_users")
    chat = update.effective_chat
    if chat.username:
        await update.effective_message.reply_text(f"https://t.me/{chat.username}")
        return
    link = await context.bot.export_chat_invite_link(chat.id)
    await update.effective_message.reply_text(link)


async def cmd_delacc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Busca cuentas eliminadas entre los miembros que Megu ha visto (la API no permite listar todos)."""
    chat = update.effective_chat
    clean = bool(context.args) and context.args[0].lower() == "clean"
    if clean:
        await require_right(update, context, "can_restrict_members")
    async with context.application.bot_data["db"].session() as s:
        ids = (await s.execute(select(ChatMember.user_id).where(ChatMember.chat_id == chat.id).limit(2000))).scalars().all()
    status_msg = await update.effective_message.reply_text(f"Revisando {len(ids)} miembros conocidos…")
    found = 0
    for uid in ids:
        try:
            m = await chat.get_member(uid)
        except TelegramError:
            continue
        if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
            continue
        if not (m.user.first_name or "").strip() or m.user.first_name == "Deleted Account":
            found += 1
            if clean:
                try:
                    await apply_action(context.bot, chat.id, uid, "kick")
                except TelegramError:
                    found -= 1
        await asyncio.sleep(0.03)  # respetar los límites de Telegram
    if clean:
        text = f"Cuentas eliminadas expulsadas: {found}."
        await _log(context, update, None, "delacc", str(found))
    else:
        text = (f"Cuentas eliminadas encontradas: {found}. Usa /delacc clean para expulsarlas."
                "\n(Solo reviso miembros que he visto escribir.)")
    await status_msg.edit_text(text)


async def cmd_purge(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await require_right(update, context, "can_delete_messages")
    msg, chat = update.effective_message, update.effective_chat
    reply = msg.reply_to_message
    if reply is not None:
        first = reply.message_id
    elif context.args and context.args[0].isdigit():
        n = int(context.args[0])
        if not 1 <= n <= PURGE_MAX:
            raise MeguError(f"Indica un número entre 1 y {PURGE_MAX}.")
        first = max(1, msg.message_id - n)
    else:
        raise MeguError("Responde al primer mensaje a borrar, o usa /purge N.")
    ids = list(range(first, msg.message_id + 1))
    if len(ids) > PURGE_MAX + 1:
        raise MeguError(f"Máximo {PURGE_MAX} mensajes por purga.")
    for i in range(0, len(ids), 100):
        try:
            await context.bot.delete_messages(chat.id, ids[i:i + 100])
        except BadRequest as exc:
            log.info("purge: lote omitido (%s)", exc.message)
    await _log(context, update, None, "purge", f"{ids[0]}-{ids[-1]}")
    from core.connection import dest_chat_id
    notice = await context.bot.send_message(dest_chat_id(update), f"🧹 Purga completada (hasta {len(ids)} mensajes).")
    await _autodelete(context, notice)


# ---------------------------------------------------------------- sanciones
def _split_duration(rest: list[str]) -> tuple[str | None, str]:
    if rest and is_duration(rest[0]):
        return rest[0], " ".join(rest[1:]).strip()
    return None, " ".join(rest).strip()


async def _sanction(update, context, *, base: str, right="can_restrict_members", allow_time=False, verb: str, icon: str):
    await require_right(update, context, right)
    target, rest = await resolve_target(update, context)
    await check_actionable(update, context, target.id)
    dur, reason = _split_duration(rest) if allow_time else (None, " ".join(rest).strip())
    mode = {"ban": "tban", "mute": "tmute"}.get(base, base) if dur else base
    until = until_date(dur) if dur else None
    await apply_action(context.bot, update.effective_chat.id, target.id, mode, until)
    await _log(context, update, target.id, mode, " ".join(filter(None, [dur, reason])) or None)
    text = f"{icon} {target.mention} {verb}"
    if dur:
        text += f" durante {format_duration(dur)}"
    text += "."
    if reason:
        text += f"\n<b>Motivo:</b> {E(reason)}"
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_ban(update, context):
    await _sanction(update, context, base="ban", allow_time=True, verb="fue bloqueado", icon="🚫")


async def cmd_kick(update, context):
    await _sanction(update, context, base="kick", verb="fue expulsado", icon="👢")


async def cmd_mute(update, context):
    await _sanction(update, context, base="mute", allow_time=True, verb="fue silenciado", icon="🔇")


async def cmd_unban(update, context):
    await require_right(update, context, "can_restrict_members")
    target, _ = await resolve_target(update, context)
    await context.bot.unban_chat_member(update.effective_chat.id, target.id, only_if_banned=True)
    await _log(context, update, target.id, "unban")
    await update.effective_message.reply_text(f"✅ {target.mention} fue desbloqueado.", parse_mode=HTML)


async def cmd_unmute(update, context):
    await require_right(update, context, "can_restrict_members")
    target, _ = await resolve_target(update, context)
    await lift_restrictions(context.bot, update.effective_chat.id, target.id)
    await _log(context, update, target.id, "unmute")
    await update.effective_message.reply_text(f"🔊 {target.mention} ya puede hablar de nuevo.", parse_mode=HTML)


A, O, S = Permission.CHAT_ADMIN, Permission.CHAT_OWNER, Permission.USER
MODULE = Module(
    name="admin",
    title="Admin",
    description="Herramientas de administración: administradores, mensajes fijados, ajustes del grupo y sanciones. "
                "Se comprueban los permisos reales del autor en Telegram. Los comandos de sanción aceptan respuesta, "
                "ID, @usuario (si lo conozco) o mención.",
    commands=(
        CommandSpec("admins", cmd_admins, "Lista los administradores del grupo.", "/admins", S, scope="group"),
        CommandSpec("admincache", cmd_admincache, "Actualiza la lista de administradores en caché.", "/admincache", A,
                    aliases=("reload",), scope="group"),
        CommandSpec("promote", cmd_promote, "Promociona a un usuario (solo con los derechos que yo tengo).",
                    "/promote [usuario] [título]", A, ("/promote @ana Moderadora", "responde y /promote"), scope="group"),
        CommandSpec("demote", cmd_demote, "Degrada a un administrador que yo promoví.", "/demote [usuario]", A,
                    ("responde y /demote",), scope="group"),
        CommandSpec("title", cmd_title, "Pone un título personalizado a un administrador.", "/title [usuario] título", A,
                    ("responde y /title Jefa",), scope="group"),
        CommandSpec("pin", cmd_pin, "Fija el mensaje al que respondes (añade «loud» para notificar).", "/pin [loud]", A,
                    ("responde y /pin", "responde y /pin loud"), scope="group"),
        CommandSpec("unpin", cmd_unpin, "Desfija el mensaje respondido o el último fijado.", "/unpin", A, scope="group"),
        CommandSpec("unpinall", cmd_unpinall, "Elimina todos los mensajes fijados.", "/unpinall", O, scope="group"),
        CommandSpec("setchattitle", cmd_setchattitle, "Cambia el título del grupo.", "/setchattitle título", A,
                    ("/setchattitle Club Megu",), scope="group"),
        CommandSpec("setchatphoto", cmd_setchatphoto, "Cambia la foto del grupo (respondiendo a una imagen).",
                    "/setchatphoto", A, ("responde a una foto y /setchatphoto",), scope="group"),
        CommandSpec("link", cmd_link, "Obtiene el enlace de invitación.", "/link", A, scope="group"),
        CommandSpec("delacc", cmd_delacc, "Busca (y con «clean» expulsa) cuentas eliminadas entre los miembros que he visto.",
                    "/delacc [clean]", A, ("/delacc", "/delacc clean"), scope="group"),
        CommandSpec("purge", cmd_purge, "Borra mensajes desde el respondido hasta el comando, o los últimos N.",
                    "/purge | /purge N", A, ("responde y /purge", "/purge 20"), scope="group"),
        CommandSpec("ban", cmd_ban, "Bloquea a un usuario (con duración opcional: 5m, 6h, 3d, 1w).",
                    "/ban [usuario] [duración] [motivo]", A, ("responde y /ban spam", "/ban 123456 3d flood"), scope="group"),
        CommandSpec("unban", cmd_unban, "Desbloquea a un usuario.", "/unban [usuario]", A, scope="group"),
        CommandSpec("kick", cmd_kick, "Expulsa a un usuario (puede volver a entrar).", "/kick [usuario] [motivo]", A,
                    scope="group"),
        CommandSpec("mute", cmd_mute, "Silencia a un usuario (con duración opcional).",
                    "/mute [usuario] [duración] [motivo]", A, ("responde y /mute 1h",), scope="group"),
        CommandSpec("unmute", cmd_unmute, "Quita las restricciones a un usuario.", "/unmute [usuario]", A, scope="group"),
    ),
)
