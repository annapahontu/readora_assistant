"""Chat page (at /chat-ui) and NiceGUI mounting on top of the FastAPI app."""

from fastapi import FastAPI
from nicegui import ui

from app.core.config import STORAGE_SECRET
from app.frontend.chat_panel import ChatPanel
from app.frontend.theme import apply_theme

FRONTEND_PATH = "/chat-ui"


@ui.page("/", title="Readora")
def chat_page() -> None:
    """Runs when the page is opened. Each tab gets its own conversation."""
    dark = apply_theme()
    with ui.column().classes("readora-shell"):
        ChatPanel(dark)


def mount_frontend(app: FastAPI) -> None:
    """Mount the UI at /chat-ui. This way it does not cover "/" (API status), /docs or the endpoints."""
    ui.run_with(app, mount_path=FRONTEND_PATH, show_welcome_message=False, storage_secret=STORAGE_SECRET)
