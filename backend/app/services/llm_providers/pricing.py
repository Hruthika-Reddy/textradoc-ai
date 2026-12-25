"""Rough cost estimates for the admin dashboard.

USD per million tokens (input, output). Prices change: update this table, or the
dashboard simply under-reports. Unknown models are counted as free.
"""

from __future__ import annotations

from decimal import Decimal

_PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "gemini-2.5-flash": (Decimal("0.30"), Decimal("2.50")),
    "gemini-2.5-flash-lite": (Decimal("0.10"), Decimal("0.40")),
    "gemini-2.5-pro": (Decimal("1.25"), Decimal("10.00")),
    "gemini-2.0-flash": (Decimal("0.10"), Decimal("0.40")),
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "gpt-4o": (Decimal("2.50"), Decimal("10.00")),
    "gpt-4.1-mini": (Decimal("0.40"), Decimal("1.60")),
    "gpt-4.1": (Decimal("2.00"), Decimal("8.00")),
}
_MILLION = Decimal(1_000_000)


def estimate_cost(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    """Estimated USD cost of a call (0 for local or unknown models)."""
    price_in, price_out = _PRICES.get(model, (Decimal(0), Decimal(0)))
    cost = (price_in * tokens_in + price_out * tokens_out) / _MILLION
    return cost.quantize(Decimal("0.000001"))
