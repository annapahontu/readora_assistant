"""Página del chat (en /chat-ui) y montaje de NiceGUI sobre la app FastAPI."""

from fastapi import FastAPI
from nicegui import ui

from app.core.config import STORAGE_SECRET
from app.frontend.chat_panel import ChatPanel
from app.frontend.theme import apply_theme

FRONTEND_PATH = "/chat-ui"


@ui.page("/", title="Readora")
def chat_page() -> None:
    """Se ejecuta al abrir la página. Cada pestaña recibe su propia conversación."""
    dark = apply_theme()
    with ui.column().classes("readora-shell"):
        ChatPanel(dark)


def mount_frontend(app: FastAPI) -> None:
    """Monta la interfaz en /chat-ui. Así no tapa "/" (estado de la API), /docs ni los endpoints."""
    ui.run_with(app, mount_path=FRONTEND_PATH, show_welcome_message=False, storage_secret=STORAGE_SECRET)
