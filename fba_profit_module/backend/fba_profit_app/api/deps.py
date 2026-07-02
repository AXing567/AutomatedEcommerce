from __future__ import annotations

from collections.abc import Iterator
from sqlite3 import Connection

from fastapi import Request

from fba_profit_app.core.database import get_connection
from fba_profit_app.core.errors import AppError


def get_db(request: Request) -> Iterator[Connection]:
    conn = get_connection(getattr(request.app.state, "database_url", None))
    try:
        yield conn
        conn.commit()
    except AppError:
        conn.commit()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

