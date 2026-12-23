"""Federaciones: grupos que comparten una lista de bloqueos administrada por un propietario y sus administradores."""
from __future__ import annotations

import asyncio
import html
import io
import logging
import re
import time
import uuid

from sqlalchemy import delete, func, select
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes, MessageHandler, filters

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission, is_sudo
from database.models import Federation, FederationAdmin, FederationBan, FederationMember, User
from database.repositories.chats import is_module_enabled, upsert_chat
from database.repositories.settings import add_log
from helpers.moderation import apply_action
from helpers.targets import mention_user, resolve_target
from modules.core.module import split_message

log = logging.getLogger(__name__)
E = html.escape
HTML = ParseMode.HTML
MAX_FEDS_PER_OWNER = 5
CACHE_TTL = 60.0
BAN_FILE_THRESHOLD = 40   # a partir de aquí la lista de bloqueados se envía como archivo
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")


def _db(context):
    return context.application.bot_data["db"]


def _clear_cache(context) -> None:
    context.application.bot_data.pop("fed_cache", None)


# ------------------------------------------------------------------ utilidades
async def _fed_of_chat(s, chat_id: int) -> Federation | None:
    m = await s.get(FederationMember, chat_id)
    return await s.get(Federation, m.federation_id) if m else None


async def _is_fed_admin(s, fed: Federation, user_id: int) -> bool:
    if fed.owner_id == user_id:
        return True
    return (await s.execute(select(FederationAdmin.id).where(
        FederationAdmin.federation_id == fed.id, FederationAdmin.user_id == user_id))).first() is not None


async def resolve_fed(s, update, args: list[str], *, user_id: int) -> tuple[Federation, list[str]]:
    """Federación a la que se refiere el comando: ID explícito > federación del grupo > la única del usuario."""
    if args and UUID_RE.match(args[0]):
        fed = await s.get(Federation, args[0].lower())
        if fed is None:
            raise MeguError("No existe ninguna federación con ese ID.")
        return fed, args[1:]
    chat = update.effective_chat
    if chat.type != "private":
        fed = await _fed_of_chat(s, chat.id)
        if fed is not None:
            return fed, args
    owned = (await s.execute(select(Federation).where(Federation.owner_id == user_id))).scalars().all()
    if len(owned) == 1:
        return owned[0], args
    if len(owned) > 1:
        raise MeguError("Tienes varias federaciones: indica el ID como primer argumento.")
    raise MeguError("Este grupo no está en ninguna federación. Indica un ID o únelo con /joinfed.")


async def _require_owner(fed: Federation, user_id: int, context) -> None:
    if fed.owner_id != user_id and not is_sudo(context.application.bot_data["config"], user_id):
        raise MeguError("Solo el propietario de la federación puede hacer esto.")


async def _require_admin(s, fed: Federation, user_id: int, context) -> None:
    if not (await _is_fed_admin(s, fed, user_id) or is_sudo(context.application.bot_data["config"], user_id)):
        raise MeguError("Solo el propietario o los administradores de la federación pueden hacer esto.")


async def _member_chats(s, fed_id: str) -> list[int]:
    return list((await s.execute(select(FederationMember.chat_id).where(FederationMember.federation_id == fed_id))).scalars())


# ------------------------------------------------------------------ gestión de la federación
async def cmd_newfed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = context.raw_args.strip()
    if not name or len(name) > 64:
        raise MeguError("Uso: /newfed nombre (máx. 64 caracteres)")
    me = update.effective_user
    async with _db(context).session() as s:
        from database.repositories.users import upsert_user

        await upsert_user(s, me)
        n = (await s.execute(select(func.count()).select_from(Federation).where(Federation.owner_id == me.id))).scalar_one()
        if n >= MAX_FEDS_PER_OWNER:
            raise MeguError(f"Ya tienes {MAX_FEDS_PER_OWNER} federaciones (el máximo).")
        fed = Federation(id=str(uuid.uuid4()), name=name, owner_id=me.id)
        s.add(fed)
        await add_log(s, None, me.id, None, "newfed", fed.id)
    await update.effective_message.reply_text(
        f"✅ Federación <b>{E(name)}</b> creada.\nID: <code>{fed.id}</code>\n"
        "Para unir un grupo, el propietario del grupo usa <code>/joinfed ID</code>.", parse_mode=HTML)


async def cmd_delfed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    me = update.effective_user
    if not context.args or not UUID_RE.match(context.args[0]):
        raise MeguError("Uso: /delfed <ID de la federación> (por seguridad hay que indicar el ID).")
    async with _db(context).session() as s:
        fed = await s.get(Federation, context.args[0].lower())
        if fed is None:
            raise MeguError("No existe ninguna federación con ese ID.")
        await _require_owner(fed, me.id, context)
        name = fed.name
        await s.delete(fed)  # los miembros, administradores y bloqueos se eliminan en cascada
        await add_log(s, None, me.id, None, "delfed", fed.id)
    _clear_cache(context)
    await update.effective_message.reply_text(f"Federación «{E(name)}» eliminada.", parse_mode=HTML)


async def cmd_renamefed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with _db(context).session() as s:
        fed, rest = await resolve_fed(s, update, list(context.args), user_id=update.effective_user.id)
        await _require_owner(fed, update.effective_user.id, context)
        name = " ".join(rest).strip()
        if not name or len(name) > 64:
            raise MeguError("Uso: /renamefed [ID] nuevo nombre")
        fed.name = name
    await update.effective_message.reply_text(f"Federación renombrada a «{E(name)}».", parse_mode=HTML)


async def cmd_fedinfo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with _db(context).session() as s:
        fed, _ = await resolve_fed(s, update, list(context.args), user_id=update.effective_user.id)
        chats = len(await _member_chats(s, fed.id))
        admins = (await s.execute(select(func.count()).select_from(FederationAdmin).where(FederationAdmin.federation_id == fed.id))).scalar_one()
        bans = (await s.execute(select(func.count()).select_from(FederationBan).where(FederationBan.federation_id == fed.id))).scalar_one()
    await update.effective_message.reply_text(
        f"<b>{E(fed.name)}</b>\nID: <code>{fed.id}</code>\nPropietario: <a href=\"tg://user?id={fed.owner_id}\">{fed.owner_id}</a>\n"
        f"Administradores: {admins}\nGrupos: {chats}\nUsuarios bloqueados: {bans}", parse_mode=HTML)


async def cmd_joinfed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not context.args or not UUID_RE.match(context.args[0]):
        raise MeguError("Uso: /joinfed <ID de la federación>")
    async with _db(context).session() as s:
        fed = await s.get(Federation, context.args[0].lower())
        if fed is None:
            raise MeguError("No existe ninguna federación con ese ID.")
        if await s.get(FederationMember, chat.id) is not None:
            raise MeguError("Este grupo ya está en una federación. Sal primero con /leavefed.")
        await upsert_chat(s, chat)
        s.add(FederationMember(chat_id=chat.id, federation_id=fed.id))
        await add_log(s, chat.id, update.effective_user.id, None, "joinfed", fed.id)
    _clear_cache(context)
    await update.effective_message.reply_text(f"Este grupo se unió a la federación <b>{E(fed.name)}</b>. "
                                              "Desde ahora se aplicarán sus bloqueos aquí.", parse_mode=HTML)


async def cmd_leavefed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    async with _db(context).session() as s:
        m = await s.get(FederationMember, chat.id)
        if m is None:
            raise MeguError("Este grupo no está en ninguna federación.")
        await s.delete(m)
        await add_log(s, chat.id, update.effective_user.id, None, "leavefed", m.federation_id)
    _clear_cache(context)
    await update.effective_message.reply_text("Este grupo salió de la federación. Los usuarios ya bloqueados siguen bloqueados en Telegram.")


async def cmd_chatfed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with _db(context).session() as s:
        fed = await _fed_of_chat(s, update.effective_chat.id)
    await update.effective_message.reply_text(
        f"Este grupo pertenece a <b>{E(fed.name)}</b>\nID: <code>{fed.id}</code>" if fed else "Este grupo no está en ninguna federación.",
        parse_mode=HTML)


# ------------------------------------------------------------------ administradores
async def cmd_fpromote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    me = update.effective_user
    async with _db(context).session() as s:
        fed, rest = await resolve_fed(s, update, list(context.args), user_id=me.id)
        await _require_owner(fed, me.id, context)
        context.args = rest
        target, _ = await resolve_target(update, context)
        if target.id == fed.owner_id:
            raise MeguError("Esa persona ya es la propietaria.")
        if await s.get(User, target.id) is None:
            from types import SimpleNamespace as NS

            from database.repositories.users import upsert_user

            reply = update.effective_message.reply_to_message
            await upsert_user(s, reply.from_user if reply is not None and reply.from_user else NS(
                id=target.id, first_name=target.name, last_name=None, username=None, is_bot=False, language_code=None))
        if await _is_fed_admin(s, fed, target.id):
            raise MeguError("Esa persona ya es administradora de la federación.")
        s.add(FederationAdmin(federation_id=fed.id, user_id=target.id))
        await add_log(s, None, me.id, target.id, "fpromote", fed.id)
    _clear_cache(context)
    await update.effective_message.reply_text(f"✅ {target.mention} ahora administra la federación <b>{E(fed.name)}</b>.", parse_mode=HTML)


async def cmd_fdemote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    me = update.effective_user
    async with _db(context).session() as s:
        fed, rest = await resolve_fed(s, update, list(context.args), user_id=me.id)
        await _require_owner(fed, me.id, context)
        context.args = rest
        target, _ = await resolve_target(update, context)
        n = (await s.execute(delete(FederationAdmin).where(
            FederationAdmin.federation_id == fed.id, FederationAdmin.user_id == target.id))).rowcount
        if not n:
            raise MeguError("Esa persona no es administradora de la federación.")
        await add_log(s, None, me.id, target.id, "fdemote", fed.id)
    await update.effective_message.reply_text(f"{target.mention} ya no administra la federación.", parse_mode=HTML)


async def cmd_fedadmins(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with _db(context).session() as s:
        fed, _ = await resolve_fed(s, update, list(context.args), user_id=update.effective_user.id)
        await _require_admin(s, fed, update.effective_user.id, context)
        ids = (await s.execute(select(FederationAdmin.user_id).where(FederationAdmin.federation_id == fed.id))).scalars().all()
    lines = [f"<b>Administradores de {E(fed.name)}</b>", f'👑 <a href="tg://user?id={fed.owner_id}">{fed.owner_id}</a> (propietario)']
    lines += [f'• <a href="tg://user?id={i}">{i}</a>' for i in ids]
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


async def cmd_fedchats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from database.models import Chat

    async with _db(context).session() as s:
        fed, _ = await resolve_fed(s, update, list(context.args), user_id=update.effective_user.id)
        await _require_admin(s, fed, update.effective_user.id, context)
        rows = (await s.execute(select(Chat.id, Chat.title).join(FederationMember, FederationMember.chat_id == Chat.id)
                                .where(FederationMember.federation_id == fed.id))).all()
    if not rows:
        await update.effective_message.reply_text("Ningún grupo se ha unido todavía a esta federación.")
        return
    body = "\n".join(f"• {E(t or '?')} (<code>{i}</code>)" for i, t in rows)
    await update.effective_message.reply_text(f"<b>Grupos de {E(fed.name)}</b> ({len(rows)}):\n{body}", parse_mode=HTML)


# ------------------------------------------------------------------ bloqueos federados
async def _enforce_in_chats(context, chat_ids: list[int], user_id: int, banned: bool) -> int:
    ok = 0
    for cid in chat_ids:
        try:
            if banned:
                await apply_action(context.bot, cid, user_id, "ban")
            else:
                await context.bot.unban_chat_member(cid, user_id, only_if_banned=True)
            ok += 1
        except TelegramError as exc:
            log.info("fed: no pude %s a %s en %s: %s", "banear" if banned else "desbanear", user_id, cid, exc)
        await asyncio.sleep(0.05)  # respetar los límites de Telegram con federaciones grandes
    return ok


async def cmd_fban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    me = update.effective_user
    cfg = context.application.bot_data["config"]
    async with _db(context).session() as s:
        fed, rest = await resolve_fed(s, update, list(context.args), user_id=me.id)
        await _require_admin(s, fed, me.id, context)
        context.args = rest
        target, rest2 = await resolve_target(update, context)
        if target.id == context.bot.id or is_sudo(cfg, target.id) or await _is_fed_admin(s, fed, target.id):
            raise MeguError("No puedo bloquear a la propietaria o administradores de la federación, ni a mis administradores globales, ni a mí misma.")
        reason = " ".join(rest2).strip() or None
        row = (await s.execute(select(FederationBan).where(
            FederationBan.federation_id == fed.id, FederationBan.user_id == target.id))).scalar_one_or_none()
        if row is None:
            from types import SimpleNamespace as NS

            from database.repositories.users import upsert_user

            reply = update.effective_message.reply_to_message
            await upsert_user(s, reply.from_user if reply is not None and reply.from_user else NS(
                id=target.id, first_name=target.name, last_name=None, username=None, is_bot=False, language_code=None))
            s.add(FederationBan(federation_id=fed.id, user_id=target.id, reason=reason, banned_by=me.id))
            new = True
        else:
            row.reason, row.banned_by, new = reason, me.id, False
        chats = await _member_chats(s, fed.id)
        await add_log(s, None, me.id, target.id, "fban", f"{fed.id} {reason or ''}".strip())
    _clear_cache(context)
    done = await _enforce_in_chats(context, chats, target.id, True)
    text = (f"🚫 {target.mention} {'fue bloqueado' if new else 'ya estaba bloqueado (motivo actualizado)'} en la federación "
            f"<b>{E(fed.name)}</b>. Aplicado en {done}/{len(chats)} grupos.")
    if reason:
        text += f"\n<b>Motivo:</b> {E(reason)}"
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_unfban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    me = update.effective_user
    async with _db(context).session() as s:
        fed, rest = await resolve_fed(s, update, list(context.args), user_id=me.id)
        await _require_admin(s, fed, me.id, context)
        context.args = rest
        target, _ = await resolve_target(update, context)
        n = (await s.execute(delete(FederationBan).where(
            FederationBan.federation_id == fed.id, FederationBan.user_id == target.id))).rowcount
        if not n:
            raise MeguError("Ese usuario no estaba bloqueado en la federación.")
        chats = await _member_chats(s, fed.id)
        await add_log(s, None, me.id, target.id, "unfban", fed.id)
    _clear_cache(context)
    done = await _enforce_in_chats(context, chats, target.id, False)
    await update.effective_message.reply_text(
        f"✅ {target.mention} fue desbloqueado en la federación <b>{E(fed.name)}</b> ({done}/{len(chats)} grupos).", parse_mode=HTML)


async def cmd_fbanlist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with _db(context).session() as s:
        fed, _ = await resolve_fed(s, update, list(context.args), user_id=update.effective_user.id)
        await _require_admin(s, fed, update.effective_user.id, context)
        bans = (await s.execute(select(FederationBan).where(FederationBan.federation_id == fed.id)
                                .order_by(FederationBan.id))).scalars().all()
    msg = update.effective_message
    if not bans:
        await msg.reply_text(f"La federación «{fed.name}» no tiene usuarios bloqueados.")
        return
    if len(bans) > BAN_FILE_THRESHOLD:
        body = "\n".join(f"{b.user_id}\t{b.created_at:%Y-%m-%d}\t{b.reason or ''}" for b in bans)
        doc = io.BytesIO(body.encode())
        doc.name = "fbanlist.txt"
        await msg.reply_document(doc, caption=f"Bloqueados en {fed.name}: {len(bans)}")
        return
    lines = [f"<b>Bloqueados en {E(fed.name)}</b> ({len(bans)})"]
    lines += [f'• <a href="tg://user?id={b.user_id}">{b.user_id}</a>' + (f" — {E(b.reason)}" if b.reason else "") for b in bans]
    for chunk in split_message("\n".join(lines)):
        await msg.reply_text(chunk, parse_mode=HTML)


async def cmd_fedstat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """¿Está bloqueado este usuario en la federación de este grupo?"""
    async with _db(context).session() as s:
        fed = await _fed_of_chat(s, update.effective_chat.id)
        if fed is None:
            raise MeguError("Este grupo no está en ninguna federación.")
        target, _ = (await resolve_target(update, context)) if (update.effective_message.reply_to_message or context.args) \
            else (None, None)
        uid = target.id if target else update.effective_user.id
        ban = (await s.execute(select(FederationBan).where(
            FederationBan.federation_id == fed.id, FederationBan.user_id == uid))).scalar_one_or_none()
    who = target.mention if target else mention_user(update.effective_user)
    await update.effective_message.reply_text(
        f"{who} está <b>bloqueado</b> en {E(fed.name)}" + (f": {E(ban.reason)}" if ban and ban.reason else ".") if ban
        else f"{who} no está bloqueado en {E(fed.name)}.", parse_mode=HTML)


# ------------------------------------------------------------------ aplicación automática
async def _chat_state(context, chat_id: int):
    """(federación, ids bloqueados) del grupo, con caché breve; (None, set()) si no está en ninguna o el módulo está apagado."""
    cache = context.application.bot_data.setdefault("fed_cache", {})
    hit = cache.get(chat_id)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1], hit[2]
    async with _db(context).session() as s:
        if not await is_module_enabled(s, chat_id, "federation"):
            fed, ids = None, set()
        else:
            fed = await _fed_of_chat(s, chat_id)
            ids = set((await s.execute(select(FederationBan.user_id).where(FederationBan.federation_id == fed.id))).scalars()) if fed else set()
    cache[chat_id] = (time.monotonic(), fed, ids)
    return fed, ids


async def _kick_if_banned(context, chat, user) -> None:
    if user is None or user.is_bot:
        return
    fed, ids = await _chat_state(context, chat.id)
    if fed is None or user.id not in ids:
        return
    async with _db(context).session() as s:
        ban = (await s.execute(select(FederationBan).where(
            FederationBan.federation_id == fed.id, FederationBan.user_id == user.id))).scalar_one_or_none()
        reason = ban.reason if ban else None
    try:
        await apply_action(context.bot, chat.id, user.id, "ban")
    except TelegramError as exc:
        log.info("fed: no pude aplicar el bloqueo federado en %s: %s", chat.id, exc)
        return
    text = f"🚫 {mention_user(user)} está bloqueado en la federación <b>{E(fed.name)}</b> y fue expulsado."
    if reason:
        text += f"\n<b>Motivo:</b> {E(reason)}"
    await context.bot.send_message(chat.id, text, parse_mode=HTML)


async def on_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    for u in update.effective_message.new_chat_members or ():
        await _kick_if_banned(context, update.effective_chat, u)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if msg is None or msg.sender_chat is not None:
        return
    await _kick_if_banned(context, update.effective_chat, update.effective_user)


def _handlers(app):
    return [
        (MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS & filters.ChatType.GROUPS, on_join), 9),
        (MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL & filters.UpdateType.MESSAGE, on_message), 10),
    ]


U, A, O, G = Permission.USER, Permission.CHAT_ADMIN, Permission.CHAT_OWNER, "group"
MODULE = Module(
    name="federation",
    title="Federaciones",
    description="Una federación es una lista de bloqueos compartida: su propietario y administradores bloquean a un usuario "
                "una vez y se aplica en todos los grupos que **aceptaron** unirse (el propietario de cada grupo usa "
                "/joinfed). Los bloqueos nunca se aplican en grupos que no pertenezcan a la federación. Quien esté "
                "bloqueado y entre o hable en un grupo federado es expulsado. Los comandos admiten el ID de la federación "
                "como primer argumento; en un grupo federado se usa la federación del grupo.",
    handlers=_handlers,
    commands=(
        CommandSpec("newfed", cmd_newfed, "Crea una federación (máx. 5 por persona).", "/newfed <nombre>", U, ("/newfed Anime ES",)),
        CommandSpec("delfed", cmd_delfed, "Elimina una federación (solo su propietario).", "/delfed <ID>", U),
        CommandSpec("renamefed", cmd_renamefed, "Cambia el nombre de la federación.", "/renamefed [ID] <nombre>", U),
        CommandSpec("fedinfo", cmd_fedinfo, "Datos de una federación.", "/fedinfo [ID]", U),
        CommandSpec("joinfed", cmd_joinfed, "Une este grupo a una federación.", "/joinfed <ID>", O, scope=G),
        CommandSpec("leavefed", cmd_leavefed, "Saca este grupo de su federación.", "/leavefed", O, scope=G),
        CommandSpec("chatfed", cmd_chatfed, "Muestra la federación de este grupo.", "/chatfed", U, scope=G),
        CommandSpec("fpromote", cmd_fpromote, "Nombra administrador de la federación (solo propietario).",
                    "/fpromote [ID] <usuario>", U, ("responde y /fpromote",)),
        CommandSpec("fdemote", cmd_fdemote, "Quita a un administrador de la federación.", "/fdemote [ID] <usuario>", U),
        CommandSpec("fedadmins", cmd_fedadmins, "Lista los administradores de la federación.", "/fedadmins [ID]", U),
        CommandSpec("fedchats", cmd_fedchats, "Lista los grupos de la federación.", "/fedchats [ID]", U),
        CommandSpec("fban", cmd_fban, "Bloquea a un usuario en todos los grupos de la federación.",
                    "/fban [ID] <usuario> [motivo]", U, ("responde y /fban spam masivo",), aliases=("fedban",)),
        CommandSpec("unfban", cmd_unfban, "Desbloquea a un usuario de la federación.", "/unfban [ID] <usuario>", U,
                    aliases=("unfedban",)),
        CommandSpec("fbanlist", cmd_fbanlist, "Lista los usuarios bloqueados (como archivo si son muchos).", "/fbanlist [ID]", U),
        CommandSpec("fedstat", cmd_fedstat, "Consulta si un usuario está bloqueado en la federación de este grupo.",
                    "/fedstat [usuario]", U, scope=G),
    ),
)
