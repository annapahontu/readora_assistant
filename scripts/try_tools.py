import json

from app.tools.book_tools import get_book_details, get_books_by_author, get_reviews, search_books

TITLE = "Anathema"
AUTHOR = "Keri Lake"


def run(tool, **kwargs) -> dict:
    result = tool.func(**kwargs)
    print(f"\n=== {tool.name}({kwargs}) — {len(result)} caracteres ===")
    data = json.loads(result)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return data


def main() -> None:
    # El usuario menciona un libro y aún no hay book_id → search_books.
    search = run(search_books, title=TITLE, author=AUTHOR)
    if "error" in search:
        print("\nLa búsqueda no ha devuelto candidatos, no se puede seguir.")
        return

    # Con varios candidatos, el modelo preguntaría al usuario; aquí cogemos el primero.
    book_id = search["results"][0]["book_id"]
    print(f"\n→ book_id elegido: {book_id}")

    # Con el book_id ya se pueden usar las demás tools.
    run(get_book_details, book_id=book_id)
    run(get_reviews, book_id=book_id)
    run(get_books_by_author, author=AUTHOR)


if __name__ == "__main__":
    main()
