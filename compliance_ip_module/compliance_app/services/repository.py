from __future__ import annotations

import sqlite3
from typing import Any

from compliance_app.core.database import row_to_dict, rows_to_dicts
from compliance_app.core.errors import not_found


def get_one(conn: sqlite3.Connection, table: str, key: str, value: str) -> dict[str, Any]:
    data = row_to_dict(conn.execute(f"SELECT * FROM {table} WHERE {key} = ?", (value,)).fetchone())
    if data is None:
        raise not_found(table, value)
    return data


def paginated_rows(
    conn: sqlite3.Connection,
    table: str,
    *,
    where: str = "",
    params: tuple[Any, ...] = (),
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
) -> dict[str, Any]:
    allowed_sort_fields = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if sort_by not in allowed_sort_fields:
        sort_by = "id"
    direction = "ASC" if sort_order.lower() == "asc" else "DESC"
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    offset = (page - 1) * page_size
    where_sql = f"WHERE {where}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) AS total FROM {table} {where_sql}", params).fetchone()["total"]
    rows = conn.execute(
        f"SELECT * FROM {table} {where_sql} ORDER BY {sort_by} {direction} LIMIT ? OFFSET ?",
        params + (page_size, offset),
    ).fetchall()
    return {"items": rows_to_dicts(rows), "page": page, "page_size": page_size, "total": total}
