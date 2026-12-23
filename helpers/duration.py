"""Duraciones tipo 5m, 6h, 3d, 1w."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from core.errors import MeguError

_RE = re.compile(r"^(\d{1,4})([mhdw])$", re.I)
_UNITS = {"m": ("minuto", 60), "h": ("hora", 3600), "d": ("día", 86400), "w": ("semana", 604800)}
MIN_SECONDS, MAX_SECONDS = 30, 366 * 86400  # fuera de este rango Telegram lo trata como "para siempre"


def is_duration(token: str) -> bool:
    return bool(_RE.match(token or ""))


def parse_duration(token: str) -> timedelta:
    m = _RE.match((token or "").strip())
    if not m:
        raise MeguError("Duración inválida. Usa por ejemplo 5m, 6h, 3d o 1w.")
    td = timedelta(seconds=int(m.group(1)) * _UNITS[m.group(2).lower()][1])
    if not MIN_SECONDS <= td.total_seconds() <= MAX_SECONDS:
        raise MeguError("La duración debe estar entre 1 minuto y 366 días.")
    return td


def until_date(token: str) -> datetime:
    return datetime.now(timezone.utc) + parse_duration(token)


def format_duration(token: str) -> str:
    m = _RE.match(token)
    n, unit = int(m.group(1)), _UNITS[m.group(2).lower()][0]
    if unit == "hora" or unit == "semana":
        return f"{n} {unit}{'s' if n != 1 else ''}"
    plural = {"minuto": "minutos", "día": "días"}[unit]
    return f"{n} {unit if n == 1 else plural}"
