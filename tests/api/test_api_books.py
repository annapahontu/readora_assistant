"""Endpoints de libros con el TestClient de FastAPI (APIs externas simuladas con respx)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.book import BookSummary
from tests.conftest import GOOGLE_URL, HARDCOVER_URL, load_fixture

VOLUME_ID = "uY3l0AEACAAJ"


@pytest.fixture
def client(http_mock):
    # El TestClient habla con la app en memoria; respx deja pasar esas peticiones.
    http_mock.route(host="testserver").pass_through()
    return TestClient(app)


def _hardcover(request):
    query = json.loads(request.content)
    if "BookReviews" in query["query"]:
        return httpx.Response(200, json=load_fixture("hardcover_reviews_anathema.json"))
    if query["variables"].get("fields") == "isbns":
        return httpx.Response(200, json=load_fixture("hardcover_search_isbn_empty.json"))
    return httpx.Response(200, json=load_fixture("hardcover_search_anathema.json"))


def test_raiz(client):
    assert client.get("/").json() == {"status": "ok"}


# --- /books/search --------------------------------------------------------------

def test_search_devuelve_lista_de_resumenes(client, http_mock):
    http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    response = client.get("/books/search", params={"title": "Anathema", "author": "Keri Lake"})
    assert response.status_code == 200
    books = response.json()
    assert isinstance(books, list) and books
    assert set(books[0]) == set(BookSummary.model_fields)


def test_search_sin_parametros_da_400(client):
    response = client.get("/books/search")
    assert response.status_code == 400
    assert response.json() == {"detail": "Indica al menos query, title o author"}


def test_search_con_order_by_invalido_da_422(client):
    assert client.get("/books/search", params={"query": "x", "order_by": "popular"}).status_code == 422


def test_search_no_choca_con_book_id(client, http_mock):
    search = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    details = http_mock.get(f"{GOOGLE_URL}/search")
    client.get("/books/search", params={"query": "Anathema"})
    assert search.call_count == 1 and details.call_count == 0


# --- /books/isbn/{isbn} -----------------------------------------------------------

def test_isbn_devuelve_lista_y_no_choca_con_book_id(client, http_mock):
    search = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    details = http_mock.get(f"{GOOGLE_URL}/isbn")
    response = client.get("/books/isbn/9798218492182")
    assert response.status_code == 200 and isinstance(response.json(), list)
    assert search.calls.last.request.url.params["q"] == "isbn:9798218492182"
    assert details.call_count == 0


def test_isbn_dos_veces_seguidas_devuelve_lo_mismo(client, http_mock):
    http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    first = client.get("/books/isbn/9798218492182").json()
    second = client.get("/books/isbn/9798218492182").json()
    assert first and second == first


# --- /books/{book_id} ---------------------------------------------------------------

def test_ficha_completa(client, http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).mock(side_effect=_hardcover)

    response = client.get(f"/books/{VOLUME_ID}")

    assert response.status_code == 200
    book = response.json()
    assert book["id"] == VOLUME_ID and book["pages"] == 696
    assert book["hardcover"]["id"] == 1348343
    assert book["hardcover"]["source"] == "Hardcover"


def test_ficha_con_hardcover_caido_tiene_hardcover_null(client, http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).respond(500)
    response = client.get(f"/books/{VOLUME_ID}")
    assert response.status_code == 200 and response.json()["hardcover"] is None


@pytest.mark.parametrize("google_status, status, detail", [
    (404, 404, "Libro no encontrado"),
    (429, 503, "Límite de peticiones alcanzado, prueba más tarde"),
    (503, 503, "Servicio no disponible temporalmente, prueba en unos segundos"),
])
def test_ficha_errores_de_google_books(client, http_mock, google_status, status, detail):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(google_status)
    response = client.get(f"/books/{VOLUME_ID}")
    assert response.status_code == status
    assert response.json() == {"detail": detail}


# --- /books/{book_id}/reviews ---------------------------------------------------------

def test_reviews(client, http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).mock(side_effect=_hardcover)

    response = client.get(f"/books/{VOLUME_ID}/reviews")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"book_id", "hardcover_id", "total_reviews", "positive", "critical"}
    assert body["hardcover_id"] == 1348343
    assert len(body["positive"]) == 5
    assert set(body["positive"][0]) == {"rating", "text", "reviewed_at"}


def test_reviews_de_libro_inexistente_da_404(client, http_mock):
    http_mock.get(f"{GOOGLE_URL}/no-existe").respond(404)
    response = client.get("/books/no-existe/reviews")
    assert response.status_code == 404
