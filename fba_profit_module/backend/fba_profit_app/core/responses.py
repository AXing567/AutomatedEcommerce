from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from fba_profit_app.core.errors import AppError


def request_id() -> str:
    return f"REQ_{datetime.now(UTC).strftime('%Y%m%d')}_{uuid4().hex[:8].upper()}"


def ok(data: Any = None, *, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": True,
            "data": jsonable_encoder(data, custom_encoder={Decimal: float}),
            "error": None,
            "request_id": request_id(),
        },
    )


async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "data": None,
            "error": {"code": exc.code, "message": exc.message, "details": exc.details},
            "request_id": request_id(),
        },
    )


def validation_error_response(details: Any) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "data": None,
            "error": {"code": "VALIDATION_ERROR", "message": "请求字段校验失败", "details": jsonable_encoder(details)},
            "request_id": request_id(),
        },
    )
