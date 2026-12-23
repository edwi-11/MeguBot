"""Cliente HTTP compartido (httpx) con errores traducidos a mensajes para el usuario."""
from __future__ import annotations

import httpx

from core.errors import ExternalServiceError

USER_AGENT = "MeguBot/0.1 (+telegram bot)"


def get_http(app) -> httpx.AsyncClient:
    client = app.bot_data.get("http")
    if client is None:
        client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0), headers={"User-Agent": USER_AGENT},
                                   follow_redirects=True)
        app.bot_data["http"] = client
    return client


async def close_http(app) -> None:
    client = app.bot_data.pop("http", None)
    if client is not None:
        await client.aclose()


async def request(client: httpx.AsyncClient, method: str, url: str, service: str, **kw) -> httpx.Response:
    try:
        return await client.request(method, url, **kw)
    except httpx.TimeoutException:
        raise ExternalServiceError(f"{service} tardó demasiado en responder. Inténtalo de nuevo en un momento.") from None
    except httpx.HTTPError:
        raise ExternalServiceError(f"No pude conectar con {service} ahora mismo.") from None
