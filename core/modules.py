"""Sistema de módulos: descubrimiento, carga/descarga en caliente y control de acceso por comando."""
from __future__ import annotations

import importlib
import logging
import pkgutil
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Sequence

from telegram import Chat, Update
from telegram.ext import Application, BaseHandler, ContextTypes

import modules as modules_pkg
from core.command_handler import MeguCommandHandler
from core.errors import ModuleError
from core.permissions import LABELS, Permission, get_permission
from database.repositories.chats import is_module_enabled

log = logging.getLogger(__name__)

Callback = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[Any]]


@dataclass(frozen=True)
class CommandSpec:
    name: str
    callback: Callback
    description: str
    syntax: str = ""
    permission: Permission = Permission.USER
    examples: Sequence[str] = ()
    aliases: Sequence[str] = ()
    scope: str = "any"  # any | group | private
    connectable: bool = True  # ¿puede ejecutarse desde el privado sobre un grupo conectado (/connect)?


@dataclass(frozen=True)
class Module:
    name: str                       # identificador en minúsculas (carpeta en modules/)
    title: str                      # nombre mostrado en /help
    description: str
    commands: Sequence[CommandSpec] = ()
    handlers: Callable[[Application], list[tuple[BaseHandler, int]]] | None = None  # handlers no-comando
    can_disable: bool = True        # ¿se puede apagar por grupo?
    can_unload: bool = True         # ¿se puede descargar en caliente?
    help_hidden: bool = False       # no mostrar su botón en /help (sus comandos siguen en «Principales comandos» y en /help <módulo>)


def normalize(name: str) -> str:
    """Minúsculas sin acentos ni signos: «Diversión» == «diversion», «Anti-Flood» == «antiflood»."""
    import unicodedata

    base = "".join(c for c in unicodedata.normalize("NFD", name.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", base)


@dataclass
class _Loaded:
    module: Module
    handlers: list[tuple[BaseHandler, int]] = field(default_factory=list)


def _wrap(module: Module, spec: CommandSpec) -> Callback:
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat, msg = update.effective_chat, update.effective_message
        if chat is None or msg is None:
            return
        if chat.type == Chat.PRIVATE and spec.scope == "group" and spec.connectable:
            from core.connection import connected_update  # administración desde privado (/connect)

            conn = await connected_update(update, context)
            if conn is not None:
                update = conn
                chat, msg = update.effective_chat, update.effective_message
        is_group = chat.type in (Chat.GROUP, Chat.SUPERGROUP)
        if spec.scope == "group" and not is_group:
            hint = " Usa /connect para administrar un grupo desde aquí." if "connect" in context.application.bot_data["registry"].loaded_names() and spec.connectable else ""
            await msg.reply_text("Este comando solo funciona en grupos." + hint)
            return
        if spec.scope == "private" and chat.type != Chat.PRIVATE:
            await msg.reply_text("Este comando solo funciona en privado.")
            return
        if is_group and module.can_disable:
            db = context.application.bot_data["db"]
            async with db.session() as s:
                if not await is_module_enabled(s, chat.id, module.name):
                    return  # módulo apagado en este grupo: silencio
        if is_group and "disable" in context.application.bot_data["registry"].loaded_names():
            from core.disabling import is_disabled  # comandos desactivados por grupo (módulo Desactivados)

            if await is_disabled(context, chat, spec.name):
                if await get_permission(update, context) < Permission.CHAT_ADMIN:
                    if (await _disabled_delete(context, chat)):
                        try:
                            await msg.delete()
                        except Exception:
                            pass
                    return
        if spec.permission > Permission.USER:
            level = await get_permission(update, context)
            if level < spec.permission:
                await msg.reply_text(f"No tienes permiso. Requiere: {LABELS[spec.permission]}.")
                return
        await spec.callback(update, context)

    wrapped.__name__ = f"{module.name}_{spec.name}"
    return wrapped


async def _disabled_delete(context, chat) -> bool:
    from core.disabling import disabled_info

    return (await disabled_info(context, chat))[1]


class ModuleRegistry:
    def __init__(self, application: Application):
        self.app = application
        self._loaded: dict[str, _Loaded] = {}

    # ---- consulta -------------------------------------------------------
    @staticmethod
    def available() -> list[str]:
        return sorted(m.name for m in pkgutil.iter_modules(modules_pkg.__path__) if m.ispkg)

    def command_map(self) -> dict[str, tuple[Module, CommandSpec]]:
        """nombre o alias -> (módulo, comando) de todos los comandos cargados."""
        return {n: (l.module, spec) for l in self._loaded.values() for spec in l.module.commands for n in (spec.name, *spec.aliases)}

    def loaded_names(self) -> list[str]:
        return sorted(self._loaded)

    def all(self) -> list[Module]:
        return [l.module for l in sorted(self._loaded.values(), key=lambda l: l.module.title)]

    def find(self, query: str) -> Module | None:
        q = normalize(query)
        for l in self._loaded.values():
            if q in (normalize(l.module.name), normalize(l.module.title)):
                return l.module
        return None

    # ---- carga / descarga ----------------------------------------------
    def load(self, name: str) -> Module:
        name = name.lower()
        if name in self._loaded:
            raise ModuleError(f"El módulo «{name}» ya está cargado.")
        if name not in self.available():
            raise ModuleError(f"No existe el módulo «{name}».")
        mod = importlib.reload(importlib.import_module(f"modules.{name}"))
        module: Module = getattr(mod, "MODULE", None)
        if not isinstance(module, Module):
            raise ModuleError(f"El módulo «{name}» no define MODULE.")
        return self.register(module)

    def register(self, module: Module) -> Module:
        """Instala los handlers de un Module (también útil para pruebas)."""
        name = module.name
        if name in self._loaded:
            raise ModuleError(f"El módulo «{name}» ya está cargado.")
        loaded = _Loaded(module)
        taken = {c for l in self._loaded.values() for s in l.module.commands for c in (s.name, *s.aliases)}
        try:
            for spec in module.commands:
                names = (spec.name, *spec.aliases)
                clash = taken.intersection(names)
                if clash:
                    raise ModuleError(f"Comando duplicado {sorted(clash)} en «{name}».")
                taken.update(names)
                loaded.handlers.append((MeguCommandHandler(names, _wrap(module, spec)), 0))
            if module.handlers:
                loaded.handlers.extend(module.handlers(self.app))
            for h, g in loaded.handlers:
                self.app.add_handler(h, g)
        except Exception:
            for h, g in loaded.handlers:
                self.app.remove_handler(h, g)
            raise
        self._loaded[name] = loaded
        log.info("Módulo cargado: %s (%d comandos)", name, len(module.commands))
        return module

    def unload(self, name: str) -> None:
        name = name.lower()
        loaded = self._loaded.get(name)
        if loaded is None:
            raise ModuleError(f"El módulo «{name}» no está cargado.")
        if not loaded.module.can_unload:
            raise ModuleError(f"El módulo «{name}» es esencial y no se puede descargar.")
        for h, g in loaded.handlers:
            self.app.remove_handler(h, g)
        del self._loaded[name]
        log.info("Módulo descargado: %s", name)

    def load_all(self, load: Sequence[str] = (), no_load: Sequence[str] = ()) -> None:
        for name in self.available():
            essential = name == "core"
            if not essential and ((load and name not in load) or name in no_load):
                continue
            try:
                self.load(name)
            except Exception:
                if essential:
                    raise
                log.exception("No se pudo cargar el módulo %s", name)
