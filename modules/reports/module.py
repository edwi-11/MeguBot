"""Reports: los usuarios avisan a los administradores de mensajes o personas problemáticas."""
from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, chat_status, is_sudo
from database.models import Report
from database.repositories.settings import add_log, get_settings
from helpers.targets import mention_user

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
DUP_WINDOW = timedelta(hours=24)
RATE_LIMIT = 5                 # reportes por usuario y hora en un grupo
MAX_NOTIFIED = 20              # administradores avisados por mensaje privado


def message_link(chat, message_id: int) -> str | None:
    if chat.username:
        return f"https://t.me/{chat.username}/{message_id}"
    if str(chat.id).startswith("-100") and len(str(chat.id)) > 4:
        return f"https://t.me/c/{str(chat.id)[4:]}/{message_id}"
    return None


async def _admin_users(chat):
    return [m.user for m in await chat.get_administrators() if not m.user.is_bot]


async def do_report(update: Update, context: ContextTypes.DEFAULT_TYPE, reason: str | None) -> None:
    msg, chat, me = update.effective_message, update.effective_chat, update.effective_user
    reply = msg.reply_to_message
    if reply is None or reply.from_user is None:
        raise MeguError("Responde al mensaje que quieres reportar con /report [motivo].")
    target = reply.from_user
    async with context.application.bot_data["db"].session() as s:
        if not (await get_settings(s, chat)).extra.get("reports", True):
            raise MeguError("Los reportes están desactivados en este grupo.")
    if target.id == me.id:
        raise MeguError("No puedes reportarte a ti mismo.")
    if target.id == context.bot.id:
        raise MeguError("No puedes reportarme a mí. 😅")
    if await chat_status(chat, target.id, context, fresh=True) in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        raise MeguError("No puedes reportar a un administrador.")
    now = datetime.now(timezone.utc)
    async with context.application.bot_data["db"].session() as s:
        dup = (await s.execute(select(Report.id).where(
            Report.chat_id == chat.id, Report.reporter_id == me.id, Report.message_id == reply.message_id,
            Report.created_at > now - DUP_WINDOW))).first()
        if dup:
            raise MeguError("Ya reportaste ese mensaje; los administradores ya fueron avisados.")
        recent = (await s.execute(select(func.count()).select_from(Report).where(
            Report.chat_id == chat.id, Report.reporter_id == me.id, Report.created_at > now - timedelta(hours=1)))).scalar_one()
        if recent >= RATE_LIMIT:
            raise MeguError("Has enviado demasiados reportes seguidos. Espera un rato.")
        rep = Report(chat_id=chat.id, reporter_id=me.id, reported_user_id=target.id, message_id=reply.message_id,
                     reason=reason)
        s.add(rep)
        await s.flush()
        rid = rep.id
        await add_log(s, chat.id, me.id, target.id, "report", reason)
    link = message_link(chat, reply.message_id)
    admins = await _admin_users(chat)
    hidden = "".join(f'<a href="tg://user?id={a.id}">\u200b</a>' for a in admins[:MAX_NOTIFIED])
    text = f"🚨 {mention_user(me)} reportó a {mention_user(target)} ante los administradores."
    if reason:
        text += f"\n<b>Motivo:</b> {E(reason)}"
    rows = []
    if link:
        rows.append([InlineKeyboardButton("🔗 Ver mensaje", url=link)])
    rows.append([InlineKeyboardButton("✅ Resuelto", callback_data=f"rp:{rid}:ok"),
                 InlineKeyboardButton("🚫 Descartar", callback_data=f"rp:{rid}:no"),
                 InlineKeyboardButton("🗑 Borrar mensaje", callback_data=f"rp:{rid}:del")])
    await msg.reply_text(text + hidden, parse_mode=HTML, reply_markup=InlineKeyboardMarkup(rows))
    # Aviso privado (solo llega a quienes ya hablaron con Megu).
    pm = f"🚨 Reporte en <b>{E(chat.title or '')}</b>\nReportado: {mention_user(target)}" + (f"\nMotivo: {E(reason)}" if reason else "")
    if link:
        pm += f"\n{link}"
    for a in admins[:MAX_NOTIFIED]:
        if a.id in (me.id, target.id):
            continue
        try:
            await context.bot.send_message(a.id, pm, parse_mode=HTML, disable_web_page_preview=True)
        except TelegramError:
            pass


async def cmd_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await do_report(update, context, context.raw_args.strip() or None)


async def on_at_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if msg.reply_to_message is None or update.effective_user is None or update.effective_user.is_bot:
        return
    from database.repositories.chats import is_module_enabled

    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, update.effective_chat.id, "reports"):
            return
    reason = msg.text.split(None, 1)[1].strip() if len(msg.text.split(None, 1)) > 1 else None
    await do_report(update, context, reason)


async def on_report_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    chat = q.message.chat
    _, rid, action = q.data.split(":")
    member = await chat.get_member(q.from_user.id)
    sudo = is_sudo(context.application.bot_data["config"], q.from_user.id)
    is_admin = sudo or member.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)
    if not is_admin:
        await q.answer("Solo los administradores pueden gestionar reportes.", show_alert=True)
        return
    if action == "del" and not (sudo or member.status == ChatMemberStatus.OWNER or getattr(member, "can_delete_messages", False)):
        await q.answer("Te falta el permiso de borrar mensajes.", show_alert=True)
        return
    async with context.application.bot_data["db"].session() as s:
        rep = await s.get(Report, int(rid))
        if rep is None or rep.chat_id != chat.id:
            await q.answer("Ese reporte ya no existe.", show_alert=True)
            return
        if rep.status != "open":
            await q.answer(f"Ya estaba {('resuelto' if rep.status == 'resolved' else 'descartado')}.", show_alert=True)
            return
        rep.status = "dismissed" if action == "no" else "resolved"
        rep.handled_by = q.from_user.id
        await add_log(s, chat.id, q.from_user.id, rep.reported_user_id, f"report_{rep.status}", f"#{rep.id}")
        mid = rep.message_id
    if action == "del" and mid:
        try:
            await context.bot.delete_message(chat.id, mid)
        except TelegramError as exc:
            log.info("report: no pude borrar %s: %s", mid, exc)
    label = {"ok": "✅ Resuelto", "no": "🚫 Descartado", "del": "🗑 Mensaje borrado y resuelto"}[action]
    await q.edit_message_text(f"{q.message.text}\n\n{label} por {E(q.from_user.full_name)}")
    await q.answer()


async def cmd_reports(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    arg = context.args[0].lower() if context.args else ""
    if arg in ("on", "off"):
        async with context.application.bot_data["db"].session() as s:
            st = await get_settings(s, chat)
            st.extra = {**st.extra, "reports": arg == "on"}
        await msg.reply_text("Reportes activados." if arg == "on" else "Reportes desactivados.")
        return
    if arg:
        raise MeguError("Uso: /reports (lista los abiertos) o /reports on|off")
    async with context.application.bot_data["db"].session() as s:
        rows = (await s.execute(select(Report).where(Report.chat_id == chat.id, Report.status == "open")
                                .order_by(Report.id.desc()).limit(10))).scalars().all()
        enabled = (await get_settings(s, chat)).extra.get("reports", True)
    head = f"Reportes: {'activados' if enabled else 'desactivados'}."
    if not rows:
        await msg.reply_text(head + " No hay reportes abiertos.")
        return
    lines = [head, f"<b>Abiertos ({len(rows)}):</b>"]
    for r in rows:
        link = message_link(chat, r.message_id) if r.message_id else None
        lines.append(f"#{r.id} — <a href=\"tg://user?id={r.reported_user_id}\">usuario {r.reported_user_id}</a>"
                     + (f": {E(r.reason)}" if r.reason else "") + (f" — {link}" if link else ""))
    await msg.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


def _handlers(app):
    return [
        (MessageHandler(filters.Regex(r"(?i)^@admins?\b") & filters.TEXT & filters.ChatType.GROUPS
                        & filters.UpdateType.MESSAGE, on_at_admin), 8),
        (CallbackQueryHandler(on_report_button, pattern=r"^rp:\d+:(ok|no|del)$"), 0),
    ]


MODULE = Module(
    name="reports",
    title="Reportes",
    description="Avisa a los administradores de un mensaje o usuario problemático: responde al mensaje con /report "
                "(o escribe @admin). Se avisa en el grupo, por privado a los administradores que ya hablaron con Megu "
                "y se incluye enlace al mensaje. Los administradores gestionan cada reporte con botones. "
                "Anti-abuso: un reporte por mensaje y usuario cada 24 h, máx. 5 por hora; no se puede reportar a administradores.",
    handlers=_handlers,
    commands=(
        CommandSpec("report", cmd_report, "Reporta el mensaje al que respondes.", "/report [motivo]", Permission.USER,
                    ("responde y /report spam", "responde y @admin publicidad"), scope="group", connectable=False),
        CommandSpec("reports", cmd_reports, "Lista los reportes abiertos o activa/desactiva el sistema.",
                    "/reports [on|off]", Permission.CHAT_ADMIN, ("/reports", "/reports off"), scope="group"),
    ),
)
