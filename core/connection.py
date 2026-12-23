"""Conexiones: ejecutar comandos de grupo desde el chat privado sobre el grupo al que el administrador está conectado.

El mensaje y la actualización se envuelven en proxies: el comando «ve» el grupo como chat (permisos, ID, título…)
pero las respuestas siguen yendo al privado del administrador.
"""
from __future__ import annotations

from telegram import Chat, Update

from core.errors import MeguError
from database.models import Chat as ChatRow
from database.models import Connection


class _MsgProxy:
    __slots__ = ("_real", "_chat")

    def __init__(self, real, chat: Chat):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_chat", chat)

    @property
    def chat(self) -> Chat:
        return self._chat

    @property
    def chat_id(self) -> int:
        return self._chat.id

    def __getattr__(self, name):  # reply_text, text, entities, delete()… siguen siendo los del privado
        return getattr(self._real, name)


class _UpdateProxy:
    __slots__ = ("_real", "_chat", "_msg")

    def __init__(self, real: Update, chat: Chat):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_chat", chat)
        object.__setattr__(self, "_msg", _MsgProxy(real.effective_message, chat))

    @property
    def effective_chat(self) -> Chat:
        return self._chat

    @property
    def effective_message(self):
        return self._msg

    @property
    def message(self):
        return self._msg if self._real.message is not None else None

    def __getattr__(self, name):
        return getattr(self._real, name)


async def get_connected_row(context, user_id: int) -> ChatRow | None:
    """Grupo conectado (y presente). Si ya no existe o Megu salió, la conexión se elimina."""
    async with context.application.bot_data["db"].session() as s:
        conn = await s.get(Connection, user_id)
        if conn is None:
            return None
        chat = await s.get(ChatRow, conn.chat_id)
        if chat is None or not chat.is_present:
            await s.delete(conn)
            return None
        return chat


def group_chat(context, row: ChatRow) -> Chat:
    chat = Chat(id=row.id, type=row.type or "supergroup", title=row.title, username=row.username)
    chat.set_bot(context.bot)
    return chat


async def connected_update(update: Update, context):
    """Update «proyectado» sobre el grupo conectado, o None si el usuario no está conectado."""
    user = update.effective_user
    if user is None:
        return None
    row = await get_connected_row(context, user.id)
    if row is None:
        return None
    return _UpdateProxy(update, group_chat(context, row))


def dest_chat_id(update) -> int:
    """ID del chat al que hay que ENVIAR la respuesta: el privado real, aunque el comando actúe sobre un grupo conectado."""
    return getattr(update, "_real", update).effective_chat.id
