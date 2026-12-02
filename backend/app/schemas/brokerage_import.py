"""HTTP schemas for importing a portfolio draft from a connected brokerage (Decision 019)."""

from pydantic import BaseModel


class ImportedHoldingResponse(BaseModel):
    symbol: str
    name: str
    quote_type: str
    weight_percent: float
    quantity: float
    market_value: float


class SchwabPortfolioImportResponse(BaseModel):
    """A draft for the Portfolio manager page. Nothing is saved until the user saves it."""

    portfolio_name: str
    initial_capital: float
    holdings: list[ImportedHoldingResponse]
    notes: list[str]
