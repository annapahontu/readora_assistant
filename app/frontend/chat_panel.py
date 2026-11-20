"""Conversación de una pestaña: cabecera, mensajes, envío, reintentos y nueva conversación.

Cada pestaña crea su ChatPanel dentro de la función de la página, así que el session_id y los
mensajes no se comparten entre usuarios. La respuesta sale de chat_service.ask (mismo proceso,
sin HTTP): es asíncrono, así que mientras espera no se bloquea el event loop.
"""

import logging

from nicegui import ui

from app.frontend.theme import BOT_AVATAR, theme_button
from app.schemas.chat import MAX_MESSAGE_CHARS
from app.services import chat_service

BOT_NAME = "Readora"
USER_NAME = "Tú"
SUGGESTIONS = [
    "¿De qué trata The Love Hypothesis?",
    "¿Es muy largo Anathema?",
    "¿Qué tropes tiene The Housemaid?",
    "¿Qué opinan los lectores de Anathema?",
]
UNEXPECTED_ERROR = "Algo ha salido mal al responder. Puedes volver a intentarlo."

logger = logging.getLogger(__name__)


class ChatPanel:
    """Elementos y estado de una conversación. Se crea dentro de la página, en el contenedor actual."""

    def __init__(self, dark: ui.dark_mode) -> None:
        self.session_id: str | None = None   # conversación en chat_service; None = todavía no hay ninguna
        self.busy = False                    # True mientras se espera la respuesta del agente
        self.failed_text: str | None = None  # último mensaje que falló, para reintentarlo
        self.thinking = None                 # burbuja "escribiendo…" mientras se espera
        self.error = None                    # burbuja de error con el botón Reintentar

        # Cabecera a todo el ancho; su contenido va en la columna centrada de la conversación.
        with ui.column().classes("readora-header"):
            with ui.row().classes("readora-column readora-topbar items-center justify-between"):
                with ui.row().classes("items-center gap-3 no-wrap"):
                    ui.icon("auto_stories", size="2.25rem").classes("readora-icon")
                    with ui.column().classes("gap-0"):
                        ui.html('<h1 class="readora-title">Readora</h1>')
                        ui.label("Tu asistente de lectura").classes("readora-subtitle")
                with ui.row().classes("items-center gap-2 no-wrap"):
                    theme_button(dark)
                    self.new_button = (
                        ui.button("Nueva conversación", icon="add", on_click=self.new_conversation, color=None)
                        .props("outline no-caps")
                        .classes("readora-outline")
                    )
            ui.label("❦").classes("readora-column readora-ornament").props("aria-hidden=true")

        # Zona de mensajes: la única con scroll. role=log + aria-live: los lectores de pantalla anuncian las respuestas.
        with ui.scroll_area().classes("readora-messages") as self.scroll:
            with ui.column().classes("readora-column readora-thread"):
                self.welcome = self._build_welcome()
                self.thread = ui.column().classes("w-full gap-4").props("role=log aria-live=polite")

        # Campo de texto fijo abajo, en la misma columna que los mensajes.
        with ui.column().classes("readora-composer"):
            with ui.row().classes("readora-column items-end gap-2 no-wrap"):
                self.input = (
                    ui.input(label="Pregunta por un libro")
                    .props(f'outlined maxlength={MAX_MESSAGE_CHARS} color="var(--accent)"')
                    .classes("flex-1 readora-input")
                )
                self.input.on("keydown.enter", self.send_input)
                self.send_button = (
                    ui.button(icon="send", on_click=self.send_input, color=None)
                    .props("round unelevated aria-label=Enviar")
                    .classes("readora-send")
                )
            ui.label("Las respuestas se basan en Google Books y Hardcover.").classes("readora-column readora-footnote readora-muted text-xs")

    def _build_welcome(self):
        """Pantalla de bienvenida con sugerencias clicables. Desaparece al escribir el primer mensaje."""
        with ui.column().classes("w-full items-center gap-4 pt-8 text-center") as welcome:
            ui.icon("menu_book", size="3rem").classes("readora-icon")
            ui.html('<h2 class="readora-heading">¿Qué libro te apetece descubrir?</h2>')
            ui.label("Pregúntame por la sinopsis, la extensión, los tropes o lo que opinan los lectores.") \
                .classes("readora-muted")
            with ui.column().classes("w-full items-center gap-2"):
                for text in SUGGESTIONS:
                    ui.button(text, on_click=self._suggestion_handler(text), color=None) \
                    .props("outline no-caps").classes("readora-suggestion readora-outline")
        return welcome

    def _suggestion_handler(self, text: str):
        """Manejador de una sugerencia. NiceGUI no pasa el texto a on_click, así que se cierra sobre él."""
        async def handler() -> None:
            await self.send(text)
        return handler

    # Mensajes

    def _add_user_message(self, text: str) -> None:
        with self.thread:
            ui.chat_message(text, name=USER_NAME, sent=True).classes("readora-user")

    def _add_bot_message(self, answer: str) -> None:
        # La respuesta se muestra como Markdown (NiceGUI la sanea por defecto).
        with self.thread:
            with ui.chat_message(name=BOT_NAME, avatar=BOT_AVATAR).classes("readora-bot"):
                ui.markdown(answer).classes("readora-markdown")

    def _show_thinking(self) -> None:
        with self.thread:
            self.thinking = ui.chat_message(name=BOT_NAME, avatar=BOT_AVATAR).classes("readora-bot")
            with self.thinking:
                with ui.row().classes("items-center gap-2 no-wrap"):
                    ui.spinner("dots", size="1.5em", color=None).classes("readora-spinner")
                    ui.label("Readora está escribiendo…").classes("readora-muted")

    def _show_error(self, message: str) -> None:
        with self.thread:
            self.error = ui.card().props("flat bordered role=alert").classes("readora-error w-full")
            with self.error:
                with ui.row().classes("items-center gap-3 no-wrap"):
                    ui.icon("cloud_off")
                    ui.label(message).classes("flex-1")
                ui.button("Reintentar", icon="refresh", on_click=self.retry, color=None).props("outline no-caps").classes("readora-outline")

    def _clear_error(self) -> None:
        if self.error is not None:
            self.error.delete()
            self.error = None

    def _scroll_down(self) -> None:
        self.scroll.scroll_to(percent=1.0)

    def _set_busy(self, busy: bool) -> None:
        """Bloquea los controles mientras se espera, para no enviar dos mensajes a la vez."""
        self.busy = busy
        for control in (self.input, self.send_button, self.new_button):
            control.set_enabled(not busy)

    # Acciones

    async def send_input(self) -> None:
        """Envía lo escrito en el campo (con Enter o con el botón)."""
        await self.send(self.input.value)

    async def send(self, text: str) -> None:
        text = text.strip()
        if not text or self.busy:
            return
        if len(text) > MAX_MESSAGE_CHARS:
            ui.notify(f"El mensaje no puede tener más de {MAX_MESSAGE_CHARS} caracteres", type="warning")
            return
        self.input.value = ""
        self.welcome.set_visibility(False)
        self._add_user_message(text)
        await self._answer(text)

    async def retry(self) -> None:
        if self.failed_text:
            await self._answer(self.failed_text)

    async def _answer(self, text: str) -> None:
        """Pide la respuesta al agente. Si falla, el error se muestra en el chat con opción de reintentar."""
        self._clear_error()
        self._set_busy(True)
        self._show_thinking()
        self._scroll_down()

        error = None
        try:
            result = await chat_service.ask(text, self.session_id)
        except chat_service.ChatUnavailableError as exc:
            error = str(exc)  # ya es un mensaje seguro para el usuario
        except Exception:
            logger.exception("Error inesperado en el chat")
            error = UNEXPECTED_ERROR

        self.thinking.delete()
        if error:
            self.failed_text = text
            self._show_error(error)
        else:
            self.failed_text = None
            self.session_id = result["session_id"]
            self._add_bot_message(result["answer"])
        self._scroll_down()
        self._set_busy(False)
        self.input.run_method("focus")

    def new_conversation(self) -> None:
        """Olvida la conversación actual y vuelve a la pantalla de bienvenida."""
        if self.session_id:
            chat_service.reset_session(self.session_id)
        self.session_id = None
        self.failed_text = None
        self.error = None
        self.thread.clear()
        self.welcome.set_visibility(True)
