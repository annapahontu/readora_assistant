"""Repository de Hardcover con las peticiones GraphQL simuladas (respx)."""

import json

import httpx
import pytest

from app.repositories import hardcover_repository as repo
from app.repositories.hardcover_repository import HardcoverError
from tests.conftest import HARDCOVER_URL, load_fixture


def _body(request) -> dict:
    return json.loads(request.content)


def _search_router(isbn_response="hardcover_search_isbn_empty.json", text_response="hardcover_search_anathema.json"):
    """Responde a las búsquedas según si son por ISBN (fields=isbns) o de texto."""
    def handler(request):
        variables = _body(request)["variables"]
        name = isbn_response if variables.get("fields") == "isbns" else text_response
        return httpx.Response(200, json=load_fixture(name))
    return handler


# --- Búsqueda del libro ---------------------------------------------------------

def test_busca_por_isbn_y_si_no_aparece_por_titulo_y_autor(http_mock):
    route = http_mock.post(HARDCOVER_URL).mock(side_effect=_search_router())

    book = repo.find_book(isbn="9798218492182", title="Anathema", author="Keri Lake")

    assert book["id"] == 1348343
    first, second = (_body(call.request)["variables"] for call in route.calls)
    assert first["query"] == "9798218492182" and first["fields"] == "isbns"
    assert second["query"] == "Anathema Keri Lake" and second["fields"] is None


def test_isbn_encontrado_no_hace_busqueda_por_titulo(http_mock):
    route = http_mock.post(HARDCOVER_URL).mock(
        side_effect=_search_router(isbn_response="hardcover_search_anathema.json"))

    book = repo.find_book(isbn="9781464261176", title="Anathema", author="Keri Lake")

    assert book["id"] == 1348343
    assert route.call_count == 1


def test_isbn_que_no_esta_en_los_isbns_del_resultado_se_descarta(http_mock):
    # Hardcover puede devolver resultados aunque ninguno tenga ese ISBN exacto.
    http_mock.post(HARDCOVER_URL).mock(
        side_effect=_search_router(isbn_response="hardcover_search_anathema.json"))
    assert repo.find_book(isbn="0000000000000") is None


def test_con_duplicados_elige_el_de_mas_lectores(http_mock):
    # El fixture real trae tres fichas de Anathema con 613, 1 y 0 lectores.
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))
    book = repo.find_book(title="Anathema", author="Keri Lake")
    assert book["id"] == 1348343
    assert book["users_count"] == 613


def test_ficha_limpia_con_saga_paginas_autores_y_sinopsis(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))
    book = repo.find_book(title="Anathema", author="Keri Lake")
    assert book["series"] == {"name": "The Eating Woods", "position": 1}
    assert book["pages"] == 599
    assert book["authors"] == ["Keri Lake"]
    assert book["description"]
    assert book["url"] == "https://hardcover.app/books/anathema-2024"


def test_no_encontrado_devuelve_none(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_isbn_empty.json"))
    assert repo.find_book(isbn="9798218050577", title="Zxqwerty") is None


def test_sin_isbn_ni_titulo_no_llama_a_la_api(http_mock):
    route = http_mock.post(HARDCOVER_URL)
    assert repo.find_book() is None
    assert route.call_count == 0


# --- Petición y errores ---------------------------------------------------------

def test_envia_token_y_weights_typos_cuando_hay_fields(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_isbn_empty.json"))
    repo._search("Keri Lake", fields="author_names,title")
    request = route.calls.last.request
    variables = _body(request)["variables"]
    assert request.headers["authorization"] == "Bearer test-hardcover-token"
    assert variables["weights"] == "1,1"
    assert variables["typos"] == "0,0"


def test_sin_fields_no_envia_weights_ni_typos(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_isbn_empty.json"))
    repo._search("Anathema")
    variables = _body(route.calls.last.request)["variables"]
    assert "weights" not in variables and "typos" not in variables


def test_token_con_prefijo_bearer_no_se_duplica(http_mock, monkeypatch):
    monkeypatch.setattr(repo, "HARDCOVER_TOKEN", "Bearer abc")
    assert repo._headers()["authorization"] == "Bearer abc"


def test_error_en_campo_errors_con_status_200(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_graphql_errors.json"))
    with pytest.raises(HardcoverError):
        repo._search("Anathema")


def test_error_en_search_error_con_status_200(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_error.json"))
    with pytest.raises(HardcoverError):
        repo._search("Keri Lake", fields="author_names")


def test_error_http_se_propaga(http_mock):
    http_mock.post(HARDCOVER_URL).respond(429)
    with pytest.raises(httpx.HTTPStatusError):
        repo._search("Anathema")


def test_sin_token_lanza_error_sin_llamar_a_la_api(http_mock, monkeypatch):
    monkeypatch.setattr(repo, "HARDCOVER_TOKEN", None)
    route = http_mock.post(HARDCOVER_URL)
    with pytest.raises(HardcoverError):
        repo.find_book(title="Anathema")
    assert route.call_count == 0


def test_results_como_texto_json_tambien_se_entiende(http_mock):
    data = load_fixture("hardcover_search_anathema.json")
    results = data["data"]["search"]["results"]
    data["data"]["search"]["results"] = json.dumps(results)
    http_mock.post(HARDCOVER_URL).respond(200, json=data)
    assert len(repo._search("Anathema")) == 4


# --- Reviews --------------------------------------------------------------------

def _reviews(http_mock):
    route = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_reviews_anathema.json"))
    return repo.get_reviews(1348343), route


def test_reviews_pide_el_libro_como_entero(http_mock):
    _, route = _reviews(http_mock)
    variables = _body(route.calls.last.request)["variables"]
    assert variables["bookId"] == 1348343
    assert "username" not in route.calls.last.request.content.decode()


def test_reviews_descarta_las_cortas(http_mock):
    # El fixture real tiene reviews de 3, 4 y 10 caracteres.
    reviews, _ = _reviews(http_mock)
    for review in reviews["positive"] + reviews["critical"]:
        assert len(review["text"]) >= repo.MIN_REVIEW_LENGTH


def test_reviews_sin_duplicados(http_mock):
    # El fixture real tiene una review repetida.
    reviews, _ = _reviews(http_mock)
    texts = [r["text"] for r in reviews["positive"] + reviews["critical"]]
    assert len(texts) == len(set(texts))


def test_reviews_separa_positivas_y_criticas_con_su_limite(http_mock):
    reviews, _ = _reviews(http_mock)
    assert len(reviews["positive"]) == repo.POSITIVE_LIMIT
    assert 0 < len(reviews["critical"]) <= repo.CRITICAL_LIMIT
    assert all(r["rating"] >= 4 for r in reviews["positive"])
    assert all(r["rating"] is None or r["rating"] <= 3 for r in reviews["critical"])


def test_clean_reviews_quita_duplicados_entre_grupos():
    seen: set[str] = set()
    text = "x" * 100
    first = repo._clean_reviews([{"rating": 5, "review_raw": text}], seen, 5)
    second = repo._clean_reviews([{"rating": 2, "review_raw": text}], seen, 5)
    assert len(first) == 1 and second == []


# --- Libros de un autor (con la respuesta real de Hardcover) ----------------------

def test_libros_del_autor_con_respuesta_real(http_mock):
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_author_keri_lake.json"))

    books = repo.get_books_by_author("Keri Lake")

    titles = [b["title"] for b in books]
    assert len(books) == repo.AUTHOR_BOOKS_LIMIT
    assert titles[0] == "Anathema"
    assert titles.count("Nightshade") == 1          # el duplicado con 19 lectores se descarta
    users = [b["users_count"] for b in books]
    assert users == sorted(users, reverse=True) and min(users) > 0


def test_saga_desde_series_names_si_no_hay_featured_series():
    assert repo._series({"series_names": ["The Eating Woods"]}) == {"name": "The Eating Woods", "position": None}
    assert repo._series({}) is None
