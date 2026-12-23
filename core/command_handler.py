"""Handler de comandos que acepta '/' y '!' (PTB solo soporta '/')."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Collection

from telegram import Update
from telegram.ext import BaseHandler, CallbackContext
from telegram.ext.filters import BaseFilter

_CMD_RE = re.compile(r"^[/!](?P<cmd>[A-Za-z0-9_]{1,32})(?:@(?P<bot>[A-Za-z0-9_]+))?(?:\s+(?P<args>.*))?$", re.S)


@dataclass(frozen=True)
class ParsedCommand:
    name: str
    args: list[str]
    raw_args: str
    prefix: str


def parse_command(text: str | None, bot_username: str | None = None) -> ParsedCommand | None:
    """Parsea '/cmd arg' o '!cmd arg'. Devuelve None si no es un comando (o va dirigido a otro bot)."""
    if not text:
        return None
    m = _CMD_RE.match(text.strip())
    if not m:
        return None
    target = m.group("bot")
    if target and bot_username and target.lower() != bot_username.lower():
        return None
    raw = (m.group("args") or "").strip()
    return ParsedCommand(m.group("cmd").lower(), raw.split() if raw else [], raw, text.strip()[0])


class MeguCommandHandler(BaseHandler[Update, CallbackContext, Any]):
    def __init__(self, commands: str | Collection[str], callback: Callable[..., Any],
                 filters: BaseFilter | None = None, block: bool = True):
        super().__init__(callback, block=block)
        names = [commands] if isinstance(commands, str) else list(commands)
        self.commands = frozenset(c.lower().lstrip("/!") for c in names)
        self.filters = filters

    def check_update(self, update: object):
        if not isinstance(update, Update) or not update.message or not (update.message.text or "").strip():
            return None
        try:
            username = update.get_bot().username
        except RuntimeError:  # bot sin inicializar (tests)
            username = None
        parsed = parse_command(update.message.text, username)
        if parsed is None or parsed.name not in self.commands:
            return None
        if self.filters is not None and not self.filters.check_update(update):
            return None
        return parsed

    def collect_additional_context(self, context, update, application, check_result) -> None:
        context.args = check_result.args
        context.command = check_result.name
        context.raw_args = check_result.raw_args
