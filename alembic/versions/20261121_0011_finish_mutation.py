"""Persist an idempotency fingerprint when completing a trip."""

from alembic import op

revision = "20261121_0011"
down_revision = "20261010_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE trips ADD COLUMN IF NOT EXISTS finish_mutation_digest TEXT")
    op.execute("INSERT INTO schema_version (version) VALUES (18) ON CONFLICT DO NOTHING")


def downgrade() -> None:
    op.execute("ALTER TABLE trips DROP COLUMN IF EXISTS finish_mutation_digest")
    op.execute("DELETE FROM schema_version WHERE version = 18")
