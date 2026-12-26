from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID, uuid4

import grpc
import pytest
from sqlalchemy import func, select

from contracts.grpc import product_pb2, product_pb2_grpc

from app.application.gateway_ports import (
    ArticleGatewayError,
    ArticleGatewayUnavailableError,
)
from app.infrastructure.database.models import StockBalanceModel, StockEventModel
from app.infrastructure.gateways.grpc_article_gateway import GrpcArticleGateway


@pytest.mark.parametrize("operation", ["receive", "adjust"])
@pytest.mark.parametrize(
    ("gateway_error", "expected_status"),
    [
        pytest.param(None, 404, id="article-not-found"),
        pytest.param(
            ArticleGatewayUnavailableError, 503, id="product-unavailable"
        ),
        pytest.param(ArticleGatewayError, 502, id="unexpected-grpc-error"),
    ],
)
def test_stock_operation_rejects_invalid_article_without_writes(
    pg_client,
    pg_session_factory,
    fake_article_gateway,
    operation,
    gateway_error,
    expected_status,
):
    location_response = pg_client.post(
        "/locations", json={"name": "gRPC test location"}
    )
    assert location_response.status_code in (200, 201), location_response.text
    location_id = UUID(location_response.json()["id"])
    article_id = uuid4()

    # Start with existing stock so we can detect any unintended modification.
    initial_response = pg_client.post(
        "/stock/receive",
        json={
            "article_id": str(article_id),
            "location_id": str(location_id),
            "quantity": "5",
        },
    )
    assert initial_response.status_code == 200, initial_response.text

    if gateway_error is None:
        fake_article_gateway.article_exists = False
    else:
        fake_article_gateway.error = gateway_error("Simulated product service error.")

    payload = {
        "article_id": str(article_id),
        "location_id": str(location_id),
    }
    if operation == "receive":
        payload["quantity"] = "2"
    else:
        payload["counted_quantity"] = "10"
        payload["reason"] = "Physical count"

    response = pg_client.post(f"/stock/{operation}", json=payload)

    assert response.status_code == expected_status, response.text

    with pg_session_factory() as session:
        event_count = session.scalar(
            select(func.count())
            .select_from(StockEventModel)
            .where(StockEventModel.article_id == article_id)
        )
        quantity = session.scalar(
            select(StockBalanceModel.quantity).where(
                StockBalanceModel.article_id == article_id,
                StockBalanceModel.location_id == location_id,
            )
        )

    assert event_count == 1
    assert quantity == Decimal("5")


class StubProductServicer(product_pb2_grpc.ProductServiceServicer):

    def __init__(self):
        self.article_exists = True
        self.error_code = None
        self.last_request = None

    def ArticleExists(self, request, context):
        self.last_request = request

        if self.error_code is not None:
            context.abort(self.error_code, "Simulated gRPC error.")

        return product_pb2.ArticleExistsResponse(exists=self.article_exists)


@pytest.fixture
def grpc_gateway():
    servicer = StubProductServicer()

    with ThreadPoolExecutor(max_workers=2) as executor:
        server = grpc.server(executor)
        product_pb2_grpc.add_ProductServiceServicer_to_server(servicer, server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()

        try:
            with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                yield GrpcArticleGateway(channel, timeout=5), servicer
        finally:
            server.stop(grace=0).wait()


@pytest.mark.parametrize("article_exists", [True, False])
def test_grpc_gateway_sends_correct_ids(grpc_gateway, article_exists):
    gateway, servicer = grpc_gateway
    servicer.article_exists = article_exists
    tenant_id = uuid4()
    article_id = uuid4()

    assert gateway.exists(tenant_id, article_id) is article_exists
    assert servicer.last_request.tenant_id == str(tenant_id)
    assert servicer.last_request.article_id == str(article_id)


@pytest.mark.parametrize(
    ("grpc_status", "expected_error"),
    [
        (grpc.StatusCode.UNAVAILABLE, ArticleGatewayUnavailableError),
        (grpc.StatusCode.DEADLINE_EXCEEDED, ArticleGatewayUnavailableError),
        (grpc.StatusCode.INTERNAL, ArticleGatewayError),
    ],
)
def test_grpc_gateway_maps_errors(grpc_gateway, grpc_status, expected_error):
    gateway, servicer = grpc_gateway
    servicer.error_code = grpc_status

    with pytest.raises(expected_error) as error:
        gateway.exists(uuid4(), uuid4())

    # Check the exact class, since the unavailable error is a subclass.
    assert type(error.value) is expected_error
