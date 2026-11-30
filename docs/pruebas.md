# Tests

The automated tests check that the code in `app/` does what it should without calling any real API or Foundry. They run with pytest and cover 100% of `app/`, counting lines and branches.

## Organization

The tests are in `tests/`, organized by layers like `app/`, with one file per module:

| File | What it covers |
| --- | --- |
| `repositories/test_google_books_repository.py` | Search, record, cleaning of the synopsis HTML, covers with https, retries on 503 with waits of 1 s and 2 s, 404, 429 and 403 errors without retry, and search without a key. |
| `repositories/test_hardcover_repository.py` | Search by ISBN and, if it does not appear, by title and author; choosing the record with the most readers; sending `weights` and `typos`; errors in `errors` and in `search.error` with status 200; no token; reviews (minimum length, duplicates, positive and critical with their limit) and an author's books. |
| `repositories/test_cache.py` | Second call served from cache, errors and failed intermediate steps that are not stored, "not found" that is stored, results that do not modify the cache, expiry and a regression test for `/books/isbn`. |
| `services/test_book_service.py` | Search by ISBN, retry with free text, record combining Google Books and Hardcover, edition without author or synopsis, book without ISBN, Hardcover down or without token, and reviews of books that are not in Hardcover. |
| `controllers/test_book_controller.py` | Translation of each error to 400, 404, 502 or 503 with its message, that unexpected errors are not translated, and that no message contains keys, tokens or URLs. |
| `services/test_errors.py` | Classification of each type of API error (type and message) and that the messages carry no keys or URLs. The controllers and the tools use it, so they say the same thing. |
| `api/test_api_books.py` | Book endpoints with FastAPI's `TestClient`: codes, shape of the responses, parameter validation and that `/books/search` and `/books/isbn/{isbn}` do not clash with `/books/{book_id}`. |
| `api/test_api_chat.py` | `POST /chat` with the simulated agent: that the response has all the fields the evaluation needs, sessions, message validation (empty, with spaces or over 1000 characters), content filter and the 503s when Foundry fails or configuration is missing. |
| `tools/test_book_tools.py` | Schema of each tool (name, description, parameters), its JSON for the model (without URLs or prices, trimmed reviews, warnings only if requested) and that it never raises exceptions on any failure. |
| `agents/test_chat_service.py` | Agent construction (tools, instructions, temperature, token and round limits), `chat_service.ask` (answer, tools, books, tokens and log), sessions and their expiry. |
| `eval/` (`tests/eval/`) | The evaluation runner with a simulated `chat_service.ask`, and the DeepEval metrics (deterministic ones and the judge with a simulated client). They do not spend tokens. |

## How the APIs and Foundry are simulated

**`tests/conftest.py`** sets up the environment for all the tests:

- It defines **fake environment variables** and disables loading the `.env` before importing the application. No test uses real keys.
- It enables **respx** for all the tests. respx intercepts all httpx requests. Each test says what each URL should respond, and any request that is not simulated makes the test fail. This makes it impossible to call a real API by accident.
- It **empties the caches and the sessions** before each test, so none depends on what the previous one left behind.
- It disables the wait between retries and provides a **fake clock** (`clock`) to test the expiry of the `TTLCache`s without waiting hours.

**`tests/fixtures/`** contains real Google Books and Hardcover responses for *Anathema* by Keri Lake, trimmed and without keys. They are loaded with `load_fixture("name.json")` and respx returns them as if they came from the API. They include real odd cases:

- the Spanish edition of *El caballero y la polilla*, without author or synopsis;
- three *Anathema* records in Hardcover with 613, 1 and 0 readers;
- reviews of 3, 4 and 10 characters and a repeated one;
- the book *Nightshade* duplicated among Keri Lake's books;
- the two kinds of error that Hardcover returns with status 200.

**Foundry is never called.** The agent tests build it with a fake-data client, which does not connect to anything, and test `chat_service.ask` with a simulated agent that returns a prepared answer with tool calls. This checks all of Readora's code around the model without spending tokens.

## Commands

From the project root, with the virtual environment activated. pytest, pytest-cov and respx are in `requirements.txt`.

```powershell
python -m pytest                                   # all
python -m pytest -v                                # with the name of each test
python -m pytest tests/repositories                # one folder
python -m pytest tests/repositories/test_cache.py  # one file
python -m pytest -k cache                          # those containing "cache" in the name
```

The pytest and coverage configuration is in `pyproject.toml`.

## Coverage

```powershell
python -m pytest --cov --cov-report=term-missing   # terminal table with the uncovered lines
python -m pytest --cov --cov-report=html           # browsable report
start htmlcov\index.html
```

Current coverage is 100% of `app/`. If a change lowers it, the `Missing` column shows which lines or branches are left untested. The `.coverage` files and `htmlcov/` are not committed to the repository.

## Automated tests and LLM evaluation

These tests check **our code**: that the APIs are queried correctly, that the data is combined and cleaned, that errors are translated, that the tools return the right thing and that the agent is built with its configuration. They are fast, free and deterministic.

They do not check the quality of the model's answers: whether it picks the right tool, whether it follows the instructions or whether it answers well. That depends on the real model and is measured by the evaluation in `eval/` (see [eval/README.md](../eval/README.md)).
