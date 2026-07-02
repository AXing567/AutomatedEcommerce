from __future__ import annotations

import sqlite3
from datetime import UTC, datetime


def generate_calculation_id(conn: sqlite3.Connection) -> str:
    today = datetime.now(UTC).strftime("%Y%m%d")
    next_number = _next_sequence_number(conn, "profit_calculations")
    while True:
        calculation_id = f"FBAP_{today}_{next_number:06d}"
        exists = conn.execute(
            "SELECT 1 FROM profit_calculations WHERE calculation_id = ? LIMIT 1",
            (calculation_id,),
        ).fetchone()
        if not exists:
            return calculation_id
        next_number += 1


def _next_sequence_number(conn: sqlite3.Connection, table: str) -> int:
    sequence_row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()
    max_id_row = conn.execute(f"SELECT COALESCE(MAX(id), 0) AS max_id FROM {table}").fetchone()
    sequence_value = int(sequence_row["seq"]) if sequence_row else 0
    max_id_value = int(max_id_row["max_id"] or 0)
    return max(sequence_value, max_id_value) + 1

