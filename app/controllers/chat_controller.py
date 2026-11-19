from fastapi import HTTPException

from app.schemas.chat import ChatRequest, ChatResponse
from app.services import chat_service


async def ask(payload: ChatRequest) -> ChatResponse:
    try:
        result = await chat_service.ask(payload.message, payload.session_id)
    except chat_service.ChatUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return ChatResponse(**result)
