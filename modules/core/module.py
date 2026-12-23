from __future__ import annotations

import html
import logging
import platform

import telegram
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, ChatMemberHandler, ContextTypes, MessageHandler, TypeHandler, filters

import config as cfg
from core.errors import ModuleError
from core.modules import CommandSpec, Module, ModuleRegistry
from core.permissions import Permission

from . import help_text as ht
from .tracking import on_migrate, on_my_chat_member, track_update

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
MAX_LEN = 4000


def _registry(context) -> ModuleRegistry:
    return context.application.bot_data["registry"]


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """Divide un texto en trozos <= limit cortando por párrafos."""
    parts, cur = [], ""
    for block in text.split("\n\n"):
        if len(block) > limit:  # bloque gigante: cortar por líneas
            lines, block_parts, tmp = block.split("\n"), [], ""
            for ln in lines:
                if len(tmp) + len(ln) + 1 > limit and tmp:
                    block_parts.append(tmp)
                    tmp = ""
                tmp += ln + "\n"
            block_parts.append(tmp.rstrip("\n"))
        else:
            block_parts = [block]
        for b in block_parts:
            if cur and len(cur) + len(b) + 2 > limit:
                parts.append(cur)
                cur = b
            else:
                cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        parts.append(cur)
    return parts


async def _send_help(update: Update, context: ContextTypes.DEFAULT_TYPE, topic: str | None) -> None:
    reg = _registry(context)
    msg = update.effective_message
    if topic:
        mod = reg.find(topic)
        if mod is None:
            names = ", ".join(m.title for m in reg.all())
            await msg.reply_text(f"No encuentro el módulo «{topic}». Módulos disponibles: {names}.")
            return
        chunks = split_message(ht.render_module(mod))
        for i, chunk in enumerate(chunks):
            await msg.reply_text(chunk, parse_mode=HTML, reply_markup=ht.back_keyboard() if i == len(chunks) - 1 else None)
        return
    await msg.reply_text(ht.render_main(reg), parse_mode=HTML, reply_markup=ht.main_keyboard(reg))


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    if chat.type != "private":
        await msg.reply_text("¡Estoy activa! Usa /help para ver lo que puedo hacer. 💥")
        return
    payload = context.args[0] if context.args else ""
    if payload.startswith("help"):
        topic = payload[5:] if payload.startswith("help_") else None
        await _send_help(update, context, topic or None)
        return
    if payload.startswith("rules_") and payload[6:].lstrip("-").isdigit() and "rules" in _registry(context).loaded_names():
        from modules.rules.module import send_rules

        if not await send_rules(context, chat.id, int(payload[6:])):
            await msg.reply_text("Ese grupo no tiene reglas (o el módulo está desactivado).")
        return
    if payload.startswith("settings_") and payload[9:].lstrip("-").isdigit() and "settings" in _registry(context).loaded_names():
        from modules.settings.module import open_settings

        await open_settings(update, context, int(payload[9:]))
        return
    user = update.effective_user
    text = (
        f"¡Hola, <b>{E(user.first_name)}</b>! Soy <b>Megu</b>, un bot modular para administrar grupos "
        "y divertirse en ellos. 💥\n\nUsa /help para ver mis módulos o añádeme a tu grupo como administradora."
    )
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("📚 Ayuda", callback_data="help:main"),
                                InlineKeyboardButton("ℹ️ Acerca de", callback_data="about")]])
    await msg.reply_text(text, parse_mode=HTML, reply_markup=kb)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    topic = " ".join(context.args) if context.args else None
    if chat.type != "private":
        link = f"https://t.me/{context.bot.username}?start=help" + (f"_{ht.E(topic.lower().replace(' ', ''))}" if topic else "")
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📚 Abrir ayuda en privado", url=link)]])
        await msg.reply_text("Te envío la ayuda por privado para no llenar el grupo.", reply_markup=kb)
        return
    await _send_help(update, context, topic)


def _about_text(config) -> str:
    lines = [
        f"<b>{cfg.BOT_NAME}</b> v{cfg.VERSION} — Explosions! 💥",
        "Bot modular de administración y entretenimiento para Telegram.",
        "",
        f"• Python {platform.python_version()} · python-telegram-bot {telegram.__version__}",
    ]
    if config.developers:
        lines.append(f"• Desarrollador: {E(config.developers)}")
    if config.support_chat:
        lines.append(f"• Soporte: {E(config.support_chat)}")
    if config.source_url:
        lines.append(f"• Código fuente: {E(config.source_url)}")
    return "\n".join(lines)


async def cmd_about(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        _about_text(context.application.bot_data["config"]), parse_mode=HTML, disable_web_page_preview=True
    )


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    lines: list[str] = []
    reply = msg.reply_to_message
    if reply is not None and reply.from_user is not None:
        origin = getattr(reply, "forward_origin", None)
        lines.append(f"Usuario: <code>{reply.from_user.id}</code>")
        sender = getattr(origin, "sender_user", None)
        if sender is not None:
            lines.append(f"Reenviado originalmente por: <code>{sender.id}</code>")
        lines.append(f"Mensaje: <code>{reply.message_id}</code>")
    else:
        lines.append(f"Tu ID: <code>{user.id}</code>")
    if chat.type != "private":
        lines.append(f"Chat: <code>{chat.id}</code>")
    lines.append(f"ID de este mensaje: <code>{msg.message_id}</code>")
    await msg.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_modules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    reg = _registry(context)
    loaded = set(reg.loaded_names())
    rows = [f"{'🟢' if n in loaded else '⚪️'} {n}" for n in reg.available()]
    await update.effective_message.reply_text("<b>Módulos</b>\n" + "\n".join(rows), parse_mode=HTML)


async def cmd_load(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise ModuleError("Uso: /load nombre_del_modulo")
    mod = _registry(context).load(context.args[0])
    await update.effective_message.reply_text(f"Módulo «{mod.title}» cargado.")


async def cmd_unload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        raise ModuleError("Uso: /unload nombre_del_modulo")
    _registry(context).unload(context.args[0])
    await update.effective_message.reply_text(f"Módulo «{context.args[0].lower()}» descargado.")


async def help_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    reg = _registry(context)
    data = q.data or ""
    if data == "about":
        await q.edit_message_text(_about_text(context.application.bot_data["config"]), parse_mode=HTML,
                                  disable_web_page_preview=True)
        await q.answer()
        return
    key = data.split(":", 1)[1] if ":" in data else "main"
    if key == "main":
        await q.edit_message_text(ht.render_main(reg), parse_mode=HTML, reply_markup=ht.main_keyboard(reg))
    else:
        mod = reg.find(key)
        if mod is None:
            await q.answer("Ese módulo ya no está cargado.", show_alert=True)
            return
        chunks = split_message(ht.render_module(mod))
        await q.edit_message_text(chunks[0], parse_mode=HTML, reply_markup=ht.back_keyboard() if len(chunks) == 1 else None)
        for i, extra in enumerate(chunks[1:], 1):
            await q.message.reply_text(extra, parse_mode=HTML, reply_markup=ht.back_keyboard() if i == len(chunks) - 1 else None)
    await q.answer()


def _handlers(app: Application):
    return [
        (TypeHandler(Update, track_update, block=True), -10),
        (ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER), 0),
        (MessageHandler(filters.StatusUpdate.MIGRATE, on_migrate), -9),
        (CallbackQueryHandler(help_callback, pattern=r"^(help:.*|about)$"), 0),
    ]


MODULE = Module(
    name="core",
    title="Core",
    description="Núcleo de Megu: inicio, ayuda, información y gestión de módulos.",
    can_disable=False,
    can_unload=False,
    help_hidden=True,
    handlers=_handlers,
    commands=(
        CommandSpec("start", cmd_start, "Mensaje de bienvenida e información inicial.", "/start", examples=("/start",)),
        CommandSpec("help", cmd_help, "Ayuda general o documentación de un módulo.", "/help [módulo]",
                    examples=("/help", "/help admin", "!help notes")),
        CommandSpec("about", cmd_about, "Información sobre Megu, versión y enlaces.", "/about", examples=("/about",)),
        CommandSpec("id", cmd_id, "Muestra los IDs de usuario, chat y mensaje.", "/id (respondiendo a un mensaje: su autor)",
                    examples=("/id", "responde a un mensaje con /id")),
        CommandSpec("modules", cmd_modules, "Lista los módulos disponibles y cuáles están cargados.", "/modules",
                    Permission.SUDO, aliases=("listmodules",), examples=("/modules",)),
        CommandSpec("load", cmd_load, "Carga un módulo en caliente.", "/load módulo", Permission.BOT_OWNER,
                    examples=("/load anime",)),
        CommandSpec("unload", cmd_unload, "Descarga un módulo en caliente.", "/unload módulo", Permission.BOT_OWNER,
                    examples=("/unload anime",)),
    ),
)
