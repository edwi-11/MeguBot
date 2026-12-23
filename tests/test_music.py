import httpx
import pytest
from sqlalchemy import select

from database.models import LastfmLink
from modules.music import module as music

from .conftest import reply_from

KEY = "k" * 32


@pytest.fixture(autouse=True)
def no_cooldown(monkeypatch):
    monkeypatch.setattr(music, "COOLDOWN", 0.0)


def lastfm(responses: dict, status=200):
    """responses: método -> cuerpo JSON (o callable(request))."""
    def handler(request):
        assert request.url.host == "ws.audioscrobbler.com" and request.url.params["api_key"] == KEY
        assert request.url.params["format"] == "json"
        body = responses[request.url.params["method"]]
        return httpx.Response(status, json=body(request) if callable(body) else body)
    return handler


def err(code, msg="x"):
    return {"error": code, "message": msg}


def user_info(name="RJ", playcount="123456"):
    return {"user": {"name": name, "playcount": playcount, "url": f"https://www.last.fm/user/{name}", "registered": {"unixtime": "1037793040"}}}


async def link(h, uid=50, name="RJ"):
    h.set_config(lastfm_api_key=KEY)
    h.use_http(lastfm({"user.getInfo": user_info(name)}))
    await h.send(f"/setuser {name}", user_id=uid)


async def test_without_api_key_it_explains_instead_of_failing(h):
    await h.send("/setuser rj", user_id=50)
    assert "LASTFM_API_KEY" in h.texts()[-1]


async def test_link_and_unlink_account(h):
    await link(h)
    assert "vinculada" in h.texts()[-1] and "RJ" in h.texts()[-1]
    async with h.db.session() as s:
        assert (await s.get(LastfmLink, 50)).username == "RJ"
    await h.send("/setuser Otro_Nombre", user_id=50)  # reemplaza
    await h.send("/unsetuser", user_id=50)
    async with h.db.session() as s:
        assert await s.get(LastfmLink, 50) is None
    await h.send("/unsetuser", user_id=50)
    assert "No tenías" in h.texts()[-1]


async def test_setuser_validation_and_unknown_user(h):
    h.set_config(lastfm_api_key=KEY)
    await h.send("/setuser", user_id=50)
    assert "Uso" in h.texts()[-1]
    await h.send("/setuser a", user_id=50)
    assert "Uso" in h.texts()[-1]
    h.use_http(lastfm({"user.getInfo": err(6, "User not found")}))
    await h.send("/setuser nadie_existe", user_id=50)
    assert "no encuentra" in h.texts()[-1]
    async with h.db.session() as s:
        assert (await s.execute(select(LastfmLink))).scalars().all() == []


def recent(n_playing=True):
    t1 = {"name": "One More Time", "artist": {"#text": "Daft Punk"}, "album": {"#text": "Discovery"}, "@attr": {"nowplaying": "true"}}
    t2 = {"name": "Aerodynamic", "artist": {"#text": "Daft Punk"}, "album": {"#text": "Discovery"}, "date": {"uts": "1"}}
    return {"recenttracks": {"track": [t1, t2] if n_playing else [t2]}}


async def test_nowplaying_and_last_played(h):
    await link(h)
    h.use_http(lastfm({"user.getRecentTracks": recent()}))
    await h.send("/np", user_id=50)
    assert "está escuchando" in h.texts()[-1] and "One More Time" in h.texts()[-1] and "Discovery" in h.texts()[-1]
    h.use_http(lastfm({"user.getRecentTracks": recent(False)}))
    await h.send("!lastfm", user_id=50)
    assert "Última canción" in h.texts()[-1] and "Aerodynamic" in h.texts()[-1]
    assert h.requests[-1].url.params["user"] == "RJ"


async def test_single_object_response_is_normalised(h):
    await link(h)
    h.use_http(lastfm({"user.getRecentTracks": {"recenttracks": {"track": {"name": "Solo", "artist": {"#text": "A"}}}}}))
    await h.send("/recent", user_id=50)
    assert "Solo — A" in h.texts()[-1]


async def test_reply_uses_the_other_persons_linked_account(h):
    await link(h, 50, "RJ")
    await h.send("hola", user_id=51)
    h.use_http(lastfm({"user.getRecentTracks": recent()}))
    await h.send("/np", user_id=50, reply_to=reply_from(51))
    assert "no ha vinculado" in h.texts()[-1] or "no ha vinculado" in h.texts()[-1].lower()
    await link(h, 51, "Otra")
    h.use_http(lastfm({"user.getRecentTracks": recent()}))
    await h.send("/np", user_id=50, reply_to=reply_from(51))
    assert h.requests[-1].url.params["user"] == "Otra"


async def test_not_linked_hint(h):
    h.set_config(lastfm_api_key=KEY)
    await h.send("/np", user_id=77)
    assert "/setuser" in h.texts()[-1]


async def test_tops_and_periods(h):
    await link(h)
    items = {"topartists": {"artist": [{"name": "Daft Punk", "playcount": "500"}, {"name": "Justice", "playcount": "300"}]}}
    h.use_http(lastfm({"user.getTopArtists": items}))
    await h.send("/topartists 1m", user_id=50)
    t = h.texts()[-1]
    assert h.requests[-1].url.params["period"] == "1month" and "1 mes" in t and "1. Daft Punk · 500 escuchas" in t
    h.use_http(lastfm({"user.getTopTracks": {"toptracks": {"track": [{"name": "Get Lucky", "artist": {"name": "Daft Punk"}, "playcount": "9"}]}}}))
    await h.send("/toptracks", user_id=50)
    assert h.requests[-1].url.params["period"] == "overall" and "Get Lucky — Daft Punk" in h.texts()[-1]
    h.use_http(lastfm({"user.getTopAlbums": {"topalbums": {"album": []}}}))
    await h.send("/topalbums 1y", user_id=50)
    assert "No hay datos" in h.texts()[-1]


async def test_scrobbles(h):
    await link(h)
    h.use_http(lastfm({"user.getInfo": user_info(playcount="123456")}))
    await h.send("/scrobbles", user_id=50)
    assert "123456 scrobbles" in h.texts()[-1] and "2002" in h.texts()[-1]


async def test_track_artist_album(h):
    h.set_config(lastfm_api_key=KEY)
    h.use_http(lastfm({"track.getInfo": {"track": {"name": "One More Time", "artist": {"name": "Daft Punk"}, "album": {"title": "Discovery"},
                                                  "listeners": "1500000", "playcount": "9000000", "toptags": {"tag": [{"name": "electronic"}]},
                                                  "url": "https://last.fm/t"}}}))
    await h.send("/track Daft Punk - One More Time", user_id=50)
    t = h.texts()[-1]
    assert "One More Time" in t and "1.500.000" in t and "electronic" in t
    assert h.requests[-1].url.params["artist"] == "Daft Punk" and h.requests[-1].url.params["track"] == "One More Time"
    await h.send("/track sin separador", user_id=50)
    assert "Uso: /track" in h.texts()[-1]
    h.use_http(lastfm({"artist.getInfo": {"artist": {"name": "Daft Punk", "stats": {"listeners": "5", "playcount": "6"},
                                                     "tags": {"tag": [{"name": "house"}]}, "similar": {"artist": [{"name": "Justice"}]}}}}))
    await h.send("/artist Daft Punk", user_id=50)
    assert "Daft Punk" in h.texts()[-1] and "Justice" in h.texts()[-1]
    h.use_http(lastfm({"album.getInfo": {"album": {"name": "Discovery", "artist": "Daft Punk", "listeners": "1", "playcount": "2",
                                                   "tracks": {"track": [{"name": "Aerodynamic"}, {"name": "Digital Love"}]}}}}))
    await h.send("/album Daft Punk - Discovery", user_id=50)
    assert "Discovery" in h.texts()[-1] and "Digital Love" in h.texts()[-1]


async def test_includes_user_playcount_when_linked(h):
    await link(h)
    h.use_http(lastfm({"artist.getInfo": {"artist": {"name": "X", "stats": {"listeners": "1", "playcount": "2", "userplaycount": "77"}}}}))
    await h.send("/artist X", user_id=50)
    assert "Tus escuchas: 77" in h.texts()[-1] and h.requests[-1].url.params["username"] == "RJ"


async def test_api_errors_are_translated(h):
    await link(h)
    for code, frag in ((29, "limitando"), (10, "no es válida"), (6, "no encuentra")):
        h.use_http(lastfm({"user.getRecentTracks": err(code)}))
        await h.send("/np", user_id=50)
        assert frag in h.texts()[-1]
    def boom(request):
        raise httpx.ConnectTimeout("t")
    h.use_http(boom)
    await h.send("/np", user_id=50)
    assert "tardó demasiado" in h.texts()[-1]


async def test_api_key_never_appears_in_replies(h):
    await link(h)
    h.use_http(lastfm({"user.getRecentTracks": err(10)}))
    await h.send("/np", user_id=50)
    assert KEY not in " ".join(str(t) for t in h.texts())
