"""Add active/retired_at columns to vehicles for soft-delete."""

from __future__ import annotations

from alembic import op

revision = "20261220_0014"
down_revision = "20261208_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS retired_at TIMESTAMPTZ;

        CREATE INDEX IF NOT EXISTS idx_vehicles_active
            ON vehicles (active)
            WHERE active = TRUE;

        INSERT INTO schema_version (version) VALUES (21) ON CONFLICT (version) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX IF EXISTS idx_vehicles_active;
        ALTER TABLE vehicles DROP COLUMN IF EXISTS retired_at;
        ALTER TABLE vehicles DROP COLUMN IF EXISTS active;
        DELETE FROM schema_version WHERE version = 21;
        """
    )
