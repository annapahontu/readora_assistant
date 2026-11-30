"""book_controller: translation of errors to HTTPException without leaking sensitive data."""

import httpx
import pytest
from fastapi import HTTPException

from app.controllers import book_controller
from app.repositories.hardcover_repository import HardcoverError
from app.services import book_service

SECRET_URL = "https://www.googleapis.com/books/v1/volumes/abc?key=SECRET-KEY-123"


def _status_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", SECRET_URL, headers={"authorization": "Bearer SECRET-TOKEN"})
    response = httpx.Response(status, request=request, text="detalle interno con SECRET-KEY-123")
    return httpx.HTTPStatusError(f"Error {status} en {SECRET_URL}", request=request, response=response)


def _raise(exc):
    def func(*args, **kwargs):
        raise exc
    return func


ERROR_CASES = [
    (_status_error(404), 404, "Libro no encontrado"),
    (_status_error(429), 503, "Límite de peticiones alcanzado, prueba más tarde"),
    (_status_error(403), 503, "Límite de peticiones alcanzado, prueba más tarde"),
    (_status_error(500), 503, "Servicio no disponible temporalmente, prueba en unos segundos"),
    (_status_error(503), 503, "Servicio no disponible temporalmente, prueba en unos segundos"),
    (_status_error(400), 502, "Error del proveedor de datos (400)"),
    (httpx.ConnectError(f"No se pudo conectar a {SECRET_URL}"), 502, "Error de conexión con el proveedor de datos"),
    (httpx.ReadTimeout("timeout"), 502, "Error de conexión con el proveedor de datos"),
    (HardcoverError("token SECRET-TOKEN inválido"), 502, "Error al consultar Hardcover"),
]


@pytest.mark.parametrize("exc, status, message", ERROR_CASES)
def test_cada_error_se_traduce_a_su_codigo_y_mensaje(monkeypatch, exc, status, message):
    monkeypatch.setattr(book_service, "get_details", _raise(exc))
    with pytest.raises(HTTPException) as info:
        book_controller.get_book_details("abc")
    assert info.value.status_code == status
    assert info.value.detail == message


@pytest.mark.parametrize("exc, status, message", ERROR_CASES)
def test_ningun_mensaje_contiene_claves_tokens_ni_urls(monkeypatch, exc, status, message):
    monkeypatch.setattr(book_service, "get_details", _raise(exc))
    with pytest.raises(HTTPException) as info:
        book_controller.get_book_details("abc")
    detail = info.value.detail
    for forbidden in ("SECRET", "key=", "Bearer", "http://", "https://", "?"):
        assert forbidden not in detail


def test_busqueda_sin_query_title_ni_author_da_400():
    with pytest.raises(HTTPException) as info:
        book_controller.search_books(None, None, None, None, "relevance")
    assert info.value.status_code == 400
    assert info.value.detail == "Indica al menos query, title o author"


def test_busqueda_solo_con_espacios_da_400():
    with pytest.raises(HTTPException) as info:
        book_controller.search_books("", "", "", None, "relevance")
    assert info.value.status_code == 400


def test_busqueda_combina_query_title_y_author(monkeypatch):
    received = {}

    def fake_search(query, lang=None, order_by="relevance"):
        received.update(query=query, lang=lang, order_by=order_by)
        return []

    monkeypatch.setattr(book_service, "search", fake_search)
    book_controller.search_books(" fantasía ", " Anathema ", " Keri Lake ", "en", "newest")
    assert received == {"query": "fantasía intitle:Anathema inauthor:Keri Lake", "lang": "en", "order_by": "newest"}


def test_reviews_y_isbn_tambien_traducen_errores(monkeypatch):
    monkeypatch.setattr(book_service, "get_reviews", _raise(_status_error(404)))
    monkeypatch.setattr(book_service, "search_by_isbn", _raise(_status_error(503)))
    with pytest.raises(HTTPException) as reviews:
        book_controller.get_book_reviews("abc")
    with pytest.raises(HTTPException) as isbn:
        book_controller.search_by_isbn("123")
    assert reviews.value.status_code == 404
    assert isbn.value.status_code == 503


def test_error_inesperado_no_se_traduce_y_sigue_su_curso(monkeypatch):
    monkeypatch.setattr(book_service, "get_details", _raise(ValueError("bug")))
    with pytest.raises(ValueError):
        book_controller.get_book_details("abc")
