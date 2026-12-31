from datetime import timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.application.outbox import stock_below_minimum_to_outbox
from app.application.stock_minimum_checker import StockMinimumChecker


@pytest.mark.parametrize(
    "previous_quantity,current_quantity,previous_minimum,current_minimum,expected",
    [
        ("30", "25", "20", "20", False),
        ("25", "20", "20", "20", False),
        ("20", "15", "20", "20", True),
        ("15", "10", "20", "20", False),
        ("15", "20", "20", "20", False),
        ("25", "25", "20", "30", True),
        ("15", "15", "20", "30", False),
        ("0", "0", None, "20", True),
        ("20", "20", None, "20", False),
        ("15", "15", "20", None, False),
        ("15", "10", None, None, False),
        ("2.000001", "1.999999", "2", "2", True),
    ],
)
def test_stock_below_minimum_transition(
    previous_quantity,
    current_quantity,
    previous_minimum,
    current_minimum,
    expected,
):
    tenant_id = uuid4()
    article_id = uuid4()

    event = StockMinimumChecker().check(
        tenant_id=tenant_id,
        article_id=article_id,
        previous_quantity=Decimal(previous_quantity),
        current_quantity=Decimal(current_quantity),
        previous_minimum=(
            Decimal(previous_minimum) if previous_minimum is not None else None
        ),
        current_minimum=(
            Decimal(current_minimum) if current_minimum is not None else None
        ),
    )

    if not expected:
        assert event is None
        return

    assert event is not None
    assert event.tenant_id == tenant_id
    assert event.article_id == article_id
    assert event.total_quantity == Decimal(current_quantity)
    assert event.minimum_quantity == Decimal(current_minimum)
    assert event.occurred_at.tzinfo == timezone.utc


def test_stock_below_minimum_outbox_mapping():
    tenant_id = uuid4()
    article_id = uuid4()
    event = StockMinimumChecker().check(
        tenant_id=tenant_id,
        article_id=article_id,
        previous_quantity=Decimal("3"),
        current_quantity=Decimal("1.234567"),
        previous_minimum=Decimal("2.000001"),
        current_minimum=Decimal("2.000001"),
    )

    assert event is not None
    outbox = stock_below_minimum_to_outbox(event)

    assert outbox.id == event.id
    assert outbox.event_type == "StockBelowMinimum"
    assert outbox.occurred_at == event.occurred_at
    assert outbox.payload == {
        "tenant_id": str(tenant_id),
        "article_id": str(article_id),
        "total_quantity": "1.234567",
        "minimum_quantity": "2.000001",
    }
