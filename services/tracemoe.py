"""Cliente de trace.moe (identificar un anime a partir de una captura)."""
from __future__ import annotations

from core.errors import ExternalServiceError
from services.http import request

URL = "https://api.trace.moe/search"
MIN_SIMILARITY = 0.87  # por debajo, trace.moe recomienda tratarlo como «sin coincidencia»


async def search(client, image: bytes, api_key: str = "") -> list[dict]:
    headers = {"x-trace-key": api_key} if api_key else {}
    r = await request(client, "POST", URL, "trace.moe", params={"anilistInfo": "1", "cutBorders": "1"},
                      files={"image": ("image.jpg", image)}, headers=headers)
    if r.status_code in (402, 429):
        raise ExternalServiceError("trace.moe alcanzó su límite de búsquedas gratuitas. Inténtalo más tarde.")
    if r.status_code == 400:
        raise ExternalServiceError("trace.moe no pudo leer esa imagen.")
    if r.status_code >= 500:
        raise ExternalServiceError("trace.moe no está disponible ahora mismo.")
    try:
        body = r.json()
    except ValueError:
        raise ExternalServiceError("trace.moe respondió algo inesperado.") from None
    if body.get("error"):
        raise ExternalServiceError(f"trace.moe: {body['error']}")
    return sorted(body.get("result") or [], key=lambda x: x.get("similarity", 0), reverse=True)
