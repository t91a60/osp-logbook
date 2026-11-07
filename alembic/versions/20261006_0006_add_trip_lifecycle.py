"""Add an explicit lifecycle without reinterpreting historical trip records.

Legacy entries remain COMPLETED, including entries with missing odometers.
Only the new start flow may explicitly create ACTIVE trips.
"""

from alembic import op

revision = "20261006_0006"
down_revision = "20260521_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE trips ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'COMPLETED';
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'chk_trips_status' AND conrelid = 'trips'::regclass
            ) THEN
                ALTER TABLE trips ADD CONSTRAINT chk_trips_status
                    CHECK (status IN ('ACTIVE', 'COMPLETED'));
            END IF;
        END;
        $$;
        INSERT INTO schema_version (version) VALUES (13) ON CONFLICT (version) DO NOTHING;
    """)


def downgrade() -> None:
    # An automatic rollback would lose lifecycle information or hide active trips.
    raise RuntimeError("Trip lifecycle downgrade requires an explicit history-preservation plan.")
