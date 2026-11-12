"""Add a corrections table for auditable administrative corrections (P4.3)."""

from alembic import op

revision = "20261010_0010"
down_revision = "20261009_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS corrections (
            id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            actor TEXT NOT NULL,
            reason TEXT NOT NULL,
            old_values JSONB NOT NULL,
            new_values JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_corrections_target
            ON corrections (target_type, target_id);
        CREATE INDEX IF NOT EXISTS idx_corrections_created_at
            ON corrections (created_at DESC);
        INSERT INTO schema_version (version) VALUES (17) ON CONFLICT (version) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE IF EXISTS corrections;
    """)
