"""Add soft-delete to trip_equipment

Revision ID: 20260521_0004
Revises: 20260521_0003
Create Date: 2026-08-12
"""

import sqlalchemy as sa

from alembic import op

revision = "20260521_0004"
down_revision = "20260521_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "trip_equipment",
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "idx_trip_equip_active",
        "trip_equipment",
        ["trip_id", "equipment_id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_trip_equip_active", table_name="trip_equipment")
    op.drop_column("trip_equipment", "deleted_at")
