import secrets
import sys
from os import environ
from dotenv import load_dotenv, set_key

load_dotenv()

# Optional: the chat page disables itself when this is empty
ROCKY_API_KEY = environ.get("ROCKY_API_KEY", "")

# Used instead of Rocky when the app is started with --chatgpt
OPENAI_KEY = environ.get("OPENAI_KEY", "")
OPENAI_MODEL = environ.get("OPENAI_MODEL", "gpt-6-luna")

# `uv run app.py --chatgpt` switches the chat to ChatGPT. The flag is also
# saved as an env var so NiceGUI's reload subprocess sees it too.
if "--chatgpt" in sys.argv:
    environ["GAFFER_USE_CHATGPT"] = "1"
USE_CHATGPT = environ.get("GAFFER_USE_CHATGPT") == "1"

# Signs NiceGUI's session cookies. Generated and persisted on first run.
if not environ.get("STORAGE_SECRET"):
    print("GENERATING STORAGE_SECRET")
    set_key(".env", "STORAGE_SECRET", secrets.token_urlsafe(32))
    load_dotenv(override=True)

STORAGE_SECRET = environ["STORAGE_SECRET"]
