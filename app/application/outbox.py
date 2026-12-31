from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from app.domain.events import StockBelowMinimum

@dataclass(frozen=True)
class OutboxEvent:
    id: UUID
    event_type: str
    payload: dict[str, Any]
    occurred_at: datetime


class OutboxRepository(ABC):

    @abstractmethod
    def append(self, event: OutboxEvent) -> None:
        ...


def stock_below_minimum_to_outbox(
    event: StockBelowMinimum
) -> OutboxEvent:

    return OutboxEvent(
        id=event.id,
        event_type="StockBelowMinimum",
        payload={
            "tenant_id": str(event.tenant_id),
            "article_id": str(event.article_id),
            "total_quantity": str(event.total_quantity),
            "minimum_quantity": str(event.minimum_quantity)
        },
        occurred_at=event.occurred_at
    )