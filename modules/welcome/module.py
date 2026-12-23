"""Welcome y Goodbye: mensajes personalizables con multimedia, variables, botones y limpieza."""
from __future__ import annotations

import html
import logging

from telegram import InlineKeyboardButton, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from core.connection import dest_chat_id
from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.repositories.chats import is_module_enabled
from database.repositories.settings import get_greeting, get_settings
from helpers.formatting import VARIABLES, md_to_html, render
from helpers.media import Saved, extract_saved, send_saved
from helpers.moderation import apply_action, lift_restrictions
from helpers.targets import mention_user

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
DEFAULTS = {"welcome": "¡Bienvenido/a {mention} a <b>{chatname}</b>! 💥", "goodbye": "Hasta luego, {first}. 👋"}
NAMES = {"welcome": "bienvenida", "goodbye": "despedida"}
ON, OFF = {"on", "yes", "si", "sí", "true", "1"}, {"off", "no", "false", "0"}


def _db(context):
    return context.application.bot_data["db"]


def _saved_of(row, kind: str) -> Saved:
    if row is None or (row.text is None and not row.file_id):
        return Saved(DEFAULTS[kind], "text", None, [])
    return Saved(row.text, row.content_type, row.file_id, row.buttons or [])


def _flag(arg: str) -> bool:
    a = arg.lower()
    if a in ON:
        return True
    if a in OFF:
        return False
    raise MeguError("Usa «on» u «off».")


# ------------------------------------------------------------------ comandos genéricos
def _make_toggle(kind: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, msg = update.effective_chat, update.effective_message
        arg = (context.args[0].lower() if context.args else "")
        async with _db(context).session() as s:
            if arg in ON | OFF:
                row = await get_greeting(s, chat, kind, create=True)
                row.enabled = arg in ON
                await msg.reply_text(f"{NAMES[kind].capitalize()} {'activada' if row.enabled else 'desactivada'}.")
                return
            row = await get_greeting(s, chat, kind)
            st = await get_settings(s, chat)
            enabled = True if row is None else row.enabled
            clean = bool(row and row.clean_previous)
            mute = st.extra.get("welcome_mute", "off")
            saved = _saved_of(row, kind)
        if arg == "noformat":  # texto crudo para copiar y editar
            raw = f"[{saved.content_type}] " + (saved.text or "")
            await msg.reply_text(E(raw), parse_mode=None)
            return
        head = (f"<b>{NAMES[kind].capitalize()}</b>: {'activada' if enabled else 'desactivada'}.")
        if kind == "welcome":
            head += f"\nLimpiar anterior: {'sí' if clean else 'no'} · Silenciar al entrar: {mute}"
        head += "\nAsí se ve ahora:"
        await msg.reply_text(head, parse_mode=HTML)
        text = render(saved.text or "", update.effective_user, chat, await _count(context, chat))
        await send_saved(context.bot, dest_chat_id(update), saved, text)

    return cmd


def _make_set(kind: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, msg = update.effective_chat, update.effective_message
        saved = extract_saved(msg, getattr(context, "raw_args", ""))
        render(saved.text or "", update.effective_user, chat, 0)  # valida variables
        async with _db(context).session() as s:
            row = await get_greeting(s, chat, kind, create=True)
            row.text, row.content_type, row.file_id, row.buttons = saved.text, saved.content_type, saved.file_id, saved.buttons
        await msg.reply_text(f"{NAMES[kind].capitalize()} actualizada ({saved.content_type}"
                             f"{', ' + str(sum(len(r) for r in saved.buttons)) + ' botones' if saved.buttons else ''}).")

    return cmd


def _make_reset(kind: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        async with _db(context).session() as s:
            row = await get_greeting(s, update.effective_chat, kind)
            if row is not None:
                row.text = row.file_id = row.buttons = None
                row.content_type = "text"
        await update.effective_message.reply_text(f"{NAMES[kind].capitalize()} restablecida al mensaje por defecto.")

    return cmd


async def cmd_cleanwelcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    async with _db(context).session() as s:
        row = await get_greeting(s, chat, "welcome", create=True)
        if not context.args:
            await msg.reply_text(f"Limpieza de bienvenidas anteriores: {'activada' if row.clean_previous else 'desactivada'}.")
            return
        row.clean_previous = _flag(context.args[0])
        state = row.clean_previous
    await msg.reply_text(f"Limpieza de bienvenidas anteriores {'activada' if state else 'desactivada'}.")


async def cmd_cleanservice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    async with _db(context).session() as s:
        st = await get_settings(s, chat)
        if not context.args:
            await msg.reply_text(f"Eliminación de mensajes de servicio: {'activada' if st.clean_service else 'desactivada'}.")
            return
        st.clean_service = _flag(context.args[0])
        state = st.clean_service
    context.application.bot_data.setdefault("service_cfg", {}).pop(chat.id, None)
    await msg.reply_text(f"Eliminación de mensajes de servicio {'activada' if state else 'desactivada'}.")


async def cmd_welcomemute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg = update.effective_chat, update.effective_message
    async with _db(context).session() as s:
        st = await get_settings(s, chat)
        cur = st.extra.get("welcome_mute", "off")
        if not context.args:
            await msg.reply_text(f"Silenciar a los nuevos miembros: {cur}. Usa /welcomemutehelp.")
            return
        mode = context.args[0].lower()
        if mode not in ("off", "button"):
            raise MeguError("Modos: off | button")
        st.extra = {**st.extra, "welcome_mute": mode}
    await msg.reply_text(f"Silenciar a los nuevos miembros: {mode}.")


async def cmd_welcomehelp(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    vars_ = ", ".join(f"<code>{{{v}}}</code>" for v in VARIABLES)
    text = (
        "<b>Bienvenidas y despedidas</b>\n"
        "Configura con /setwelcome y /setgoodbye (texto tras el comando, o <i>respondiendo</i> a un mensaje).\n\n"
        f"<b>Variables:</b> {vars_}\n\n"
        "<b>Formato:</b> <code>*negrita*</code> <code>_cursiva_</code> <code>`código`</code> "
        "<code>[texto](https://enlace)</code>\n\n"
        "<b>Multimedia:</b> responde a una imagen, GIF, vídeo, sticker o nota de voz con /setwelcome; "
        "el texto tras el comando (o el pie de la imagen) se envía junto.\n\n"
        "<b>Botones:</b> <code>[Reglas](buttonurl://https://ejemplo.com)</code>. Añade <code>:same</code> al final del "
        "enlace para ponerlo en la misma fila: <code>[Canal](buttonurl://t.me/micanal:same)</code>. "
        "Valen enlaces http(s), t.me y tg://.\n\n"
        "<b>Ejemplo:</b>\n<code>/setwelcome ¡Hola {first}! Bienvenido a {chatname} (somos {count}).\n"
        "[Canal](buttonurl://t.me/micanal)</code>\n\n"
        "Otros: /welcome, /goodbye (on/off/noformat), /resetwelcome, /resetgoodbye, /cleanwelcome on|off, "
        "/cleanservice on|off, /welcomemute."
    )
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_welcomemutehelp(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "<b>Silenciar a nuevos miembros</b>\n"
        "<code>/welcomemute button</code>: quien entra queda silenciado y la bienvenida incluye un botón "
        "«Soy humano». Solo esa persona puede pulsarlo para poder hablar.\n"
        "<code>/welcomemute off</code>: desactivado (por defecto).\n\n"
        "Necesito el permiso de restringir usuarios. Aviso: no hay expulsión automática por tiempo; "
        "quien no pulse el botón sigue silenciado hasta que un administrador use /unmute.",
        parse_mode=HTML)


# ------------------------------------------------------------------ eventos
async def _count(context, chat) -> int | None:
    try:
        return await context.bot.get_chat_member_count(chat.id)
    except TelegramError:
        return None


async def on_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    db = _db(context)
    async with db.session() as s:
        if not await is_module_enabled(s, chat.id, "welcome"):
            return
        row = await get_greeting(s, chat, "welcome")
        st = await get_settings(s, chat)
        enabled = True if row is None else row.enabled
        mute_mode = st.extra.get("welcome_mute", "off")
        saved = _saved_of(row, "welcome")
        clean_prev, last_id = bool(row and row.clean_previous), (row.last_message_id if row else None)
    members = [m for m in msg.new_chat_members if m.id != context.bot.id]
    if not members or (not enabled and mute_mode == "off"):
        return
    count = await _count(context, chat)
    for user in members:
        buttons = None
        if mute_mode == "button" and not user.is_bot:
            try:
                await apply_action(context.bot, chat.id, user.id, "mute")
                buttons = [InlineKeyboardButton("✅ Soy humano", callback_data=f"wm:{chat.id}:{user.id}")]
            except TelegramError as exc:
                log.info("welcomemute: no pude silenciar a %s: %s", user.id, exc)
        if clean_prev and last_id:
            try:
                await context.bot.delete_message(chat.id, last_id)
            except TelegramError:
                pass
        if enabled:
            text = render(saved.text or "", user, chat, count)
            sent = await send_saved(context.bot, chat.id, saved, text, extra_buttons=buttons)
        else:  # bienvenida apagada pero con botón de verificación
            sent = await context.bot.send_message(
                chat.id, f"{mention_user(user)}, pulsa el botón para poder escribir.", parse_mode=HTML,
                reply_markup=_kb(buttons))
        last_id = getattr(sent, "message_id", None)
    if clean_prev and last_id:
        async with db.session() as s:
            r = await get_greeting(s, chat, "welcome", create=True)
            r.last_message_id = last_id


def _kb(buttons):
    from telegram import InlineKeyboardMarkup

    return InlineKeyboardMarkup([buttons]) if buttons else None


async def on_left_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    user = msg.left_chat_member
    if user is None or user.id == context.bot.id:
        return
    async with _db(context).session() as s:
        if not await is_module_enabled(s, chat.id, "welcome"):
            return
        row = await get_greeting(s, chat, "goodbye")
        enabled = False if row is None else row.enabled  # la despedida viene desactivada por defecto
        saved = _saved_of(row, "goodbye")
    if not enabled:
        return
    text = render(saved.text or "", user, chat, await _count(context, chat))
    await send_saved(context.bot, chat.id, saved, text)


async def on_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Borra mensajes de servicio si /cleanservice está activo."""
    chat, msg = update.effective_chat, update.effective_message
    async with _db(context).session() as s:
        if not await is_module_enabled(s, chat.id, "welcome"):
            return
        st = await get_settings(s, chat)
        if not st.clean_service:
            return
    try:
        await msg.delete()
    except TelegramError as exc:
        log.info("cleanservice: no pude borrar en %s: %s", chat.id, exc)


async def on_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    _, chat_id, user_id = q.data.split(":")
    if q.from_user.id != int(user_id):
        await q.answer("Este botón no es para ti.", show_alert=True)
        return
    await lift_restrictions(context.bot, int(chat_id), int(user_id))
    await q.answer("¡Listo! Ya puedes escribir.")
    try:
        await q.edit_message_reply_markup(None)
    except TelegramError:
        pass


def _handlers(app):
    service = (filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER
               | filters.StatusUpdate.NEW_CHAT_TITLE | filters.StatusUpdate.NEW_CHAT_PHOTO
               | filters.StatusUpdate.DELETE_CHAT_PHOTO | filters.StatusUpdate.PINNED_MESSAGE)
    return [
        (MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & filters.ChatType.GROUPS, on_new_members), 1),
        (MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER & filters.ChatType.GROUPS, on_left_member), 1),
        (MessageHandler(service & filters.ChatType.GROUPS, on_service), 2),
        (CallbackQueryHandler(on_verify, pattern=r"^wm:-?\d+:\d+$"), 0),
    ]


A = Permission.CHAT_ADMIN
G = "group"
MODULE = Module(
    name="welcome",
    title="Saludos",
    description="Bienvenida y despedida personalizables (texto, Markdown, botones, imágenes, GIF, vídeos, stickers y "
                "notas de voz), limpieza de mensajes y silencio de nuevos miembros. Configuración independiente por grupo.",
    handlers=_handlers,
    commands=(
        CommandSpec("welcome", _make_toggle("welcome"), "Muestra o activa/desactiva la bienvenida.",
                    "/welcome [on|off|noformat]", A, ("/welcome", "/welcome off"), scope=G),
        CommandSpec("goodbye", _make_toggle("goodbye"), "Muestra o activa/desactiva la despedida (desactivada por defecto).",
                    "/goodbye [on|off|noformat]", A, ("/goodbye on",), scope=G),
        CommandSpec("setwelcome", _make_set("welcome"), "Define la bienvenida (texto o multimedia respondida).",
                    "/setwelcome <texto> | respondiendo a un mensaje", A,
                    ("/setwelcome ¡Hola {first}!", "responde a un GIF y /setwelcome Hola {mention}"), scope=G),
        CommandSpec("setgoodbye", _make_set("goodbye"), "Define la despedida.", "/setgoodbye <texto> | respondiendo", A,
                    ("/setgoodbye Adiós {first}",), scope=G),
        CommandSpec("resetwelcome", _make_reset("welcome"), "Restablece la bienvenida por defecto.", "/resetwelcome", A, scope=G),
        CommandSpec("resetgoodbye", _make_reset("goodbye"), "Restablece la despedida por defecto.", "/resetgoodbye", A, scope=G),
        CommandSpec("cleanwelcome", cmd_cleanwelcome, "Borra la bienvenida anterior al enviar una nueva.",
                    "/cleanwelcome [on|off]", A, ("/cleanwelcome on",), scope=G),
        CommandSpec("cleanservice", cmd_cleanservice,
                    "Borra mensajes de servicio (entradas, salidas, cambios de título/foto, fijados).",
                    "/cleanservice [on|off]", A, ("/cleanservice on",), scope=G),
        CommandSpec("welcomemute", cmd_welcomemute, "Silencia a los nuevos miembros hasta que pulsen un botón.",
                    "/welcomemute [off|button]", A, ("/welcomemute button",), scope=G),
        CommandSpec("welcomehelp", cmd_welcomehelp, "Ayuda sobre variables, formato y botones.", "/welcomehelp", Permission.USER),
        CommandSpec("welcomemutehelp", cmd_welcomemutehelp, "Ayuda sobre el silencio de nuevos miembros.",
                    "/welcomemutehelp", Permission.USER),
    ),
)
