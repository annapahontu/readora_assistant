"""Shared test configuration.

- Fake environment variables, without reading the .env.
- No real HTTP requests: respx intercepts all httpx traffic and fails if something is not mocked.
- Empty caches and sessions before each test.
"""

import json
import os
from pathlib import Path

# Before importing the app: fake variables and load_dotenv disabled so the .env is not read.
import dotenv

dotenv.load_dotenv = lambda *args, **kwargs: False

FAKE_ENV = {
    "GOOGLE_BOOKS_API_KEY": "test-google-key",
    "HARDCOVER_TOKEN": "test-hardcover-token",
    "FOUNDRY_ENDPOINT": "https://fake-foundry.test/openai/v1",
    "FOUNDRY_KEY": "test-foundry-key",
    "FOUNDRY_CHAT_DEPLOYMENT": "fake-model",
    "LOG_LEVEL": "INFO",
}
os.environ.update(FAKE_ENV)

import pytest  # noqa: E402
import respx  # noqa: E402

from app.repositories import google_books_repository, hardcover_repository  # noqa: E402
from app.services import chat_service  # noqa: E402

FIXTURES_DIR = Path(__file__).parent / "fixtures"
GOOGLE_URL = google_books_repository.BASE_URL
HARDCOVER_URL = hardcover_repository.BASE_URL


def load_fixture(name: str):
    """Read tests/fixtures/<name> (real responses, trimmed and with keys removed)."""
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def http_mock():
    """Intercept all httpx requests. A request without a mocked route fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Clear caches and sessions and avoid real waits in retries."""
    google_books_repository._details_cache.clear()
    hardcover_repository._book_cache.clear()
    hardcover_repository._reviews_cache.clear()
    chat_service._sessions.clear()
    monkeypatch.setattr(chat_service, "_agent", None)
    monkeypatch.setattr(google_books_repository.time, "sleep", lambda seconds: None)
    yield


class FakeClock:
    """Controllable clock to test TTLCache expiry."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds: float):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()
