import httpx
import pytest
from fastapi import HTTPException

from app.brokerage.schwab_positions import positions_import_from_payload
from app.brokerage.schwab_trader import fetch_account_positions


def position(symbol, *, long=0.0, short=0.0, value=0.0, asset="EQUITY", detail=None, description=None):
    instrument = {"symbol": symbol, "assetType": asset}
    if detail:
        instrument["type"] = detail
    if description:
        instrument["description"] = description
    return {"instrument": instrument, "longQuantity": long, "shortQuantity": short, "marketValue": value}


def payload(*positions):
    return {"securitiesAccount": {"accountNumber": "1234", "positions": list(positions)}}


def test_long_stocks_and_etfs_become_weighted_holdings():
    result = positions_import_from_payload(
        payload(
            position("AAPL", long=10, value=3000, description="Apple Inc"),
            position("VTI", long=5.5, value=1000, asset="COLLECTIVE_INVESTMENT", detail="EXCHANGE_TRADED_FUND"),
        )
    )
    assert [(h.symbol, h.name, h.quote_type, h.weight_percent, h.quantity) for h in result.holdings] == [
        ("AAPL", "Apple Inc", "EQUITY", 75.0, 10),
        ("VTI", "VTI", "ETF", 25.0, 5.5),
    ]
    assert result.initial_capital == 4000.0
    assert "market value" in result.notes[-1]


def test_each_holding_keeps_its_market_value_so_the_page_can_pick_a_subset():
    result = positions_import_from_payload(
        payload(position("AAPL", long=1, value=100.456), position("AAPL", long=2, value=300), position("VTI", long=1, value=50))
    )
    assert [(h.symbol, h.market_value) for h in result.holdings] == [("AAPL", 400.46), ("VTI", 50.0)]
    assert round(sum(h.market_value for h in result.holdings), 2) == result.initial_capital


def test_weights_always_total_one_hundred_percent():
    result = positions_import_from_payload(
        payload(*(position(s, long=1, value=100) for s in ("AAA", "BBB", "CCC")))
    )
    assert round(sum(h.weight_percent for h in result.holdings), 4) == 100.0


@pytest.mark.parametrize(
    ("skipped", "message"),
    [
        (position("SPY240621C00500000", long=1, value=50, asset="OPTION"), "not a stock or ETF"),
        (position("VFIAX", long=2, value=50, asset="MUTUAL_FUND"), "not a stock or ETF"),
        (position("MMDA1", long=2, value=50, asset="CASH_EQUIVALENT"), "not a stock or ETF"),
        (position("TSLA", short=3, value=-50), "short position"),
        (position("BRK/B", long=1, value=50), "not a ticker symbol"),
        (position("NOVAL", long=1, value=0), "no market value"),
    ],
)
def test_unsupported_positions_are_skipped_with_a_note(skipped, message):
    result = positions_import_from_payload(payload(position("AAPL", long=1, value=100), skipped))
    assert [h.symbol for h in result.holdings] == ["AAPL"]
    assert any(message in note for note in result.notes)


def test_empty_accounts_give_no_holdings_and_no_capital():
    result = positions_import_from_payload(payload())
    assert result.holdings == []
    assert result.initial_capital == 0.0


def test_a_symbol_listed_twice_is_merged():
    result = positions_import_from_payload(
        payload(position("AAPL", long=1, value=100), position("AAPL", long=2, value=300))
    )
    assert [(h.symbol, h.quantity, h.weight_percent) for h in result.holdings] == [("AAPL", 3, 100.0)]
    assert result.initial_capital == 400.0


@pytest.mark.parametrize("bad", [None, [], {}, {"securitiesAccount": "x"}, {"securitiesAccount": {"positions": "x"}}])
def test_payload_without_an_account_section_is_rejected(bad):
    with pytest.raises(ValueError):
        positions_import_from_payload(bad)


def test_fetch_account_positions_reads_with_the_positions_field():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=payload())

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert fetch_account_positions(access_token="access-1", account_hash="hash-1", client=client) == payload()
    assert seen[0].method == "GET"
    assert seen[0].url.path.endswith("/accounts/hash-1")
    assert seen[0].url.params["fields"] == "positions"
    assert seen[0].headers["Authorization"] == "Bearer access-1"


@pytest.mark.parametrize(("status", "code"), [(401, "schwab_positions_failed"), (200, "schwab_positions_invalid")])
def test_fetch_account_positions_reports_failures(status, code):
    client = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(status, content=b"not json")))
    with pytest.raises(HTTPException) as caught:
        fetch_account_positions(access_token="a", account_hash="h", client=client)
    assert caught.value.status_code == 502
    assert caught.value.detail["code"] == code
