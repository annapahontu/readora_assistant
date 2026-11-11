"""Chat con el agente de Readora.

ask() es la ÚNICA puerta de entrada al agente: el resto de la aplicación
no debe importar Agent Framework directamente.

Cada conversación tiene una sesión del framework (AgentSession) que guarda en
memoria todos los mensajes, incluidas las llamadas a tools y sus resultados.
Así, en los mensajes siguientes el agente reutiliza lo que ya consultó en vez
de volver a buscarlo.
"""

import json
import logging
import threading
import uuid

from cachetools import TTLCache

from app.agents.readora_agent import create_agent

BOOK_TOOLS = {"get_book_details", "get_reviews"}
SESSION_TTL = 2 * 60 * 60     # una conversación sin actividad durante 2 h se olvida
MAX_SESSIONS = 500

logger = logging.getLogger(__name__)

_agent = None
_sessions = TTLCache(maxsize=MAX_SESSIONS, ttl=SESSION_TTL)
_sessions_lock = threading.Lock()


def _get_agent():
    global _agent
    if _agent is None:
        _agent = create_agent()
    return _agent


def _get_session(session_id: str | None):
    """Devuelve la sesión guardada o crea una nueva si no existe o ha caducado."""
    with _sessions_lock:
        session = _sessions.get(session_id) if session_id else None
        if session is None:
            session = _get_agent().create_session(session_id=uuid.uuid4().hex)
            logger.debug("Nueva sesión de chat %s", session.session_id)
        _sessions[session.session_id] = session   # renueva la caducidad
    return session


def reset_session(session_id: str) -> None:
    """Olvida una conversación."""
    with _sessions_lock:
        _sessions.pop(session_id, None)


def _parse_json(value) -> dict:
    if isinstance(value, dict):
        return value
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _tool_activity(response) -> tuple[list[dict], dict[str, str]]:
    """Devuelve las tools llamadas en orden y el resultado de cada una por call_id."""
    calls, results = [], {}
    for msg in response.messages:
        for content in msg.contents:
            if content.type == "function_call":
                calls.append({
                    "call_id": content.call_id,
                    "name": content.name,
                    "arguments": _parse_json(content.arguments),
                })
            elif content.type == "function_result":
                results[content.call_id] = content.result
    return calls, results


def _consulted_books(calls: list[dict], results: dict) -> list[dict]:
    """Libros sobre los que el agente pidió ficha o reviews, con título y autor si se conocen."""
    known: dict[str, dict] = {}
    for call in calls:
        data = _parse_json(results.get(call["call_id"]))
        if call["name"] == "search_books":
            for item in data.get("results", []):
                known.setdefault(item.get("book_id"), item)
        elif call["name"] == "get_book_details" and data.get("book_id"):
            known[data["book_id"]] = data

    books, seen = [], set()
    for call in calls:
        book_id = call["arguments"].get("book_id")
        if call["name"] not in BOOK_TOOLS or not book_id or book_id in seen:
            continue
        seen.add(book_id)
        info = known.get(book_id, {})
        books.append({
            "book_id": book_id,
            "title": info.get("title"),
            "author": ", ".join(info.get("authors", [])) or None,
        })
    return books


def _tokens(response) -> dict | None:
    usage = response.usage_details
    if not usage:
        return None
    return {
        "input": usage.get("input_token_count"),
        "output": usage.get("output_token_count"),
        "total": usage.get("total_token_count"),
    }


async def ask(message: str, session_id: str | None = None) -> dict:
    """Envía un mensaje al agente dentro de una conversación.

    session_id: el devuelto por la llamada anterior para seguir la misma conversación,
    o None para empezar una nueva. Si no existe o ha caducado, se empieza una nueva.
    Devuelve session_id, answer, tools (solo de este mensaje, en orden y con argumentos),
    books (book_id, title, author) y tokens.
    """
    session = _get_session(session_id)
    response = await _get_agent().run(message, session=session)

    calls, results = _tool_activity(response)
    for call in calls:
        logger.info("Tool llamada por el agente: %s %s", call["name"],
                    json.dumps(call["arguments"], ensure_ascii=False))
    tokens = _tokens(response)
    logger.info("Tokens del agente: %s", tokens["total"] if tokens else "no disponibles")

    return {
        "session_id": session.session_id,
        "answer": response.text,
        "tools": [{"name": c["name"], "arguments": c["arguments"]} for c in calls],
        "books": _consulted_books(calls, results),
        "tokens": tokens,
    }
