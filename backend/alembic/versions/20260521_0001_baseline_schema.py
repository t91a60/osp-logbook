"""Create a frozen baseline or adopt existing tables without changing their data."""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "20260521_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    baseline = Path(__file__).resolve().parents[1] / "baseline.sql"
    op.execute(baseline.read_text(encoding="utf-8"))


def downgrade() -> None:
    pass
