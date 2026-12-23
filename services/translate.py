"""Traducción de texto: MyMemory (gratis, por defecto) o un servidor LibreTranslate propio (opcional)."""
from __future__ import annotations

import re

from core.errors import ExternalServiceError
from services.http import request

MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MAX_CHUNK_BYTES = 450          # MyMemory documenta un máximo de 500 bytes por consulta
MAX_CHARS = 1000               # tope por petición del usuario (protege la cuota diaria)

LANGS = {
    "es": "español", "en": "inglés", "pt": "portugués", "fr": "francés", "de": "alemán", "it": "italiano", "ja": "japonés",
    "ko": "coreano", "zh": "chino", "ru": "ruso", "ar": "árabe", "hi": "hindi", "tr": "turco", "nl": "neerlandés",
    "pl": "polaco", "uk": "ucraniano", "sv": "sueco", "da": "danés", "no": "noruego", "fi": "finés", "el": "griego",
    "he": "hebreo", "id": "indonesio", "vi": "vietnamita", "th": "tailandés", "cs": "checo", "ro": "rumano", "hu": "húngaro",
    "ca": "catalán", "la": "latín", "eo": "esperanto", "fa": "persa", "bn": "bengalí", "sw": "suajili", "ms": "malayo",
}
NAMES = {v: k for k, v in LANGS.items()} | {"ingles": "en", "portugues": "pt", "frances": "fr", "aleman": "de", "japones": "ja",
                                              "coreano": "ko", "arabe": "ar", "ucraniano": "uk", "espanol": "es", "ingles ": "en",
                                              "english": "en", "spanish": "es", "french": "fr", "german": "de", "chinese": "zh"}


def parse_lang(token: str) -> str | None:
    t = token.lower().strip()
    return t if t in LANGS else NAMES.get(t)


def split_chunks(text: str, limit: int = MAX_CHUNK_BYTES) -> list[str]:
    """Parte el texto por frases sin superar `limit` bytes UTF-8 por trozo."""
    sentences = re.split(r"(?<=[.!?¡¿\n])\s+", text.strip())
    chunks, cur = [], ""
    for s in sentences:
        while len(s.encode()) > limit:  # frase gigante: cortar por palabras
            cut = s[:limit]
            while len(cut.encode()) > limit:
                cut = cut[:-1]
            sp = cut.rfind(" ")
            cut = cut[:sp] if sp > 0 else cut
            chunks.append(cut)
            s = s[len(cut):].lstrip()
        if cur and len((cur + " " + s).encode()) > limit:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


async def _mymemory(client, text: str, source: str, target: str, email: str) -> str:
    params = {"q": text, "langpair": f"{'Autodetect' if source == 'auto' else source}|{target}"}
    if email:
        params["de"] = email
    r = await request(client, "GET", MYMEMORY_URL, "MyMemory", params=params)
    try:
        body = r.json()
    except ValueError:
        raise ExternalServiceError("El traductor respondió algo inesperado.") from None
    status = int(body.get("responseStatus") or r.status_code)
    out = (body.get("responseData") or {}).get("translatedText") or ""
    if status == 429 or "USED ALL AVAILABLE FREE TRANSLATIONS" in out.upper():
        raise ExternalServiceError("Se agotó la cuota diaria gratuita del traductor. Inténtalo mañana.")
    if status != 200:
        if "DISTINCT LANGUAGES" in str(body.get("responseDetails", "")).upper():
            raise ExternalServiceError("El texto ya está en ese idioma.")
        raise ExternalServiceError("El traductor no pudo procesar ese texto.")
    return out


async def _libretranslate(client, url: str, key: str, text: str, source: str, target: str) -> str:
    payload = {"q": text, "source": source, "target": target, "format": "text"}
    if key:
        payload["api_key"] = key
    r = await request(client, "POST", f"{url}/translate", "LibreTranslate", json=payload)
    if r.status_code == 429:
        raise ExternalServiceError("El servidor de traducción está limitando las peticiones. Espera un poco.")
    if r.status_code >= 400:
        raise ExternalServiceError("El servidor de traducción rechazó la petición.")
    try:
        return r.json()["translatedText"]
    except (ValueError, KeyError):
        raise ExternalServiceError("El traductor respondió algo inesperado.") from None


async def translate(client, cfg, text: str, target: str, source: str = "auto") -> str:
    out = []
    if cfg.libretranslate_url:
        return await _libretranslate(client, cfg.libretranslate_url, cfg.libretranslate_key, text, source, target)
    for chunk in split_chunks(text):
        out.append(await _mymemory(client, chunk, source, target, cfg.translate_email))
    return " ".join(out)
