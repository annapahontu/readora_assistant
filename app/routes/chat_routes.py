from fastapi import APIRouter

from app.controllers import chat_controller
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest):
    return await chat_controller.ask(payload)
