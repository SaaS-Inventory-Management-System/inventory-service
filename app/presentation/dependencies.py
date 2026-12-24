from collections.abc import Generator

from fastapi import Depends
from sqlalchemy.orm import Session

from app.infrastructure.database.session import SessionLocal
from app.infrastructure.repositories.postgres import (
    PostgresLocationRepository,
    PostgresStockEventRepository,
    PostgresStockBalanceRepository
)
from app.application.ports import (
    LocationRepository,
    StockEventRepository,
    StockBalanceRepository
)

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