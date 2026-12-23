"""Límites de uso por usuario (anti-abuso de comandos que llaman a servicios externos)."""
from __future__ import annotations

import time

from core.errors import MeguError


def hit(context, key: str, seconds: float) -> None:
    """Registra un uso; lanza MeguError si se repite antes de `seconds`."""
    store: dict = context.application.bot_data.setdefault("ratelimit", {})
    now = time.monotonic()
    last = store.get(key)
    if last is not None and now - last < seconds:
        raise MeguError(f"Más despacio: espera {max(1, round(seconds - (now - last)))} s antes de repetir.")
    store[key] = now
    if len(store) > 5000:  # evitar crecimiento sin límite
        for k in [k for k, t in store.items() if now - t > 3600]:
            store.pop(k, None)
