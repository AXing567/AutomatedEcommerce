from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from ai_plan_app.core.enums import ErrorCode


@dataclass(slots=True)
class AppError(Exception):
    code: ErrorCode
    message: str
    status_code: int = HTTPStatus.BAD_REQUEST
    details: dict[str, Any] | None = None


def not_found(resource: str, resource_id: str) -> AppError:
    return AppError(
        code=ErrorCode.RESOURCE_NOT_FOUND,
        message=f"{resource} 不存在",
        status_code=HTTPStatus.NOT_FOUND,
        details={"resource": resource, "id": resource_id},
    )
