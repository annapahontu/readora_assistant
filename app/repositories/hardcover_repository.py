import json
import logging
import threading

import httpx
from cachetools import TTLCache

from app.core.config import HARDCOVER_TOKEN

BOOK_CACHE_TTL = 60 * 60
CACHE_MAXSIZE = 500

BASE_URL = "https://api.hardcover.app/v1/graphql"
BOOK_URL = "https://hardcover.app/books"

logger = logging.getLogger(__name__)

_book_cache = TTLCache(maxsize=CACHE_MAXSIZE, ttl=BOOK_CACHE_TTL)
_cache_lock = threading.Lock()
_MISSING = object()

SEARCH_QUERY = """
query SearchBooks($query: String!, $perPage: Int!, $fields: String) {
  search(query: $query, query_type: "Book", per_page: $perPage, page: 1, fields: $fields) {
    results
  }
}
"""


class HardcoverError(Exception):
    """Error devuelto por Hardcover dentro del campo "errors" o por falta de token."""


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


def _search(query: str, fields: str | None = None, per_page: int = 5) -> list[dict]:
    variables = {"query": query, "perPage": per_page, "fields": fields}
    results = _post(SEARCH_QUERY, variables).get("search", {}).get("results") or {}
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
    }


def find_book(isbn: str | None = None, title: str | None = None, author: str | None = None) -> dict | None:
    key = (isbn, title, author)
    with _cache_lock:
        cached = _book_cache.get(key, _MISSING)
    if cached is not _MISSING:
        logger.debug("Libro de Hardcover %s desde caché", key)
        return cached

    logger.debug("Libro de Hardcover %s desde la API", key)
    book = _find_book(isbn, title, author)
    with _cache_lock:
        _book_cache[key] = book
    return book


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
