import logging

from fastapi import FastAPI

from app.core.config import LOG_LEVEL
from app.frontend.chat_page import mount_frontend
from app.routes.book_routes import router as book_router
from app.routes.chat_routes import router as chat_router

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("app").setLevel(LOG_LEVEL)

app = FastAPI(title="Book API")
app.include_router(book_router)
app.include_router(chat_router)


@app.get("/")
def root():
    return {"status": "ok"}


# Interfaz del chat en /chat-ui. Va al final: la API no cambia.
mount_frontend(app)
