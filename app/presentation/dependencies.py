from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.infrastructure.database.session import SessionLocal
from app.infrastructure.repositories.postgres import (
    PostgresLocationRepository,
    PostgresStockEventRepository,
    PostgresStockBalanceRepository,
    PostgresStockMinimumRepository,
    PostgresOutboxRepository
)
from app.application.ports import (
    LocationRepository,
    StockEventRepository,
    StockBalanceRepository,
    StockMinimumRepository
)
from app.application.gateway_ports import ArticleGateway
from app.application.outbox import OutboxRepository
from app.application.stock_minimum_monitor import StockMinimumMonitor
from app.application.stock_minimum_checker import StockMinimumChecker


def get_db() -> Generator[Session, None, None]:
    with SessionLocal.begin() as session:
        yield session

def get_location_repository(
    session: Session = Depends(get_db, scope="function")
) -> LocationRepository:
    return PostgresLocationRepository(session)

def get_stock_event_repository(
    session: Session = Depends(get_db, scope="function")
) -> StockEventRepository:
    return PostgresStockEventRepository(session)

def get_stock_balance_repository(
    session: Session = Depends(get_db, scope="function")
) -> StockBalanceRepository:
    return PostgresStockBalanceRepository(session)

def get_stock_minimum_repository(
    session: Session = Depends(get_db, scope="function")
) -> StockMinimumRepository:
    return PostgresStockMinimumRepository(session)

def get_outbox_repository(
    session: Session = Depends(get_db, scope="function")
) -> OutboxRepository:
    return PostgresOutboxRepository(session)

def get_article_gateway(request: Request) -> ArticleGateway:
    return request.app.state.article_gateway

def get_stock_minimum_monitor(
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    stock_minimum_repository: StockMinimumRepository = Depends(get_stock_minimum_repository),
    outbox_repository: OutboxRepository = Depends(get_outbox_repository),
    minimum_checker: StockMinimumChecker = Depends(StockMinimumChecker)
) -> StockMinimumMonitor:

    return StockMinimumMonitor(
        balance_repository=balance_repository,
        stock_minimum_repository=stock_minimum_repository,
        outbox_repository=outbox_repository,
        minimum_checker=minimum_checker
    )