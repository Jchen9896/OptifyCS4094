import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy import create_engine, event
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
from app.models.user import User
from app.repositories.brokerage_credential_repository import BrokerageCredentialRepository
from app.repositories.optimization_run_repository import OptimizationRunRepository
from app.repositories.portfolio_repository import PortfolioRepository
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
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/accounts/accountNumbers"):
            return httpx.Response(200, json=[{"accountNumber": "9999", "hashValue": "hash-1"}])
        if request.method == "POST" and "/orders" in request.url.path:
            self.orders.append(request.read())
            location = f"https://api.schwabapi.com/trader/v1/accounts/hash-1/orders/{len(self.orders)}"
            return httpx.Response(201, headers={"Location": location})
        return httpx.Response(500, json={"message": "unexpected"})


def submit(trade_env, legs, *, portfolio_id=None, run_id=None, user_id=None):
    engine, settings, owner_id, (saved_portfolio_id, saved_run_id) = trade_env
    schwab = FakeSchwab()
    with Session(engine) as session:
        service = TradeService(
            BrokerageCredentialService(BrokerageCredentialRepository(session), settings, schwab.client),
            OptimizationRunRepository(session),
            PortfolioRepository(session),
            schwab.client,
        )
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
