# Chat interface

The interface is a chat page built with NiceGUI, mounted inside the same FastAPI application at `/chat-ui/`.

## Files

| File | Responsibility |
| --- | --- |
| `app/frontend/chat_page.py` | The page and `mount_frontend(app)`, which mounts NiceGUI at `/chat-ui`. |
| `app/frontend/chat_panel.py` | `ChatPanel`: header, messages, sending, retry and new conversation. |
| `app/frontend/theme.py` | CSS with the palette, light/dark mode, fonts and theme button. |

`mount_frontend` is called at the end of `app/main.py`, so it does not cover `/`, `/docs` or the endpoints.

## How it works

The interface calls `chat_service.ask(message, session_id)` in the same process, without HTTP or `POST /chat` (see [architecture](arquitectura.md)).

- Each tab creates its own `ChatPanel`, with its own `session_id` and messages.
- `ask` is asynchronous: while waiting it does not block the event loop, and the controls are disabled so two messages are not sent at once.
- The message is 1 to 1000 characters, the same as `POST /chat`.
- "Nueva conversación" ("New conversation") calls `chat_service.reset_session` and returns to the welcome screen.

## What it shows

- A welcome screen with clickable suggestions, which disappears when the first message is sent.
- User and Readora bubbles. The answer is shown as sanitized Markdown.
- A "escribiendo…" ("typing…") bubble while waiting.
- If it fails, an error message with a **Reintentar** (Retry) button. With `ChatUnavailableError` its message is shown (it is already safe); with any other error it is logged and a generic text is shown.

## Theme and accessibility

- The colors are only in CSS variables (`theme.py`): the light mode "Té y rosas" ("Tea and roses") and the dark mode "Biblioteca nocturna" ("Night library").
- With no saved preference, the system decides the mode. The choice is stored in `app.storage.user`, with a cookie signed with `STORAGE_SECRET`.
- The message area has `role=log` and `aria-live=polite`, so screen readers announce the answers.

## Configuration

`STORAGE_SECRET` is optional. If missing, one is generated at startup and the mode preference is forgotten on restart. On Azure it should be set in the App Service configuration.

## Limitations

- Conversations are in the server's memory: they are lost on restart and not shared between instances.
- Fonts are loaded from Google Fonts.
- There is no login: anyone with the URL can use the chat, and each message spends model tokens.
