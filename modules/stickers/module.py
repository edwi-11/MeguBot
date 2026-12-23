"""Stickers: inspeccionar, descargar y enviar stickers de un pack.

La API de bots de Telegram NO permite buscar packs por tema: aquí se trabaja con packs cuyo nombre se conoce
(el de un sticker respondido o el de un enlace t.me/addstickers/<nombre>).
"""
from __future__ import annotations

import html
import io
import random

from telegram import InputSticker, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 2.0
PACK_LIMIT = 120      # máximo de Telegram por pack de stickers normales
MAX_PACKS = 20


def _replied_sticker(update):
    r = update.effective_message.reply_to_message
    if r is None or r.sticker is None:
        raise MeguError("Responde a un sticker con este comando.")
    return r.sticker


async def cmd_stickerid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    st = _replied_sticker(update)
    lines = [f"File ID: <code>{E(st.file_id)}</code>", f"ID único: <code>{E(st.file_unique_id)}</code>"]
    if st.emoji:
        lines.append(f"Emoji: {E(st.emoji)}")
    lines.append(f"Pack: <code>{E(st.set_name)}</code>" if st.set_name else "Pack: ninguno")
    kind = "animado" if st.is_animated else "de vídeo" if st.is_video else "estático"
    lines.append(f"Tipo: {kind}")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_getsticker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    st = _replied_sticker(update)
    hit(context, f"stk:{update.effective_user.id}", COOLDOWN)
    data = bytes(await (await context.bot.get_file(st.file_id)).download_as_bytearray())
    ext = "tgs" if st.is_animated else "webm" if st.is_video else "webp"
    doc = io.BytesIO(data)
    doc.name = f"sticker.{ext}"
    await update.effective_message.reply_document(doc, caption=f"Sticker original (.{ext})")


async def _set_name(update, context) -> str:
    if context.args:
        name = context.args[0].split("/")[-1]  # admite enlaces t.me/addstickers/<nombre>
        return name
    r = update.effective_message.reply_to_message
    if r is not None and r.sticker is not None and r.sticker.set_name:
        return r.sticker.set_name
    raise MeguError("Indica el nombre del pack (o un enlace t.me/addstickers/…) o responde a un sticker de ese pack.")


async def _get_set(context, name: str):
    try:
        return await context.bot.get_sticker_set(name)
    except BadRequest:
        raise MeguError(f"No existe el pack «{name}».") from None


async def cmd_stickerpack(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = await _set_name(update, context)
    hit(context, f"stk:{update.effective_user.id}", COOLDOWN)
    s = await _get_set(context, name)
    emojis = "".join(dict.fromkeys(st.emoji for st in s.stickers if st.emoji))[:30]
    await update.effective_message.reply_text(
        f"<b>{E(s.title)}</b>\nNombre: <code>{E(s.name)}</code>\nStickers: {len(s.stickers)}\n{emojis}\n"
        f"https://t.me/addstickers/{E(s.name)}", parse_mode=HTML, disable_web_page_preview=True)


async def cmd_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/sticker <pack> [emoji|número]: envía uno aleatorio, el de ese emoji o el n.º indicado."""
    if not context.args:
        raise MeguError("Uso: /sticker <pack> [emoji | número]. Ejemplo: /sticker HotCherry 😂")
    name, filt = context.args[0].split("/")[-1], " ".join(context.args[1:]).strip()
    hit(context, f"stk:{update.effective_user.id}", COOLDOWN)
    s = await _get_set(context, name)
    pool = s.stickers
    if filt.isdigit():
        n = int(filt)
        if not 1 <= n <= len(pool):
            raise MeguError(f"Ese pack tiene {len(pool)} stickers.")
        pick = pool[n - 1]
    elif filt:
        pool = [st for st in pool if st.emoji and filt in st.emoji]
        if not pool:
            raise MeguError(f"Ningún sticker de «{name}» usa {filt}.")
        pick = random.choice(pool)
    else:
        pick = random.choice(pool)
    await update.effective_message.reply_sticker(pick.file_id)


def _is(error: BadRequest, *codes: str) -> bool:
    text = error.message.lower().replace(" ", "_")
    return any(c in text for c in codes)


async def _find_set(context, name: str):
    """El pack, o None si todavía no existe."""
    try:
        return await context.bot.get_sticker_set(name)
    except BadRequest as e:
        if _is(e, "stickerset_invalid"):
            return None
        raise


async def _save_to_pack(context, user, kind: str, sticker: InputSticker) -> tuple[str, bool]:
    """Guarda el sticker en el primer pack con espacio; lo crea si hace falta. Devuelve (nombre, creado).

    El nombre del pack sale del comando y el ID del usuario, así que no hace falta guardar nada en la base de datos."""
    for n in range(1, MAX_PACKS + 1):
        number = "" if n == 1 else str(n)
        name = f"{kind}{number}_{user.id}_by_{context.bot.username}"
        pack = await _find_set(context, name)
        if pack is None:
            suffix = f" {kind} pack" + (f" {number}" if number else "")
            title = (user.first_name or str(user.id))[:64 - len(suffix)] + suffix
            await context.bot.create_new_sticker_set(user.id, name, title, [sticker])
            return name, True
        if len(pack.stickers) < PACK_LIMIT:
            await context.bot.add_sticker_to_set(user.id, name, sticker)
            return name, False
    raise MeguError("Todos tus packs están llenos.")


async def _take(update: Update, context: ContextTypes.DEFAULT_TYPE, kind: str) -> None:
    msg, user = update.effective_message, update.effective_user
    if msg.sender_chat is not None:
        raise MeguError("No puedo crear packs para canales ni administradores anónimos.")
    st = _replied_sticker(update)
    if st.type != "regular":
        raise MeguError("Solo puedo guardar stickers normales (no máscaras ni emojis personalizados).")
    hit(context, f"stk:{user.id}", COOLDOWN)
    fmt = "animated" if st.is_animated else "video" if st.is_video else "static"
    emoji = context.args[0] if context.args else st.emoji or "🙂"
    try:
        name, created = await _save_to_pack(context, user, kind, InputSticker(st.file_id, [emoji], fmt))
    except Forbidden:
        raise MeguError("Primero abre mi chat privado, envía /start y vuelve a intentarlo.") from None
    except BadRequest as e:
        if _is(e, "peer_id_invalid", "user_not_found", "bot_was_blocked"):
            raise MeguError("Primero abre mi chat privado, envía /start y vuelve a intentarlo.") from None
        if _is(e, "emoji"):
            raise MeguError("Ese emoji no es válido.") from None
        raise MeguError(f"Telegram no permitió guardar el sticker: {e.message}") from None
    done = "Pack creado y sticker guardado" if created else "Sticker guardado"
    await msg.reply_text(f'{done}: <a href="https://t.me/addstickers/{E(name)}">ver pack</a>', parse_mode=HTML)


async def cmd_kang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _take(update, context, "kang")


async def cmd_steal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _take(update, context, "steal")


U = Permission.USER
MODULE = Module(
    name="stickers",
    title="Stickers",
    description="Herramientas de stickers. Aviso: Telegram no permite a los bots buscar packs por tema, así que se usan "
                "packs de nombre conocido (el de un sticker respondido o un enlace t.me/addstickers/…). "
                "Búsqueda por emoji dentro de un pack incluida.",
    commands=(
        CommandSpec("kang", cmd_kang, "Guarda un sticker en tu kang pack (respondiendo a él).", "/kang [emoji]", U,
                    ("responde a un sticker y /kang", "responde a un sticker y /kang 🔥")),
        CommandSpec("steal", cmd_steal, "Guarda un sticker en tu steal pack (respondiendo a él).", "/steal [emoji]", U,
                    ("responde a un sticker y /steal",)),
        CommandSpec("stickerid", cmd_stickerid, "ID, emoji y pack de un sticker (respondiendo a él).", "/stickerid", U,
                    ("responde a un sticker y /stickerid",)),
        CommandSpec("getsticker", cmd_getsticker, "Descarga el archivo original de un sticker.", "/getsticker", U,
                    ("responde a un sticker y /getsticker",)),
        CommandSpec("stickerpack", cmd_stickerpack, "Información de un pack.", "/stickerpack [pack]", U,
                    ("/stickerpack HotCherry", "responde a un sticker y /stickerpack")),
        CommandSpec("sticker", cmd_sticker, "Envía un sticker de un pack (aleatorio, por emoji o por número).",
                    "/sticker <pack> [emoji|n]", U, ("/sticker HotCherry", "/sticker HotCherry 😂", "/sticker HotCherry 3")),
    ),
)
