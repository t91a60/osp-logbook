"""Add TOTP MFA columns to users

Revision ID: 20260521_0005
Revises: 20260521_0004
Create Date: 2026-08-29
"""

import sqlalchemy as sa

from alembic import op

revision = "20260521_0005"
down_revision = "20260521_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("totp_secret", sa.Text(), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "totp_enabled",
            sa.Boolean(),
            server_default=sa.text("FALSE"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "totp_enabled")
    op.drop_column("users", "totp_secret")
