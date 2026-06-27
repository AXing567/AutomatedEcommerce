from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse

from compliance_app.core.errors import AppError


def request_id() -> str:
    return f"REQ_{datetime.now(UTC).strftime('%Y%m%d')}_{uuid4().hex[:8].upper()}"


def ok(data: Any = None, *, status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"success": True, "data": data, "error": None, "request_id": request_id()})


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


async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "data": None,
            "error": {"code": "INTERNAL_SERVER_ERROR", "message": str(exc), "details": None},
            "request_id": request_id(),
        },
    )


def validation_error_response(details: Any) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "data": None,
            "error": {"code": "VALIDATION_ERROR", "message": "请求字段校验失败", "details": details},
            "request_id": request_id(),
        },
    )
