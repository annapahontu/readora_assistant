"""Repository de Google Books con las peticiones HTTP simuladas (respx)."""

import httpx
import pytest

from app.repositories import google_books_repository as repo
from tests.conftest import GOOGLE_URL, load_fixture

VOLUME_URL = f"{GOOGLE_URL}/uY3l0AEACAAJ"


# --- Búsqueda -------------------------------------------------------------------

def test_busqueda_normal(http_mock):
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))

    books = repo.search_books("intitle:Anathema inauthor:Keri Lake")

    assert [b["id"] for b in books][:2] == ["YuHh0QEACAAJ", "h3130QEACAAJ"]
    assert books[0]["title"] == "Anathema"
    assert books[0]["authors"] == ["Keri Lake"]
    params = route.calls.last.request.url.params
    assert params["q"] == "intitle:Anathema inauthor:Keri Lake"
    assert params["key"] == "test-google-key"
    assert params["printType"] == "books"


def test_busqueda_con_idioma_y_orden(http_mock):
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    repo.search_books("Anathema", lang="es", order_by="newest")
    params = route.calls.last.request.url.params
    assert params["langRestrict"] == "es"
    assert params["orderBy"] == "newest"


def test_busqueda_sin_resultados_devuelve_lista_vacia(http_mock):
    http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_empty.json"))
    assert repo.search_books("intitle:Zxqwerty") == []


def test_portadas_siempre_con_https(http_mock):
    data = load_fixture("google_search_anathema.json")
    data["items"][0]["volumeInfo"]["imageLinks"] = {"thumbnail": "http://books.google.com/x.jpg"}
    http_mock.get(GOOGLE_URL).respond(200, json=data)
    assert repo.search_books("Anathema")[0]["thumbnail"] == "https://books.google.com/x.jpg"


# --- Ficha ----------------------------------------------------------------------

def test_ficha_limpia_el_html_de_la_sinopsis(http_mock):
    http_mock.get(VOLUME_URL).respond(200, json=load_fixture("google_volume_anathema.json"))

    book = repo.get_book_details("uY3l0AEACAAJ")

    assert book["title"] == "Anathema (The Eating Woods, #1)"
    assert book["isbn_13"] == "9798218492182"
    assert book["pages"] == 696
    assert "<" not in book["description"] and ">" not in book["description"]
    assert "&amp;" not in book["description"] and "&#39;" not in book["description"]


def test_ficha_de_la_edicion_sin_autor_ni_sinopsis(http_mock):
    http_mock.get(f"{GOOGLE_URL}/-Nkr0gEACAAJ").respond(200, json=load_fixture("google_volume_sin_autor.json"))

    book = repo.get_book_details("-Nkr0gEACAAJ")

    assert book["authors"] == []
    assert book["description"] is None
    assert book["publisher"] == "Editorial Hidra"


@pytest.mark.parametrize("raw, expected", [
    ("<p>Hola</p><p>mundo</p>", "Hola\nmundo"),
    ("Uno<br>dos<br/>tres", "Uno\ndos\ntres"),
    ("<b>Negrita</b> &amp; &quot;comillas&quot;", 'Negrita & "comillas"'),
    (None, None),
    ("", ""),
])
def test_clean_html(raw, expected):
    assert repo._clean_html(raw) == expected


# --- Reintentos y errores -------------------------------------------------------

def test_reintenta_ante_503_y_acaba_bien(http_mock):
    route = http_mock.get(VOLUME_URL).mock(side_effect=[
        httpx.Response(503),
        httpx.Response(503),
        httpx.Response(200, json=load_fixture("google_volume_anathema.json")),
    ])
    assert repo.get_book_details("uY3l0AEACAAJ")["pages"] == 696
    assert route.call_count == 3


def test_503_persistente_lanza_error_tras_dos_reintentos(http_mock):
    route = http_mock.get(VOLUME_URL).respond(503)
    with pytest.raises(httpx.HTTPStatusError) as exc:
        repo.get_book_details("uY3l0AEACAAJ")
    assert exc.value.response.status_code == 503
    assert route.call_count == 3


@pytest.mark.parametrize("status", [404, 429, 403])
def test_errores_4xx_no_se_reintentan(http_mock, status):
    route = http_mock.get(VOLUME_URL).respond(status)
    with pytest.raises(httpx.HTTPStatusError) as exc:
        repo.get_book_details("uY3l0AEACAAJ")
    assert exc.value.response.status_code == status
    assert route.call_count == 1


def test_fallo_de_red_se_propaga(http_mock):
    http_mock.get(GOOGLE_URL).mock(side_effect=httpx.ConnectError("sin red"))
    with pytest.raises(httpx.ConnectError):
        repo.search_books("Anathema")


def test_sin_clave_no_envia_el_parametro_key(http_mock, monkeypatch):
    monkeypatch.setattr(repo, "GOOGLE_BOOKS_API_KEY", None)
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_empty.json"))
    repo.search_books("Anathema")
    assert "key" not in route.calls.last.request.url.params


def test_reintentos_esperan_cada_vez_mas(http_mock, monkeypatch):
    waits = []
    monkeypatch.setattr(repo.time, "sleep", waits.append)
    http_mock.get(VOLUME_URL).respond(503)
    with pytest.raises(httpx.HTTPStatusError):
        repo.get_book_details("uY3l0AEACAAJ")
    assert waits == [1, 2]
