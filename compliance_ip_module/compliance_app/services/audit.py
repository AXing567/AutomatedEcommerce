from __future__ import annotations

import sqlite3
from typing import Any

from compliance_app.core.database import encode_json
from compliance_app.core.time import now_iso
from compliance_app.services.ids import generate_business_id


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
    exception_level: str,
    exception_reason: str,
    suggested_action: str | None = None,
) -> dict[str, Any]:
    exception_id = generate_business_id(conn, "exception_cases")
    now = now_iso()
    conn.execute(
        """
        INSERT INTO exception_cases (
            exception_id, exception_type, exception_pool, related_object_type, related_object_id,
            exception_level, exception_reason, suggested_action, handling_status, created_at, updated_at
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
            "open",
            now,
            now,
        ),
    )
    return {"exception_id": exception_id, "created_at": now}


def create_review_record(
    conn: sqlite3.Connection,
    *,
    related_object_id: str,
    review_action: str,
    review_status_before: str,
    review_status_after: str,
    changed_fields: dict[str, Any],
    review_reason: str,
    reviewed_by: str,
) -> dict[str, Any]:
    review_id = generate_business_id(conn, "review_records")
    reviewed_at = now_iso()
    conn.execute(
        """
        INSERT INTO review_records (
            review_id, related_object_type, related_object_id, review_type, review_action,
            review_status_before, review_status_after, changed_fields, review_reason, reviewed_by, reviewed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id,
            "ProductPlan",
            related_object_id,
            "risk",
            review_action,
            review_status_before,
            review_status_after,
            encode_json(changed_fields),
            review_reason,
            reviewed_by,
            reviewed_at,
        ),
    )
    return {"review_id": review_id, "reviewed_at": reviewed_at}


def _stringify(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return encode_json(value)
    return str(value)
