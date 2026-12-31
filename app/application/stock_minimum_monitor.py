from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.application.ports import (
    StockBalanceRepository,
    StockMinimumRepository
)
from app.application.stock_minimum_checker import StockMinimumChecker
from app.application.outbox import (
    OutboxRepository,
    stock_below_minimum_to_outbox
)


@dataclass(frozen=True)
class StockMinimumState:
    total_quantity: Decimal
    minimum_quantity: Decimal


class StockMinimumMonitor:

    def __init__(
        self,
        balance_repository: StockBalanceRepository,
        stock_minimum_repository: StockMinimumRepository,
        outbox_repository: OutboxRepository,
        minimum_checker: StockMinimumChecker
    ):
        self.balance_repository = balance_repository
        self.stock_minimum_repository = stock_minimum_repository
        self.outbox_repository = outbox_repository
        self.minimum_checker = minimum_checker

    def capture(
        self,
        tenant_id: UUID,
        article_id: UUID
    ) -> StockMinimumState | None:

        minimum = self.stock_minimum_repository.get_by_article(
            tenant_id,
            article_id
        )

        if minimum is None:
            return None

        total_quantity = self.balance_repository.get_total_quantity(
            tenant_id,
            article_id
        )

        return StockMinimumState(
            total_quantity=total_quantity,
            minimum_quantity=minimum.minimum_quantity
        )

    def check_after_change(
        self,
        tenant_id: UUID,
        article_id: UUID,
        previous_state: StockMinimumState | None
    ) -> None:

        current_state = self.capture(tenant_id, article_id)

        if current_state is None:
            return

        event = self.minimum_checker.check(
            tenant_id=tenant_id,
            article_id=article_id,
            previous_quantity=(
                previous_state.total_quantity
                if previous_state is not None
                else current_state.total_quantity
            ),
            current_quantity=current_state.total_quantity,
            previous_minimum=(
                previous_state.minimum_quantity
                if previous_state is not None
                else None
            ),
            current_minimum=current_state.minimum_quantity
        )

        if event is not None:
            self.outbox_repository.append(
                stock_below_minimum_to_outbox(event)
            )