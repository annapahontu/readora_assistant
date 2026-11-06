from typing import Literal

from fastapi import APIRouter

from app.controllers import book_controller
from app.schemas.book import BookDetails, BookReviews, BookSummary

router = APIRouter(prefix="/books", tags=["books"])


@router.get("/search", response_model=list[BookSummary])
def search(
    query: str | None = None,
    title: str | None = None,
    author: str | None = None,
    lang: str | None = None,
    order_by: Literal["relevance", "newest"] = "relevance",
):
    return book_controller.search_books(query, title, author, lang, order_by)


@router.get("/isbn/{isbn}", response_model=list[BookSummary])
def by_isbn(isbn: str):
    return book_controller.search_by_isbn(isbn)

@router.get("/{book_id}", response_model=BookDetails)
def details(book_id: str):
    return book_controller.get_book_details(book_id)

@router.get("/{book_id}/reviews", response_model=BookReviews)
def reviews(book_id: str):
    return book_controller.get_book_reviews(book_id)


