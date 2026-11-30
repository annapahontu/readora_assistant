import json
import logging
import threading
import uuid

from agent_framework.exceptions import AgentFrameworkException, ChatClientContentFilterException
from cachetools import TTLCache

from app.agents.readora_agent import AgentConfigError, create_agent

BOOK_TOOLS = {"get_book_details", "get_reviews"}
FILTERED_ANSWER = (
    "Lo siento, no puedo ayudarte con eso. Soy Readora, un asistente de lectura: "
    "si quieres, pregúntame por un libro, su sinopsis, su extensión o lo que opinan los lectores."
)
UNAVAILABLE_MESSAGE = "El chat no está disponible temporalmente, prueba en unos segundos"
SESSION_TTL = 2 * 60 * 60     # a conversation with no activity for 2 h is forgotten
MAX_SESSIONS = 500

logger = logging.getLogger(__name__)


class ChatUnavailableError(Exception):
    """The agent cannot answer (missing configuration or Foundry fails). The message is safe for the user."""


_agent = None
_sessions = TTLCache(maxsize=MAX_SESSIONS, ttl=SESSION_TTL)
_sessions_lock = threading.Lock()


def _get_agent():
    global _agent
    if _agent is None:
        _agent = create_agent()
    return _agent


def _get_session(session_id: str | None):
    """Return the stored session or create a new one if it does not exist or has expired."""
    with _sessions_lock:
        session = _sessions.get(session_id) if session_id else None
        if session is None:
            session = _get_agent().create_session(session_id=uuid.uuid4().hex)
            logger.debug("Nueva sesión de chat %s", session.session_id)
        _sessions[session.session_id] = session   # renews the expiry
    return session


def reset_session(session_id: str) -> None:
    """Forget a conversation."""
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
    """Return the tools called, in order, and each one's result by call_id."""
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
    """Books for which the agent requested details or reviews, with title and author if known."""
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
    """Send a message to the agent within a conversation.

    session_id: the one returned by the previous call to continue the same conversation,
    or None to start a new one. If it does not exist or has expired, a new one is started.
    Returns session_id, answer, tools (only for this message, in order and with arguments),
    tool_results (the same plus the text each tool returned, useful for evaluation),
    books (book_id, title, author), tokens and content_filtered.

    If the Azure content filter blocks the message, no exception is raised: a friendly
    answer is returned with content_filtered=True (the message never reached the model).
    If the configuration is missing or Foundry does not respond, ChatUnavailableError is raised.
    """
    try:
        session = _get_session(session_id)
    except AgentConfigError as exc:
        logger.error("El agente no está configurado: revisa FOUNDRY_ENDPOINT, FOUNDRY_KEY y FOUNDRY_CHAT_DEPLOYMENT")
        raise ChatUnavailableError(UNAVAILABLE_MESSAGE) from exc

    try:
        response = await _get_agent().run(message, session=session)
    except ChatClientContentFilterException:
        # The user's text is not logged, only that it was blocked.
        logger.warning("Mensaje bloqueado por el filtro de contenido de Azure (sesión %s)", session.session_id)
        return {
            "session_id": session.session_id,
            "answer": FILTERED_ANSWER,
            "tools": [],
            "tool_results": [],
            "books": [],
            "tokens": None,
            "content_filtered": True,
        }
    except AgentFrameworkException as exc:
        # Only the error type: the framework message may carry request data.
        logger.warning("Foundry no ha podido responder (%s, sesión %s)", type(exc).__name__, session.session_id)
        raise ChatUnavailableError(UNAVAILABLE_MESSAGE) from exc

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
        "tool_results": [
            {"name": c["name"], "arguments": c["arguments"], "result": results.get(c["call_id"])}
            for c in calls
        ],
        "books": _consulted_books(calls, results),
        "tokens": tokens,
        "content_filtered": False,
    }
