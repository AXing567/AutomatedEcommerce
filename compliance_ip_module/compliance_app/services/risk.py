from __future__ import annotations

import sqlite3
from http import HTTPStatus
from typing import Any

from compliance_app.core.database import encode_json
from compliance_app.core.enums import ComplianceResult, ErrorCode, IPRiskLevel, PlanStatus, RiskReviewStatus
from compliance_app.core.errors import AppError
from compliance_app.core.schemas import ListingGateRequest, RiskCheckRequest, RiskReviewRequest
from compliance_app.core.settings import compliance_adapter_mode
from compliance_app.core.time import now_iso
from compliance_app.services.adapter import OpenAICompatibleComplianceSkillAdapter, RuleMockComplianceSkillAdapter
from compliance_app.services.audit import create_audit_log, create_exception_case, create_review_record
from compliance_app.services.ids import generate_business_id
from compliance_app.services.repository import get_one


def run_risk_check(conn: sqlite3.Connection, plan_id: str, payload: RiskCheckRequest, *, adapter: Any | None = None) -> dict[str, Any]:
    adapter = adapter or create_compliance_adapter(conn, payload.adapter_mode)
    input_payload = payload.model_dump()
    input_payload["plan_id"] = plan_id
    try:
        result = adapter.check(payload)
    except Exception as exc:
        create_exception_case(
            conn,
            exception_type=ErrorCode.RISK_CHECK_FAILED,
            exception_pool="风险判断失败池",
            related_object_type="ProductPlan",
            related_object_id=plan_id,
            exception_level="error",
            exception_reason=str(exc),
            suggested_action="检查合规适配器配置后重试风险判断",
        )
        raise AppError(
            code=ErrorCode.RISK_CHECK_FAILED,
            message="合规/IP预筛调用失败",
            status_code=HTTPStatus.BAD_GATEWAY,
            details={"plan_id": plan_id, "reason": str(exc)},
        ) from exc

    output = result.output
    risk_review_required = should_require_review(output.compliance_result, output.ip_risk_level)
    risk_review_status = RiskReviewStatus.PENDING if risk_review_required else RiskReviewStatus.NOT_REQUIRED
    listing_allowed, listing_block_reasons = compute_listing_gate(
        compliance_result=output.compliance_result,
        ip_risk_level=output.ip_risk_level,
        risk_review_required=risk_review_required,
        risk_review_status=risk_review_status,
    )
    plan_status_after = status_after_risk_check(output.compliance_result, output.ip_risk_level, risk_review_required)
    risk_check_id = generate_business_id(conn, "risk_checks")
    now = now_iso()
    conn.execute(
        """
        INSERT INTO risk_checks (
            risk_check_id, plan_id, candidate_id, adapter_name, input_payload, output_payload,
            compliance_result, ip_risk_level, risk_tags, risk_reason, risk_review_required,
            risk_review_status, plan_status_after, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            risk_check_id,
            plan_id,
            payload.candidate_id,
            getattr(adapter, "adapter_name", adapter.__class__.__name__),
            encode_json(input_payload),
            encode_json(result.raw_output),
            output.compliance_result,
            output.ip_risk_level,
            encode_json(output.risk_tags),
            output.risk_reason,
            int(risk_review_required),
            risk_review_status,
            plan_status_after,
            now,
        ),
    )
    upsert_plan_risk_state(
        conn,
        plan_id=plan_id,
        candidate_id=payload.candidate_id,
        latest_risk_check_id=risk_check_id,
        compliance_result=output.compliance_result,
        ip_risk_level=output.ip_risk_level,
        risk_tags=output.risk_tags,
        risk_reason=output.risk_reason,
        risk_review_required=risk_review_required,
        risk_review_status=risk_review_status,
        plan_status=plan_status_after,
        listing_allowed=listing_allowed,
        listing_block_reasons=listing_block_reasons,
    )
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="run_risk_check",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="plan_status",
        new_value=plan_status_after,
        action_reason="执行合规/IP预筛",
    )
    create_risk_exceptions(conn, plan_id=plan_id, output=output)
    return get_risk_check(conn, risk_check_id)


def review_risk(conn: sqlite3.Connection, plan_id: str, payload: RiskReviewRequest) -> dict[str, Any]:
    state = get_plan_risk_state(conn, plan_id)
    before_review_status = state["risk_review_status"]
    before_plan_status = state["plan_status"]
    after_review_status = RiskReviewStatus.APPROVED if payload.decision == "approved" else RiskReviewStatus.REJECTED
    after_plan_status = PlanStatus.RISK_APPROVED if payload.decision == "approved" else PlanStatus.MANUAL_REJECTED
    listing_allowed, listing_block_reasons = compute_listing_gate(
        compliance_result=state["compliance_result"],
        ip_risk_level=state["ip_risk_level"],
        risk_review_required=state["risk_review_required"],
        risk_review_status=after_review_status,
    )
    now = now_iso()
    conn.execute(
        """
        UPDATE plan_risk_states
        SET risk_review_status = ?, plan_status = ?, listing_allowed = ?,
            listing_block_reasons = ?, updated_at = ?
        WHERE plan_id = ?
        """,
        (
            after_review_status,
            after_plan_status,
            int(listing_allowed),
            encode_json(listing_block_reasons),
            now,
            plan_id,
        ),
    )
    changed_fields = {
        "risk_review_status": {"before": before_review_status, "after": after_review_status},
        "plan_status": {"before": before_plan_status, "after": after_plan_status},
    }
    review = create_review_record(
        conn,
        related_object_id=plan_id,
        review_action="approve" if payload.decision == "approved" else "reject",
        review_status_before=before_review_status,
        review_status_after=after_review_status,
        changed_fields=changed_fields,
        review_reason=payload.reason,
        reviewed_by=payload.reviewer,
    )
    create_audit_log(
        conn,
        operator_name=payload.reviewer,
        action_type="risk_review",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="risk_review_status",
        old_value=before_review_status,
        new_value=after_review_status,
        action_reason=payload.reason,
    )
    state_after = get_plan_risk_state(conn, plan_id)
    state_after["review_record"] = review
    return state_after


def ensure_listing_allowed(conn: sqlite3.Connection, plan_id: str, payload: ListingGateRequest) -> dict[str, Any]:
    state = get_plan_risk_state(conn, plan_id)
    if state["listing_allowed"]:
        create_audit_log(
            conn,
            operator_name=payload.operator,
            action_type="listing_gate_allowed",
            related_object_type="ProductPlan",
            related_object_id=plan_id,
            action_reason=payload.reason,
        )
        return {
            "plan_id": plan_id,
            "latest_risk_check_id": state["latest_risk_check_id"],
            "listing_allowed": True,
            "block_reasons": [],
            "risk_review_status": state["risk_review_status"],
        }
    create_audit_log(
        conn,
        operator_name=payload.operator,
        action_type="listing_gate_blocked",
        related_object_type="ProductPlan",
        related_object_id=plan_id,
        field_name="listing_allowed",
        old_value=False,
        new_value=False,
        action_reason="；".join(state["listing_block_reasons"]),
    )
    raise AppError(
        code=ErrorCode.AUTO_LISTING_BLOCKED,
        message="商品方案未通过合规/IP准入，不能进入上架准备",
        status_code=HTTPStatus.CONFLICT,
        details={
            "plan_id": plan_id,
            "latest_risk_check_id": state["latest_risk_check_id"],
            "block_reasons": state["listing_block_reasons"],
            "risk_review_status": state["risk_review_status"],
        },
    )


def get_risk_check(conn: sqlite3.Connection, risk_check_id: str) -> dict[str, Any]:
    return get_one(conn, "risk_checks", "risk_check_id", risk_check_id)


def get_plan_risk_state(conn: sqlite3.Connection, plan_id: str) -> dict[str, Any]:
    try:
        return get_one(conn, "plan_risk_states", "plan_id", plan_id)
    except AppError as exc:
        if exc.code != ErrorCode.RESOURCE_NOT_FOUND:
            raise
        raise AppError(
            code=ErrorCode.RISK_CHECK_REQUIRED,
            message="商品方案尚未执行风险预筛",
            status_code=HTTPStatus.CONFLICT,
            details={"plan_id": plan_id},
        ) from exc


def create_compliance_adapter(conn: sqlite3.Connection | None = None, adapter_mode: str | None = None) -> Any:
    mode = (adapter_mode or "").strip().lower()
    configured = compliance_adapter_mode()
    selected = configured if mode in {"", "auto"} else mode
    if selected == "openai":
        if conn is None:
            return OpenAICompatibleComplianceSkillAdapter()
        from compliance_app.services.prompts import get_prompt_config

        prompt_config = get_prompt_config(conn)
        return OpenAICompatibleComplianceSkillAdapter(system_prompt_text=prompt_config["system_prompt"])
    if selected == "rule_mock":
        return RuleMockComplianceSkillAdapter()
    return RuleMockComplianceSkillAdapter()


def should_require_review(compliance_result: str, ip_risk_level: str) -> bool:
    return compliance_result in {ComplianceResult.WARNING, ComplianceResult.REJECT, ComplianceResult.UNKNOWN} or ip_risk_level in {
        IPRiskLevel.MEDIUM,
        IPRiskLevel.HIGH,
        IPRiskLevel.UNKNOWN,
    }


def status_after_risk_check(compliance_result: str, ip_risk_level: str, risk_review_required: bool) -> PlanStatus:
    if compliance_result == ComplianceResult.REJECT or ip_risk_level == IPRiskLevel.HIGH:
        return PlanStatus.RISK_REJECTED
    if risk_review_required:
        return PlanStatus.RISK_WARNING
    return PlanStatus.RISK_PASSED


def compute_listing_gate(
    *,
    compliance_result: str,
    ip_risk_level: str,
    risk_review_required: bool,
    risk_review_status: str,
) -> tuple[bool, list[str]]:
    if risk_review_status == RiskReviewStatus.APPROVED:
        return True, []
    reasons: list[str] = []
    if risk_review_status == RiskReviewStatus.REJECTED:
        reasons.append("人工风险审核已驳回")
    if compliance_result == ComplianceResult.REJECT:
        reasons.append("合规结果为 reject，需要人工风险放行")
    if compliance_result == ComplianceResult.UNKNOWN or ip_risk_level == IPRiskLevel.UNKNOWN:
        reasons.append("风险判断为 unknown，需要人工确认")
    if ip_risk_level == IPRiskLevel.HIGH:
        reasons.append("IP风险等级为 high，需要人工风险放行")
    if risk_review_required and risk_review_status != RiskReviewStatus.APPROVED:
        reasons.append("风险审核状态未通过")
    return len(reasons) == 0, _dedupe(reasons)


def upsert_plan_risk_state(
    conn: sqlite3.Connection,
    *,
    plan_id: str,
    candidate_id: str,
    latest_risk_check_id: str,
    compliance_result: str,
    ip_risk_level: str,
    risk_tags: list[str],
    risk_reason: str,
    risk_review_required: bool,
    risk_review_status: str,
    plan_status: str,
    listing_allowed: bool,
    listing_block_reasons: list[str],
) -> None:
    existing = conn.execute("SELECT plan_id, created_at FROM plan_risk_states WHERE plan_id = ?", (plan_id,)).fetchone()
    now = now_iso()
    if existing:
        conn.execute(
            """
            UPDATE plan_risk_states
            SET candidate_id = ?, latest_risk_check_id = ?, compliance_result = ?, ip_risk_level = ?,
                risk_tags = ?, risk_reason = ?, risk_review_required = ?, risk_review_status = ?,
                plan_status = ?, listing_allowed = ?, listing_block_reasons = ?, updated_at = ?
            WHERE plan_id = ?
            """,
            (
                candidate_id,
                latest_risk_check_id,
                compliance_result,
                ip_risk_level,
                encode_json(risk_tags),
                risk_reason,
                int(risk_review_required),
                risk_review_status,
                plan_status,
                int(listing_allowed),
                encode_json(listing_block_reasons),
                now,
                plan_id,
            ),
        )
        return
    conn.execute(
        """
        INSERT INTO plan_risk_states (
            plan_id, candidate_id, latest_risk_check_id, compliance_result, ip_risk_level,
            risk_tags, risk_reason, risk_review_required, risk_review_status, plan_status,
            listing_allowed, listing_block_reasons, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_id,
            candidate_id,
            latest_risk_check_id,
            compliance_result,
            ip_risk_level,
            encode_json(risk_tags),
            risk_reason,
            int(risk_review_required),
            risk_review_status,
            plan_status,
            int(listing_allowed),
            encode_json(listing_block_reasons),
            now,
            now,
        ),
    )


def create_risk_exceptions(conn: sqlite3.Connection, *, plan_id: str, output: Any) -> None:
    if output.compliance_result in {ComplianceResult.WARNING, ComplianceResult.REJECT, ComplianceResult.UNKNOWN}:
        create_exception_case(
            conn,
            exception_type=f"COMPLIANCE_{str(output.compliance_result).upper()}",
            exception_pool="合规风险池",
            related_object_type="ProductPlan",
            related_object_id=plan_id,
            exception_level="warning" if output.compliance_result == ComplianceResult.WARNING else "blocker",
            exception_reason=output.risk_reason,
            suggested_action="请人工确认合规风险并执行风险审核",
        )
    if output.ip_risk_level in {IPRiskLevel.MEDIUM, IPRiskLevel.HIGH, IPRiskLevel.UNKNOWN}:
        create_exception_case(
            conn,
            exception_type=f"IP_RISK_{str(output.ip_risk_level).upper()}",
            exception_pool="IP风险池",
            related_object_type="ProductPlan",
            related_object_id=plan_id,
            exception_level="warning" if output.ip_risk_level == IPRiskLevel.MEDIUM else "blocker",
            exception_reason=output.risk_reason,
            suggested_action="请人工确认品牌、图案、外观或图片相似风险",
        )


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
