from __future__ import annotations

from sqlite3 import Connection
from typing import Any

from fba_profit_app.core.database import encode_json, row_to_dict, rows_to_dicts
from fba_profit_app.core.errors import not_found
from fba_profit_app.core.schemas import ProfitCalculationResult, SnapshotRequest
from fba_profit_app.core.time import now_iso
from fba_profit_app.services.ids import generate_calculation_id


def save_snapshot(conn: Connection, payload: SnapshotRequest, result: ProfitCalculationResult) -> dict[str, Any]:
    calculation_id = generate_calculation_id(conn)
    created_at = now_iso()
    conn.execute(
        """
        INSERT INTO profit_calculations (
            calculation_id,
            source_module,
            related_object_type,
            related_object_id,
            note,
            marketplace,
            fee_rule_version,
            input_payload,
            result_payload,
            created_by,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            calculation_id,
            payload.source_module,
            payload.related_object_type,
            payload.related_object_id,
            payload.note,
            result.marketplace,
            result.fee_rule_version,
            encode_json(payload.input.model_dump(mode="json")),
            encode_json(result.model_dump(mode="json")),
            payload.operator,
            created_at,
        ),
    )
    return get_snapshot(conn, calculation_id)


def get_snapshot(conn: Connection, calculation_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM profit_calculations WHERE calculation_id = ?",
        (calculation_id,),
    ).fetchone()
    data = row_to_dict(row)
    if not data:
        raise not_found("ProfitCalculation", calculation_id)
    return data


def list_snapshots(
    conn: Connection,
    *,
    related_object_id: str | None = None,
    source_module: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if related_object_id:
        clauses.append("related_object_id = ?")
        params.append(related_object_id)
    if source_module:
        clauses.append("source_module = ?")
        params.append(source_module)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    offset = (page - 1) * page_size
    total_row = conn.execute(f"SELECT COUNT(*) AS total FROM profit_calculations {where}", tuple(params)).fetchone()
    rows = conn.execute(
        f"""
        SELECT *
        FROM profit_calculations
        {where}
        ORDER BY id DESC
        LIMIT ? OFFSET ?
        """,
        (*params, page_size, offset),
    ).fetchall()
    total = int(total_row["total"] if total_row else 0)
    return {"items": rows_to_dicts(rows), "page": page, "page_size": page_size, "total": total}

