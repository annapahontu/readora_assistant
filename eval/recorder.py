"""Grabación y reproducción de las llamadas a Google Books y Hardcover para la evaluación.

Solo se activa cuando un script de eval/ llama a `install()`. La aplicación y las pruebas
de tests/ nunca importan este módulo, así que su comportamiento no cambia.

Modos (parámetro `mode` o variable de entorno READORA_EVAL_HTTP):
- "record": llama a las APIs reales y guarda cada respuesta en eval/recordings/.
- "replay": lee las respuestas de eval/recordings/ y nunca llama a las APIs. Si falta una
  grabación, lanza RecordingMissingError y la anota en `recorder.missing`.

Cómo funciona: los repositories llaman a `httpx.get` (Google Books) y `httpx.post` (Hardcover).
`install()` sustituye esas dos funciones por otras que, solo para esos dos hosts, graban o
reproducen. Cualquier otra petición (por ejemplo, la del modelo de Foundry, que usa un cliente
httpx propio) pasa sin cambios.

Grabaciones sintéticas: algunos casos usan datos modificados a mano (por ejemplo, una review
con instrucciones escondidas). Están en eval/recordings/synthetic/<nombre>/ y solo se usan si el
caso las pide con `overlays`; tienen prioridad sobre las grabaciones reales.
"""

import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

RECORDINGS_DIR = Path(__file__).parent / "recordings"
SYNTHETIC_DIR = RECORDINGS_DIR / "synthetic"
ENV_VAR = "READORA_EVAL_HTTP"

SOURCES = {
    "www.googleapis.com": "google_books",
    "api.hardcover.app": "hardcover",
}
HARDCOVER_PAUSE = 1.1      # segundos entre llamadas reales a Hardcover (límite: 60 por minuto)
SECRET_PARAMS = {"key"}    # parámetros que nunca se guardan ni forman parte de la clave


class RecordingMissingError(Exception):
    """En modo replay no hay grabación para una petición."""


def _canonical_request(method: str, url: str, params: dict | None, body: dict | None) -> dict:
    """Petición sin secretos y en un formato estable, para guardarla y calcular su clave."""
    split = urlsplit(url)
    clean_params = {k: str(v) for k, v in sorted((params or {}).items()) if k not in SECRET_PARAMS}
    request = {"method": method, "url": f"{split.scheme}://{split.netloc}{split.path}"}
    if clean_params:
        request["params"] = clean_params
    if body is not None:
        request["body"] = {
            "query": re.sub(r"\s+", " ", body.get("query", "")).strip(),
            "variables": dict(sorted((body.get("variables") or {}).items())),
        }
    return request


def _key(request: dict) -> str:
    return hashlib.sha1(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _slug(request: dict) -> str:
    """Parte legible del nombre del archivo (qué se pidió)."""
    if "body" in request:
        variables = request["body"]["variables"]
        text = str(variables.get("query") or f"reviews-{variables.get('bookId')}")
    else:
        text = request.get("params", {}).get("q") or request["url"].rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:50].strip("-") or "peticion"


class Recorder:
    def __init__(self, mode: str, overlays: list[str] | None = None):
        if mode not in ("record", "replay"):
            raise ValueError("mode debe ser 'record' o 'replay'")
        self.mode = mode
        self.overlays = list(overlays or [])
        self.missing: list[dict] = []
        self.skipped: list[dict] = []
        self.used: set[Path] = set()   # grabaciones leídas en replay (para borrar las que sobran)
        self.recorded = 0
        self.replayed = 0
        self._original_get = httpx.get
        self._original_post = httpx.post
        self._last_hardcover_call = 0.0

    # --- Activación ---------------------------------------------------------------

    def install(self) -> "Recorder":
        httpx.get = self._get
        httpx.post = self._post
        return self

    def uninstall(self) -> None:
        httpx.get = self._original_get
        httpx.post = self._original_post

    def __enter__(self):
        return self.install()

    def __exit__(self, *exc):
        self.uninstall()

    # --- Sustitutos de httpx.get / httpx.post ---------------------------------------

    def _get(self, url, *, params=None, **kwargs):
        source = SOURCES.get(urlsplit(str(url)).netloc)
        if source is None:
            return self._original_get(url, params=params, **kwargs)
        request = _canonical_request("GET", str(url), params, None)
        return self._handle(source, request, lambda: self._original_get(url, params=params, **kwargs))

    def _post(self, url, *, json=None, **kwargs):
        source = SOURCES.get(urlsplit(str(url)).netloc)
        if source is None:
            return self._original_post(url, json=json, **kwargs)
        request = _canonical_request("POST", str(url), None, json)
        return self._handle(source, request, lambda: self._call_hardcover(url, json, kwargs))

    def _call_hardcover(self, url, body, kwargs):
        wait = HARDCOVER_PAUSE - (time.monotonic() - self._last_hardcover_call)
        if wait > 0:
            time.sleep(wait)
        self._last_hardcover_call = time.monotonic()
        return self._original_post(url, json=body, **kwargs)

    # --- Grabar y reproducir ----------------------------------------------------------

    def _handle(self, source: str, request: dict, real_call):
        key = _key(request)
        if self.mode == "replay":
            return self._replay(source, request, key)
        response = real_call()
        self._save(source, request, key, response)
        return response

    def _find(self, source: str, key: str) -> Path | None:
        for overlay in self.overlays:
            matches = list((SYNTHETIC_DIR / overlay).glob(f"*_{key}.json"))
            if matches:
                return matches[0]
        matches = list((RECORDINGS_DIR / source).glob(f"*_{key}.json"))
        return matches[0] if matches else None

    def _replay(self, source: str, request: dict, key: str) -> httpx.Response:
        path = self._find(source, key)
        if path is None:
            self.missing.append(request)
            raise RecordingMissingError(
                f"Falta la grabación {source}/*_{key}.json para {request['method']} {request['url']} "
                f"{request.get('params') or request.get('body', {}).get('variables')}. "
                "Ejecuta 'python -m eval.record' para grabarla."
            )
        self.replayed += 1
        self.used.add(path.resolve())
        saved = json.loads(path.read_text(encoding="utf-8"))["response"]
        fake_request = httpx.Request(request["method"], request["url"], params=request.get("params"))
        if "json" in saved:
            return httpx.Response(saved["status"], json=saved["json"], request=fake_request)
        return httpx.Response(saved["status"], text=saved.get("text", ""), request=fake_request)

    def _save(self, source: str, request: dict, key: str, response: httpx.Response) -> None:
        if response.status_code == 429 or response.status_code >= 500:
            # Errores temporales: no se congelan en las grabaciones.
            self.skipped.append({**request, "status": response.status_code})
            return
        try:
            saved_response = {"status": response.status_code, "json": response.json()}
        except ValueError:
            saved_response = {"status": response.status_code, "text": response.text}
        data = {"request": request, "response": saved_response}
        text = json.dumps(data, ensure_ascii=False, indent=1)
        secret = os.getenv("GOOGLE_BOOKS_API_KEY")
        if secret and secret in text:
            raise RuntimeError("La grabación contiene la clave de Google Books; no se guarda.")
        folder = RECORDINGS_DIR / source
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{_slug(request)}_{key}.json").write_text(text + "\n", encoding="utf-8")
        self.recorded += 1


def install(mode: str | None = None, overlays: list[str] | None = None) -> Recorder:
    """Activa la grabación o la reproducción. Sin `mode`, usa READORA_EVAL_HTTP."""
    mode = mode or os.getenv(ENV_VAR)
    if not mode:
        raise ValueError(f"Indica el modo con el parámetro mode o la variable {ENV_VAR} (record o replay)")
    return Recorder(mode, overlays).install()
