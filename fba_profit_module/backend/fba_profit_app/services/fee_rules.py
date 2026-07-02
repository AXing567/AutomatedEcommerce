from __future__ import annotations

from decimal import Decimal
from typing import Any

from fba_profit_app.core.schemas import FbaFeeEstimateRequest, FbaFeeEstimateResult, ReferralFeeBreakdown
from fba_profit_app.rules import amazon_au_2026_06_10 as au_rules
from fba_profit_app.services.money import D, ceil_decimal, money


def marketplace_info(default_exchange_rate: Decimal) -> dict[str, Any]:
    return {
        "code": au_rules.MARKETPLACE_CODE,
        "name": "Amazon Australia",
        "listing_currency": au_rules.LISTING_CURRENCY,
        "cost_currency_default": "CNY",
        "default_exchange_rate_to_cost_currency": default_exchange_rate,
        "fee_rule_version": au_rules.FEE_RULE_VERSION,
        "supported": True,
    }


def fee_rule_summary() -> dict[str, Any]:
    return {
        "fee_rule_version": au_rules.FEE_RULE_VERSION,
        "marketplace": au_rules.MARKETPLACE_CODE,
        "low_price_threshold": au_rules.LOW_PRICE_THRESHOLD,
        "dimensional_weight_divisor": au_rules.DIMENSIONAL_WEIGHT_DIVISOR,
        "referral_categories": [
            {"code": code, "label": item["label"], "mode": item["mode"]}
            for code, item in au_rules.REFERRAL_CATEGORIES.items()
        ],
        "fba_tiers": [
            {
                "code": tier["code"],
                "label": tier["label"],
                "rate_card": tier["rate_card"],
                "storage_size": tier["storage_size"],
                "max_dims_cm": tier["max_dims_cm"],
                "max_unit_weight_g": tier["max_unit_weight_g"],
            }
            for tier in au_rules.FBA_TIERS
        ],
        "monthly_storage_fees": au_rules.MONTHLY_STORAGE_FEES,
        "aged_inventory_surcharges": au_rules.AGED_INVENTORY_SURCHARGES,
    }


def estimate_fba_fee(payload: FbaFeeEstimateRequest) -> FbaFeeEstimateResult:
    warnings: list[str] = []
    dimensional_weight_g = _dimensional_weight_g(
        payload.dimensions.length_cm,
        payload.dimensions.width_cm,
        payload.dimensions.height_cm,
    )
    tier = _select_fba_tier(
        (
            payload.dimensions.length_cm,
            payload.dimensions.width_cm,
            payload.dimensions.height_cm,
        ),
        payload.dimensions.weight_g,
        warnings,
    )
    billable_weight_g = _billable_weight_g(tier, payload.dimensions.weight_g, dimensional_weight_g)
    if tier["code"] == "large_oversize" and billable_weight_g > D("35000"):
        tier = au_rules.FBA_TIERS[-1]
        billable_weight_g = _billable_weight_g(tier, payload.dimensions.weight_g, dimensional_weight_g)
    low_price_applied = payload.flags.is_low_price_program and payload.selling_price < au_rules.LOW_PRICE_THRESHOLD
    fulfillment_fee_per_unit = _fulfillment_fee_for_tier(tier, billable_weight_g, low_price_applied)
    volume_m3 = _volume_m3(payload.dimensions.length_cm, payload.dimensions.width_cm, payload.dimensions.height_cm)
    storage_size = str(tier["storage_size"])
    storage_rate_off_peak = au_rules.MONTHLY_STORAGE_FEES["off_peak"][storage_size]
    storage_rate_peak = au_rules.MONTHLY_STORAGE_FEES["peak"][storage_size]
    storage_fee_per_unit_off_peak = money(volume_m3 * storage_rate_off_peak * payload.storage_months)
    storage_fee_per_unit_peak = money(volume_m3 * storage_rate_peak * payload.storage_months)
    aged_inventory_surcharge_total = _aged_inventory_surcharge_total(
        inventory_age_days=payload.inventory_age_days,
        volume_m3=volume_m3,
        sale_count=payload.sale_count,
    )
    _append_eligibility_warnings(tier, payload.dimensions.weight_g, payload.flags.is_tv, warnings)
    return FbaFeeEstimateResult(
        fee_rule_version=au_rules.FEE_RULE_VERSION,
        marketplace=payload.marketplace,
        size_tier=str(tier["code"]),
        size_tier_label=str(tier["label"]),
        rate_card=str(tier["rate_card"]),
        low_price_applied=low_price_applied,
        billable_weight_g=billable_weight_g,
        dimensional_weight_g=dimensional_weight_g,
        unit_weight_g=payload.dimensions.weight_g,
        fulfillment_fee_per_unit=money(fulfillment_fee_per_unit),
        fulfillment_fee_total=money(fulfillment_fee_per_unit * payload.sale_count),
        storage_fee_per_unit_off_peak=storage_fee_per_unit_off_peak,
        storage_fee_per_unit_peak=storage_fee_per_unit_peak,
        storage_fee_total_off_peak=money(storage_fee_per_unit_off_peak * payload.sale_count),
        storage_fee_total_peak=money(storage_fee_per_unit_peak * payload.sale_count),
        aged_inventory_surcharge_total=aged_inventory_surcharge_total,
        warnings=warnings,
    )


def compute_referral_fee(
    *,
    category_code: str,
    total_sales_price: Decimal,
    sale_count: int,
    override_per_unit: Decimal | None = None,
) -> ReferralFeeBreakdown:
    category = au_rules.REFERRAL_CATEGORIES.get(category_code) or au_rules.REFERRAL_CATEGORIES["other"]
    if override_per_unit is not None:
        return ReferralFeeBreakdown(
            category_code=category_code,
            category_name=f"{category['label']} (manual override)",
            total_sales_price=money(total_sales_price),
            rate_description="manual per-unit referral fee",
            fee_per_unit=money(override_per_unit),
            total_fee=money(override_per_unit * sale_count),
        )
    fee_per_unit, description = _compute_category_referral(category, total_sales_price)
    return ReferralFeeBreakdown(
        category_code=category_code if category_code in au_rules.REFERRAL_CATEGORIES else "other",
        category_name=str(category["label"]),
        total_sales_price=money(total_sales_price),
        rate_description=description,
        fee_per_unit=money(fee_per_unit),
        total_fee=money(fee_per_unit * sale_count),
    )


def _compute_category_referral(category: dict[str, Any], total_sales_price: Decimal) -> tuple[Decimal, str]:
    mode = category["mode"]
    if mode == "fixed":
        rate = D(category["rate"])
        return total_sales_price * rate, f"{rate * 100}% of total sales price"
    if mode == "threshold_total":
        threshold = D(category["threshold"])
        rate = D(category["low_rate"]) if total_sales_price <= threshold else D(category["high_rate"])
        return total_sales_price * rate, f"{rate * 100}% because total sales price {'<=' if total_sales_price <= threshold else '>'} {threshold}"
    if mode == "tiered_portion":
        threshold = D(category["threshold"])
        low_rate = D(category["low_rate"])
        high_rate = D(category["high_rate"])
        low_portion = min(total_sales_price, threshold)
        high_portion = max(D("0"), total_sales_price - threshold)
        fee = low_portion * low_rate + high_portion * high_rate
        return fee, f"{low_rate * 100}% up to {threshold}, {high_rate * 100}% above"
    raise ValueError(f"Unsupported referral fee mode: {mode}")


def _select_fba_tier(dimensions_cm: tuple[Decimal, Decimal, Decimal], unit_weight_g: Decimal, warnings: list[str]) -> dict[str, Any]:
    for tier in au_rules.FBA_TIERS:
        if _fits_dimensions(dimensions_cm, tier["max_dims_cm"]) and unit_weight_g <= tier["max_unit_weight_g"]:
            return tier
    warnings.append("商品尺寸或重量超过常规 AU FBA 分段，已按 Extra large 试算；实际入仓需人工确认。")
    return au_rules.FBA_TIERS[-1]


def _fits_dimensions(dimensions_cm: tuple[Decimal, Decimal, Decimal], max_dims_cm: tuple[Decimal, Decimal, Decimal]) -> bool:
    dims = sorted((D(value) for value in dimensions_cm), reverse=True)
    max_dims = sorted((D(value) for value in max_dims_cm), reverse=True)
    return all(value <= max_value for value, max_value in zip(dims, max_dims, strict=True))


def _dimensional_weight_g(length_cm: Decimal, width_cm: Decimal, height_cm: Decimal) -> Decimal:
    dimensional_kg = length_cm * width_cm * height_cm / au_rules.DIMENSIONAL_WEIGHT_DIVISOR
    return ceil_decimal(dimensional_kg * D("1000"))


def _billable_weight_g(tier: dict[str, Any], unit_weight_g: Decimal, dimensional_weight_g: Decimal) -> Decimal:
    if tier["weight_basis"] == "unit":
        return ceil_decimal(unit_weight_g)
    return ceil_decimal(max(unit_weight_g, dimensional_weight_g))


def _fulfillment_fee_for_tier(tier: dict[str, Any], billable_weight_g: Decimal, low_price_applied: bool) -> Decimal:
    price_key = "low" if low_price_applied else "regular"
    for band in tier["bands"]:
        max_g = band["max_g"]
        if billable_weight_g >= band["min_g"] and (max_g is None or billable_weight_g <= max_g):
            base_fee = D(band[price_key])
            if "extra_per_kg" not in band:
                return base_fee
            extra_units_kg = ceil_decimal(max(D("0"), billable_weight_g - D(band["extra_above_g"])) / D("1000"))
            return base_fee + extra_units_kg * D(band["extra_per_kg"])
    raise ValueError(f"No AU FBA fee band for tier={tier['code']} weight_g={billable_weight_g}")


def _volume_m3(length_cm: Decimal, width_cm: Decimal, height_cm: Decimal) -> Decimal:
    return (length_cm * width_cm * height_cm) / D("1000000")


def _aged_inventory_surcharge_total(inventory_age_days: int | None, volume_m3: Decimal, sale_count: int) -> Decimal:
    if inventory_age_days is None or inventory_age_days < 271:
        return D("0.00")
    for rule in au_rules.AGED_INVENTORY_SURCHARGES:
        max_days = rule["max_days"]
        if inventory_age_days >= rule["min_days"] and (max_days is None or inventory_age_days <= max_days):
            volume_fee = volume_m3 * D(rule["per_cubic_meter"]) * sale_count
            per_unit_minimum = rule["per_unit_minimum"]
            if per_unit_minimum is not None:
                volume_fee = max(volume_fee, D(per_unit_minimum) * sale_count)
            return money(volume_fee)
    return D("0.00")


def _append_eligibility_warnings(tier: dict[str, Any], unit_weight_g: Decimal, is_tv: bool, warnings: list[str]) -> None:
    if tier["code"] in {"large_oversize", "extra_large"}:
        warnings.append("AU Large oversize / Extra large 规则存在邀请制或特殊准入限制，请在发货前确认卖家后台资格。")
    if unit_weight_g > D("23000") and not is_tv:
        warnings.append("AU FBA 通常禁止超过 23kg 的商品，除特定电视/显示器例外。")
