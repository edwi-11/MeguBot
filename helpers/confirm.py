"""Confirmación con botones para acciones destructivas (solo el propietario del grupo puede confirmar)."""
from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from core.permissions import Permission, get_permission


def confirm_keyboard(action: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Sí, eliminar", callback_data=f"cf:{action}:yes"),
                                  InlineKeyboardButton("❌ Cancelar", callback_data=f"cf:{action}:no")]])


async def owner_pressed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Comprueba (en Telegram) que quien pulsó es el propietario del grupo o un administrador global."""
    q = update.callback_query
    chat = q.message.chat
    cfg = context.application.bot_data["config"]
    from core.permissions import is_sudo

    if is_sudo(cfg, q.from_user.id):
        return True
    member = await chat.get_member(q.from_user.id)
    if member.status == ChatMemberStatus.OWNER:
        return True
    await q.answer("Solo el propietario del grupo puede confirmar.", show_alert=True)
    return False
