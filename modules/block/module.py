"""Bloqueos: impedir tipos de contenido en un grupo (los mensajes que los incluyan se borran).

Nombre del módulo y de /block tomados de la Megu original; su comportamiento exacto es INFERIDO
(equivale al «lock» de otros bots de moderación).
"""
from __future__ import annotations

import html
import logging
import time

from telegram import MessageEntity, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, get_permission
from database.repositories.chats import is_module_enabled
from database.repositories.settings import add_log, get_settings
from services.free import is_free

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
CACHE_TTL = 60.0

# clave canónica -> (descripción, alias aceptados)
TYPES = {
    "sticker": ("stickers", ()),
    "gif": ("GIF animados", ("animacion", "animation")),
    "photo": ("fotos", ("foto", "imagen", "photo")),
    "video": ("vídeos", ("videos",)),
    "voice": ("notas de voz", ("voz", "audionota")),
    "audio": ("audios y música", ("musica",)),
    "document": ("archivos", ("archivo", "documento", "file")),
    "videonote": ("vídeos circulares", ("videonota", "circulo")),
    "url": ("enlaces", ("enlace", "link", "links", "enlaces")),
    "forward": ("reenviados", ("reenvio", "reenviado", "forwards")),
    "contact": ("contactos", ("contacto",)),
    "location": ("ubicaciones", ("ubicacion", "locacion")),
    "poll": ("encuestas", ("encuesta",)),
    "game": ("juegos", ("juego",)),
    "inline": ("mensajes por bots inline", ("via_bot", "viabot")),
}
ALIASES = {a: k for k, (_, al) in TYPES.items() for a in (k, *al)}
ALIASES.update({"stickers": "sticker", "gifs": "gif", "animaciones": "gif", "photos": "photo", "fotos": "photo",
                "videos": "video", "audios": "audio", "voces": "voice", "documents": "document", "archivos": "document",
                "documentos": "document", "files": "document", "videonotas": "videonote", "reenviados": "forward",
                "reenvios": "forward", "contactos": "contact", "ubicaciones": "location", "encuestas": "poll",
                "juegos": "game", "inline": "inline"})


def content_types(msg) -> set[str]:
    """Tipos de contenido presentes en un mensaje."""
    found = set()
    if msg.sticker:
        found.add("sticker")
    if msg.animation:
        found.add("gif")
    elif msg.document:  # los GIF también traen `document`: se clasifican solo como gif
        found.add("document")
    if msg.photo:
        found.add("photo")
    if msg.video:
        found.add("video")
    if msg.voice:
        found.add("voice")
    if msg.audio:
        found.add("audio")
    if msg.video_note:
        found.add("videonote")
    if msg.contact:
        found.add("contact")
    if msg.location or msg.venue:
        found.add("location")
    if msg.poll:
        found.add("poll")
    if msg.game:
        found.add("game")
    if msg.via_bot is not None:
        found.add("inline")
    if msg.forward_origin is not None and not msg.is_automatic_forward:
        found.add("forward")
    for ent in (msg.entities or ()) + (msg.caption_entities or ()):
        if ent.type in (MessageEntity.URL, MessageEntity.TEXT_LINK):
            found.add("url")
            break
    return found


def parse_types(args: list[str]) -> list[str]:
    out = []
    for a in args:
        key = ALIASES.get(a.lower().strip(",;"))
        if key is None:
            raise MeguError(f"Tipo desconocido: «{a}». Tipos: " + ", ".join(TYPES))
        if key not in out:
            out.append(key)
    return out


def invalidate(context, chat_id: int) -> None:
    context.application.bot_data.setdefault("block_cache", {}).pop(chat_id, None)


async def _blocked(context, chat) -> frozenset[str]:
    cache = context.application.bot_data.setdefault("block_cache", {})
    hit = cache.get(chat.id)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1]
    async with context.application.bot_data["db"].session() as s:
        if not await is_module_enabled(s, chat.id, "block"):
            value = frozenset()
        else:
            value = frozenset((await get_settings(s, chat)).extra.get("blocked", []))
    cache[chat.id] = (time.monotonic(), value)
    return value


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or user is None or user.is_bot or msg.sender_chat is not None or msg.is_automatic_forward:
        return
    blocked = await _blocked(context, chat)
    if not blocked:
        return
    hits = content_types(msg) & blocked
    if not hits:
        return
    if await is_free(context, chat.id, user.id) or await get_permission(update, context) >= Permission.CHAT_ADMIN:
        return  # libres y administradores exentos (se comprueba solo si hay coincidencia)
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("bloqueos: no pude borrar en %s: %s", chat.id, exc)
        return
    async with context.application.bot_data["db"].session() as s:
        await add_log(s, chat.id, context.bot.id, user.id, "block_delete", ",".join(sorted(hits)))
    raise ApplicationHandlerStop  # un mensaje borrado no debe activar triggers, notas ni contadores


async def cmd_block(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /block <tipo>… Tipos: " + ", ".join(TYPES))
    keys = parse_types(list(context.args))
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cur = list(st.extra.get("blocked", []))
        cur += [k for k in keys if k not in cur]
        st.extra = {**st.extra, "blocked": cur}
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "block", ",".join(keys))
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text("🚧 Bloqueado: " + ", ".join(TYPES[k][0] for k in keys) +
                                              ".\nSe borrarán los mensajes de usuarios que no sean administradores ni libres.")


async def cmd_unblock(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise MeguError("Uso: /unblock <tipo>… o /unblock todo")
    async with context.application.bot_data["db"].session() as s:
        st = await get_settings(s, update.effective_chat)
        cur = list(st.extra.get("blocked", []))
        if context.args[0].lower() in ("todo", "all"):
            keys = list(cur)
        else:
            keys = parse_types(list(context.args))
        st.extra = {**st.extra, "blocked": [k for k in cur if k not in keys]}
        await add_log(s, update.effective_chat.id, update.effective_user.id, None, "unblock", ",".join(keys))
    invalidate(context, update.effective_chat.id)
    await update.effective_message.reply_text("✅ Desbloqueado: " + (", ".join(TYPES[k][0] for k in keys) or "nada que desbloquear") + ".")


async def cmd_blocks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        cur = (await get_settings(s, update.effective_chat)).extra.get("blocked", [])
    lines = ["<b>Bloqueos de este grupo</b>"]
    lines += [f"{'🚫' if k in cur else '✅'} {E(k)} — {E(desc)}" for k, (desc, _) in TYPES.items()]
    lines.append("\n🚫 = bloqueado. Cambia con /block y /unblock.")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


def _handlers(app):
    return [(MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL & filters.UpdateType.MESSAGES, on_message), -5)]


A, G = Permission.CHAT_ADMIN, "group"
MODULE = Module(
    name="block",
    title="Bloqueos",
    description="Impide tipos de contenido en el grupo: stickers, GIF, fotos, vídeos, notas de voz, audios, archivos, vídeos circulares, "
                "enlaces, reenviados, contactos, ubicaciones, encuestas, juegos y mensajes inline. Los mensajes bloqueados se "
                "borran (también si se editan para añadirlo). Administradores y usuarios Libres están exentos. "
                "(Nombre y /block tomados de la Megu original; comportamiento exacto INFERIDO.)",
    handlers=_handlers,
    commands=(
        CommandSpec("block", cmd_block, "Bloquea uno o varios tipos de contenido.", "/block <tipo>…", A,
                    ("/block sticker gif", "/block enlaces reenviados"), scope=G),
        CommandSpec("unblock", cmd_unblock, "Desbloquea tipos de contenido (o «todo»).", "/unblock <tipo>… | todo", A,
                    ("/unblock sticker", "/unblock todo"), scope=G),
        CommandSpec("blocks", cmd_blocks, "Muestra qué tipos de contenido están bloqueados.", "/blocks", Permission.USER,
                    aliases=("blocklist",), scope=G),
    ),
)
