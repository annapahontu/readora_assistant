import re
import unicodedata

import httpx

from app.repositories import google_books_repository, hardcover_repository
from app.repositories.hardcover_repository import HardcoverError
from app.schemas.book import AuthorBook, BookDetails, BookReviews, BookSummary, HardcoverInfo, Review


def search(query: str, lang: str | None = None, order_by: str = "relevance") -> list[BookSummary]:
    books = google_books_repository.search_books(query, lang=lang, order_by=order_by)
    return [BookSummary(**book) for book in books]


def _normalize(text: str | None) -> str:
    """Lowercase, without accents or punctuation: "Zafón" and "Zafon" compare the same."""
    text = unicodedata.normalize("NFKD", (text or "").casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


_VOLUME = re.compile(r"\(([^()]*?)[\s,#]+(\d+)\)\s*$")
_COLLECTION = re.compile(r"\b(pack|box set|boxed set|books? set|collection|coleccion|estuche|bundle|omnibus|trilogia)\b")


def series_volume(title: str | None) -> int | None:
    """Volume number if the title ends with it, e.g. "(La asistenta 2)" or "(The Eating Woods, #2)"."""
    match = _VOLUME.search(title or "")
    return int(match.group(2)) if match else None


def is_collection(title: str | None) -> bool:
    """True if the title is a pack or collection of several books."""
    return bool(_COLLECTION.search(_normalize(title)))


def _series_name(title: str | None) -> str:
    """Series name from the trailing parenthesis, without the number: "(La asistenta 2)" -> "la asistenta"."""
    match = re.search(r"\(([^()]*)\)\s*$", title or "")
    return _normalize(re.sub(r"[\s,#]*\d+$", "", match.group(1))) if match else ""


def ranking_note(title: str | None, wanted_title: str) -> str | None:
    """Explain why a result is not the requested book (another series entry or a pack)."""
    wanted = _normalize(wanted_title)
    if _normalize(_clean_title(title)) == wanted:
        return None
    if is_collection(title):
        return "pack de varios libros"
    if (series_volume(title) or 1) > 1 or _series_name(title) == wanted:
        return "otra entrega de la saga"
    return None


def _match_score(book: BookSummary, title: str, author: str | None) -> int:
    """Score how similar a result is to what the user asked for (higher is better)."""
    wanted = _normalize(title)
    found = _normalize(_clean_title(book.title))
    score = 0
    if found == wanted:
        score += 3          # exact title, without the series or edition parenthesis
    else:
        if found.startswith(wanted) or wanted in found:
            score += 1      # the title contains what was asked (translations, special editions)
        if ranking_note(book.title, title):
            score -= 3      # another series entry or a pack: not the requested book
    if author and _normalize(author) in [_normalize(a) for a in book.authors]:
        score += 4          # the author weighs more: better another edition by the requested author than another book
    return score


def _has_exact_title(books: list[BookSummary], title: str) -> bool:
    wanted = _normalize(title)
    return any(_normalize(_clean_title(book.title)) == wanted for book in books)


def search_by_title_author(title: str, author: str | None = None, limit: int = 5) -> list[BookSummary]:
    """Strict search with intitle/inauthor. If it returns no result with the exact title,
    the results of a free-text search are added (Google Books sometimes fails with intitle/inauthor,
    for example if the author is written without an accent).
    Results are sorted from best to worst match with the requested title and author."""
    strict = f"intitle:{title}" + (f" inauthor:{author}" if author else "")
    books = search(strict)
    if not _has_exact_title(books, title):
        seen = {book.id for book in books}
        for book in search(f"{title} {author}" if author else title):
            if book.id not in seen:
                books.append(book)
                seen.add(book.id)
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
