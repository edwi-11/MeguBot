"""Configuración de Megu. Todo se lee de variables de entorno (o de un .env)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

VERSION = "0.1.0"
BOT_NAME = "Megu"


class ConfigError(RuntimeError):
    """Configuración inválida o incompleta."""


def split_list(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(p for p in re.split(r"[\s,;]+", raw.strip()) if p)


def parse_ids(raw: str | None) -> frozenset[int]:
    ids = set()
    for part in split_list(raw):
        try:
            ids.add(int(part))
        except ValueError as exc:
            raise ConfigError(f"ID inválido en la configuración: {part!r}") from exc
    return frozenset(ids)


def _check_tz(name: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"DEFAULT_TIMEZONE inválida: {name!r} (usa un nombre IANA, p. ej. America/Managua).") from exc
    return name


def normalize_database_url(url: str) -> str:
    """Convierte URLs 'clásicas' a los drivers asíncronos de SQLAlchemy."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
    if url.startswith("sqlite://") and not url.startswith("sqlite+"):
        return "sqlite+aiosqlite://" + url[len("sqlite://"):]
    return url


@dataclass(frozen=True)
class Config:
    token: str
    owner_id: int
    sudo_ids: frozenset[int]
    database_url: str
    auto_create_tables: bool
    log_dir: Path
    log_level: str
    load: tuple[str, ...]
    no_load: tuple[str, ...]
    admin_cache_ttl: int
    support_chat: str
    source_url: str
    developers: str
    lastfm_api_key: str = ""
    trace_moe_key: str = ""
    default_timezone: str = "UTC"
    translate_email: str = ""
    libretranslate_url: str = ""
    libretranslate_key: str = ""
    translate_default: str = "es"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def __repr__(self) -> str:  # nunca exponer el token en logs/tracebacks
        return f"Config(owner_id={self.owner_id}, db={self.database_url.split('://')[0]}, token=***)"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, *, use_dotenv: bool = True) -> "Config":
        if env is None:
            if use_dotenv:
                try:
                    from dotenv import load_dotenv

                    load_dotenv()
                except ImportError:  # python-dotenv es opcional
                    pass
            env = os.environ
        token = (env.get("BOT_TOKEN") or "").strip()
        if not token:
            raise ConfigError("Falta BOT_TOKEN (defínelo en el entorno o en .env).")
        owner_raw = (env.get("OWNER_ID") or "").strip()
        if not owner_raw.lstrip("-").isdigit():
            raise ConfigError("OWNER_ID debe ser un ID numérico de Telegram.")
        db_url = normalize_database_url((env.get("DATABASE_URL") or "sqlite:///megu.db").strip())
        auto_raw = (env.get("AUTO_CREATE_TABLES") or "").strip().lower()
        auto = db_url.startswith("sqlite") if not auto_raw else auto_raw in {"1", "true", "yes", "si", "sí"}
        try:
            ttl = int(env.get("ADMIN_CACHE_TTL") or 600)
        except ValueError as exc:
            raise ConfigError("ADMIN_CACHE_TTL debe ser un entero.") from exc
        return cls(
            token=token,
            owner_id=int(owner_raw),
            sudo_ids=parse_ids(env.get("SUDO_IDS")),
            database_url=db_url,
            auto_create_tables=auto,
            log_dir=Path(env.get("LOG_DIR") or "logs"),
            log_level=(env.get("LOG_LEVEL") or "INFO").upper(),
            load=tuple(m.lower() for m in split_list(env.get("LOAD"))),
            no_load=tuple(m.lower() for m in split_list(env.get("NO_LOAD"))),
            admin_cache_ttl=ttl,
            support_chat=(env.get("SUPPORT_CHAT") or "").strip(),
            source_url=(env.get("SOURCE_URL") or "").strip(),
            developers=(env.get("DEVELOPERS") or "").strip(),
            lastfm_api_key=(env.get("LASTFM_API_KEY") or "").strip(),
            trace_moe_key=(env.get("TRACE_MOE_API_KEY") or "").strip(),
            default_timezone=_check_tz((env.get("DEFAULT_TIMEZONE") or "UTC").strip()),
            translate_email=(env.get("TRANSLATE_EMAIL") or "").strip(),
            libretranslate_url=(env.get("LIBRETRANSLATE_URL") or "").strip().rstrip("/"),
            libretranslate_key=(env.get("LIBRETRANSLATE_KEY") or "").strip(),
            translate_default=(env.get("TRANSLATE_DEFAULT_LANG") or "es").strip().lower(),
        )
