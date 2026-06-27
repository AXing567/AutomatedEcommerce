from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from typing import Any

from compliance_app.core.enums import ErrorCode
from compliance_app.core.errors import AppError
from compliance_app.core.settings import ai_plan_module_base_url


class AIPlanModuleClient:
    def __init__(self, base_url: str | None = None, timeout_seconds: int = 20) -> None:
        self.base_url = (base_url or ai_plan_module_base_url()).rstrip("/")
        self.timeout_seconds = timeout_seconds

    def list_product_plans(
        self,
        *,
        batch_id: str,
        plan_status: str = "manual_approved",
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "id",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        return self._get_json(
            "/api/v1/product-plans",
            {
                "batch_id": batch_id,
                "plan_status": plan_status,
                "page": page,
                "page_size": page_size,
                "sort_by": sort_by,
                "sort_order": sort_order,
            },
        )

    def list_batches(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "id",
        sort_order: str = "desc",
        has_candidates: bool | None = True,
    ) -> dict[str, Any]:
        return self._get_json(
            "/api/v1/upstream/batches",
            {
                "page": page,
                "page_size": page_size,
                "sort_by": sort_by,
                "sort_order": sort_order,
                "has_candidates": has_candidates,
            },
        )

    def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query = urllib.parse.urlencode({key: value for key, value in params.items() if value is not None})
        url = f"{self.base_url}{path}?{query}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise AppError(
                code=ErrorCode.UPSTREAM_QUERY_FAILED,
                message="读取 AI 定方案模块失败",
                status_code=HTTPStatus.BAD_GATEWAY,
                details={"url": url, "reason": str(exc)},
            ) from exc
        if not body.get("success", False):
            error = body.get("error") or {}
            raise AppError(
                code=ErrorCode.UPSTREAM_QUERY_FAILED,
                message=error.get("message") or "AI 定方案模块返回失败",
                status_code=HTTPStatus.BAD_GATEWAY,
                details={"url": url, "upstream_error": error},
            )
        return body.get("data") or {}
