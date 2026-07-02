from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class CreateBatchRequest(BaseModel):
    site_code: str = Field(min_length=2, max_length=8)
    store_name: str = Field(min_length=1)
    brand_name: str = Field(min_length=1)
    owner_name: str = Field(min_length=1)
    owner_initials: str = Field(min_length=1, max_length=8)
    selection_criteria: dict[str, Any] = Field(default_factory=dict)
    default_ad_rate: float = Field(default=0.15, ge=0, lt=1)
    profit_threshold: float = Field(default=0.10, ge=0, lt=1)
    default_purchase_quantity: int = Field(default=10, ge=1)
    created_by: str = "system"

    @field_validator("site_code", "owner_initials")
    @classmethod
    def uppercase_code(cls, value: str) -> str:
        return value.strip().upper()


class CandidateInput(BaseModel):
    competitor_asin: str = ""
    competitor_url: str = ""
    competitor_title: str = ""
    competitor_main_image_url: str = ""
    competitor_brand: str | None = None
    competitor_bsr_rank: int | None = None
    competitor_bsr_growth_value: float | None = None
    competitor_bsr_growth_rate: float | None = None
    competitor_category_tree: str | None = None
    competitor_price: float | None = None
    competitor_currency: str | None = None
    competitor_bullet_points: list[str] = Field(default_factory=list)
    competitor_pcs_count: str | None = None
    competitor_length_cm: float | None = None
    competitor_width_cm: float | None = None
    competitor_height_cm: float | None = None
    monthly_sales: int | None = None
    monthly_sales_growth_rate: float | None = None
    monthly_revenue: float | None = None
    variation_count: int | None = None
    package_weight_g: float | None = None
    package_length_cm: float | None = None
    package_width_cm: float | None = None
    package_height_cm: float | None = None
    package_size_tier: str | None = None
    review_count: int | None = None
    rating: float | None = None
    seller_name: str | None = None
    seller_location: str | None = None
    fulfillment_type: str | None = None
    listing_date: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    source_platform: str = "manual"


class ImportCandidatesRequest(BaseModel):
    batch_id: str
    candidates: list[CandidateInput] = Field(min_length=1)


class SelectionCriteria(BaseModel):
    monthly_sales_min: int | None = Field(default=600, ge=0)
    monthly_sales_max: int | None = Field(default=50000, ge=0)
    monthly_revenue_min: float | None = Field(default=None, ge=0)
    monthly_revenue_max: float | None = Field(default=None, ge=0)
    sub_sales_min: int | None = Field(default=None, ge=0)
    sub_sales_max: int | None = Field(default=None, ge=0)
    monthly_sales_growth_rate_min: float | None = Field(default=5, ge=0)
    monthly_sales_growth_rate_max: float | None = Field(default=None, ge=0)
    price_min: float | None = Field(default=8, ge=0)
    price_max: float | None = Field(default=30, ge=0)
    qa_min: int | None = Field(default=None, ge=0)
    qa_max: int | None = Field(default=None, ge=0)
    review_count_min: int | None = Field(default=None, ge=0)
    review_count_max: int | None = Field(default=None, ge=0)
    rating_min: float | None = Field(default=None, ge=0)
    rating_max: float | None = Field(default=None, ge=0)
    rating_value_min: float | None = Field(default=None, ge=0)
    rating_value_max: float | None = Field(default=None, ge=0)
    return_rate_min: float | None = Field(default=None, ge=0)
    return_rate_max: float | None = Field(default=None, ge=0)
    gross_margin_min: float | None = Field(default=None, ge=0)
    gross_margin_max: float | None = Field(default=None, ge=0)
    fba_fee_min: float | None = Field(default=None, ge=0)
    fba_fee_max: float | None = Field(default=None, ge=0)
    lqs_min: float | None = Field(default=None, ge=0)
    lqs_max: float | None = Field(default=None, ge=0)
    variation_count_max: int | None = Field(default=10, ge=0)
    variation_count_min: int | None = Field(default=None, ge=0)
    package_weight_max_g: float | None = Field(default=150, ge=0)
    package_weight_min_g: float | None = Field(default=None, ge=0)
    package_size_tiers: list[str] = Field(default_factory=lambda: ["small_standard"])
    listing_age_months_max: int | None = Field(default=3, ge=0)
    bsr_rank_max: int | None = Field(default=100000, ge=0)
    bsr_rank_min: int | None = Field(default=None, ge=0)
    sub_bsr_rank_min: int | None = Field(default=None, ge=0)
    sub_bsr_rank_max: int | None = Field(default=None, ge=0)
    bsr_growth_value_min: float | None = Field(default=100, ge=0)
    bsr_growth_value_max: float | None = Field(default=None, ge=0)
    bsr_growth_rate_min: float | None = Field(default=2, ge=0)
    bsr_growth_rate_max: float | None = Field(default=None, ge=0)
    seller_count_min: int | None = Field(default=None, ge=0)
    seller_count_max: int | None = Field(default=None, ge=0)
    seller_locations: list[str] = Field(default_factory=lambda: ["中国"])
    include_brands: list[str] = Field(default_factory=list)
    exclude_brands: list[str] = Field(default_factory=lambda: ["amazon", "Amazon Basics", "apple"])
    include_sellers: list[str] = Field(default_factory=list)
    exclude_sellers: list[str] = Field(default_factory=lambda: ["amazon", "Amazon Basics", "apple"])
    exclude_keywords: list[str] = Field(default_factory=lambda: ["basic", "graduation", "mother", "mum", "father"])
    include_keywords: list[str] = Field(default_factory=list)
    keyword_match_type: Literal["fuzzy", "phrase", "exact"] = "fuzzy"
    fulfillment_types: list[str] = Field(default_factory=lambda: ["FBA", "FBM"])
    main_image_video: Literal["any", "has_video", "no_video"] = "any"
    product_tags: list[str] = Field(default_factory=list)
    low_price_product: bool = False
    missing_values_pass: bool = True


class CreateCollectionTaskRequest(BaseModel):
    operator: str = "system"
    mode: Literal["mock", "real"] = "real"
    keyword_or_node: str = ""
    market_id: str = Field(default="1")
    table: str = Field(default="bsr_sales_nearly")
    month: str = Field(default="210001")
    page_count: int = Field(default=2, ge=1, le=20)
    page_size: int = Field(default=50, ge=1, le=100)
    top_n: int = Field(default=100, ge=1, le=2000)
    new_release_num: int | None = Field(default=None, ge=1, le=60)
    select_index: int = Field(default=0, ge=0)
    credential_file: str | None = None
    use_cookie_cache: bool = True
    force_login: bool = False
    mock_count: int = Field(default=20, ge=1, le=100)
    include_incomplete: bool = False
    criteria: SelectionCriteria = Field(default_factory=SelectionCriteria)


class SellerSpriteCandidateCollectedCallback(BaseModel):
    collection_task_id: str
    batch_id: str
    status: Literal["success", "partial_success", "failed", "cancelled"]
    items: list[CandidateInput] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    operator: str = "seller_sprite_callback"


class ResolveExceptionRequest(BaseModel):
    operator: str = Field(min_length=1)
    resolved_action: str = Field(min_length=1)
    resolved_reason: str = Field(min_length=1)


class ReopenExceptionRequest(BaseModel):
    operator: str = Field(min_length=1)
    reopen_reason: str = Field(min_length=1)
