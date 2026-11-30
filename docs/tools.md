# Agent tools

The tools are the functions the agent can call to get book data. They are in `app/tools/book_tools.py` and the `READORA_TOOLS` list is what the agent receives.

Each tool is a Python function decorated for Microsoft Agent Framework. The framework generates the schema the model receives from:

- the function's **name**;
- its **docstring**, which is the tool's description;
- `Annotated[type, Field(description=...)]` on each parameter.

The docstring and the parameter descriptions are what the model reads to decide which tool to use. They must say what the tool does, when to use it, when not to, and give examples.

## search_books

- **What it does:** searches books by title and, optionally, author in Google Books. It returns up to 5 candidates sorted by how well they match the request.
  - It first runs a strict search (`intitle:` / `inauthor:`). If there is no result with the exact title, it adds the results of a free-text search.
  - It compares titles and authors ignoring accents and case.
  - Other installments of a series and bundles carry a `note` field ("otra entrega de la saga", i.e. another installment of the series, or "pack de varios libros", i.e. a multi-book bundle), so the model does not present them as the requested book.
- **When it uses it:** as the first step when the user mentions a book and there is no `book_id` in the conversation. If the candidates are editions of the same book, it uses the first; if they are different books, it asks.
- **When not:** to list an author's books (use `get_books_by_author`).
- **Parameters:**
  - `title` (required): the book's title, without the series name.
  - `author` (optional): the author, if the user mentions one.
- **Example:** "¿Qué tal está Anathema de Keri Lake?" → `search_books(title="Anathema", author="Keri Lake")`.
- **Result (abbreviated):**

```json
{"results":[{"book_id":"YuHh0QEACAAJ","title":"Anathema","authors":["Keri Lake"],"year":"2026"},
            {"book_id":"p_R10QEACAAJ","title":"Anathema (Standard Edition)","authors":["Keri Lake"],"year":"2025"}]}
```

## get_book_details

- **What it does:** returns a book's record: title, authors, publisher, date, language, ISBN, pages, genres and synopsis from Google Books, plus a Hardcover block with rating, readers, genres, moods, tags and series.
  - If Google Books has no author, pages or synopsis, the Hardcover ones are used. The Hardcover synopsis is marked with `description_source`.
  - If the page counts of the two sources differ, both figures are given.
  - Content warnings are included only if requested.
- **When it uses it:** questions about what a book is about, its length, its genre, its tropes, its content warnings or whether it fits the user's tastes.
- **When not:** for reader opinions (use `get_reviews`). If it does not have the `book_id`, it calls `search_books` first.
- **Parameters:**
  - `book_id` (required): copied from a `search_books` result in the conversation.
  - `include_content_warnings` (optional, `false` by default): `true` only if the user asks about content warnings, sensitive topics or the suitable age.
- **Example:** "¿Anathema es muy largo?" → `get_book_details(book_id=<book_id from search_books>)`.
- **Result (abbreviated):**

```json
{"book_id":"uY3l0AEACAAJ","title":"Anathema (The Eating Woods, #1)","authors":["Keri Lake"],
 "publisher":"Keri Lake Author","published_date":"2024-09-13","language":"en",
 "pages":{"google_books":696,"hardcover":599},"genres":["Fiction / Fantasy / Dark Fantasy"],
 "description":"From the author of Nocticadia comes a spellbinding gothic dark fantasy...",
 "hardcover":{"source":"Hardcover","rating":4.01,"ratings_count":127,"users_count":607,
              "moods":["dark","mysterious"],"tags":["Plot driven"],"series":"The Eating Woods","series_position":1.0}}
```

## get_reviews

- **What it does:** returns Hardcover reader reviews, split into positive (rating 4 or more) and critical (rating 3 or less, or no rating), each with its rating. It returns up to 5 positive and 3 critical, public, without spoilers, at least 80 characters long and trimmed to 600 characters.
- **When it uses it:** when the user asks what people think, or about something only readers know: whether it is gripping, whether the pace is slow, whether the romance works.
- **When not:** for questions answered by the record, such as pages or genre.
- **Parameters:** `book_id` (required), the same as in `get_book_details`.
- **Example:** "¿Qué dicen los lectores de Anathema?" → `get_reviews(book_id=<book_id from search_books>)`.
- **Result (abbreviated):**

```json
{"source":"Hardcover","total_reviews":27,
 "positive":[{"rating":4.0,"text":"Anathema is a richly atmospheric gothic fantasy that skillfully blends..."}],
 "critical":[{"rating":3.0,"text":"..."}]}
```

## get_books_by_author

- **What it does:** returns up to 10 books by an author from Hardcover, sorted by number of readers, with title, year, series and position, rating and readers. It removes duplicates, records without readers and books by other authors. It does not return `book_id`.
- **When it uses it:** when the user asks what else an author has written, or what to read after one of their books.
- **When not:** to look up a specific book. To get its `book_id`, the agent uses `search_books`.
- **Parameters:** `author` (required): a person's full name, never a publisher.
- **Example:** "¿Qué más ha escrito Keri Lake?" → `get_books_by_author(author="Keri Lake")`.
- **Result (abbreviated):**

```json
{"source":"Hardcover","author":"Keri Lake",
 "books":[{"title":"Anathema","year":2024,"series":"The Eating Woods","series_position":1.0,"rating":4.01,"users_count":607},
          {"title":"Nocticadia","year":2023,"series":"Nocticadia","series_position":1.0,"rating":4.09,"users_count":579}]}
```

## Common rules

- **They only call services**, never repositories or APIs. This way they reuse the cache, the data cleaning and the source combination of the REST endpoints.
- **They return compact JSON**, with only the fields useful to the model: no empty fields, URLs, prices or purchase links.
- **They never raise exceptions.** If something fails or there are no results, they return `{"error": "clear message"}`. The messages are the same as those of the endpoints, because both use `app/services/errors.py`, and they never include keys or URLs.
- **The docstring examples do not carry a real `book_id`.** `<book_id from search_books>` is written instead, because the model copies the id from the examples.

## How to add a tool

1. **Logic in a service.** If the tool needs new data, first add the function to the repository and then to the service. The tool contains no business logic.
2. **Define the function** in `app/tools/book_tools.py` with the `@_readora_tool` decorator.
3. **Write the docstring** with what it does, when to use it, when not to and at least one example, without real ids.
4. **Describe each parameter** with `Annotated[type, Field(description=...)]`. Optional ones have a default value.
5. **Return compact JSON** with `_to_json` and `_compact`. If it fails, return `_error_from_exception(exc)`; if there are no results, `_error("...")`.
6. **Add it to `READORA_TOOLS`.**
7. **Review the instructions** in `app/prompts/readora_system.md`, so they do not contradict the docstring.
8. **Tests** in `tests/tools/test_book_tools.py`: add the tool to `EXPECTED_PARAMS` and `TOOL_CALLS`, and test its normal result, no results and an API failure.
9. **Check the real data** with `python -m scripts.try_tools`.
