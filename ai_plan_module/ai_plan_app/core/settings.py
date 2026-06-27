from __future__ import annotations

import os
from pathlib import Path


DEFAULT_DATABASE_URL = "sqlite:///./data/ai_plan_module.sqlite3"
DEFAULT_SELLER_SPRITE_MODULE_BASE_URL = "http://127.0.0.1:8001"


def load_dotenv() -> None:
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_dotenv()


def database_url() -> str:
    return os.getenv("AI_PLAN_DATABASE_URL") or os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def seller_sprite_module_base_url() -> str:
    return os.getenv("SELLER_SPRITE_MODULE_BASE_URL", DEFAULT_SELLER_SPRITE_MODULE_BASE_URL).rstrip("/")


def ai_plan_mode() -> str:
    return os.getenv("AI_PLAN_MODE", "rule").strip().lower()


def openai_base_url() -> str:
    return os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")


def openai_api_key() -> str:
    return os.getenv("OPENAI_API_KEY", "")


def openai_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


def openai_response_format() -> str:
    return os.getenv("OPENAI_RESPONSE_FORMAT", "json_object").strip().lower()
