import inspect
import json
import logging
from typing import Annotated

from agent_framework import tool
from pydantic import Field

from app.services import book_service, errors

REVIEW_MAX_CHARS = 600

logger = logging.getLogger(__name__)


def _readora_tool(func):
    """Register the function as a tool, using its docstring without Python indentation."""
    return tool(description=inspect.cleandoc(func.__doc__))(func)


def _to_json(data: dict | list) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _compact(data: dict) -> dict:
    """Drop empty fields so model tokens are not wasted."""
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def _error(message: str) -> str:
    return _to_json({"error": message})


def _error_from_exception(exc: Exception) -> str:
    """Translate an exception into a clear message, without keys or URLs (same texts as the controller)."""
    found = errors.classify(exc)
    return _error(found[1] if found else "Error inesperado al obtener los datos")


def _year(date: str | None) -> str | None:
    return date[:4] if date else None


@_readora_tool
def search_books(
    title: Annotated[str, Field(description="Book title, without the series name. Example: 'Anathema'.")],
    author: Annotated[
        str | None, Field(description="Author name if the user mentions it. Example: 'Keri Lake'.")
    ] = None,
) -> str:
    """Search books by title and/or author to get their book_id.
    Always use it as the first step when the user mentions a book and you do not have its book_id yet.
    Returns up to 5 candidates with book_id, title, authors and year, sorted from best to worst
    match with the requested title and author: the first one is the best fit.
    If the candidates are editions of the same book (same title and author, even if the year,
    language or edition changes), use the first one without asking.
    A candidate with "note" ("otra entrega de la saga" or "pack de varios libros") is not the
    requested book. If only such candidates appear, tell the user instead of describing one of them
    as if it were the book they asked for.
    Ask the user only if truly different books (another title or another author)
    that could be the one they are looking for appear.
    Do not use it to list all the books by an author, that is what get_books_by_author is for.
    Examples: the user says 'qué tal está Anathema de Keri Lake' → search_books(title='Anathema', author='Keri Lake').
    The user says 'háblame de Fourth Wing' → search_books(title='Fourth Wing').
    """
    try:
        books = book_service.search_by_title_author(title, author)
    except Exception as exc:
        logger.warning("search_books falló: %s", type(exc).__name__)
        return _error_from_exception(exc)

    if not books:
        return _error(f"No se ha encontrado ningún libro con el título '{title}'")

    results = []
    for book in books:
        results.append(_compact({
            "book_id": book.id,
            "title": book.title,
            "authors": book.authors,
            "year": _year(book.published_date),
            "note": book_service.ranking_note(book.title, title),
        }))
    return _to_json({"results": results})


@_readora_tool
def get_book_details(
    book_id: Annotated[str, Field(description="Book identifier, copied as is from a search_books result in this conversation. Never make it up or reuse the one from another book.")],
    include_content_warnings: Annotated[
        bool,
        Field(description="Set to true ONLY if the user asks about content warnings, "
                          "sensitive topics or the appropriate age. Defaults to false."),
    ] = False,
) -> str:
    """Return the full record of a book from its book_id:
    title, authors, synopsis, page count, genres, moods, tags, series and position,
    average rating and number of readers on Hardcover. Content warnings are only included
    if requested with include_content_warnings=true.
    Use it for questions about what the book is about, whether it is long, its genre, its atmosphere, its tropes,
    whether it has content warnings or whether it fits the user's tastes.
    You need the book_id, which is obtained with search_books. If you do not have it (for example, the book
    came up in get_books_by_author, which does not give a book_id), call search_books first with title and author.
    It does not contain reader opinions, use get_reviews for that.
    Examples: the user asks what a book is about → get_book_details(book_id=<book_id de search_books>).
    The user asks whether it has content warnings →
    get_book_details(book_id=<book_id de search_books>, include_content_warnings=true).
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
        "authors": details.authors or (details.hardcover.authors if details.hardcover else []),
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
            "content_warnings": hc.content_warnings if include_content_warnings else None,
            "series": hc.series.name if hc.series else None,
            "series_position": hc.series.position if hc.series else None,
        })
        if not details.description and hc.description:
            # Google Books has no synopsis for this edition: use Hardcover's.
            data["description"] = hc.description
            data["description_source"] = "Hardcover (puede estar en inglés)"
        if hc.pages and not details.pages:
            data["pages"] = hc.pages        # Google Books does not have it: only one figure
        elif hc.pages and hc.pages != details.pages:
            data["pages"] = {"google_books": details.pages, "hardcover": hc.pages}
        data["hardcover"] = hardcover
    else:
        data["hardcover"] = None

    return _to_json(data)


@_readora_tool
def get_reviews(
    book_id: Annotated[str, Field(description="Book identifier, copied as is from a search_books result in this conversation. Never make it up or reuse the one from another book.")],
) -> str:
    """Return real reader opinions from Hardcover about a book,
    split into positive and critical, each with its rating. They contain no spoilers.
    Use it ONLY when the user asks what people think, what they criticize, whether it is slow, whether it is gripping,
    whether the romance works or other details that can only be known from readers.
    Do not use it for questions answered by the book record, such as page count or genre.
    There are only a few opinions, so present them as what some readers say.
    If you do not have the book_id, call search_books first.
    Example: the user asks what readers think → get_reviews(book_id=<book_id de search_books>).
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
    author: Annotated[str, Field(description="Full author name. Example: 'Keri Lake'.")],
) -> str:
    """Return other books by an author sorted by popularity, with title, year, series and position,
    average rating and number of readers.
    Use it when the user asks what else an author has written, about other books in the same series
    or about what to read after a book by the same author that they liked.
    It does not return book_id: if the user later asks about one of those books, look it up with search_books.
    The author must be a person, never a publisher; if you do not know the author, say so or ask.
    Example: the user says 'qué más tiene Keri Lake' → get_books_by_author(author='Keri Lake').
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
