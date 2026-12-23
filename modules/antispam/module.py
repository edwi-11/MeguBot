"""Anti-Spam: detecta patrones típicos de spam y actúa (borra el mensaje y, si se configura, sanciona).

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO. Detecta: mensajes repetidos, menciones masivas,
enlaces de invitación a otros grupos y enlaces de recién llegados.
"""
from __future__ import annotations

import html
import logging
import re
import time
from collections import deque
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import MessageEntity, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.models import ChatMember
from database.repositories.chats import is_module_enabled
from database.repositories.settings import add_log, get_settings
from services.free import is_free
from services.sanction import parse_mode_args, sanction

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
TTL = 60.0
DUP_WINDOW = 60.0
MIN_DUP_LEN = 6
INVITE_RE = re.compile(r"(?:t|telegram)\.me/(?:\+|joinchat/)", re.I)
DEFAULTS = {"on": True, "dup": 3, "mentions": 6, "newlinks": 10, "invites": True, "mode": "delete", "dur": None}
OPTIONS = {"dup": "mensajes idénticos en 60 s", "mentions": "menciones en un mensaje",
           "newlinks": "minutos de espera para publicar enlaces tras llegar", "invites": "enlaces de invitación a otros grupos"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("antispam_cfg", {}).pop(chat_id, None)


async def _cfg(context, chat) -> dict | None:
    cache = context.application.bot_data.setdefault("antispam_cfg", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "antispam"):
            value = None
        else:
            raw = (await get_settings(s, chat)).extra.get("antispam")
            value = {**DEFAULTS, **raw} if raw and raw.get("on") else None   # sin configurar = apagado hasta /antispam on
    cache[chat.id] = (time.monotonic(), value)
    return value


def _has_link(msg) -> bool:
    return any(e.type in (MessageEntity.URL, MessageEntity.TEXT_LINK) for e in (msg.entities or ()) + (msg.caption_entities or ()))


def _urls(msg, text: str) -> list[str]:
    urls = [e.url for e in (msg.entities or ()) + (msg.caption_entities or ()) if e.type == MessageEntity.TEXT_LINK and e.url]
    return urls + [text]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _dup_count(context, chat_id: int, user_id: int, text: str) -> int:
    state = context.application.bot_data.setdefault("antispam_dups", {})
    if len(state) > 5000:
        state.clear()
    now = time.monotonic()
    dq = state.setdefault((chat_id, user_id), deque(maxlen=12))
    while dq and now - dq[0][0] > DUP_WINDOW:
        dq.popleft()
    dq.append((now, text))
    return sum(1 for _, t in dq if t == text)


async def _member_age_minutes(context, chat_id: int, user_id: int) -> float:
    async with context.application.bot_data["db"].session() as s:
        first = (await s.execute(select(ChatMember.first_seen).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id))).scalar_one_or_none()
    return 1e9 if first is None else (_now() - first).total_seconds() / 60


async def detect(update, context, cfg) -> str | None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    text = msg.text or msg.caption or ""
    ents = (msg.entities or ()) + (msg.caption_entities or ())
    if cfg["mentions"] and sum(1 for e in ents if e.type in (MessageEntity.MENTION, MessageEntity.TEXT_MENTION)) >= cfg["mentions"]:
        return "menciones masivas"
    if cfg["invites"] and any(INVITE_RE.search(u) for u in _urls(msg, text)):
        return "enlace de invitación a otro grupo"
    if cfg["dup"] and update.message is not None and len(text) >= MIN_DUP_LEN:
        if _dup_count(context, chat.id, user.id, _norm(text)) >= cfg["dup"]:
            return "mensajes repetidos"
    if cfg["newlinks"] and _has_link(msg) and await _member_age_minutes(context, chat.id, user.id) < cfg["newlinks"]:
        return "enlace de un miembro recién llegado"
    return None


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None or msg.is_automatic_forward:
        return
    cfg = await _cfg(context, chat)
    if cfg is None:
        return
    reason = await detect(update, context, cfg)
    if reason is None:
        return
    if await is_free(context, chat.id, user.id) or await get_permission(update, context) >= Permission.CHAT_ADMIN:
        return  # administradores y usuarios libres exentos (se comprueba solo si hay detección)
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("antispam: no pude borrar en %s: %s", chat.id, exc)
        return
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, chat.id, context.bot.id, user.id, "antispam", reason)
    try:
        note = await sanction(context, chat, user, cfg["mode"], cfg["dur"], f"spam: {reason}")
    except TelegramError as exc:
        log.info("antispam: no pude sancionar en %s: %s", chat.id, exc)
        note = None
    if note:
        await context.bot.send_message(chat.id, note, parse_mode=HTML)
    raise ApplicationHandlerStop


# ------------------------------------------------------------------ comandos
def _view(cfg: dict) -> str:
    on = cfg.get("on", False)
    mode = cfg["mode"] + (f" {cfg['dur']}" if cfg.get("dur") else "")
    lines = [f"🛡 <b>Anti-Spam: {'activado' if on else 'desactivado'}</b>", f"Acción: <b>{E(mode)}</b>"]
    for key, desc in OPTIONS.items():
        val = cfg[key]
        shown = ("sí" if val else "no") if key == "invites" else (str(val) if val else "no")
        lines.append(f"• {key}: <b>{shown}</b> — {desc}")
    lines.append("\nCambia con /antispam on|off, /antispamset <opción> <valor|off> y /antispammode <modo>.")
    return "\n".join(lines)


async def cmd_antispam(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    arg = context.args[0].lower() if context.args else ""
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cfg = {**DEFAULTS, "on": False, **(st.extra.get("antispam") or {})}
        if arg in ("on", "off"):
            cfg["on"] = arg == "on"
            st.extra = {**st.extra, "antispam": cfg}
            await add_log(s, update.effective_chat.id, update.effective_user.id, None, "antispam_config", arg)
        elif arg:
            raise MeguError("Uso: /antispam [on|off]")
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(_view(cfg), parse_mode=HTML)


async def cmd_antispamset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) != 2 or context.args[0].lower() not in OPTIONS:
        raise MeguError("Uso: /antispamset <" + "|".join(OPTIONS) + "> <valor|off>")
    key, raw = context.args[0].lower(), context.args[1].lower()
    if key == "invites":
        if raw not in ("on", "off"):
            raise MeguError("invites admite on u off.")
        val = raw == "on"
    elif raw in ("off", "0"):
        val = 0
    elif raw.isdigit() and 1 <= int(raw) <= (1440 if key == "newlinks" else 50) and not (key in ("dup", "mentions") and int(raw) < 2):
        val = int(raw)
    else:
        raise MeguError({"dup": "dup: entre 2 y 50 mensajes (o off).", "mentions": "mentions: entre 2 y 50 menciones (o off).",
                         "newlinks": "newlinks: entre 1 y 1440 minutos (o off)."}[key])
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cfg = {**DEFAULTS, "on": False, **(st.extra.get("antispam") or {}), key: val}
        st.extra = {**st.extra, "antispam": cfg}
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(_view(cfg), parse_mode=HTML)


async def cmd_antispammode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    mode, dur = parse_mode_args(list(context.args))
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cfg = {**DEFAULTS, "on": False, **(st.extra.get("antispam") or {}), "mode": mode, "dur": dur}
        st.extra = {**st.extra, "antispam": cfg}
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text(_view(cfg), parse_mode=HTML)


def _handlers(app):
    return [(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND & filters.ChatType.GROUPS & filters.UpdateType.MESSAGES, on_message), -4)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="antispam",
    title="Anti-Spam",
    description="Detecta spam típico y borra el mensaje (opcionalmente también advierte o sanciona): mensajes idénticos repetidos "
                "en 60 s, menciones masivas, enlaces de invitación a otros grupos y enlaces de miembros recién llegados. "
                "Apagado hasta que un administrador usa /antispam on. Administradores y usuarios Libres están exentos. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("antispam", cmd_antispam, "Muestra o activa/desactiva el anti-spam.", "/antispam [on|off]", A, ("/antispam on",), scope=G),
        CommandSpec("antispamset", cmd_antispamset, "Ajusta una detección (dup, mentions, newlinks, invites).",
                    "/antispamset <opción> <valor|off>", A, ("/antispamset dup 4", "/antispamset newlinks 30", "/antispamset invites off"), scope=G),
        CommandSpec("antispammode", cmd_antispammode, "Acción ante spam: delete, warn, kick, mute, ban, tmute, tban.",
                    "/antispammode <modo> [duración]", A, ("/antispammode delete", "/antispammode tmute 1h"), scope=G),
    ),
)
