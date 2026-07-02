from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


EstimateTagValue = Literal["excellent", "good", "bad"]


class GeneratePlansRequest(BaseModel):
    operator: str = "system"
    adapter_mode: Literal["auto", "rule_mock", "openai"] = "auto"
    prompt_version: str = "jingpu_ai_plan_v1"
    regenerate: bool = False


class GenerateBatchPlansRequest(GeneratePlansRequest):
    page_size: int = Field(default=50, ge=1, le=200)
    max_candidates: int = Field(default=100, ge=1, le=1000)


class GenerateSelectedPlansRequest(GeneratePlansRequest):
    candidate_ids: list[str] = Field(min_length=1, max_length=200)


class PlanActionRequest(BaseModel):
    operator: str = Field(default="system", min_length=1)
    reason: str = Field(default="人工确认进入下一轮", min_length=1)


class RetryPlanRequest(GeneratePlansRequest):
    reason: str = Field(default="人工重试生成方案", min_length=1)


class PlanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    our_pcs_count: str = Field(min_length=1)
    our_listing_price: float = Field(gt=0)
    our_listing_currency: str = Field(min_length=3, max_length=3)
    sku_draft: str = Field(min_length=1, max_length=40)
    product_name_draft: str = Field(min_length=1)
    competitor_pcs_count_snapshot: str | None = None
    estimated_purchase_price_tag: EstimateTagValue
    estimated_weight_tag: EstimateTagValue
    estimated_volume_tag: EstimateTagValue
    ai_recommendation_reason: str = ""
    ai_risk_reason: str = ""


class AIPlanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: list[PlanOutput] = Field(default_factory=list)
    reject_reason: str | None = None


class UpstreamCandidate(BaseModel):
    candidate_id: str
    batch_id: str
    competitor_asin: str
    competitor_url: str
    competitor_title: str
    competitor_main_image_url: str
    competitor_brand: str | None = None
    competitor_price: float | None = None
    competitor_currency: str | None = None
    competitor_pcs_count: str | None = None
    competitor_bsr_rank: int | None = None
    competitor_bsr_growth_value: float | None = None
    competitor_bsr_growth_rate: float | None = None
    competitor_category_tree: str | None = None
    competitor_bullet_points: list[str] = Field(default_factory=list)
    monthly_sales: int | None = None
    monthly_revenue: float | None = None
    variation_count: int | None = None
    package_weight_g: float | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    candidate_status: str


class UpstreamBatch(BaseModel):
    batch_id: str
    site_code: str
    store_name: str
    brand_name: str
    owner_name: str
    owner_initials: str
    selection_criteria: dict[str, Any] = Field(default_factory=dict)


class PatchPlanFieldsRequest(BaseModel):
    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    our_pcs_count: str | None = None
    our_listing_price: float | None = Field(default=None, gt=0)
    sku_draft: str | None = Field(default=None, min_length=1, max_length=40)
    product_name_draft: str | None = Field(default=None, min_length=1)


class SavePromptConfigRequest(BaseModel):
    prompt_version: str = Field(default="jingpu_ai_plan_v1", min_length=1, max_length=80)
    system_prompt: str = Field(min_length=20)
    operator: str = Field(default="system", min_length=1)
    reason: str = Field(default="更新AI定方案提示词", min_length=1)

