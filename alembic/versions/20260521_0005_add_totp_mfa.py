"""Add TOTP MFA columns to users

Revision ID: 20260521_0005
Revises: 20260521_0004
Create Date: 2026-08-29
"""

from alembic import op

revision = "20260521_0005"
down_revision = "20260521_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled BOOLEAN NOT NULL DEFAULT FALSE;
    """)


def downgrade() -> None:
    op.drop_column("users", "totp_enabled")
    op.drop_column("users", "totp_secret")
