import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import httpx
import pytest

from modules.anime import module as anime

from .conftest import reply_from

MEDIA = {"id": 154587, "title": {"romaji": "Sousou no Frieren", "english": "Frieren: Beyond Journey's End", "native": "葬送のフリーレン"},
         "format": "TV", "status": "FINISHED", "episodes": 28, "duration": 24, "season": "FALL", "seasonYear": 2023,
         "averageScore": 91, "genres": ["Adventure", "Drama", "Fantasy"], "siteUrl": "https://anilist.co/anime/154587",
         "description": "La maga Frieren~!spoiler!~ vuelve.<br>Segunda línea &amp; fin.",
         "coverImage": {"large": "https://img/cover.jpg"}, "studios": {"nodes": [{"name": "Madhouse"}]},
         "nextAiringEpisode": None, "startDate": {"year": 2023, "month": 9, "day": 29}, "chapters": None, "volumes": None}


@pytest.fixture(autouse=True)
def no_cooldown(monkeypatch):
    monkeypatch.setattr(anime, "COOLDOWN", 0.0)


def graphql(data=None, status=200, errors=None):
    def handler(request):
        body = {"data": data} if data is not None else {"errors": errors or [{"message": "Not Found.", "status": 404}], "data": None}
        return httpx.Response(status, json=body)
    return handler


def sent_vars(h):
    return json.loads(h.requests[-1].content)["variables"]


async def test_anime_search_card(h):
    h.use_http(graphql({"Media": MEDIA}))
    await h.send("/anime Frieren", user_id=50)
    kw = h.api.send_photo.await_args.kwargs
    cap = kw["caption"]
    assert kw["photo"] == "https://img/cover.jpg"
    for frag in ("Frieren: Beyond Journey", "葬送のフリーレン", "Finalizado", "Episodios: 28 de 24 min", "Otoño 2023",
                 "Madhouse", "91/100", "Adventure", "29/9/2023", "Segunda línea & fin", "Ver en AniList"):
        assert frag in cap or frag.replace("&", "&amp;") in cap, frag
    assert "spoiler" not in cap and "<br" not in cap
    body = json.loads(h.requests[-1].content)
    assert "isAdult:false" in body["query"] and body["variables"] == {"q": "Frieren", "type": "ANIME"}
    assert h.requests[-1].url == "https://graphql.anilist.co"


async def test_not_found_and_missing_argument(h):
    h.use_http(graphql(status=404))
    await h.send("/anime zzzzzz", user_id=50)
    assert "No encontré «zzzzzz»" in h.texts()[-1]
    await h.send("/anime", user_id=50)
    assert "Indica un nombre" in h.texts()[-1]
    await h.send("/anime " + "x" * 101, user_id=50)
    assert "demasiado largo" in h.texts()[-1]


async def test_manga_card_and_cache(h):
    manga = {**MEDIA, "chapters": 380, "volumes": 41, "episodes": None, "title": {"romaji": "Berserk", "english": None, "native": None}}
    h.use_http(graphql({"Media": manga}))
    await h.send("/manga Berserk", user_id=50)
    assert "Capítulos: 380 · Volúmenes: 41" in h.api.send_photo.await_args.kwargs["caption"]
    assert sent_vars(h)["type"] == "MANGA"
    await h.send("/manga berserk", user_id=51)            # misma consulta: sale de la caché
    assert len(h.requests) == 1


async def test_rate_limit_between_queries(h, monkeypatch):
    monkeypatch.setattr(anime, "COOLDOWN", 30.0)
    h.use_http(graphql({"Media": MEDIA}))
    await h.send("/anime a", user_id=50)
    await h.send("/anime b", user_id=50)
    assert "Más despacio" in h.texts()[-1] and len(h.requests) == 1


async def test_character(h):
    char = {"name": {"full": "Megumin", "native": "めぐみん"}, "image": {"large": "https://img/m.jpg"}, "siteUrl": "https://anilist.co/character/1",
            "description": "Maga de explosiones.", "favourites": 9999, "gender": "Female", "age": "14",
            "media": {"nodes": [{"title": {"romaji": "Kono Subarashii", "english": "KonoSuba"}}]}}
    h.use_http(graphql({"Character": char}))
    await h.send("/char Megumin", user_id=50)
    cap = h.api.send_photo.await_args.kwargs["caption"]
    assert "Megumin" in cap and "めぐみん" in cap and "KonoSuba" in cap and "9999" in cap


async def test_airing_list_and_specific(h):
    items = [{"title": {"romaji": "One Piece", "english": None}, "siteUrl": "https://anilist.co/anime/21", "episodes": None,
              "nextAiringEpisode": {"episode": 1100, "airingAt": 1, "timeUntilAiring": 93600}},
             {"title": {"romaji": "Otro", "english": None}, "siteUrl": "https://anilist.co/anime/2", "episodes": 12, "nextAiringEpisode": None}]
    h.use_http(graphql({"Page": {"media": items}}))
    await h.send("/airing", user_id=50)
    t = h.texts()[-1]
    assert "One Piece" in t and "ep. 1100 en 1 día 2 horas" in t and "Otro" in t
    h.use_http(graphql({"Media": {**MEDIA, "status": "RELEASING", "nextAiringEpisode": {"episode": 5, "airingAt": 1, "timeUntilAiring": 7260}}}))
    await h.send("/airing frieren", user_id=50)
    assert "Episodio 5 en 2 horas 1 minuto" in h.texts()[-1]
    h.use_http(graphql({"Media": MEDIA}))
    await h.send("/airing algo terminado", user_id=50)
    assert "no tiene próximos episodios" in h.texts()[-1]


async def test_season_args_and_default(h):
    page = {"Page": {"media": [{"title": {"romaji": "A", "english": None}, "format": "TV", "episodes": 12, "averageScore": 80,
                                "siteUrl": "https://anilist.co/anime/1", "status": "RELEASING"}]}}
    h.use_http(graphql(page))
    await h.send("/season otoño 2024", user_id=50)
    assert sent_vars(h)["season"] == "FALL" and sent_vars(h)["year"] == 2024 and "Otoño 2024" in h.texts()[-1]
    await h.send("/season", user_id=51)
    assert sent_vars(h)["season"] in ("WINTER", "SPRING", "SUMMER", "FALL")
    await h.send("/season primavera hola", user_id=52)
    assert "Uso" in h.texts()[-1]


def test_season_of_months():
    from datetime import datetime, timezone
    assert [anime.season_of(datetime(2026, m, 1, tzinfo=timezone.utc))[0] for m in (1, 3, 4, 7, 10, 12)] == \
           ["WINTER", "WINTER", "SPRING", "SUMMER", "FALL", "FALL"]


async def test_service_errors_are_friendly(h):
    h.use_http(lambda r: httpx.Response(429, headers={"Retry-After": "42"}, json={}))
    await h.send("/anime x", user_id=50)
    assert "42 s" in h.texts()[-1]
    h.use_http(lambda r: httpx.Response(503, text="oops"))
    await h.send("/anime y", user_id=51)
    assert "AniList" in h.texts()[-1]
    def boom(request):
        raise httpx.ReadTimeout("t")
    h.use_http(boom)
    await h.send("/anime z", user_id=52)
    assert "tardó demasiado" in h.texts()[-1]
    def down(request):
        raise httpx.ConnectError("x")
    h.use_http(down)
    await h.send("/anime w", user_id=53)
    assert "No pude conectar" in h.texts()[-1]


async def test_photo_failure_falls_back_to_text(h):
    from telegram.error import BadRequest
    h.use_http(graphql({"Media": MEDIA}))
    h.api.send_photo.side_effect = BadRequest("Wrong file identifier/HTTP URL specified")
    await h.send("/anime Frieren", user_id=50)
    assert "Frieren: Beyond" in h.texts()[-1]


# --------------------------------------------------------------------- whatanime
PHOTO = {"photo": [{"file_id": "P1", "file_unique_id": "u", "width": 1, "height": 1}]}


def trace(similarity=0.95, adult=False, status=200, error=""):
    def handler(request):
        assert request.url.host == "api.trace.moe" and request.method == "POST"
        assert b"image" in request.content[:400]
        return httpx.Response(status, json={"frameCount": 1, "error": error, "result": [
            {"anilist": {"id": 154587, "title": {"romaji": "Sousou no Frieren", "english": None, "native": None}, "isAdult": adult},
             "episode": 3, "from": 754.5, "to": 760, "similarity": similarity, "image": "https://img/p.jpg", "video": "https://v"}]})
    return handler


def with_file(h):
    h.api.get_file.return_value = NS(download_as_bytearray=AsyncMock(return_value=bytearray(b"\xff\xd8jpg")))


async def test_whatanime_match(h):
    with_file(h)
    h.use_http(trace())
    await h.send("/whatanime", user_id=50, reply_to=reply_from(51, **PHOTO))
    cap = h.api.send_photo.await_args.kwargs["caption"]
    assert "Sousou no Frieren" in cap and "Episodio: 3" in cap and "minuto 12:34" in cap and "95.0 %" in cap
    assert "anilist.co/anime/154587" in cap


async def test_whatanime_low_similarity_adult_and_errors(h):
    with_file(h)
    h.use_http(trace(similarity=0.5))
    await h.send("/whatanime", user_id=50, reply_to=reply_from(51, **PHOTO))
    assert "No encontré una coincidencia fiable" in h.texts()[-1] and "50 %" in h.texts()[-1]
    h.use_http(trace(adult=True))
    h.api.send_photo.reset_mock()
    await h.send("/whatanime", user_id=51, reply_to=reply_from(52, **PHOTO))
    assert "adultos" in h.texts()[-1] and h.api.send_photo.await_count == 0
    h.use_http(trace(status=402))
    await h.send("/whatanime", user_id=52, reply_to=reply_from(53, **PHOTO))
    assert "límite" in h.texts()[-1]
    await h.send("/whatanime", user_id=53)
    assert "Responde a una captura" in h.texts()[-1]


async def test_whatanime_sends_key_when_configured(h):
    with_file(h)
    h.set_config(trace_moe_key="K123")
    h.use_http(trace())
    await h.send("/trace", user_id=50, reply_to=reply_from(51, **PHOTO))
    assert h.requests[-1].headers["x-trace-key"] == "K123"
