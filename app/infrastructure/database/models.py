from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, String, Uuid, UniqueConstraint, ForeignKeyConstraint, Index, func, Numeric, CheckConstraint,  BigInteger, Identity
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB


class Base(DeclarativeBase):
    pass


class LocationModel(Base):
    __tablename__ = "locations"
    
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(
            "uq_locations_active_name",
            "tenant_id",
            func.lower(name),
            unique=True,
            postgresql_where=deleted_at.is_(None)
        ),
    )

    
class StockEventModel(Base):
    __tablename__ = "events"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    sequence: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        unique=True,
        nullable=False
    )
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False
    )
    article_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False
    )
    event_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False
    )
    location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True
    )
    from_location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True
    )
    to_location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True
    )
    quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6),
        nullable=True
    )
    counted_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 6),
        nullable=True
    )
    reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True
    )
    reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    __table_args__ = (
        # foreign keys
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["locations.tenant_id", "locations.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "from_location_id"],
            ["locations.tenant_id", "locations.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "to_location_id"],
            ["locations.tenant_id", "locations.id"]
        ),

        # valid event types
        CheckConstraint(
            "event_type IN ('received', 'consumed', 'transferred', 'adjusted')",
            name="ck_events_valid_type"
        ),

        # positive movement quantity
        CheckConstraint(
            "quantity IS NULL OR quantity > 0",
            name="ck_events_positive_quantity"
        ),

        # nonnegative counted quantity
        CheckConstraint(
            "counted_quantity IS NULL OR counted_quantity >= 0",
            name="ck_events_nonnegative_counted_quantity"
        ),

        # received and consumed events
        CheckConstraint(
            """
            event_type NOT IN ('received', 'consumed')
            OR (
                location_id IS NOT NULL
                AND from_location_id IS NULL
                AND to_location_id IS NULL
                AND quantity IS NOT NULL
                AND counted_quantity IS NULL
                AND (event_type = 'consumed' OR reason IS NULL)
            )
            """,
            name="ck_events_receive_consume_fields"
        ),

        # transferred events
        CheckConstraint(
            """
            event_type <> 'transferred'
            OR (
                location_id IS NULL
                AND from_location_id IS NOT NULL
                AND to_location_id IS NOT NULL
                AND from_location_id <> to_location_id
                AND quantity IS NOT NULL
                AND counted_quantity IS NULL
            )
            """,
            name="ck_events_transfer_fields"
        ),

        # adjusted events
        CheckConstraint(
            """
            event_type <> 'adjusted'
            OR (
                location_id IS NOT NULL
                AND from_location_id IS NULL
                AND to_location_id IS NULL
                AND quantity IS NULL
                AND counted_quantity IS NOT NULL
                AND reason IS NOT NULL
                AND length(btrim(reason)) > 0
            )
            """,
            name="ck_events_adjust_fields"
        ),

        # indexes
        Index(
            "ix_events_tenant_sequence",
            "tenant_id",
            "sequence"
        ),
        Index(
            "ix_events_tenant_article_location",
            "tenant_id",
            "article_id",
            "location_id"
        ),
        Index(
            "ix_events_tenant_article_from_location",
            "tenant_id",
            "article_id",
            "from_location_id"
        ),
        Index(
            "ix_events_tenant_article_to_location",
            "tenant_id",
            "article_id",
            "to_location_id"
        ),
    )


class StockBalanceModel(Base):
    __tablename__ = "balances"

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    article_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    location_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(20, 6),
        nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["locations.tenant_id", "locations.id"]
        ),
        CheckConstraint(
            "quantity >= 0",
            name="ck_balances_nonnegative_quantity"
        ),
    )


class StockMinimumModel(Base):
    __tablename__ = "stock_minimums"

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    article_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    minimum_quantity: Mapped[Decimal] = mapped_column(
        Numeric(20, 6),
        nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "minimum_quantity > 0",
            name="ck_stock_minimums_positive_quantity"
        ),
    )


class OutboxEventModel(Base):
    __tablename__ = "outbox_events"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True
    )
    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    __table_args__ = (
        Index(
            "ix_outbox_events_unpublished",
            "occurred_at",
            "id",
            postgresql_where=published_at.is_(None)
        ),
    )