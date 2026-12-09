"""Add trigram indexes for the shared search query.

The shared search in ``backend.infrastructure.repositories.search`` filters
trips, fuel and maintenance with ``ILIKE '%q%'``.  GIN trigram indexes make
those scans index-assisted; only trips.purpose/trips.driver were covered
before.
"""

from alembic import op

revision = "20261208_0013"
down_revision = "20261207_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE EXTENSION IF NOT EXISTS pg_trgm;

        CREATE INDEX IF NOT EXISTS idx_trips_notes_trgm
            ON trips USING gin (notes gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS idx_fuel_driver_trgm
            ON fuel USING gin (driver gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS idx_fuel_notes_trgm
            ON fuel USING gin (notes gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS idx_maintenance_description_trgm
            ON maintenance USING gin (description gin_trgm_ops);
        CREATE INDEX IF NOT EXISTS idx_maintenance_notes_trgm
            ON maintenance USING gin (notes gin_trgm_ops);

        INSERT INTO schema_version (version) VALUES (20) ON CONFLICT (version) DO NOTHING
        """)


def downgrade() -> None:
    op.execute("""
        DROP INDEX IF EXISTS idx_trips_notes_trgm;
        DROP INDEX IF EXISTS idx_fuel_driver_trgm;
        DROP INDEX IF EXISTS idx_fuel_notes_trgm;
        DROP INDEX IF EXISTS idx_maintenance_description_trgm;
        DROP INDEX IF EXISTS idx_maintenance_notes_trgm;
        DELETE FROM schema_version WHERE version = 20;
        """)
