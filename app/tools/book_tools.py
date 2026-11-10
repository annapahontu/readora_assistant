import inspect
import json
import logging
from typing import Annotated

import httpx
from agent_framework import tool
from pydantic import Field

from app.repositories.hardcover_repository import HardcoverError
from app.services import book_service

REVIEW_MAX_CHARS = 600

logger = logging.getLogger(__name__)


def _readora_tool(func):
    """Registra la función como tool usando su docstring sin la sangría de Python."""
    return tool(description=inspect.cleandoc(func.__doc__))(func)


def _to_json(data: dict | list) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _compact(data: dict) -> dict:
    """Quita los campos vacíos para no gastar tokens del modelo."""
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def _error(message: str) -> str:
    return _to_json({"error": message})


def _error_from_exception(exc: Exception) -> str:
    """Traduce una excepción a un mensaje claro, sin claves ni URLs."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 404:
            return _error("Libro no encontrado")
        if status in (429, 403):
            return _error("Se ha alcanzado el límite de peticiones, prueba más tarde")
        if status >= 500:
            return _error("Servicio no disponible temporalmente, prueba en unos segundos")
        return _error(f"Error del proveedor de datos ({status})")
    if isinstance(exc, httpx.HTTPError):
        return _error("Error de conexión con el proveedor de datos")
    if isinstance(exc, HardcoverError):
        return _error("Error al consultar Hardcover")
    return _error("Error inesperado al obtener los datos")


def _year(date: str | None) -> str | None:
    return date[:4] if date else None


@_readora_tool
def search_books(
    title: Annotated[str, Field(description="Título del libro, sin el nombre de la saga. Ejemplo: 'Anathema'.")],
    author: Annotated[
        str | None, Field(description="Nombre del autor si el usuario lo menciona. Ejemplo: 'Keri Lake'.")
    ] = None,
) -> str:
    """Busca libros por título y/o autor para obtener su book_id.
    Úsala siempre como primer paso cuando el usuario mencione un libro y todavía no tengas su book_id.
    Devuelve hasta 5 candidatos con book_id, título, autores y año, ordenados de mayor a menor
    coincidencia con el título y el autor pedidos: el primero es el que mejor encaja.
    Si los candidatos son ediciones del mismo libro (mismo título y autor, aunque cambie el año,
    el idioma o la edición), usa el primero sin preguntar.
    Pregunta al usuario solo si aparecen libros realmente distintos (otro título u otro autor)
    que podrían ser el que busca.
    No la uses para listar todos los libros de un autor, para eso está get_books_by_author.
    Ejemplos: el usuario dice 'qué tal está Anathema de Keri Lake' → search_books(title='Anathema', author='Keri Lake').
    El usuario dice 'háblame de Fourth Wing' → search_books(title='Fourth Wing').
    """
    try:
        books = book_service.search_by_title_author(title, author)
    except Exception as exc:
        logger.warning("search_books falló: %s", type(exc).__name__)
        return _error_from_exception(exc)

    if not books:
        return _error(f"No se ha encontrado ningún libro con el título '{title}'")

    results = [
        _compact({
            "book_id": book.id,
            "title": book.title,
            "authors": book.authors,
            "year": _year(book.published_date),
        })
        for book in books
    ]
    return _to_json({"results": results})


@_readora_tool
def get_book_details(
    book_id: Annotated[
        str, Field(description="Identificador del libro devuelto por search_books. Ejemplo: 'uY3l0AEACAAJ'.")
    ],
) -> str:
    """Devuelve la ficha completa de un libro a partir de su book_id:
    sinopsis, número de páginas, géneros, moods, tags, content warnings, saga y posición,
    nota media y número de lectores en Hardcover.
    Úsala para preguntas sobre de qué va el libro, si es largo, su género, su ambiente, sus tropes,
    si tiene avisos de contenido o si encaja con los gustos del usuario.
    Necesitas el book_id, que se obtiene con search_books.
    No contiene opiniones de lectores, para eso usa get_reviews.
    Ejemplo: get_book_details(book_id='uY3l0AEACAAJ').
    """
    try:
        details = book_service.get_details(book_id)
    except Exception as exc:
        logger.warning("get_book_details falló: %s", type(exc).__name__)
        return _error_from_exception(exc)

    data = _compact({
        "book_id": details.id,
        "title": details.title,
        "subtitle": details.subtitle,
        "authors": details.authors,
        "publisher": details.publisher,
        "published_date": details.published_date,
        "language": details.language,
        "isbn_13": details.isbn_13,
        "pages": details.pages,
        "genres": details.genres,
        "description": details.description,
    })

    hc = details.hardcover
    if hc:
        hardcover = _compact({
            "source": "Hardcover",
            "rating": hc.rating,
            "ratings_count": hc.ratings_count,
            "reviews_count": hc.reviews_count,
            "users_count": hc.users_count,
            "users_read_count": hc.users_read_count,
            "genres": hc.genres,
            "moods": hc.moods,
            "tags": hc.tags,
            "content_warnings": hc.content_warnings,
            "series": hc.series.name if hc.series else None,
            "series_position": hc.series.position if hc.series else None,
        })
        if hc.pages and hc.pages != details.pages:
            data["pages"] = {"google_books": details.pages, "hardcover": hc.pages}
        data["hardcover"] = hardcover
    else:
        data["hardcover"] = None

    return _to_json(data)


@_readora_tool
def get_reviews(
    book_id: Annotated[str, Field(description="Identificador del libro devuelto por search_books.")],
) -> str:
    """Devuelve opiniones reales de lectores de Hardcover sobre un libro,
    separadas en positivas y críticas, cada una con su nota. No contienen spoilers.
    Úsala SOLO cuando el usuario pregunte qué opina la gente, qué critican, si es lento, si engancha,
    si el romance funciona u otros detalles que solo pueden saberse por lectores.
    No la uses para preguntas que se responden con la ficha, como el número de páginas o el género.
    Son pocas opiniones, así que preséntalas como lo que dicen algunos lectores.
    Ejemplo: get_reviews(book_id='uY3l0AEACAAJ').
    """
    try:
        reviews = book_service.get_reviews(book_id)
    except Exception as exc:
        logger.warning("get_reviews falló: %s", type(exc).__name__)
        return _error_from_exception(exc)

    if reviews.hardcover_id is None:
        return _error("Este libro no está en Hardcover, así que no hay opiniones de lectores")
    if not reviews.positive and not reviews.critical:
        return _error("Este libro no tiene opiniones públicas sin spoilers en Hardcover")

    def short(items):
        return [_compact({"rating": r.rating, "text": r.text[:REVIEW_MAX_CHARS]}) for r in items]

    return _to_json({
        "source": "Hardcover",
        "total_reviews": reviews.total_reviews,
        "positive": short(reviews.positive),
        "critical": short(reviews.critical),
    })


@_readora_tool
def get_books_by_author(
    author: Annotated[str, Field(description="Nombre completo del autor. Ejemplo: 'Keri Lake'.")],
) -> str:
    """Devuelve otros libros de un autor ordenados por popularidad, con título, año, saga y posición,
    nota media y número de lectores.
    Úsala cuando el usuario pregunte qué más ha escrito un autor, por otros libros de la misma saga
    o por qué leer después de un libro que le ha gustado del mismo autor.
    Ejemplo: el usuario dice 'qué más tiene Keri Lake' → get_books_by_author(author='Keri Lake').
    """
    try:
        books = book_service.get_books_by_author(author)
    except Exception as exc:
        logger.warning("get_books_by_author falló: %s", type(exc).__name__)
        return _error_from_exception(exc)

    if not books:
        return _error(f"No se han encontrado libros de '{author}' en Hardcover")

    return _to_json({
        "source": "Hardcover",
        "author": author,
        "books": [_compact(book.model_dump()) for book in books],
    })


READORA_TOOLS = [search_books, get_book_details, get_reviews, get_books_by_author]
