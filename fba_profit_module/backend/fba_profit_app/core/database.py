from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


MODULE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_URL = f"sqlite:///{MODULE_ROOT / 'data' / 'fba_profit_module.sqlite3'}"


def load_dotenv() -> None:
    env_path = MODULE_ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv()


def database_path_from_url(database_url: str | None = None) -> Path:
    url = database_url or os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    if not url.startswith("sqlite:///"):
        raise ValueError("Only sqlite:/// DATABASE_URL is supported")
    return Path(url.removeprefix("sqlite:///")).resolve()


def get_connection(database_url: str | None = None) -> sqlite3.Connection:
    db_path = database_path_from_url(database_url)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(database_url: str | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(database_url)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def encode_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def decode_json(value: str | None, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    return json.loads(value)


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for key in ("input_payload", "result_payload"):
        if key in data:
            data[key] = decode_json(data[key], {})
    return data


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]


def init_db(database_url: str | None = None) -> None:
    with transaction(database_url) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS profit_calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                calculation_id TEXT NOT NULL UNIQUE,
                source_module TEXT,
                related_object_type TEXT,
                related_object_id TEXT,
                note TEXT,
                marketplace TEXT NOT NULL,
                fee_rule_version TEXT NOT NULL,
                input_payload TEXT NOT NULL DEFAULT '{}',
                result_payload TEXT NOT NULL DEFAULT '{}',
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_profit_calculations_related
            ON profit_calculations(related_object_type, related_object_id);

            CREATE INDEX IF NOT EXISTS idx_profit_calculations_created_at
            ON profit_calculations(created_at);
            """
        )

