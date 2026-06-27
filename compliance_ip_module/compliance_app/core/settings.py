from __future__ import annotations

import os
from pathlib import Path


DEFAULT_DATABASE_URL = "sqlite:///./data/compliance_ip_module.sqlite3"
DEFAULT_AI_PLAN_MODULE_BASE_URL = "http://127.0.0.1:8011"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-5.5"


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
    return os.getenv("COMPLIANCE_IP_DATABASE_URL") or os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def compliance_adapter_mode() -> str:
    return os.getenv("COMPLIANCE_ADAPTER_MODE", "rule_mock").strip().lower()


def ai_plan_module_base_url() -> str:
    return os.getenv("AI_PLAN_MODULE_BASE_URL", DEFAULT_AI_PLAN_MODULE_BASE_URL).rstrip("/")


def compliance_openai_base_url() -> str:
    return (os.getenv("COMPLIANCE_OPENAI_BASE_URL") or os.getenv("OPENAI_BASE_URL") or DEFAULT_OPENAI_BASE_URL).rstrip("/")


def compliance_openai_api_key() -> str:
    return os.getenv("COMPLIANCE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY", "")


def compliance_openai_model() -> str:
    return os.getenv("COMPLIANCE_OPENAI_MODEL") or os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)


def compliance_openai_api_surface() -> str:
    default_surface = "responses" if compliance_enable_web_search() and compliance_web_search_mode() == "responses_tool" else "chat_completions"
    return os.getenv("COMPLIANCE_OPENAI_API_SURFACE", default_surface).strip().lower()


def compliance_reasoning_effort() -> str:
    return os.getenv("COMPLIANCE_REASONING_EFFORT", "xhigh").strip().lower()


def compliance_enable_web_search() -> bool:
    return _env_bool("COMPLIANCE_ENABLE_WEB_SEARCH", "false")


def compliance_web_search_mode() -> str:
    return os.getenv("COMPLIANCE_WEB_SEARCH_MODE", "presearch").strip().lower()


def compliance_web_search_provider() -> str:
    return os.getenv("COMPLIANCE_WEB_SEARCH_PROVIDER", "jina_bing").strip().lower()


def compliance_web_search_tool_choice() -> str:
    return os.getenv("COMPLIANCE_WEB_SEARCH_TOOL_CHOICE", "required").strip().lower()


def compliance_web_search_tool_type() -> str:
    return os.getenv("COMPLIANCE_WEB_SEARCH_TOOL_TYPE", "web_search").strip().lower()


def compliance_web_search_context_size() -> str:
    return os.getenv("COMPLIANCE_WEB_SEARCH_CONTEXT_SIZE", "low").strip().lower()


def compliance_web_search_max_results() -> int:
    raw_value = os.getenv("COMPLIANCE_WEB_SEARCH_MAX_RESULTS", "5").strip()
    try:
        return min(10, max(1, int(raw_value)))
    except ValueError:
        return 5


def compliance_web_search_timeout_seconds() -> int:
    raw_value = os.getenv("COMPLIANCE_WEB_SEARCH_TIMEOUT_SECONDS", "12").strip()
    try:
        return min(60, max(1, int(raw_value)))
    except ValueError:
        return 12


def compliance_thinking_type() -> str:
    return os.getenv("COMPLIANCE_THINKING_TYPE", "").strip().lower()


def compliance_thinking_budget_tokens() -> int:
    raw_value = os.getenv("COMPLIANCE_THINKING_BUDGET_TOKENS", "0").strip()
    try:
        return max(0, int(raw_value))
    except ValueError:
        return 0


def compliance_ai_timeout_seconds() -> int:
    raw_value = os.getenv("COMPLIANCE_AI_TIMEOUT_SECONDS", "180").strip()
    try:
        return max(1, int(raw_value))
    except ValueError:
        return 180


def _env_bool(key: str, default: str) -> bool:
    value = os.getenv(key, default).strip().lower()
    return value in {"1", "true", "yes", "y", "on"}
