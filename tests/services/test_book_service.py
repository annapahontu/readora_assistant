"""book_service: combina Google Books y Hardcover (APIs simuladas con respx)."""

import json

import httpx

from app.repositories import hardcover_repository
from app.services import book_service
from tests.conftest import GOOGLE_URL, HARDCOVER_URL, load_fixture

VOLUME_ID = "uY3l0AEACAAJ"


def _hardcover_variables(route) -> list[dict]:
    return [json.loads(call.request.content)["variables"] for call in route.calls]


def _hardcover_search(isbn_response="hardcover_search_isbn_empty.json",
                      text_response="hardcover_search_anathema.json"):
    def handler(request):
        variables = json.loads(request.content)["variables"]
        name = isbn_response if variables.get("fields") == "isbns" else text_response
        return httpx.Response(200, json=load_fixture(name))
    return handler


# --- Búsquedas ------------------------------------------------------------------

def test_busqueda_por_isbn_usa_el_prefijo_isbn(http_mock):
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    books = book_service.search_by_isbn("9798218492182")
    assert books and books[0].id == "YuHh0QEACAAJ"
    assert route.calls.last.request.url.params["q"] == "isbn:9798218492182"


def test_busqueda_estricta_sin_resultados_reintenta_con_texto_libre(http_mock):
    route = http_mock.get(GOOGLE_URL).mock(side_effect=[
        httpx.Response(200, json=load_fixture("google_search_empty.json")),
        httpx.Response(200, json=load_fixture("google_search_anathema.json")),
    ])
    books = book_service.search_by_title_author("Anathema", "Keri Lake")
    queries = [call.request.url.params["q"] for call in route.calls]
    assert queries == ["intitle:Anathema inauthor:Keri Lake", "Anathema Keri Lake"]
    assert len(books) == 5


def test_busqueda_estricta_con_resultados_no_reintenta(http_mock):
    route = http_mock.get(GOOGLE_URL).respond(200, json=load_fixture("google_search_anathema.json"))
    book_service.search_by_title_author("Anathema")
    assert route.call_count == 1
    assert route.calls.last.request.url.params["q"] == "intitle:Anathema"


# --- Ficha completa -------------------------------------------------------------

def test_ficha_combina_google_books_y_hardcover(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    hc = http_mock.post(HARDCOVER_URL).mock(side_effect=_hardcover_search())

    details = book_service.get_details(VOLUME_ID)

    assert details.title == "Anathema (The Eating Woods, #1)"
    assert details.pages == 696
    assert details.hardcover.id == 1348343
    assert details.hardcover.pages == 599
    assert details.hardcover.source == "Hardcover"
    # Busca primero por el ISBN de Google Books y después por título sin el paréntesis de la saga + autor.
    isbn_search, title_search = _hardcover_variables(hc)
    assert isbn_search["query"] == "9798218492182"
    assert title_search["query"] == "Anathema Keri Lake"


def test_edicion_sin_autor_ni_sinopsis_toma_los_datos_de_hardcover(http_mock):
    volume = load_fixture("google_volume_sin_autor.json")
    hardcover = load_fixture("hardcover_search_anathema.json")
    doc = hardcover["data"]["search"]["results"]["hits"][0]["document"]
    doc.update({"title": "The Knight and the Moth", "author_names": ["Rachel Gillig"],
                "description": "Sybil Delling has spent nine years dreaming of having no dreams at all."})
    http_mock.get(f"{GOOGLE_URL}/-Nkr0gEACAAJ").respond(200, json=volume)

    def handler(request):
        if json.loads(request.content)["variables"].get("fields") == "isbns":
            return httpx.Response(200, json=load_fixture("hardcover_search_isbn_empty.json"))
        return httpx.Response(200, json=hardcover)

    hc = http_mock.post(HARDCOVER_URL).mock(side_effect=handler)

    details = book_service.get_details("-Nkr0gEACAAJ")

    assert details.authors == [] and details.description is None
    assert details.hardcover.authors == ["Rachel Gillig"]
    assert details.hardcover.description.startswith("Sybil Delling")
    # Sin autor, la búsqueda por título va sola.
    assert _hardcover_variables(hc)[-1]["query"] == "El caballero y la polilla"


def test_libro_sin_isbn_busca_directamente_por_titulo(http_mock):
    volume = load_fixture("google_volume_anathema.json")
    volume["volumeInfo"].pop("industryIdentifiers")
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=volume)
    hc = http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_anathema.json"))

    details = book_service.get_details(VOLUME_ID)

    assert details.isbn_13 is None and details.isbn_10 is None
    assert details.hardcover.id == 1348343
    assert [v["query"] for v in _hardcover_variables(hc)] == ["Anathema Keri Lake"]


def test_hardcover_con_error_deja_el_bloque_a_null(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_graphql_errors.json"))
    details = book_service.get_details(VOLUME_ID)
    assert details.title and details.hardcover is None


def test_hardcover_caido_deja_el_bloque_a_null(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).respond(503)
    assert book_service.get_details(VOLUME_ID).hardcover is None


def test_sin_token_de_hardcover_la_ficha_sale_igual(http_mock, monkeypatch):
    monkeypatch.setattr(hardcover_repository, "HARDCOVER_TOKEN", None)
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    details = book_service.get_details(VOLUME_ID)
    assert details.pages == 696 and details.hardcover is None


def test_clean_title_quita_el_parentesis_final():
    assert book_service._clean_title("Anathema (The Eating Woods, #1)") == "Anathema"
    assert book_service._clean_title("Anathema") == "Anathema"
    assert book_service._clean_title(None) == ""


# --- Reviews --------------------------------------------------------------------

def test_reviews_de_un_libro(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))

    def handler(request):
        query = json.loads(request.content)["query"]
        if "BookReviews" in query:
            return httpx.Response(200, json=load_fixture("hardcover_reviews_anathema.json"))
        return _hardcover_search()(request)

    http_mock.post(HARDCOVER_URL).mock(side_effect=handler)

    reviews = book_service.get_reviews(VOLUME_ID)

    assert reviews.hardcover_id == 1348343
    assert reviews.total_reviews == 27
    assert len(reviews.positive) == 5 and reviews.critical


def test_reviews_de_un_libro_que_no_esta_en_hardcover(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    http_mock.post(HARDCOVER_URL).respond(200, json=load_fixture("hardcover_search_isbn_empty.json"))

    reviews = book_service.get_reviews(VOLUME_ID)

    assert reviews.hardcover_id is None
    assert reviews.positive == [] and reviews.critical == []
