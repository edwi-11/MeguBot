"""Música: consultas de Last.fm (vinculación de cuentas, escuchas, tops, canciones, artistas y álbumes). Solo lectura."""
from __future__ import annotations

import html
import re

from sqlalchemy import delete
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit
from database.models import LastfmLink
from database.repositories.users import upsert_user
from helpers.targets import resolve_target
from services.http import get_http
from services.lastfm import PERIODS, LastFM

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 3.0
USER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,14}$")  # formato de usuario de Last.fm (2-15 caracteres)
PERIOD_WORDS = {"overall": "overall", "total": "overall", "all": "overall", "todo": "overall",
                "7d": "7day", "7day": "7day", "semana": "7day", "week": "7day",
                "1m": "1month", "1month": "1month", "mes": "1month", "month": "1month",
                "3m": "3month", "3month": "3month", "6m": "6month", "6month": "6month",
                "1y": "12month", "12m": "12month", "12month": "12month", "año": "12month", "ano": "12month", "year": "12month"}


def _fm(context) -> LastFM:
    cfg = context.application.bot_data["config"]
    return LastFM(get_http(context.application), cfg.lastfm_api_key)


async def _linked(context, user_id: int) -> str | None:
    async with context.application.bot_data["db"].session() as s:
        row = await s.get(LastfmLink, user_id)
        return row.username if row else None


async def _lastfm_user(update, context) -> tuple[str, int]:
    """Usuario de Last.fm de quien escribe, o de quien se responde / menciona. Devuelve (usuario_lastfm, id_telegram)."""
    me = update.effective_user
    own = update.effective_message.reply_to_message is None
    if own:
        uid = me.id
    else:
        target, _ = await resolve_target(update, context)
        uid = target.id
    name = await _linked(context, uid)
    if name is None:
        raise MeguError("No has vinculado tu cuenta de Last.fm. Usa /setuser tu_usuario." if own
                        else "Esa persona no ha vinculado su cuenta de Last.fm (/setuser).")
    return name, uid


def _period(args: list[str]) -> tuple[str, list[str]]:
    for i, a in enumerate(args):
        if a.lower() in PERIOD_WORDS:
            return PERIOD_WORDS[a.lower()], args[:i] + args[i + 1:]
    return "overall", args


def _artist_name(t: dict) -> str:
    a = t.get("artist") or {}
    return a.get("#text") or a.get("name") or "?"


async def cmd_setuser(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = context.args[0] if context.args else ""
    if not USER_RE.match(name):
        raise MeguError("Uso: /setuser tu_usuario_de_lastfm (2-15 caracteres: letras, números, «_» o «-»).")
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    info = await _fm(context).user_info(name)  # comprueba que existe
    real = info.get("name", name)
    async with context.application.bot_data["db"].session() as s:
        await upsert_user(s, update.effective_user)
        row = await s.get(LastfmLink, update.effective_user.id)
        if row is None:
            s.add(LastfmLink(user_id=update.effective_user.id, username=real))
        else:
            row.username = real
    await update.effective_message.reply_text(f"✅ Cuenta de Last.fm vinculada: <b>{E(real)}</b>.", parse_mode=HTML)


async def cmd_unsetuser(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    async with context.application.bot_data["db"].session() as s:
        n = (await s.execute(delete(LastfmLink).where(LastfmLink.user_id == update.effective_user.id))).rowcount
    await update.effective_message.reply_text("Cuenta de Last.fm desvinculada." if n else "No tenías ninguna cuenta vinculada.")


async def cmd_np(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user, _ = await _lastfm_user(update, context)
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    tracks = await _fm(context).recent(user, 1)
    if not tracks:
        raise MeguError(f"{user} aún no tiene escuchas en Last.fm.")
    t = tracks[0]
    playing = (t.get("@attr") or {}).get("nowplaying") == "true"
    head = f"🎧 <b>{E(user)}</b> está escuchando:" if playing else f"🎧 Última canción de <b>{E(user)}</b>:"
    album = (t.get("album") or {}).get("#text")
    text = f"{head}\n<b>{E(t['name'])}</b> — {E(_artist_name(t))}" + (f"\nÁlbum: {E(album)}" if album else "")
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cmd_recent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user, _ = await _lastfm_user(update, context)
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    tracks = await _fm(context).recent(user, 10)
    if not tracks:
        raise MeguError(f"{user} aún no tiene escuchas en Last.fm.")
    lines = [f"🕘 <b>Últimas canciones de {E(user)}</b>"]
    for t in tracks:
        mark = "▶️" if (t.get("@attr") or {}).get("nowplaying") == "true" else "•"
        lines.append(f"{mark} {E(t['name'])} — {E(_artist_name(t))}")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)


def _make_top(kind: str, label: str):
    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        period, _ = _period(list(context.args))
        user, _ = await _lastfm_user(update, context)
        hit(context, f"music:{update.effective_user.id}", COOLDOWN)
        items = await _fm(context).top(kind, user, period, 10)
        if not items:
            raise MeguError(f"No hay datos de {label} para {user} en ese periodo.")
        lines = [f"🏆 <b>Top {label} de {E(user)}</b> ({PERIODS[period]})"]
        for i, it in enumerate(items, 1):
            extra = "" if kind == "artists" else f" — {E(_artist_name(it))}"
            lines.append(f"{i}. {E(it['name'])}{extra} · {it.get('playcount', '?')} escuchas")
        await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)

    return cmd


async def cmd_scrobbles(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user, _ = await _lastfm_user(update, context)
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    info = await _fm(context).user_info(user)
    since = (info.get("registered") or {}).get("unixtime")
    text = f"📊 <b>{E(info.get('name', user))}</b>: {info.get('playcount', '?')} scrobbles"
    if since and str(since).isdigit():
        from datetime import datetime, timezone

        text += f" desde {datetime.fromtimestamp(int(since), timezone.utc):%d/%m/%Y}"
    if info.get("url"):
        text += f'\n<a href="{E(info["url"])}">Perfil en Last.fm</a>'
    await update.effective_message.reply_text(text, parse_mode=HTML, disable_web_page_preview=True)


def _split_pair(raw: str, what: str) -> tuple[str, str]:
    for sep in (" - ", " – ", " — ", " | "):
        if sep in raw:
            a, b = (x.strip() for x in raw.split(sep, 1))
            if a and b:
                return a, b
    raise MeguError(f"Uso: /{what} artista - {'canción' if what == 'track' else 'álbum'}")


def _fmt_int(v) -> str:
    return f"{int(v):,}".replace(",", ".") if str(v).isdigit() else str(v)


async def _linked_name_or_none(update, context) -> str | None:
    return await _linked(context, update.effective_user.id)


async def cmd_track(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    artist, track = _split_pair(context.raw_args, "track")
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    t = await _fm(context).track_info(artist, track, await _linked_name_or_none(update, context))
    lines = [f"🎵 <b>{E(t['name'])}</b> — {E(_artist_name(t))}"]
    if (t.get("album") or {}).get("title"):
        lines.append(f"Álbum: {E(t['album']['title'])}")
    lines.append(f"Oyentes: {_fmt_int(t.get('listeners', '?'))} · Escuchas: {_fmt_int(t.get('playcount', '?'))}")
    if t.get("userplaycount") is not None:
        lines.append(f"Tus escuchas: {t['userplaycount']}")
    tags = [x["name"] for x in (t.get("toptags") or {}).get("tag", [])[:4]]
    if tags:
        lines.append(f"Etiquetas: {E(', '.join(tags))}")
    if t.get("url"):
        lines.append(f'<a href="{E(t["url"])}">Ver en Last.fm</a>')
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


async def cmd_artist(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = context.raw_args.strip()
    if not name:
        raise MeguError("Uso: /artist nombre")
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    a = await _fm(context).artist_info(name, await _linked_name_or_none(update, context))
    stats = a.get("stats") or {}
    lines = [f"🎤 <b>{E(a['name'])}</b>", f"Oyentes: {_fmt_int(stats.get('listeners', '?'))} · Escuchas: {_fmt_int(stats.get('playcount', '?'))}"]
    if stats.get("userplaycount") is not None:
        lines.append(f"Tus escuchas: {stats['userplaycount']}")
    tags = [x["name"] for x in (a.get("tags") or {}).get("tag", [])[:4]]
    if tags:
        lines.append(f"Etiquetas: {E(', '.join(tags))}")
    similar = [x["name"] for x in (a.get("similar") or {}).get("artist", [])[:4]]
    if similar:
        lines.append(f"Similares: {E(', '.join(similar))}")
    if a.get("url"):
        lines.append(f'<a href="{E(a["url"])}">Ver en Last.fm</a>')
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


async def cmd_album(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    artist, album = _split_pair(context.raw_args, "album")
    hit(context, f"music:{update.effective_user.id}", COOLDOWN)
    a = await _fm(context).album_info(artist, album, await _linked_name_or_none(update, context))
    lines = [f"💿 <b>{E(a['name'])}</b> — {E(a.get('artist', '?') if isinstance(a.get('artist'), str) else _artist_name(a))}",
             f"Oyentes: {_fmt_int(a.get('listeners', '?'))} · Escuchas: {_fmt_int(a.get('playcount', '?'))}"]
    if a.get("userplaycount") is not None:
        lines.append(f"Tus escuchas: {a['userplaycount']}")
    tracks = (a.get("tracks") or {}).get("track", [])
    tracks = [tracks] if isinstance(tracks, dict) else tracks
    if tracks:
        lines.append("Canciones: " + E(", ".join(t["name"] for t in tracks[:8])) + ("…" if len(tracks) > 8 else ""))
    if a.get("url"):
        lines.append(f'<a href="{E(a["url"])}">Ver en Last.fm</a>')
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML, disable_web_page_preview=True)


U = Permission.USER
MODULE = Module(
    name="music",
    title="Last.FM",
    description="Consultas de Last.fm (solo lectura; Megu no registra scrobbles por ti): vincula tu cuenta con /setuser y "
                "consulta lo que escuchas, tus tops, tus scrobbles y datos de canciones, artistas y álbumes. "
                "Con respuesta a otra persona, usa la cuenta que ella haya vinculado. Periodos: 7d, 1m, 3m, 6m, 1y, total. "
                "Requiere que el administrador del bot configure LASTFM_API_KEY.",
    commands=(
        CommandSpec("setuser", cmd_setuser, "Vincula tu cuenta de Last.fm.", "/setuser <usuario>", U, ("/setuser rj",),
                    aliases=("lfmuser",)),
        CommandSpec("unsetuser", cmd_unsetuser, "Desvincula tu cuenta de Last.fm.", "/unsetuser", U),
        CommandSpec("np", cmd_np, "Lo que estás escuchando (o la última canción).", "/np", U,
                    ("/np", "responde a alguien y /np"), aliases=("nowplaying", "lastfm")),
        CommandSpec("recent", cmd_recent, "Tus últimas 10 canciones.", "/recent", U),
        CommandSpec("topartists", _make_top("artists", "artistas"), "Tus artistas más escuchados.", "/topartists [periodo]", U,
                    ("/topartists 1m",)),
        CommandSpec("toptracks", _make_top("tracks", "canciones"), "Tus canciones más escuchadas.", "/toptracks [periodo]", U),
        CommandSpec("topalbums", _make_top("albums", "álbumes"), "Tus álbumes más escuchados.", "/topalbums [periodo]", U),
        CommandSpec("scrobbles", cmd_scrobbles, "Total de scrobbles de tu cuenta.", "/scrobbles", U),
        CommandSpec("track", cmd_track, "Información de una canción.", "/track artista - canción", U,
                    ("/track Daft Punk - One More Time",)),
        CommandSpec("artist", cmd_artist, "Información de un artista.", "/artist nombre", U, ("/artist Daft Punk",)),
        CommandSpec("album", cmd_album, "Información de un álbum.", "/album artista - álbum", U,
                    ("/album Daft Punk - Discovery",)),
    ),
)
