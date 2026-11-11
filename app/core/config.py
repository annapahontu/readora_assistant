import os
from dotenv import load_dotenv

load_dotenv()

GOOGLE_BOOKS_API_KEY = os.getenv("GOOGLE_BOOKS_API_KEY")
HARDCOVER_TOKEN = os.getenv("HARDCOVER_TOKEN")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

FOUNDRY_ENDPOINT = os.getenv("FOUNDRY_ENDPOINT")
FOUNDRY_KEY = os.getenv("FOUNDRY_KEY")
FOUNDRY_CHAT_DEPLOYMENT = os.getenv("FOUNDRY_CHAT_DEPLOYMENT", "gpt-4.1-mini")
