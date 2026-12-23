"""Sistema de formato de Megu: Markdown básico -> HTML, variables y botones inline.

Sintaxis de texto (como en la Megu/Marie clásica):
  *negrita*  _cursiva_  `código`  ```bloque```  [texto](https://enlace)
Botones:  [Texto](buttonurl://https://ejemplo.com)  y  [Texto](buttonurl://t.me/usuario:same)  (":same" = misma fila)
Variables: {first} {last} {fullname} {username} {mention} {id} {count} {chatname}
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from core.errors import MeguError

VARIABLES = ("first", "last", "fullname", "username", "mention", "id", "count", "chatname")
_ALLOWED_SCHEMES = ("http://", "https://", "tg://")
_BTN_MD = re.compile(r"\[(?P<t>[^\]]+)\]\(buttonurl://(?P<u>[^)\s]+?)(?P<same>:same)?\)")
_BTN_HTML = re.compile(r'<a href="buttonurl://(?P<u>[^"]+?)(?P<same>:same)?">(?P<t>.*?)</a>', re.S)


def normalize_url(raw: str) -> str:
    url = html.unescape(raw.strip())
    if url.startswith(_ALLOWED_SCHEMES):
        return url
    if re.match(r"^(t\.me|telegram\.me)/", url) or re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
        return "https://" + url
    raise MeguError(f"Enlace de botón no válido: {url}. Usa http(s)://, tg:// o t.me/…")


def parse_buttons(text: str) -> tuple[str, list[list[dict]]]:
    """Extrae los botones del texto. Devuelve (texto limpio, filas [[{text,url}]])."""
    rows: list[list[dict]] = []

    def grab(m: re.Match) -> str:
        btn = {"text": html.unescape(m.group("t")).strip(), "url": normalize_url(m.group("u"))}
        if not btn["text"]:
            raise MeguError("Un botón no puede tener el texto vacío.")
        if m.group("same") and rows:
            rows[-1].append(btn)
        else:
            rows.append([btn])
        return ""

    text = _BTN_HTML.sub(grab, text)
    text = _BTN_MD.sub(grab, text)
    return text.strip(), rows


def build_markup(rows: list[list[dict]] | None, extra: list[InlineKeyboardButton] | None = None):
    kb = [[InlineKeyboardButton(b["text"], url=b["url"]) for b in row] for row in (rows or [])]
    if extra:
        kb.append(extra)
    return InlineKeyboardMarkup(kb) if kb else None


def md_to_html(text: str) -> str:
    """Convierte el Markdown básico de Megu a HTML de Telegram (escapando todo lo demás)."""
    stash: list[str] = []

    def keep(fragment: str) -> str:
        stash.append(fragment)
        return f"\x00{len(stash) - 1}\x00"

    text = html.escape(text, quote=False)
    text = _BTN_MD.sub(lambda m: keep(m.group(0)), text)  # los botones no se tocan
    text = re.sub(r"```(?:\w+\n)?(.+?)```", lambda m: keep(f"<pre>{m.group(1).strip(chr(10))}</pre>"), text, flags=re.S)
    text = re.sub(r"`([^`\n]+)`", lambda m: keep(f"<code>{m.group(1)}</code>"), text)

    def link(m: re.Match) -> str:
        url = m.group(2).strip()
        if not url.startswith(_ALLOWED_SCHEMES + ("mailto:",)):
            return m.group(0)
        return keep(f'<a href="{html.escape(html.unescape(url), quote=True)}">{m.group(1)}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<b>\1</b>", text, flags=re.S)
    text = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<i>\1</i>", text, flags=re.S)
    return re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], text)


_ENTITY_FORMATS = {"bold", "italic", "underline", "strikethrough", "code", "pre", "text_link", "spoiler", "blockquote"}


def message_to_html(message, raw_text: str, skip_prefix: str | None = None) -> str:
    """HTML del texto del usuario: si usó formato nativo de Telegram se respeta; si no, se interpreta Markdown."""
    ents = message.entities or message.caption_entities or ()
    if any(e.type in _ENTITY_FORMATS for e in ents):
        full = message.text_html if message.text else message.caption_html
        # El texto HTML incluye el comando inicial; se elimina.
        full = re.sub(r"^\s*[/!]\w+(@\w+)?\s*", "", full or "", count=1)
        if skip_prefix:  # p. ej. la palabra clave de /settrigger
            pre = html.escape(skip_prefix, quote=False)
            if full.startswith(pre):
                full = full[len(pre):].lstrip()
        return full
    return md_to_html(raw_text)


@dataclass
class Subject:
    first: str
    last: str
    username: str
    id: int


def render(template: str, user, chat, count: int | None = None) -> str:
    """Sustituye las variables (HTML-escapadas) en una plantilla ya convertida a HTML."""
    first = html.escape(user.first_name or "")
    last = html.escape(user.last_name or "")
    full = (first + " " + last).strip()
    mention = f'<a href="tg://user?id={user.id}">{full or user.id}</a>'
    values = {
        "first": first, "last": last, "fullname": full,
        "username": f"@{html.escape(user.username)}" if user.username else mention,
        "mention": mention, "id": str(user.id),
        "count": str(count if count is not None else "?"),
        "chatname": html.escape(chat.title or ""),
    }
    return re.sub(r"\{(" + "|".join(VARIABLES) + r")\}", lambda m: values[m.group(1)], template)
