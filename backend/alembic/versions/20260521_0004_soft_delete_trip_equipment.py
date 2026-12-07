"""Add soft-delete to trip_equipment

Revision ID: 20260521_0004
Revises: 20260521_0003
Create Date: 2026-08-12
"""

from alembic import op

revision = "20260521_0004"
down_revision = "20260521_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE trip_equipment ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
        CREATE INDEX IF NOT EXISTS idx_trip_equip_active
            ON trip_equipment (trip_id, equipment_id) WHERE deleted_at IS NULL;
    """)


def downgrade() -> None:
    op.drop_index("idx_trip_equip_active", table_name="trip_equipment")
    op.drop_column("trip_equipment", "deleted_at")
