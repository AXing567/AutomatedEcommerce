from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from uuid import uuid4


PREFIXES = {
    "risk_checks": "RISK",
    "review_records": "REV",
    "exception_cases": "EXC",
    "audit_logs": "AUDIT",
}


def generate_business_id(conn: sqlite3.Connection, table: str) -> str:
    prefix = PREFIXES[table]
    today = datetime.now(UTC).strftime("%Y%m%d")
    return f"{prefix}_{today}_{uuid4().hex[:8].upper()}"
