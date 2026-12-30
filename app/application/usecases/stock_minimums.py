from decimal import Decimal
from uuid import UUID

from app.domain.entities import StockMinimum
from app.application.ports import StockMinimumRepository
from app.application.gateway_ports import ArticleGateway
from app.domain.errors import (
    StockMinimumNotFoundError,
    ArticleNotFoundError
)

class SetStockMinimum:
    def __init__(
        self,
        repository: StockMinimumRepository,
        article_gateway: ArticleGateway
    ):
        self.repository = repository
        self.article_gateway = article_gateway

    def __call__(
        self,
        tenant_id: UUID,
        article_id: UUID,
        minimum_quantity: Decimal
    ) -> StockMinimum:
        stock_minimum = StockMinimum(
            tenant_id=tenant_id,
            article_id=article_id,
            minimum_quantity=minimum_quantity
        )
        
        if not self.article_gateway.exists(tenant_id, article_id):
            raise ArticleNotFoundError(
                f"Article with ID '{article_id}' does not exist."
            )

        self.repository.save(stock_minimum)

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
    def __init__(self, repository: StockMinimumRepository):
        self.repository = repository

    def __call__(self, tenant_id: UUID, article_id: UUID) -> None:
        deleted = self.repository.delete(tenant_id, article_id)

        if not deleted:
            raise StockMinimumNotFoundError(
                f"Stock minimum for article '{article_id}' does not exist."
            )