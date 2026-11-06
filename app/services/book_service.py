import re

import httpx

from app.repositories import google_books_repository, hardcover_repository
from app.repositories.hardcover_repository import HardcoverError
from app.schemas.book import BookDetails, BookReviews, BookSummary, HardcoverInfo, Review


def search(query: str, lang: str | None = None, order_by: str = "relevance") -> list[BookSummary]:
    books = google_books_repository.search_books(query, lang=lang, order_by=order_by)
    return [BookSummary(**book) for book in books]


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
