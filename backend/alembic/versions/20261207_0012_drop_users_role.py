"""Drop the legacy users.role column (authorization uses is_admin)."""

from alembic import op

revision = "20261207_0012"
down_revision = "20261121_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS role")
    op.execute("INSERT INTO schema_version (version) VALUES (19) ON CONFLICT DO NOTHING")


def downgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user'")
    # Restore values the pre-0012 code expects instead of leaving everyone 'user'.
    op.execute("UPDATE users SET role = CASE WHEN is_admin THEN 'admin' ELSE 'user' END")
    op.execute("DELETE FROM schema_version WHERE version = 19")
