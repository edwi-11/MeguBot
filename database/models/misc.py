from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, UTCDateTime, utcnow


class UserBio(Base):
    __tablename__ = "user_bios"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    bio: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BotStatistic(Base):
    __tablename__ = "bot_statistics"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class LastfmLink(Base):
    """Cuenta de Last.fm vinculada a un usuario de Telegram."""

    __tablename__ = "lastfm_links"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MessageActivity(Base):
    """Mensajes por miembro y semana (solo contadores: no se guarda el contenido). `week_start` = lunes local del grupo."""

    __tablename__ = "message_activity"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", "week_start"), Index("ix_activity_chat_week", "chat_id", "week_start"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    week_start: Mapped[date] = mapped_column(Date)
    count: Mapped[int] = mapped_column(Integer, default=0)


class Connection(Base):
    """Grupo al que un administrador está «conectado» para gestionarlo desde su chat privado con Megu."""

    __tablename__ = "connections"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    connected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TrackedMessage(Base):
    """Mensajes pendientes de borrado automático (solo ID y hora; nunca el contenido). Se eliminan al borrarse."""

    __tablename__ = "tracked_messages"
    __table_args__ = (Index("ix_tracked_chat_sent", "chat_id", "sent_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"))
    message_id: Mapped[int] = mapped_column(BigInteger)
    sent_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    media: Mapped[bool] = mapped_column(Boolean, default=False)
