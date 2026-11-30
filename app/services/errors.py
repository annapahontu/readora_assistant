"""External API errors translated into safe messages (without keys, tokens or URLs).

Controllers turn them into HTTPException and tools return them as JSON,
so both say exactly the same thing.
"""

import httpx

from app.repositories.hardcover_repository import HardcoverError

NOT_FOUND = "not_found"
LIMIT = "limit"
UNAVAILABLE = "unavailable"
CONNECTION = "connection"
HARDCOVER = "hardcover"
PROVIDER = "provider"

MESSAGES = {
    NOT_FOUND: "Libro no encontrado",
    LIMIT: "Límite de peticiones alcanzado, prueba más tarde",
    UNAVAILABLE: "Servicio no disponible temporalmente, prueba en unos segundos",
    CONNECTION: "Error de conexión con el proveedor de datos",
    HARDCOVER: "Error al consultar Hardcover",
}


def classify(exc: Exception) -> tuple[str, str] | None:
    """Return (type, message) for an external API error, or None if it is not one of them."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 404:
            return NOT_FOUND, MESSAGES[NOT_FOUND]
        if status in (429, 403):
            return LIMIT, MESSAGES[LIMIT]
        if status >= 500:
            return UNAVAILABLE, MESSAGES[UNAVAILABLE]
        return PROVIDER, f"Error del proveedor de datos ({status})"
    if isinstance(exc, httpx.HTTPError):
        return CONNECTION, MESSAGES[CONNECTION]
    if isinstance(exc, HardcoverError):
        return HARDCOVER, MESSAGES[HARDCOVER]
    return None
