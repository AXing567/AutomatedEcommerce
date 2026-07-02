from __future__ import annotations

from decimal import Decimal

from fba_profit_app.core.schemas import (
    FbaFeeEstimateRequest,
    InboundShippingEstimateRequest,
    MarketingInput,
    MoneyBreakdown,
    ProfitCalculationRequest,
    ProfitCalculationResult,
    ProfitSeasonResult,
    ScenarioItem,
    ScenarioRequest,
    ShippingEstimateResult,
)
from fba_profit_app.rules import amazon_au_2026_06_10 as au_rules
from fba_profit_app.services.fee_rules import compute_referral_fee, estimate_fba_fee
from fba_profit_app.services.money import D, money, ratio, safe_div
from fba_profit_app.services.shipping_rules import estimate_inbound_shipping


def calculate_profit(payload: ProfitCalculationRequest) -> ProfitCalculationResult:
    return _calculate_profit(payload, include_break_even=True)


def build_scenarios(payload: ScenarioRequest) -> list[ScenarioItem]:
    scenarios: list[ScenarioItem] = []
    for selling_price in payload.selling_prices:
        for advertising_ratio in payload.advertising_ratios:
            scenario_base = payload.base.model_copy(
                update={
                    "selling_price": selling_price,
                    "marketing": payload.base.marketing.model_copy(update={"advertising_ratio": advertising_ratio}),
                }
            )
            result = _calculate_profit(scenario_base, include_break_even=False)
            off_peak = _season_result(result, "off_peak")
            peak = _season_result(result, "peak")
            scenarios.append(
                ScenarioItem(
                    selling_price=money(selling_price),
                    advertising_ratio=ratio(advertising_ratio),
                    off_peak_profit=off_peak.net_profit,
                    peak_profit=peak.net_profit if peak else None,
                    off_peak_margin=off_peak.profit_margin,
                    peak_margin=peak.profit_margin if peak else None,
                )
            )
    return scenarios


def _calculate_profit(payload: ProfitCalculationRequest, *, include_break_even: bool) -> ProfitCalculationResult:
    warnings: list[str] = []
    if payload.marketplace != "AU":
        warnings.append("第一版仅内置 AU 站点费率，当前请求已按 AU 规则计算。")
    if payload.dimensions.length_cm == 0 or payload.dimensions.width_cm == 0 or payload.dimensions.height_cm == 0 or payload.dimensions.weight_g == 0:
        warnings.append("尺寸或重量为 0，FBA 配送费和仓储费仅为占位试算。")

    sale_count = D(payload.sale_count)
    exchange_rate = _effective_exchange_rate(payload)
    effective_payload, shipping_estimate = _with_effective_inbound_shipping(payload)
    unit_sales_price = payload.selling_price + payload.shipping_income
    income_total = money(unit_sales_price * sale_count)
    referral = compute_referral_fee(
        category_code=payload.amazon_fees.product_category,
        total_sales_price=unit_sales_price,
        sale_count=payload.sale_count,
        override_per_unit=payload.amazon_fees.referral_fee_override,
    )
    fba_estimate = _estimate_fba(effective_payload) if payload.fulfillment_method == "FBA" else None
    product_cost = _product_cost(effective_payload, exchange_rate)
    marketing_cost = _marketing_cost(payload.marketing, unit_sales_price, sale_count)
    after_sale_cost = _after_sale_cost(effective_payload, referral.fee_per_unit, fba_estimate)
    amazon_fee_off_peak, amazon_fee_peak = _amazon_fee(effective_payload, referral.total_fee, fba_estimate)
    if fba_estimate:
        warnings.extend(fba_estimate.warnings)
    if shipping_estimate:
        warnings.extend(shipping_estimate.warnings)

    season_results: list[ProfitSeasonResult] = []
    for season, amazon_fee in (("off_peak", amazon_fee_off_peak), ("peak", amazon_fee_peak)):
        if payload.fulfillment_method == "FBM" and season == "peak":
            continue
        total_cost = money(product_cost.total + marketing_cost.total + amazon_fee.total + after_sale_cost.total)
        net_profit = money(income_total - total_cost)
        season_results.append(
            ProfitSeasonResult(
                season=season,  # type: ignore[arg-type]
                income_total=income_total,
                total_cost=total_cost,
                net_profit=net_profit,
                net_profit_cost_currency=money(net_profit * exchange_rate),
                profit_margin=ratio(safe_div(net_profit, income_total)),
                roi=ratio(safe_div(net_profit, total_cost)),
                break_even_price=D("0"),
            )
        )

    if include_break_even:
        season_results = [
            item.model_copy(update={"break_even_price": _break_even_price(effective_payload, item.season)})
            for item in season_results
        ]

    amazon_fee_default = amazon_fee_off_peak
    if payload.fulfillment_method == "FBA" and amazon_fee_peak.total != amazon_fee_off_peak.total:
        amazon_fee_default = MoneyBreakdown(
            total=amazon_fee_off_peak.total,
            items={
                **amazon_fee_off_peak.items,
                "storage_fee_peak": amazon_fee_peak.items.get("storage_fee", D("0")),
                "total_peak": amazon_fee_peak.total,
            },
        )

    return ProfitCalculationResult(
        fee_rule_version=au_rules.FEE_RULE_VERSION,
        marketplace="AU",
        fulfillment_method=payload.fulfillment_method,
        listing_currency=payload.listing_currency,
        cost_currency=payload.cost_currency,
        exchange_rate_to_cost_currency=exchange_rate,
        income=MoneyBreakdown(
            total=income_total,
            items={
                "selling_price_total": money(payload.selling_price * sale_count),
                "shipping_income_total": money(payload.shipping_income * sale_count),
            },
        ),
        product_cost=product_cost,
        marketing_cost=marketing_cost,
        amazon_fee=amazon_fee_default,
        after_sale_cost=after_sale_cost,
        referral_fee=referral,
        fba_fee_estimate=fba_estimate,
        shipping_estimate=shipping_estimate,
        results=season_results,
        warnings=warnings,
        raw_input=effective_payload.model_dump(mode="json"),
    )


def _with_effective_inbound_shipping(
    payload: ProfitCalculationRequest,
) -> tuple[ProfitCalculationRequest, ShippingEstimateResult | None]:
    if payload.inbound_shipping.mode != "auto":
        manual_first_freight = payload.inbound_shipping.manual_first_freight
        if manual_first_freight is None:
            return payload, None
        return payload.model_copy(update={"costs": payload.costs.model_copy(update={"first_freight": manual_first_freight})}), None

    estimate = estimate_inbound_shipping(
        InboundShippingEstimateRequest(
            marketplace=payload.marketplace,
            dimensions=payload.dimensions,
            sale_count=payload.sale_count,
            method=payload.inbound_shipping.method,
            conversion_ratio=payload.inbound_shipping.conversion_ratio,
        )
    )
    effective_costs = payload.costs.model_copy(update={"first_freight": estimate.first_freight_cny_per_unit})
    return payload.model_copy(update={"costs": effective_costs}), estimate


def _effective_exchange_rate(payload: ProfitCalculationRequest) -> Decimal:
    if payload.cost_currency == payload.listing_currency:
        return D("1")
    return payload.exchange_rate_to_cost_currency


def _cost_to_listing_currency(amount: Decimal, exchange_rate: Decimal) -> Decimal:
    return safe_div(amount, exchange_rate)


def _product_cost(payload: ProfitCalculationRequest, exchange_rate: Decimal) -> MoneyBreakdown:
    sale_count = D(payload.sale_count)
    purchase = money(_cost_to_listing_currency(payload.costs.product_purchase_cost, exchange_rate) * sale_count)
    first_freight = money(_cost_to_listing_currency(payload.costs.first_freight, exchange_rate) * sale_count)
    other_cost = money(_cost_to_listing_currency(payload.costs.other_purchase_cost, exchange_rate) * sale_count)
    landed_cost = purchase + first_freight + other_cost
    if payload.costs.tariff_unit == "percent":
        tariff_fee = money(landed_cost * payload.costs.tariff)
    else:
        tariff_fee = money(payload.costs.tariff)
    tax_fee = _tax_fee(payload)
    return MoneyBreakdown(
        total=money(landed_cost + tariff_fee + tax_fee),
        items={
            "purchase_cost": purchase,
            "first_freight": first_freight,
            "other_purchase_cost": other_cost,
            "tariff_fee": tariff_fee,
            "tax_fee": tax_fee,
        },
    )


def _tax_fee(payload: ProfitCalculationRequest) -> Decimal:
    if not payload.costs.prices_include_tax or payload.costs.tax_rate == 0:
        return D("0.00")
    sale_count = D(payload.sale_count)
    tax_base_per_unit = payload.selling_price + (payload.shipping_income if payload.costs.tax_on_shipping else D("0"))
    tax_base_total = tax_base_per_unit * sale_count
    return money(tax_base_total / (D("1") + payload.costs.tax_rate) * payload.costs.tax_rate)


def _marketing_cost(marketing: MarketingInput, unit_sales_price: Decimal, sale_count: Decimal) -> MoneyBreakdown:
    ad = money(unit_sales_price * marketing.advertising_ratio * sale_count)
    promotion = money(unit_sales_price * marketing.promotion_ratio * sale_count)
    external = money(unit_sales_price * marketing.external_marketing_ratio * sale_count)
    return MoneyBreakdown(
        total=money(ad + promotion + external),
        items={
            "advertising_cost": ad,
            "promotion_cost": promotion,
            "external_marketing_cost": external,
        },
    )


def _estimate_fba(payload: ProfitCalculationRequest) -> FbaFeeEstimateResult:
    estimate = estimate_fba_fee(
        FbaFeeEstimateRequest(
            marketplace=payload.marketplace,
            selling_price=payload.selling_price,
            dimensions=payload.dimensions,
            flags=payload.flags,
            storage_months=payload.amazon_fees.storage_months,
            sale_count=payload.sale_count,
            inventory_age_days=payload.amazon_fees.inventory_age_days,
        )
    )
    if payload.amazon_fees.fba_fulfillment_fee_override is None:
        return estimate
    override = money(payload.amazon_fees.fba_fulfillment_fee_override)
    return estimate.model_copy(
        update={
            "fulfillment_fee_per_unit": override,
            "fulfillment_fee_total": money(override * payload.sale_count),
            "warnings": [*estimate.warnings, "FBA 配送费使用了手动覆盖值。"],
        }
    )


def _amazon_fee(
    payload: ProfitCalculationRequest,
    referral_fee_total: Decimal,
    fba_estimate: FbaFeeEstimateResult | None,
) -> tuple[MoneyBreakdown, MoneyBreakdown]:
    sale_count = D(payload.sale_count)
    if payload.fulfillment_method == "FBM":
        delivery = money(payload.amazon_fees.fbm_seller_delivery_fee * sale_count)
        storage = money(payload.amazon_fees.fbm_storage_fee * sale_count)
        total = money(referral_fee_total + delivery + storage)
        result = MoneyBreakdown(
            total=total,
            items={
                "referral_fee": money(referral_fee_total),
                "seller_delivery_fee": delivery,
                "fbm_storage_fee": storage,
            },
        )
        return result, result
    if fba_estimate is None:
        raise ValueError("FBA estimate is required for FBA calculation")
    off_peak = MoneyBreakdown(
        total=money(
            referral_fee_total
            + fba_estimate.fulfillment_fee_total
            + fba_estimate.storage_fee_total_off_peak
            + fba_estimate.aged_inventory_surcharge_total
        ),
        items={
            "referral_fee": money(referral_fee_total),
            "fba_fulfillment_fee": fba_estimate.fulfillment_fee_total,
            "storage_fee": fba_estimate.storage_fee_total_off_peak,
            "aged_inventory_surcharge": fba_estimate.aged_inventory_surcharge_total,
        },
    )
    peak = MoneyBreakdown(
        total=money(
            referral_fee_total
            + fba_estimate.fulfillment_fee_total
            + fba_estimate.storage_fee_total_peak
            + fba_estimate.aged_inventory_surcharge_total
        ),
        items={
            "referral_fee": money(referral_fee_total),
            "fba_fulfillment_fee": fba_estimate.fulfillment_fee_total,
            "storage_fee": fba_estimate.storage_fee_total_peak,
            "aged_inventory_surcharge": fba_estimate.aged_inventory_surcharge_total,
        },
    )
    return off_peak, peak


def _after_sale_cost(
    payload: ProfitCalculationRequest,
    referral_fee_per_unit: Decimal,
    fba_estimate: FbaFeeEstimateResult | None,
) -> MoneyBreakdown:
    returns = payload.returns
    if returns.return_total_quantity <= 0:
        return MoneyBreakdown(total=D("0.00"), items={"resalable_return_cost": D("0.00"), "unresalable_return_cost": D("0.00")})

    exchange_rate = _effective_exchange_rate(payload)
    unit_landed_cost = (
        _cost_to_listing_currency(payload.costs.product_purchase_cost, exchange_rate)
        + _cost_to_listing_currency(payload.costs.first_freight, exchange_rate)
        + _cost_to_listing_currency(payload.costs.other_purchase_cost, exchange_rate)
    )
    shipping_fee_per_return = (
        fba_estimate.fulfillment_fee_per_unit
        if payload.fulfillment_method == "FBA" and fba_estimate
        else payload.amazon_fees.fbm_seller_delivery_fee
    )
    unresalable_quantity = D(returns.return_total_quantity - returns.return_resalable_quantity)
    resalable_quantity = D(returns.return_resalable_quantity)
    return_processing_fee_total = _return_processing_fee_total(payload)
    unresalable_cost = money((unit_landed_cost + shipping_fee_per_return + D("0.2") * referral_fee_per_unit) * unresalable_quantity)
    resalable_cost = money(return_processing_fee_total + (shipping_fee_per_return + D("0.2") * referral_fee_per_unit) * resalable_quantity)
    return MoneyBreakdown(
        total=money(unresalable_cost + resalable_cost),
        items={
            "resalable_return_cost": resalable_cost,
            "unresalable_return_cost": unresalable_cost,
            "return_processing_fee": return_processing_fee_total,
        },
    )


def _return_processing_fee_total(payload: ProfitCalculationRequest) -> Decimal:
    returns = payload.returns
    if payload.flags.is_apparel:
        return money(returns.return_processing_fee * returns.return_total_quantity)
    threshold_quantity = D(payload.sale_count) * returns.return_rate_threshold
    charged_quantity = max(D("0"), D(returns.return_total_quantity) - threshold_quantity)
    return money(charged_quantity * returns.return_processing_fee)


def _break_even_price(payload: ProfitCalculationRequest, season: str) -> Decimal:
    low = D("0")
    high = max(payload.selling_price * D("2"), D("20"))
    for _ in range(30):
        if _profit_at_price(payload, high, season) >= 0:
            break
        high *= D("2")
    else:
        return money(high)

    for _ in range(40):
        mid = (low + high) / D("2")
        if _profit_at_price(payload, mid, season) >= 0:
            high = mid
        else:
            low = mid
    return money(high)


def _profit_at_price(payload: ProfitCalculationRequest, selling_price: Decimal, season: str) -> Decimal:
    result = _calculate_profit(payload.model_copy(update={"selling_price": selling_price}), include_break_even=False)
    season_result = _season_result(result, season)
    if season_result is None:
        season_result = result.results[0]
    return season_result.net_profit


def _season_result(result: ProfitCalculationResult, season: str) -> ProfitSeasonResult | None:
    return next((item for item in result.results if item.season == season), None)
