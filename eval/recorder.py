"""Recording and replaying of the Google Books and Hardcover calls for the evaluation.

It is only activated when an eval/ script calls `install()`. The application and the tests in
tests/ never import this module, so their behavior does not change.

Modes (`mode` parameter or the READORA_EVAL_HTTP environment variable):
- "record": calls the real APIs and saves each response in eval/recordings/.
- "replay": reads the responses from eval/recordings/ and never calls the APIs. If a
  recording is missing, it raises RecordingMissingError and notes it in `recorder.missing`.

How it works: the repositories call `httpx.get` (Google Books) and `httpx.post` (Hardcover).
`install()` replaces those two functions with others that, only for those two hosts, record or
replay. Any other request (for example, the Foundry model's, which uses its own httpx client)
passes through unchanged.

Synthetic recordings: some cases use hand-modified data (for example, a review with hidden
instructions). They live in eval/recordings/synthetic/<name>/ and are only used if the case
asks for them with `overlays`; they take priority over the real recordings.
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
HARDCOVER_PAUSE = 1.1      # seconds between real calls to Hardcover (limit: 60 per minute)
SECRET_PARAMS = {"key"}    # parameters that are never saved nor part of the key


class RecordingMissingError(Exception):
    """In replay mode there is no recording for a request."""


def _canonical_request(method: str, url: str, params: dict | None, body: dict | None) -> dict:
    """Request without secrets and in a stable format, to save it and compute its key."""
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
    """Readable part of the file name (what was requested)."""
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
        self.used: set[Path] = set()   # recordings read in replay (to delete the leftovers)
        self.recorded = 0
        self.replayed = 0
        self._original_get = httpx.get
        self._original_post = httpx.post
        self._last_hardcover_call = 0.0

    # --- Activation ---------------------------------------------------------------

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

    # --- Replacements for httpx.get / httpx.post ---------------------------------------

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

    # --- Record and replay ----------------------------------------------------------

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
            # Temporary errors: they are not frozen into the recordings.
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
    """Enable recording or replaying. Without `mode`, uses READORA_EVAL_HTTP."""
    mode = mode or os.getenv(ENV_VAR)
    if not mode:
        raise ValueError(f"Indica el modo con el parámetro mode o la variable {ENV_VAR} (record o replay)")
    return Recorder(mode, overlays).install()
