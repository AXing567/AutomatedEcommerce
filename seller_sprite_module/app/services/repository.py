from __future__ import annotations

import sqlite3
from typing import Any

from app.core.database import row_to_dict, rows_to_dicts
from app.core.errors import not_found


def get_one(conn: sqlite3.Connection, table: str, key: str, value: str) -> dict[str, Any]:
    data = row_to_dict(conn.execute(f"SELECT * FROM {table} WHERE {key} = ?", (value,)).fetchone())
    if data is None:
        raise not_found(table, value)
    return data


def list_rows(conn: sqlite3.Connection, table: str, *, where: str = "", params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    where_sql = f"WHERE {where}" if where else ""
    rows = conn.execute(f"SELECT * FROM {table} {where_sql} ORDER BY id DESC", params).fetchall()
    return rows_to_dicts(rows)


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
    allowed_sort_fields: set[str] | None = None,
) -> dict[str, Any]:
    allowed_sort_fields = allowed_sort_fields or _table_columns(conn, table)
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


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
