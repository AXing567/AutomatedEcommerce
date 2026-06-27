from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RiskCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str | None = None
    candidate_id: str = Field(min_length=1)
    competitor_title: str = Field(min_length=1)
    competitor_brand: str | None = None
    competitor_category_tree: str | dict[str, Any] | list[Any] | None = None
    competitor_bullet_points: list[str] = Field(default_factory=list)
    competitor_main_image_url: str = Field(min_length=1)
    sku_draft: str | None = None
    product_name_draft: str | None = None
    adapter_mode: Literal["auto", "rule_mock", "openai"] = "auto"
    operator: str = Field(default="system", min_length=1)

    @field_validator("competitor_bullet_points", mode="before")
    @classmethod
    def normalize_bullets(cls, value: Any) -> list[str]:
        if value in (None, ""):
            return []
        if isinstance(value, str):
            return [value]
        return value


class RiskReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ListingGateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator: str = Field(default="system", min_length=1)
    reason: str = "请求进入上架准备"


class PromptConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system_prompt: str = Field(min_length=20)
    operator: str = Field(default="system", min_length=1)


class BatchRiskCandidateQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_status: str = "manual_approved"
    page_size: int = Field(default=50, ge=1, le=200)
    max_plans: int = Field(default=200, ge=1, le=1000)
    include_checked: bool = True


class BatchRiskCheckRequest(BatchRiskCandidateQuery):
    concurrency: int = Field(default=5, ge=1, le=20)
    recheck_checked: bool = False
    adapter_mode: Literal["auto", "rule_mock", "openai"] = "auto"
    operator: str = Field(default="system", min_length=1)


class ComplianceAdapterOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    compliance_result: Literal["pass", "warning", "reject", "unknown"]
    ip_risk_level: Literal["low", "medium", "high", "unknown"]
    risk_tags: list[str] = Field(default_factory=list)
    risk_reason: str = ""
