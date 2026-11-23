"""Spike: comprobar que Microsoft Agent Framework funciona con nuestro modelo de Foundry.

Prueba aislada, no forma parte de la app. Crea un agente con tres tools
(una de juguete, search_books y get_book_details de book_tools) y le hace tres preguntas.

Uso, desde la raíz del proyecto:  python -m scripts.spike_agent
"""

import asyncio
import os
from typing import Annotated

from agent_framework import Agent, tool
from agent_framework.openai import OpenAIChatCompletionClient
from dotenv import load_dotenv
from pydantic import Field

from app.tools.book_tools import get_book_details, search_books

QUESTIONS = [
    "¿Cuántas páginas tiene Anathema?",          # debería usar get_page_count
    "Hola, ¿qué tal?",                           # no debería usar ninguna tool
    "Dame la ficha de Anathema de Keri Lake",
]


@tool
def get_page_count(
    title: Annotated[str, Field(description="Título del libro. Ejemplo: 'Anathema'.")],
) -> str:
    """Devuelve el número de páginas de un libro a partir de su título.
    Úsala cuando el usuario pregunte cuántas páginas tiene un libro.
    Ejemplo: get_page_count(title='Anathema')."""
    return "599" if title.strip().lower() == "anathema" else "Desconocido"


def _create_agent() -> Agent:
    load_dotenv()
    endpoint = os.getenv("FOUNDRY_ENDPOINT")
    key = os.getenv("FOUNDRY_KEY")
    deployment = os.getenv("FOUNDRY_CHAT_DEPLOYMENT")
    missing = [name for name, value in [
        ("FOUNDRY_ENDPOINT", endpoint), ("FOUNDRY_KEY", key), ("FOUNDRY_CHAT_DEPLOYMENT", deployment)
    ] if not value]
    if missing:
        raise SystemExit(f"Faltan variables en el .env: {', '.join(missing)}")

    # El endpoint es el v1 de Azure OpenAI (…openai.azure.com/openai/v1), compatible con el cliente de OpenAI.
    client = OpenAIChatCompletionClient(model=deployment, api_key=key, base_url=endpoint)
    return Agent(
        client=client,
        name="ReadoraSpike",
        instructions="Eres un asistente de lectura. Responde en español y de forma breve. "
                     "Usa las tools solo cuando las necesites.",
        tools=[get_page_count, search_books, get_book_details],
    )


def _tool_calls(response) -> list[str]:
    calls = []
    for message in response.messages:
        for content in message.contents:
            if content.type == "function_call":
                calls.append(f"{content.name}({content.arguments})")
    return calls


async def main() -> None:
    agent = _create_agent()
    for question in QUESTIONS:
        print(f"\n=== {question}")
        response = await agent.run(question)  # cada pregunta va sola, sin historial
        print("Respuesta:", response.text)
        calls = _tool_calls(response)
        print("Tools llamadas:", ", ".join(calls) if calls else "ninguna")
        usage = getattr(response, "usage_details", None)
        if usage:
            print(f"Tokens: entrada={usage.get('input_token_count')}, "
                  f"salida={usage.get('output_token_count')}, total={usage.get('total_token_count')}")
        else:
            print("Tokens: el framework no los ha devuelto")


if __name__ == "__main__":
    asyncio.run(main())
