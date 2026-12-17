"""Reads settings from environment variables and fails early if one is missing.

A local .env file is loaded if present. Real environment variables win over it.
"""

import os

from dotenv import load_dotenv

load_dotenv()


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set")
    return value


def log_level() -> str:
    return os.environ.get("LOG_LEVEL", "INFO").upper()
