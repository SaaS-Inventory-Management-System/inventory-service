"""fix stock event constraints

Revision ID: 2dbfffe75273
Revises: 5493694ccd2f
Create Date: 2026-12-24 10:29:01.815547

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '2dbfffe75273'
down_revision: Union[str, Sequence[str], None] = '5493694ccd2f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Allow optional reasons for consumption and transfer events."""
    op.drop_constraint(
        "ck_events_receive_consume_fields",
        "events",
        type_="check"
    )

    op.create_check_constraint(
        "ck_events_receive_consume_fields",
        "events",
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
        """
    )

    op.drop_constraint(
        "ck_events_transfer_fields",
        "events",
        type_="check"
    )

    op.create_check_constraint(
        "ck_events_transfer_fields",
        "events",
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
        """
    )


def downgrade() -> None:
    """Restore the original event field constraints."""
    op.drop_constraint(
        "ck_events_receive_consume_fields",
        "events",
        type_="check"
    )

    op.create_check_constraint(
        "ck_events_receive_consume_fields",
        "events",
        """
        event_type NOT IN ('received', 'consumed')
        OR (
            location_id IS NOT NULL
            AND from_location_id IS NULL
            AND to_location_id IS NULL
            AND quantity IS NOT NULL
            AND counted_quantity IS NULL
            AND reason IS NULL
        )
        """
    )

    op.drop_constraint(
        "ck_events_transfer_fields",
        "events",
        type_="check"
    )

    op.create_check_constraint(
        "ck_events_transfer_fields",
        "events",
        """
        event_type <> 'transferred'
        OR (
            location_id IS NULL
            AND from_location_id IS NOT NULL
            AND to_location_id IS NOT NULL
            AND from_location_id <> to_location_id
            AND quantity IS NOT NULL
            AND counted_quantity IS NULL
            AND reason IS NULL
        )
        """
    )
