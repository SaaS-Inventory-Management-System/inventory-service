import os
import re
import subprocess
import sys
from uuid import UUID

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.application.gateway_ports import (
    ArticleGateway,
    ArticleGatewayError,
)
from app.infrastructure.database.models import (
    LocationModel,
    StockBalanceModel,
    StockEventModel,
)
from app.infrastructure.database.models import (
    OutboxEventModel,
    StockMinimumModel
)


class FakeArticleGateway(ArticleGateway):

    def __init__(self):
        self.article_exists = True
        self.error: ArticleGatewayError | None = None

    def exists(self, tenant_id: UUID, article_id: UUID) -> bool:
        if self.error is not None:
            raise self.error

        return self.article_exists


@pytest.fixture
def fake_article_gateway():
    return FakeArticleGateway()


@pytest.fixture(scope="session")
def pg_session_factory():
    load_dotenv()
    test_database_url = os.getenv("TEST_DATABASE_URL")
    database_url = os.getenv("DATABASE_URL")
    if not test_database_url or not database_url:
        pytest.fail("Set TEST_DATABASE_URL and DATABASE_URL in .env.")

    test_url = make_url(test_database_url)
    dev_url = make_url(database_url)
    # These tests delete rows. Require a dedicated database, never the dev DB.
    if (
        test_url.get_backend_name() != "postgresql"
        or not re.search(r"(^|_)test($|_)", test_url.database or "")
        or test_url.database == dev_url.database
    ):
        pytest.fail(
            "Use a separate PostgreSQL test database (e.g. inventory_test_db)."
        )

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env={
            **os.environ,
            "ALEMBIC_DATABASE_ENV": "TEST_DATABASE_URL",
            "TEST_DATABASE_URL": test_database_url,
        },
        check=True,
    )

    engine = create_engine(
        test_url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 10,
            "options": "-c lock_timeout=10000 -c statement_timeout=15000",
        },
    )
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False
    )
    try:
        yield factory
    finally:
        engine.dispose()


def _clear_test_data(factory):
    with factory.begin() as session:
        session.execute(delete(OutboxEventModel))
        session.execute(delete(StockMinimumModel))
        session.execute(delete(StockEventModel))
        session.execute(delete(StockBalanceModel))
        session.execute(delete(LocationModel))


@pytest.fixture
def pg_client(pg_session_factory, fake_article_gateway, monkeypatch):
    # The lifespan creates a channel, but the fake gateway prevents real RPCs.
    monkeypatch.setenv("PRODUCT_GRPC_TARGET", "127.0.0.1:1")

    from app.main import app
    from app.presentation.dependencies import get_db, get_article_gateway

    _clear_test_data(pg_session_factory)

    def override_get_db():
        # Same transaction boundary as production, but on the test database.
        with pg_session_factory.begin() as session:
            yield session

    def override_get_article_gateway():
        return fake_article_gateway

    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_article_gateway] = override_get_article_gateway

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)
        _clear_test_data(pg_session_factory)
