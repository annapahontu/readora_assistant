from fastapi import HTTPException

from app.services import book_service, errors

HTTP_STATUS = {
    errors.NOT_FOUND: 404,
    errors.LIMIT: 503,
    errors.UNAVAILABLE: 503,
    errors.CONNECTION: 502,
    errors.HARDCOVER: 502,
    errors.PROVIDER: 502,
}


def _handle(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except Exception as exc:
        found = errors.classify(exc)
        if found is None:
            raise       # error inesperado: que lo vea el servidor, no el usuario
        kind, message = found
        raise HTTPException(status_code=HTTP_STATUS[kind], detail=message)


def search_books(
    query: str | None,
    title: str | None,
    author: str | None,
    lang: str | None,
    order_by: str,
):
    parts = []
    if query:
        parts.append(query.strip())
    if title:
        parts.append(f"intitle:{title.strip()}")
    if author:
        parts.append(f"inauthor:{author.strip()}")

    if not parts:
        raise HTTPException(status_code=400, detail="Indica al menos query, title o author")

    return _handle(book_service.search, " ".join(parts), lang=lang, order_by=order_by)


def search_by_isbn(isbn: str):
    return _handle(book_service.search_by_isbn, isbn)


def get_book_details(book_id: str):
    return _handle(book_service.get_details, book_id)


def get_book_reviews(book_id: str):
    return _handle(book_service.get_reviews, book_id)
