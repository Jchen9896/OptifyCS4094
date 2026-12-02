"""Submit reviewed trade legs to Schwab via the user's BYOK tokens."""

from __future__ import annotations

import uuid

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.brokerage.schwab_positions import positions_import_from_payload
from app.brokerage.schwab_trader import (
    fetch_account_positions,
    list_account_numbers,
    place_equity_market_order,
)
from app.core.config import Settings, get_settings
from app.core.errors import (
    OptimizationRunNotFoundError,
    PortfolioNotFoundError,
    TradeLegNotAllowedError,
)
from app.repositories.optimization_run_repository import OptimizationRunRepository
from app.repositories.portfolio_repository import PortfolioRepository
from app.repositories.trade_submission_repository import TradeSubmissionRepository
from app.schemas.brokerage_import import ImportedHoldingResponse, SchwabPortfolioImportResponse
from app.schemas.trade import (
    SchwabAccountSummary,
    SubmitSchwabOrdersRequest,
    SubmitSchwabOrdersResponse,
    SubmittedOrderResult,
)
from app.services.brokerage_credential_service import BrokerageCredentialService
from app.services.trade_plan import PlannedLeg, plan_trade_legs


class TradeService:
    def __init__(
        self,
        credentials: BrokerageCredentialService,
        runs: OptimizationRunRepository,
        portfolios: PortfolioRepository,
        submissions: TradeSubmissionRepository,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._credentials = credentials
        self._runs = runs
        self._portfolios = portfolios
        self._submissions = submissions
        self._http_client = http_client

    def list_schwab_accounts(self, user_id: uuid.UUID) -> list[SchwabAccountSummary]:
        token = self._credentials.ensure_schwab_access_token(user_id)
        rows = list_account_numbers(access_token=token, client=self._http_client)
        return [SchwabAccountSummary(**row) for row in rows]

    def import_schwab_portfolio(self, user_id: uuid.UUID, account_hash: str) -> SchwabPortfolioImportResponse:
        """Read one of the user's Schwab accounts and return a portfolio draft. This only reads."""
        selected = next(
            (row for row in self.list_schwab_accounts(user_id) if row.account_hash == account_hash),
            None,
        )
        if selected is None:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "schwab_account_unknown",
                    "message": "The selected Schwab account hash is not available for this user.",
                },
            )
        payload = fetch_account_positions(
            access_token=self._credentials.ensure_schwab_access_token(user_id),
            account_hash=selected.account_hash,
            client=self._http_client,
        )
        try:
            draft = positions_import_from_payload(payload)
        except ValueError as exc:
            raise HTTPException(
                status_code=502,
                detail={"code": "schwab_positions_invalid", "message": str(exc)},
            ) from exc
        if not draft.holdings:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "schwab_no_importable_positions",
                    "message": "This account has no long stock or ETF positions to import.",
                },
            )
        return SchwabPortfolioImportResponse(
            portfolio_name=f"Schwab ...{selected.account_number[-4:]}",
            initial_capital=draft.initial_capital,
            holdings=[ImportedHoldingResponse(**vars(row)) for row in draft.holdings],
            notes=draft.notes,
        )

    def submit_schwab_orders(
        self,
        user_id: uuid.UUID,
        body: SubmitSchwabOrdersRequest,
    ) -> SubmitSchwabOrdersResponse:
        # Check every leg before any call to the brokerage. One bad leg rejects all of them.
        self._require_legs_in_plan(user_id, body)
        accounts = self.list_schwab_accounts(user_id)
        if not accounts:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "schwab_no_accounts",
                    "message": "No Schwab brokerage accounts were returned for this authorization.",
                },
            )

        selected = None
        if body.account_hash:
            selected = next((row for row in accounts if row.account_hash == body.account_hash), None)
            if selected is None:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "schwab_account_unknown",
                        "message": "The selected Schwab account hash is not available for this user.",
                    },
                )
        else:
            selected = accounts[0]

        # Fresh token in case listing already refreshed once.
        access_token = self._credentials.ensure_schwab_access_token(user_id)
        results: list[SubmittedOrderResult] = []
        for leg in body.orders:
            # Save the claim before the order is sent. A second request for the same
            # run leg finds the claim and cannot place a second order.
            claim = self._submissions.reserve(
                user_id=user_id,
                run_id=body.run_id,
                account_hash=selected.account_hash,
                symbol=leg.symbol,
                side=leg.side,
                quantity=leg.quantity,
            )
            if claim is None:
                results.append(
                    SubmittedOrderResult(
                        symbol=leg.symbol,
                        side=leg.side,
                        quantity=leg.quantity,
                        status="rejected",
                        order_id=None,
                        message="This order was already sent for this run and account.",
                    )
                )
                continue
            try:
                order_id = place_equity_market_order(
                    access_token=access_token,
                    account_hash=selected.account_hash,
                    symbol=leg.symbol,
                    side=leg.side,
                    quantity=leg.quantity,
                    client=self._http_client,
                )
                self._submissions.record_order_id(claim, order_id)
                results.append(
                    SubmittedOrderResult(
                        symbol=leg.symbol,
                        side=leg.side,
                        quantity=leg.quantity,
                        status="accepted",
                        order_id=order_id,
                        message=None,
                    )
                )
            except HTTPException as exc:
                # Schwab refused the order, so nothing was placed. Free the leg to try again.
                # Any other error leaves the claim, because the order may have been placed.
                self._submissions.release(claim)
                detail = exc.detail
                message = "Order rejected by Schwab."
                if isinstance(detail, dict):
                    message = str(detail.get("message") or message)
                elif isinstance(detail, str):
                    message = detail
                results.append(
                    SubmittedOrderResult(
                        symbol=leg.symbol,
                        side=leg.side,
                        quantity=leg.quantity,
                        status="rejected",
                        order_id=None,
                        message=message,
                    )
                )

        return SubmitSchwabOrdersResponse(
            account_hash=selected.account_hash,
            account_number=selected.account_number,
            results=results,
        )


    def _require_legs_in_plan(self, user_id: uuid.UUID, body: SubmitSchwabOrdersRequest) -> None:
        """Reject any leg that the saved run does not allow, or that is larger than planned."""
        portfolio = self._portfolios.get_for_user(body.portfolio_id, user_id)
        if portfolio is None:
            raise PortfolioNotFoundError()
        run = self._runs.get_for_portfolio(body.run_id, portfolio.id)
        if run is None:
            raise OptimizationRunNotFoundError()
        allowed = plan_trade_legs(
            params=run.params,
            result=run.result,
            holdings={row.symbol: row.quantity for row in portfolio.holdings},
            setup_prices=(portfolio.setup or {}).get("reference_prices") or {},
        )
        for leg in body.orders:
            _require_leg_allowed(leg.symbol, leg.side, leg.quantity, allowed.get(leg.symbol))


def _require_leg_allowed(symbol: str, side: str, quantity: int, planned: PlannedLeg | None) -> None:
    if planned is None or planned.side != side:
        raise TradeLegNotAllowedError(f"{symbol} {side} is not part of this run's plan.")
    if quantity > planned.quantity:
        raise TradeLegNotAllowedError(
            f"{symbol}: {quantity} shares is more than the {planned.quantity} shares the plan allows."
        )


def create_trade_service(
    db: Session,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> TradeService:
    from app.services.brokerage_credential_service import create_brokerage_credential_service

    credentials = create_brokerage_credential_service(db, settings or get_settings(), http_client)
    return TradeService(
        credentials,
        OptimizationRunRepository(db),
        PortfolioRepository(db),
        TradeSubmissionRepository(db),
        http_client,
    )
