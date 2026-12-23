"""Contenido guardable (texto + multimedia + botones) y su reenvío. Reutilizado por welcome, notas, triggers y reglas."""
from __future__ import annotations

from dataclasses import dataclass

from telegram import Message, ReplyParameters

from core.errors import MeguError
from helpers.formatting import build_markup, message_to_html, parse_buttons

CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096
_MEDIA = (  # (atributo del mensaje, content_type, método de envío, admite caption)
    ("photo", "photo", "send_photo", True),
    ("animation", "animation", "send_animation", True),   # antes que document: los GIF también traen document
    ("video", "video", "send_video", True),
    ("voice", "voice", "send_voice", True),
    ("audio", "audio", "send_audio", True),
    ("document", "document", "send_document", True),
    ("video_note", "video_note", "send_video_note", False),
    ("sticker", "sticker", "send_sticker", False),
)


@dataclass
class Saved:
    text: str | None
    content_type: str
    file_id: str | None
    buttons: list[list[dict]]


def _file_id(msg: Message) -> tuple[str, str] | None:
    for attr, ctype, _, _ in _MEDIA:
        obj = getattr(msg, attr, None)
        if obj:
            return ctype, (obj[-1].file_id if isinstance(obj, (list, tuple)) else obj.file_id)
    return None


def extract_saved(message: Message, raw_args: str, *, allow_empty: bool = False, skip_prefix: str | None = None) -> Saved:
    """Construye el contenido a guardar a partir del comando y (opcionalmente) del mensaje respondido."""
    reply = message.reply_to_message
    text_html: str | None = None
    ctype, fid = "text", None
    if raw_args.strip():
        text_html = message_to_html(message, raw_args.strip(), skip_prefix)
    if reply is not None:
        media = _file_id(reply)
        if media:
            ctype, fid = media
        if text_html is None:
            src = reply.text or reply.caption
            if src:
                text_html = message_to_html(reply, src)
    if text_html is None and ctype == "text" and not allow_empty:
        raise MeguError("Escribe el contenido tras el comando o responde a un mensaje.")
    clean, rows = parse_buttons(text_html or "")
    if not clean and ctype == "text" and not allow_empty:
        raise MeguError("El contenido no puede estar vacío.")
    return Saved(clean or None, ctype, fid, rows)


async def send_saved(bot, chat_id: int, saved, text: str | None, *, extra_buttons=None, reply_to: int | None = None,
                     thread_id: int | None = None):
    """Envía un contenido guardado con `text` ya renderizado (HTML). Devuelve el mensaje principal."""
    markup = build_markup(saved.buttons, extra_buttons)
    common = {"reply_parameters": ReplyParameters(reply_to, allow_sending_without_reply=True) if reply_to else None,
              "message_thread_id": thread_id}
    if saved.content_type == "text" or not saved.file_id:
        return await bot.send_message(chat_id, text or "​", parse_mode="HTML", reply_markup=markup,
                                      disable_web_page_preview=True, **common)
    method, captionable = next((m, c) for _, t, m, c in _MEDIA if t == saved.content_type)
    send = getattr(bot, method)
    kind = {"photo": "photo", "animation": "animation", "video": "video", "voice": "voice", "audio": "audio",
            "document": "document", "video_note": "video_note", "sticker": "sticker"}[saved.content_type]
    if captionable and (not text or len(text) <= CAPTION_LIMIT):
        return await send(chat_id, **{kind: saved.file_id}, caption=text or None, parse_mode="HTML",
                          reply_markup=markup, **common)
    first = await send(chat_id, **{kind: saved.file_id}, reply_markup=None if text else markup, **common)
    if text:  # stickers/notas de vídeo o textos largos: el texto va en un segundo mensaje
        await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True)
    return first
