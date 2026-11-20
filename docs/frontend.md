# Interfaz de chat

La interfaz es una página de chat hecha con NiceGUI, montada dentro de la misma aplicación FastAPI en `/chat-ui/`.

## Archivos

| Archivo | Responsabilidad |
| --- | --- |
| `app/frontend/chat_page.py` | La página y `mount_frontend(app)`, que monta NiceGUI en `/chat-ui`. |
| `app/frontend/chat_panel.py` | `ChatPanel`: cabecera, mensajes, envío, reintento y nueva conversación. |
| `app/frontend/theme.py` | CSS con la paleta, modo claro/oscuro, fuentes y botón de tema. |

`mount_frontend` se llama al final de `app/main.py`, así que no tapa `/`, `/docs` ni los endpoints.

## Cómo funciona

La interfaz llama a `chat_service.ask(message, session_id)` en el mismo proceso, sin HTTP ni `POST /chat` (ver [arquitectura](arquitectura.md)).

- Cada pestaña crea su propio `ChatPanel`, con su `session_id` y sus mensajes.
- `ask` es asíncrono: mientras espera no se bloquea el event loop, y los controles se desactivan para no enviar dos mensajes a la vez.
- El mensaje tiene de 1 a 1000 caracteres, igual que `POST /chat`.
- "Nueva conversación" llama a `chat_service.reset_session` y vuelve a la bienvenida.

## Qué muestra

- Pantalla de bienvenida con sugerencias clicables, que desaparece al enviar el primer mensaje.
- Burbujas del usuario y de Readora. La respuesta se muestra como Markdown saneado.
- Una burbuja "escribiendo…" mientras se espera.
- Si falla, un mensaje de error con botón **Reintentar**. Con `ChatUnavailableError` se muestra su mensaje (ya es seguro); con cualquier otro error se registra en el log y se muestra un texto genérico.

## Tema y accesibilidad

- Los colores están solo en variables CSS (`theme.py`): modo claro "Té y rosas" y oscuro "Biblioteca nocturna".
- Sin preferencia guardada, el modo lo decide el sistema. La elección se guarda en `app.storage.user`, con una cookie firmada con `STORAGE_SECRET`.
- La zona de mensajes tiene `role=log` y `aria-live=polite`, para que los lectores de pantalla anuncien las respuestas.

## Configuración

`STORAGE_SECRET` es opcional. Si falta, se genera uno al arrancar y la preferencia de modo se olvida al reiniciar. En Azure conviene fijarlo en la configuración de App Service.

## Limitaciones

- Las conversaciones están en la memoria del servidor: se pierden al reiniciar y no se comparten entre instancias.
- Las fuentes se cargan desde Google Fonts.
- No hay login: cualquiera con la URL puede usar el chat, y cada mensaje gasta tokens del modelo.
