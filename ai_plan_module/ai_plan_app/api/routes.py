from __future__ import annotations

from http import HTTPStatus
from sqlite3 import Connection
from typing import Any

from fastapi import APIRouter, Depends

from ai_plan_app.api.deps import get_db
from ai_plan_app.core.responses import ok
from ai_plan_app.core.schemas import GenerateBatchPlansRequest, GeneratePlansRequest, GenerateSelectedPlansRequest, PatchPlanFieldsRequest, PlanActionRequest, RetryPlanRequest, SavePromptConfigRequest
from ai_plan_app.services import plans
from ai_plan_app.services import prompts
from ai_plan_app.services.repository import paginated_rows
from ai_plan_app.services.upstream import SellerSpriteModuleClient

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> Any:
    return ok({"service": "ai-plan-module", "status": "ok", "version": "0.1.0"})


@router.get("/upstream/health")
def upstream_health() -> Any:
    client = SellerSpriteModuleClient()
    return ok({"seller_sprite_module_base_url": client.base_url, "reachable": True})


@router.get("/upstream/batches")
def upstream_batches(
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "id",
    sort_order: str = "desc",
    site_code: str | None = None,
    owner_name: str | None = None,
    owner_initials: str | None = None,
    batch_status: str | None = None,
    has_candidates: bool | None = True,
) -> Any:
    return ok(
        SellerSpriteModuleClient().list_batches(
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
            site_code=site_code,
            owner_name=owner_name,
            owner_initials=owner_initials,
            batch_status=batch_status,
            has_candidates=has_candidates,
        )
    )


@router.get("/upstream/candidates")
def upstream_candidates(
    batch_id: str,
    page: int = 1,
    page_size: int = 50,
    candidate_status: str = "collected",
    sort_by: str = "id",
    sort_order: str = "asc",
) -> Any:
    return ok(
        SellerSpriteModuleClient().list_candidates(
            batch_id=batch_id,
            page=page,
            page_size=page_size,
            candidate_status=candidate_status,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.get("/prompt-configs")
def list_prompt_configs(conn: Connection = Depends(get_db)) -> Any:
    return ok({"items": prompts.list_prompt_configs(conn)})


@router.get("/prompt-configs/{prompt_version}")
def get_prompt_config(prompt_version: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(prompts.get_prompt_config(conn, prompt_version))


@router.put("/prompt-configs/{prompt_version}")
def save_prompt_config(prompt_version: str, payload: SavePromptConfigRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(
        prompts.save_prompt_config(
            conn,
            prompt_version=prompt_version,
            system_prompt=payload.system_prompt,
            operator=payload.operator,
            reason=payload.reason,
        )
    )


@router.post("/candidates/{candidate_id}/generate-plans")
def generate_plans_for_candidate(candidate_id: str, payload: GeneratePlansRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.generate_plans_for_candidate(conn, candidate_id, payload), status_code=HTTPStatus.CREATED)


@router.post("/batches/{batch_id}/generate-plans")
def generate_plans_for_batch(batch_id: str, payload: GenerateBatchPlansRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.generate_plans_for_batch(conn, batch_id, payload), status_code=HTTPStatus.CREATED)


@router.post("/batches/{batch_id}/generate-selected-plans")
def generate_plans_for_selected_candidates(batch_id: str, payload: GenerateSelectedPlansRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.generate_plans_for_selected_candidates(conn, batch_id, payload), status_code=HTTPStatus.CREATED)


@router.get("/product-plans")
def list_product_plans(
    batch_id: str | None = None,
    candidate_id: str | None = None,
    plan_status: str | None = None,
    tag: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
    conn: Connection = Depends(get_db),
) -> Any:
    return ok(
        plans.list_product_plans(
            conn,
            batch_id=batch_id,
            candidate_id=candidate_id,
            plan_status=plan_status,
            tag=tag,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.get("/product-plans/{plan_id}")
def get_product_plan(plan_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.get_product_plan(conn, plan_id))


@router.patch("/product-plans/{plan_id}")
def patch_product_plan(plan_id: str, payload: PatchPlanFieldsRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.patch_plan_fields(conn, plan_id, payload))


@router.post("/product-plans/{plan_id}/approve")
def approve_product_plan(plan_id: str, payload: PlanActionRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.approve_plan_for_next_round(conn, plan_id, payload))


@router.post("/product-plans/{plan_id}/retry")
def retry_product_plan(plan_id: str, payload: RetryPlanRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.retry_product_plan(conn, plan_id, payload), status_code=HTTPStatus.CREATED)


@router.delete("/product-plans/{plan_id}")
def delete_product_plan(plan_id: str, payload: PlanActionRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(plans.delete_product_plan(conn, plan_id, payload))


@router.get("/ai-records")
def list_ai_records(
    candidate_id: str | None = None,
    batch_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if candidate_id:
        clauses.append("candidate_id = ?")
        params.append(candidate_id)
    if batch_id:
        clauses.append("batch_id = ?")
        params.append(batch_id)
    return ok(paginated_rows(conn, "ai_records", where=" AND ".join(clauses), params=tuple(params), page=page, page_size=page_size))


@router.get("/exceptions")
def list_exceptions(page: int = 1, page_size: int = 50, conn: Connection = Depends(get_db)) -> Any:
    return ok(paginated_rows(conn, "exception_cases", page=page, page_size=page_size))


@router.get("/audit-logs")
def list_audit_logs(page: int = 1, page_size: int = 50, conn: Connection = Depends(get_db)) -> Any:
    return ok(paginated_rows(conn, "audit_logs", page=page, page_size=page_size))

