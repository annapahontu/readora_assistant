"""Chat interactivo con Readora en la terminal (usa el modelo real y gasta tokens).

Todos los mensajes van a la misma sesión, así que el agente recuerda la
conversación y lo que ya consultó con las tools.

Comandos:  /nueva  empieza otra conversación   /salir  termina

Uso, desde la raíz del proyecto:  python -m scripts.chat
"""

import asyncio
import json
import logging

from app.services import chat_service


async def main() -> None:
    print("Readora. Escribe tu pregunta (/nueva para empezar de cero, /salir para terminar).")
    session_id = None
    total = 0
    while True:
        try:
            message = input("\nTú: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not message:
            continue
        if message == "/salir":
            break
        if message == "/nueva":
            if session_id:
                chat_service.reset_session(session_id)
            session_id, total = None, 0
            print("(Conversación nueva)")
            continue

        try:
            result = await chat_service.ask(message, session_id)
        except chat_service.ChatUnavailableError as exc:
            print(f"\n({exc})")
            continue
        session_id = result["session_id"]
        print(f"\nReadora: {result['answer']}")

        tools = ", ".join(f"{t['name']}({json.dumps(t['arguments'], ensure_ascii=False)})"
                          for t in result["tools"]) or "ninguna"
        tokens = (result["tokens"] or {}).get("total") or 0
        total += tokens
        print(f"  [tools: {tools} | tokens: {tokens}, conversación: {total}]")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main())
