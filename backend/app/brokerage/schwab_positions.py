"""Turn a Schwab account positions payload into a portfolio import draft (Decision 019).

The draft has the same shape as the CSV import on the Portfolio manager page:
long stocks and ETFs only, weights from market value, and notes for every
position that was left out.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,14}$")
_WEIGHT_DIGITS = 4


@dataclass(frozen=True)
class ImportedHolding:
    symbol: str
    name: str
    quote_type: str
    weight_percent: float
    quantity: float
    market_value: float


@dataclass(frozen=True)
class PositionsImport:
    initial_capital: float
    holdings: list[ImportedHolding]
    notes: list[str]


def _number(value: object) -> float:
    """Return a finite number, or 0 when the value is missing or not usable."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value) if math.isfinite(value) else 0.0


def _quote_type(instrument: dict) -> str | None:
    """Map a Schwab instrument to the stock types the app supports. None means unsupported."""
    asset_type = str(instrument.get("assetType") or "").upper()
    detail = str(instrument.get("type") or "").upper()
    if detail == "EXCHANGE_TRADED_FUND":
        return "ETF"
    if asset_type == "EQUITY":
        return "EQUITY"
    if asset_type == "COLLECTIVE_INVESTMENT" and detail == "":
        return "ETF"
    return None


def positions_import_from_payload(payload: object) -> PositionsImport:
    """Build the import draft. Raise ValueError when the payload has no account section."""
    account = payload.get("securitiesAccount") if isinstance(payload, dict) else None
    if not isinstance(account, dict):
        raise ValueError("The Schwab response has no securitiesAccount section.")
    positions = account.get("positions") or []
    if not isinstance(positions, list):
        raise ValueError("The Schwab positions are not a list.")

    notes: list[str] = []
    values: dict[str, list] = {}  # symbol -> [name, quote_type, quantity, market_value]
    for position in positions:
        instrument = position.get("instrument") if isinstance(position, dict) else None
        if not isinstance(instrument, dict):
            continue
        symbol = str(instrument.get("symbol") or "").strip().upper()
        if not symbol:
            notes.append("Skipped a position that has no symbol.")
            continue
        long_quantity = _number(position.get("longQuantity"))
        if long_quantity <= 0:
            if _number(position.get("shortQuantity")) > 0:
                notes.append(f"Skipped {symbol} because it is a short position.")
            continue
        quote_type = _quote_type(instrument)
        if quote_type is None:
            notes.append(f"Skipped {symbol} because it is not a stock or ETF.")
            continue
        if not _TICKER.match(symbol):
            notes.append(f"Skipped {symbol} because it is not a ticker symbol the app can price.")
            continue
        market_value = _number(position.get("marketValue"))
        if market_value <= 0:
            notes.append(f"Skipped {symbol} because Schwab sent no market value.")
            continue
        name = str(instrument.get("description") or "").strip() or symbol
        if symbol in values:
            values[symbol][2] += long_quantity
            values[symbol][3] += market_value
        else:
            values[symbol] = [name, quote_type, long_quantity, market_value]

    total = sum(row[3] for row in values.values())
    holdings = [
        ImportedHolding(
            symbol=symbol,
            name=name,
            quote_type=quote_type,
            weight_percent=round(market_value / total * 100, _WEIGHT_DIGITS),
            quantity=quantity,
            market_value=round(market_value, 2),
        )
        for symbol, (name, quote_type, quantity, market_value) in values.items()
    ]
    if holdings:
        # Rounding can leave the total off by a hair. Put the difference on the first holding.
        gap = round(100 - sum(row.weight_percent for row in holdings), _WEIGHT_DIGITS)
        first = holdings[0]
        holdings[0] = replace(first, weight_percent=round(first.weight_percent + gap, _WEIGHT_DIGITS))
        notes.append("Used the current market value of the positions as the initial portfolio value.")
    return PositionsImport(initial_capital=round(total, 2), holdings=holdings, notes=notes)
