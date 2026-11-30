"""book_service: combines Google Books and Hardcover (APIs mocked with respx)."""

import json

import httpx
import pytest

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


# --- Searches ------------------------------------------------------------------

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


# --- Full book record -------------------------------------------------------------

def test_ficha_combina_google_books_y_hardcover(http_mock):
    http_mock.get(f"{GOOGLE_URL}/{VOLUME_ID}").respond(200, json=load_fixture("google_volume_anathema.json"))
    hc = http_mock.post(HARDCOVER_URL).mock(side_effect=_hardcover_search())

    details = book_service.get_details(VOLUME_ID)

    assert details.title == "Anathema (The Eating Woods, #1)"
    assert details.pages == 696
    assert details.hardcover.id == 1348343
    assert details.hardcover.pages == 599
    assert details.hardcover.source == "Hardcover"
    # Searches first by the Google Books ISBN and then by title without the series parenthesis + author.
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
    # Without an author, the title search goes on its own.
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


# --- Ordering: accents, free text, sequels and packs --------------------------------

def _item(book_id, title, authors):
    return {"id": book_id, "volumeInfo": {"title": title, "authors": authors}}


def test_sin_titulo_exacto_anade_la_busqueda_de_texto_libre_y_compara_sin_tildes(http_mock):
    # Real case: with "inauthor:Carlos Ruiz Zafon" (no accent) Google Books does not return the right edition,
    # but the free-text search does.
    route = http_mock.get(GOOGLE_URL).mock(side_effect=[
        httpx.Response(200, json={"items": [
            _item("aniv", "La sombra del viento : 20 aniversari", ["Carlos Ruiz Zafon"]),
            _item("pack", "Pack La Sombra del Viento (rústica) + marcapáginas metálico", ["Carlos Ruiz Zafón"]),
        ]}),
        httpx.Response(200, json={"items": [
            _item("planeta", "La sombra del viento", ["Carlos Ruiz Zafón"]),
            _item("pack", "Pack La Sombra del Viento (rústica) + marcapáginas metálico", ["Carlos Ruiz Zafón"]),
        ]}),
    ])

    books = book_service.search_by_title_author("La sombra del viento", "Carlos Ruiz Zafon")

    queries = [call.request.url.params["q"] for call in route.calls]
    assert queries == ["intitle:La sombra del viento inauthor:Carlos Ruiz Zafon", "La sombra del viento Carlos Ruiz Zafon"]
    assert [b.id for b in books] == ["planeta", "aniv", "pack"]   # no duplicates and the pack last


def test_secuelas_y_packs_quedan_por_debajo(http_mock):
    # Real case: Freida McFadden's "La asistenta" returned the second part first.
    http_mock.get(GOOGLE_URL).respond(200, json={"items": [
        _item("dos", "El secreto de la asistenta (La asistenta 2)", ["Freida McFadden"]),
        _item("boda", "La boda de la asistenta (La asistenta)", ["Freida McFadden"]),
        _item("pack", "Pack La asistenta (Contiene: La asistenta | El secreto de la asistenta)", ["Freida McFadden"]),
        _item("uno", "La empleada", ["Freida McFadden"]),
    ]})
    books = book_service.search_by_title_author("La asistenta", "Freida McFadden")
    assert books[0].id == "uno"


def test_la_entrega_pedida_no_se_penaliza(http_mock):
    http_mock.get(GOOGLE_URL).respond(200, json={"items": [
        _item("deluxe", "Eldritch (Deluxe Edition)", ["Keri Lake"]),
        _item("dos", "Eldritch (The Eating Woods, #2)", ["Keri Lake"]),
    ]})
    books = book_service.search_by_title_author("Eldritch", "Keri Lake")
    assert {b.id for b in books[:2]} == {"deluxe", "dos"}


@pytest.mark.parametrize("title, volume, collection", [
    ("El secreto de la asistenta (La asistenta 2)", 2, False),
    ("Eldritch (The Eating Woods, #2)", 2, False),
    ("Alas de sangre (Empíreo 1)", 1, False),
    ("The Love Hypothesis (Prime Tie-In)", None, False),
    ("Pack La asistenta (Contiene: La asistenta)", None, True),
    ("Freya North 3-Book Collection: Cat, Fen, Pip", None, True),
    ("The Love Hypothesis Series 3 Books Set", None, True),
    ("Alas de Sangre: Edición Coleccionista", None, False),
    ("Packard", None, False),
    (None, None, False),
])
def test_series_volume_e_is_collection(title, volume, collection):
    assert book_service.series_volume(title) == volume
    assert book_service.is_collection(title) is collection


def test_normalize_sin_tildes():
    assert book_service._normalize("Carlos Ruiz Zafón") == book_service._normalize("carlos ruiz zafon")


@pytest.mark.parametrize("title, wanted, note", [
    ("El secreto de la asistenta (La asistenta 2)", "La asistenta", "otra entrega de la saga"),
    ("La boda de la asistenta (La asistenta)", "La asistenta", "otra entrega de la saga"),
    ("Pack La asistenta (Contiene: La asistenta)", "La asistenta", "pack de varios libros"),
    ("Eldritch (The Eating Woods, #2)", "Eldritch", None),          # it is exactly the requested book
    ("Anathema (Standard Edition)", "Anathema", None),
    ("Fourth Wing", "Fourth Wing", None),
    ("La empleada", "La asistenta", None),                          # another title, but not another installment
])
def test_ranking_note(title, wanted, note):
    assert book_service.ranking_note(title, wanted) == note
