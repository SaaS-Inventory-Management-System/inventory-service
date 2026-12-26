from uuid import UUID

import grpc

from contracts.grpc import product_pb2, product_pb2_grpc

from app.application.gateway_ports import (
    ArticleGateway,
    ArticleGatewayError,
    ArticleGatewayUnavailableError,
)


class GrpcArticleGateway(ArticleGateway):

    def __init__(self, channel: grpc.Channel, timeout: float = 5.0):
        self.stub = product_pb2_grpc.ProductServiceStub(channel)
        self.timeout = timeout

    def exists(self, tenant_id: UUID, article_id: UUID) -> bool:
        request = product_pb2.ArticleExistsRequest(
            tenant_id=str(tenant_id),
            article_id=str(article_id)
        )

        try:
            response = self.stub.ArticleExists(
                request,
                timeout=self.timeout
            )

        except grpc.RpcError as exc:
            if exc.code() in (
                grpc.StatusCode.UNAVAILABLE,
                grpc.StatusCode.DEADLINE_EXCEEDED
            ):
                raise ArticleGatewayUnavailableError(
                    "Product service unavailable."
                ) from exc

            raise ArticleGatewayError(
                "Product service request failed."
            ) from exc

        return response.exists