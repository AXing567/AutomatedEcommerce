from __future__ import annotations

from decimal import Decimal


RULE_VERSION = "sellersprite_au_inbound_2026_06_29"
MARKETPLACE_CODE = "AU"
DEFAULT_CONVERSION_RATIO = Decimal("5000")

INBOUND_SHIPPING_METHODS = {
    "O": {
        "name": "海运",
        "price_ranges": [
            {"min": Decimal("0"), "max": Decimal("2"), "price": Decimal("13.5")},
            {"min": Decimal("2"), "max": Decimal("10"), "price": Decimal("13.5")},
            {"min": Decimal("10"), "max": Decimal("20"), "price": Decimal("13.5")},
            {"min": Decimal("21"), "max": Decimal("70"), "price": Decimal("13.5")},
            {"min": Decimal("71"), "max": Decimal("101"), "price": Decimal("12.5")},
            {"min": Decimal("101"), "max": None, "price": Decimal("10.5")},
        ],
    },
    "A": {
        "name": "空运",
        "price_ranges": [
            {"min": Decimal("0"), "max": Decimal("2"), "price": Decimal("51")},
            {"min": Decimal("2"), "max": Decimal("10"), "price": Decimal("51")},
            {"min": Decimal("10"), "max": Decimal("20"), "price": Decimal("51")},
            {"min": Decimal("21"), "max": Decimal("70"), "price": Decimal("49")},
            {"min": Decimal("71"), "max": Decimal("101"), "price": Decimal("48")},
            {"min": Decimal("101"), "max": None, "price": Decimal("47.5")},
        ],
    },
    "S": {
        "name": "国际快递",
        "price_ranges": [
            {"min": Decimal("0"), "max": Decimal("2"), "price": Decimal("82.65")},
            {"min": Decimal("2"), "max": Decimal("10"), "price": Decimal("82.65")},
            {"min": Decimal("10"), "max": Decimal("20"), "price": Decimal("82.65")},
            {"min": Decimal("21"), "max": Decimal("70"), "price": None},
            {"min": Decimal("71"), "max": Decimal("101"), "price": None},
            {"min": Decimal("101"), "max": None, "price": None},
        ],
    },
}
