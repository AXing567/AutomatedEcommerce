from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP


ZERO = Decimal("0")
CENT = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return ZERO
    return Decimal(str(value))


def money(value: object) -> Decimal:
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def ratio(value: object) -> Decimal:
    return D(value).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


def ceil_decimal(value: Decimal) -> Decimal:
    return value.to_integral_value(rounding=ROUND_CEILING)


def safe_div(numerator: Decimal, denominator: Decimal) -> Decimal:
    if denominator == 0:
        return ZERO
    return numerator / denominator

