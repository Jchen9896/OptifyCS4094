"""Plan whole-share trade legs from a saved optimization run (Decision 018).

The Trade page shows a plan built from the same rules. The server builds the
plan again so a request cannot ask for more than the saved run allows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Side = Literal["buy", "sell"]


@dataclass(frozen=True)
class PlannedLeg:
    """One whole-share order the saved run allows."""

    symbol: str
    side: Side
    quantity: int


def whole_shares(value: float) -> int:
    """Round half up to whole shares, like the page. Never below zero."""
    if not math.isfinite(value):
        return 0
    return max(0, math.floor(value + 0.5))


def _shares_for_weight(weight: float, capital: float, price: float | None) -> float | None:
    if price is None or price <= 0 or capital <= 0 or not math.isfinite(weight):
        return None
    return weight * capital / price


def plan_trade_legs(
    *,
    params: dict,
    result: dict,
    holdings: dict[str, Decimal],
    setup_prices: dict[str, float],
) -> dict[str, PlannedLeg]:
    """Return the allowed leg for each symbol that needs a buy or a sell.

    A symbol with no usable price is left out. The plan cannot size it, and an
    unknown price must never turn into an order to sell the whole holding.
    """
    prices = {**setup_prices, **(params.get("reference_prices") or {})}
    capital = params.get("initial_capital")
    if capital is None:
        capital = result.get("initial_capital") or 0
    target_weights = result.get("weights") or {}
    weight_list = params.get("current_weights") or []
    current_weights = {
        ticker: (weight_list[index] if index < len(weight_list) else 0.0)
        for index, ticker in enumerate(params.get("tickers") or [])
    }

    legs: dict[str, PlannedLeg] = {}
    for symbol in set(target_weights) | set(current_weights):
        price = prices.get(symbol)
        target_raw = _shares_for_weight(target_weights.get(symbol, 0.0), capital, price)
        if target_raw is None:
            continue
        stored = holdings.get(symbol)
        if stored is not None and stored > 0:
            current_raw = float(stored)
        else:
            current_raw = _shares_for_weight(current_weights.get(symbol, 0.0), capital, price) or 0.0
        change = whole_shares(target_raw) - whole_shares(current_raw)
        if change != 0:
            legs[symbol] = PlannedLeg(symbol, "buy" if change > 0 else "sell", abs(change))
    return legs
