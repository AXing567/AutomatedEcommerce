from __future__ import annotations

from http import HTTPStatus
from sqlite3 import Connection
from typing import Any

from fastapi import APIRouter, Depends, Request

from compliance_app.api.deps import get_db
from compliance_app.core.errors import AppError
from compliance_app.core.responses import ok
from compliance_app.core.schemas import BatchRiskCandidateQuery, BatchRiskCheckRequest, ListingGateRequest, PromptConfigRequest, RiskCheckRequest, RiskReviewRequest
from compliance_app.services import batch, risk
from compliance_app.services import prompts
from compliance_app.services.repository import paginated_rows
from compliance_app.services.upstream import AIPlanModuleClient

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> Any:
    return ok({"service": "compliance-ip-module", "status": "ok", "version": "0.1.0"})


@router.get("/upstream/batches")
def list_upstream_batches(page: int = 1, page_size: int = 50, conn: Connection = Depends(get_db)) -> Any:
    client = AIPlanModuleClient()
    data = client.list_batches(page=page, page_size=page_size, sort_by="id", sort_order="desc", has_candidates=True)
    return ok({"upstream_base_url": client.base_url, **data})


@router.get("/prompt-configs/compliance-risk-check")
def get_compliance_prompt(conn: Connection = Depends(get_db)) -> Any:
    return ok(prompts.get_prompt_config(conn))


@router.put("/prompt-configs/compliance-risk-check")
def save_compliance_prompt(payload: PromptConfigRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(prompts.save_prompt_config(conn, system_prompt=payload.system_prompt, operator=payload.operator))


@router.post("/product-plans/{plan_id}/risk-check")
def run_risk_check(plan_id: str, payload: RiskCheckRequest, conn: Connection = Depends(get_db)) -> Any:
    if payload.plan_id and payload.plan_id != plan_id:
        raise AppError.validation_error("请求体 plan_id 与路径 plan_id 不一致", {"path_plan_id": plan_id, "body_plan_id": payload.plan_id})
    return ok(risk.run_risk_check(conn, plan_id, payload), status_code=HTTPStatus.CREATED)


@router.get("/batches/{batch_id}/risk-candidates")
def list_batch_risk_candidates(
    batch_id: str,
    plan_status: str = "manual_approved",
    page_size: int = 50,
    max_plans: int = 200,
    include_checked: bool = True,
    conn: Connection = Depends(get_db),
) -> Any:
    query = BatchRiskCandidateQuery(plan_status=plan_status, page_size=page_size, max_plans=max_plans, include_checked=include_checked)
    return ok(batch.list_risk_candidates(conn, batch_id, query))


@router.post("/batches/{batch_id}/risk-check")
def run_batch_risk_check(batch_id: str, payload: BatchRiskCheckRequest, request: Request, conn: Connection = Depends(get_db)) -> Any:
    return ok(
        batch.run_batch_risk_check(
            conn,
            batch_id,
            payload,
            database_url=getattr(request.app.state, "database_url", None),
        ),
        status_code=HTTPStatus.CREATED,
    )


@router.post("/product-plans/{plan_id}/risk-review")
def review_risk(plan_id: str, payload: RiskReviewRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(risk.review_risk(conn, plan_id, payload))


@router.post("/product-plans/{plan_id}/listing-gate")
def listing_gate(plan_id: str, payload: ListingGateRequest | None = None, conn: Connection = Depends(get_db)) -> Any:
    return ok(risk.ensure_listing_allowed(conn, plan_id, payload or ListingGateRequest()))


@router.get("/product-plans/{plan_id}/risk-state")
def get_plan_risk_state(plan_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(risk.get_plan_risk_state(conn, plan_id))


@router.get("/risk-states")
def list_risk_states(
    plan_id: str | None = None,
    plan_ids: str | None = None,
    candidate_id: str | None = None,
    risk_review_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if plan_id:
        clauses.append("plan_id = ?")
        params.append(plan_id)
    if plan_ids:
        ids = _csv_values(plan_ids)
        if ids:
            clauses.append(f"plan_id IN ({','.join('?' for _ in ids)})")
            params.extend(ids)
    if candidate_id:
        clauses.append("candidate_id = ?")
        params.append(candidate_id)
    if risk_review_status:
        clauses.append("risk_review_status = ?")
        params.append(risk_review_status)
    return ok(paginated_rows(conn, "plan_risk_states", where=" AND ".join(clauses), params=tuple(params), page=page, page_size=page_size))


@router.get("/risk-checks/{risk_check_id}")
def get_risk_check(risk_check_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(risk.get_risk_check(conn, risk_check_id))


@router.get("/risk-checks")
def list_risk_checks(
    plan_id: str | None = None,
    plan_ids: str | None = None,
    candidate_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if plan_id:
        clauses.append("plan_id = ?")
        params.append(plan_id)
    if plan_ids:
        ids = _csv_values(plan_ids)
        if ids:
            clauses.append(f"plan_id IN ({','.join('?' for _ in ids)})")
            params.extend(ids)
    if candidate_id:
        clauses.append("candidate_id = ?")
        params.append(candidate_id)
    return ok(paginated_rows(conn, "risk_checks", where=" AND ".join(clauses), params=tuple(params), page=page, page_size=page_size))


@router.get("/review-records")
def list_review_records(
    plan_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    conn: Connection = Depends(get_db),
) -> Any:
    where = "related_object_type = ?"
    params: list[Any] = ["ProductPlan"]
    if plan_id:
        where += " AND related_object_id = ?"
        params.append(plan_id)
    return ok(paginated_rows(conn, "review_records", where=where, params=tuple(params), page=page, page_size=page_size))


@router.get("/exceptions")
def list_exceptions(plan_ids: str | None = None, page: int = 1, page_size: int = 50, conn: Connection = Depends(get_db)) -> Any:
    where = ""
    params: list[Any] = []
    if plan_ids:
        ids = _csv_values(plan_ids)
        if ids:
            where = f"related_object_id IN ({','.join('?' for _ in ids)})"
            params.extend(ids)
    return ok(paginated_rows(conn, "exception_cases", where=where, params=tuple(params), page=page, page_size=page_size))


@router.get("/audit-logs")
def list_audit_logs(page: int = 1, page_size: int = 50, conn: Connection = Depends(get_db)) -> Any:
    return ok(paginated_rows(conn, "audit_logs", page=page, page_size=page_size))


def _csv_values(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]
