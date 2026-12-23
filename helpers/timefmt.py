"""Formato de tiempos transcurridos en español."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

_UNITS = (("día", "días", 86400), ("hora", "horas", 3600), ("minuto", "minutos", 60))


def format_elapsed(delta: timedelta | float, parts: int = 2) -> str:
    """25 minutos · 1 hora 5 minutos · 2 días 3 horas · menos de un minuto."""
    seconds = int(delta.total_seconds() if isinstance(delta, timedelta) else delta)
    if seconds < 60:
        return "menos de un minuto"
    out = []
    for singular, plural, size in _UNITS:
        n, seconds = divmod(seconds, size)
        if n:
            out.append(f"{n} {singular if n == 1 else plural}")
        if len(out) == parts:
            break
    return " ".join(out)


def since(dt: datetime) -> str:
    return format_elapsed(datetime.now(timezone.utc) - dt)
