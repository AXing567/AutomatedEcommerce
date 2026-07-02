from __future__ import annotations

import sqlite3
from http import HTTPStatus
from datetime import UTC, datetime
from typing import Any

from app.core.database import encode_json, row_to_dict, rows_to_dicts
from app.core.enums import BatchStatus, CandidateStatus, ErrorCode, ExceptionLevel, IntegrationTaskStatus
from app.core.errors import AppError
from app.core.schemas import (
    CandidateInput,
    CreateBatchRequest,
    CreateCollectionTaskRequest,
    ImportCandidatesRequest,
    SelectionCriteria,
    SellerSpriteCandidateCollectedCallback,
)
from app.core.time import now_iso
from app.services.adapters import (
    CredentialMissingError,
    MockSellerSpriteAdapter,
    SellerSpriteHTTPClient,
    SellerSpriteCollectionResult,
    SellerSpriteSelectionAdapter,
    load_credentials,
)
from app.services.audit import create_audit_log, create_exception_case
from app.services.ids import generate_business_id
from app.services.repository import get_one


def create_batch(conn: sqlite3.Connection, payload: CreateBatchRequest) -> dict[str, Any]:
    now = now_iso()
    batch_id = generate_business_id(conn, "batches", site_code=payload.site_code)
    conn.execute(
        """
        INSERT INTO batches (
            batch_id, site_code, store_name, brand_name, owner_name,
            owner_initials, selection_criteria, default_ad_rate, profit_threshold,
            default_purchase_quantity, batch_status, created_by, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            batch_id,
            payload.site_code,
            payload.store_name,
            payload.brand_name,
            payload.owner_name,
            payload.owner_initials,
            encode_json(payload.selection_criteria),
            payload.default_ad_rate,
            payload.profit_threshold,
            payload.default_purchase_quantity,
            BatchStatus.CREATED,
            payload.created_by,
            now,
            now,
        ),
    )
    create_audit_log(
        conn,
        operator_name=payload.created_by,
        action_type="create_batch",
        related_object_type="Batch",
        related_object_id=batch_id,
        action_reason="创建卖家精灵选品批次",
    )
    return get_one(conn, "batches", "batch_id", batch_id)


def import_candidates(conn: sqlite3.Connection, payload: ImportCandidatesRequest, *, operator: str = "system") -> list[dict[str, Any]]:
    batch = get_one(conn, "batches", "batch_id", payload.batch_id)
    return [_upsert_candidate(conn, batch=batch, item=item, operator=operator) for item in payload.candidates]


def create_collection_task(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: CreateCollectionTaskRequest,
    adapter: Any | None = None,
    *,
    idempotency_key: str | None = None,
    run_immediately: bool = False,
) -> dict[str, Any]:
    batch = get_one(conn, "batches", "batch_id", batch_id)
    if idempotency_key:
        existing = conn.execute(
            "SELECT * FROM integration_tasks WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing:
            existing_task = row_to_dict(existing) or {}
            if existing_task.get("related_object_id") != batch_id:
                raise AppError(
                    code=ErrorCode.IDEMPOTENCY_CONFLICT,
                    message="幂等键已被其他批次使用",
                    status_code=HTTPStatus.CONFLICT,
                    details={"idempotency_key": idempotency_key, "batch_id": batch_id},
                )
            return _task_response(existing_task)
    now = now_iso()
    task_id = generate_business_id(conn, "integration_tasks")
    request_payload = {
        "batch_id": batch_id,
        "site_code": batch["site_code"],
        "mode": payload.mode,
        "keyword_or_node": payload.keyword_or_node,
        "market_id": payload.market_id,
        "table": payload.table,
        "month": payload.month,
        "page_count": payload.page_count,
        "page_size": payload.page_size,
        "top_n": payload.top_n,
        "new_release_num": payload.new_release_num,
        "select_index": payload.select_index,
        "credential_file": payload.credential_file,
        "use_cookie_cache": payload.use_cookie_cache,
        "force_login": payload.force_login,
        "mock_count": payload.mock_count,
        "include_incomplete": payload.include_incomplete,
        "criteria": payload.criteria.model_dump(),
    }
    conn.execute(
        """
        INSERT INTO integration_tasks (
            integration_task_id, adapter_name, task_type, related_object_type,
            related_object_id, request_payload, response_payload, task_status, idempotency_key,
            retry_count, max_retry_count, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task_id,
            "SellerSpriteAdapter.real" if payload.mode == "real" else "SellerSpriteAdapter.mock",
            "seller_sprite_selection",
            "Batch",
            batch_id,
            encode_json(request_payload),
            encode_json({}),
            IntegrationTaskStatus.QUEUED,
            idempotency_key,
            0,
            3,
            now,
            now,
        ),
    )
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="create_seller_sprite_selection_task",
        related_object_type="IntegrationTask",
        related_object_id=task_id,
        action_reason="创建卖家精灵选品任务",
    )
    conn.execute(
        "UPDATE batches SET batch_status = ?, updated_at = ? WHERE batch_id = ?",
        (BatchStatus.COLLECTING, now, batch_id),
    )
    task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
    if run_immediately or adapter is not None:
        selected_adapter = adapter or _adapter_for_payload(payload)
        _run_collection_task(conn, task_id, selected_adapter, operator=payload.operator)
        task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
    return _task_response(task)


def run_queued_collection_task(
    database_url: str | None,
    task_id: str,
    *,
    adapter: Any | None = None,
    operator: str = "system",
) -> None:
    from app.core.database import get_connection

    with get_connection(database_url) as conn:
        try:
            task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
            request_payload = task["request_payload"]
            selected_adapter = adapter or _adapter_for_request_payload(request_payload)
            _run_collection_task(conn, task_id, selected_adapter, operator=operator)
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def _adapter_for_payload(payload: CreateCollectionTaskRequest) -> Any:
    return (
        SellerSpriteSelectionAdapter(SellerSpriteHTTPClient(use_cookie_cache=payload.use_cookie_cache))
        if payload.mode == "real"
        else MockSellerSpriteAdapter()
    )


def _adapter_for_request_payload(request_payload: dict[str, Any]) -> Any:
    return (
        SellerSpriteSelectionAdapter(SellerSpriteHTTPClient(use_cookie_cache=bool(request_payload.get("use_cookie_cache", True))))
        if request_payload.get("mode") == "real"
        else MockSellerSpriteAdapter()
    )


def _task_response(task: dict[str, Any]) -> dict[str, Any]:
    return {**task, "collection_task_id": task["integration_task_id"], "status": task["task_status"]}


def run_collection_task_inline(
    conn: sqlite3.Connection,
    task_id: str,
    adapter: Any | None = None,
    *,
    operator: str = "system",
) -> dict[str, Any]:
    task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
    request_payload = task["request_payload"]
    selected_adapter = adapter or _adapter_for_request_payload(request_payload)
    _run_collection_task(conn, task_id, selected_adapter, operator=operator)
    return _task_response(get_one(conn, "integration_tasks", "integration_task_id", task_id))


def get_batch_detail(conn: sqlite3.Connection, batch_id: str) -> dict[str, Any]:
    batch = get_one(conn, "batches", "batch_id", batch_id)
    stats = conn.execute(
        """
        SELECT
            COUNT(*) AS candidate_count,
            SUM(CASE WHEN candidate_status = 'collected' THEN 1 ELSE 0 END) AS collected_count,
            SUM(CASE WHEN candidate_status = 'data_incomplete' THEN 1 ELSE 0 END) AS incomplete_count
        FROM candidates WHERE batch_id = ?
        """,
        (batch_id,),
    ).fetchone()
    batch["stats"] = dict(stats)
    return batch


def list_batch_summaries(
    conn: sqlite3.Connection,
    *,
    site_code: str | None = None,
    owner_name: str | None = None,
    owner_initials: str | None = None,
    batch_status: str | None = None,
    has_candidates: bool | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "id",
    sort_order: str = "desc",
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if site_code:
        clauses.append("b.site_code = ?")
        params.append(site_code.upper())
    if owner_name:
        clauses.append("b.owner_name = ?")
        params.append(owner_name)
    if owner_initials:
        clauses.append("b.owner_initials = ?")
        params.append(owner_initials.upper())
    if batch_status:
        clauses.append("b.batch_status = ?")
        params.append(_normalize_batch_status_filter(batch_status))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    having_sql = "HAVING COUNT(c.id) > 0" if has_candidates is True else ""
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    offset = (page - 1) * page_size
    sort_column = sort_by if sort_by in {"id", "created_at", "updated_at"} else "id"
    direction = "ASC" if sort_order.lower() == "asc" else "DESC"
    base_sql = f"""
        FROM batches b
        LEFT JOIN candidates c ON c.batch_id = b.batch_id
        {where_sql}
        GROUP BY b.id
        {having_sql}
    """
    total = conn.execute(
        f"SELECT COUNT(*) AS total FROM (SELECT b.id {base_sql}) AS batch_summary",
        tuple(params),
    ).fetchone()["total"]
    rows = conn.execute(
        f"""
        SELECT
            b.id,
            b.batch_id,
            b.site_code,
            b.store_name,
            b.brand_name,
            b.owner_name,
            b.owner_initials,
            b.batch_status,
            COUNT(c.id) AS candidate_count,
            COALESCE(SUM(CASE WHEN c.candidate_status = ? THEN 1 ELSE 0 END), 0) AS collected_count,
            b.created_at,
            b.updated_at
        {base_sql}
        ORDER BY b.{sort_column} {direction}, b.id {direction}
        LIMIT ? OFFSET ?
        """,
        (CandidateStatus.COLLECTED, *params, page_size, offset),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item.pop("id", None)
        items.append(item)
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def list_candidates(conn: sqlite3.Connection, *, batch_id: str | None = None) -> list[dict[str, Any]]:
    if batch_id:
        rows = conn.execute("SELECT * FROM candidates WHERE batch_id = ? ORDER BY id ASC", (batch_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM candidates ORDER BY id DESC").fetchall()
    return rows_to_dicts(rows)


def _normalize_batch_status_filter(value: str) -> str:
    normalized = value.strip().lower()
    aliases = {
        "failed": BatchStatus.COLLECT_FAILED,
        "collect_failed": BatchStatus.COLLECT_FAILED,
    }
    return str(aliases.get(normalized, normalized))


def list_tasks(conn: sqlite3.Connection, *, batch_id: str | None = None) -> list[dict[str, Any]]:
    if batch_id:
        rows = conn.execute(
            "SELECT * FROM integration_tasks WHERE related_object_type = 'Batch' AND related_object_id = ? ORDER BY id DESC",
            (batch_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM integration_tasks ORDER BY id DESC").fetchall()
    return rows_to_dicts(rows)


def process_seller_sprite_callback(
    conn: sqlite3.Connection,
    payload: SellerSpriteCandidateCollectedCallback,
) -> dict[str, Any]:
    task = get_one(conn, "integration_tasks", "integration_task_id", payload.collection_task_id)
    batch = get_one(conn, "batches", "batch_id", payload.batch_id)
    if task["related_object_id"] != payload.batch_id:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="回调任务与批次不匹配",
            status_code=HTTPStatus.BAD_REQUEST,
            details={"collection_task_id": payload.collection_task_id, "batch_id": payload.batch_id},
        )

    now = now_iso()
    if payload.status in {IntegrationTaskStatus.SUCCESS, IntegrationTaskStatus.PARTIAL_SUCCESS}:
        saved = [_upsert_candidate(conn, batch=batch, item=item, operator=payload.operator) for item in payload.items]
        conn.execute(
            """
            UPDATE integration_tasks
            SET task_status = ?, response_payload = ?, finished_at = ?, updated_at = ?
            WHERE integration_task_id = ?
            """,
            (
                payload.status,
                encode_json({"saved_count": len(saved), "callback_item_count": len(payload.items)}),
                now,
                now,
                payload.collection_task_id,
            ),
        )
        conn.execute(
            "UPDATE batches SET batch_status = ?, updated_at = ? WHERE batch_id = ?",
            (BatchStatus.COLLECTED, now, payload.batch_id),
        )
        create_audit_log(
            conn,
            operator_name=payload.operator,
            action_type="seller_sprite_candidates_collected_callback",
            related_object_type="IntegrationTask",
            related_object_id=payload.collection_task_id,
            field_name="task_status",
            new_value=payload.status,
            action_reason="卖家精灵候选品采集回调",
        )
        return {"collection_task_id": payload.collection_task_id, "saved_count": len(saved), "status": payload.status}

    error = RuntimeError(payload.error_message or "卖家精灵回调返回失败")
    _mark_collection_failed(conn, task_id=payload.collection_task_id, exc=error, exception_reason=str(error))
    return {"collection_task_id": payload.collection_task_id, "saved_count": 0, "status": IntegrationTaskStatus.FAILED}


def resolve_exception(
    conn: sqlite3.Connection,
    exception_id: str,
    *,
    operator: str,
    resolved_action: str,
    resolved_reason: str,
) -> dict[str, Any]:
    exception_case = get_one(conn, "exception_cases", "exception_id", exception_id)
    now = now_iso()
    conn.execute(
        """
        UPDATE exception_cases
        SET handling_status = ?, resolved_action = ?, resolved_reason = ?,
            resolved_by = ?, closed_at = ?, updated_at = ?
        WHERE exception_id = ?
        """,
        ("resolved", resolved_action, resolved_reason, operator, now, now, exception_id),
    )
    create_audit_log(
        conn,
        operator_name=operator,
        action_type="resolve_exception",
        related_object_type="ExceptionCase",
        related_object_id=exception_id,
        field_name="handling_status",
        old_value=exception_case["handling_status"],
        new_value="resolved",
        action_reason=resolved_reason,
    )
    return get_one(conn, "exception_cases", "exception_id", exception_id)


def reopen_exception(conn: sqlite3.Connection, exception_id: str, *, operator: str, reopen_reason: str) -> dict[str, Any]:
    exception_case = get_one(conn, "exception_cases", "exception_id", exception_id)
    now = now_iso()
    conn.execute(
        """
        UPDATE exception_cases
        SET handling_status = ?, resolved_action = NULL, resolved_reason = NULL,
            resolved_by = NULL, closed_at = NULL, updated_at = ?
        WHERE exception_id = ?
        """,
        ("open", now, exception_id),
    )
    create_audit_log(
        conn,
        operator_name=operator,
        action_type="reopen_exception",
        related_object_type="ExceptionCase",
        related_object_id=exception_id,
        field_name="handling_status",
        old_value=exception_case["handling_status"],
        new_value="open",
        action_reason=reopen_reason,
    )
    return get_one(conn, "exception_cases", "exception_id", exception_id)


def _run_collection_task(conn: sqlite3.Connection, task_id: str, adapter: Any, *, operator: str) -> None:
    task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
    if task["task_status"] in {IntegrationTaskStatus.SUCCESS, IntegrationTaskStatus.FAILED, IntegrationTaskStatus.CANCELLED}:
        return
    batch = get_one(conn, "batches", "batch_id", task["related_object_id"])
    started_at = now_iso()
    conn.execute(
        "UPDATE integration_tasks SET task_status = ?, started_at = ?, updated_at = ? WHERE integration_task_id = ?",
        (IntegrationTaskStatus.RUNNING, started_at, started_at, task_id),
    )
    conn.execute(
        "UPDATE batches SET batch_status = ?, updated_at = ? WHERE batch_id = ?",
        (BatchStatus.COLLECTING, started_at, batch["batch_id"]),
    )
    try:
        request_payload = task["request_payload"]
        credentials = None
        if request_payload.get("mode") == "real":
            credentials = load_credentials(request_payload.get("credential_file"))
        criteria = SelectionCriteria(**(request_payload.get("criteria") or {}))
        result: SellerSpriteCollectionResult = adapter.collect_candidates(
            site_code=batch["site_code"],
            mock_count=int(request_payload.get("mock_count", 20)),
            include_incomplete=bool(request_payload.get("include_incomplete", False)),
            keyword_or_node=str(request_payload.get("keyword_or_node") or ""),
            market_id=str(request_payload.get("market_id") or "1"),
            table=str(request_payload.get("table") or "bsr_sales_nearly"),
            month=str(request_payload.get("month") or "210001"),
            page_count=int(request_payload.get("page_count") or 1),
            page_size=int(request_payload.get("page_size") or request_payload.get("top_n") or 50),
            top_n=int(request_payload.get("top_n") or 100),
            new_release_num=request_payload.get("new_release_num"),
            select_index=int(request_payload.get("select_index") or 0),
            credentials=credentials,
            force_login=bool(request_payload.get("force_login", False)),
            criteria=criteria,
        )
        filtered_candidates, filter_meta = _filter_candidates(result.candidates, criteria)
        saved = [_upsert_candidate(conn, batch=batch, item=item, operator=operator) for item in filtered_candidates]
        finished_at = now_iso()
        conn.execute(
            """
            UPDATE integration_tasks
            SET task_status = ?, response_payload = ?, finished_at = ?, updated_at = ?
            WHERE integration_task_id = ?
            """,
            (
                IntegrationTaskStatus.SUCCESS,
                encode_json(
                    {
                        "raw_count": result.raw_count,
                        "fetched_count": len(result.candidates),
                        "saved_count": len(saved),
                        "filtered_out_count": len(result.candidates) - len(filtered_candidates),
                        "criteria": criteria.model_dump(),
                        **filter_meta,
                        "meta": result.meta,
                    }
                ),
                finished_at,
                finished_at,
                task_id,
            ),
        )
        conn.execute(
            "UPDATE batches SET batch_status = ?, updated_at = ? WHERE batch_id = ?",
            (BatchStatus.COLLECTED, finished_at, batch["batch_id"]),
        )
    except CredentialMissingError as exc:
        _mark_collection_failed(conn, task_id=task_id, exc=exc, exception_reason=str(exc))
    except Exception as exc:
        _mark_collection_failed(conn, task_id=task_id, exc=exc, exception_reason=str(exc))


def _mark_collection_failed(conn: sqlite3.Connection, *, task_id: str, exc: Exception, exception_reason: str) -> None:
    failed_at = now_iso()
    task = get_one(conn, "integration_tasks", "integration_task_id", task_id)
    error_code = _seller_sprite_error_code(exc)
    create_exception_case(
        conn,
        exception_type=error_code,
        exception_pool="数据采集失败池",
        related_object_type="IntegrationTask",
        related_object_id=task_id,
        exception_level=ExceptionLevel.ERROR,
        exception_reason=exception_reason,
        suggested_action="检查卖家精灵账号、Cookie或接口参数后重试采集任务",
    )
    conn.execute(
        """
        UPDATE integration_tasks
        SET task_status = ?, error_message = ?, finished_at = ?, updated_at = ?
        WHERE integration_task_id = ?
        """,
        (IntegrationTaskStatus.FAILED, str(exc), failed_at, failed_at, task_id),
    )
    if task["related_object_type"] == "Batch":
        conn.execute(
            "UPDATE batches SET batch_status = ?, updated_at = ? WHERE batch_id = ?",
            (BatchStatus.COLLECT_FAILED, failed_at, task["related_object_id"]),
        )


def _seller_sprite_error_code(exc: Exception) -> ErrorCode:
    message = str(exc).lower()
    if isinstance(exc, CredentialMissingError) or "登录" in message or "认证" in message or "auth" in message:
        return ErrorCode.SELLER_SPRITE_AUTH_FAILED
    if "429" in message or "rate limit" in message or "频率" in message or "限流" in message:
        return ErrorCode.SELLER_SPRITE_RATE_LIMITED
    return ErrorCode.SELLER_SPRITE_QUERY_FAILED


def _upsert_candidate(conn: sqlite3.Connection, *, batch: dict[str, Any], item: CandidateInput, operator: str) -> dict[str, Any]:
    item, missing_required_fields = _normalize_candidate_input(item)
    existing = conn.execute(
        "SELECT * FROM candidates WHERE batch_id = ? AND competitor_asin = ?",
        (batch["batch_id"], item.competitor_asin),
    ).fetchone()
    now = now_iso()
    is_complete = not missing_required_fields
    candidate_status = CandidateStatus.COLLECTED if is_complete else CandidateStatus.DATA_INCOMPLETE
    if existing:
        candidate = row_to_dict(existing) or {}
        conn.execute(
            """
            UPDATE candidates
            SET competitor_url = ?, competitor_title = ?, competitor_main_image_url = ?,
                competitor_brand = ?, competitor_bsr_rank = ?, competitor_bsr_growth_value = ?,
                competitor_bsr_growth_rate = ?, competitor_category_tree = ?, competitor_price = ?,
                competitor_currency = ?, competitor_bullet_points = ?, competitor_pcs_count = ?,
                competitor_length_cm = ?, competitor_width_cm = ?, competitor_height_cm = ?,
                monthly_sales = ?, monthly_sales_growth_rate = ?, monthly_revenue = ?,
                variation_count = ?, package_weight_g = ?,
                package_length_cm = ?, package_width_cm = ?, package_height_cm = ?,
                package_size_tier = ?,
                review_count = ?, rating = ?, seller_name = ?, seller_location = ?,
                fulfillment_type = ?, listing_date = ?, raw_payload = ?,
                source_platform = ?, data_collected_at = ?, candidate_status = ?, updated_at = ?
            WHERE candidate_id = ?
            """,
            _candidate_values(item, candidate_status, now) + (candidate["candidate_id"],),
        )
        candidate_id = candidate["candidate_id"]
        action_type = "update_candidate"
    else:
        candidate_id = generate_business_id(conn, "candidates", batch_id=batch["batch_id"])
        conn.execute(
            """
            INSERT INTO candidates (
                candidate_id, batch_id, competitor_asin, competitor_url,
                competitor_title, competitor_main_image_url, competitor_brand,
                competitor_bsr_rank, competitor_bsr_growth_value,
                competitor_bsr_growth_rate, competitor_category_tree, competitor_price,
                competitor_currency, competitor_bullet_points, competitor_pcs_count,
                competitor_length_cm, competitor_width_cm, competitor_height_cm,
                monthly_sales, monthly_sales_growth_rate, monthly_revenue,
                variation_count, package_weight_g,
                package_length_cm, package_width_cm, package_height_cm,
                package_size_tier,
                review_count, rating, seller_name, seller_location,
                fulfillment_type, listing_date, raw_payload,
                source_platform, data_collected_at, candidate_status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (candidate_id, batch["batch_id"], item.competitor_asin)
            + _candidate_values(item, candidate_status, now)[:-1]
            + (now, now),
        )
        action_type = "create_candidate"
    create_audit_log(
        conn,
        operator_name=operator,
        action_type=action_type,
        related_object_type="Candidate",
        related_object_id=candidate_id,
        field_name="candidate_status",
        new_value=candidate_status,
        action_reason="卖家精灵采集/导入候选品",
    )
    if candidate_status == CandidateStatus.DATA_INCOMPLETE:
        create_exception_case(
            conn,
            exception_type=ErrorCode.CANDIDATE_REQUIRED_FIELD_MISSING,
            exception_pool="数据不完整池",
            related_object_type="Candidate",
            related_object_id=candidate_id,
            exception_level=ExceptionLevel.WARNING,
            exception_reason=f"候选品缺少关键字段：{','.join(missing_required_fields)}，不能自动进入AI定方案",
            suggested_action="补充竞品ASIN、标题和主图后重新触发AI定方案",
        )
    return get_one(conn, "candidates", "candidate_id", candidate_id)


def _normalize_candidate_input(item: CandidateInput) -> tuple[CandidateInput, list[str]]:
    missing: list[str] = []
    if not item.competitor_asin.strip():
        missing.append("competitor_asin")
        raw_fingerprint = abs(hash(encode_json(item.raw_payload or item.model_dump()))) % 100000000
        item.competitor_asin = f"UNKNOWN_{raw_fingerprint}"
    if not item.competitor_title.strip():
        missing.append("competitor_title")
    if not item.competitor_main_image_url.strip():
        missing.append("competitor_main_image_url")
    if not item.competitor_url.strip():
        item.competitor_url = f"https://www.amazon.com/dp/{item.competitor_asin}"
    return item, missing


def _candidate_values(item: CandidateInput, candidate_status: CandidateStatus, now: str) -> tuple[Any, ...]:
    return (
        item.competitor_url,
        item.competitor_title,
        item.competitor_main_image_url,
        item.competitor_brand,
        item.competitor_bsr_rank,
        item.competitor_bsr_growth_value,
        item.competitor_bsr_growth_rate,
        item.competitor_category_tree,
        item.competitor_price,
        item.competitor_currency,
        encode_json(item.competitor_bullet_points),
        item.competitor_pcs_count,
        item.competitor_length_cm,
        item.competitor_width_cm,
        item.competitor_height_cm,
        item.monthly_sales,
        item.monthly_sales_growth_rate,
        item.monthly_revenue,
        item.variation_count,
        item.package_weight_g,
        item.package_length_cm,
        item.package_width_cm,
        item.package_height_cm,
        item.package_size_tier,
        item.review_count,
        item.rating,
        item.seller_name,
        item.seller_location,
        item.fulfillment_type,
        item.listing_date,
        encode_json(item.raw_payload),
        item.source_platform,
        now,
        candidate_status,
        now,
    )


def _filter_candidates(
    candidates: list[CandidateInput],
    criteria: SelectionCriteria,
) -> tuple[list[CandidateInput], dict[str, Any]]:
    passed: list[CandidateInput] = []
    missing_field_counts: dict[str, int] = {}
    filtered_reason_counts: dict[str, int] = {}

    checks = [
        ("monthly_sales", "月销量", criteria.monthly_sales_min, criteria.monthly_sales_max, False),
        ("monthly_revenue", "月销售额", criteria.monthly_revenue_min, criteria.monthly_revenue_max, False),
        ("monthly_sales", "子体销量", criteria.sub_sales_min, criteria.sub_sales_max, False),
        (
            "monthly_sales_growth_rate",
            "月销量增长率",
            criteria.monthly_sales_growth_rate_min,
            criteria.monthly_sales_growth_rate_max,
            True,
        ),
        ("competitor_price", "价格", criteria.price_min, criteria.price_max, False),
        ("review_count", "评分数", criteria.review_count_min, criteria.review_count_max, False),
        ("rating", "评分值", criteria.rating_value_min or criteria.rating_min, criteria.rating_value_max or criteria.rating_max, False),
        ("variation_count", "变体数", criteria.variation_count_min, criteria.variation_count_max, False),
        ("package_weight_g", "包装重量", criteria.package_weight_min_g, criteria.package_weight_max_g, False),
        ("competitor_bsr_rank", "BSR", criteria.bsr_rank_min, criteria.bsr_rank_max, False),
        ("competitor_bsr_rank", "小类BSR", criteria.sub_bsr_rank_min, criteria.sub_bsr_rank_max, False),
        ("competitor_bsr_growth_value", "BSR增长数", criteria.bsr_growth_value_min, criteria.bsr_growth_value_max, False),
        ("competitor_bsr_growth_rate", "BSR增长率", criteria.bsr_growth_rate_min, criteria.bsr_growth_rate_max, True),
    ]

    for item in candidates:
        reasons: list[str] = []
        missing_fields: list[str] = []
        for field_name, label, min_value, max_value, is_percent in checks:
            value = getattr(item, field_name)
            if value is None:
                if min_value is not None or max_value is not None:
                    missing_fields.append(field_name)
                    missing_field_counts[field_name] = missing_field_counts.get(field_name, 0) + 1
                    if not criteria.missing_values_pass:
                        reasons.append(f"缺少{label}")
                continue
            compare_value = _normalize_percent(value) if is_percent else float(value)
            if min_value is not None and compare_value < float(min_value):
                reasons.append(f"{label}低于{min_value}")
            if max_value is not None and compare_value > float(max_value):
                reasons.append(f"{label}高于{max_value}")

        _apply_text_filters(item, criteria, reasons)
        _apply_set_filters(item, criteria, reasons, missing_fields, missing_field_counts)
        _apply_listing_age_filter(item, criteria, reasons, missing_fields, missing_field_counts)

        if reasons:
            for reason in reasons:
                filtered_reason_counts[reason] = filtered_reason_counts.get(reason, 0) + 1
            continue

        item.raw_payload = {
            **item.raw_payload,
            "_selection_screening": {
                "passed": True,
                "missing_fields": missing_fields,
                "criteria": criteria.model_dump(),
            },
        }
        passed.append(item)

    return passed, {"missing_field_counts": missing_field_counts, "filtered_reason_counts": filtered_reason_counts}


def _normalize_percent(value: float | int) -> float:
    normalized = float(value)
    if -1 < normalized < 1 and normalized != 0:
        return normalized * 100
    return normalized


def _apply_text_filters(item: CandidateInput, criteria: SelectionCriteria, reasons: list[str]) -> None:
    title = (item.competitor_title or "").lower()
    brand = (item.competitor_brand or "").lower()
    seller = (item.seller_name or "").lower()

    for keyword in criteria.exclude_keywords:
        if keyword.strip() and keyword.strip().lower() in title:
            reasons.append(f"标题包含排除关键词:{keyword.strip()}")
            break

    include_keywords = [keyword.strip().lower() for keyword in criteria.include_keywords if keyword.strip()]
    if include_keywords and not _matches_keywords(title, include_keywords, criteria.keyword_match_type):
        reasons.append("标题不包含指定关键词")

    for excluded in criteria.exclude_brands:
        if excluded.strip() and excluded.strip().lower() == brand:
            reasons.append(f"命中排除品牌:{excluded.strip()}")
            break

    include_brands = [value.strip().lower() for value in criteria.include_brands if value.strip()]
    if include_brands and brand not in include_brands:
        reasons.append("品牌不在包含品牌内")

    for excluded in criteria.exclude_sellers:
        if excluded.strip() and excluded.strip().lower() == seller:
            reasons.append(f"命中排除卖家:{excluded.strip()}")
            break

    include_sellers = [value.strip().lower() for value in criteria.include_sellers if value.strip()]
    if include_sellers and seller not in include_sellers:
        reasons.append("卖家不在包含卖家内")


def _apply_set_filters(
    item: CandidateInput,
    criteria: SelectionCriteria,
    reasons: list[str],
    missing_fields: list[str],
    missing_field_counts: dict[str, int],
) -> None:
    _match_optional_set(
        item.package_size_tier,
        criteria.package_size_tiers,
        "package_size_tier",
        "包装尺寸",
        criteria,
        reasons,
        missing_fields,
        missing_field_counts,
    )
    _match_optional_set(
        item.seller_location,
        criteria.seller_locations,
        "seller_location",
        "卖家所属地",
        criteria,
        reasons,
        missing_fields,
        missing_field_counts,
    )
    _match_optional_set(
        item.fulfillment_type,
        criteria.fulfillment_types,
        "fulfillment_type",
        "配送方式",
        criteria,
        reasons,
        missing_fields,
        missing_field_counts,
    )


def _apply_listing_age_filter(
    item: CandidateInput,
    criteria: SelectionCriteria,
    reasons: list[str],
    missing_fields: list[str],
    missing_field_counts: dict[str, int],
) -> None:
    if criteria.listing_age_months_max is None:
        return
    if not item.listing_date:
        _record_missing("listing_date", missing_fields, missing_field_counts)
        if not criteria.missing_values_pass:
            reasons.append("缺少上架时间")
        return
    parsed = _parse_date(item.listing_date)
    if parsed is None:
        _record_missing("listing_date", missing_fields, missing_field_counts)
        if not criteria.missing_values_pass:
            reasons.append("上架时间无法解析")
        return
    days = (datetime.now(UTC).date() - parsed.date()).days
    if days > int(criteria.listing_age_months_max * 31):
        reasons.append(f"上架时间超过{criteria.listing_age_months_max}个月")


def _match_optional_set(
    value: str | None,
    allowed_values: list[str],
    field_name: str,
    label: str,
    criteria: SelectionCriteria,
    reasons: list[str],
    missing_fields: list[str],
    missing_field_counts: dict[str, int],
) -> None:
    cleaned_allowed = [value.strip().lower() for value in allowed_values if value.strip()]
    if not cleaned_allowed:
        return
    if not value:
        _record_missing(field_name, missing_fields, missing_field_counts)
        if not criteria.missing_values_pass:
            reasons.append(f"缺少{label}")
        return
    normalized = value.strip().lower()
    if not any(allowed in normalized or normalized == allowed for allowed in cleaned_allowed):
        reasons.append(f"{label}不符合")


def _record_missing(field_name: str, missing_fields: list[str], missing_field_counts: dict[str, int]) -> None:
    missing_fields.append(field_name)
    missing_field_counts[field_name] = missing_field_counts.get(field_name, 0) + 1


def _matches_keywords(title: str, keywords: list[str], match_type: str) -> bool:
    if match_type == "exact":
        return any(title == keyword for keyword in keywords)
    if match_type == "phrase":
        return any(f" {keyword} " in f" {title} " for keyword in keywords)
    return any(keyword in title for keyword in keywords)


def _parse_date(value: str) -> datetime | None:
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m", "%Y/%m"):
        try:
            parsed = datetime.strptime(value[: len(fmt)], fmt)
            return parsed.replace(tzinfo=UTC)
        except ValueError:
            continue
    return None
