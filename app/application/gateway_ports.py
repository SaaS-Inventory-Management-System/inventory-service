from abc import ABC, abstractmethod
from uuid import UUID


class ArticleGateway(ABC):

    @abstractmethod
    def exists(self, tenant_id: UUID, article_id: UUID) -> bool:
        pass


class ArticleGatewayError(Exception):
    pass

class ArticleGatewayUnavailableError(ArticleGatewayError):
    pass