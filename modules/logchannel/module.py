"""Canal Log: copia el registro de acciones de moderación de un grupo a un canal.

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO. Funciona leyendo el registro de acciones
(`admin_logs`) cada 30 s y enviando las novedades al canal en un solo mensaje, así cubre todos los módulos sin tocarlos.
"""
from __future__ import annotations

import html
import logging

from sqlalchemy import func, select
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, TelegramError
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import AdminLog, Chat, ChatSettings, User
from database.repositories.settings import get_settings
from modules.settings.module import is_admin_of

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
JOB_INTERVAL = 30
BATCH = 15
MAX_CHARS = 3500
LABELS = {
    "ban": "BAN", "tban": "BAN TEMPORAL", "kick": "EXPULSIÓN", "mute": "SILENCIO", "tmute": "SILENCIO TEMPORAL", "unban": "DESBLOQUEO",
    "unmute": "FIN DE SILENCIO", "promote": "ASCENSO", "demote": "DEGRADACIÓN", "pin": "FIJADO", "unpinall": "DESFIJAR TODO",
    "setchattitle": "TÍTULO DEL GRUPO", "setchatphoto": "FOTO DEL GRUPO", "purge": "PURGA", "delacc": "CUENTAS ELIMINADAS",
    "warn": "ADVERTENCIA", "unwarn": "ADVERTENCIA RETIRADA", "resetwarns": "ADVERTENCIAS REINICIADAS",
    "blacklist_delete": "LISTA NEGRA", "addblacklist": "LISTA NEGRA +", "unblacklist": "LISTA NEGRA −",
    "block_delete": "BLOQUEO DE CONTENIDO", "block": "BLOQUEO +", "unblock": "BLOQUEO −", "free": "USUARIO LIBRE", "unfree": "LIBRE RETIRADO",
    "report": "REPORTE", "report_resolved": "REPORTE RESUELTO", "report_dismissed": "REPORTE DESCARTADO",
    "joinfed": "UNIÓN A FEDERACIÓN", "leavefed": "SALIDA DE FEDERACIÓN", "module_on": "MÓDULO ACTIVADO", "module_off": "MÓDULO DESACTIVADO",
    "disable": "COMANDO DESACTIVADO", "enable": "COMANDO ACTIVADO", "autodelete": "BORRADO AUTOMÁTICO", "cleaner": "CLEANER", "antispam": "ANTI-SPAM", "blsticker": "STICKER PROHIBIDO",
}


def _label(action: str) -> str:
    if action in LABELS:
        return LABELS[action]
    if action.startswith("flood_"):
        return f"FLOOD ({action[6:]})"
    if action.startswith("warn_"):
        return f"LÍMITE DE ADVERTENCIAS ({action[5:]})"
    if action.startswith("settings_"):
        return f"AJUSTES ({action[9:]})"
    return action.upper()


def _fmt(entry, names: dict[int, str], bot_id: int) -> str:
    def who(uid):
        return "Megu" if uid == bot_id else E(names.get(uid, str(uid)))

    lines = [f"<b>#{E(_label(entry.action))}</b> · {entry.created_at:%d/%m %H:%M} UTC"]
    if entry.actor_id:
        lines.append(f"👮 {who(entry.actor_id)}")
    if entry.target_id:
        lines.append(f"👤 {who(entry.target_id)} (<code>{entry.target_id}</code>)")
    if entry.details:
        lines.append(f"📝 {E(entry.details[:200])}")
    return "\n".join(lines)


async def _names(app, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    async with app.bot_data["db"].session() as s:
        users = (await s.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {u.id: (" ".join(x for x in (u.first_name, u.last_name) if x) or (f"@{u.username}" if u.username else str(u.id))) for u in users}


async def log_job(context) -> None:
    app = context.application
    if "logchannel" not in app.bot_data["registry"].loaded_names():
        return
    async with app.bot_data["db"].session() as s:
        rows = (await s.execute(select(Chat.id, Chat.title, ChatSettings.extra).join(ChatSettings, ChatSettings.chat_id == Chat.id)
                                .where(Chat.is_present.is_(True)))).all()
    for chat_id, title, extra in rows:
        extra = extra or {}
        channel, last = extra.get("log_channel"), int(extra.get("log_last", 0))
        if not channel:
            continue
        async with app.bot_data["db"].session() as s:
            entries = (await s.execute(select(AdminLog).where(AdminLog.chat_id == chat_id, AdminLog.id > last)
                                       .order_by(AdminLog.id).limit(BATCH))).scalars().all()
        if not entries:
            continue
        names = await _names(app, {i for e in entries for i in (e.actor_id, e.target_id) if i})
        parts, size, sent = [], 0, []
        for e in entries:
            text = _fmt(e, names, app.bot.id)
            if parts and size + len(text) > MAX_CHARS:
                break
            parts.append(text)
            sent.append(e)
            size += len(text) + 2
        try:
            await app.bot.send_message(channel, f"📋 <b>{E(title or str(chat_id))}</b>\n\n" + "\n\n".join(parts), parse_mode=HTML)
        except (Forbidden, BadRequest) as exc:  # canal borrado o sin permisos: se desvincula y se avisa al grupo
            log.info("canal log: sin acceso a %s: %s", channel, exc)
            async with app.bot_data["db"].session() as s:
                st = await s.get(ChatSettings, chat_id)
                st.extra = {k: v for k, v in st.extra.items() if k not in ("log_channel", "log_last")}
            try:
                await app.bot.send_message(chat_id, "⚠️ He perdido el acceso al canal de registro y lo he desvinculado. "
                                                    "Vuelve a vincularlo con /setlog.")
            except TelegramError:
                pass
            continue
        except TelegramError as exc:
            log.warning("canal log: no pude enviar a %s (se reintentará): %s", channel, exc)
            continue
        async with app.bot_data["db"].session() as s:
            st = await s.get(ChatSettings, chat_id)
            st.extra = {**st.extra, "log_last": sent[-1].id}


async def _resolve_channel(update, context) -> int:
    msg = update.effective_message
    reply = msg.reply_to_message
    origin = getattr(reply, "forward_origin", None) if reply is not None else None
    if origin is not None and getattr(origin, "type", None) == "channel":
        return origin.chat.id
    if context.args:
        ref = context.args[0]
        chat = await context.bot.get_chat(int(ref) if ref.lstrip("-").isdigit() else ref)
        if chat.type != "channel":
            raise MeguError("Ese chat no es un canal.")
        return chat.id
    raise MeguError("Uso: /setlog <ID o @canal>, o responde a un mensaje reenviado desde el canal con /setlog.\n"
                    "Antes, añádeme al canal como administradora con permiso para publicar.")


async def cmd_setlog(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, user = update.effective_chat, update.effective_user
    try:
        channel = await _resolve_channel(update, context)
    except BadRequest:
        raise MeguError("No encuentro ese canal. ¿Estoy dentro de él?") from None
    if not await is_admin_of(context, channel, user.id):
        raise MeguError("Solo los administradores del canal pueden vincularlo como canal de registro.")
    try:
        await context.bot.send_message(channel, f"✅ Este canal recibirá el registro de acciones de «{chat.title}».")
    except TelegramError:
        raise MeguError("No puedo escribir en ese canal. Hazme administradora con permiso para publicar mensajes.") from None
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, chat)
        newest = (await s.execute(select(func.max(AdminLog.id)).where(AdminLog.chat_id == chat.id))).scalar_one() or 0
        st.extra = {**st.extra, "log_channel": channel, "log_last": newest}   # solo se envía lo que ocurra desde ahora
    await update.effective_message.reply_text("📋 Canal de registro vinculado. Recibirá las acciones de moderación nuevas de este grupo.")


async def cmd_unsetlog(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        if "log_channel" not in st.extra:
            raise MeguError("Este grupo no tiene canal de registro.")
        st.extra = {k: v for k, v in st.extra.items() if k not in ("log_channel", "log_last")}
    await update.effective_message.reply_text("Canal de registro desvinculado.")


async def cmd_logchannel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        ch = (await get_settings(s, update.effective_chat)).extra.get("log_channel")
    await update.effective_message.reply_text(f"Canal de registro: <code>{ch}</code>" if ch else "Este grupo no tiene canal de registro. Usa /setlog.",
                                              parse_mode=HTML)


def _handlers(app):
    if app.job_queue is not None:
        for old in app.job_queue.get_jobs_by_name("log_channel"):
            old.schedule_removal()
        app.job_queue.run_repeating(log_job, interval=JOB_INTERVAL, first=20, name="log_channel")
    return []


O, A, G = Permission.CHAT_OWNER, Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="logchannel",
    title="Canal Log",
    description="Envía a un canal el registro de acciones de moderación del grupo (bans, silencios, advertencias, borrados por "
                "lista negra y bloqueos, cambios de ajustes…) agrupadas cada 30 s. Solo el propietario del grupo vincula el canal "
                "y quien lo vincula debe ser administrador del canal. Solo se envía lo ocurrido después de vincularlo. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("setlog", cmd_setlog, "Vincula un canal como registro del grupo.", "/setlog <ID o @canal> | responde a un reenvío del canal", O,
                    ("/setlog -1001234567890", "responde a un mensaje reenviado del canal y /setlog"), scope=G),
        CommandSpec("unsetlog", cmd_unsetlog, "Desvincula el canal de registro.", "/unsetlog", O, scope=G),
        CommandSpec("logchannel", cmd_logchannel, "Muestra el canal de registro.", "/logchannel", A, scope=G),
    ),
)
