"""Actividad: mensajes por miembro y resumen semanal automático.

Solo se guardan contadores por (grupo, miembro, semana); nunca el contenido de los mensajes.
Semana = de lunes a domingo en la zona horaria del grupo.
"""
from __future__ import annotations

import html
import logging
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, TelegramError
from telegram.ext import ContextTypes, MessageHandler, filters

from core.command_handler import parse_command
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import Chat, ChatSettings, MessageActivity, Module as ModuleRow, User
from database.repositories.chats import is_module_enabled, mark_left
from database.repositories.settings import get_settings

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
CFG_TTL = 60.0
RETENTION_WEEKS = 8
TOP_SHOWN = 20
JOB_INTERVAL = 900          # el trabajo semanal se revisa cada 15 min
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def _now() -> datetime:  # separado para poder fijar la hora en las pruebas
    return datetime.now(timezone.utc)


@dataclass
class Cfg:
    module_on: bool
    summary_on: bool
    tz: ZoneInfo
    hour: int


def _tz(name: str | None, default: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or default)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def week_start_for(moment: datetime, tz: ZoneInfo) -> date:
    local = moment.astimezone(tz)
    return local.date() - timedelta(days=local.weekday())


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("activity_cfg", {}).pop(chat_id, None)


def _cfg_from(extra: dict, module_on: bool, default_tz: str) -> Cfg:
    return Cfg(module_on, bool(extra.get("weekly_summary", True)), _tz(extra.get("summary_tz"), default_tz),
               int(extra.get("summary_hour", 9)))


async def _cfg(context, chat) -> Cfg:
    cache = context.application.bot_data.setdefault("activity_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < CFG_TTL:
        return hit[1]
    default_tz = context.application.bot_data["config"].default_timezone
    async with context.application.bot_data["db"].session() as s:
        on = await is_module_enabled(s, chat.id, "activity")
        extra = (await get_settings(s, chat)).extra if on else {}
    cfg = _cfg_from(extra, on, default_tz)
    cache[chat.id] = (time.monotonic(), cfg)
    return cfg


# ------------------------------------------------------------------ conteo
async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None:
        return
    if msg.text and parse_command(msg.text):
        return  # los comandos no cuentan como conversación
    cfg = await _cfg(context, chat)
    if not cfg.module_on:
        return
    key = (chat.id, user.id, week_start_for(_now(), cfg.tz))
    context.application.bot_data.setdefault("activity_buffer", Counter())[key] += 1


async def flush_activity(app) -> None:
    """Vuelca el búfer en memoria a la base de datos (periódico y al apagar)."""
    buf: Counter = app.bot_data.get("activity_buffer")
    if not buf:
        return
    pending = dict(buf)
    buf.clear()
    failed = Counter()
    async with app.bot_data["db"].session() as s:
        for (chat_id, user_id, week), n in pending.items():
            try:
                async with s.begin_nested():
                    row = (await s.execute(select(MessageActivity).where(
                        MessageActivity.chat_id == chat_id, MessageActivity.user_id == user_id,
                        MessageActivity.week_start == week))).scalar_one_or_none()
                    if row is None:
                        s.add(MessageActivity(chat_id=chat_id, user_id=user_id, week_start=week, count=n))
                    else:
                        row.count += n
                    await s.flush()
            except IntegrityError:
                log.info("actividad: omitido (%s, %s): usuario o grupo desconocido", chat_id, user_id)
            except Exception:
                failed[(chat_id, user_id, week)] += n
                log.exception("actividad: no pude volcar un contador")
    for k, n in failed.items():  # no perder datos si falla la BD
        buf[k] += n


# ------------------------------------------------------------------ informe
def _name(first, last, username, uid) -> str:
    full = " ".join(x for x in (first, last) if x).strip()
    return E(full or (f"@{username}" if username else str(uid)))


async def weekly_rows(app, chat_id: int, week: date):
    async with app.bot_data["db"].session() as s:
        q = (select(MessageActivity.user_id, MessageActivity.count, User.first_name, User.last_name, User.username)
             .join(User, User.id == MessageActivity.user_id)
             .where(MessageActivity.chat_id == chat_id, MessageActivity.week_start == week)
             .order_by(MessageActivity.count.desc(), MessageActivity.user_id))
        return (await s.execute(q)).all()


def render_summary(rows, week: date, title: str | None = None, partial: bool = False) -> str:
    end = week + timedelta(days=6)
    total = sum(r.count for r in rows)
    head = f"📊 <b>{'Actividad de la semana' if partial else 'Resumen semanal'}</b> ({week:%d/%m} – {end:%d/%m/%Y})"
    if title:
        head += f"\n{E(title)}"
    lines = [head, f"{total} mensajes de {len(rows)} miembros" + (" (hasta ahora)" if partial else ""), ""]
    for i, r in enumerate(rows[:TOP_SHOWN], 1):
        pct = r.count * 100 // total if total else 0
        lines.append(f"{MEDALS.get(i, f'{i}.')} {_name(r.first_name, r.last_name, r.username, r.user_id)} — {r.count} ({pct}%)")
    if len(rows) > TOP_SHOWN:
        rest = rows[TOP_SHOWN:]
        lines.append(f"… y {len(rest)} más ({sum(r.count for r in rest)} mensajes)")
    return "\n".join(lines)


async def cmd_activity(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    cfg = await _cfg(context, chat)
    await flush_activity(context.application)  # incluir lo que aún está en memoria
    this_week = week_start_for(_now(), cfg.tz)
    last = bool(context.args) and context.args[0].lower() in ("last", "pasada", "anterior")
    week = this_week - timedelta(days=7) if last else this_week
    rows = await weekly_rows(context.application, chat.id, week)
    if not rows:
        await update.effective_message.reply_text("Aún no tengo mensajes registrados para esa semana.")
        return
    await update.effective_message.reply_text(render_summary(rows, week, partial=not last), parse_mode=HTML)


# ------------------------------------------------------------------ configuración
async def cmd_weeklysummary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    args = [a.lower() for a in context.args]
    default_tz = context.application.bot_data["config"].default_timezone
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, chat)
        extra = dict(st.extra)
        if args:
            if args[0] in ("on", "off"):
                extra["weekly_summary"] = args[0] == "on"
            elif args[0] == "tz" and len(args) == 2:
                try:
                    ZoneInfo(context.args[1])
                except (ZoneInfoNotFoundError, ValueError):
                    raise MeguError("Zona horaria desconocida. Usa un nombre IANA, p. ej. America/Managua.") from None
                extra["summary_tz"] = context.args[1]
            elif args[0] == "hour" and len(args) == 2 and args[1].isdigit() and 0 <= int(args[1]) <= 23:
                extra["summary_hour"] = int(args[1])
            else:
                raise MeguError("Uso: /weeklysummary [on|off | tz <zona> | hour <0-23>]")
            st.extra = extra
        cfg = _cfg_from(extra, True, default_tz)
    invalidate(context, chat.id)
    await msg.reply_text(
        f"Resumen semanal: <b>{'activado' if cfg.summary_on else 'desactivado'}</b>\n"
        f"Se publica los lunes a las {cfg.hour:02d}:00 (zona {E(cfg.tz.key)}).\n"
        "Ver la semana en curso: /activity · la anterior: /activity last", parse_mode=HTML)


# ------------------------------------------------------------------ trabajo semanal
async def weekly_job(context) -> None:
    app = context.application
    if "activity" not in app.bot_data["registry"].loaded_names():
        return
    now = _now()
    default_tz = app.bot_data["config"].default_timezone
    async with app.bot_data["db"].session() as s:
        chats = (await s.execute(select(Chat.id, Chat.title, ChatSettings.extra).join(ChatSettings, ChatSettings.chat_id == Chat.id)
                                 .where(Chat.is_present.is_(True)))).all()
        disabled = set((await s.execute(select(ModuleRow.chat_id).where(ModuleRow.name == "activity",
                                                                       ModuleRow.enabled.is_(False)))).scalars())
        cutoff = now.date() - timedelta(weeks=RETENTION_WEEKS)
        await s.execute(delete(MessageActivity).where(MessageActivity.week_start < cutoff))
    for chat_id, title, extra in chats:
        extra = extra or {}
        if chat_id in disabled or not extra.get("weekly_summary", True):
            continue
        tz = _tz(extra.get("summary_tz"), default_tz)
        local = now.astimezone(tz)
        this_monday = local.date() - timedelta(days=local.weekday())
        due = local >= datetime.combine(this_monday, datetime.min.time(), tzinfo=tz) + timedelta(hours=int(extra.get("summary_hour", 9)))
        last = extra.get("summary_last")
        if not due or last == str(this_monday):
            continue
        week = this_monday - timedelta(days=7)
        await flush_activity(app)
        rows = await weekly_rows(app, chat_id, week)
        try:
            if rows:
                await app.bot.send_message(chat_id, render_summary(rows, week, title), parse_mode=HTML)
        except Forbidden:
            async with app.bot_data["db"].session() as s:
                await mark_left(s, chat_id, "kicked")
            continue
        except TelegramError as exc:
            log.warning("resumen semanal: no pude enviar a %s (se reintentará): %s", chat_id, exc)
            continue
        async with app.bot_data["db"].session() as s:
            st = await s.get(ChatSettings, chat_id)
            st.extra = {**st.extra, "summary_last": str(this_monday)}
        invalidate(context, chat_id)


def _handlers(app):
    hooks = app.bot_data.setdefault("flush_hooks", [])
    if flush_activity not in hooks:
        hooks.append(flush_activity)
    if app.job_queue is not None:
        for old in app.job_queue.get_jobs_by_name("weekly_summary"):
            old.schedule_removal()
        app.job_queue.run_repeating(weekly_job, interval=JOB_INTERVAL, first=60, name="weekly_summary")
    return [(MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL & filters.UpdateType.MESSAGE, on_message), 11)]


G = "group"
MODULE = Module(
    name="activity",
    title="Actividad",
    description="Cuenta los mensajes de cada miembro por semana (solo contadores, nunca el contenido; los comandos no cuentan) "
                "y publica cada lunes el resumen de la semana anterior con el ranking de miembros. Semana = lunes a domingo "
                "en la zona horaria del grupo. Activado por defecto; los administradores pueden apagarlo o cambiar zona y hora. "
                "Se conservan 8 semanas.",
    handlers=_handlers,
    commands=(
        CommandSpec("activity", cmd_activity, "Mensajes por miembro: semana en curso (o la anterior con «last»).",
                    "/activity [last]", Permission.USER, ("/activity", "/activity last"), aliases=("weekly",), scope=G),
        CommandSpec("weeklysummary", cmd_weeklysummary, "Configura el resumen semanal automático (lunes por la mañana).",
                    "/weeklysummary [on|off | tz <zona> | hour <0-23>]", Permission.CHAT_ADMIN,
                    ("/weeklysummary off", "/weeklysummary tz America/Managua", "/weeklysummary hour 20"), scope=G),
    ),
)
