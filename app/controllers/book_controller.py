import httpx
from fastapi import HTTPException

from app.repositories.hardcover_repository import HardcoverError
from app.services import book_service


def _handle(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except httpx.HTTPStatusError as e:
        status = e.response.status_code
        if status == 404:
            raise HTTPException(status_code=404, detail="Libro no encontrado")
        if status in (429, 403):
            raise HTTPException(status_code=503, detail="Límite de peticiones alcanzado, prueba más tarde")
        if status >= 500:
            raise HTTPException(status_code=503, detail="Servicio no disponible temporalmente, prueba en unos segundos")
        raise HTTPException(status_code=502, detail=f"Error del proveedor de datos ({status})")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Error de conexión con el proveedor de datos")
    except HardcoverError:
        raise HTTPException(status_code=502, detail="Error al consultar Hardcover")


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
