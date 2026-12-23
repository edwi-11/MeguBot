"""Permisos reales: se consultan a Telegram (con caché corta), no a la base de datos."""
from __future__ import annotations

import time
from enum import IntEnum

from telegram import Chat, ChatMember, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes


class Permission(IntEnum):
    USER = 0
    CHAT_ADMIN = 1
    CHAT_OWNER = 2
    SUDO = 3        # administradores globales del bot
    BOT_OWNER = 4   # propietario global


LABELS = {
    Permission.USER: "Todos los usuarios",
    Permission.CHAT_ADMIN: "Administradores del grupo",
    Permission.CHAT_OWNER: "Propietario del grupo",
    Permission.SUDO: "Administradores globales del bot",
    Permission.BOT_OWNER: "Propietario del bot",
}

_CACHE_KEY = "admin_cache"


def is_bot_owner(config, user_id: int) -> bool:
    return user_id == config.owner_id


def is_sudo(config, user_id: int) -> bool:
    return user_id == config.owner_id or user_id in config.sudo_ids


async def _admins(chat: Chat, context: ContextTypes.DEFAULT_TYPE, fresh: bool = False) -> dict[int, str]:
    cache: dict = context.application.bot_data.setdefault(_CACHE_KEY, {})
    ttl = context.application.bot_data["config"].admin_cache_ttl
    entry = cache.get(chat.id)
    if entry and not fresh and time.monotonic() - entry[0] < ttl:
        return entry[1]
    members = await chat.get_administrators()
    data = {m.user.id: m.status for m in members}
    cache[chat.id] = (time.monotonic(), data)
    return data


def invalidate_admin_cache(context: ContextTypes.DEFAULT_TYPE, chat_id: int | None = None) -> None:
    cache = context.application.bot_data.setdefault(_CACHE_KEY, {})
    if chat_id is None:
        cache.clear()
    else:
        cache.pop(chat_id, None)


async def chat_status(chat: Chat, user_id: int, context, fresh: bool = False) -> str:
    """'creator' | 'administrator' | 'member' (el resto se trata como member)."""
    if chat.type == Chat.PRIVATE:
        return ChatMemberStatus.MEMBER
    admins = await _admins(chat, context, fresh)
    return admins.get(user_id, ChatMemberStatus.MEMBER)


async def get_permission(update: Update, context: ContextTypes.DEFAULT_TYPE, *, fresh: bool = False) -> Permission:
    """Nivel máximo del autor del mensaje en este contexto."""
    cfg = context.application.bot_data["config"]
    user, chat, msg = update.effective_user, update.effective_chat, update.effective_message
    if user is None:
        return Permission.USER
    if is_bot_owner(cfg, user.id):
        return Permission.BOT_OWNER
    if is_sudo(cfg, user.id):
        return Permission.SUDO
    if chat is None or chat.type == Chat.PRIVATE:
        return Permission.USER
    # Administrador anónimo: Telegram envía el mensaje "como el grupo".
    if msg is not None and msg.sender_chat is not None and msg.sender_chat.id == chat.id:
        return Permission.CHAT_ADMIN
    status = await chat_status(chat, user.id, context, fresh)
    if status == ChatMemberStatus.OWNER:
        return Permission.CHAT_OWNER
    if status == ChatMemberStatus.ADMINISTRATOR:
        return Permission.CHAT_ADMIN
    return Permission.USER


async def bot_member(chat: Chat, context) -> ChatMember:
    return await chat.get_member(context.bot.id)
