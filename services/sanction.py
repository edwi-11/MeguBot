"""Sanción automática configurable (borrar / advertir / silenciar / bloquear) usada por Anti-Spam y BL-Stickers."""
from __future__ import annotations

import html

from core.errors import MeguError
from helpers.duration import format_duration, parse_duration, until_date
from helpers.moderation import apply_action
from helpers.targets import mention_user

MODES = ("delete", "warn", "kick", "mute", "ban", "tmute", "tban")


def parse_mode_args(args: list[str]) -> tuple[str, str | None]:
    """['tmute', '1h'] -> ('tmute', '1h'); valida el modo y la duración."""
    if not args or args[0].lower() not in MODES:
        raise MeguError("Modos: " + ", ".join(MODES) + " (tmute/tban llevan duración: 5m, 6h, 3d, 1w)")
    mode = args[0].lower()
    dur = None
    if mode in ("tmute", "tban"):
        if len(args) < 2:
            raise MeguError(f"{mode} necesita una duración: 5m, 6h, 3d o 1w.")
        parse_duration(args[1])
        dur = args[1].lower()
    return mode, dur


async def sanction(context, chat, user, mode: str, dur: str | None, reason: str) -> str | None:
    """Aplica la sanción (el mensaje ya se borró). Devuelve el aviso a publicar, o None si el modo es `delete`."""
    if mode == "delete":
        return None
    if mode == "warn":
        from modules.warnings.module import warn_text
        from services.warns import add_warning

        res = await add_warning(context, chat, user.id, context.bot.id, reason)
        return warn_text(mention_user(user), res, html.escape(reason))
    until = until_date(dur) if mode in ("tmute", "tban") and dur else None
    await apply_action(context.bot, chat.id, user.id, mode, until)
    extra = f" durante {format_duration(dur)}" if until else ""
    return f"🛡 {mention_user(user)}: {html.escape(reason)} → {mode}{extra}."
