from __future__ import annotations

from http import HTTPStatus
from typing import Any

import httpx

from ai_plan_app.core.enums import ErrorCode
from ai_plan_app.core.errors import AppError
from ai_plan_app.core.schemas import UpstreamBatch, UpstreamCandidate
from ai_plan_app.core.settings import seller_sprite_module_base_url


class SellerSpriteModuleClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or seller_sprite_module_base_url()).rstrip("/")

    def get_candidate(self, candidate_id: str) -> UpstreamCandidate:
        data = self._get(f"/api/v1/candidates/{candidate_id}")
        return UpstreamCandidate(**data)

    def get_batch(self, batch_id: str) -> UpstreamBatch:
        data = self._get(f"/api/v1/batches/{batch_id}")
        return UpstreamBatch(**data)

    def list_batches(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "id",
        sort_order: str = "desc",
        site_code: str | None = None,
        owner_name: str | None = None,
        owner_initials: str | None = None,
        batch_status: str | None = None,
        has_candidates: bool | None = True,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "page": page,
            "page_size": page_size,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        optional_params = {
            "site_code": site_code,
            "owner_name": owner_name,
            "owner_initials": owner_initials,
            "batch_status": batch_status,
            "has_candidates": has_candidates,
        }
        params.update({key: value for key, value in optional_params.items() if value is not None})
        return self._get("/api/v1/batches", params=params)

    def list_candidates(
        self,
        *,
        batch_id: str,
        page: int = 1,
        page_size: int = 50,
        candidate_status: str = "collected",
        sort_by: str = "id",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        return self._get(
            "/api/v1/candidates",
            params={
                "batch_id": batch_id,
                "candidate_status": candidate_status,
                "page": page,
                "page_size": page_size,
                "sort_by": sort_by,
                "sort_order": sort_order,
            },
        )

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = self.base_url + path
        try:
            response = httpx.get(url, params=params, timeout=30, trust_env=False)
        except httpx.HTTPError as exc:
            raise AppError(
                code=ErrorCode.UPSTREAM_QUERY_FAILED,
                message="卖家精灵模块接口请求失败",
                status_code=HTTPStatus.BAD_GATEWAY,
                details={"url": url, "error": str(exc)},
            ) from exc
        if response.status_code >= 400:
            raise AppError(
                code=ErrorCode.UPSTREAM_QUERY_FAILED,
                message="卖家精灵模块接口返回错误",
                status_code=HTTPStatus.BAD_GATEWAY,
                details={"url": url, "status_code": response.status_code, "body": response.text[:500]},
            )
        body = response.json()
        if not body.get("success"):
            raise AppError(
                code=ErrorCode.UPSTREAM_QUERY_FAILED,
                message="卖家精灵模块接口返回失败",
                status_code=HTTPStatus.BAD_GATEWAY,
                details={"url": url, "error": body.get("error")},
            )
        return body["data"]
