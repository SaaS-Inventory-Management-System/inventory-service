from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.infrastructure.database.session import SessionLocal
from app.infrastructure.repositories.postgres import (
    PostgresLocationRepository,
    PostgresStockEventRepository,
    PostgresStockBalanceRepository,
    PostgresStockMinimumRepository
)
from app.application.ports import (
    LocationRepository,
    StockEventRepository,
    StockBalanceRepository,
    StockMinimumRepository
)
from app.application.gateway_ports import ArticleGateway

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

def get_article_gateway(request: Request) -> ArticleGateway:
    return request.app.state.article_gateway