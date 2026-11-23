"""Graba en eval/recordings/ todo lo que el agente puede necesitar para los libros del dataset.

Uso, desde la raíz del proyecto:

    python -m eval.record                # graba (llama a Google Books y Hardcover, no al modelo)
    python -m eval.record --check        # comprueba en modo replay que no falta ninguna grabación
    python -m eval.record --check --prune   # además borra las grabaciones que ya no usa el dataset
    python -m eval.record --all-books    # graba todos los libros de books.json, aunque el dataset no los use
    python -m eval.record --with-agent   # además ejecuta el agente con los turnos del dataset (gasta tokens)

Para cada libro del dataset se ejecutan las tools reales igual que lo haría el agente:
- search_books con cada búsqueda de books.json (con y sin autor, títulos en otro idioma, erratas);
- get_book_details y get_reviews de los 3 primeros resultados de cada búsqueda y del book_id de referencia;
- get_books_by_author con cada autor.

Si el agente hace luego una llamada distinta (por ejemplo, otra búsqueda), en modo replay faltará
esa grabación y la evaluación fallará con un mensaje claro: basta con añadir la búsqueda a
books.json o grabar con --with-agent.
"""

import argparse
import asyncio
import json
import sys

from eval import recorder
from eval.schema import load_books, load_cases

TOP_RESULTS = 3


def _book_ids_from_search(result: str) -> list[str]:
    data = json.loads(result)
    return [item["book_id"] for item in data.get("results", [])[:TOP_RESULTS]]


def run_tools(book_keys: list[str], books: dict) -> None:
    """Ejecuta las tools reales para cada libro. Con el grabador instalado, cada petición se graba o reproduce."""
    from app.tools.book_tools import get_book_details, get_books_by_author, get_reviews, search_books

    for key in book_keys:
        book = books[key]
        print(f"- {key}: {book['titulo']}")
        ids = [book["book_id"]] if book["book_id"] else []
        for title, author in book["busquedas"]:
            for book_id in _book_ids_from_search(search_books.func(title=title, author=author)):
                if book_id not in ids:
                    ids.append(book_id)
        for book_id in ids:
            get_book_details.func(book_id=book_id)
            get_reviews.func(book_id=book_id)
        for author in book["autores"]:
            get_books_by_author.func(author=author)


async def run_agent(cases) -> None:
    """Ejecuta los turnos de cada caso con el agente real, grabando las llamadas que haga."""
    from app.services import chat_service

    for case in cases:
        session_id = None
        for turn in case.turnos:
            result = await chat_service.ask(turn, session_id)
            session_id = result["session_id"]
        print(f"- {case.id}: {len(case.turnos)} turno(s)")


def prune(used: set) -> None:
    """Borra las grabaciones reales que no se han leído. Las sintéticas no se tocan."""
    removed = 0
    for folder in ("google_books", "hardcover"):
        for path in (recorder.RECORDINGS_DIR / folder).glob("*.json"):
            if path.resolve() not in used:
                path.unlink()
                removed += 1
    print(f"Borradas {removed} grabaciones que ya no se usan; quedan {len(used)}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="comprobar en modo replay, sin llamar a las APIs")
    parser.add_argument("--all-books", action="store_true", help="todos los libros de books.json")
    parser.add_argument("--with-agent", action="store_true", help="ejecutar también el agente (gasta tokens)")
    parser.add_argument("--prune", action="store_true",
                        help="con --check: borrar las grabaciones reales que no usa ningún libro del dataset")
    args = parser.parse_args()

    books = load_books()
    cases = [] if args.all_books else load_cases()
    if args.all_books:
        book_keys = list(books)
    else:
        book_keys = sorted({key for case in cases for key in case.libros})
    unknown = [key for key in book_keys if key not in books]
    if unknown:
        print(f"Libros del dataset que no están en books.json: {unknown}")
        return 1

    mode = "replay" if args.check else "record"
    print(f"Modo {mode}: {len(book_keys)} libros")
    rec = recorder.install(mode)
    try:
        run_tools(book_keys, books)
        if args.with_agent and not args.check:
            print("Ejecutando el agente con los turnos del dataset...")
            asyncio.run(run_agent(cases or load_cases()))
    finally:
        rec.uninstall()

    if args.check:
        if rec.missing:
            print(f"\nFaltan {len(rec.missing)} grabaciones:")
            for request in rec.missing:
                print(" ", request["method"], request["url"], request.get("params") or request["body"]["variables"])
            print("Ejecuta 'python -m eval.record' para grabarlas.")
            return 1
        print(f"\nOK: {rec.replayed} respuestas reproducidas, no falta ninguna grabación.")
        if args.prune:
            prune(rec.used)
        return 0

    print(f"\nGrabadas {rec.recorded} respuestas en eval/recordings/.")
    if rec.skipped:
        print(f"No se han guardado {len(rec.skipped)} errores temporales (5xx o 429); vuelve a ejecutar más tarde:")
        for request in rec.skipped:
            print(" ", request["status"], request["url"], request.get("params") or request["body"]["variables"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
