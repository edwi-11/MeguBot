"""Cliente de AniList (GraphQL público, sin clave): https://graphql.anilist.co"""
from __future__ import annotations

import html
import re

from core.errors import ExternalServiceError
from services.http import request

URL = "https://graphql.anilist.co"

_MEDIA = """id title{romaji english native} format status episodes chapters volumes duration season seasonYear
averageScore genres description(asHtml:false) siteUrl coverImage{large}
nextAiringEpisode{airingAt timeUntilAiring episode} studios(isMain:true){nodes{name}} startDate{year month day}"""

MEDIA_Q = "query($q:String,$type:MediaType){Media(search:$q,type:$type,isAdult:false){" + _MEDIA + "}}"
CHARACTER_Q = """query($q:String){Character(search:$q){name{full native} image{large}
description(asHtml:false) siteUrl favourites gender age media(perPage:3,sort:POPULARITY_DESC){nodes{title{romaji english}}}}}"""
SEASON_Q = """query($season:MediaSeason,$year:Int,$n:Int){Page(perPage:$n){media(season:$season,seasonYear:$year,type:ANIME,
sort:POPULARITY_DESC,isAdult:false){title{romaji english} format episodes averageScore siteUrl status}}}"""
AIRING_Q = """query($n:Int){Page(perPage:$n){media(status:RELEASING,type:ANIME,sort:POPULARITY_DESC,isAdult:false){
title{romaji english} episodes siteUrl nextAiringEpisode{episode airingAt timeUntilAiring}}}}"""

STATUS_ES = {"FINISHED": "Finalizado", "RELEASING": "En emisión", "NOT_YET_RELEASED": "Próximamente",
             "CANCELLED": "Cancelado", "HIATUS": "En pausa"}
SEASON_ES = {"WINTER": "Invierno", "SPRING": "Primavera", "SUMMER": "Verano", "FALL": "Otoño"}


def clean_description(text: str | None, limit: int = 400) -> str:
    if not text:
        return "Sin sinopsis."
    text = re.sub(r"~!.*?!~", "", text, flags=re.S)          # spoilers
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def title(t: dict) -> str:
    return t.get("english") or t.get("romaji") or t.get("native") or "?"


async def query(client, gql: str, variables: dict) -> dict | None:
    """Devuelve `data` o None si no hay resultados (AniList responde 404 «Not Found»)."""
    r = await request(client, "POST", URL, "AniList", json={"query": gql, "variables": variables})
    if r.status_code == 429:
        wait = r.headers.get("Retry-After", "60")
        raise ExternalServiceError(f"AniList está limitando las peticiones. Inténtalo en {wait} s.")
    try:
        body = r.json()
    except ValueError:
        raise ExternalServiceError("AniList respondió algo inesperado. Inténtalo más tarde.") from None
    if r.status_code == 404:
        return None
    if r.status_code >= 500:
        raise ExternalServiceError("AniList no está disponible ahora mismo.")
    if body.get("errors"):
        raise ExternalServiceError("AniList rechazó la consulta.")
    return body.get("data")


async def media(client, name: str, kind: str) -> dict | None:
    data = await query(client, MEDIA_Q, {"q": name, "type": kind})
    return (data or {}).get("Media")


async def character(client, name: str) -> dict | None:
    return ((await query(client, CHARACTER_Q, {"q": name})) or {}).get("Character")


async def season(client, season_name: str, year: int, n: int = 10) -> list[dict]:
    data = await query(client, SEASON_Q, {"season": season_name, "year": year, "n": n})
    return ((data or {}).get("Page") or {}).get("media") or []


async def airing(client, n: int = 10) -> list[dict]:
    data = await query(client, AIRING_Q, {"n": n})
    return ((data or {}).get("Page") or {}).get("media") or []
