import os
import secrets
from dotenv import load_dotenv

load_dotenv()

GOOGLE_BOOKS_API_KEY = os.getenv("GOOGLE_BOOKS_API_KEY")
HARDCOVER_TOKEN = os.getenv("HARDCOVER_TOKEN")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Signs the cookie that stores the light/dark preference (app.storage.user). Without STORAGE_SECRET one
# is generated at startup: the preference is forgotten on restart. In Azure it should be set.
STORAGE_SECRET = os.getenv("STORAGE_SECRET") or secrets.token_urlsafe(32)

FOUNDRY_ENDPOINT = os.getenv("FOUNDRY_ENDPOINT")
FOUNDRY_KEY = os.getenv("FOUNDRY_KEY")
FOUNDRY_CHAT_DEPLOYMENT = os.getenv("FOUNDRY_CHAT_DEPLOYMENT", "gpt-4.1-mini")

FOUNDRY_JUDGE_ENDPOINT = os.getenv("FOUNDRY_JUDGE_ENDPOINT", FOUNDRY_ENDPOINT)
FOUNDRY_JUDGE_KEY = os.getenv("FOUNDRY_JUDGE_KEY", FOUNDRY_KEY)
FOUNDRY_JUDGE_DEPLOYMENT = os.getenv("FOUNDRY_JUDGE_DEPLOYMENT") 
