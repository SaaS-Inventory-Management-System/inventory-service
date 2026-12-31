from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from app.domain.events import StockBelowMinimum


class StockMinimumChecker:

    def check(
        self,
        tenant_id: UUID,
        article_id: UUID,
        previous_quantity: Decimal,
        current_quantity: Decimal,
        previous_minimum: Decimal | None,
        current_minimum: Decimal | None
    ) -> StockBelowMinimum | None:

        was_below = (
            previous_minimum is not None
            and previous_quantity < previous_minimum
        )

        is_below = (
            current_minimum is not None
            and current_quantity < current_minimum
        )

        if not was_below and is_below:
            return StockBelowMinimum(
                id=uuid4(),
                tenant_id=tenant_id,
                article_id=article_id,
                total_quantity=current_quantity,
                minimum_quantity=current_minimum,
                occurred_at=datetime.now(timezone.utc)
            )

        return None