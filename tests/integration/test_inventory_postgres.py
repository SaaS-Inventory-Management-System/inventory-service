from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.infrastructure.database.models import LocationModel


def assert_status(response, expected):
    assert response.status_code == expected, response.text
    return response


def create_location(client, name):
    response = assert_status(client.post("/locations", json={"name": name}), 201)
    return response.json()["id"]


def receive(client, article_id, location_id, quantity):
    return client.post("/stock/receive", json={
        "article_id": article_id,
        "location_id": location_id,
        "quantity": quantity,
    })


def consume(client, article_id, location_id, quantity, **extra):
    return client.post("/stock/consume", json={
        "article_id": article_id,
        "location_id": location_id,
        "quantity": quantity,
        **extra,
    })


def transfer(client, article_id, source, destination, quantity, **extra):
    return client.post("/stock/transfer", json={
        "article_id": article_id,
        "from_location_id": source,
        "to_location_id": destination,
        "quantity": quantity,
        **extra,
    })


def get_balance(client, article_id, location_id):
    response = assert_status(
        client.get(f"/stock/balances/{location_id}/{article_id}"), 200
    )
    return Decimal(str(response.json()["quantity"]))


def get_history(client, article_id, location_id):
    return assert_status(
        client.get(f"/stock/history/{location_id}/{article_id}"), 200
    ).json()


def balance_map(rows):
    return {
        (row["article_id"], row["location_id"]): Decimal(str(row["quantity"]))
        for row in rows
    }


def test_location_crud_search_and_unique_name(pg_client):
    location = create_location(pg_client, "Main warehouse")
    assert_status(pg_client.post("/locations", json={"name": "Main warehouse"}), 409)
    assert_status(pg_client.post("/locations", json={"name": "MAIN WAREHOUSE"}), 409)
    assert_status(pg_client.get(f"/locations/{location}"), 200)

    rows = assert_status(pg_client.get("/locations", params={"search": "warehouse"}), 200).json()
    assert [row["id"] for row in rows] == [location]

    updated = assert_status(pg_client.put(f"/locations/{location}", json={"name": "North warehouse"}), 200)
    assert updated.json()["name"] == "North warehouse"
    assert_status(pg_client.delete(f"/locations/{location}"), 204)
    assert_status(pg_client.get(f"/locations/{location}"), 404)
    assert assert_status(pg_client.get("/locations"), 200).json() == []
    # Soft deletion should release the active-name uniqueness constraint.
    assert create_location(pg_client, "North warehouse") != location


def test_stock_operations_history_and_replay(pg_client, pg_session_factory):
    from app.presentation.dependencies import get_stock_event_repository

    article = str(uuid4())
    a = create_location(pg_client, "A")
    b = create_location(pg_client, "B")

    assert_status(receive(pg_client, article, a, "10.500000"), 200)
    assert get_balance(pg_client, article, a) == Decimal("10.5")

    assert_status(consume(pg_client, article, a, "2.5", reason="Production", reference="C-1"), 200)
    assert get_balance(pg_client, article, a) == Decimal("8")

    moved = assert_status(transfer(pg_client, article, a, b, "3", reason="Relocation", reference="T-1"), 200).json()
    assert Decimal(str(moved["from_balance"]["quantity"])) == Decimal("5")
    assert Decimal(str(moved["to_balance"]["quantity"])) == Decimal("3")

    assert_status(pg_client.post("/stock/adjust", json={
        "article_id": article,
        "location_id": b,
        "counted_quantity": "4.25",
        "reason": "Inventory count",
        "reference": "A-1",
    }), 200)

    expected = {(article, a): Decimal("5"), (article, b): Decimal("4.25")}
    actual = assert_status(pg_client.get("/stock/balances"), 200).json()
    assert balance_map(actual) == expected
    assert len(actual) == 2
    filtered = assert_status(pg_client.get("/stock/balances", params={"location_id": b}), 200).json()
    assert balance_map(filtered) == {(article, b): Decimal("4.25")}
    replay = assert_status(pg_client.post("/stock/replay/preview"), 200).json()
    assert balance_map(replay) == expected
    assert len(replay) == 2

    history_a = get_history(pg_client, article, a)
    history_b = get_history(pg_client, article, b)
    assert len(history_a) == 3
    assert len(history_b) == 2
    assert history_a[2]["id"] == history_b[0]["id"]

    # Check all domain event types and optional fields survive the DB round trip.
    with pg_session_factory.begin() as session:
        tenant = session.get(LocationModel, UUID(a)).tenant_id
        repo = get_stock_event_repository(session)
        events = repo.list_all_events(tenant)
        assert [type(event).__name__ for event in events] == [
            "StockReceived", "StockConsumed", "StockTransferred", "StockAdjusted"
        ]
        assert [event.quantity for event in events[:3]] == [
            Decimal("10.5"), Decimal("2.5"), Decimal("3")
        ]
        assert events[3].counted_quantity == Decimal("4.25")
        assert [event.reason for event in events[1:]] == [
            "Production", "Relocation", "Inventory count"
        ]
        assert [event.reference for event in events[1:]] == ["C-1", "T-1", "A-1"]
        assert [str(event.id) for event in events] == [
            history_a[0]["id"], history_a[1]["id"], history_a[2]["id"], history_b[1]["id"]
        ]
        assert [event.id for event in repo.list_events(tenant, UUID(article), UUID(a))] == [event.id for event in events[:3]]
        assert [event.id for event in repo.list_events(tenant, UUID(article), UUID(b))] == [events[2].id, events[3].id]


def test_delete_location_with_stock_and_history_after_delete(pg_client):
    article = str(uuid4())
    location = create_location(pg_client, "Storage")
    assert_status(receive(pg_client, article, location, "5"), 200)
    assert_status(pg_client.delete(f"/locations/{location}"), 409)
    assert_status(consume(pg_client, article, location, "5"), 200)
    assert_status(pg_client.delete(f"/locations/{location}"), 204)
    assert_status(receive(pg_client, article, location, "1"), 404)
    assert len(get_history(pg_client, article, location)) == 2


def test_invalid_requests_and_rollback(pg_client):
    article = str(uuid4())
    a = create_location(pg_client, "Source")
    b = create_location(pg_client, "Destination")
    assert_status(receive(pg_client, article, str(uuid4()), "1"), 404)
    assert_status(receive(pg_client, article, a, "0"), 422)
    # get_for_update may insert a zero balance; a failed consume must roll it back.
    assert_status(consume(pg_client, article, a, "1"), 409)
    assert assert_status(pg_client.get("/stock/balances"), 200).json() == []
    assert get_history(pg_client, article, a) == []

    assert_status(receive(pg_client, article, a, "3"), 200)
    assert_status(transfer(pg_client, article, a, a, "1"), 422)
    assert_status(transfer(pg_client, article, a, b, "4"), 409)
    actual = assert_status(pg_client.get("/stock/balances"), 200).json()
    assert balance_map(actual) == {(article, a): Decimal("3")}
    assert len(get_history(pg_client, article, a)) == 1
    assert get_history(pg_client, article, b) == []


def test_tenant_isolation_in_repositories(pg_client, pg_session_factory):
    from app.presentation.dependencies import (
        get_location_repository,
        get_stock_balance_repository,
        get_stock_event_repository,
    )

    article = str(uuid4())
    location = create_location(pg_client, "Tenant A warehouse")
    assert_status(receive(pg_client, article, location, "2"), 200)
    other_tenant = uuid4()

    with pg_session_factory.begin() as session:
        locations = get_location_repository(session)
        balances = get_stock_balance_repository(session)
        events = get_stock_event_repository(session)
        assert locations.get_by_id(other_tenant, UUID(location)) is None
        assert balances.get_by_ids(other_tenant, UUID(article), UUID(location)) is None
        assert balances.list_balances(other_tenant) == []
        assert events.list_events(other_tenant, UUID(article), UUID(location)) == []
        assert events.list_all_events(other_tenant) == []


def _parallel_requests(app, first_request, second_request):
    barrier = Barrier(2)

    def worker(request):
        # Each worker sends a separate HTTP request, hence a separate DB session.
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            return request(client)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(worker, first_request)
        second = pool.submit(worker, second_request)
        return first.result(timeout=30), second.result(timeout=30)


def test_concurrent_first_receives(pg_client):
    article = str(uuid4())
    location = create_location(pg_client, "Concurrent receives")
    responses = _parallel_requests(
        pg_client.app,
        lambda client: receive(client, article, location, "7"),
        lambda client: receive(client, article, location, "5"),
    )
    for response in responses:
        assert_status(response, 200)
    assert get_balance(pg_client, article, location) == Decimal("12")
    assert len(get_history(pg_client, article, location)) == 2
    balances = assert_status(pg_client.get("/stock/balances"), 200).json()
    assert len(balances) == 1
    replay = assert_status(pg_client.post("/stock/replay/preview"), 200).json()
    assert balance_map(replay) == balance_map(balances)


def test_concurrent_consumes_do_not_oversell(pg_client):
    article = str(uuid4())
    location = create_location(pg_client, "Concurrent consumes")
    assert_status(receive(pg_client, article, location, "10"), 200)
    responses = _parallel_requests(
        pg_client.app,
        lambda client: consume(client, article, location, "7"),
        lambda client: consume(client, article, location, "7"),
    )
    assert sorted(response.status_code for response in responses) == [200, 409], [response.text for response in responses]
    assert get_balance(pg_client, article, location) == Decimal("3")
    assert len(get_history(pg_client, article, location)) == 2


def test_concurrent_opposite_transfers(pg_client):
    article = str(uuid4())
    a = create_location(pg_client, "A")
    b = create_location(pg_client, "B")
    assert_status(receive(pg_client, article, a, "10"), 200)
    assert_status(receive(pg_client, article, b, "10"), 200)
    responses = _parallel_requests(
        pg_client.app,
        lambda client: transfer(client, article, a, b, "3"),
        lambda client: transfer(client, article, b, a, "2"),
    )
    for response in responses:
        assert_status(response, 200)
    assert get_balance(pg_client, article, a) == Decimal("9")
    assert get_balance(pg_client, article, b) == Decimal("11")
    actual = assert_status(pg_client.get("/stock/balances"), 200).json()
    replay = assert_status(pg_client.post("/stock/replay/preview"), 200).json()
    assert balance_map(replay) == balance_map(actual)
    assert len(get_history(pg_client, article, a)) == 3
    assert len(get_history(pg_client, article, b)) == 3


def test_concurrent_delete_and_receive(pg_client):
    article = str(uuid4())
    location = create_location(pg_client, "Concurrent deletion")
    deleted, received = _parallel_requests(
        pg_client.app,
        lambda client: client.delete(f"/locations/{location}"),
        lambda client: receive(client, article, location, "1"),
    )
    statuses = (deleted.status_code, received.status_code)
    assert statuses in {(204, 404), (409, 200)}, (deleted.text, received.text)
    if statuses == (204, 404):
        assert_status(pg_client.get(f"/locations/{location}"), 404)
        assert get_history(pg_client, article, location) == []
        assert assert_status(pg_client.get("/stock/balances"), 200).json() == []
    else:
        assert_status(pg_client.get(f"/locations/{location}"), 200)
        assert get_balance(pg_client, article, location) == Decimal("1")


def test_postgres_locks_same_balance_but_not_different_article(pg_client, pg_session_factory):
    """Two independent sessions prove lock behavior, without relying on thread timing."""
    from app.presentation.dependencies import (
        get_location_repository,
        get_stock_balance_repository,
    )

    location = create_location(pg_client, "Lock test")
    article_a, article_b = str(uuid4()), str(uuid4())
    assert_status(receive(pg_client, article_a, location, "1"), 200)
    assert_status(receive(pg_client, article_b, location, "1"), 200)
    location, article_a, article_b = map(UUID, (location, article_a, article_b))

    with pg_session_factory.begin() as first:
        tenant = first.get(LocationModel, location).tenant_id
        assert get_location_repository(first).get_by_id_for_share(tenant, location) is not None
        get_stock_balance_repository(first).get_for_update(tenant, article_a, location)

        # Another article at the same location must remain accessible for writing.
        with pg_session_factory.begin() as second:
            second.execute(text("SET LOCAL lock_timeout = '1s'"))
            assert get_location_repository(second).get_by_id_for_share(tenant, location) is not None
            balance = get_stock_balance_repository(second).get_for_update(tenant, article_b, location)
            assert balance.quantity == Decimal("1")

        # But the same balance must be locked by the first transaction.
        with pytest.raises(DBAPIError) as error:
            with pg_session_factory.begin() as second:
                second.execute(text("SET LOCAL lock_timeout = '500ms'"))
                get_location_repository(second).get_by_id_for_share(tenant, location)
                get_stock_balance_repository(second).get_for_update(tenant, article_a, location)
        assert getattr(error.value.orig, "sqlstate", None) == "55P03"

        # An exclusive location lock must also wait for the existing shared lock.
        with pytest.raises(DBAPIError) as error:
            with pg_session_factory.begin() as second:
                second.execute(text("SET LOCAL lock_timeout = '500ms'"))
                get_location_repository(second).get_by_id_for_update(tenant, location)
        assert getattr(error.value.orig, "sqlstate", None) == "55P03"
