import logging

from fastapi import FastAPI

from app.core.config import LOG_LEVEL
from app.routes.book_routes import router as book_router

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("app").setLevel(LOG_LEVEL)

app = FastAPI(title="Book API")
app.include_router(book_router)


@app.get("/")
def root():
    return {"status": "ok"}
