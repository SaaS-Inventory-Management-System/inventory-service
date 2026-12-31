from decimal import Decimal
from uuid import UUID

from app.domain.entities import StockMinimum
from app.application.ports import StockMinimumRepository, StockBalanceRepository
from app.application.gateway_ports import ArticleGateway
from app.application.stock_minimum_monitor import StockMinimumMonitor
from app.domain.errors import (
    StockMinimumNotFoundError,
    ArticleNotFoundError
)

class SetStockMinimum:
    def __init__(
        self,
        repository: StockMinimumRepository,
        article_gateway: ArticleGateway,
        balance_repository: StockBalanceRepository,
        minimum_monitor: StockMinimumMonitor
    ):
        self.repository = repository
        self.article_gateway = article_gateway
        self.balance_repository = balance_repository
        self.minimum_monitor = minimum_monitor
        
    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        minimum_quantity: Decimal
    ) -> StockMinimum:

        # validate the new stock minimum
        stock_minimum = StockMinimum(
            tenant_id=tenant_id,
            article_id=article_id,
            minimum_quantity=minimum_quantity
        )

        # check if article exists
        if not self.article_gateway.exists(tenant_id, article_id):
            raise ArticleNotFoundError(
                f"Article with ID '{article_id}' does not exist."
            )

        # lock article-level stock
        self.balance_repository.lock_article(tenant_id, article_id)

        # capture previous state
        previous_state = self.minimum_monitor.capture(
            tenant_id,
            article_id
        )

        # save the new minimum
        self.repository.save(stock_minimum)

        # check if stock has fallen below the minimum
        self.minimum_monitor.check_after_change(
            tenant_id,
            article_id,
            previous_state
        )

        return stock_minimum

class GetStockMinimum:
    def __init__(self, repository: StockMinimumRepository):
        self.repository = repository

    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID
    ) -> StockMinimum:
        stock_min = self.repository.get_by_article(tenant_id, article_id)

        if stock_min is None:
            raise StockMinimumNotFoundError(
                f"Stock minimum for article '{article_id}' does not exist."
            )

        return stock_min

class ListStockMinimums:
    def __init__(self, repository: StockMinimumRepository):
        self.repository = repository

    def __call__(self, tenant_id: UUID) -> list[StockMinimum]:
        return self.repository.list_minimums(tenant_id)

class RemoveStockMinimum:
    def __init__(
        self, 
        repository: StockMinimumRepository, 
        balance_repository: StockBalanceRepository
    ):
        self.repository = repository
        self.balance_repository = balance_repository

    def __call__(self, tenant_id: UUID, article_id: UUID) -> None:
        self.balance_repository.lock_article(tenant_id, article_id)

        deleted = self.repository.delete(tenant_id, article_id)

        if not deleted:
            raise StockMinimumNotFoundError(
                f"Stock minimum for article '{article_id}' does not exist."
            )