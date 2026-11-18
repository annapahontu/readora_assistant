"""Pruebas de las tools y de get_books_by_author, sin llamadas reales a APIs."""

import json

import httpx
import pytest
from fastapi import HTTPException

from app.controllers import book_controller
from app.repositories import google_books_repository, hardcover_repository
from app.services import book_service, errors
from app.tools import book_tools
from app.tools.book_tools import READORA_TOOLS


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://example.test")
    return httpx.HTTPStatusError("error", request=request, response=httpx.Response(status, request=request))


def _call(tool, **kwargs) -> dict:
    return json.loads(tool.func(**kwargs))


GOOGLE_BOOK = {
    "id": "uY3l0AEACAAJ",
    "title": "Anathema (The Eden Hills Series #1)",
    "authors": ["Keri Lake"],
    "published_date": "2022-10-01",
    "description": "Sinopsis",
    "isbn_13": "9798218050577",
    "pages": 480,
    "genres": ["Fiction"],
    "price": 9.99,
    "buy_link": "https://comprar",
    "info_link": "https://info",
    "cover": "https://portada",
}

HARDCOVER_DOC = {
    "id": "1348343",
    "slug": "anathema",
    "title": "Anathema",
    "rating": 4.03,
    "users_count": 900,
    "reviews_count": 40,
    "moods": ["dark"],
    "pages": 500,
    "featured_series": {"position": 1, "series": {"name": "Eden Hills"}},
}


# --- Esquemas generados por el framework ---------------------------------

EXPECTED_PARAMS = {
    "search_books": {"title", "author"},
    "get_book_details": {"book_id", "include_content_warnings"},
    "get_reviews": {"book_id"},
    "get_books_by_author": {"author"},
}


def test_readora_tools_tiene_las_cuatro_funciones():
    assert [t.name for t in READORA_TOOLS] == list(EXPECTED_PARAMS)


@pytest.mark.parametrize("tool", READORA_TOOLS, ids=lambda t: t.name)
def test_esquema_con_nombre_descripcion_y_parametros(tool):
    spec = tool.to_json_schema_spec()["function"]
    assert spec["name"] == tool.name
    assert "Ejemplo" in spec["description"]
    assert not spec["description"].startswith(" ")
    properties = spec["parameters"]["properties"]
    assert set(properties) == EXPECTED_PARAMS[tool.name]
    for name, prop in properties.items():
        assert prop.get("description"), f"{tool.name}.{name} sin descripción"


def test_parametros_obligatorios():
    specs = {t.name: t.to_json_schema_spec()["function"]["parameters"] for t in READORA_TOOLS}
    assert specs["search_books"]["required"] == ["title"]
    assert specs["get_book_details"]["required"] == ["book_id"]
    assert specs["get_books_by_author"]["required"] == ["author"]


# --- get_books_by_author en el repository --------------------------------

def _author_doc(title, users, authors=("Keri Lake",), **extra):
    return {"title": title, "users_count": users, "author_names": list(authors), **extra}


def test_repository_filtra_duplicados_autor_y_sin_lectores(monkeypatch):
    docs = [
        _author_doc("Nightshade", 100),
        _author_doc("Anathema", 900, release_year=2022, rating=4.034,
                    featured_series={"position": 1, "series": {"name": "Eden Hills"}}),
        _author_doc("Anathema", 50),                       # duplicado con menos lectores
        _author_doc("Sin lectores", 0),                    # 0 lectores
        _author_doc("Otro autor", 500, authors=["Keri Lakewood"]),
        _author_doc("Coautoría", 30, authors=["Someone", "keri lake"]),
    ]
    calls = []

    def fake_search(query, fields=None, per_page=5, sort=None):
        calls.append((query, fields, sort))
        return docs

    monkeypatch.setattr(hardcover_repository, "_search", fake_search)
    books = hardcover_repository.get_books_by_author("Keri Lake")

    assert calls == [("Keri Lake", "author_names", "users_count:desc")]
    assert [b["title"] for b in books] == ["Anathema", "Nightshade", "Coautoría"]
    assert books[0] == {
        "title": "Anathema", "year": 2022, "series": "Eden Hills",
        "series_position": 1, "rating": 4.03, "users_count": 900,
    }


def test_repository_limita_a_diez_y_usa_cache(monkeypatch):
    calls = []

    def fake_search(*args, **kwargs):
        calls.append(1)
        return [_author_doc(f"Libro {i}", 100 - i) for i in range(15)]

    monkeypatch.setattr(hardcover_repository, "_search", fake_search)
    assert len(hardcover_repository.get_books_by_author("Keri Lake")) == 10
    hardcover_repository.get_books_by_author("keri lake ")
    assert len(calls) == 1


# --- search_books -----------------------------------------------------------

def test_search_books_reintenta_con_texto_libre(monkeypatch):
    queries = []

    def fake_search(query, limit=10, lang=None, order_by="relevance"):
        queries.append(query)
        if query.startswith("intitle:"):
            return []
        return [{"id": "uY3l0AEACAAJ", "title": "Anathema", "authors": ["Keri Lake"],
                 "published_date": "2022-10-01", "thumbnail": "https://x"}]

    monkeypatch.setattr(google_books_repository, "search_books", fake_search)
    result = _call(book_tools.search_books, title="Anathema", author="Keri Lake")

    assert queries == ["intitle:Anathema inauthor:Keri Lake", "Anathema Keri Lake"]
    assert result == {"results": [
        {"book_id": "uY3l0AEACAAJ", "title": "Anathema", "authors": ["Keri Lake"], "year": "2022"}
    ]}


def test_search_books_sin_resultados(monkeypatch):
    monkeypatch.setattr(google_books_repository, "search_books", lambda *a, **k: [])
    assert "error" in _call(book_tools.search_books, title="Inexistente")


def test_search_books_fallo_de_api(monkeypatch):
    def boom(*a, **k):
        raise _http_error(503)

    monkeypatch.setattr(google_books_repository, "search_books", boom)
    result = _call(book_tools.search_books, title="Anathema")
    assert result == {"error": "Servicio no disponible temporalmente, prueba en unos segundos"}


# --- get_book_details -------------------------------------------------------

def test_get_book_details_combina_fuentes_sin_urls_ni_precios(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [HARDCOVER_DOC])
    raw = book_tools.get_book_details.func(book_id="uY3l0AEACAAJ")
    result = json.loads(raw)

    assert "http" not in raw
    assert "price" not in result and "buy_link" not in result
    assert result["pages"] == {"google_books": 480, "hardcover": 500}
    assert result["hardcover"]["source"] == "Hardcover"
    assert result["hardcover"]["series"] == "Eden Hills"
    assert "url" not in result["hardcover"]


def test_get_book_details_hardcover_caido_devuelve_ficha(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("sin red")

    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", boom)
    result = _call(book_tools.get_book_details, book_id="uY3l0AEACAAJ")
    assert result["title"].startswith("Anathema")
    assert result["pages"] == 480
    assert result["hardcover"] is None


def test_get_book_details_no_encontrado(monkeypatch):
    def not_found(book_id):
        raise _http_error(404)

    monkeypatch.setattr(google_books_repository, "get_book_details", not_found)
    assert _call(book_tools.get_book_details, book_id="xxx") == {"error": "Libro no encontrado"}


# --- get_reviews ------------------------------------------------------------

def test_get_reviews_recorta_a_600(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [HARDCOVER_DOC])
    monkeypatch.setattr(hardcover_repository, "_post", lambda query, variables: {
        "positive": [{"rating": 5, "review_raw": "a" * 1000}],
        "critical": [{"rating": 2, "review_raw": "b" * 100}],
    })
    result = _call(book_tools.get_reviews, book_id="uY3l0AEACAAJ")

    assert result["source"] == "Hardcover"
    assert len(result["positive"][0]["text"]) == 600
    assert result["critical"] == [{"rating": 2, "text": "b" * 100}]


def test_get_reviews_libro_no_esta_en_hardcover(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [])
    assert "error" in _call(book_tools.get_reviews, book_id="uY3l0AEACAAJ")


def test_get_reviews_fallo_de_hardcover(monkeypatch):
    def boom(query, variables):
        raise hardcover_repository.HardcoverError("x")

    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [HARDCOVER_DOC])
    monkeypatch.setattr(hardcover_repository, "_post", boom)
    assert _call(book_tools.get_reviews, book_id="uY3l0AEACAAJ") == {"error": "Error al consultar Hardcover"}


# --- get_books_by_author (tool) ---------------------------------------------

def test_get_books_by_author_tool(monkeypatch):
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [_author_doc("Anathema", 900)])
    result = _call(book_tools.get_books_by_author, author="Keri Lake")
    assert result == {"source": "Hardcover", "author": "Keri Lake",
                      "books": [{"title": "Anathema", "users_count": 900}]}


def test_get_books_by_author_sin_libros(monkeypatch):
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [])
    assert "error" in _call(book_tools.get_books_by_author, author="Nadie")


def test_get_books_by_author_limite_de_peticiones(monkeypatch):
    def boom(*a, **k):
        raise _http_error(429)

    monkeypatch.setattr(hardcover_repository, "_search", boom)
    result = _call(book_tools.get_books_by_author, author="Keri Lake")
    assert result == {"error": errors.MESSAGES[errors.LIMIT]}


def test_search_envia_pesos_y_detecta_error_de_busqueda(monkeypatch):
    sent = {}

    def fake_post(query, variables):
        sent.update(variables)
        return {"search": {"results": None, "error": "Number of weights does not match"}}

    monkeypatch.setattr(hardcover_repository, "_post", fake_post)
    with pytest.raises(hardcover_repository.HardcoverError):
        hardcover_repository._search("Keri Lake", fields="author_names")
    assert sent["weights"] == "1" and sent["typos"] == "0"


def test_search_books_ordena_por_coincidencia(monkeypatch):
    def fake_search(query, limit=10, lang=None, order_by="relevance"):
        return [
            {"id": "es", "title": "Anatema / Anathema", "authors": ["Keri Lake"]},
            {"id": "otro", "title": "Anathema", "authors": ["Otra Autora"]},
            {"id": "saga", "title": "Anathema (The Eating Woods, #1)", "authors": ["Keri Lake"]},
        ]

    monkeypatch.setattr(google_books_repository, "search_books", fake_search)
    result = _call(book_tools.search_books, title="Anathema", author="Keri Lake")
    assert [r["book_id"] for r in result["results"]] == ["saga", "es", "otro"]


@pytest.mark.parametrize("status", [400, 403, 404, 429, 500])
def test_la_tool_y_el_controller_dan_el_mismo_mensaje(monkeypatch, status):
    def failing(*args, **kwargs):
        raise _http_error(status)

    monkeypatch.setattr(book_service, "get_details", failing)
    tool_message = _call(book_tools.get_book_details, book_id="abc")["error"]
    with pytest.raises(HTTPException) as info:
        book_controller.get_book_details("abc")
    assert info.value.detail == tool_message



# --- Arreglos tras la prueba de conversación ----------------------------------

def test_ningun_esquema_trae_un_book_id_real_de_ejemplo():
    for tool in READORA_TOOLS:
        assert "uY3l0AEACAAJ" not in json.dumps(tool.to_json_schema_spec(), ensure_ascii=False)


def test_get_book_details_autor_de_hardcover_si_google_no_lo_tiene(monkeypatch):
    sin_autor = {**GOOGLE_BOOK, "authors": [], "pages": None, "publisher": "Editorial Hidra"}
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(sin_autor))
    monkeypatch.setattr(hardcover_repository, "_search",
                        lambda *a, **k: [{**HARDCOVER_DOC, "author_names": ["Rachel Gillig"], "pages": 400}])
    result = _call(book_tools.get_book_details, book_id="x")
    assert result["authors"] == ["Rachel Gillig"]
    assert result["pages"] == 400          # una sola cifra, sin null de Google Books


def test_get_book_details_avisos_solo_si_se_piden(monkeypatch):
    doc = {**HARDCOVER_DOC, "content_warnings": ["Death"]}
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [doc])
    sin = _call(book_tools.get_book_details, book_id="x")
    con = _call(book_tools.get_book_details, book_id="x", include_content_warnings=True)
    assert "content_warnings" not in sin["hardcover"]
    assert con["hardcover"]["content_warnings"] == ["Death"]



def test_get_book_details_sinopsis_de_hardcover_si_google_no_la_tiene(monkeypatch):
    sin_sinopsis = {**GOOGLE_BOOK, "description": None}
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(sin_sinopsis))
    monkeypatch.setattr(hardcover_repository, "_search",
                        lambda *a, **k: [{**HARDCOVER_DOC, "description": "Sybil Delling has spent nine years..."}])
    result = _call(book_tools.get_book_details, book_id="x")
    assert result["description"].startswith("Sybil Delling")
    assert result["description_source"].startswith("Hardcover")


def test_get_book_details_prefiere_la_sinopsis_de_google(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search",
                        lambda *a, **k: [{**HARDCOVER_DOC, "description": "otra"}])
    result = _call(book_tools.get_book_details, book_id="x")
    assert result["description"] == "Sinopsis"
    assert "description_source" not in result



# --- Una tool nunca lanza excepciones -------------------------------------------

from app.services import book_service  # noqa: E402

TOOL_CALLS = [
    (book_tools.search_books, "search_by_title_author", {"title": "Anathema"}),
    (book_tools.get_book_details, "get_details", {"book_id": "x"}),
    (book_tools.get_reviews, "get_reviews", {"book_id": "x"}),
    (book_tools.get_books_by_author, "get_books_by_author", {"author": "Keri Lake"}),
]
FAILURES = [
    _http_error(404), _http_error(429), _http_error(500), _http_error(418),
    httpx.ConnectError("sin red"), hardcover_repository.HardcoverError("x"),
    ValueError("dato raro"), KeyError("id"), RuntimeError("inesperado"),
]


@pytest.mark.parametrize("tool, service_func, kwargs", TOOL_CALLS, ids=lambda v: getattr(v, "name", None))
@pytest.mark.parametrize("failure", FAILURES, ids=lambda e: type(e).__name__)
def test_tool_nunca_lanza_excepciones(monkeypatch, tool, service_func, kwargs, failure):
    def boom(*args, **kw):
        raise failure

    monkeypatch.setattr(book_service, service_func, boom)
    result = _call(tool, **kwargs)
    assert set(result) == {"error"} and result["error"]
    assert "http" not in result["error"] and "example.test" not in result["error"]


def test_get_reviews_libro_sin_reviews_validas(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [HARDCOVER_DOC])
    monkeypatch.setattr(hardcover_repository, "_post", lambda query, variables: {
        "positive": [{"rating": 5, "review_raw": "3.5"}], "critical": []})
    assert "error" in _call(book_tools.get_reviews, book_id="x")


def test_get_book_details_paginas_iguales_una_sola_cifra(monkeypatch):
    monkeypatch.setattr(google_books_repository, "get_book_details", lambda book_id: dict(GOOGLE_BOOK))
    monkeypatch.setattr(hardcover_repository, "_search", lambda *a, **k: [{**HARDCOVER_DOC, "pages": 480}])
    assert _call(book_tools.get_book_details, book_id="x")["pages"] == 480


def test_search_books_marca_otras_entregas_y_packs(monkeypatch):
    monkeypatch.setattr(google_books_repository, "search_books", lambda *a, **k: [
        {"id": "dos", "title": "El secreto de la asistenta (La asistenta 2)", "authors": ["Freida McFadden"]},
        {"id": "pack", "title": "Pack La asistenta (Contiene: La asistenta)", "authors": ["Freida McFadden"]},
        {"id": "uno", "title": "Alas de sangre (Empíreo 1)", "authors": ["Rebecca Yarros"]},
    ])
    results = {r["book_id"]: r for r in _call(book_tools.search_books, title="La asistenta")["results"]}
    assert results["dos"]["note"] == "otra entrega de la saga"
    assert results["pack"]["note"] == "pack de varios libros"
    assert "note" not in results["uno"]
