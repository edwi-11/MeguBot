"""Resolución del usuario objetivo de un comando (respuesta, ID, @usuario o mención de texto)."""
from __future__ import annotations

import html
from dataclasses import dataclass

from sqlalchemy import func, select
from telegram import MessageEntity, Update
from telegram.ext import ContextTypes

from core.errors import MeguError
from database.models import User


@dataclass
class Target:
    id: int
    name: str

    @property
    def mention(self) -> str:
        return f'<a href="tg://user?id={self.id}">{html.escape(self.name)}</a>'


def mention_user(user) -> str:
    return f'<a href="tg://user?id={user.id}">{html.escape(user.full_name or str(user.id))}</a>'


def real_reply(msg):
    """Mensaje al que se respondió de verdad. En grupos con temas, Telegram marca como «respuesta» al aviso de
    creación del tema cualquier mensaje enviado dentro de él: eso no cuenta."""
    reply = msg.reply_to_message
    if reply is None or reply.forum_topic_created is not None:
        return None
    return reply


async def resolve_target(update: Update, context: ContextTypes.DEFAULT_TYPE) -> tuple[Target, list[str]]:
    """Devuelve (objetivo, argumentos restantes). Prioridad: respuesta > mención de texto > ID/@usuario."""
    msg = update.effective_message
    args = list(context.args or [])
    reply = real_reply(msg)
    if reply is not None:
        if reply.from_user is None or reply.sender_chat is not None or reply.from_user.id == 777000:
            raise MeguError("No puedo actuar sobre canales ni administradores anónimos.")
        return Target(reply.from_user.id, reply.from_user.full_name), args
    for ent in msg.entities or ():
        if ent.type == MessageEntity.TEXT_MENTION and ent.user is not None:
            return Target(ent.user.id, ent.user.full_name), args[1:]
    if not args:
        raise MeguError("Responde a un mensaje del usuario o indica su ID o @usuario.")
    ref = args[0]
    db = context.application.bot_data["db"]
    async with db.session() as s:
        if ref.lstrip("-").isdigit():
            row = await s.get(User, int(ref))
            return Target(int(ref), row.first_name if row and row.first_name else ref), args[1:]
        uname = ref.lstrip("@")
        row = (await s.execute(select(User).where(func.lower(User.username) == uname.lower()))).scalars().first()
    if row is None:
        raise MeguError("No conozco a ese usuario. Responde a su mensaje o usa su ID numérico.")
    return Target(row.id, row.first_name or uname), args[1:]
