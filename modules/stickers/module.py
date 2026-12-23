"""Stickers: inspeccionar, descargar y enviar stickers de un pack.

La API de bots de Telegram NO permite buscar packs por tema: aquí se trabaja con packs cuyo nombre se conoce
(el de un sticker respondido o el de un enlace t.me/addstickers/<nombre>).
"""
from __future__ import annotations

import html
import io
import random

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 2.0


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


U = Permission.USER
MODULE = Module(
    name="stickers",
    title="Stickers",
    description="Herramientas de stickers. Aviso: Telegram no permite a los bots buscar packs por tema, así que se usan "
                "packs de nombre conocido (el de un sticker respondido o un enlace t.me/addstickers/…). "
                "Búsqueda por emoji dentro de un pack incluida.",
    commands=(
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
