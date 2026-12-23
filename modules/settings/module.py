"""Settings: panel de ajustes por grupo, siempre en privado y solo para administradores reales del grupo."""
from __future__ import annotations

import html
import logging
from types import SimpleNamespace

from sqlalchemy import func, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, is_sudo
from database.models import Blacklist, Chat, ChatMember, Note, Rule, Trigger
from database.repositories import content as content_repo
from database.repositories.chats import is_module_enabled, set_module_enabled
from database.repositories.settings import add_log, get_greeting
from database.models import ChatSettings

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
MAX_LISTED = 25
CACHES = ("flood_cfg", "trigger_cache", "blacklist_cache", "fed_cache", "activity_cfg", "flood_state", "service_cfg", "free_cache", "block_cache", "disabled_cache", "cleaner_cfg", "autodelete_cfg", "antispam_cfg", "antispam_dups", "blsticker_cfg")
ADMIN_STATUSES = (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)
FLOOD_LIMITS = (0, 3, 5, 7, 10)
FLOOD_MODES = {"mute": ("mute", None), "kick": ("kick", None), "ban": ("ban", None), "tmute": ("tmute", "1h"), "tban": ("tban", "1d")}
WARN_MODES = {"ban": ("ban", None), "kick": ("kick", None), "mute": ("mute", None), "tmute": ("tmute", "1d")}
BL_MODES = ("delete", "warn", "mute", "ban")


def _db(context):
    return context.application.bot_data["db"]


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _onoff(v: bool) -> str:
    return "✅" if v else "⛔"


def invalidate_caches(context, chat_id: int) -> None:
    bd = context.application.bot_data
    for key in CACHES:
        bd.get(key, {}).pop(chat_id, None)


async def is_admin_of(context, chat_id: int, user_id: int) -> bool:
    """¿Es `user_id` administrador REAL del grupo (según Telegram) o administrador global del bot?"""
    if is_sudo(context.application.bot_data["config"], user_id):
        return True
    try:
        m = await context.bot.get_chat_member(chat_id, user_id)
    except TelegramError:
        return False
    return m.status in ADMIN_STATUSES


# ------------------------------------------------------------------ pantallas
async def _chat_row(s, chat_id: int) -> Chat:
    chat = await s.get(Chat, chat_id)
    if chat is None or not chat.is_present:
        raise MeguError("Ya no estoy en ese grupo (o no lo conozco).")
    return chat


async def screen_main(context, chat_id: int):
    reg = context.application.bot_data["registry"]
    async with _db(context).session() as s:
        chat = await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        off = [m.title for m in reg.all() if m.can_disable and not await is_module_enabled(s, chat_id, m.name)]
        welcome = await get_greeting(s, chat, "welcome")
        goodbye = await get_greeting(s, chat, "goodbye")
    extra = st.extra or {}
    lines = [f"⚙️ <b>Ajustes de {E(chat.title or str(chat.id))}</b>", "",
             f"🧩 Módulos desactivados: {E(', '.join(off)) if off else 'ninguno'}",
             f"👋 Bienvenida: {'sí' if welcome is None or welcome.enabled else 'no'} · Despedida: {'sí' if goodbye and goodbye.enabled else 'no'}",
             f"🌊 Anti-flood: {st.flood_limit if st.flood_limit else 'desactivado'}" + (f" mensajes → {st.flood_mode}" if st.flood_limit else ""),
             f"⚠️ Advertencias: límite {st.warn_limit} → {st.warn_action}",
             f"🚫 Lista Negra: {extra.get('bl_mode', 'delete')}",
             f"📊 Resumen semanal: {'sí' if extra.get('weekly_summary', True) else 'no'}"]
    rows = [[_b("🧩 Módulos", f"st:{chat_id}:mod"), _b("👋 Bienvenida", f"st:{chat_id}:wel")],
            [_b("🌊 Anti-Flood", f"st:{chat_id}:flo"), _b("⚠️ Advertencias", f"st:{chat_id}:war")],
            [_b("🚫 Lista Negra", f"st:{chat_id}:bla"), _b("📊 Resumen", f"st:{chat_id}:sum")],
            [_b("💬 Contenido", f"st:{chat_id}:con")]]
    return "\n".join(lines), rows


def _back(chat_id: int):
    return [_b("« Ajustes del grupo", f"st:{chat_id}:main")]


async def screen_mod(context, chat_id: int):
    reg = context.application.bot_data["registry"]
    buttons = []
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        for m in reg.all():
            if m.can_disable:
                on = await is_module_enabled(s, chat_id, m.name)
                buttons.append(_b(f"{_onoff(on)} {m.title}", f"st:{chat_id}:tm:{m.name}"))
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)] + [_back(chat_id)]
    return "🧩 <b>Módulos</b>\nPulsa para activar o desactivar cada módulo en este grupo.", rows


async def screen_wel(context, chat_id: int):
    async with _db(context).session() as s:
        chat = await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        w, g = await get_greeting(s, chat, "welcome"), await get_greeting(s, chat, "goodbye")
    w_on, g_on = (w is None or w.enabled), bool(g and g.enabled)
    clean, mute = bool(w and w.clean_previous), (st.extra or {}).get("welcome_mute", "off")
    text = ("👋 <b>Bienvenida y despedida</b>\nEl texto y multimedia se cambian con /setwelcome y /setgoodbye "
            "(ver /welcomehelp).")
    rows = [[_b(f"{_onoff(w_on)} Bienvenida", f"st:{chat_id}:wt:welcome"), _b(f"{_onoff(g_on)} Despedida", f"st:{chat_id}:wt:goodbye")],
            [_b(f"{_onoff(clean)} Borrar bienvenida anterior", f"st:{chat_id}:wt:clean")],
            [_b(f"{_onoff(st.clean_service)} Borrar mensajes de servicio", f"st:{chat_id}:wt:service")],
            [_b(f"{_onoff(mute == 'button')} Silenciar nuevos hasta pulsar botón", f"st:{chat_id}:wt:mute")], _back(chat_id)]
    return text, rows


async def screen_flo(context, chat_id: int):
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
    cur = f"{st.flood_limit} mensajes seguidos" if st.flood_limit else "desactivado"
    dur = f" ({st.flood_duration})" if st.flood_duration else ""
    text = f"🌊 <b>Anti-Flood</b>\nLímite: <b>{cur}</b>\nAcción: <b>{st.flood_mode}{dur}</b>\nLos administradores están exentos."
    limits = [_b(("● " if st.flood_limit == n else "") + ("Off" if n == 0 else str(n)), f"st:{chat_id}:fl:{n}") for n in FLOOD_LIMITS]
    modes = [_b(("● " if st.flood_mode == k else "") + (k + (f" {v[1]}" if v[1] else "")), f"st:{chat_id}:fm:{k}") for k, v in FLOOD_MODES.items()]
    return text, [limits, modes[:3], modes[3:], _back(chat_id)]


async def screen_war(context, chat_id: int):
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
    dur = (st.extra or {}).get("warn_duration")
    text = (f"⚠️ <b>Advertencias</b>\nLímite: <b>{st.warn_limit}</b>\nAl alcanzarlo: <b>{st.warn_action}"
            f"{f' ({dur})' if dur else ''}</b>")
    modes = [_b(("● " if st.warn_action == k else "") + (k + (f" {v[1]}" if v[1] else "")), f"st:{chat_id}:wa:{k}") for k, v in WARN_MODES.items()]
    return text, [[_b("➖", f"st:{chat_id}:wl:-1"), _b(f"Límite: {st.warn_limit}", f"st:{chat_id}:noop"), _b("➕", f"st:{chat_id}:wl:1")],
                  modes[:2], modes[2:], _back(chat_id)]


async def screen_bla(context, chat_id: int):
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        n = (await s.execute(select(func.count()).select_from(Blacklist).where(Blacklist.chat_id == chat_id))).scalar_one()
    mode = (st.extra or {}).get("bl_mode", "delete")
    text = (f"🚫 <b>Lista Negra</b>\nPalabras prohibidas: <b>{n}</b>\nAcción: <b>{mode}</b>\n"
            "Las palabras se gestionan con /addblacklist y /unblacklist.")
    modes = [_b(("● " if mode == k else "") + k, f"st:{chat_id}:bm:{k}") for k in BL_MODES]
    return text, [modes, _back(chat_id)]


async def screen_sum(context, chat_id: int):
    from modules.activity.module import _cfg_from

    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
    cfg = _cfg_from(st.extra or {}, True, context.application.bot_data["config"].default_timezone)
    text = (f"📊 <b>Resumen semanal</b>\nEstado: <b>{'activado' if cfg.summary_on else 'desactivado'}</b>\n"
            f"Lunes a las <b>{cfg.hour:02d}:00</b> (zona {E(cfg.tz.key)}).\nZona: /weeklysummary tz America/Managua")
    return text, [[_b(f"{_onoff(cfg.summary_on)} Resumen semanal", f"st:{chat_id}:su:t")],
                  [_b("➖ hora", f"st:{chat_id}:su:h-1"), _b(f"{cfg.hour:02d}:00", f"st:{chat_id}:noop"), _b("➕ hora", f"st:{chat_id}:su:h+1")],
                  _back(chat_id)]


async def screen_con(context, chat_id: int):
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        counts = {}
        for name, model in (("triggers", Trigger), ("notes", Note)):
            counts[name] = (await s.execute(select(func.count()).select_from(model).where(model.chat_id == chat_id))).scalar_one()
        rules = await content_repo.get_rules(s, chat_id)
        keys = list((await s.execute(select(Trigger.keyword).where(Trigger.chat_id == chat_id).order_by(Trigger.id).limit(10))).scalars())
    text = (f"💬 <b>Contenido del grupo</b>\nTriggers: <b>{counts['triggers']}</b>"
            + (f" ({E(', '.join(keys))}{'…' if counts['triggers'] > 10 else ''})" if keys else "")
            + f"\nNotas: <b>{counts['notes']}</b>\nReglas: <b>{'definidas' if rules else 'sin definir'}</b>\n\n"
            "Se editan con /settrigger, /save y /setrules; aquí solo puedes borrar las reglas.")
    rows = [[_b("🗑 Borrar reglas", f"st:{chat_id}:ru:clear")]] if rules else []
    return text, rows + [_back(chat_id)]


SCREENS = {"main": screen_main, "mod": screen_mod, "wel": screen_wel, "flo": screen_flo, "war": screen_war,
           "bla": screen_bla, "sum": screen_sum, "con": screen_con}


# ------------------------------------------------------------------ acciones (cada una devuelve la pantalla a mostrar)
async def _act_toggle_module(context, chat_id, arg, user_id):
    reg = context.application.bot_data["registry"]
    mod = reg.find(arg)
    if mod is None or not mod.can_disable:
        raise MeguError("Ese módulo no se puede cambiar.")
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        now = await is_module_enabled(s, chat_id, mod.name)
        await set_module_enabled(s, chat_id, mod.name, not now)
        await add_log(s, chat_id, user_id, None, "module_off" if now else "module_on", mod.name)
    return "mod"


async def _act_welcome_toggle(context, chat_id, arg, user_id):
    async with _db(context).session() as s:
        chat = await _chat_row(s, chat_id)
        tg = SimpleNamespace(id=chat.id, title=chat.title, type=chat.type, username=chat.username)
        if arg in ("welcome", "goodbye"):
            existing = await get_greeting(s, tg, arg)
            current = (arg == "welcome") if existing is None else existing.enabled   # sin fila: bienvenida sí, despedida no
            row = existing or await get_greeting(s, tg, arg, create=True)
            row.enabled = not current
        elif arg == "clean":
            row = await get_greeting(s, tg, "welcome", create=True)
            row.clean_previous = not row.clean_previous
        elif arg == "service":
            st = await s.get(ChatSettings, chat_id)
            st.clean_service = not st.clean_service
        elif arg == "mute":
            st = await s.get(ChatSettings, chat_id)
            st.extra = {**st.extra, "welcome_mute": "off" if st.extra.get("welcome_mute") == "button" else "button"}
        else:
            raise MeguError("Opción desconocida.")
        await add_log(s, chat_id, user_id, None, "settings_welcome", arg)
    return "wel"


async def _act_flood_limit(context, chat_id, arg, user_id):
    if not arg.isdigit() or int(arg) not in FLOOD_LIMITS:
        raise MeguError("Valor no válido.")
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        (await s.get(ChatSettings, chat_id)).flood_limit = int(arg)
        await add_log(s, chat_id, user_id, None, "settings_flood", f"limit={arg}")
    return "flo"


async def _act_flood_mode(context, chat_id, arg, user_id):
    if arg not in FLOOD_MODES:
        raise MeguError("Valor no válido.")
    mode, dur = FLOOD_MODES[arg]
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        st.flood_mode, st.flood_duration = mode, dur
        await add_log(s, chat_id, user_id, None, "settings_flood", f"mode={arg}")
    return "flo"


async def _act_warn_limit(context, chat_id, arg, user_id):
    try:
        delta = int(arg)
    except ValueError:
        raise MeguError("Valor no válido.") from None
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        st.warn_limit = max(2, min(100, st.warn_limit + (1 if delta > 0 else -1)))
        await add_log(s, chat_id, user_id, None, "settings_warns", f"limit={st.warn_limit}")
    return "war"


async def _act_warn_mode(context, chat_id, arg, user_id):
    if arg not in WARN_MODES:
        raise MeguError("Valor no válido.")
    mode, dur = WARN_MODES[arg]
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        st.warn_action, st.extra = mode, {**st.extra, "warn_duration": dur}
        await add_log(s, chat_id, user_id, None, "settings_warns", f"mode={arg}")
    return "war"


async def _act_bl_mode(context, chat_id, arg, user_id):
    if arg not in BL_MODES:
        raise MeguError("Valor no válido.")
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        st.extra = {**st.extra, "bl_mode": arg, "bl_duration": "1h" if arg == "mute" else None}
        await add_log(s, chat_id, user_id, None, "settings_blacklist", arg)
    return "bla"


async def _act_summary(context, chat_id, arg, user_id):
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        st = await s.get(ChatSettings, chat_id)
        extra = dict(st.extra)
        if arg == "t":
            extra["weekly_summary"] = not extra.get("weekly_summary", True)
        elif arg in ("h-1", "h+1"):
            extra["summary_hour"] = (int(extra.get("summary_hour", 9)) + (1 if arg == "h+1" else -1)) % 24
        else:
            raise MeguError("Opción desconocida.")
        st.extra = extra
        await add_log(s, chat_id, user_id, None, "settings_summary", arg)
    return "sum"


async def _act_rules(context, chat_id, arg, user_id):
    if arg != "clear":
        raise MeguError("Opción desconocida.")
    async with _db(context).session() as s:
        await _chat_row(s, chat_id)
        await content_repo.clear_rules(s, chat_id)
        await add_log(s, chat_id, user_id, None, "settings_rules", "clear")
    return "con"


ACTIONS = {"tm": _act_toggle_module, "wt": _act_welcome_toggle, "fl": _act_flood_limit, "fm": _act_flood_mode,
           "wl": _act_warn_limit, "wa": _act_warn_mode, "bm": _act_bl_mode, "su": _act_summary, "ru": _act_rules}


# ------------------------------------------------------------------ interacción
async def _render(context, chat_id: int, screen: str):
    text, rows = await SCREENS[screen](context, chat_id)
    return text, InlineKeyboardMarkup(rows)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    parts = q.data.split(":")
    try:
        chat_id, action = int(parts[1]), parts[2]
    except (IndexError, ValueError):
        await q.answer("Botón no válido.", show_alert=True)
        return
    arg = ":".join(parts[3:])
    if not await is_admin_of(context, chat_id, q.from_user.id):   # comprobación real, en CADA pulsación
        await q.answer("Solo los administradores de ese grupo pueden cambiar sus ajustes.", show_alert=True)
        return
    try:
        if action == "noop":
            await q.answer()
            return
        screen = action
        if action in ACTIONS:
            screen = await ACTIONS[action](context, chat_id, arg, q.from_user.id)
            invalidate_caches(context, chat_id)
        if screen not in SCREENS:
            await q.answer("Botón no válido.", show_alert=True)
            return
        text, markup = await _render(context, chat_id, screen)
    except MeguError as exc:
        await q.answer(str(exc), show_alert=True)
        return
    try:
        await q.edit_message_text(text, parse_mode=HTML, reply_markup=markup)
    except BadRequest as exc:
        if "not modified" not in exc.message.lower():
            raise
    await q.answer()


async def open_settings(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    """Abre el panel de un grupo en privado (enlace profundo /start settings_<id>)."""
    msg, user = update.effective_message, update.effective_user
    if not await is_admin_of(context, chat_id, user.id):
        await msg.reply_text("Solo los administradores de ese grupo pueden ver o cambiar sus ajustes.")
        return
    try:
        text, markup = await _render(context, chat_id, "main")
    except MeguError as exc:
        await msg.reply_text(str(exc))
        return
    await msg.reply_text(text, parse_mode=HTML, reply_markup=markup)


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat, msg, user = update.effective_chat, update.effective_message, update.effective_user
    if chat.type != "private":
        link = f"https://t.me/{context.bot.username}?start=settings_{chat.id}"
        await msg.reply_text("Los ajustes se cambian por privado, para no llenar el grupo.",
                             reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Abrir ajustes", url=link)]]))
        return
    cfg = context.application.bot_data["config"]
    async with _db(context).session() as s:
        q = select(Chat.id, Chat.title).where(Chat.is_present.is_(True))
        if not is_sudo(cfg, user.id):  # solo grupos donde Megu ha visto escribir al usuario
            q = q.join(ChatMember, ChatMember.chat_id == Chat.id).where(ChatMember.user_id == user.id)
        candidates = (await s.execute(q.order_by(Chat.title).limit(60))).all()
    mine = []
    for cid, title in candidates:
        if await is_admin_of(context, cid, user.id):
            mine.append((cid, title))
        if len(mine) >= MAX_LISTED:
            break
    if not mine:
        await msg.reply_text("No encuentro grupos donde seas administrador y yo te haya visto. "
                             "Escribe /settings dentro del grupo para abrir sus ajustes desde ahí.")
        return
    rows = [[_b(f"⚙️ {t or c}", f"st:{c}:main")] for c, t in mine]
    await msg.reply_text("<b>Tus grupos</b>\nElige el grupo que quieres configurar:", parse_mode=HTML,
                         reply_markup=InlineKeyboardMarkup(rows))


def _handlers(app):
    return [(CallbackQueryHandler(on_callback, pattern=r"^st:-?\d+:"), 0)]


MODULE = Module(
    name="settings",
    title="Settings",
    description="Panel de ajustes con botones. En un grupo, /settings te lleva a tu chat privado con Megu; en privado "
                "lista los grupos donde eres administrador. Permite activar/desactivar módulos y configurar bienvenida y "
                "despedida, anti-flood, advertencias, blacklist, resumen semanal y reglas. Cada pulsación comprueba en "
                "Telegram que sigues siendo administrador de ese grupo.",
    can_disable=False,
    help_hidden=True,
    handlers=_handlers,
    commands=(
        CommandSpec("settings", cmd_settings, "Ajustes de los módulos. En un grupo te redirige al privado con los ajustes de ese chat; en privado lista tus grupos.", "/settings",
                    Permission.USER, ("/settings",)),
    ),
)
