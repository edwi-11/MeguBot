"""Acciones de moderación y comprobación de derechos reales en Telegram."""
from __future__ import annotations

from datetime import datetime

from telegram import ChatPermissions, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from core.errors import MeguError, PermissionDenied
from core.permissions import Permission, chat_status, get_permission, is_sudo

ACTIONS = ("ban", "kick", "mute", "tban", "tmute")


async def require_right(update: Update, context: ContextTypes.DEFAULT_TYPE, right: str | None) -> None:
    """El autor debe tener realmente el derecho de administrador `right` (can_restrict_members, ...)."""
    level = await get_permission(update, context)
    if level >= Permission.SUDO:
        return
    msg = update.effective_message
    if msg.sender_chat is not None and msg.sender_chat.id == update.effective_chat.id:
        return  # administrador anónimo
    member = await update.effective_chat.get_member(update.effective_user.id)
    if member.status == ChatMemberStatus.OWNER:
        return
    if member.status != ChatMemberStatus.ADMINISTRATOR:
        raise PermissionDenied("Necesitas ser administrador para esto.")
    if right and not getattr(member, right, False):
        raise PermissionDenied(f"Te falta el permiso de administrador necesario ({right}).")


async def check_actionable(update: Update, context: ContextTypes.DEFAULT_TYPE, target_id: int) -> None:
    """Megu no actúa sobre sí misma, sus administradores globales ni administradores del grupo."""
    if target_id == context.bot.id:
        raise MeguError("No voy a hacerme eso a mí misma. 😅")
    if is_sudo(context.application.bot_data["config"], target_id):
        raise MeguError("No puedo actuar sobre mis administradores globales.")
    status = await chat_status(update.effective_chat, target_id, context, fresh=True)
    if status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        raise MeguError("No puedo actuar sobre administradores del grupo.")


async def apply_action(bot, chat_id: int, user_id: int, mode: str, until: datetime | None = None) -> None:
    if mode in ("ban", "tban"):
        await bot.ban_chat_member(chat_id, user_id, until_date=until if mode == "tban" else None)
    elif mode == "kick":
        await bot.ban_chat_member(chat_id, user_id)
        await bot.unban_chat_member(chat_id, user_id, only_if_banned=True)
    elif mode in ("mute", "tmute"):
        await bot.restrict_chat_member(chat_id, user_id, ChatPermissions.no_permissions(),
                                       until_date=until if mode == "tmute" else None)
    else:
        raise MeguError(f"Acción desconocida: {mode}")


async def lift_restrictions(bot, chat_id: int, user_id: int) -> None:
    """Devuelve al usuario los permisos por defecto del grupo."""
    chat = await bot.get_chat(chat_id)
    perms = chat.permissions or ChatPermissions.all_permissions()
    await bot.restrict_chat_member(chat_id, user_id, perms)
