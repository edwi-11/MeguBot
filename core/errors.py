"""Errores propios y manejador global de errores."""
from __future__ import annotations

import html
import logging
import traceback

from telegram import Update
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut
from telegram.ext import ContextTypes

log = logging.getLogger(__name__)


class MeguError(Exception):
    """Error esperado cuyo mensaje es seguro de mostrar al usuario."""


class PermissionDenied(MeguError):
    pass


class ModuleError(MeguError):
    pass


class ExternalServiceError(MeguError):
    """Un servicio externo (AniList, Last.fm, trace.moe...) falló; el mensaje es apto para el usuario."""


_BAD_REQUEST_ES = {
    "not enough rights": "No tengo los permisos de administrador necesarios para hacer eso.",
    "chat_admin_required": "Necesito ser administradora (con el permiso correspondiente) para hacer eso.",
    "user is an administrator": "No puedo actuar sobre administradores.",
    "can't remove chat owner": "No puedo actuar sobre el propietario del grupo.",
    "user_not_participant": "Ese usuario no está en el grupo.",
    "participant_id_invalid": "Ese usuario no existe o no lo conozco.",
    "message to delete not found": "Ese mensaje ya no existe.",
    "message can't be deleted": "No puedo borrar ese mensaje (¿es muy antiguo?).",
    "user not found": "No encuentro a ese usuario.",
    "method is available only for supergroups": "Esto solo funciona en supergrupos.",
    "not enough rights to manage pinned messages": "No tengo permiso para gestionar mensajes fijados.",
    "administrators_too_much": "Se alcanzó el máximo de administradores.",
}


def friendly_bad_request(message: str) -> str:
    low = message.lower()
    for key, text in _BAD_REQUEST_ES.items():
        if key in low:
            return text
    return f"Telegram rechazó la acción: {message}"


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    # Errores transitorios de red: PTB ya reintenta; solo registrar.
    if isinstance(err, (NetworkError, TimedOut)) and not isinstance(err, BadRequest):
        log.warning("Error de red transitorio: %s", err)
        return
    if isinstance(err, BadRequest):
        log.info("BadRequest: %s", err.message)
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text(friendly_bad_request(err.message))
        return
    if isinstance(err, RetryAfter):
        log.warning("Flood control de Telegram: reintentar en %ss", err.retry_after)
        return
    if isinstance(err, Forbidden):
        log.info("Telegram denegó la acción (Forbidden): %s", err)
        return
    if isinstance(err, MeguError):
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text(str(err))
        return

    log.error("Excepción no controlada", exc_info=err)
    owner_id = getattr(context.application.bot_data.get("config"), "owner_id", None)
    if owner_id and err is not None:
        tb = "".join(traceback.format_exception(None, err, err.__traceback__))[-3000:]
        try:
            await context.bot.send_message(
                owner_id, f"⚠️ <b>Error en Megu</b>\n<pre>{html.escape(tb)}</pre>", parse_mode="HTML"
            )
        except Exception:  # no provocar errores en cascada
            log.debug("No se pudo notificar el error al propietario", exc_info=True)
