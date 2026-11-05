import os
from dotenv import load_dotenv

load_dotenv()

GOOGLE_BOOKS_API_KEY = os.getenv("GOOGLE_BOOKS_API_KEY")
HARDCOVER_TOKEN = os.getenv("HARDCOVER_TOKEN")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
