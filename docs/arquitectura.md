# Architecture

Readora is a FastAPI application written in Python 3.12. It has three entry points:

- **Book REST endpoints** (`/books/...`): search, full record and reviews.
- **Chat**: `POST /chat`, which uses a Microsoft Agent Framework agent with the Azure AI Foundry `gpt-4.1-mini` model and queries book data through tools.
- **Chat interface** (`/chat-ui/`): a NiceGUI page mounted in the same app. It calls `chat_service.ask` in the same process. See [interface](frontend.md).

## Diagram

```mermaid
flowchart LR
    U[User] --> API[FastAPI]
    U -- "/chat-ui/" --> UI[frontend<br/>NiceGUI]
    API --> R1[routes] --> C[controllers] --> S[services]
    API -- "POST /chat" --> CC[chat_controller] --> CS[chat_service.ask]
    UI --> CS
    CS --> AG[Agent<br/>Microsoft Agent Framework]
    AG <--> LLM[Azure AI Foundry<br/>gpt-4.1-mini]
    AG --> T[tools<br/>book_tools.py]
    T --> S
    S --> REP[repositories]
    REP --> GB[Google Books API]
    REP --> HC[Hardcover API]
```

## Layers

| Layer | Folder | Responsibility |
| --- | --- | --- |
| routes | `app/routes/` | Declare the endpoints: the path and the parameters. |
| controllers | `app/controllers/` | Validate the request and translate errors into `HTTPException`. |
| services | `app/services/` | Business logic. `book_service` combines Google Books and Hardcover. `chat_service` is the only gateway to the agent. `errors` classifies API errors into safe messages. |
| repositories | `app/repositories/` | The only layer that talks to the data APIs. They return dictionaries and manage the cache. |
| schemas | `app/schemas/` | Pydantic input and output models. |
| core | `app/core/` | Configuration read from environment variables. |
| tools | `app/tools/` | Functions the agent can call. They only call services. See [tools](tools.md). |
| agents | `app/agents/` | Agent construction: model client, instructions, tools and options. See [agent](agente.md). |
| prompts | `app/prompts/` | The agent's instructions in Markdown. |
| frontend | `app/frontend/` | NiceGUI chat interface. It only calls `chat_service.ask`. See [interface](frontend.md). |

The REST endpoints always follow the order **routes → controllers → services → repositories**. No route or controller calls an external API directly.

The agent connects to the Foundry model from `app/agents/readora_agent.py`, not from a repository, because the framework manages the conversation with the model and the execution of the tools (see [decision 7](decisiones.md#7-connecting-to-foundry-with-openaichatcompletionclient-and-a-key)).

## Chat: `chat_service.ask`

`app/services/chat_service.py` is the only entry point to the agent. The endpoints, the scripts and the evaluation call only:

```python
await chat_service.ask(message, session_id)
```

Nothing outside `chat_service` imports Microsoft Agent Framework or the agent. If the framework or the model changes, only `app/agents/` and `chat_service` change. The endpoints, the interface, the scripts and the evaluation call only `ask`.

`ask` returns a dictionary with `session_id`, `answer`, `tools`, `tool_results`, `books`, `tokens` and `content_filtered`. If the Azure content filter blocks the message, `answer` is a fixed reply and the model is not called. If Foundry does not respond or its configuration is missing, it raises `ChatUnavailableError`, and `POST /chat` responds 503.

`POST /chat` returns those same fields in a `ChatResponse` (`app/schemas/chat.py`).

## Walkthrough of a question

Example: "¿Qué tal está Anathema de Keri Lake?"

1. `chat_service.ask` retrieves the conversation session or creates a new one.
2. The agent sends the model the instructions, the session history, the message and the schema of the four tools.
3. The model decides what it needs. Since it does not have the `book_id`, it asks for `search_books(title="Anathema", author="Keri Lake")`.
4. The tool calls `book_service.search_by_title_author`, which calls the Google Books repository (or uses the cache).
5. The tool returns a compact JSON and the model continues.
6. With the `book_id`, the model asks for `get_book_details`, which combines Google Books with Hardcover.
7. The model writes the answer. There are at most 5 tool rounds per message.
8. `chat_service.ask` logs the tools and tokens, and returns the result.

## Conversation sessions

Each conversation is a Microsoft Agent Framework `AgentSession`. It stores all the messages, including tool calls and their results, so in later messages the agent does not look the book up again.

- To continue a conversation, send the `session_id` from the previous response.
- `chat_service.reset_session(session_id)` forgets a conversation.
- Sessions are stored in memory, in a `TTLCache`: they are forgotten after 2 hours without activity, and at most 500 are kept.

Limitations: sessions are lost when the server restarts, they are not shared between instances, and each message sends the whole conversation to the model, so tokens grow with its length.

## API cache

The repositories keep successful responses in memory (`TTLCache`):

| Data | Duration |
| --- | --- |
| Google Books record | 24 h |
| Hardcover book and an author's books | 1 h |
| Hardcover reviews | 1 h |

Google Books searches are not cached. Errors are not stored, but a Hardcover "not found" is. The cache returns copies, so modifying a result does not alter what is stored. It is emptied when the server restarts.

## Extensions

Out of the current scope: book identification from a cover photo, recommendations with RAG (embeddings and Azure AI Search), book ingestion for the index, and reader memory across conversations.
