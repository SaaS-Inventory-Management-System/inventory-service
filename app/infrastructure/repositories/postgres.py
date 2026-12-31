from decimal import Decimal
from hashlib import blake2b
from uuid import UUID

from sqlalchemy import select, func, or_, delete
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from app.domain.entities import Location, StockBalance, StockMinimum
from app.domain.events import StockEvent
from app.domain.errors import TenantMismatchError
from app.application.ports import (
    LocationRepository, 
    StockBalanceRepository, 
    StockEventRepository,
    StockMinimumRepository
)
from app.infrastructure.database.models import (
    LocationModel, 
    StockBalanceModel, 
    StockEventModel,
    StockMinimumModel,
    OutboxEventModel
)
from app.application.outbox import OutboxRepository, OutboxEvent
from app.domain.events import (
    StockEvent,
    StockReceived,
    StockConsumed,
    StockTransferred,
    StockAdjusted,
)


class PostgresLocationRepository(LocationRepository):

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _to_domain(model: LocationModel) -> Location:
        return Location(
            id=model.id,
            tenant_id=model.tenant_id,
            name=model.name,
            deleted_at=model.deleted_at,
        )

    def save(self, location: Location) -> None:

        # 1. find existing LocationModel by location.id
        existing_model = self.session.get(LocationModel, location.id)

        # 2. if model doesn't exist:
        if existing_model is None:
            new_model = LocationModel(
                id=location.id,
                tenant_id=location.tenant_id,
                name=location.name,
                deleted_at=location.deleted_at
            )
            self.session.add(new_model)
        
        # 3. if model exists:
        else:
            if existing_model.tenant_id != location.tenant_id:
                raise TenantMismatchError("Location belongs to another tenant.")

            existing_model.name = location.name
            existing_model.deleted_at = location.deleted_at

        self.session.flush()

    def get_by_id(self, tenant_id: UUID, location_id: UUID) -> Location | None:

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                LocationModel.id == location_id,
                LocationModel.deleted_at.is_(None)
            )
        )

        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)

    def get_by_name(self, tenant_id: UUID, name: str) -> Location | None:

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                func.lower(LocationModel.name) == name.strip().lower(),
                LocationModel.deleted_at.is_(None)
            )
        )

        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)

    def list_locations(self, tenant_id: UUID) -> list[Location]:

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                LocationModel.deleted_at.is_(None)
            )
        )

        models = self.session.scalars(stmt).all()

        return [self._to_domain(model) for model in models]

    def search(
        self,
        tenant_id: UUID,
        query: str
    ) -> list[Location]:
        query = query.strip().lower()

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                LocationModel.deleted_at.is_(None),
                func.lower(LocationModel.name).contains(query, autoescape=True)
            )
        )

        models = self.session.scalars(stmt).all()
        
        return [self._to_domain(model) for model in models]

    def get_by_id_including_deleted(
            self,
            tenant_id: UUID,
            location_id: UUID
    ) -> Location | None:
        stmt = (
            select(LocationModel)
            .where(
                LocationModel.id == location_id,
                LocationModel.tenant_id == tenant_id
            )
        )
        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)

    def get_by_id_for_share(
        self,
        tenant_id: UUID,
        location_id: UUID
    ) -> Location | None:

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                LocationModel.id == location_id,
                LocationModel.deleted_at.is_(None)
            )
            .with_for_update(read=True)
        )

        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)

    def get_by_id_for_update(
        self,
        tenant_id: UUID,
        location_id: UUID
    ) -> Location | None:

        stmt = (
            select(LocationModel)
            .where(
                LocationModel.tenant_id == tenant_id,
                LocationModel.id == location_id,
                LocationModel.deleted_at.is_(None)
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)


class PostgresStockBalanceRepository(StockBalanceRepository):

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _to_domain(model: StockBalanceModel) -> StockBalance:
        return StockBalance(
            tenant_id=model.tenant_id,
            article_id=model.article_id,
            location_id=model.location_id,
            quantity=model.quantity,
        )
    
    def get_by_ids(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> StockBalance | None:
        stmt = (
            select(StockBalanceModel)
            .where(
                StockBalanceModel.tenant_id == tenant_id,
                StockBalanceModel.article_id == article_id,
                StockBalanceModel.location_id == location_id
            )
        )

        model = self.session.scalar(stmt)

        if model is None:
            return None

        return self._to_domain(model)
    
    def save(self, balance: StockBalance) -> None:
        stmt = (
            select(StockBalanceModel)
            .where(
                StockBalanceModel.tenant_id == balance.tenant_id,
                StockBalanceModel.article_id == balance.article_id,
                StockBalanceModel.location_id == balance.location_id
            )
        )
        existing_model = self.session.scalar(stmt)

        if existing_model is None:
            new_model = StockBalanceModel(
                tenant_id=balance.tenant_id,
                article_id=balance.article_id,
                location_id=balance.location_id,
                quantity=balance.quantity
            )
            self.session.add(new_model)
        
        else:
            existing_model.quantity = balance.quantity

        self.session.flush()

    def list_balances(
        self,
        tenant_id: UUID,
        location_id: UUID | None = None
    ) -> list[StockBalance]:
        stmt = (
            select(StockBalanceModel)
            .where(
                StockBalanceModel.tenant_id == tenant_id
            )
        )
        if location_id is not None:
            stmt = stmt.where(
                StockBalanceModel.location_id == location_id
            )

        models = self.session.scalars(stmt).all()
        
        return [self._to_domain(model) for model in models]

    def get_for_update(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> StockBalance:

        # 1. ensure the balance exists
        stmt = (
            insert(StockBalanceModel)
            .values(
                tenant_id=tenant_id,
                article_id=article_id,
                location_id=location_id,
                quantity=Decimal("0")
            )
            .on_conflict_do_nothing(
                index_elements=[
                    "tenant_id",
                    "article_id",
                    "location_id"
                ]
            )
        )

        self.session.execute(stmt)

        # 2. lock the balance
        stmt = (
            select(StockBalanceModel)
            .where(
                StockBalanceModel.tenant_id == tenant_id,
                StockBalanceModel.article_id == article_id,
                StockBalanceModel.location_id == location_id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        model = self.session.scalar(stmt)

        if model is None:
            raise RuntimeError("Failed to lock stock balance.")

        return self._to_domain(model)

    def get_total_quantity(self, tenant_id: UUID, article_id: UUID) -> Decimal:
        stmt = (
            select(func.sum(StockBalanceModel.quantity))
            .where(
                StockBalanceModel.tenant_id == tenant_id,
                StockBalanceModel.article_id == article_id
            )
        )

        total = self.session.scalar(stmt)

        return total if total is not None else Decimal("0")

    def lock_article(self, tenant_id: UUID, article_id: UUID) -> None:
        digest = blake2b(
            tenant_id.bytes + article_id.bytes,
            digest_size=8
        ).digest()

        lock_key = int.from_bytes(digest, byteorder="big", signed=True)

        self.session.execute(
            select(func.pg_advisory_xact_lock(lock_key))
        )


class PostgresStockEventRepository(StockEventRepository):

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _to_domain(model: StockEventModel) -> StockEvent:
        common = {
            "id": model.id,
            "tenant_id": model.tenant_id,
            "article_id": model.article_id,
            "occurred_at": model.occurred_at,
        }

        if model.event_type == "received":
            return StockReceived(
                **common,
                location_id=model.location_id,
                quantity=model.quantity,
                reference=model.reference
            )

        elif model.event_type == "consumed":
            return StockConsumed(
                **common,
                location_id=model.location_id,
                quantity=model.quantity,
                reason=model.reason,
                reference=model.reference
            )

        elif model.event_type == "transferred":
            return StockTransferred(
                **common,
                from_location_id=model.from_location_id,
                to_location_id=model.to_location_id,
                quantity=model.quantity,
                reason=model.reason,
                reference=model.reference
            )

        elif model.event_type == "adjusted":
            return StockAdjusted(
                **common,
                location_id=model.location_id,
                counted_quantity=model.counted_quantity,
                reason=model.reason,
                reference=model.reference
            )

        else:
            raise ValueError(
                f"Unknown stock event type: {model.event_type}"
            )
    
    def append(self, event: StockEvent) -> None:
        # common fields
        data = {
            "id": event.id,
            "tenant_id": event.tenant_id,
            "article_id": event.article_id,
            "occurred_at": event.occurred_at,
            "reason": getattr(event, "reason", None),
            "reference": getattr(event, "reference", None),
        }

        # event-specific fields
        if isinstance(event, StockReceived):
            data.update(
                event_type="received",
                location_id=event.location_id,
                quantity=event.quantity
            )

        elif isinstance(event, StockConsumed):
            data.update(
                event_type="consumed",
                location_id=event.location_id,
                quantity=event.quantity
            )

        elif isinstance(event, StockTransferred):
            data.update(
                event_type="transferred",
                from_location_id=event.from_location_id,
                to_location_id=event.to_location_id,
                quantity=event.quantity
            )

        elif isinstance(event, StockAdjusted):
            data.update(
                event_type="adjusted",
                location_id=event.location_id,
                counted_quantity=event.counted_quantity
            )

        else:
            raise TypeError(f"Unsupported stock event: {type(event)}")

        model = StockEventModel(**data)

        self.session.add(model)
        self.session.flush()
    
    def list_events(
        self,
        tenant_id: UUID,
        article_id: UUID,
        location_id: UUID
    ) -> list[StockEvent]:

        stmt = (
            select(StockEventModel)
            .where(
                StockEventModel.tenant_id == tenant_id,
                StockEventModel.article_id == article_id,
                or_(
                    StockEventModel.location_id == location_id,
                    StockEventModel.from_location_id == location_id,
                    StockEventModel.to_location_id == location_id
                )
            )
            .order_by(StockEventModel.sequence)
        )

        models = self.session.scalars(stmt).all()

        return [self._to_domain(model) for model in models]

    def list_all_events(self, tenant_id: UUID) -> list[StockEvent]:
        stmt = (
            select(StockEventModel)
            .where(
                StockEventModel.tenant_id == tenant_id
            )
            .order_by(StockEventModel.sequence)
        )

        models = self.session.scalars(stmt).all()

        return [self._to_domain(model) for model in models]


class PostgresStockMinimumRepository(StockMinimumRepository):

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _to_domain(model: StockMinimumModel) -> StockMinimum:
        return StockMinimum(
            tenant_id=model.tenant_id,
            article_id=model.article_id,
            minimum_quantity=model.minimum_quantity
        )

    def save(self, stock_minimum: StockMinimum) -> None:
        stmt = insert(StockMinimumModel).values(
            tenant_id=stock_minimum.tenant_id,
            article_id=stock_minimum.article_id,
            minimum_quantity=stock_minimum.minimum_quantity
        )

        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "article_id"],
            set_={
                "minimum_quantity": stmt.excluded.minimum_quantity
            }
        )

        self.session.execute(stmt)
        
    def get_by_article(self, tenant_id: UUID, article_id: UUID) -> StockMinimum | None:
        stmt = (
            select(StockMinimumModel)
            .where(
                StockMinimumModel.tenant_id == tenant_id,
                StockMinimumModel.article_id == article_id
            )
            .execution_options(populate_existing=True)
        )
        
        model = self.session.scalar(stmt)
        
        if model is None:
            return None

        return self._to_domain(model)

    def list_minimums(self, tenant_id: UUID) -> list[StockMinimum]:
        stmt = (
            select(StockMinimumModel)
            .where(
                StockMinimumModel.tenant_id == tenant_id
            )
        )

        models = self.session.scalars(stmt).all()
                
        return [self._to_domain(model) for model in models]
    
    def delete(self, tenant_id: UUID, article_id: UUID) -> bool:
        stmt = (
            delete(StockMinimumModel)
            .where(
                StockMinimumModel.tenant_id == tenant_id,
                StockMinimumModel.article_id == article_id
            )
            .returning(StockMinimumModel.article_id)
        )

        return self.session.scalar(stmt) is not None


class PostgresOutboxRepository(OutboxRepository):

    def __init__(self, session: Session):
        self.session = session

    def append(self, event: OutboxEvent) -> None:
        model = OutboxEventModel(
            id=event.id,
            event_type=event.event_type,
            payload=event.payload,
            occurred_at=event.occurred_at,
            published_at=None
        )

        self.session.add(model)
        self.session.flush()