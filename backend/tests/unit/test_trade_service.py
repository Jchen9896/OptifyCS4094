import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.models.brokerage_credential  # noqa: F401
from app.core.config import Settings
from app.core.db import Base
from app.core.errors import (
    OptimizationRunNotFoundError,
    PortfolioNotFoundError,
    TradeLegNotAllowedError,
)
from app.core.secret_box import encrypt_json
from app.models.brokerage_credential import BrokerageCredential
from app.models.portfolio import Portfolio
from app.models.trade_submission import TradeSubmission
from app.models.user import User
from app.repositories.brokerage_credential_repository import BrokerageCredentialRepository
from app.repositories.optimization_run_repository import OptimizationRunRepository
from app.repositories.portfolio_repository import PortfolioRepository
from app.repositories.trade_submission_repository import TradeSubmissionRepository
from app.schemas.trade import SubmitSchwabOrdersRequest, TradeOrderLeg
from app.services.brokerage_credential_service import BrokerageCredentialService
from app.services.trade_service import TradeService

# Run plan at $10,000: AAPL 50 -> 60 shares (buy 10), MSFT 25 -> 20 shares (sell 5).
PARAMS = {
    "tickers": ["AAPL", "MSFT"],
    "initial_capital": 10000,
    "current_weights": [0.5, 0.5],
}
RESULT = {"weights": {"AAPL": 0.6, "MSFT": 0.4}, "initial_capital": 10000}
SETUP = {"reference_prices": {"AAPL": 100.0, "MSFT": 200.0}}


@pytest.fixture
def trade_env(tmp_path):
    fernet_key = Fernet.generate_key().decode()
    settings = Settings(
        credentials_fernet_key=fernet_key,
        public_api_base_url="https://127.0.0.1:8000",
        frontend_app_url="http://127.0.0.1:5173",
    )
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        owner = User(email="trader@example.com", password_hash="test-only")
        session.add(owner)
        session.commit()
        owner_id = owner.id
        secrets = {
            "app_key": "key",
            "app_secret": "secret",
            "access_token": "access-live",
            "refresh_token": "refresh-live",
            "access_expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        }
        session.add(
            BrokerageCredential(
                user_id=owner_id,
                provider="schwab",
                callback_url=settings.schwab_oauth_callback_url,
                app_key_hint="key",
                secrets_ciphertext=encrypt_json(secrets, settings),
            )
        )
        portfolio = Portfolio(user_id=owner_id, name="Core", setup=SETUP)
        session.add(portfolio)
        session.flush()
        run = OptimizationRunRepository(session).create(portfolio.id, PARAMS, RESULT)
        session.commit()
        ids = (portfolio.id, run.id)

    return engine, settings, owner_id, ids


class FakeSchwab:
    """Records every order call so tests can prove nothing reached the brokerage."""

    def __init__(self) -> None:
        self.orders: list[bytes] = []
        self.refuse_next = 0
        self.positions = {"securitiesAccount": {"positions": []}}
        self.position_reads = 0
        self.commit_count = lambda: 0
        self.commits_before_order: list[int] = []
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/accounts/accountNumbers"):
            return httpx.Response(200, json=[{"accountNumber": "9999", "hashValue": "hash-1"}])
        if request.method == "GET" and request.url.path.endswith("/accounts/hash-1"):
            self.position_reads += 1
            return httpx.Response(200, json=self.positions)
        if request.method == "POST" and "/orders" in request.url.path:
            self.commits_before_order.append(self.commit_count())
            if self.refuse_next:
                self.refuse_next -= 1
                return httpx.Response(400, json={"message": "Market is closed."})
            self.orders.append(request.read())
            location = f"https://api.schwabapi.com/trader/v1/accounts/hash-1/orders/{len(self.orders)}"
            return httpx.Response(201, headers={"Location": location})
        return httpx.Response(500, json={"message": "unexpected"})


def build_service(session, settings, schwab):
    return TradeService(
        BrokerageCredentialService(BrokerageCredentialRepository(session), settings, schwab.client),
        OptimizationRunRepository(session),
        PortfolioRepository(session),
        TradeSubmissionRepository(session),
        schwab.client,
    )


def submit(trade_env, legs, *, portfolio_id=None, run_id=None, user_id=None, schwab=None):
    engine, settings, owner_id, (saved_portfolio_id, saved_run_id) = trade_env
    schwab = schwab or FakeSchwab()
    with Session(engine) as session:
        commits = {"count": 0}
        event.listen(session, "after_commit", lambda _s: commits.update(count=commits["count"] + 1))
        schwab.commit_count = lambda: commits["count"]
        service = build_service(session, settings, schwab)
        body = SubmitSchwabOrdersRequest(
            portfolio_id=portfolio_id or saved_portfolio_id,
            run_id=run_id or saved_run_id,
            account_hash="hash-1",
            orders=[TradeOrderLeg(symbol=s, side=side, quantity=q) for s, side, q in legs],
        )
        try:
            return service.submit_schwab_orders(user_id or owner_id, body), schwab
        except Exception as error:
            error.schwab = schwab
            raise


def test_submit_schwab_orders_places_whole_share_legs(trade_env):
    response, schwab = submit(trade_env, [("aapl", "buy", 5), ("MSFT", "sell", 2)])

    assert response.account_number == "9999"
    assert [row.status for row in response.results] == ["accepted", "accepted"]
    assert response.results[0].order_id == "1"
    assert len(schwab.orders) == 2
    assert b'"quantity":5' in schwab.orders[0]
    assert b'"SELL"' in schwab.orders[1]


def test_planned_quantity_is_allowed(trade_env):
    response, _ = submit(trade_env, [("AAPL", "buy", 10), ("MSFT", "sell", 5)])
    assert [row.status for row in response.results] == ["accepted", "accepted"]


@pytest.mark.parametrize(
    ("leg", "message"),
    [
        (("TSLA", "buy", 1), "TSLA buy is not part of this run's plan"),
        (("AAPL", "sell", 1), "AAPL sell is not part of this run's plan"),
        (("MSFT", "buy", 1), "MSFT buy is not part of this run's plan"),
        (("AAPL", "buy", 11), "AAPL: 11 shares is more than the 10 shares the plan allows"),
        (("MSFT", "sell", 6), "MSFT: 6 shares is more than the 5 shares the plan allows"),
    ],
)
def test_leg_outside_the_plan_is_rejected_before_any_order(trade_env, leg, message):
    with pytest.raises(TradeLegNotAllowedError, match=message) as caught:
        submit(trade_env, [leg])
    assert caught.value.schwab.orders == []


def test_one_bad_leg_rejects_the_whole_request(trade_env):
    with pytest.raises(TradeLegNotAllowedError) as caught:
        submit(trade_env, [("AAPL", "buy", 5), ("TSLA", "buy", 1)])
    assert caught.value.schwab.orders == []


def test_another_users_portfolio_is_not_found(trade_env):
    with pytest.raises(PortfolioNotFoundError) as caught:
        submit(trade_env, [("AAPL", "buy", 1)], user_id=uuid.uuid4())
    assert caught.value.schwab.orders == []


def test_unknown_portfolio_and_unknown_run_are_not_found(trade_env):
    with pytest.raises(PortfolioNotFoundError):
        submit(trade_env, [("AAPL", "buy", 1)], portfolio_id=uuid.uuid4())
    with pytest.raises(OptimizationRunNotFoundError) as caught:
        submit(trade_env, [("AAPL", "buy", 1)], run_id=uuid.uuid4())
    assert caught.value.schwab.orders == []


def test_request_with_two_orders_for_one_symbol_is_invalid():
    with pytest.raises(ValidationError, match="one order for each symbol"):
        SubmitSchwabOrdersRequest(
            portfolio_id=uuid.uuid4(),
            run_id=uuid.uuid4(),
            orders=[
                TradeOrderLeg(symbol="AAPL", side="buy", quantity=1),
                TradeOrderLeg(symbol="aapl", side="buy", quantity=1),
            ],
        )


def test_same_run_leg_cannot_be_sent_twice(trade_env):
    schwab = FakeSchwab()
    first, _ = submit(trade_env, [("AAPL", "buy", 5)], schwab=schwab)
    second, _ = submit(trade_env, [("AAPL", "buy", 5)], schwab=schwab)

    assert [row.status for row in first.results] == ["accepted"]
    assert [row.status for row in second.results] == ["rejected"]
    assert "already sent" in second.results[0].message
    assert len(schwab.orders) == 1


def test_resend_only_blocks_the_legs_that_were_sent(trade_env):
    schwab = FakeSchwab()
    submit(trade_env, [("AAPL", "buy", 5)], schwab=schwab)
    response, _ = submit(trade_env, [("AAPL", "buy", 5), ("MSFT", "sell", 2)], schwab=schwab)

    assert [row.status for row in response.results] == ["rejected", "accepted"]
    assert len(schwab.orders) == 2


def test_an_order_schwab_refused_can_be_sent_again(trade_env):
    schwab = FakeSchwab()
    schwab.refuse_next = 1
    first, _ = submit(trade_env, [("AAPL", "buy", 5)], schwab=schwab)
    second, _ = submit(trade_env, [("AAPL", "buy", 5)], schwab=schwab)

    assert [row.status for row in first.results] == ["rejected"]
    assert "Market is closed." in first.results[0].message
    assert [row.status for row in second.results] == ["accepted"]
    assert len(schwab.orders) == 1


def test_accepted_leg_keeps_its_brokerage_order_id(trade_env):
    engine, *_ = trade_env
    submit(trade_env, [("AAPL", "buy", 5)])
    with Session(engine) as session:
        rows = list(session.scalars(select(TradeSubmission)))
    assert [(row.symbol, row.side, row.quantity, row.order_id) for row in rows] == [("AAPL", "buy", 5, "1")]


def test_each_claim_is_committed_before_its_order_is_sent(trade_env):
    _, schwab = submit(trade_env, [("AAPL", "buy", 5), ("MSFT", "sell", 2)])
    first, second = schwab.commits_before_order
    assert first >= 1
    assert second > first

def _position(symbol, quantity, value, **instrument):
    return {
        "instrument": {"symbol": symbol, "assetType": "EQUITY", **instrument},
        "longQuantity": quantity,
        "shortQuantity": 0,
        "marketValue": value,
    }


def import_portfolio(trade_env, positions, account_hash="hash-1"):
    _, settings, owner_id, _ = trade_env
    engine = trade_env[0]
    schwab = FakeSchwab()
    schwab.positions = positions
    with Session(engine) as session:
        try:
            return build_service(session, settings, schwab).import_schwab_portfolio(owner_id, account_hash), schwab
        except Exception as error:
            error.schwab = schwab
            raise


def test_import_builds_a_draft_from_the_account_positions(trade_env):
    positions = {
        "securitiesAccount": {
            "positions": [
                _position("AAPL", 10, 3000, description="Apple Inc"),
                _position("MSFT", 5, 1000),
            ]
        }
    }
    draft, schwab = import_portfolio(trade_env, positions)

    assert draft.portfolio_name == "Schwab ...9999"
    assert draft.initial_capital == 4000.0
    assert [(h.symbol, h.name, h.weight_percent, h.quantity) for h in draft.holdings] == [
        ("AAPL", "Apple Inc", 75.0, 10),
        ("MSFT", "MSFT", 25.0, 5),
    ]
    assert schwab.position_reads == 1


def test_import_never_places_an_order_or_saves_a_claim(trade_env):
    engine = trade_env[0]
    _, schwab = import_portfolio(trade_env, {"securitiesAccount": {"positions": [_position("AAPL", 1, 100)]}})
    with Session(engine) as session:
        assert list(session.scalars(select(TradeSubmission))) == []
    assert schwab.orders == []


def test_import_rejects_an_account_that_is_not_the_users(trade_env):
    with pytest.raises(HTTPException) as caught:
        import_portfolio(trade_env, {"securitiesAccount": {"positions": []}}, account_hash="someone-elses")
    assert caught.value.detail["code"] == "schwab_account_unknown"
    assert caught.value.schwab.position_reads == 0


def test_import_rejects_an_account_with_nothing_to_import(trade_env):
    option = _position("SPY240621C00500000", 1, 50, assetType="OPTION")
    with pytest.raises(HTTPException) as caught:
        import_portfolio(trade_env, {"securitiesAccount": {"positions": [option]}})
    assert caught.value.status_code == 422
    assert caught.value.detail["code"] == "schwab_no_importable_positions"


def test_import_reports_an_unreadable_schwab_answer(trade_env):
    with pytest.raises(HTTPException) as caught:
        import_portfolio(trade_env, {"unexpected": True})
    assert caught.value.status_code == 502
    assert caught.value.detail["code"] == "schwab_positions_invalid"
