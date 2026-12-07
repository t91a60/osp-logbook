"""Guarantee one active trip per vehicle at the database level.

The application checks for an existing ACTIVE trip before inserting, but two
concurrent starts could both pass that check. A partial unique index makes the
database the authoritative guard; soft-deleted trips are excluded so history is
never lost.
"""

from alembic import op

revision = "20261007_0007"
down_revision = "20261006_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_trips_active_vehicle
            ON trips (vehicle_id)
            WHERE status = 'ACTIVE' AND deleted_at IS NULL;
        INSERT INTO schema_version (version) VALUES (14) ON CONFLICT (version) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_trips_active_vehicle;")
