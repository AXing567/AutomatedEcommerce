from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fba_profit_app.core.schemas import InboundShippingEstimateRequest, ShippingEstimateResult
from fba_profit_app.rules import sellersprite_au_inbound_2026_06_29 as inbound_rules
from fba_profit_app.services.money import D, money, ratio


def estimate_inbound_shipping(payload: InboundShippingEstimateRequest) -> ShippingEstimateResult:
    warnings: list[str] = []
    if payload.marketplace != "AU":
        warnings.append("第一版仅内置卖家精灵 AU 站点头程价表，当前请求按 AU 规则试算。")

    method_config = inbound_rules.INBOUND_SHIPPING_METHODS[payload.method]
    volume_weight_kg = _volume_weight_kg(
        payload.dimensions.length_cm,
        payload.dimensions.width_cm,
        payload.dimensions.height_cm,
        payload.conversion_ratio,
    )
    actual_weight_kg = _round_decimal(payload.dimensions.weight_g / D("1000"), D("0.001"))
    chargeable_weight_per_unit = max(actual_weight_kg, volume_weight_kg, D("0"))
    chargeable_weight_total = chargeable_weight_per_unit * D(payload.sale_count)
    unit_price = _unit_price(chargeable_weight_total, method_config, warnings)
    first_freight_per_unit = money(unit_price * chargeable_weight_total / D(payload.sale_count)) if unit_price > 0 else D("0.00")

    if chargeable_weight_per_unit <= 0:
        warnings.append("尺寸或重量为 0，卖家精灵头程仅返回占位试算。")

    return ShippingEstimateResult(
        rule_version=inbound_rules.RULE_VERSION,
        marketplace="AU",
        method=payload.method,
        method_name=str(method_config["name"]),
        unit_price_cny_per_kg=money(unit_price),
        actual_weight_kg=ratio(actual_weight_kg),
        volume_weight_kg=ratio(volume_weight_kg),
        chargeable_weight_kg_per_unit=ratio(chargeable_weight_per_unit),
        chargeable_weight_kg_total=ratio(chargeable_weight_total),
        first_freight_cny_per_unit=first_freight_per_unit,
        first_freight_cny_total=money(first_freight_per_unit * payload.sale_count),
        conversion_ratio=payload.conversion_ratio,
        warnings=warnings,
    )


def inbound_shipping_methods_summary() -> list[dict[str, Any]]:
    return [
        {
            "method": method,
            "method_name": str(config["name"]),
            "price_ranges": config["price_ranges"],
        }
        for method, config in inbound_rules.INBOUND_SHIPPING_METHODS.items()
    ]


def _volume_weight_kg(length_cm: Decimal, width_cm: Decimal, height_cm: Decimal, conversion_ratio: Decimal) -> Decimal:
    if conversion_ratio <= 0:
        return D("0.00")
    return money(length_cm * width_cm * height_cm / conversion_ratio)


def _round_decimal(value: Decimal, places: Decimal) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def _unit_price(chargeable_weight_total_kg: Decimal, method_config: dict[str, Any], warnings: list[str]) -> Decimal:
    for price_range in method_config["price_ranges"]:
        min_weight = D(price_range["min"])
        max_weight = price_range["max"]
        if chargeable_weight_total_kg >= min_weight and (max_weight is None or chargeable_weight_total_kg <= D(max_weight)):
            price = price_range["price"]
            if price is None:
                warnings.append(f"{method_config['name']} 当前计费重量段未提供卖家精灵单价。")
                return D("0")
            return D(price)
    warnings.append(f"{method_config['name']} 未匹配到卖家精灵头程价目区间。")
    return D("0")
