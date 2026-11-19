import copy
import html
import logging
import re
import threading
import time

import httpx
from cachetools import TTLCache

from app.core.config import GOOGLE_BOOKS_API_KEY

DETAILS_CACHE_TTL = 24 * 60 * 60
CACHE_MAXSIZE = 500

BASE_URL = "https://www.googleapis.com/books/v1/volumes"

logger = logging.getLogger(__name__)

_details_cache = TTLCache(maxsize=CACHE_MAXSIZE, ttl=DETAILS_CACHE_TTL)
_cache_lock = threading.Lock()


def _params(extra: dict | None = None) -> dict:
    params = extra or {}
    if GOOGLE_BOOKS_API_KEY:
        params["key"] = GOOGLE_BOOKS_API_KEY
    return params


def _get(url: str, params: dict, retries: int = 2) -> dict:
    """GET con hasta `retries` reintentos ante errores 5xx (esperando 1 s, 2 s...)."""
    attempt = 0
    while True:
        response = httpx.get(url, params=params, timeout=30)
        if response.status_code < 500 or attempt == retries:
            response.raise_for_status()
            return response.json()
        time.sleep(1 + attempt)
        attempt += 1


def _isbn(info: dict, kind: str) -> str | None:
    for ident in info.get("industryIdentifiers", []):
        if ident.get("type") == kind:
            return ident.get("identifier")
    return None


def _best_image(info: dict) -> str | None:
    links = info.get("imageLinks", {})
    for size in ["extraLarge", "large", "medium", "small", "thumbnail", "smallThumbnail"]:
        if size in links:
            return links[size].replace("http://", "https://")
    return None


def _clean_html(text: str | None) -> str | None:
    if not text:
        return text
    text = re.sub(r"<br\s*/?>|</p>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def search_books(
    query: str,
    limit: int = 10,
    lang: str | None = None,
    order_by: str = "relevance",
) -> list[dict]:
    params = {"q": query, "maxResults": limit, "orderBy": order_by, "printType": "books"}
    if lang:
        params["langRestrict"] = lang

    items = _get(BASE_URL, _params(params)).get("items", [])

    results = []
    for item in items:
        info = item.get("volumeInfo", {})
        results.append({
            "id": item.get("id"),
            "title": info.get("title"),
            "subtitle": info.get("subtitle"),
            "authors": info.get("authors", []),
            "published_date": info.get("publishedDate"),
            "language": info.get("language"),
            "thumbnail": _best_image(info),
            "snippet": _clean_html(item.get("searchInfo", {}).get("textSnippet")),
        })
    return results


def get_book_details(book_id: str) -> dict:
    with _cache_lock:
        cached = _details_cache.get(book_id)
    if cached is not None:
        logger.debug("Ficha de Google Books %s desde caché", book_id)
        return copy.deepcopy(cached)

    logger.debug("Ficha de Google Books %s desde la API", book_id)
    details = _fetch_book_details(book_id)
    with _cache_lock:
        _details_cache[book_id] = details
    return copy.deepcopy(details)   # copia: quien la reciba puede modificarla sin tocar la caché


def _fetch_book_details(book_id: str) -> dict:
    data = _get(f"{BASE_URL}/{book_id}", _params())

    info = data.get("volumeInfo", {})
    sale = data.get("saleInfo", {})
    access = data.get("accessInfo", {})
    price = sale.get("retailPrice") or sale.get("listPrice") or {}

    return {
        "id": data.get("id"),
        "title": info.get("title"),
        "subtitle": info.get("subtitle"),
        "authors": info.get("authors", []),
        "publisher": info.get("publisher"),
        "published_date": info.get("publishedDate"),
        "description": _clean_html(info.get("description")),
        "isbn_10": _isbn(info, "ISBN_10"),
        "isbn_13": _isbn(info, "ISBN_13"),
        "pages": info.get("pageCount"),
        "genres": info.get("categories", []),
        "language": info.get("language"),
        "maturity": info.get("maturityRating"),
        "rating": info.get("averageRating"),
        "ratings_count": info.get("ratingsCount"),
        "cover": _best_image(info),
        "preview_link": info.get("previewLink"),
        "info_link": info.get("infoLink"),
        "for_sale": sale.get("saleability") == "FOR_SALE",
        "price": price.get("amount"),
        "currency": price.get("currencyCode"),
        "buy_link": sale.get("buyLink"),
        "free_to_read": access.get("viewability") == "ALL_PAGES",
        "pdf_available": access.get("pdf", {}).get("isAvailable", False),
        "epub_available": access.get("epub", {}).get("isAvailable", False),
    }