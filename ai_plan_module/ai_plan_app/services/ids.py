from __future__ import annotations

import sqlite3
from datetime import UTC, datetime


ID_COLUMNS = {
    "product_plans": "plan_id",
    "ai_records": "ai_record_id",
    "exception_cases": "exception_id",
    "audit_logs": "audit_log_id",
}

PREFIXES = {
    "product_plans": "PLAN",
    "ai_records": "AIR",
    "exception_cases": "EXC",
    "audit_logs": "AUDIT",
}


def generate_business_id(conn: sqlite3.Connection, table: str, *, batch_id: str | None = None) -> str:
    prefix = PREFIXES[table]
    id_column = ID_COLUMNS[table]
    today = datetime.now(UTC).strftime("%Y%m%d")
    next_number = _next_sequence_number(conn, table)
    while True:
        if table == "product_plans" and batch_id:
            candidate_id = f"{prefix}_{batch_id.removeprefix('BAT_')}_{next_number:04d}"
        else:
            candidate_id = f"{prefix}_{today}_{next_number:06d}"
        exists = conn.execute(f"SELECT 1 FROM {table} WHERE {id_column} = ? LIMIT 1", (candidate_id,)).fetchone()
        if not exists:
            return candidate_id
        next_number += 1


def _next_sequence_number(conn: sqlite3.Connection, table: str) -> int:
    sequence_row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()
    max_id_row = conn.execute(f"SELECT COALESCE(MAX(id), 0) AS max_id FROM {table}").fetchone()
    sequence_value = int(sequence_row["seq"]) if sequence_row else 0
    max_id_value = int(max_id_row["max_id"] or 0)
    return max(sequence_value, max_id_value) + 1
