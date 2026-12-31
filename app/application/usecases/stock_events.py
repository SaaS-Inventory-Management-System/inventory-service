from decimal import Decimal
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.domain.entities import StockBalance
from app.domain.events import (
    StockReceived, 
    StockConsumed, 
    StockTransferred,
    StockAdjusted
)
from app.application.ports import (
    StockEventRepository, 
    StockBalanceRepository, 
    LocationRepository
)
from app.application.gateway_ports import ArticleGateway
from app.application.stock_minimum_monitor import StockMinimumMonitor
from app.domain.errors import (
    LocationNotFoundError,
    ArticleNotFoundError
)
from ..stock_balance_projector import StockBalanceProjector


class ReceiveStock:
    def __init__(
        self, 
        event_repository: StockEventRepository,
        balance_repository: StockBalanceRepository,
        location_repository: LocationRepository,
        projector: StockBalanceProjector,
        article_gateway: ArticleGateway
    ):
        self.event_repository = event_repository
        self.balance_repository = balance_repository
        self.location_repository = location_repository
        self.projector = projector
        self.article_gateway = article_gateway

    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID,
        quantity: Decimal,
        reference: str | None = None
    ) -> StockBalance:

        # check if article exists
        if not self.article_gateway.exists(tenant_id, article_id):
            raise ArticleNotFoundError(
                f"Article with ID '{article_id}' does not exist."
            )

        # lock article-level stock
        self.balance_repository.lock_article(tenant_id, article_id)

        # check if location exists
        location = self.location_repository.get_by_id_for_share(
            tenant_id,
            location_id
        )
        if location is None:
            raise LocationNotFoundError(
                f"Location with ID '{location_id}' does not exist."
            )

        # create the event
        event = StockReceived(
            id=uuid4(),
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id,
            quantity=quantity,
            occurred_at=datetime.now(timezone.utc),
            reference=reference
        )

        # get current balance
        current_balance = self.balance_repository.get_for_update(
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id
        )

        # calculate new balance from event 
        new_balance = self.projector.apply(
            balance=current_balance,
            event=event
        )

        # append event
        self.event_repository.append(event)

        # save new balance
        self.balance_repository.save(new_balance)

        return new_balance

class ConsumeStock:
    def __init__(
        self, 
        event_repository: StockEventRepository,
        balance_repository: StockBalanceRepository,
        location_repository: LocationRepository,
        projector: StockBalanceProjector,
        minimum_monitor: StockMinimumMonitor
    ):
        self.event_repository = event_repository
        self.balance_repository = balance_repository
        self.location_repository = location_repository
        self.projector = projector
        self.minimum_monitor = minimum_monitor
    
    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID,
        quantity: Decimal,
        reason: str | None = None,
        reference: str | None = None
    ) -> StockBalance:
        # lock article-level stock
        self.balance_repository.lock_article(tenant_id, article_id)

        # check if location exists
        location = self.location_repository.get_by_id_for_share(
            tenant_id,
            location_id
        )
        if location is None:
            raise LocationNotFoundError(
                f"Location with ID '{location_id}' does not exist."
            )

        # get minimum quantity
        previous_state = self.minimum_monitor.capture(
            tenant_id,
            article_id
        )

        # create the event
        event = StockConsumed(
            id=uuid4(),
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id,
            quantity=quantity,
            occurred_at=datetime.now(timezone.utc),
            reason=reason,
            reference=reference
        )

        # get current balance
        current_balance = self.balance_repository.get_for_update(
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id
        )

        # calculate new balance from event 
        new_balance = self.projector.apply(
            balance=current_balance,
            event=event
        )

        # append event
        self.event_repository.append(event)

        # save new balance
        self.balance_repository.save(new_balance)

        # check if stock has fallen below the minimum
        if previous_state is not None:
            self.minimum_monitor.check_after_change(
                tenant_id,
                article_id,
                previous_state
            )

        return new_balance

class TransferStock:
    def __init__(
        self,
        location_repository: LocationRepository,
        event_repository: StockEventRepository,
        balance_repository: StockBalanceRepository,
        projector: StockBalanceProjector
    ):
        self.event_repository = event_repository
        self.balance_repository = balance_repository
        self.location_repository = location_repository
        self.projector = projector
    
    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        from_location_id: UUID,
        to_location_id: UUID,
        quantity: Decimal,
        reason: str | None = None,
        reference: str | None = None
    ) -> tuple[StockBalance, StockBalance]:

        # check if both locations exist
        location_ids = sorted([from_location_id, to_location_id])

        for location_id in location_ids:
            location = self.location_repository.get_by_id_for_share(
                tenant_id=tenant_id,
                location_id=location_id
            )

            if location is None:
                raise LocationNotFoundError(
                    f"Location '{location_id}' not found."
                )

        # create the event
        event = StockTransferred(
            id=uuid4(),
            tenant_id=tenant_id,
            article_id=article_id,
            from_location_id=from_location_id,
            to_location_id=to_location_id,
            quantity=quantity,
            occurred_at=datetime.now(timezone.utc),
            reason=reason,
            reference=reference
        )

        # get current balances
        balances = {}
        for location_id in location_ids:
            balance = self.balance_repository.get_for_update(
                tenant_id=tenant_id,
                article_id=article_id,
                location_id=location_id
            )

            balances[location_id] = balance

        current_from_balance = balances[from_location_id]
        current_to_balance = balances[to_location_id]

        # calculate new balances from event 
        new_from_balance, new_to_balance = self.projector.apply_transfer(
            from_balance=current_from_balance,
            to_balance=current_to_balance,
            event=event
        )

        # append event
        self.event_repository.append(event)
        
        # save new balances
        self.balance_repository.save(new_from_balance)
        self.balance_repository.save(new_to_balance)

        return new_from_balance, new_to_balance

class AdjustStock:

    def __init__(
        self,
        location_repository: LocationRepository,
        event_repository: StockEventRepository,
        balance_repository: StockBalanceRepository,
        projector: StockBalanceProjector,
        article_gateway: ArticleGateway,
        minimum_monitor: StockMinimumMonitor
    ):
        self.location_repository = location_repository
        self.event_repository = event_repository
        self.balance_repository = balance_repository
        self.projector = projector
        self.article_gateway = article_gateway
        self.minimum_monitor = minimum_monitor

    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID,
        counted_quantity: Decimal,
        reason: str,
        reference: str | None = None
    ) -> StockBalance:

        # check if article exists
        if not self.article_gateway.exists(tenant_id, article_id):
            raise ArticleNotFoundError(
                f"Article with ID '{article_id}' does not exist."
            )

        # lock article-level stock
        self.balance_repository.lock_article(tenant_id, article_id)

        # check if location exists
        location = self.location_repository.get_by_id_for_share(
            tenant_id,
            location_id
        )
        if location is None:
            raise LocationNotFoundError(
                f"Location with ID '{location_id}' does not exist."
            )

        # get minimum quantity
        previous_state = self.minimum_monitor.capture(
            tenant_id,
            article_id
        )
            
        # create the event   
        event = StockAdjusted(
            id=uuid4(),
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id,
            counted_quantity=counted_quantity,
            occurred_at=datetime.now(timezone.utc),
            reason=reason,
            reference=reference
        )

        # update balance
        current_balance = self.balance_repository.get_for_update(
            tenant_id=tenant_id,
            article_id=article_id,
            location_id=location_id
        )
        new_balance = self.projector.apply(
            balance=current_balance,
            event=event
        )

        # append event
        self.event_repository.append(event)
        
        # save new balance
        self.balance_repository.save(new_balance)

        # check if stock has fallen below the minimum
        if previous_state is not None:
            self.minimum_monitor.check_after_change(
                tenant_id,
                article_id,
                previous_state
            )

        return new_balance