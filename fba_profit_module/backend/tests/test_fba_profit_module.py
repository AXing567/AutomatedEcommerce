from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from fba_profit_app.core.schemas import DimensionsInput, FbaFeeEstimateRequest, InboundShippingEstimateRequest, ProfitCalculationRequest
from fba_profit_app.main import create_app
from fba_profit_app.services.calculator import calculate_profit
from fba_profit_app.services.fee_rules import compute_referral_fee, estimate_fba_fee
from fba_profit_app.services.shipping_rules import estimate_inbound_shipping


def test_au_small_envelope_fee_matches_sellersprite_sample() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("19.99"),
            dimensions=DimensionsInput(length_cm=20, width_cm=14, height_cm=1, weight_g=75),
        )
    )

    assert result.size_tier == "small_envelope"
    assert result.fulfillment_fee_per_unit == Decimal("3.77")


def test_au_parcel_dimensional_weight_matches_sellersprite_sample() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("49.99"),
            dimensions=DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360),
        )
    )

    assert result.size_tier == "parcel"
    assert result.dimensional_weight_g == Decimal("1904")
    assert result.billable_weight_g == Decimal("1904")
    assert result.fulfillment_fee_per_unit == Decimal("9.71")


def test_au_small_oversize_extra_weight_rounds_up_by_kg() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("89.99"),
            dimensions=DimensionsInput(length_cm=60, width_cm=20, height_cm=18, weight_g=1500),
        )
    )

    assert result.size_tier == "small_oversize"
    assert result.dimensional_weight_g == Decimal("5400")
    assert result.fulfillment_fee_per_unit == Decimal("11.54")


def test_au_large_oversize_fee_matches_sellersprite_sample() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("299.00"),
            dimensions=DimensionsInput(length_cm=94, width_cm=65, height_cm=Decimal("8.8"), weight_g=20000),
        )
    )

    assert result.size_tier == "large_oversize"
    assert result.fulfillment_fee_per_unit == Decimal("16.86")


def test_au_low_price_fba_discount_applies() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("12.99"),
            dimensions=DimensionsInput(length_cm=10, width_cm=10, height_cm=6, weight_g=250),
        )
    )

    assert result.size_tier == "parcel"
    assert result.low_price_applied is True
    assert result.fulfillment_fee_per_unit == Decimal("5.90")


def test_sellersprite_au_fba_fee_extra_large_volume_sample() -> None:
    result = estimate_fba_fee(
        FbaFeeEstimateRequest(
            selling_price=Decimal("299.00"),
            dimensions=DimensionsInput(length_cm=116, width_cm=100, height_cm=80, weight_g=1),
        )
    )

    assert result.size_tier == "extra_large"
    assert result.dimensional_weight_g == Decimal("232000")
    assert result.fulfillment_fee_per_unit == Decimal("153.40")


def test_referral_fee_tiered_portion() -> None:
    result = compute_referral_fee(
        category_code="jewellery",
        total_sales_price=Decimal("250"),
        sale_count=2,
    )

    assert result.fee_per_unit == Decimal("32.50")
    assert result.total_fee == Decimal("65.00")


def test_sellersprite_au_inbound_shipping_uses_total_chargeable_weight_band() -> None:
    result = estimate_inbound_shipping(
        InboundShippingEstimateRequest(
            dimensions=DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360),
            sale_count=100,
            method="O",
            conversion_ratio=Decimal("5000"),
        )
    )

    assert result.rule_version == "sellersprite_au_inbound_2026_06_29"
    assert result.volume_weight_kg == Decimal("1.5200")
    assert result.actual_weight_kg == Decimal("1.3600")
    assert result.chargeable_weight_kg_per_unit == Decimal("1.5200")
    assert result.chargeable_weight_kg_total == Decimal("152.0000")
    assert result.unit_price_cny_per_kg == Decimal("10.50")
    assert result.first_freight_cny_per_unit == Decimal("15.96")


def test_sellersprite_au_inbound_shipping_methods_for_single_unit() -> None:
    dimensions = DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360)

    ocean = estimate_inbound_shipping(InboundShippingEstimateRequest(dimensions=dimensions, sale_count=1, method="O"))
    air = estimate_inbound_shipping(InboundShippingEstimateRequest(dimensions=dimensions, sale_count=1, method="A"))
    express = estimate_inbound_shipping(InboundShippingEstimateRequest(dimensions=dimensions, sale_count=1, method="S"))

    assert ocean.first_freight_cny_per_unit == Decimal("20.52")
    assert air.first_freight_cny_per_unit == Decimal("77.52")
    assert express.first_freight_cny_per_unit == Decimal("125.63")


def test_profit_calculation_returns_off_peak_and_peak() -> None:
    result = calculate_profit(
        ProfitCalculationRequest(
            product_name="AU test item",
            selling_price=Decimal("39.99"),
            sale_count=10,
            exchange_rate_to_cost_currency=Decimal("4.80"),
            dimensions=DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360),
            costs={
                "product_purchase_cost": Decimal("42"),
                "first_freight": Decimal("8"),
                "other_purchase_cost": Decimal("2"),
                "tariff": Decimal("0.03"),
                "tariff_unit": "percent",
            },
            marketing={"advertising_ratio": Decimal("0.08")},
            amazon_fees={"product_category": "home_kitchen", "storage_months": Decimal("1")},
        )
    )

    assert result.fee_rule_version == "sellersprite_au_fba_2026_06_30"
    assert result.fba_fee_estimate is not None
    assert {item.season for item in result.results} == {"off_peak", "peak"}
    assert result.results[0].break_even_price > 0


def test_profit_calculation_uses_auto_inbound_shipping_as_first_freight() -> None:
    result = calculate_profit(
        ProfitCalculationRequest(
            selling_price=Decimal("39.99"),
            sale_count=100,
            exchange_rate_to_cost_currency=Decimal("4.80"),
            dimensions=DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360),
            costs={
                "product_purchase_cost": Decimal("42"),
                "first_freight": Decimal("999"),
                "other_purchase_cost": Decimal("2"),
                "tariff": Decimal("0"),
                "tariff_unit": "percent",
            },
            inbound_shipping={"mode": "auto", "method": "O", "conversion_ratio": Decimal("5000")},
            amazon_fees={"product_category": "home_kitchen", "storage_months": Decimal("1")},
        )
    )

    assert result.shipping_estimate is not None
    assert result.shipping_estimate.first_freight_cny_per_unit == Decimal("15.96")
    assert result.product_cost.items["first_freight"] == Decimal("332.50")
    assert result.raw_input["costs"]["first_freight"] == "15.96"


def test_manual_inbound_shipping_override_keeps_backward_compatible_cost_field() -> None:
    result = calculate_profit(
        ProfitCalculationRequest(
            selling_price=Decimal("39.99"),
            sale_count=10,
            exchange_rate_to_cost_currency=Decimal("4.80"),
            dimensions=DimensionsInput(length_cm=32, width_cm=17, height_cm=14, weight_g=1360),
            costs={"product_purchase_cost": Decimal("42"), "first_freight": Decimal("8"), "other_purchase_cost": Decimal("2")},
            inbound_shipping={"mode": "manual", "manual_first_freight": Decimal("12.34")},
            amazon_fees={"product_category": "home_kitchen", "storage_months": Decimal("1")},
        )
    )

    assert result.shipping_estimate is None
    assert result.product_cost.items["first_freight"] == Decimal("25.71")
    assert result.raw_input["costs"]["first_freight"] == "12.34"


def test_api_health_and_calculate(tmp_path) -> None:
    database_url = f"sqlite:///{tmp_path / 'fba_profit.sqlite3'}"
    with TestClient(create_app(database_url=database_url)) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200

        response = client.post(
            "/api/v1/profit/calculate",
            json={
                "selling_price": "39.99",
                "sale_count": 1,
                "dimensions": {"length_cm": "32", "width_cm": "17", "height_cm": "14", "weight_g": "1360"},
                "amazon_fees": {"product_category": "home_kitchen"},
            },
        )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["fba_fee_estimate"]["fulfillment_fee_per_unit"] == 9.71


def test_api_inbound_shipping_estimate(tmp_path) -> None:
    database_url = f"sqlite:///{tmp_path / 'fba_profit.sqlite3'}"
    with TestClient(create_app(database_url=database_url)) as client:
        response = client.post(
            "/api/v1/shipping/inbound-estimate",
            json={
                "dimensions": {"length_cm": "32", "width_cm": "17", "height_cm": "14", "weight_g": "1360"},
                "sale_count": 100,
                "method": "O",
                "conversion_ratio": "5000",
            },
        )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["method"] == "O"
    assert data["first_freight_cny_per_unit"] == 15.96
