from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_URL = f"sqlite:///{PROJECT_ROOT / 'data' / 'seller_sprite_module.sqlite3'}"


def load_dotenv() -> None:
    env_path = PROJECT_ROOT / ".env"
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
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def decode_json(value: str | None, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    return json.loads(value)


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    data = dict(row)
    for key in ("selection_criteria", "competitor_bullet_points", "request_payload", "response_payload", "raw_payload"):
        if key in data:
            data[key] = decode_json(data[key], [] if key == "competitor_bullet_points" else {})
    hydrate_candidate_dimensions(data)
    return data


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(row) or {} for row in rows]


def init_db(database_url: str | None = None) -> None:
    with transaction(database_url) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL UNIQUE,
                site_code TEXT NOT NULL,
                store_name TEXT NOT NULL,
                brand_name TEXT NOT NULL,
                owner_name TEXT NOT NULL,
                owner_initials TEXT NOT NULL,
                selection_criteria TEXT NOT NULL DEFAULT '{}',
                default_ad_rate REAL NOT NULL DEFAULT 0.15,
                profit_threshold REAL NOT NULL DEFAULT 0.10,
                default_purchase_quantity INTEGER NOT NULL DEFAULT 10,
                batch_status TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id TEXT NOT NULL UNIQUE,
                batch_id TEXT NOT NULL,
                competitor_asin TEXT NOT NULL,
                competitor_url TEXT NOT NULL,
                competitor_title TEXT NOT NULL,
                competitor_main_image_url TEXT NOT NULL,
                competitor_brand TEXT,
                competitor_bsr_rank INTEGER,
                competitor_bsr_growth_value REAL,
                competitor_bsr_growth_rate REAL,
                competitor_category_tree TEXT,
                competitor_price REAL,
                competitor_currency TEXT,
                competitor_bullet_points TEXT NOT NULL DEFAULT '[]',
                competitor_pcs_count TEXT,
                competitor_length_cm REAL,
                competitor_width_cm REAL,
                competitor_height_cm REAL,
                monthly_sales INTEGER,
                monthly_sales_growth_rate REAL,
                monthly_revenue REAL,
                variation_count INTEGER,
                package_weight_g REAL,
                package_length_cm REAL,
                package_width_cm REAL,
                package_height_cm REAL,
                package_size_tier TEXT,
                review_count INTEGER,
                rating REAL,
                seller_name TEXT,
                seller_location TEXT,
                fulfillment_type TEXT,
                listing_date TEXT,
                raw_payload TEXT NOT NULL DEFAULT '{}',
                source_platform TEXT NOT NULL,
                data_collected_at TEXT NOT NULL,
                candidate_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (batch_id) REFERENCES batches(batch_id),
                UNIQUE(batch_id, competitor_asin)
            );

            CREATE TABLE IF NOT EXISTS integration_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                integration_task_id TEXT NOT NULL UNIQUE,
                adapter_name TEXT NOT NULL,
                task_type TEXT NOT NULL,
                related_object_type TEXT NOT NULL,
                related_object_id TEXT NOT NULL,
                request_payload TEXT NOT NULL DEFAULT '{}',
                response_payload TEXT NOT NULL DEFAULT '{}',
                task_status TEXT NOT NULL,
                idempotency_key TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0,
                max_retry_count INTEGER NOT NULL DEFAULT 3,
                error_message TEXT,
                started_at TEXT,
                finished_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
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
                resolved_action TEXT,
                resolved_reason TEXT,
                resolved_by TEXT,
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

            CREATE INDEX IF NOT EXISTS idx_candidates_batch_id ON candidates(batch_id);
            CREATE INDEX IF NOT EXISTS idx_integration_related ON integration_tasks(related_object_type, related_object_id);
            CREATE INDEX IF NOT EXISTS idx_exceptions_related ON exception_cases(related_object_type, related_object_id);
            CREATE INDEX IF NOT EXISTS idx_audit_related ON audit_logs(related_object_type, related_object_id);
            """
        )
        _ensure_column(conn, "candidates", "monthly_sales", "INTEGER")
        _ensure_column(conn, "candidates", "monthly_sales_growth_rate", "REAL")
        _ensure_column(conn, "candidates", "monthly_revenue", "REAL")
        _ensure_column(conn, "candidates", "variation_count", "INTEGER")
        _ensure_column(conn, "candidates", "package_weight_g", "REAL")
        _ensure_column(conn, "candidates", "competitor_length_cm", "REAL")
        _ensure_column(conn, "candidates", "competitor_width_cm", "REAL")
        _ensure_column(conn, "candidates", "competitor_height_cm", "REAL")
        _ensure_column(conn, "candidates", "package_length_cm", "REAL")
        _ensure_column(conn, "candidates", "package_width_cm", "REAL")
        _ensure_column(conn, "candidates", "package_height_cm", "REAL")
        _ensure_column(conn, "candidates", "package_size_tier", "TEXT")
        _ensure_column(conn, "candidates", "review_count", "INTEGER")
        _ensure_column(conn, "candidates", "rating", "REAL")
        _ensure_column(conn, "candidates", "seller_name", "TEXT")
        _ensure_column(conn, "candidates", "seller_location", "TEXT")
        _ensure_column(conn, "candidates", "fulfillment_type", "TEXT")
        _ensure_column(conn, "candidates", "listing_date", "TEXT")
        _ensure_column(conn, "candidates", "raw_payload", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(conn, "integration_tasks", "idempotency_key", "TEXT")
        _ensure_column(conn, "exception_cases", "resolved_action", "TEXT")
        _ensure_column(conn, "exception_cases", "resolved_reason", "TEXT")
        _ensure_column(conn, "exception_cases", "resolved_by", "TEXT")
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_integration_idempotency
            ON integration_tasks(idempotency_key)
            WHERE idempotency_key IS NOT NULL
            """
        )
        _normalize_legacy_statuses(conn)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _normalize_legacy_statuses(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE integration_tasks SET task_status = 'queued' WHERE task_status = 'pending'")
    conn.execute("UPDATE integration_tasks SET task_status = 'running' WHERE task_status = 'retrying'")
    conn.execute("UPDATE batches SET batch_status = 'collected' WHERE batch_status = 'screening'")


def hydrate_candidate_dimensions(data: dict[str, Any]) -> None:
    raw_payload = data.get("raw_payload")
    if not isinstance(raw_payload, dict):
        return
    product_dimensions = _parse_dimensions_cm(
        _first_text(raw_payload, "dimensions", "dimensionsTag", "dimension", "productDimensions")
    )
    package_dimensions = _parse_dimensions_cm(
        _first_text(raw_payload, "pkgDimensions", "pkgDimensionsTag", "packageDimensions", "packageDimension", "pkgDimension")
    )
    for key, value in zip(("competitor_length_cm", "competitor_width_cm", "competitor_height_cm"), product_dimensions, strict=True):
        if data.get(key) is None and value is not None:
            data[key] = value
    for key, value in zip(("package_length_cm", "package_width_cm", "package_height_cm"), package_dimensions, strict=True):
        if data.get(key) is None and value is not None:
            data[key] = value


def _first_text(raw_payload: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = raw_payload.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _parse_dimensions_cm(value: str | None) -> tuple[float | None, float | None, float | None]:
    if not value:
        return (None, None, None)
    text = value.strip().lower().replace(",", "")
    numbers = [float(match.group(0)) for match in re.finditer(r"-?\d+(?:\.\d+)?", text)]
    if not numbers:
        return (None, None, None)
    multiplier = _dimension_unit_to_cm_multiplier(text)
    values = [round(number * multiplier, 4) for number in numbers[:3]]
    while len(values) < 3:
        values.append(None)
    return (values[0], values[1], values[2])


def _dimension_unit_to_cm_multiplier(text: str) -> float:
    if re.search(r"\bmm\b", text) or "毫米" in text:
        return 0.1
    if re.search(r"\bcm\b", text) or "厘米" in text:
        return 1
    if re.search(r"\bm\b", text) or "米" in text:
        return 100
    if '"' in text or "inch" in text or re.search(r"\bin\b", text):
        return 2.54
    return 1
