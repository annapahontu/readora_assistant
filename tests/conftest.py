"""Configuración común de las pruebas.

- Variables de entorno falsas, sin leer el .env.
- Ninguna petición HTTP real: respx intercepta todo httpx y falla si algo no está simulado.
- Cachés y sesiones vacías antes de cada prueba.
"""

import json
import os
from pathlib import Path

# Antes de importar la app: variables falsas y load_dotenv desactivado para no leer el .env.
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
    """Lee tests/fixtures/<name> (respuestas reales recortadas y sin claves)."""
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def http_mock():
    """Intercepta todas las peticiones httpx. Una petición sin ruta simulada hace fallar la prueba."""
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Vacía cachés y sesiones y evita esperas reales en los reintentos."""
    google_books_repository._details_cache.clear()
    hardcover_repository._book_cache.clear()
    hardcover_repository._reviews_cache.clear()
    chat_service._sessions.clear()
    monkeypatch.setattr(chat_service, "_agent", None)
    monkeypatch.setattr(google_books_repository.time, "sleep", lambda seconds: None)
    yield


class FakeClock:
    """Reloj controlable para probar la caducidad de los TTLCache."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds: float):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()
