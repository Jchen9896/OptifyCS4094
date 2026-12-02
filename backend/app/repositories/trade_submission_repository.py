"""Claim and release order legs so a run leg is not sent twice (Decision 018)."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.trade_submission import TradeSubmission


class TradeSubmissionRepository:
    """Save each claim at once. A claim must exist before its order is sent."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def reserve(
        self,
        *,
        user_id: uuid.UUID,
        run_id: uuid.UUID,
        account_hash: str,
        symbol: str,
        side: str,
        quantity: int,
    ) -> TradeSubmission | None:
        """Save a claim for the leg. Return None when the leg is already claimed."""
        row = TradeSubmission(
            user_id=user_id,
            run_id=run_id,
            account_hash=account_hash,
            symbol=symbol,
            side=side,
            quantity=quantity,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError:
            return None
        self._session.commit()
        return row

    def record_order_id(self, row: TradeSubmission, order_id: str | None) -> None:
        """Keep the brokerage order id with the claim after the order is accepted."""
        row.order_id = order_id
        self._session.commit()

    def release(self, row: TradeSubmission) -> None:
        """Remove a claim after the brokerage rejected the order, so the leg can be sent again."""
        self._session.delete(row)
        self._session.commit()
