from __future__ import annotations

import re
import sqlite3
from http import HTTPStatus
from typing import Any

from ai_plan_app.core.database import encode_json
from ai_plan_app.core.enums import ErrorCode, PlanStatus
from ai_plan_app.core.errors import AppError
from ai_plan_app.core.schemas import GenerateBatchPlansRequest, GeneratePlansRequest, GenerateSelectedPlansRequest, PatchPlanFieldsRequest, PlanActionRequest, PlanOutput, RetryPlanRequest, UpstreamBatch, UpstreamCandidate
from ai_plan_app.core.settings import ai_plan_mode, seller_sprite_module_base_url
from ai_plan_app.core.time import now_iso
from ai_plan_app.services.adapter import OpenAICompatibleAIPlanAdapter, RuleMockAIPlanAdapter
from ai_plan_app.services.audit import create_audit_log, create_exception_case
from ai_plan_app.services.ids import generate_business_id
from ai_plan_app.services.prompts import get_prompt_config
from ai_plan_app.services.repository import get_one, paginated_rows
from ai_plan_app.services.upstream import SellerSpriteModuleClient


EDITABLE_PLAN_FIELDS = {"our_pcs_count", "our_listing_price", "sku_draft", "product_name_draft"}


def generate_plans_for_candidate(
    conn: sqlite3.Connection,
    candidate_id: str,
    payload: GeneratePlansRequest,
    *,
    upstream_client: SellerSpriteModuleClient | None = None,
    adapter: Any | None = None,
    retry_source_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    upstream_client = upstream_client or SellerSpriteModuleClient()
    prompt_config = get_prompt_config(conn, payload.prompt_version)
    effective_prompt_version = prompt_config["prompt_version"]
    adapter = adapter or create_ai_plan_adapter(payload.adapter_mode, system_prompt_text=prompt_config["system_prompt"])
    candidate = upstream_client.get_candidate(candidate_id)
    if candidate.candidate_status != "collected":
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="只有 collected 状态的候选品可以生成方案",
            status_code=HTTPStatus.BAD_REQUEST,
            details={"candidate_id": candidate_id, "candidate_status": candidate.candidate_status},
        )
    batch = upstream_client.get_batch(candidate.batch_id)
    input_payload = {
        "candidate": candidate.model_dump(),
        "batch": batch.model_dump(),
        "prompt": {"prompt_version": effective_prompt_version, "system_prompt": prompt_config["system_prompt"]},
    }
    if retry_source_plan:
        input_payload["retry_source_plan"] = retry_source_plan
    try:
        adapter_payload = {"candidate": candidate, "batch": batch, "prompt_version": effective_prompt_version}
        if retry_source_plan:
            adapter_payload["retry_source_plan"] = retry_source_plan
        ai_result = adapter.generate_plans(**adapter_payload)
    except Exception as exc:
        ai_record_id = _create_ai_record(
            conn,
            candidate=candidate,
            batch=batch,
            adapter_name=getattr(adapter, "adapter_name", adapter.__class__.__name__),
            prompt_version=effective_prompt_version,
            input_payload=input_payload,
            output_payload={},
            record_status="failed",
            error_code=ErrorCode.AI_PLAN_GENERATION_FAILED,
            error_message=str(exc),
        )
        create_exception_case(
            conn,
            exception_type=ErrorCode.AI_PLAN_GENERATION_FAILED,
            exception_pool="AI调用异常池",
            related_object_type="AIRecord",
            related_object_id=ai_record_id,
            exception_reason=str(exc),
        )
        raise AppError(
            code=ErrorCode.AI_PLAN_GENERATION_FAILED,
            message="AI定方案调用失败",
            status_code=HTTPStatus.BAD_GATEWAY,
            details={"candidate_id": candidate_id, "ai_record_id": ai_record_id, "reason": str(exc)},
        ) from exc
    ai_record_id = _create_ai_record(
        conn,
        candidate=candidate,
        batch=batch,
        adapter_name=adapter.adapter_name,
        prompt_version=effective_prompt_version,
        input_payload=input_payload,
        output_payload=ai_result.raw_output,
        record_status="success",
    )

    plans: list[dict[str, Any]] = []
    validation_errors: list[str] = []
    for plan in ai_result.output.plans:
        if plans:
            break
        plan = normalize_plan_identity(plan, candidate=candidate, batch=batch)
        try:
            validate_plan_output(plan)
            if retry_source_plan:
                validate_retry_plan_matches_source(plan, retry_source_plan)
        except AppError as exc:
            validation_errors.append(exc.message)
            continue
        plans.append(_insert_product_plan(conn, candidate=candidate, batch=batch, plan=plan, ai_raw_output=ai_result.raw_output, operator=payload.operator))

    if validation_errors:
        create_exception_case(
            conn,
            exception_type=ErrorCode.AI_OUTPUT_SCHEMA_INVALID,
            exception_pool="AI输出异常池",
            related_object_type="AIRecord",
            related_object_id=ai_record_id,
            exception_reason="；".join(validation_errors),
        )

    if not plans and not validation_errors:
        create_exception_case(
            conn,
            exception_type=ErrorCode.AI_PLAN_GENERATION_FAILED,
            exception_pool="AI调用异常池",
            related_object_type="Candidate",
            related_object_id=candidate_id,
            exception_reason=ai_result.output.reject_reason or "AI未生成任何可用方案",
        )

    return {"candidate_id": candidate_id, "batch_id": candidate.batch_id, "ai_record_id": ai_record_id, "plans": plans, "validation_errors": validation_errors}


def generate_plans_for_batch(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: GenerateBatchPlansRequest,
    *,
    upstream_client: SellerSpriteModuleClient | None = None,
    adapter: Any | None = None,
) -> dict[str, Any]:
    upstream_client = upstream_client or SellerSpriteModuleClient()
    prompt_config = get_prompt_config(conn, payload.prompt_version)
    adapter = adapter or create_ai_plan_adapter(payload.adapter_mode, system_prompt_text=prompt_config["system_prompt"])
    created: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    page = 1
    seen = 0
    while seen < payload.max_candidates:
        data = upstream_client.list_candidates(batch_id=batch_id, page=page, page_size=payload.page_size)
        items = data.get("items", [])
        if not items:
            break
        for item in items:
            if seen >= payload.max_candidates:
                break
            seen += 1
            try:
                result = generate_plans_for_candidate(
                    conn,
                    item["candidate_id"],
                    GeneratePlansRequest(operator=payload.operator, adapter_mode=payload.adapter_mode, prompt_version=payload.prompt_version, regenerate=payload.regenerate),
                    upstream_client=upstream_client,
                    adapter=adapter,
                )
                created.extend(result["plans"])
            except AppError as exc:
                errors.append({"candidate_id": item.get("candidate_id"), "error_code": exc.code, "message": exc.message})
        if len(items) < payload.page_size:
            break
        page += 1
    return {"batch_id": batch_id, "processed_count": seen, "created_count": len(created), "plans": created, "errors": errors}


def generate_plans_for_selected_candidates(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: GenerateSelectedPlansRequest,
    *,
    upstream_client: SellerSpriteModuleClient | None = None,
    adapter: Any | None = None,
) -> dict[str, Any]:
    upstream_client = upstream_client or SellerSpriteModuleClient()
    prompt_config = get_prompt_config(conn, payload.prompt_version)
    adapter = adapter or create_ai_plan_adapter(payload.adapter_mode, system_prompt_text=prompt_config["system_prompt"])
    candidate_ids = dedupe_candidate_ids(payload.candidate_ids)
    created: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    processed_count = 0
    for candidate_id in candidate_ids:
        try:
            candidate = upstream_client.get_candidate(candidate_id)
            if candidate.batch_id != batch_id:
                raise AppError(
                    code=ErrorCode.VALIDATION_ERROR,
                    message="候选品不属于当前批次",
                    status_code=HTTPStatus.BAD_REQUEST,
                    details={"batch_id": batch_id, "candidate_id": candidate_id, "candidate_batch_id": candidate.batch_id},
                )
            result = generate_plans_for_candidate(
                conn,
                candidate_id,
                GeneratePlansRequest(
                    operator=payload.operator,
                    adapter_mode=payload.adapter_mode,
                    prompt_version=payload.prompt_version,
                    regenerate=payload.regenerate,
                ),
                upstream_client=PrefetchedCandidateClient(upstream_client, candidate),
                adapter=adapter,
            )
            processed_count += 1
            created.extend(result["plans"])
            if result["validation_errors"]:
                errors.append({"candidate_id": candidate_id, "error_code": ErrorCode.AI_OUTPUT_SCHEMA_INVALID, "message": "；".join(result["validation_errors"])})
        except AppError as exc:
            processed_count += 1
            errors.append({"candidate_id": candidate_id, "error_code": exc.code, "message": exc.message, "details": exc.details or {}})
    return {
        "batch_id": batch_id,
        "requested_count": len(candidate_ids),
        "processed_count": processed_count,
        "created_count": len(created),
        "plans": created,
        "errors": errors,
    }


def dedupe_candidate_ids(candidate_ids: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for candidate_id in candidate_ids:
        normalized = candidate_id.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)
    return unique


class PrefetchedCandidateClient:
    def __init__(self, upstream_client: SellerSpriteModuleClient, candidate: UpstreamCandidate) -> None:
        self._upstream_client = upstream_client
        self._candidate = candidate
        self.base_url = upstream_client.base_url

    def get_candidate(self, candidate_id: str) -> UpstreamCandidate:
        if candidate_id == self._candidate.candidate_id:
            return self._candidate
        return self._upstream_client.get_candidate(candidate_id)

    def get_batch(self, batch_id: str) -> UpstreamBatch:
        return self._upstream_client.get_batch(batch_id)


def create_ai_plan_adapter(adapter_mode: str | None = None, *, system_prompt_text: str | None = None) -> Any:
    mode = (adapter_mode or "").strip().lower()
    configured = ai_plan_mode()
    selected = configured if mode in {"", "auto"} else mode
    if selected == "openai":
        return OpenAICompatibleAIPlanAdapter(system_prompt_text=system_prompt_text)
    return RuleMockAIPlanAdapter()


def list_product_plans(
    conn: sqlite3.Connection,
    *,
    batch_id: str | None = None,
    candidate_id: str | None = None,
    plan_status: str | None = None,
    tag: str | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str = "id",
    sort_order: str = "desc",
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if batch_id:
        clauses.append("batch_id = ?")
        params.append(batch_id)
    if candidate_id:
        clauses.append("candidate_id = ?")
        params.append(candidate_id)
    if plan_status:
        clauses.append("plan_status = ?")
        params.append(plan_status)
    if tag:
        clauses.append("(estimated_purchase_price_tag = ? OR estimated_weight_tag = ? OR estimated_volume_tag = ?)")
        params.extend([tag, tag, tag])
    data = paginated_rows(
        conn,
        "product_plans",
        where=" AND ".join(clauses),
        params=tuple(params),
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    data["items"] = [product_plan_contract_view(item) for item in data["items"]]
    return data


def get_product_plan(conn: sqlite3.Connection, plan_id: str) -> dict[str, Any]:
    return product_plan_contract_view(get_one(conn, "product_plans", "plan_id", plan_id))


def patch_plan_fields(conn: sqlite3.Connection, plan_id: str, payload: PatchPlanFieldsRequest) -> dict[str, Any]:
    plan = get_one(conn, "product_plans", "plan_id", plan_id)
    updates: dict[str, Any] = {}
    for field in EDITABLE_PLAN_FIELDS:
        value = getattr(payload, field)
        if value is not None:
            updates[field] = value
    if not updates:
        return plan
    if "sku_draft" in updates:
        validate_sku(updates["sku_draft"])
    now = now_iso()
    assignments = ", ".join(f"{field} = ?" for field in updates) + ", updated_at = ?"
    conn.execute(
        f"UPDATE product_plans SET {assignments} WHERE plan_id = ?",
        tuple(updates.values()) + (now, plan_id),
    )
    for field, value in updates.items():
        create_audit_log(
            conn,
            operator_name=payload.operator,
            action_type="patch_product_plan_field",
            related_object_type="ProductPlan",
            related_object_id=plan_id,
            field_name=field,
            old_value=plan.get(field),
            new_value=value,
            action_reason=payload.reason,
        )
    return get_product_plan(conn, plan_id)


def approve_plan_for_next_round(conn: sqlite3.Connection, plan_id: str, payload: PlanActionRequest) -> dict[str, Any]:
    plan = get_one(conn, "product_plans", "plan_id", plan_id)
    now = now_iso()
    conn.execute(
        """
        UPDATE product_plans
        SET plan_status = ?, manual_decision = ?, manual_decision_reason = ?, updated_at = ?
        WHERE plan_id = ?
        """,
        (PlanStatus.MANUAL_APPROVED.value, "approved", payload.reason, now, plan_id),
    )
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="manual_approve_product_plan",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="plan_status",
        old_value=plan.get("plan_status"),
        new_value=PlanStatus.MANUAL_APPROVED.value,
        action_reason=payload.reason,
    )
    return get_product_plan(conn, plan_id)


def retry_product_plan(
    conn: sqlite3.Connection,
    plan_id: str,
    payload: RetryPlanRequest,
    *,
    upstream_client: SellerSpriteModuleClient | None = None,
    adapter: Any | None = None,
) -> dict[str, Any]:
    plan = get_one(conn, "product_plans", "plan_id", plan_id)
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="retry_product_plan",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="candidate_id",
        old_value=plan.get("candidate_id"),
        new_value=plan.get("candidate_id"),
        action_reason=payload.reason,
    )
    result = generate_plans_for_candidate(
        conn,
        plan["candidate_id"],
        payload,
        upstream_client=upstream_client,
        adapter=adapter,
        retry_source_plan=retry_source_plan_snapshot(plan),
    )
    result["retried_plan_id"] = plan_id
    if not result["plans"]:
        raise AppError(
            code=ErrorCode.AI_OUTPUT_SCHEMA_INVALID if result["validation_errors"] else ErrorCode.AI_PLAN_GENERATION_FAILED,
            message="重试未生成与原方案一致的有效结果",
            status_code=HTTPStatus.BAD_GATEWAY,
            details={"retried_plan_id": plan_id, "validation_errors": result["validation_errors"]},
        )
    return result


def delete_product_plan(conn: sqlite3.Connection, plan_id: str, payload: PlanActionRequest) -> dict[str, Any]:
    plan = get_one(conn, "product_plans", "plan_id", plan_id)
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="delete_product_plan",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="plan_status",
        old_value=plan.get("plan_status"),
        new_value="deleted",
        action_reason=payload.reason,
    )
    conn.execute("DELETE FROM product_plans WHERE plan_id = ?", (plan_id,))
    return {"plan_id": plan_id, "candidate_id": plan.get("candidate_id"), "batch_id": plan.get("batch_id"), "deleted": True}



def validate_plan_output(plan: PlanOutput) -> None:
    validate_sku(plan.sku_draft)
    for field in ("estimated_purchase_price_tag", "estimated_weight_tag", "estimated_volume_tag"):
        if getattr(plan, field) not in {"excellent", "good", "bad"}:
            raise AppError(code=ErrorCode.AI_OUTPUT_SCHEMA_INVALID, message=f"{field} 标签非法")


def validate_retry_plan_matches_source(plan: PlanOutput, source_plan: dict[str, Any]) -> None:
    source_pcs = normalized_pcs_suffix(str(source_plan.get("our_pcs_count") or "1pc"))
    output_pcs = normalized_pcs_suffix(plan.our_pcs_count)
    source_currency = str(source_plan.get("our_listing_currency") or "").upper()
    output_currency = plan.our_listing_currency.upper()
    if output_pcs != source_pcs:
        raise AppError(
            code=ErrorCode.AI_OUTPUT_SCHEMA_INVALID,
            message=f"重试结果数量不一致：原方案为{source_pcs}，AI输出为{output_pcs}",
            details={"source_plan_id": source_plan.get("plan_id"), "source_pcs": source_pcs, "output_pcs": output_pcs},
        )
    if source_currency and output_currency != source_currency:
        raise AppError(
            code=ErrorCode.AI_OUTPUT_SCHEMA_INVALID,
            message=f"重试结果币种不一致：原方案为{source_currency}，AI输出为{output_currency}",
            details={"source_plan_id": source_plan.get("plan_id"), "source_currency": source_currency, "output_currency": output_currency},
        )


def retry_source_plan_snapshot(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "plan_id": plan.get("plan_id"),
        "candidate_id": plan.get("candidate_id"),
        "batch_id": plan.get("batch_id"),
        "competitor_asin": (plan.get("candidate_snapshot") or {}).get("competitor_asin"),
        "our_pcs_count": normalized_pcs_suffix(str(plan.get("our_pcs_count") or "1pc")),
        "our_listing_price": plan.get("our_listing_price"),
        "our_listing_currency": plan.get("our_listing_currency"),
        "sku_draft": plan.get("sku_draft"),
        "product_name_draft": plan.get("product_name_draft"),
        "competitor_pcs_count_snapshot": plan.get("competitor_pcs_count_snapshot"),
        "estimated_purchase_price_tag": plan.get("estimated_purchase_price_tag"),
        "estimated_weight_tag": plan.get("estimated_weight_tag"),
        "estimated_volume_tag": plan.get("estimated_volume_tag"),
        "ai_recommendation_reason": plan.get("ai_recommendation_reason"),
        "ai_risk_reason": plan.get("ai_risk_reason"),
    }


def normalize_plan_identity(plan: PlanOutput, *, candidate: UpstreamCandidate, batch: UpstreamBatch) -> PlanOutput:
    data = plan.model_dump()
    pcs = normalized_pcs_suffix(plan.our_pcs_count)
    owner_initials = normalize_owner_initials(batch.owner_initials)
    if not plan.sku_draft.startswith(f"{owner_initials}-") or not plan.sku_draft.endswith(f"-{pcs}"):
        data["sku_draft"] = build_backend_sku(owner_initials, candidate.competitor_title, plan.sku_draft, pcs)
    product_name = normalize_product_name_draft(batch.owner_name, candidate.competitor_title, plan.product_name_draft, pcs)
    if product_name != plan.product_name_draft:
        data["product_name_draft"] = product_name
    return PlanOutput(**data)


def normalize_owner_initials(owner_initials: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", owner_initials).upper()
    return cleaned or "OWN"


def normalized_pcs_suffix(value: str) -> str:
    match = re.search(r"\d+", value)
    amount = int(match.group(0)) if match else 1
    return f"{amount}pc" if amount == 1 else f"{amount}pcs"


def build_backend_sku(owner_initials: str, title: str, ai_sku: str, pcs: str) -> str:
    title_part = sku_words(title, max_words=3)
    ai_part = sku_words(ai_sku, max_words=2)
    middle = title_part or ai_part or "Product"
    raw = f"{owner_initials}-{middle}-{pcs}"
    cleaned = re.sub(r"-+", "-", re.sub(r"[^A-Za-z0-9-]", "-", raw)).strip("-")
    if len(cleaned) <= 40:
        return cleaned
    budget = max(1, 40 - len(owner_initials) - len(pcs) - 2)
    middle = middle[:budget].strip("-") or "Product"
    return f"{owner_initials}-{middle}-{pcs}".strip("-")


def sku_words(value: str, *, max_words: int) -> str:
    stop_words = {"and", "with", "for", "the", "of", "in", "on", "outdoor", "heavy", "duty", "new", "pcs", "pack"}
    words = [
        word.title()
        for word in re.findall(r"[A-Za-z0-9]+", value)
        if len(word) > 1 and word.lower() not in stop_words
    ]
    return "-".join(words[:max_words])


def build_backend_product_name(owner_name: str, title: str, ai_name: str, pcs: str) -> str:
    core = product_name_core(ai_name, owner_name=owner_name) or chinese_product_name_core_from_title(title) or "商品方案"
    return f"{owner_name}-{core}-{pcs}"


def normalize_product_name_draft(owner_name: str, title: str, ai_name: str, pcs: str) -> str:
    core = product_name_core(ai_name, owner_name=owner_name)
    if not contains_cjk(core):
        core = chinese_product_name_core_from_title(title) or "商品方案"
    return f"{owner_name}-{core}-{pcs}"


def product_name_core(value: str, *, owner_name: str | None = None) -> str:
    cleaned = re.sub(r"\s+", " ", value).strip()
    if not cleaned:
        return ""
    cleaned = strip_product_name_suffix(cleaned)
    if owner_name and cleaned.startswith(f"{owner_name}-"):
        cleaned = cleaned[len(owner_name) + 1 :]
    elif "-" in cleaned:
        head, tail = cleaned.split("-", 1)
        if looks_like_owner_name(head):
            cleaned = tail
    cleaned = re.sub(r"^[A-Za-z0-9]+-", "", cleaned)
    return cleaned[:32].strip("- ")


def strip_product_name_suffix(value: str) -> str:
    return re.sub(r"-+\s*\d+\s*pcs?\s*$", "", value, flags=re.IGNORECASE).strip("- ")


def looks_like_owner_name(value: str) -> bool:
    value = value.strip()
    return 1 <= len(value) <= 4 and contains_cjk(value)


def contains_cjk(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def chinese_product_name_core_from_title(title: str) -> str:
    lowered = title.lower()
    rules = [
        (("v-line", "v line", "chin up", "jawline", "face mask"), "V脸提拉面罩"),
        (("star garland", "patriotic", "4th of july", "fourth of july"), "星星拉旗"),
        (("garden flag",), "花园旗"),
        (("tracker tag", "airtag", "mfi"), "防丢追踪标签"),
        (("garage door opener", "remote"), "车库门遥控器"),
        (("cooling skull cap", "skull cap"), "冰感头巾"),
        (("catnip", "cat toy", "cat toys"), "猫薄荷猫玩具"),
        (("sand remover",), "除沙袋"),
        (("soccer cup", "world cup"), "足球杯周边"),
        (("anniversary", "usa flag", "american flag"), "美国主题装饰"),
    ]
    for keywords, core in rules:
        if any(keyword in lowered for keyword in keywords):
            return core
    return ""


def validate_sku(sku: str) -> None:
    if len(sku) > 40 or not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", sku):
        raise AppError(
            code=ErrorCode.SKU_NAMING_INVALID,
            message="SKU只能包含英文、数字和英文短横线，且不超过40字符",
            details={"sku_draft": sku},
        )


def _insert_product_plan(
    conn: sqlite3.Connection,
    *,
    candidate: UpstreamCandidate,
    batch: UpstreamBatch,
    plan: PlanOutput,
    ai_raw_output: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    now = now_iso()
    status = PlanStatus.AI_REJECTED if "bad" in {plan.estimated_purchase_price_tag, plan.estimated_weight_tag, plan.estimated_volume_tag} else PlanStatus.AI_PASSED
    for attempt in range(3):
        plan_id = generate_business_id(conn, "product_plans", batch_id=batch.batch_id)
        try:
            conn.execute(
                """
                INSERT INTO product_plans (
                    plan_id, candidate_id, batch_id, source_module_base_url, candidate_snapshot,
                    batch_snapshot, our_pcs_count, our_listing_price, our_listing_currency,
                    sku_draft, product_name_draft, competitor_pcs_count_snapshot,
                    estimated_purchase_price_tag, estimated_weight_tag, estimated_volume_tag,
                    ai_recommendation_reason, ai_risk_reason, ai_raw_output, plan_status,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    candidate.candidate_id,
                    batch.batch_id,
                    seller_sprite_module_base_url(),
                    encode_json(candidate.model_dump()),
                    encode_json(batch.model_dump()),
                    plan.our_pcs_count,
                    plan.our_listing_price,
                    plan.our_listing_currency,
                    plan.sku_draft,
                    plan.product_name_draft,
                    plan.competitor_pcs_count_snapshot,
                    plan.estimated_purchase_price_tag,
                    plan.estimated_weight_tag,
                    plan.estimated_volume_tag,
                    plan.ai_recommendation_reason,
                    plan.ai_risk_reason,
                    encode_json(ai_raw_output),
                    status,
                    now,
                    now,
                ),
            )
            break
        except sqlite3.IntegrityError as exc:
            if "product_plans.plan_id" not in str(exc) or attempt == 2:
                raise
    create_audit_log(
        conn,
        operator_name=operator,
        action_type="create_product_plan",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="plan_status",
        new_value=status,
        action_reason="AI筛选与定方案模块生成方案",
    )
    return get_product_plan(conn, plan_id)


def product_plan_contract_view(plan: dict[str, Any]) -> dict[str, Any]:
    plan = dict(plan)
    risk_note = plan.get("ai_risk_reason") or ""
    candidate_snapshot = plan.get("candidate_snapshot") or {}
    competitor_asin = candidate_snapshot.get("competitor_asin")
    competitor_price = candidate_snapshot.get("competitor_price")
    competitor_currency = candidate_snapshot.get("competitor_currency")
    pcs_count = candidate_snapshot.get("competitor_pcs_count") or plan.get("competitor_pcs_count_snapshot")
    plan.setdefault("competitor_pcs_count", pcs_count)
    plan.setdefault("competitor_original_pcs_count", pcs_count)
    plan.setdefault("competitor_original_price", competitor_price)
    plan.setdefault("competitor_original_currency", competitor_currency)
    plan.setdefault("source_asin_price", competitor_price)
    plan.setdefault("source_asin_currency", competitor_currency)
    plan.setdefault("source_asin_pcs_count", pcs_count)
    plan.setdefault("competitor_asin", competitor_asin)
    plan.setdefault("source_asin", competitor_asin)
    plan.setdefault("ai_recommend_reason", plan.get("ai_recommendation_reason") or "")
    plan.setdefault("ai_risk_note", risk_note)
    plan.setdefault("ai_risk_notes", [risk_note] if risk_note else [])
    return plan


def _create_ai_record(
    conn: sqlite3.Connection,
    *,
    candidate: UpstreamCandidate,
    batch: UpstreamBatch,
    adapter_name: str,
    prompt_version: str,
    input_payload: dict[str, Any],
    output_payload: dict[str, Any],
    record_status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> str:
    ai_record_id = generate_business_id(conn, "ai_records")
    conn.execute(
        """
        INSERT INTO ai_records (
            ai_record_id, candidate_id, batch_id, adapter_name, prompt_version,
            input_payload, output_payload, record_status, error_code, error_message, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ai_record_id,
            candidate.candidate_id,
            batch.batch_id,
            adapter_name,
            prompt_version,
            encode_json(input_payload),
            encode_json(output_payload),
            record_status,
            error_code,
            error_message,
            now_iso(),
        ),
    )
    return ai_record_id

