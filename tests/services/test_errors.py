"""Traducción de errores de las APIs externas a mensajes seguros (services/errors.py)."""

import httpx
import pytest

from app.repositories.hardcover_repository import HardcoverError
from app.services import errors


def _status_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://example.test/volumes?key=SECRET-KEY")
    return httpx.HTTPStatusError("error", request=request, response=httpx.Response(status, request=request))


@pytest.mark.parametrize("exc, expected", [
    (_status_error(404), (errors.NOT_FOUND, "Libro no encontrado")),
    (_status_error(429), (errors.LIMIT, "Límite de peticiones alcanzado, prueba más tarde")),
    (_status_error(403), (errors.LIMIT, "Límite de peticiones alcanzado, prueba más tarde")),
    (_status_error(500), (errors.UNAVAILABLE, "Servicio no disponible temporalmente, prueba en unos segundos")),
    (_status_error(400), (errors.PROVIDER, "Error del proveedor de datos (400)")),
    (httpx.ConnectError("sin red"), (errors.CONNECTION, "Error de conexión con el proveedor de datos")),
    (HardcoverError("token inválido"), (errors.HARDCOVER, "Error al consultar Hardcover")),
])
def test_cada_tipo_de_error_tiene_su_tipo_y_mensaje(exc, expected):
    assert errors.classify(exc) == expected


def test_error_desconocido_no_se_clasifica():
    assert errors.classify(ValueError("dato raro")) is None


def test_los_mensajes_no_llevan_claves_ni_urls():
    for exc in [_status_error(404), _status_error(429), _status_error(400), _status_error(500)]:
        message = errors.classify(exc)[1]
        assert "SECRET" not in message and "http" not in message and "?" not in message
