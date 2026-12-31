from abc import ABC, abstractmethod
from decimal import Decimal
from uuid import UUID

from ..domain.entities import Location, StockBalance, StockMinimum
from ..domain.events import StockEvent

class LocationRepository(ABC):
    @abstractmethod
    def get_by_name(self, tenant_id: UUID, name: str) -> Location | None:
        ...

    @abstractmethod
    def save(self, location: Location) -> None:
        ...

    @abstractmethod
    def get_by_id(self, tenant_id: UUID, location_id: UUID) -> Location | None:
        ...

    @abstractmethod
    def list_locations(self, tenant_id: UUID) -> list[Location]:
        ...

    @abstractmethod
    def search(self, tenant_id: UUID, query: str) -> list[Location]:
        ...

    @abstractmethod
    def get_by_id_including_deleted(
        self,
        tenant_id: UUID,
        location_id: UUID
    ) -> Location | None:
        ...

    @abstractmethod
    def get_by_id_for_share(
        self,
        tenant_id: UUID,
        location_id: UUID
    ) -> Location | None:
        ...

    @abstractmethod
    def get_by_id_for_update(
        self,
        tenant_id: UUID,
        location_id: UUID
    ) -> Location | None:
        ...


class StockEventRepository(ABC):
    @abstractmethod
    def append(self, event: StockEvent) -> None:
        pass

    @abstractmethod
    def list_events(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> list[StockEvent]:
        pass

    @abstractmethod
    def list_all_events(self, tenant_id: UUID) -> list[StockEvent]:
        pass


class StockBalanceRepository(ABC):
    @abstractmethod
    def get_by_ids(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> StockBalance | None:
        pass

    @abstractmethod
    def save(self, balance: StockBalance) -> None:
        pass

    @abstractmethod
    def list_balances(
        self,
        tenant_id: UUID,
        location_id: UUID | None = None
    ) -> list[StockBalance]:
        pass

    @abstractmethod
    def get_for_update(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> StockBalance:
        pass

    @abstractmethod
    def get_total_quantity(
        self, 
        tenant_id: UUID, 
        article_id: UUID
    ) -> Decimal:
        ...

    @abstractmethod
    def lock_article(self, tenant_id: UUID, article_id: UUID) -> None:
        ...


class StockMinimumRepository(ABC):

    @abstractmethod
    def save(self, stock_minimum: StockMinimum) -> None:
        ...

    @abstractmethod
    def get_by_article(
        self, tenant_id: UUID, article_id: UUID
    ) -> StockMinimum | None:
        ...

    @abstractmethod
    def list_minimums(self, tenant_id: UUID) -> list[StockMinimum]:
        ...

    @abstractmethod
    def delete(self, tenant_id: UUID, article_id: UUID) -> bool:
        ...