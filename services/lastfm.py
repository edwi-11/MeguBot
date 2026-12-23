"""Cliente de solo lectura de Last.fm (ws.audioscrobbler.com/2.0). Requiere LASTFM_API_KEY."""
from __future__ import annotations

from core.errors import ExternalServiceError, MeguError
from services.http import request

URL = "https://ws.audioscrobbler.com/2.0/"
PERIODS = {"overall": "toda la historia", "7day": "7 días", "1month": "1 mes", "3month": "3 meses",
           "6month": "6 meses", "12month": "12 meses"}
_ERRORS = {6: "Last.fm no encuentra ese usuario, artista o canción.", 10: "La clave de API de Last.fm no es válida.",
           26: "La clave de API de Last.fm está suspendida.", 29: "Last.fm está limitando las peticiones. Espera un poco.",
           11: "Last.fm no está disponible ahora mismo.", 16: "Last.fm no está disponible ahora mismo."}


class LastFM:
    def __init__(self, client, api_key: str):
        self.client, self.key = client, api_key

    async def call(self, method: str, **params) -> dict:
        if not self.key:
            raise MeguError("Last.fm no está configurado: el administrador del bot debe definir LASTFM_API_KEY.")
        r = await request(self.client, "GET", URL, "Last.fm",
                          params={"method": method, "api_key": self.key, "format": "json", **params})
        try:
            body = r.json()
        except ValueError:
            raise ExternalServiceError("Last.fm respondió algo inesperado.") from None
        if "error" in body:
            raise ExternalServiceError(_ERRORS.get(body["error"], f"Last.fm devolvió un error ({body.get('message', '?')})."))
        if r.status_code >= 500:
            raise ExternalServiceError("Last.fm no está disponible ahora mismo.")
        return body

    async def user_info(self, user: str) -> dict:
        return (await self.call("user.getInfo", user=user))["user"]

    async def recent(self, user: str, limit: int = 5) -> list[dict]:
        tracks = (await self.call("user.getRecentTracks", user=user, limit=limit))["recenttracks"].get("track", [])
        return [tracks] if isinstance(tracks, dict) else tracks  # con 1 resultado la API puede devolver un objeto

    async def top(self, kind: str, user: str, period: str, limit: int = 10) -> list[dict]:
        method, root, item = {"artists": ("user.getTopArtists", "topartists", "artist"),
                              "tracks": ("user.getTopTracks", "toptracks", "track"),
                              "albums": ("user.getTopAlbums", "topalbums", "album")}[kind]
        items = (await self.call(method, user=user, period=period, limit=limit))[root].get(item, [])
        return [items] if isinstance(items, dict) else items

    async def track_info(self, artist: str, track: str, user: str | None = None) -> dict:
        params = {"artist": artist, "track": track, "autocorrect": 1}
        if user:
            params["username"] = user
        return (await self.call("track.getInfo", **params))["track"]

    async def artist_info(self, artist: str, user: str | None = None) -> dict:
        params = {"artist": artist, "autocorrect": 1}
        if user:
            params["username"] = user
        return (await self.call("artist.getInfo", **params))["artist"]

    async def album_info(self, artist: str, album: str, user: str | None = None) -> dict:
        params = {"artist": artist, "album": album, "autocorrect": 1}
        if user:
            params["username"] = user
        return (await self.call("album.getInfo", **params))["album"]
