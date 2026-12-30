"""Settings, read from the .env file."""

import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("MODEL", "").strip()
LAKE_MODE = os.getenv("LAKE_MODE", "local").strip().lower()
BUCKET_PREFIX = os.getenv("BUCKET_PREFIX", "delivery-lake-").strip()

# The bucket that holds the four clean tables. The agent can read it but not change it.
CLEAN_BUCKET = BUCKET_PREFIX + "clean"

TABLES = ["orders", "order_items", "products", "customers"]


def get_model():
    """Return the AI model named in .env, or the demo stand-in if none is set."""
    if not MODEL:
        from agent.demo_model import DemoModel

        return DemoModel()

    from langchain.chat_models import init_chat_model

    return init_chat_model(MODEL)
