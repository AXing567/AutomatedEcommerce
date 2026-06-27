from __future__ import annotations

import sqlite3
from datetime import UTC, datetime


ID_COLUMNS = {
    "batches": "batch_id",
    "candidates": "candidate_id",
    "integration_tasks": "integration_task_id",
    "exception_cases": "exception_id",
    "audit_logs": "audit_log_id",
}

PREFIXES = {
    "batches": "BAT",
    "candidates": "CAN",
    "integration_tasks": "TASK",
    "exception_cases": "EXC",
    "audit_logs": "AUDIT",
}


def generate_business_id(conn: sqlite3.Connection, table: str, *, site_code: str | None = None, batch_id: str | None = None) -> str:
    prefix = PREFIXES[table]
    today = datetime.now(UTC).strftime("%Y%m%d")
    total = conn.execute(f"SELECT COUNT(*) AS total FROM {table}").fetchone()["total"] + 1
    if table == "batches":
        return f"{prefix}_{today}_{(site_code or 'XX').upper()}_{total:03d}"
    if table == "candidates" and batch_id:
        return f"{prefix}_{batch_id.removeprefix('BAT_')}_{total:04d}"
    return f"{prefix}_{today}_{total:06d}"
