from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ai_plan_app.core.settings import database_url as default_database_url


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
    for key in ("candidate_snapshot", "batch_snapshot", "ai_raw_output", "risk_tags", "input_payload", "output_payload"):
        if key in data:
            data[key] = decode_json(data[key], [] if key == "risk_tags" else {})
    return data


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]


def init_db(database_url: str | None = None) -> None:
    with transaction(database_url) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS product_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id TEXT NOT NULL UNIQUE,
                candidate_id TEXT NOT NULL,
                batch_id TEXT NOT NULL,
                source_module_base_url TEXT NOT NULL,
                candidate_snapshot TEXT NOT NULL DEFAULT '{}',
                batch_snapshot TEXT NOT NULL DEFAULT '{}',
                our_pcs_count TEXT NOT NULL,
                our_listing_price REAL NOT NULL,
                our_listing_currency TEXT NOT NULL,
                sku_draft TEXT NOT NULL,
                product_name_draft TEXT NOT NULL,
                sku_final TEXT,
                product_name_final TEXT,
                competitor_pcs_count_snapshot TEXT,
                estimated_purchase_price_tag TEXT NOT NULL,
                estimated_weight_tag TEXT NOT NULL,
                estimated_volume_tag TEXT NOT NULL,
                ai_recommendation_reason TEXT,
                ai_risk_reason TEXT,
                ai_raw_output TEXT NOT NULL DEFAULT '{}',
                plan_status TEXT NOT NULL,
                manual_decision TEXT,
                manual_decision_reason TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ai_record_id TEXT NOT NULL UNIQUE,
                candidate_id TEXT NOT NULL,
                batch_id TEXT NOT NULL,
                adapter_name TEXT NOT NULL,
                prompt_version TEXT NOT NULL,
                input_payload TEXT NOT NULL DEFAULT '{}',
                output_payload TEXT NOT NULL DEFAULT '{}',
                record_status TEXT NOT NULL,
                error_code TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS exception_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exception_id TEXT NOT NULL UNIQUE,
                exception_type TEXT NOT NULL,
                exception_pool TEXT NOT NULL,
                related_object_type TEXT NOT NULL,
                related_object_id TEXT NOT NULL,
                exception_reason TEXT NOT NULL,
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
                prompt_version TEXT NOT NULL UNIQUE,
                system_prompt TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_product_plans_candidate ON product_plans(candidate_id);
            CREATE INDEX IF NOT EXISTS idx_product_plans_batch ON product_plans(batch_id);
            CREATE INDEX IF NOT EXISTS idx_product_plans_status ON product_plans(plan_status);
            CREATE INDEX IF NOT EXISTS idx_exceptions_related ON exception_cases(related_object_type, related_object_id);
            """
        )

