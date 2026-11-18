from typing import Any

from pydantic import BaseModel, ConfigDict, Field

MAX_MESSAGE_CHARS = 1000


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(
        min_length=1,
        max_length=MAX_MESSAGE_CHARS,
        description="Pregunta o mensaje del usuario sobre libros.",
    )
    session_id: str | None = Field(
        default=None,
        description="session_id de la respuesta anterior para seguir la misma conversación. "
                    "Sin él, o si ha caducado, se empieza una conversación nueva.",
    )


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


class ToolResult(ToolCall):
    result: str | None = Field(default=None, description="Texto JSON que devolvió la tool al modelo.")


class ChatBook(BaseModel):
    book_id: str
    title: str | None = None
    author: str | None = None


class TokenUsage(BaseModel):
    input: int | None = None
    output: int | None = None
    total: int | None = None


class ChatResponse(BaseModel):
    session_id: str = Field(description="Envíalo en la siguiente petición para seguir la conversación.")
    answer: str = Field(description="Respuesta del agente.")
    tools: list[ToolCall] = Field(default=[], description="Tools llamadas en este mensaje, en orden.")
    tool_results: list[ToolResult] = Field(
        default=[],
        description="Las mismas llamadas con el texto que devolvió cada tool. Sirve como contexto para evaluar.",
    )
    books: list[ChatBook] = Field(default=[], description="Libros consultados en este mensaje.")
    tokens: TokenUsage | None = None
    content_filtered: bool = Field(
        default=False,
        description="True si el filtro de contenido de Azure bloqueó el mensaje. "
                    "En ese caso el modelo no lo ha recibido.",
    )
