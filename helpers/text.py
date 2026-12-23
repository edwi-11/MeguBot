"""Utilidades de texto: palabras clave entre comillas, listas de términos y coincidencia por palabra."""
from __future__ import annotations

import re

from core.errors import MeguError

_TERM = re.compile(r'[“"]([^"”]+)[”"]|(\S+)')
MAX_TERM = 128


def norm_term(term: str) -> str:
    return re.sub(r"\s+", " ", term.strip().lower())


def split_keyword(raw: str) -> tuple[str, str, str]:
    """'"Hola Megu" texto' -> ('hola megu', 'texto', '"Hola Megu"'). Devuelve (clave, resto, prefijo consumido)."""
    raw = raw.lstrip()
    if not raw:
        raise MeguError("Indica la palabra clave.")
    if raw[0] in '"“':
        close = max(raw.find('"', 1), raw.find("”", 1))
        if close == -1:
            raise MeguError("Falta cerrar las comillas de la frase.")
        kw, consumed, rest = raw[1:close], raw[: close + 1], raw[close + 1:].lstrip()
    else:
        parts = raw.split(None, 1)
        kw, consumed, rest = parts[0], parts[0], (parts[1] if len(parts) > 1 else "")
    kw = norm_term(kw)
    if not kw:
        raise MeguError("La palabra clave no puede estar vacía.")
    if len(kw) > MAX_TERM:
        raise MeguError(f"La palabra clave admite como máximo {MAX_TERM} caracteres.")
    return kw, rest, consumed


def parse_terms(raw: str) -> list[str]:
    """'palabra "una frase" otra' -> ['palabra', 'una frase', 'otra'] (sin duplicados, normalizados)."""
    out: list[str] = []
    for m in _TERM.finditer(raw):
        t = norm_term(m.group(1) or m.group(2))
        if t and len(t) <= MAX_TERM and t not in out:
            out.append(t)
    return out


def compile_terms(terms) -> re.Pattern | None:
    """Patrón que reconoce cualquiera de los términos como palabra/frase completa, sin distinguir mayúsculas."""
    terms = sorted({t for t in terms if t}, key=len, reverse=True)
    if not terms:
        return None
    alts = "|".join(re.escape(t).replace(r"\ ", r"\s+") for t in terms)
    return re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.I | re.U)
