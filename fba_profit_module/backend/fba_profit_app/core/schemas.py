from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


MarketplaceCode = Literal["AU"]
CurrencyCode = Literal["AUD", "CNY"]
FulfillmentMethod = Literal["FBA", "FBM"]
TariffUnit = Literal["percent", "fixed"]
SeasonCode = Literal["off_peak", "peak"]
InboundShippingMode = Literal["manual", "auto"]
InboundShippingMethod = Literal["O", "A", "S"]


class DimensionsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    length_cm: Decimal = Field(ge=0)
    width_cm: Decimal = Field(ge=0)
    height_cm: Decimal = Field(ge=0)
    weight_g: Decimal = Field(ge=0)


class MarketplaceInfo(BaseModel):
    code: MarketplaceCode
    name: str
    listing_currency: CurrencyCode
    cost_currency_default: CurrencyCode
    default_exchange_rate_to_cost_currency: Decimal
    fee_rule_version: str
    supported: bool = True


class CostInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_purchase_cost: Decimal = Field(default=Decimal("0"), ge=0, description="单件采购成本，币种为 cost_currency")
    first_freight: Decimal = Field(default=Decimal("0"), ge=0, description="单件头程/入仓成本，币种为 cost_currency")
    other_purchase_cost: Decimal = Field(default=Decimal("0"), ge=0, description="单件其他采购成本，币种为 cost_currency")
    tariff: Decimal = Field(default=Decimal("0"), ge=0)
    tariff_unit: TariffUnit = "percent"
    tax_rate: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)
    prices_include_tax: bool = True
    tax_on_shipping: bool = True


class InboundShippingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: InboundShippingMode = "manual"
    method: InboundShippingMethod = "O"
    conversion_ratio: Decimal = Field(default=Decimal("5000"), gt=0)
    manual_first_freight: Decimal | None = Field(default=None, ge=0)


class MarketingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    advertising_ratio: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    promotion_ratio: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    external_marketing_ratio: Decimal = Field(default=Decimal("0"), ge=0, le=1)


class ReturnInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_total_quantity: int = Field(default=0, ge=0)
    return_resalable_quantity: int = Field(default=0, ge=0)
    return_rate_threshold: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    return_processing_fee: Decimal = Field(default=Decimal("0"), ge=0, description="单件退货处理费，币种为 listing_currency")

    @model_validator(mode="after")
    def validate_resalable_quantity(self) -> "ReturnInput":
        if self.return_resalable_quantity > self.return_total_quantity:
            raise ValueError("return_resalable_quantity 不能大于 return_total_quantity")
        return self


class AmazonFeeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_category: str = "other"
    referral_fee_override: Decimal | None = Field(default=None, ge=0)
    fba_fulfillment_fee_override: Decimal | None = Field(default=None, ge=0)
    fbm_seller_delivery_fee: Decimal = Field(default=Decimal("0"), ge=0)
    fbm_storage_fee: Decimal = Field(default=Decimal("0"), ge=0)
    storage_months: Decimal = Field(default=Decimal("1"), ge=0)
    inventory_age_days: int | None = Field(default=None, ge=0)


class ProductFlagsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_apparel: bool = False
    contains_battery: bool = False
    is_tv: bool = False
    is_meltable_or_frozen: bool = False
    is_low_price_program: bool = True


class FbaFeeEstimateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marketplace: MarketplaceCode = "AU"
    selling_price: Decimal = Field(ge=0)
    dimensions: DimensionsInput
    flags: ProductFlagsInput = Field(default_factory=ProductFlagsInput)
    storage_months: Decimal = Field(default=Decimal("1"), ge=0)
    sale_count: int = Field(default=1, ge=1, le=100000)
    inventory_age_days: int | None = Field(default=None, ge=0)


class ProfitCalculationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marketplace: MarketplaceCode = "AU"
    fulfillment_method: FulfillmentMethod = "FBA"
    sku: str | None = Field(default=None, max_length=80)
    product_name: str | None = Field(default=None, max_length=300)
    sale_count: int = Field(default=1, ge=1, le=100000)
    listing_currency: CurrencyCode = "AUD"
    cost_currency: CurrencyCode = "CNY"
    exchange_rate_to_cost_currency: Decimal = Field(
        default=Decimal("4.80"),
        gt=0,
        description="1 listing_currency 等于多少 cost_currency；例如 1 AUD = 4.80 CNY",
    )
    selling_price: Decimal = Field(default=Decimal("0"), ge=0)
    shipping_income: Decimal = Field(default=Decimal("0"), ge=0)
    dimensions: DimensionsInput = Field(default_factory=lambda: DimensionsInput(length_cm=0, width_cm=0, height_cm=0, weight_g=0))
    costs: CostInput = Field(default_factory=CostInput)
    inbound_shipping: InboundShippingInput = Field(default_factory=InboundShippingInput)
    marketing: MarketingInput = Field(default_factory=MarketingInput)
    returns: ReturnInput = Field(default_factory=ReturnInput)
    amazon_fees: AmazonFeeInput = Field(default_factory=AmazonFeeInput)
    flags: ProductFlagsInput = Field(default_factory=ProductFlagsInput)


class InboundShippingEstimateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marketplace: MarketplaceCode = "AU"
    dimensions: DimensionsInput
    sale_count: int = Field(default=1, ge=1, le=100000)
    method: InboundShippingMethod = "O"
    conversion_ratio: Decimal = Field(default=Decimal("5000"), gt=0)


class ShippingEstimateResult(BaseModel):
    rule_version: str
    marketplace: MarketplaceCode
    method: InboundShippingMethod
    method_name: str
    mode: InboundShippingMode = "auto"
    unit_price_cny_per_kg: Decimal
    actual_weight_kg: Decimal
    volume_weight_kg: Decimal
    chargeable_weight_kg_per_unit: Decimal
    chargeable_weight_kg_total: Decimal
    first_freight_cny_per_unit: Decimal
    first_freight_cny_total: Decimal
    conversion_ratio: Decimal
    warnings: list[str] = Field(default_factory=list)


class ReferralFeeBreakdown(BaseModel):
    category_code: str
    category_name: str
    total_sales_price: Decimal
    rate_description: str
    fee_per_unit: Decimal
    total_fee: Decimal


class FbaFeeEstimateResult(BaseModel):
    fee_rule_version: str
    marketplace: MarketplaceCode
    size_tier: str
    size_tier_label: str
    rate_card: str
    low_price_applied: bool
    billable_weight_g: Decimal
    dimensional_weight_g: Decimal
    unit_weight_g: Decimal
    fulfillment_fee_per_unit: Decimal
    fulfillment_fee_total: Decimal
    storage_fee_per_unit_off_peak: Decimal
    storage_fee_per_unit_peak: Decimal
    storage_fee_total_off_peak: Decimal
    storage_fee_total_peak: Decimal
    aged_inventory_surcharge_total: Decimal
    warnings: list[str] = Field(default_factory=list)


class MoneyBreakdown(BaseModel):
    total: Decimal
    items: dict[str, Decimal]


class ProfitSeasonResult(BaseModel):
    season: SeasonCode
    income_total: Decimal
    total_cost: Decimal
    net_profit: Decimal
    net_profit_cost_currency: Decimal
    profit_margin: Decimal
    roi: Decimal
    break_even_price: Decimal


class ProfitCalculationResult(BaseModel):
    fee_rule_version: str
    marketplace: MarketplaceCode
    fulfillment_method: FulfillmentMethod
    listing_currency: CurrencyCode
    cost_currency: CurrencyCode
    exchange_rate_to_cost_currency: Decimal
    income: MoneyBreakdown
    product_cost: MoneyBreakdown
    marketing_cost: MoneyBreakdown
    amazon_fee: MoneyBreakdown
    after_sale_cost: MoneyBreakdown
    referral_fee: ReferralFeeBreakdown
    fba_fee_estimate: FbaFeeEstimateResult | None
    shipping_estimate: ShippingEstimateResult | None = None
    results: list[ProfitSeasonResult]
    warnings: list[str] = Field(default_factory=list)
    raw_input: dict[str, Any] = Field(default_factory=dict)


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: ProfitCalculationRequest
    selling_prices: list[Decimal] = Field(min_length=1, max_length=20)
    advertising_ratios: list[Decimal] = Field(default_factory=lambda: [Decimal("0")], min_length=1, max_length=20)


class ScenarioItem(BaseModel):
    selling_price: Decimal
    advertising_ratio: Decimal
    off_peak_profit: Decimal
    peak_profit: Decimal | None
    off_peak_margin: Decimal
    peak_margin: Decimal | None


class SnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: ProfitCalculationRequest
    source_module: str | None = Field(default=None, max_length=80)
    related_object_type: str | None = Field(default=None, max_length=80)
    related_object_id: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=500)
    operator: str = Field(default="system", min_length=1, max_length=80)
