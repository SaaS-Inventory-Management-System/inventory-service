from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import (
    LocationModel,
    OutboxEventModel,
    StockBalanceModel,
    StockEventModel,
    StockMinimumModel,
)

TENANT_ID = "11111111-1111-4111-8111-111111111111"


def _location(client, name):
    response = client.post("/locations", json={"name": name})
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _stock(client, operation, article_id, location_id, quantity):
    payload = {
        "article_id": str(article_id),
        "location_id": str(location_id),
    }
    if operation == "adjust":
        payload.update(counted_quantity=str(quantity), reason="Physical count")
    else:
        payload["quantity"] = str(quantity)

    response = client.post(f"/stock/{operation}", json=payload)
    assert response.status_code == 200, response.text
    return response


def _set_minimum(client, article_id, quantity):
    response = client.put(
        f"/stock/minimums/{article_id}",
        json={"minimum_quantity": str(quantity)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _events(factory, article_id):
    with factory() as session:
        return session.scalars(
            select(OutboxEventModel)
            .where(OutboxEventModel.payload["article_id"].astext == str(article_id))
            .order_by(OutboxEventModel.occurred_at, OutboxEventModel.id)
        ).all()


def _assert_below_minimum(event, article_id, quantity, minimum):
    assert event.event_type == "StockBelowMinimum"
    assert event.published_at is None
    assert event.payload["tenant_id"] == TENANT_ID
    assert event.payload["article_id"] == str(article_id)
    assert Decimal(event.payload["total_quantity"]) == Decimal(quantity)
    assert Decimal(event.payload["minimum_quantity"]) == Decimal(minimum)


def test_global_minimum_crossing_and_rearming(pg_client, pg_session_factory):
    article_id = uuid4()
    first = _location(pg_client, "Workshop")
    second = _location(pg_client, "Vehicle")
    _stock(pg_client, "receive", article_id, first, "20")
    _stock(pg_client, "receive", article_id, second, "20")
    _set_minimum(pg_client, article_id, "30")

    # A transfer changes individual locations, but not the article's total.
    response = pg_client.post(
        "/stock/transfer",
        json={
            "article_id": str(article_id),
            "from_location_id": first,
            "to_location_id": second,
            "quantity": "15",
        },
    )
    assert response.status_code == 200, response.text
    assert _events(pg_session_factory, article_id) == []

    # Equality is sufficient stock.
    _stock(pg_client, "consume", article_id, second, "10")
    assert _events(pg_session_factory, article_id) == []

    _stock(pg_client, "consume", article_id, second, "1")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "29", "30")
    first_event_id = events[0].id

    # Further consumption while below the minimum must not create duplicates.
    _stock(pg_client, "consume", article_id, second, "1")
    assert len(_events(pg_session_factory, article_id)) == 1

    # Receiving stock up to the exact minimum rearms the crossing.
    _stock(pg_client, "receive", article_id, first, "2")
    assert len(_events(pg_session_factory, article_id)) == 1

    _stock(pg_client, "consume", article_id, first, "1")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 2
    new_event = next(event for event in events if event.id != first_event_id)
    _assert_below_minimum(new_event, article_id, "29", "30")


def test_adjustment_uses_updated_global_total(pg_client, pg_session_factory):
    article_id = uuid4()
    first = _location(pg_client, "Workshop")
    second = _location(pg_client, "Vehicle")
    _stock(pg_client, "receive", article_id, first, "20")
    _stock(pg_client, "receive", article_id, second, "10")
    _set_minimum(pg_client, article_id, "20")

    _stock(pg_client, "adjust", article_id, first, "5")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "15", "20")

    _stock(pg_client, "adjust", article_id, first, "4")
    assert len(_events(pg_session_factory, article_id)) == 1

    _stock(pg_client, "adjust", article_id, first, "10")
    assert len(_events(pg_session_factory, article_id)) == 1

    _stock(pg_client, "adjust", article_id, first, "9")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 2
    assert {Decimal(e.payload["total_quantity"]) for e in events} == {
        Decimal("15"), Decimal("19")
    }


def test_minimum_changes_and_removal(pg_client, pg_session_factory):
    article_id = uuid4()
    location = _location(pg_client, "Workshop")
    _stock(pg_client, "receive", article_id, location, "10")

    _set_minimum(pg_client, article_id, "8")
    assert _events(pg_session_factory, article_id) == []

    # Increasing the minimum can trigger a crossing without changing stock.
    _set_minimum(pg_client, article_id, "12")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "10", "12")

    _set_minimum(pg_client, article_id, "13")
    _set_minimum(pg_client, article_id, "13")
    assert len(_events(pg_session_factory, article_id)) == 1

    _set_minimum(pg_client, article_id, "10")
    assert len(_events(pg_session_factory, article_id)) == 1
    _set_minimum(pg_client, article_id, "11")
    assert len(_events(pg_session_factory, article_id)) == 2

    response = pg_client.delete(f"/stock/minimums/{article_id}")
    assert response.status_code == 204, response.text
    assert len(_events(pg_session_factory, article_id)) == 2

    # With no minimum, consumption must not produce an event.
    _stock(pg_client, "consume", article_id, location, "1")
    assert len(_events(pg_session_factory, article_id)) == 2

    _set_minimum(pg_client, article_id, "11")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 3
    assert any(
        Decimal(e.payload["total_quantity"]) == Decimal("9")
        and Decimal(e.payload["minimum_quantity"]) == Decimal("11")
        for e in events
    )


def test_first_minimum_with_zero_stock_and_crud(pg_client, pg_session_factory):
    article_id = uuid4()
    path = f"/stock/minimums/{article_id}"

    assert pg_client.get(path).status_code == 404

    created = _set_minimum(pg_client, article_id, "5")
    assert created["article_id"] == str(article_id)
    assert Decimal(created["minimum_quantity"]) == Decimal("5")

    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "0", "5")

    response = pg_client.get(path)
    assert response.status_code == 200, response.text
    assert Decimal(response.json()["minimum_quantity"]) == Decimal("5")

    response = pg_client.get("/stock/minimums")
    assert response.status_code == 200, response.text
    assert any(item["article_id"] == str(article_id) for item in response.json())

    assert pg_client.delete(path).status_code == 204
    assert pg_client.get(path).status_code == 404
    assert pg_client.delete(path).status_code == 404


@pytest.mark.parametrize("quantity", ["0", "-1"])
def test_invalid_minimum_is_rejected(pg_client, pg_session_factory, quantity):
    article_id = uuid4()
    path = f"/stock/minimums/{article_id}"

    response = pg_client.put(path, json={"minimum_quantity": quantity})

    assert response.status_code == 422, response.text
    assert pg_client.get(path).status_code == 404
    assert _events(pg_session_factory, article_id) == []


def test_minimum_requires_existing_article(
    pg_client, pg_session_factory, fake_article_gateway
):
    article_id = uuid4()
    fake_article_gateway.article_exists = False

    response = pg_client.put(
        f"/stock/minimums/{article_id}", json={"minimum_quantity": "5"}
    )
    assert response.status_code == 404, response.text
    assert pg_client.get(f"/stock/minimums/{article_id}").status_code == 404
    assert _events(pg_session_factory, article_id) == []


def test_minimum_and_total_are_tenant_scoped(pg_client, pg_session_factory):
    article_id = uuid4()
    location = _location(pg_client, "Workshop")
    _stock(pg_client, "receive", article_id, location, "10")

    other_tenant = uuid4()
    other_location = uuid4()
    with pg_session_factory.begin() as session:
        session.add(LocationModel(
            id=other_location,
            tenant_id=other_tenant,
            name="Other tenant warehouse",
            deleted_at=None,
        ))
        session.flush()
        session.add(StockBalanceModel(
            tenant_id=other_tenant,
            article_id=article_id,
            location_id=other_location,
            quantity=Decimal("100"),
        ))
        session.add(StockMinimumModel(
            tenant_id=other_tenant,
            article_id=article_id,
            minimum_quantity=Decimal("8"),
        ))

    # Another tenant's threshold must not apply here.
    _stock(pg_client, "consume", article_id, location, "3")
    assert _events(pg_session_factory, article_id) == []

    _set_minimum(pg_client, article_id, "5")
    assert _events(pg_session_factory, article_id) == []

    # The other tenant's 100 units must not count towards our total.
    _stock(pg_client, "consume", article_id, location, "3")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "4", "5")


@pytest.mark.parametrize("operation", ["consume", "set_minimum"])
def test_outbox_failure_rolls_back_all_changes(
    pg_client, pg_session_factory, operation
):
    from app.infrastructure.repositories.postgres import PostgresOutboxRepository
    from app.main import app
    from app.presentation.dependencies import get_db, get_outbox_repository

    article_id = uuid4()
    location = _location(pg_client, "Workshop")
    _stock(pg_client, "receive", article_id, location, "15")
    _set_minimum(pg_client, article_id, "10")

    class FailingOutboxRepository(PostgresOutboxRepository):
        def append(self, event):
            # Flush a real outbox row, then simulate a failure.
            super().append(event)
            raise RuntimeError("Simulated outbox failure")

    def override_outbox(session: Session = Depends(get_db, scope="function")):
        return FailingOutboxRepository(session)

    original = app.dependency_overrides.copy()
    app.dependency_overrides[get_outbox_repository] = override_outbox
    try:
        # TestClient's default raise_server_exceptions=True re-raises this error.
        with pytest.raises(RuntimeError, match="Simulated outbox failure"):
            if operation == "consume":
                pg_client.post(
                    "/stock/consume",
                    json={
                        "article_id": str(article_id),
                        "location_id": location,
                        "quantity": "6",
                    },
                )
            else:
                pg_client.put(
                    f"/stock/minimums/{article_id}",
                    json={"minimum_quantity": "20"},
                )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)

    with pg_session_factory() as session:
        balance = session.scalar(
            select(StockBalanceModel.quantity).where(
                StockBalanceModel.article_id == article_id
            )
        )
        minimum = session.scalar(
            select(StockMinimumModel.minimum_quantity).where(
                StockMinimumModel.article_id == article_id
            )
        )
        event_count = session.scalar(
            select(func.count()).select_from(StockEventModel).where(
                StockEventModel.article_id == article_id
            )
        )

    assert balance == Decimal("15")
    assert minimum == Decimal("10")
    assert event_count == 1  # Only the original StockReceived.
    assert _events(pg_session_factory, article_id) == []


def test_concurrent_consumption_at_different_locations(
    pg_client, pg_session_factory
):
    article_id = uuid4()
    first = _location(pg_client, "Workshop")
    second = _location(pg_client, "Vehicle")
    _stock(pg_client, "receive", article_id, first, "15")
    _stock(pg_client, "receive", article_id, second, "15")
    _set_minimum(pg_client, article_id, "20")

    barrier = Barrier(2, timeout=10)

    def consume(location):
        barrier.wait()
        return _stock(pg_client, "consume", article_id, location, "10")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_result = pool.submit(consume, first)
        second_result = pool.submit(consume, second)
        first_result.result(timeout=40)
        second_result.result(timeout=40)

    with pg_session_factory() as session:
        total = session.scalar(
            select(func.sum(StockBalanceModel.quantity)).where(
                StockBalanceModel.article_id == article_id
            )
        )

    assert total == Decimal("10")
    events = _events(pg_session_factory, article_id)
    assert len(events) == 1
    _assert_below_minimum(events[0], article_id, "10", "20")
