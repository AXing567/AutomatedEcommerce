from __future__ import annotations

import os
from decimal import Decimal
from http import HTTPStatus
from sqlite3 import Connection
from typing import Any

from fastapi import APIRouter, Depends, Query

from fba_profit_app.api.deps import get_db
from fba_profit_app.core.responses import ok
from fba_profit_app.core.schemas import (
    FbaFeeEstimateRequest,
    InboundShippingEstimateRequest,
    ScenarioRequest,
    SnapshotRequest,
    ProfitCalculationRequest,
)
from fba_profit_app.rules import amazon_au_2026_06_10 as au_rules
from fba_profit_app.services import repository
from fba_profit_app.services.calculator import build_scenarios, calculate_profit
from fba_profit_app.services.fee_rules import estimate_fba_fee, fee_rule_summary, marketplace_info
from fba_profit_app.services.shipping_rules import (
    estimate_inbound_shipping,
    inbound_shipping_methods_summary,
)

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> Any:
    return ok({"service": "fba-profit-module", "status": "ok", "version": "0.1.0", "fee_rule_version": au_rules.FEE_RULE_VERSION})


@router.get("/marketplaces")
def marketplaces() -> Any:
    default_rate = Decimal(os.getenv("FBA_PROFIT_DEFAULT_EXCHANGE_RATE_CNY_PER_AUD", "4.80"))
    return ok({"items": [marketplace_info(default_rate)]})


@router.get("/fee-rules")
def fee_rules() -> Any:
    return ok({**fee_rule_summary(), "inbound_shipping_methods": inbound_shipping_methods_summary()})


@router.post("/fba-fee/estimate")
def estimate_fee(payload: FbaFeeEstimateRequest) -> Any:
    return ok(estimate_fba_fee(payload).model_dump())


@router.post("/shipping/inbound-estimate")
def estimate_inbound(payload: InboundShippingEstimateRequest) -> Any:
    return ok(estimate_inbound_shipping(payload).model_dump())


@router.post("/profit/calculate")
def calculate(payload: ProfitCalculationRequest) -> Any:
    return ok(calculate_profit(payload).model_dump())


@router.post("/profit/scenarios")
def scenarios(payload: ScenarioRequest) -> Any:
    return ok({"items": [item.model_dump() for item in build_scenarios(payload)]})


@router.post("/calculations")
def create_snapshot(payload: SnapshotRequest, conn: Connection = Depends(get_db)) -> Any:
    result = calculate_profit(payload.input)
    return ok(repository.save_snapshot(conn, payload, result), status_code=HTTPStatus.CREATED)


@router.get("/calculations")
def list_snapshots(
    related_object_id: str | None = None,
    source_module: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    conn: Connection = Depends(get_db),
) -> Any:
    return ok(
        repository.list_snapshots(
            conn,
            related_object_id=related_object_id,
            source_module=source_module,
            page=page,
            page_size=page_size,
        )
    )


@router.get("/calculations/{calculation_id}")
def get_snapshot(calculation_id: str, conn: Connection = Depends(get_db)) -> Any:
    return ok(repository.get_snapshot(conn, calculation_id))
