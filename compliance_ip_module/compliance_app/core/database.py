from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from compliance_app.core.settings import database_url as default_database_url


def database_path_from_url(database_url: str | None = None) -> Path:
    url = database_url or default_database_url()
    if not url.startswith("sqlite:///"):
        raise ValueError("Only sqlite:/// DATABASE_URL is supported")
    return Path(url.removeprefix("sqlite:///")).resolve()


def get_connection(database_url: str | None = None) -> sqlite3.Connection:
    db_path = database_path_from_url(database_url)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30, check_same_thread=False)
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
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def decode_json(value: str | None, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    return json.loads(value)


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    json_fields = {
        "input_payload": {},
        "output_payload": {},
        "risk_tags": [],
        "listing_block_reasons": [],
        "changed_fields": {},
    }
    for key, default in json_fields.items():
        if key in data:
            data[key] = decode_json(data[key], default)
    for key in ("risk_review_required", "listing_allowed"):
        if key in data and data[key] is not None:
            data[key] = bool(data[key])
    return data


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]


def init_db(database_url: str | None = None) -> None:
    with transaction(database_url) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS risk_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                risk_check_id TEXT NOT NULL UNIQUE,
                plan_id TEXT NOT NULL,
                candidate_id TEXT NOT NULL,
                adapter_name TEXT NOT NULL,
                input_payload TEXT NOT NULL DEFAULT '{}',
                output_payload TEXT NOT NULL DEFAULT '{}',
                compliance_result TEXT NOT NULL,
                ip_risk_level TEXT NOT NULL,
                risk_tags TEXT NOT NULL DEFAULT '[]',
                risk_reason TEXT NOT NULL,
                risk_review_required INTEGER NOT NULL,
                risk_review_status TEXT NOT NULL,
                plan_status_after TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS plan_risk_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id TEXT NOT NULL UNIQUE,
                candidate_id TEXT NOT NULL,
                latest_risk_check_id TEXT NOT NULL,
                compliance_result TEXT NOT NULL,
                ip_risk_level TEXT NOT NULL,
                risk_tags TEXT NOT NULL DEFAULT '[]',
                risk_reason TEXT NOT NULL,
                risk_review_required INTEGER NOT NULL,
                risk_review_status TEXT NOT NULL,
                plan_status TEXT NOT NULL,
                listing_allowed INTEGER NOT NULL,
                listing_block_reasons TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS review_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                review_id TEXT NOT NULL UNIQUE,
                related_object_type TEXT NOT NULL,
                related_object_id TEXT NOT NULL,
                review_type TEXT NOT NULL,
                review_action TEXT NOT NULL,
                review_status_before TEXT,
                review_status_after TEXT,
                changed_fields TEXT NOT NULL DEFAULT '{}',
                review_reason TEXT NOT NULL,
                reviewed_by TEXT NOT NULL,
                reviewed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS exception_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exception_id TEXT NOT NULL UNIQUE,
                exception_type TEXT NOT NULL,
                exception_pool TEXT NOT NULL,
                related_object_type TEXT NOT NULL,
                related_object_id TEXT NOT NULL,
                exception_level TEXT NOT NULL,
                exception_reason TEXT NOT NULL,
                suggested_action TEXT,
                handling_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                closed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_log_id TEXT NOT NULL UNIQUE,
                operator_name TEXT NOT NULL,
                action_type TEXT NOT NULL,
                related_object_type TEXT NOT NULL,
                related_object_id TEXT NOT NULL,
                field_name TEXT,
                old_value TEXT,
                new_value TEXT,
                action_reason TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS prompt_configs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_key TEXT NOT NULL UNIQUE,
                system_prompt TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_risk_checks_plan ON risk_checks(plan_id);
            CREATE INDEX IF NOT EXISTS idx_risk_checks_candidate ON risk_checks(candidate_id);
            CREATE INDEX IF NOT EXISTS idx_plan_risk_states_status ON plan_risk_states(plan_status);
            CREATE INDEX IF NOT EXISTS idx_reviews_related ON review_records(related_object_type, related_object_id);
            CREATE INDEX IF NOT EXISTS idx_exceptions_related ON exception_cases(related_object_type, related_object_id);
            """
        )
