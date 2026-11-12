"""Add client mutation idempotency to trips (P1.3).

Each offline operation carries a client-generated UUID. Storing it on the trip
makes a retried start idempotent: the server returns the existing trip instead
of creating a duplicate.
"""

from alembic import op

revision = "20261008_0008"
down_revision = "20261007_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE trips
            ADD COLUMN IF NOT EXISTS client_mutation_id UUID;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_trips_client_mutation_id
            ON trips (client_mutation_id)
            WHERE client_mutation_id IS NOT NULL;
        INSERT INTO schema_version (version) VALUES (15) ON CONFLICT (version) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("""
        DROP INDEX IF EXISTS uq_trips_client_mutation_id;
        ALTER TABLE trips DROP COLUMN IF EXISTS client_mutation_id;
    """)
