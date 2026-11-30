import copy
import json
import logging
import threading

import httpx
from cachetools import TTLCache

from app.core.config import HARDCOVER_TOKEN

BOOK_CACHE_TTL = 60 * 60
REVIEWS_CACHE_TTL = 60 * 60
CACHE_MAXSIZE = 500
POSITIVE_LIMIT = 5
CRITICAL_LIMIT = 3
MIN_REVIEW_LENGTH = 80
AUTHOR_SEARCH_SIZE = 25
AUTHOR_BOOKS_LIMIT = 10

BASE_URL = "https://api.hardcover.app/v1/graphql"
BOOK_URL = "https://hardcover.app/books"

logger = logging.getLogger(__name__)

_book_cache = TTLCache(maxsize=CACHE_MAXSIZE, ttl=BOOK_CACHE_TTL)
_reviews_cache = TTLCache(maxsize=CACHE_MAXSIZE, ttl=REVIEWS_CACHE_TTL)
_cache_lock = threading.Lock()
_MISSING = object()

SEARCH_QUERY = """
query SearchBooks($query: String!, $perPage: Int!, $fields: String, $weights: String, $typos: String, $sort: String) {
  search(
    query: $query, query_type: "Book", per_page: $perPage, page: 1,
    fields: $fields, weights: $weights, typos: $typos, sort: $sort
  ) {
    results
    error
  }
}
"""

REVIEWS_QUERY = """
query BookReviews($bookId: Int!, $positiveLimit: Int!, $criticalLimit: Int!) {
  positive: user_books(
    where: {
      book_id: {_eq: $bookId}
      has_review: {_eq: true}
      review_has_spoilers: {_eq: false}
      privacy_setting_id: {_eq: 1}
      rating: {_gte: 4}
    }
    order_by: {review_length: desc}
    limit: $positiveLimit
  ) {
    rating
    review_raw
    reviewed_at
  }

  critical:user_books(
    where: {
      book_id: {_eq: $bookId}
      has_review: {_eq: true}
      review_has_spoilers: {_eq: false}
      privacy_setting_id: {_eq: 1}
      _or: [{rating: {_is_null: true}}, {rating: {_lte: 3}}]
    }
    order_by: {review_length: desc}
    limit: $criticalLimit
  ) {
    rating
    review_raw
    reviewed_at
  }
}
"""


class HardcoverError(Exception):
    """Error returned by Hardcover in the "errors" field or due to a missing token."""


def _headers() -> dict:
    if not HARDCOVER_TOKEN:
        raise HardcoverError("Falta HARDCOVER_TOKEN")
    token = HARDCOVER_TOKEN.removeprefix("Bearer ").strip()
    return {"authorization": f"Bearer {token}", "content-type": "application/json"}


def _post(query: str, variables: dict) -> dict:
    response = httpx.post(
        BASE_URL,
        json={"query": query, "variables": variables},
        headers=_headers(),
        timeout=20,
    )
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        raise HardcoverError("Hardcover devolvió errores en la consulta")
    return body.get("data") or {}


def _search(query: str, fields: str | None = None, per_page: int = 5, sort: str | None = None) -> list[dict]:
    variables = {"query": query, "perPage": per_page, "fields": fields, "sort": sort}
    if fields:
        # If the fields change, Hardcover requires a weight and a typo count per field.
        count = len(fields.split(","))
        variables["weights"] = ",".join(["1"] * count)
        variables["typos"] = ",".join(["0"] * count)
    search = _post(SEARCH_QUERY, variables).get("search") or {}
    if search.get("error"):
        raise HardcoverError("Hardcover devolvió un error en la búsqueda")
    results = search.get("results") or {}
    if isinstance(results, str):
        results = json.loads(results)
    return [hit.get("document", {}) for hit in results.get("hits", [])]


def _most_popular(docs: list[dict]) -> dict | None:
    if not docs:
        return None
    return max(docs, key=lambda doc: doc.get("users_count") or 0)


def _series(doc: dict) -> dict | None:
    featured = doc.get("featured_series") or {}
    name = (featured.get("series") or {}).get("name")
    if name:
        return {"name": name, "position": featured.get("position")}
    names = doc.get("series_names") or []
    if names:
        return {"name": names[0], "position": None}
    return None


def _to_dict(doc: dict) -> dict:
    rating = doc.get("rating")
    return {
        "id": int(doc["id"]),
        "url": f"{BOOK_URL}/{doc['slug']}" if doc.get("slug") else None,
        "rating": round(rating, 2) if rating else None,
        "ratings_count": doc.get("ratings_count") or 0,
        "reviews_count": doc.get("reviews_count") or 0,
        "users_count": doc.get("users_count") or 0,
        "users_read_count": doc.get("users_read_count") or 0,
        "genres": doc.get("genres") or [],
        "moods": doc.get("moods") or [],
        "tags": doc.get("tags") or [],
        "content_warnings": doc.get("content_warnings") or [],
        "series": _series(doc),
        "pages": doc.get("pages"),
        "authors": doc.get("author_names") or [],
        "description": doc.get("description"),
    }


def find_book(isbn: str | None = None, title: str | None = None, author: str | None = None) -> dict | None:
    key = (isbn, title, author)
    with _cache_lock:
        cached = _book_cache.get(key, _MISSING)
    if cached is not _MISSING:
        logger.debug("Libro de Hardcover %s desde caché", key)
        return copy.deepcopy(cached)

    logger.debug("Libro de Hardcover %s desde la API", key)
    book = _find_book(isbn, title, author)
    with _cache_lock:
        _book_cache[key] = book
    return copy.deepcopy(book)   # copy: whoever receives it can modify it without touching the cache


def _find_book(isbn: str | None, title: str | None, author: str | None) -> dict | None:
    if isbn:
        docs = [doc for doc in _search(isbn, fields="isbns") if isbn in (doc.get("isbns") or [])]
        best = _most_popular(docs)
        if best:
            return _to_dict(best)

    if title:
        query = f"{title} {author}" if author else title
        best = _most_popular(_search(query))
        if best:
            return _to_dict(best)

    return None


def get_books_by_author(author: str) -> list[dict]:
    """Hardcover books by an author, from most to fewest readers, without duplicates."""
    key = ("author", author.strip().casefold())
    with _cache_lock:
        cached = _book_cache.get(key, _MISSING)
    if cached is not _MISSING:
        logger.debug("Libros del autor %s desde caché", author)
        return copy.deepcopy(cached)

    logger.debug("Libros del autor %s desde la API", author)
    docs = _search(author, fields="author_names", per_page=AUTHOR_SEARCH_SIZE, sort="users_count:desc")
    books = _filter_author_books(docs, author)
    with _cache_lock:
        _book_cache[key] = books
    return copy.deepcopy(books)


def _filter_author_books(docs: list[dict], author: str) -> list[dict]:
    wanted = author.strip().casefold()
    docs = sorted(docs, key=lambda doc: doc.get("users_count") or 0, reverse=True)

    books = []
    seen_titles: set[str] = set()
    for doc in docs:
        authors = [name.strip().casefold() for name in doc.get("author_names") or []]
        title = (doc.get("title") or "").strip()
        users = doc.get("users_count") or 0
        if wanted not in authors or not title or users == 0 or title.casefold() in seen_titles:
            continue
        seen_titles.add(title.casefold())
        series = _series(doc) or {}
        rating = doc.get("rating")
        books.append({
            "title": title,
            "year": doc.get("release_year"),
            "series": series.get("name"),
            "series_position": series.get("position"),
            "rating": round(rating, 2) if rating else None,
            "users_count": users,
        })
    return books[:AUTHOR_BOOKS_LIMIT]


def _clean_reviews(rows: list[dict], seen: set[str], limit: int) -> list[dict]:
    reviews = []
    for row in rows:
        text = (row.get("review_raw") or "").strip()
        if len(text) < MIN_REVIEW_LENGTH or text in seen:
            continue
        seen.add(text)
        reviews.append({
            "rating": row.get("rating"),
            "text": text,
            "reviewed_at": row.get("reviewed_at")
        })
    return reviews[:limit]


def get_reviews(hardcover_book_id: int) -> dict:
    with _cache_lock:
        cached = _reviews_cache.get(hardcover_book_id)
    if cached is not None:
        logger.debug("Reviews de Hardcover %s desde caché", hardcover_book_id)
        return copy.deepcopy(cached)

    logger.debug("Reviews de Hardcover %s desde la API", hardcover_book_id)
    variables = {
        "bookId": hardcover_book_id,
        "positiveLimit": POSITIVE_LIMIT * 3,
        "criticalLimit": CRITICAL_LIMIT * 3,
    }
    data = _post(REVIEWS_QUERY, variables)
    positive_rows = data.get("positive") or []
    critical_rows = data.get("critical") or []

    seen: set[str] = set()
    reviews = {
        "positive": _clean_reviews(positive_rows, seen, POSITIVE_LIMIT),
        "critical": _clean_reviews(critical_rows, seen, CRITICAL_LIMIT),
    }
    logger.info(
        "Reviews de Hardcover %s: %d recibidas, %d tras filtrar (%d positivas, %d críticas)",
        hardcover_book_id,
        len(positive_rows) + len(critical_rows),
        len(reviews["positive"]) + len(reviews["critical"]),
        len(reviews["positive"]),
        len(reviews["critical"]),
    )
    with _cache_lock:
        _reviews_cache[hardcover_book_id] = reviews
    return copy.deepcopy(reviews)
