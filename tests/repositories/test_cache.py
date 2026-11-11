"""Caché en memoria de los repositories (TTLCache)."""

import json

import httpx
import pytest
from cachetools import TTLCache

from app.repositories import google_books_repository, hardcover_repository
from app.repositories.hardcover_repository import HardcoverError
from app.services import book_service
from tests.conftest import GOOGLE_URL, HARDCOVER_URL, load_fixture

VOLUME_ID = "uY3l0AEACAAJ"

# Bug conocido: la caché devuelve el mismo objeto guardado (o una copia superficial),
# así que modificar el resultado modifica la caché. Quitar esta marca cuando se arregle.
cache_mutable_bug = pytest.mark.xfail(strict=True, reason="BUG: la caché devuelve objetos mutables compartidos")
VOLUME_URL = f"{GOOGLE_URL}/{VOLUME_ID}"


def _is_isbn_search(request) -> bool:
    return json.loads(request.content)["variables"].get("fields") == "isbns"


# --- Ficha de Google Books --------------------------------------------------------

def test_ficha_segunda_llamada_desde_cache(http_mock):
    route = http_mock.get(VOLUME_URL).respond(200, json=load_fixture("google_volume_anathema.json"))
    first = google_books_repository.get_book_details(VOLUME_ID)
    second = google_books_repository.get_book_details(VOLUME_ID)
    assert first == second
    assert route.call_count == 1


def test_ficha_no_guarda_errores(http_mock):
    route = http_mock.get(VOLUME_URL).mock(side_effect=[
        httpx.Response(404),
        httpx.Response(200, json=load_fixture("google_volume_anathema.json")),
    ])
    with pytest.raises(httpx.HTTPStatusError):
        google_books_repository.get_book_details(VOLUME_ID)
    assert google_books_repository.get_book_details(VOLUME_ID)["pages"] == 696
    assert route.call_count == 2


@cache_mutable_bug
def test_ficha_modificar_el_resultado_no_cambia_la_cache(http_mock):
    http_mock.get(VOLUME_URL).respond(200, json=load_fixture("google_volume_anathema.json"))
    first = google_books_repository.get_book_details(VOLUME_ID)
    first["title"] = "cambiado"
    first["authors"].append("Otra autora")
    second = google_books_repository.get_book_details(VOLUME_ID)
    assert second["title"] == "Anathema (The Eating Woods, #1)"
    assert second["authors"] == ["Keri Lake"]


def test_ficha_caduca_a_las_24_horas(http_mock, monkeypatch, clock):
    monkeypatch.setattr(google_books_repository, "_details_cache",
                        TTLCache(maxsize=10, ttl=google_books_repository.DETAILS_CACHE_TTL, timer=clock))
    route = http_mock.get(VOLUME_URL).respond(200, json=load_fixture("google_volume_anathema.json"))

    google_books_repository.get_book_details(VOLUME_ID)
    clock.advance(google_books_repository.DETAILS_CACHE_TTL - 1)
    google_books_repository.get_book_details(VOLUME_ID)
    assert route.call_count == 1

    clock.advance(2)
    google_books_repository.get_book_details(VOLUME_ID)
    assert route.call_count == 2


# --- Libro de Hardcover -----------------------------------------------------------

def test_hardcover_segunda_llamada_desde_cache(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))
    hardcover_repository.find_book(title="Anathema", author="Keri Lake")
    hardcover_repository.find_book(title="Anathema", author="Keri Lake")
    assert route.call_count == 1


def test_hardcover_no_encontrado_si_se_guarda(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_isbn_empty.json"))
    assert hardcover_repository.find_book(title="Zxqwerty") is None
    assert hardcover_repository.find_book(title="Zxqwerty") is None
    assert route.call_count == 1


def test_hardcover_no_guarda_errores(http_mock):
    route = http_mock.post(HARDCOVER_URL).mock(side_effect=[
        httpx.Response(200, json=load_fixture("hardcover_graphql_errors.json")),
        httpx.Response(200, json=load_fixture("hardcover_search_anathema.json")),
    ])
    with pytest.raises(HardcoverError):
        hardcover_repository.find_book(title="Anathema", author="Keri Lake")
    assert hardcover_repository.find_book(title="Anathema", author="Keri Lake")["id"] == 1348343
    assert route.call_count == 2


def test_hardcover_no_guarda_el_vacio_de_un_paso_intermedio(http_mock):
    # Paso 1 (ISBN) no encuentra nada y paso 2 (título) falla: no se guarda nada,
    # así que la siguiente llamada repite los dos pasos en vez de devolver "no encontrado".
    calls = []

    def handler(request):
        calls.append("isbn" if _is_isbn_search(request) else "title")
        if _is_isbn_search(request):
            return httpx.Response(200, json=load_fixture("hardcover_search_isbn_empty.json"))
        if calls.count("title") == 1:
            return httpx.Response(503)
        return httpx.Response(200, json=load_fixture("hardcover_search_anathema.json"))

    http_mock.post(HARDCOVER_URL).mock(side_effect=handler)
    with pytest.raises(httpx.HTTPStatusError):
        hardcover_repository.find_book(isbn="9798218492182", title="Anathema", author="Keri Lake")
    book = hardcover_repository.find_book(isbn="9798218492182", title="Anathema", author="Keri Lake")

    assert book["id"] == 1348343
    assert calls == ["isbn", "title", "isbn", "title"]


@cache_mutable_bug
def test_hardcover_modificar_el_resultado_no_cambia_la_cache(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))
    first = hardcover_repository.find_book(title="Anathema", author="Keri Lake")
    first["moods"].clear()
    first["rating"] = 0
    second = hardcover_repository.find_book(title="Anathema", author="Keri Lake")
    assert second["moods"] and second["rating"] > 0


def test_hardcover_caduca_a_la_hora(http_mock, monkeypatch, clock):
    monkeypatch.setattr(hardcover_repository, "_book_cache",
                        TTLCache(maxsize=10, ttl=hardcover_repository.BOOK_CACHE_TTL, timer=clock))
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))
    hardcover_repository.find_book(title="Anathema")
    clock.advance(hardcover_repository.BOOK_CACHE_TTL + 1)
    hardcover_repository.find_book(title="Anathema")
    assert route.call_count == 2


# --- Reviews y libros del autor -----------------------------------------------------

def test_reviews_segunda_llamada_desde_cache(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_reviews_anathema.json"))
    hardcover_repository.get_reviews(1348343)
    hardcover_repository.get_reviews(1348343)
    assert route.call_count == 1


def test_reviews_no_guarda_errores(http_mock):
    route = http_mock.post(HARDCOVER_URL).mock(side_effect=[
        httpx.Response(500),
        httpx.Response(200, json=load_fixture("hardcover_reviews_anathema.json")),
    ])
    with pytest.raises(httpx.HTTPStatusError):
        hardcover_repository.get_reviews(1348343)
    assert hardcover_repository.get_reviews(1348343)["positive"]
    assert route.call_count == 2


@cache_mutable_bug
def test_reviews_modificar_el_resultado_no_cambia_la_cache(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_reviews_anathema.json"))
    hardcover_repository.get_reviews(1348343)["positive"].clear()
    assert hardcover_repository.get_reviews(1348343)["positive"]


def test_reviews_caducan_a_la_hora(http_mock, monkeypatch, clock):
    monkeypatch.setattr(hardcover_repository, "_reviews_cache",
                        TTLCache(maxsize=10, ttl=hardcover_repository.REVIEWS_CACHE_TTL, timer=clock))
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_reviews_anathema.json"))
    hardcover_repository.get_reviews(1348343)
    clock.advance(hardcover_repository.REVIEWS_CACHE_TTL + 1)
    hardcover_repository.get_reviews(1348343)
    assert route.call_count == 2


@cache_mutable_bug
def test_libros_del_autor_modificar_el_resultado_no_cambia_la_cache(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_author_keri_lake.json"))
    hardcover_repository.get_books_by_author("Keri Lake").clear()
    assert len(hardcover_repository.get_books_by_author("Keri Lake")) == 10


# --- Regresión: /books/isbn devolvía [] la segunda vez ----------------------------------

def test_regresion_busqueda_por_isbn_dos_veces_seguidas(http_mock):
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    first = book_service.search_by_isbn("9798218492182")
    second = book_service.search_by_isbn("9798218492182")
    assert first and second == first
    assert route.call_count == 2          # las búsquedas no se cachean
