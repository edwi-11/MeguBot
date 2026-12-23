"""Generación de la ayuda a partir de los metadatos de cada módulo."""
from __future__ import annotations

import html

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from core.modules import CommandSpec, Module, ModuleRegistry
from core.permissions import LABELS

INTRO = "Echa un vistazo para ver algunas de las cosas con las que puedo ayudarte."
# Texto del menú tomado de la captura de la Megu original donde se conoce; el resto es nuestro.
MAIN_LINES = {
    "start": "• /start: Inicia el bot y muestra este menú.",
    "help": "• /help: Muestra este menú; con <code>/help módulo</code> verás la documentación de ese módulo.",
    "about": "• /about: Información sobre mí.",
    "settings": ("• /settings: Ajustes de los módulos.\n"
                 "    ◦ En un grupo: Te redirigirá al privado con todos los ajustes establecidos de ese chat.\n"
                 "    ◦ En privado: Lista los grupos donde eres administrador."),
}
E = html.escape


def render_main(registry: ModuleRegistry) -> str:
    present = {s.name for m in registry.all() for s in m.commands}
    lines = [INTRO, ""]
    main = [MAIN_LINES[c] for c in MAIN_LINES if c in present]
    if main:
        lines += ["<b>Principales comandos disponibles:</b>", *main, ""]
    lines += ["Todos los comandos pueden usarse con / o !.", "", "<b>Módulos:</b>"]
    return "\n".join(lines)


def _render_command(c: CommandSpec) -> str:
    out = [f"<b>/{c.name}</b> — {E(c.description)}"]
    out.append(f"• <b>Sintaxis:</b> <code>{E(c.syntax or '/' + c.name)}</code>")
    out.append(f"• <b>Permisos:</b> {E(LABELS[c.permission])}")
    if c.scope != "any":
        out.append(f"• <b>Dónde:</b> {'solo grupos' if c.scope == 'group' else 'solo privado'}")
    if c.aliases:
        out.append("• <b>Alias:</b> " + ", ".join(f"/{a}" for a in c.aliases))
    if c.examples:
        out.append("• <b>Ejemplos:</b> " + " · ".join(f"<code>{E(x)}</code>" for x in c.examples))
    return "\n".join(out)


def render_module(m: Module) -> str:
    head = f"<b>{E(m.title)}</b>\n{E(m.description)}\n"
    if not m.can_disable:
        head += "<i>Módulo esencial: no se puede desactivar.</i>\n"
    return head + "\n" + "\n\n".join(_render_command(c) for c in m.commands)


def main_keyboard(registry: ModuleRegistry) -> InlineKeyboardMarkup:
    btns = [InlineKeyboardButton(m.title, callback_data=f"help:{m.name}") for m in registry.all() if not m.help_hidden]
    rows = [btns[i:i + 3] for i in range(0, len(btns), 3)]
    return InlineKeyboardMarkup(rows)


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("« Volver", callback_data="help:main")]])
