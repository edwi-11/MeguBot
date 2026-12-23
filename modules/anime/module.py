"""Anime y manga: AniList (búsqueda, personajes, temporadas, en emisión) y trace.moe (identificar capturas)."""
from __future__ import annotations

import html
from datetime import datetime, timezone

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit
from services import anilist, tracemoe
from services.cache import cached
from services.http import get_http
from helpers.timefmt import format_elapsed

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 3.0      # segundos entre consultas del mismo usuario
CACHE_TTL = 600.0
SEASON_WORDS = {"invierno": "WINTER", "winter": "WINTER", "primavera": "SPRING", "spring": "SPRING",
                "verano": "SUMMER", "summer": "SUMMER", "otoño": "FALL", "otono": "FALL", "fall": "FALL", "autumn": "FALL"}


def season_of(now: datetime | None = None) -> tuple[str, int]:
    now = now or datetime.now(timezone.utc)
    return ("WINTER", "SPRING", "SUMMER", "FALL")[(now.month - 1) // 3], now.year


def _query_arg(context) -> str:
    q = context.raw_args.strip()
    if not q:
        raise MeguError("Indica un nombre. Ejemplo: /anime Frieren")
    if len(q) > 100:
        raise MeguError("El nombre es demasiado largo (máx. 100 caracteres).")
    return q


def _date(d: dict | None) -> str | None:
    if not d or not d.get("year"):
        return None
    return "/".join(str(x) for x in (d.get("day"), d.get("month"), d["year"]) if x)


def media_caption(m: dict, kind: str) -> str:
    t = m["title"]
    lines = [f"<b>{E(anilist.title(t))}</b>"]
    if t.get("native") and t["native"] != anilist.title(t):
        lines[0] += f" · {E(t['native'])}"
    info = [m.get("format"), anilist.STATUS_ES.get(m.get("status"), m.get("status"))]
    lines.append(" · ".join(E(str(x)) for x in info if x))
    if kind == "ANIME":
        if m.get("episodes"):
            lines.append(f"Episodios: {m['episodes']}" + (f" de {m['duration']} min" if m.get("duration") else ""))
        if m.get("season") and m.get("seasonYear"):
            lines.append(f"Temporada: {anilist.SEASON_ES.get(m['season'], m['season'])} {m['seasonYear']}")
        studios = [n["name"] for n in (m.get("studios") or {}).get("nodes", [])]
        if studios:
            lines.append(f"Estudio: {E(', '.join(studios))}")
        nxt = m.get("nextAiringEpisode")
        if nxt:
            lines.append(f"Próximo episodio: {nxt['episode']} en {format_elapsed(nxt['timeUntilAiring'])}")
    else:
        if m.get("chapters") or m.get("volumes"):
            lines.append(f"Capítulos: {m.get('chapters') or '?'} · Volúmenes: {m.get('volumes') or '?'}")
    if m.get("averageScore"):
        lines.append(f"Puntuación: {m['averageScore']}/100")
    if m.get("genres"):
        lines.append(f"Géneros: {E(', '.join(m['genres'][:6]))}")
    if _date(m.get("startDate")):
        lines.append(f"Estreno: {_date(m['startDate'])}")
    lines.append("")
    lines.append(E(anilist.clean_description(m.get("description"))))
    lines.append(f'\n<a href="{E(m["siteUrl"])}">Ver en AniList</a>')
    return "\n".join(lines)


async def _reply(update, text: str, image: str | None) -> None:
    msg = update.effective_message
    if image and len(text) <= 1024:
        try:
            await msg.reply_photo(image, caption=text, parse_mode=HTML)
            return
        except TelegramError:
            pass  # si Telegram no puede descargar la imagen, se envía solo el texto
    await msg.reply_text(text, parse_mode=HTML, disable_web_page_preview=True)


def _make_media_cmd(kind: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        q = _query_arg(context)
        hit(context, f"anime:{update.effective_user.id}", COOLDOWN)
        client = get_http(context.application)
        m = await cached(context.application, (kind, q.lower()), CACHE_TTL, lambda: anilist.media(client, q, kind))
        if m is None:
            raise MeguError(f"No encontré «{q}».")
        await _reply(update, media_caption(m, kind), (m.get("coverImage") or {}).get("large"))

    return cmd


async def cmd_character(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = _query_arg(context)
    hit(context, f"anime:{update.effective_user.id}", COOLDOWN)
    client = get_http(context.application)
    c = await cached(context.application, ("char", q.lower()), CACHE_TTL, lambda: anilist.character(client, q))
    if c is None:
        raise MeguError(f"No encontré ningún personaje «{q}».")
    lines = [f"<b>{E(c['name']['full'])}</b>" + (f" · {E(c['name']['native'])}" if c["name"].get("native") else "")]
    meta = [x for x in (c.get("gender"), f"{c['age']} años" if c.get("age") else None,
                        f"❤️ {c['favourites']}" if c.get("favourites") else None) if x]
    if meta:
        lines.append(" · ".join(E(str(x)) for x in meta))
    works = [anilist.title(n["title"]) for n in (c.get("media") or {}).get("nodes", [])]
    if works:
        lines.append(f"Aparece en: {E(', '.join(works))}")
    lines.append("")
    lines.append(E(anilist.clean_description(c.get("description"), 350)))
    lines.append(f'\n<a href="{E(c["siteUrl"])}">Ver en AniList</a>')
    await _reply(update, "\n".join(lines), (c.get("image") or {}).get("large"))


async def cmd_airing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    hit(context, f"anime:{update.effective_user.id}", COOLDOWN)
    client = get_http(context.application)
    q = context.raw_args.strip()
    if q:  # próximo episodio de un anime concreto
        m = await cached(context.application, ("ANIME", q.lower()), CACHE_TTL, lambda: anilist.media(client, q, "ANIME"))
        if m is None:
            raise MeguError(f"No encontré «{q}».")
        nxt = m.get("nextAiringEpisode")
        name = E(anilist.title(m["title"]))
        text = (f"<b>{name}</b>\nEpisodio {nxt['episode']} en {format_elapsed(nxt['timeUntilAiring'])}." if nxt else
                f"<b>{name}</b> no tiene próximos episodios programados ({anilist.STATUS_ES.get(m.get('status'), m.get('status'))}).")
        await update.effective_message.reply_text(text, parse_mode=HTML, disable_web_page_preview=True)
        return
    items = await cached(context.application, ("airing",), CACHE_TTL, lambda: anilist.airing(client, 10))
    if not items:
        raise MeguError("No hay datos de emisión ahora mismo.")
    lines = ["<b>📺 En emisión (más populares)</b>"]
    for m in items:
        nxt = m.get("nextAiringEpisode")
        when = f" — ep. {nxt['episode']} en {format_elapsed(nxt['timeUntilAiring'])}" if nxt else ""
        lines.append(f'• <a href="{E(m["siteUrl"])}">{E(anilist.title(m["title"]))}</a>{when}')
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


async def cmd_season(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    season, year = season_of()
    for arg in context.args:
        if arg.lower() in SEASON_WORDS:
            season = SEASON_WORDS[arg.lower()]
        elif arg.isdigit() and 1960 <= int(arg) <= datetime.now(timezone.utc).year + 2:
            year = int(arg)
        else:
            raise MeguError("Uso: /season [invierno|primavera|verano|otoño] [año]")
    hit(context, f"anime:{update.effective_user.id}", COOLDOWN)
    client = get_http(context.application)
    items = await cached(context.application, ("season", season, year), CACHE_TTL, lambda: anilist.season(client, season, year, 10))
    if not items:
        raise MeguError(f"No hay anime registrado para {anilist.SEASON_ES[season]} {year}.")
    lines = [f"<b>🌸 {anilist.SEASON_ES[season]} {year} (más populares)</b>"]
    for m in items:
        score = f" · {m['averageScore']}/100" if m.get("averageScore") else ""
        lines.append(f'• <a href="{E(m["siteUrl"])}">{E(anilist.title(m["title"]))}</a> ({E(m.get("format") or "?")}){score}')
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


async def cmd_whatanime(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    reply = msg.reply_to_message
    file_id = reply.photo[-1].file_id if reply is not None and reply.photo else None
    if file_id is None:
        raise MeguError("Responde a una captura (foto) del anime con /whatanime.")
    hit(context, f"whatanime:{update.effective_user.id}", 10.0)
    data = bytes(await (await context.bot.get_file(file_id)).download_as_bytearray())
    results = await tracemoe.search(get_http(context.application), data, context.application.bot_data["config"].trace_moe_key)
    if not results or results[0].get("similarity", 0) < tracemoe.MIN_SIMILARITY:
        best = f" (mejor coincidencia: {results[0]['similarity'] * 100:.0f} %)" if results else ""
        raise MeguError("No encontré una coincidencia fiable" + best + ". Prueba con una captura más completa, sin recortes.")
    top = results[0]
    info = top.get("anilist") or {}
    name = anilist.title(info["title"]) if isinstance(info, dict) and info.get("title") else "Desconocido"
    t = int(top.get("from") or 0)
    lines = [f"<b>{E(name)}</b>", f"Episodio: {top.get('episode') or '?'} · minuto {t // 60}:{t % 60:02d}",
             f"Similitud: {top['similarity'] * 100:.1f} %"]
    if isinstance(info, dict) and info.get("id"):
        lines.append(f'<a href="https://anilist.co/anime/{info["id"]}">Ver en AniList</a>')
    if isinstance(info, dict) and info.get("isAdult"):
        lines.append("🔞 Contenido para adultos: no muestro la imagen.")
        await msg.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)
        return
    await _reply(update, "\n".join(lines), top.get("image"))


U = Permission.USER
MODULE = Module(
    name="anime",
    title="Anime",
    description="Anime y manga con datos de AniList (sin contenido adulto): búsqueda, personajes, temporadas, "
                "emisión actual y próximos episodios. /whatanime identifica el anime de una captura con trace.moe. "
                "Las consultas se guardan 10 min en caché y hay una pausa de 3 s entre consultas por usuario.",
    commands=(
        CommandSpec("anime", _make_media_cmd("ANIME"), "Busca un anime.", "/anime <nombre>", U, ("/anime Frieren",), aliases=("ani",)),
        CommandSpec("manga", _make_media_cmd("MANGA"), "Busca un manga.", "/manga <nombre>", U, ("/manga Berserk",)),
        CommandSpec("character", cmd_character, "Busca un personaje.", "/character <nombre>", U, ("/character Megumin",),
                    aliases=("char",)),
        CommandSpec("airing", cmd_airing, "Anime en emisión, o el próximo episodio de uno concreto.", "/airing [nombre]", U,
                    ("/airing", "/airing One Piece")),
        CommandSpec("season", cmd_season, "Anime de una temporada (por defecto, la actual).",
                    "/season [invierno|primavera|verano|otoño] [año]", U, ("/season", "/season otoño 2024")),
        CommandSpec("whatanime", cmd_whatanime, "Identifica el anime de una captura (responde a una foto).", "/whatanime", U,
                    ("responde a una captura y /whatanime",), aliases=("trace",)),
    ),
)
