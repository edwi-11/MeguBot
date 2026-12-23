"""Traductor: /tr traduce texto (o el mensaje al que respondes) a otro idioma.

Nombre del módulo tomado de la Megu original; comportamiento INFERIDO. Usa MyMemory (gratis, con cuota diaria) o, si se
configura LIBRETRANSLATE_URL, tu propio servidor LibreTranslate.
"""
from __future__ import annotations

import html

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit
from services.cache import cached
from services.http import get_http
from services.translate import LANGS, MAX_CHARS, parse_lang, translate

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 5.0
CACHE_TTL = 600.0


async def cmd_tr(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    cfg = context.application.bot_data["config"]
    args = list(context.args)
    target = None
    if args:
        target = parse_lang(args[0])
        if target:
            args = args[1:]
    target = target or cfg.translate_default
    if target not in LANGS:
        target = "es"
    text = " ".join(args).strip() if args else ""
    if not text and msg.reply_to_message is not None:
        text = (msg.reply_to_message.text or msg.reply_to_message.caption or "").strip()
    if not text:
        raise MeguError("Uso: /tr [idioma] texto — o responde a un mensaje con /tr [idioma]. Idiomas: /trlangs")
    if len(text) > MAX_CHARS:
        raise MeguError(f"El texto es demasiado largo (máx. {MAX_CHARS} caracteres).")
    hit(context, f"tr:{update.effective_user.id}", COOLDOWN)
    client = get_http(context.application)
    result = await cached(context.application, ("tr", target, text), CACHE_TTL, lambda: translate(client, cfg, text, target))
    await msg.reply_text(f"🌐 <b>{E(LANGS[target])}</b>\n{E(result)}", parse_mode=HTML)


async def cmd_trlangs(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "<b>Idiomas</b> (código o nombre):\n" + " · ".join(f"<code>{c}</code> {E(n)}" for c, n in LANGS.items()), parse_mode=HTML)


U = Permission.USER
MODULE = Module(
    name="translate",
    title="Traductor",
    description="Traduce texto a otro idioma detectando el idioma de origen. Escribe /tr es hello world, o responde a un mensaje "
                "con /tr en. Sin idioma usa el predeterminado del bot. Usa MyMemory (gratis, cuota diaria) o tu propio "
                "servidor LibreTranslate; máx. 1000 caracteres y una pausa de 5 s por usuario. "
                "(Nombre tomado de la Megu original; comportamiento INFERIDO.)",
    commands=(
        CommandSpec("tr", cmd_tr, "Traduce un texto o el mensaje respondido.", "/tr [idioma] <texto> | responde y /tr [idioma]", U,
                    ("/tr en hola, ¿cómo estás?", "responde a un mensaje y /tr español"), aliases=("translate",)),
        CommandSpec("trlangs", cmd_trlangs, "Lista los idiomas disponibles.", "/trlangs", U),
    ),
)
