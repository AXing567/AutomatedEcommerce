from __future__ import annotations

from http import HTTPStatus
from sqlite3 import Connection
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request

from app.api.deps import get_db
from app.core.responses import ok
from app.core.schemas import (
    CreateBatchRequest,
    CreateCollectionTaskRequest,
    ImportCandidatesRequest,
    ReopenExceptionRequest,
    ResolveExceptionRequest,
    SellerSpriteCandidateCollectedCallback,
)
from app.services.repository import get_one, paginated_rows
from app.services import seller_sprite

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> Any:
    return ok({"service": "seller-sprite-module", "status": "ok", "version": "0.1.0"})


@router.post("/batches")
def create_batch(payload: CreateBatchRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(seller_sprite.create_batch(conn, payload), status_code=HTTPStatus.CREATED)


@router.get("/batches")
def list_batches(
    site_code: str | None = None,
    owner_name: str | None = None,
    owner_initials: str | None = None,
    batch_status: str | None = None,
    has_candidates: bool | None = None,
    page: int = 1,
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: str = Query(default="id", pattern="^(id|created_at|updated_at)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    conn: Connection = Depends(get_db),
) -> Any:
    return ok(
        seller_sprite.list_batch_summaries(
            conn,
            site_code=site_code,
            owner_name=owner_name,
            owner_initials=owner_initials,
            batch_status=batch_status,
            has_candidates=has_candidates,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.get("/batches/{batch_id}")
def get_batch(batch_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(seller_sprite.get_batch_detail(conn, batch_id))


@router.post("/batches/{batch_id}/seller-sprite-collection-tasks")
def create_collection_task(
    request: Request,
    background_tasks: BackgroundTasks,
    batch_id: str,
    payload: CreateCollectionTaskRequest,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    conn: Connection = Depends(get_db),
) -> Any:
    task = seller_sprite.create_collection_task(conn, batch_id, payload, idempotency_key=x_idempotency_key)
    conn.commit()
    background_tasks.add_task(
        seller_sprite.run_queued_collection_task,
        getattr(request.app.state, "database_url", None),
        task["integration_task_id"],
        operator=payload.operator,
    )
    return ok(task, status_code=HTTPStatus.ACCEPTED)


@router.get("/seller-sprite/collection-tasks/{task_id}")
def get_collection_task(task_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(seller_sprite._task_response(get_one(conn, "integration_tasks", "integration_task_id", task_id)))


@router.get("/seller-sprite/collection-tasks")
def list_collection_tasks(
    batch_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
    conn: Connection = Depends(get_db),
) -> Any:
    where = "related_object_type = 'Batch'"
    params: list[Any] = []
    if batch_id:
        where += " AND related_object_id = ?"
        params.append(batch_id)
    return ok(
        paginated_rows(
            conn,
            "integration_tasks",
            where=where,
            params=tuple(params),
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.post("/callbacks/seller-sprite/candidates-collected")
def seller_sprite_candidates_collected_callback(
    payload: SellerSpriteCandidateCollectedCallback,
    conn: Connection = Depends(get_db),
) -> Any:
    return ok(seller_sprite.process_seller_sprite_callback(conn, payload))


@router.post("/candidates/import")
def import_candidates(payload: ImportCandidatesRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(seller_sprite.import_candidates(conn, payload), status_code=HTTPStatus.CREATED)


@router.get("/candidates")
def list_candidates(
    batch_id: str | None = None,
    candidate_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if batch_id:
        clauses.append("batch_id = ?")
        params.append(batch_id)
    if candidate_status:
        clauses.append("candidate_status = ?")
        params.append(candidate_status)
    return ok(
        paginated_rows(
            conn,
            "candidates",
            where=" AND ".join(clauses),
            params=tuple(params),
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(get_one(conn, "candidates", "candidate_id", candidate_id))


@router.get("/exceptions")
def list_exceptions(
    exception_type: str | None = None,
    handling_status: str | None = None,
    related_object_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if exception_type:
        clauses.append("exception_type = ?")
        params.append(exception_type)
    if handling_status:
        clauses.append("handling_status = ?")
        params.append(handling_status)
    if related_object_id:
        clauses.append("related_object_id = ?")
        params.append(related_object_id)
    return ok(
        paginated_rows(
            conn,
            "exception_cases",
            where=" AND ".join(clauses),
            params=tuple(params),
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )


@router.get("/exceptions/{exception_id}")
def get_exception(exception_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(get_one(conn, "exception_cases", "exception_id", exception_id))


@router.post("/exceptions/{exception_id}/resolve")
def resolve_exception(exception_id: str, payload: ResolveExceptionRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(
        seller_sprite.resolve_exception(
            conn,
            exception_id,
            operator=payload.operator,
            resolved_action=payload.resolved_action,
            resolved_reason=payload.resolved_reason,
        )
    )


@router.post("/exceptions/{exception_id}/reopen")
def reopen_exception(exception_id: str, payload: ReopenExceptionRequest, conn: Connection = Depends(get_db)) -> Any:
    return ok(seller_sprite.reopen_exception(conn, exception_id, operator=payload.operator, reopen_reason=payload.reopen_reason))


@router.get("/audit-logs")
def list_audit_logs(
    related_object_id: str | None = None,
    related_object_type: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
    conn: Connection = Depends(get_db),
) -> Any:
    clauses: list[str] = []
    params: list[Any] = []
    if related_object_id:
        clauses.append("related_object_id = ?")
        params.append(related_object_id)
    if related_object_type:
        clauses.append("related_object_type = ?")
        params.append(related_object_type)
    return ok(
        paginated_rows(
            conn,
            "audit_logs",
            where=" AND ".join(clauses),
            params=tuple(params),
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    )
