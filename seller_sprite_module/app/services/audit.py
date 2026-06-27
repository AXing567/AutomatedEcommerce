from __future__ import annotations

import sqlite3
from typing import Any

from app.core.enums import ExceptionLevel, ExceptionStatus
from app.core.time import now_iso
from app.services.ids import generate_business_id


def create_audit_log(
    conn: sqlite3.Connection,
    *,
    operator_name: str,
    action_type: str,
    related_object_type: str,
    related_object_id: str,
    field_name: str | None = None,
    old_value: Any = None,
    new_value: Any = None,
    action_reason: str | None = None,
) -> dict[str, Any]:
    audit_log_id = generate_business_id(conn, "audit_logs")
    created_at = now_iso()
    conn.execute(
        """
        INSERT INTO audit_logs (
            audit_log_id, operator_name, action_type, related_object_type,
            related_object_id, field_name, old_value, new_value, action_reason, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_log_id,
            operator_name,
            action_type,
            related_object_type,
            related_object_id,
            field_name,
            _stringify(old_value),
            _stringify(new_value),
            action_reason,
            created_at,
        ),
    )
    return {"audit_log_id": audit_log_id, "created_at": created_at}


def create_exception_case(
    conn: sqlite3.Connection,
    *,
    exception_type: str,
    exception_pool: str,
    related_object_type: str,
    related_object_id: str,
    exception_reason: str,
    exception_level: ExceptionLevel = ExceptionLevel.WARNING,
    suggested_action: str | None = None,
) -> dict[str, Any]:
    exception_id = generate_business_id(conn, "exception_cases")
    now = now_iso()
    conn.execute(
        """
        INSERT INTO exception_cases (
            exception_id, exception_type, exception_pool, related_object_type,
            related_object_id, exception_level, exception_reason, suggested_action,
            handling_status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            exception_id,
            exception_type,
            exception_pool,
            related_object_type,
            related_object_id,
            exception_level,
            exception_reason,
            suggested_action,
            ExceptionStatus.OPEN,
            now,
            now,
        ),
    )
    return {"exception_id": exception_id, "created_at": now}


def _stringify(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return str(value)
