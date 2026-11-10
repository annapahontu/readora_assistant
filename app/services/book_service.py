import re

import httpx

from app.repositories import google_books_repository, hardcover_repository
from app.repositories.hardcover_repository import HardcoverError
from app.schemas.book import AuthorBook, BookDetails, BookReviews, BookSummary, HardcoverInfo, Review


def search(query: str, lang: str | None = None, order_by: str = "relevance") -> list[BookSummary]:
    books = google_books_repository.search_books(query, lang=lang, order_by=order_by)
    return [BookSummary(**book) for book in books]


def _normalize(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (text or "").casefold())).strip()


def _match_score(book: BookSummary, title: str, author: str | None) -> int:
    """Puntúa cuánto se parece un resultado a lo que pidió el usuario (más es mejor)."""
    wanted = _normalize(title)
    found = _normalize(_clean_title(book.title))
    score = 0
    if found == wanted:
        score += 3          # título exacto, sin el paréntesis de la saga o edición
    elif found.startswith(wanted) or wanted in found:
        score += 1          # el título contiene lo pedido (traducciones, ediciones especiales)
    if author and _normalize(author) in [_normalize(a) for a in book.authors]:
        score += 4          # el autor pesa más: mejor otra edición del autor pedido que otro libro
    return score


def search_by_title_author(title: str, author: str | None = None, limit: int = 5) -> list[BookSummary]:
    """Búsqueda estricta con intitle/inauthor y, si no hay resultados, de texto libre.
    Los resultados se ordenan de mayor a menor coincidencia con el título y el autor pedidos."""
    strict = f"intitle:{title}" + (f" inauthor:{author}" if author else "")
    books = search(strict)
    if not books:
        books = search(f"{title} {author}" if author else title)
    books.sort(key=lambda book: _match_score(book, title, author), reverse=True)
    return books[:limit]


def search_by_isbn(isbn: str) -> list[BookSummary]:
    return search(f"isbn:{isbn}")


def _clean_title(title: str | None) -> str:
    return re.sub(r"\s*\(.*?\)\s*$", "", title or "").strip()


def _hardcover_info(data: dict) -> HardcoverInfo | None:
    try:
        book = hardcover_repository.find_book(
            isbn=data.get("isbn_13") or data.get("isbn_10"),
            title=_clean_title(data.get("title")),
            author=(data.get("authors") or [None])[0],
        )
        return HardcoverInfo(**book) if book else None
    except (httpx.HTTPError, HardcoverError, ValueError, KeyError):
        return None


def get_details(book_id: str) -> BookDetails:
    data = google_books_repository.get_book_details(book_id)
    data["hardcover"] = _hardcover_info(data)
    return BookDetails(**data)


def get_reviews(book_id: str) -> BookReviews:
    hardcover = get_details(book_id).hardcover
    if not hardcover:
        return BookReviews(book_id=book_id)

    reviews = hardcover_repository.get_reviews(hardcover.id)
    return BookReviews(
        book_id=book_id,
        hardcover_id=hardcover.id,
        total_reviews=hardcover.reviews_count,
        positive=[Review(**review) for review in reviews["positive"]],
        critical=[Review(**review) for review in reviews["critical"]],
    )


def get_books_by_author(author: str) -> list[AuthorBook]:
    books = hardcover_repository.get_books_by_author(author)
    return [AuthorBook(**book) for book in books]
