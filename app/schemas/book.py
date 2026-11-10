from pydantic import BaseModel


class BookSummary(BaseModel):
    id: str | None = None
    title: str | None = None
    subtitle: str | None = None
    authors: list[str] = []
    description: str | None = None
    published_date: str | None = None
    language: str | None = None
    thumbnail: str | None = None
    snippet: str | None = None


class HardcoverSeries(BaseModel):
    name: str
    position: float | None = None


class HardcoverInfo(BaseModel):
    source: str = "Hardcover"
    id: int
    url: str | None = None
    rating: float | None = None
    ratings_count: int = 0
    reviews_count: int = 0
    users_count: int = 0
    users_read_count: int = 0
    genres: list[str] = []
    moods: list[str] = []
    tags: list[str] = []
    content_warnings: list[str] = []
    series: HardcoverSeries | None = None
    pages: int | None = None
    authors: list[str] = []
    description: str | None = None

class BookDetails(BaseModel):
    id: str | None = None
    title: str | None = None
    subtitle: str | None = None
    authors: list[str] = []
    description: str | None = None
    publisher: str | None = None
    published_date: str | None = None
    description: str | None = None
    isbn_10: str | None = None
    isbn_13: str | None = None
    pages: int | None = None
    genres: list[str] = []
    language: str | None = None
    maturity: str | None = None
    rating: float | None = None
    ratings_count: int | None = None
    cover: str | None = None
    preview_link: str | None = None
    info_link: str | None = None
    for_sale: bool = False
    price: float | None = None
    currency: str | None = None
    buy_link: str | None = None
    free_to_read: bool = False
    pdf_available: bool = False
    epub_available: bool = False
    hardcover: HardcoverInfo | None = None


class Review(BaseModel):
    rating: float | None = None
    text: str
    reviewed_at: str | None = None


class BookReviews(BaseModel):
    book_id: str
    hardcover_id: int | None = None
    total_reviews: int = 0
    positive: list[Review] = []
    critical: list[Review] = []


class AuthorBook(BaseModel):
    title: str
    year: int | None = None
    series: str | None = None
    series_position: float | None = None
    rating: float | None = None
    users_count: int = 0
