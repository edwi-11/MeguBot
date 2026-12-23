from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, UTCDateTime, utcnow


class _Greeting:
    """Campos comunes de bienvenida/despedida (se completan en la Etapa 3)."""

    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    text: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(16), default="text")
    file_id: Mapped[str | None] = mapped_column(String(256))
    buttons: Mapped[list | None] = mapped_column(JSON)
    clean_previous: Mapped[bool] = mapped_column(Boolean, default=False)
    last_message_id: Mapped[int | None] = mapped_column(BigInteger)


class WelcomeSettings(_Greeting, Base):
    __tablename__ = "welcome_settings"


class GoodbyeSettings(_Greeting, Base):
    __tablename__ = "goodbye_settings"


class _Saved:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(16), default="text")
    file_id: Mapped[str | None] = mapped_column(String(256))
    buttons: Mapped[list | None] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Trigger(_Saved, Base):
    __tablename__ = "triggers"
    __table_args__ = (UniqueConstraint("chat_id", "keyword"),)
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(128))


class Note(_Saved, Base):
    __tablename__ = "notes"
    __table_args__ = (UniqueConstraint("chat_id", "name"),)
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))


class Rule(Base):
    __tablename__ = "rules"
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    text: Mapped[str | None] = mapped_column(Text)
    buttons: Mapped[list | None] = mapped_column(JSON)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
