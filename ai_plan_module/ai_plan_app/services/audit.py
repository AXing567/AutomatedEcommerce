from __future__ import annotations

import sqlite3
from typing import Any

from ai_plan_app.core.time import now_iso
from ai_plan_app.services.ids import generate_business_id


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
    created_at = now_iso()
    for attempt in range(3):
        audit_log_id = generate_business_id(conn, "audit_logs")
        try:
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
        except sqlite3.IntegrityError as exc:
            if "audit_logs.audit_log_id" not in str(exc) or attempt == 2:
                raise
    raise RuntimeError("审计日志ID生成失败")


def create_exception_case(
    conn: sqlite3.Connection,
    *,
    exception_type: str,
    exception_pool: str,
    related_object_type: str,
    related_object_id: str,
    exception_reason: str,
) -> dict[str, Any]:
    now = now_iso()
    for attempt in range(3):
        exception_id = generate_business_id(conn, "exception_cases")
        try:
            conn.execute(
                """
                INSERT INTO exception_cases (
                    exception_id, exception_type, exception_pool, related_object_type,
                    related_object_id, exception_reason, handling_status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (exception_id, exception_type, exception_pool, related_object_type, related_object_id, exception_reason, "open", now, now),
            )
            return {"exception_id": exception_id, "created_at": now}
        except sqlite3.IntegrityError as exc:
            if "exception_cases.exception_id" not in str(exc) or attempt == 2:
                raise
    raise RuntimeError("异常记录ID生成失败")


def _stringify(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return str(value)
