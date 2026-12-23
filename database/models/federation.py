from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, UTCDateTime, utcnow


class Federation(Base):
    __tablename__ = "federations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID
    name: Mapped[str] = mapped_column(String(128))
    owner_id: Mapped[int] = mapped_column(BigInteger, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FederationMember(Base):
    """Un grupo pertenece como máximo a una federación (chat_id único)."""

    __tablename__ = "federation_members"
    chat_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    federation_id: Mapped[str] = mapped_column(String(36), ForeignKey("federations.id", ondelete="CASCADE"), index=True)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FederationAdmin(Base):
    __tablename__ = "federation_admins"
    __table_args__ = (UniqueConstraint("federation_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    federation_id: Mapped[str] = mapped_column(String(36), ForeignKey("federations.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger)


class FederationBan(Base):
    __tablename__ = "federation_bans"
    __table_args__ = (UniqueConstraint("federation_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    federation_id: Mapped[str] = mapped_column(String(36), ForeignKey("federations.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    banned_by: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
