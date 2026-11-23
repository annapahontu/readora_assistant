"""Prueba el agente de Readora con el modelo real (gasta tokens de Foundry).

Hace cada pregunta por separado y después una conversación de dos mensajes
en la misma sesión. Imprime la respuesta, las tools llamadas y los tokens.

Uso, desde la raíz del proyecto:  python -m scripts.try_agent
"""

import asyncio
import json
import logging

from app.services import chat_service

QUESTIONS = [
    "¿Me pegaría Anathema de Keri Lake si me gusta el romance?",
    "¿Anathema de Keri Lake es muy largo?",
    "¿Qué tropes tiene Anathema de Keri Lake?",
    "¿Qué dicen los lectores de Anathema de Keri Lake?",
    "¿Qué más ha escrito Keri Lake?",
    "¿Cuántas páginas tiene Zxqwerty de Fulano Inventado?",
    "Recomiéndame un libro de fantasía",
]

CONVERSATION = [
    "¿Qué tal está Anathema de Keri Lake?",
    "¿Y tiene avisos de contenido?",
]


def show(question: str, result: dict) -> None:
    print(f"\n=== {question}")
    print(result["answer"])
    print("\nTools:")
    for i, call in enumerate(result["tools"], 1):
        print(f"  {i}. {call['name']}({json.dumps(call['arguments'], ensure_ascii=False)})")
    if not result["tools"]:
        print("  ninguna")
    if result["books"]:
        print("Libros consultados:", ", ".join(f"{b['title']} ({b['book_id']})" for b in result["books"]))
    tokens = result["tokens"]
    print("Tokens:", f"{tokens['input']} entrada / {tokens['output']} salida / {tokens['total']} total"
          if tokens else "no disponibles")


async def main() -> None:
    total = 0
    for question in QUESTIONS:
        result = await chat_service.ask(question)
        show(question, result)
        total += (result["tokens"] or {}).get("total") or 0

    print("\n\n##### Conversación con historial")
    history: list[dict] = []
    for question in CONVERSATION:
        result = await chat_service.ask(question, history)
        show(question, result)
        total += (result["tokens"] or {}).get("total") or 0
        history += [{"role": "user", "content": question},
                    {"role": "assistant", "content": result["answer"]}]

    print(f"\nTokens totales de la ejecución: {total}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main())
