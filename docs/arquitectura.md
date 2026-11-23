# Arquitectura

Readora es una aplicación FastAPI escrita en Python 3.12. Tiene tres entradas:

- **Endpoints REST de libros** (`/books/...`): búsqueda, ficha completa y reviews.
- **Chat**: `POST /chat`, que usa un agente de Microsoft Agent Framework con el modelo `gpt-4.1-mini` de Azure AI Foundry y consulta los datos de libros mediante tools.
- **Interfaz de chat** (`/chat-ui/`): una página de NiceGUI montada en la misma app. Llama a `chat_service.ask` en el mismo proceso. Ver [interfaz](frontend.md).

## Diagrama

```mermaid
flowchart LR
    U[Usuario] --> API[FastAPI]
    U -- "/chat-ui/" --> UI[frontend<br/>NiceGUI]
    API --> R1[routes] --> C[controllers] --> S[services]
    API -- "POST /chat" --> CC[chat_controller] --> CS[chat_service.ask]
    UI --> CS
    CS --> AG[Agente<br/>Microsoft Agent Framework]
    AG <--> LLM[Azure AI Foundry<br/>gpt-4.1-mini]
    AG --> T[tools<br/>book_tools.py]
    T --> S
    S --> REP[repositories]
    REP --> GB[Google Books API]
    REP --> HC[Hardcover API]
```

## Capas

| Capa | Carpeta | Responsabilidad |
| --- | --- | --- |
| routes | `app/routes/` | Declaran los endpoints: la ruta y los parámetros. |
| controllers | `app/controllers/` | Validan la petición y traducen los errores a `HTTPException`. |
| services | `app/services/` | Lógica de negocio. `book_service` combina Google Books y Hardcover. `chat_service` es la única puerta al agente. `errors` clasifica los errores de las APIs en mensajes seguros. |
| repositories | `app/repositories/` | La única capa que habla con las APIs de datos. Devuelven diccionarios y gestionan la caché. |
| schemas | `app/schemas/` | Modelos Pydantic de entrada y salida. |
| core | `app/core/` | Configuración leída de variables de entorno. |
| tools | `app/tools/` | Funciones que el agente puede llamar. Solo llaman a services. Ver [tools](tools.md). |
| agents | `app/agents/` | Construcción del agente: cliente del modelo, instrucciones, tools y opciones. Ver [agente](agente.md). |
| prompts | `app/prompts/` | Instrucciones del agente en Markdown. |
| frontend | `app/frontend/` | Interfaz NiceGUI del chat. Solo llama a `chat_service.ask`. Ver [interfaz](frontend.md). |

Los endpoints REST siguen siempre el orden **routes → controllers → services → repositories**. Ninguna route ni controller llama directamente a una API externa.

El agente se conecta al modelo de Foundry desde `app/agents/readora_agent.py`, no desde un repository, porque el framework gestiona la conversación con el modelo y la ejecución de las tools (ver [decisión 7](decisiones.md#7-conexión-a-foundry-con-openaichatcompletionclient-y-clave)).

## Chat: `chat_service.ask`

`app/services/chat_service.py` es la única puerta de entrada al agente. Los endpoints, los scripts y la evaluación llaman solo a:

```python
await chat_service.ask(message, session_id)
```

Nadie fuera de `chat_service` importa Microsoft Agent Framework ni el agente. Si cambia el framework o el modelo, solo cambian `app/agents/` y `chat_service`. Los endpoints, la interfaz, los scripts y la evaluación llaman solo a `ask`.

`ask` devuelve un diccionario con `session_id`, `answer`, `tools`, `tool_results`, `books`, `tokens` y `content_filtered`. Si el filtro de contenido de Azure bloquea el mensaje, `answer` es una respuesta fija y no se llama al modelo. Si Foundry no responde o falta su configuración, lanza `ChatUnavailableError`, y `POST /chat` responde 503.

`POST /chat` devuelve esos mismos campos en un `ChatResponse` (`app/schemas/chat.py`).

## Recorrido de una pregunta

Ejemplo: "¿Qué tal está Anathema de Keri Lake?"

1. `chat_service.ask` recupera la sesión de la conversación o crea una nueva.
2. El agente envía al modelo las instrucciones, el historial de la sesión, el mensaje y el esquema de las cuatro tools.
3. El modelo decide qué necesita. Como no tiene el `book_id`, pide `search_books(title="Anathema", author="Keri Lake")`.
4. La tool llama a `book_service.search_by_title_author`, que llama al repository de Google Books (o usa la caché).
5. La tool devuelve un JSON compacto y el modelo continúa.
6. Con el `book_id`, el modelo pide `get_book_details`, que combina Google Books con Hardcover.
7. El modelo redacta la respuesta. Hay como máximo 5 vueltas de tools por mensaje.
8. `chat_service.ask` registra en el log las tools y los tokens, y devuelve el resultado.

## Sesiones de conversación

Cada conversación es una `AgentSession` de Microsoft Agent Framework. Guarda todos los mensajes, incluidas las llamadas a tools y sus resultados, así que en los mensajes siguientes el agente no vuelve a buscar el libro.

- Para seguir una conversación se envía el `session_id` de la respuesta anterior.
- `chat_service.reset_session(session_id)` olvida una conversación.
- Las sesiones se guardan en memoria, en un `TTLCache`: se olvidan tras 2 horas sin actividad, y se guardan como máximo 500.

Limitaciones: las sesiones se pierden al reiniciar el servidor, no se comparten entre instancias y cada mensaje envía toda la conversación al modelo, así que los tokens crecen con su longitud.

## Caché de las APIs

Los repositories guardan en memoria (`TTLCache`) las respuestas correctas:

| Dato | Duración |
| --- | --- |
| Ficha de Google Books | 24 h |
| Libro en Hardcover y libros de un autor | 1 h |
| Reviews de Hardcover | 1 h |

Las búsquedas de Google Books no se cachean. Los errores no se guardan, y un "no encontrado" de Hardcover sí. La caché devuelve copias, así que modificar un resultado no altera lo guardado. Se vacía al reiniciar el servidor.

## Ampliaciones

Fuera del alcance actual: identificación de libros por foto de portada, recomendaciones con RAG (embeddings y Azure AI Search), ingesta de libros para el índice, y memoria del lector entre conversaciones.
