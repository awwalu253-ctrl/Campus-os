"""add email verification nonce and preserve existing accounts

Revision ID: 7c91e4b2a6f0
Revises: 0450d94d7367
"""

from alembic import op
import sqlalchemy as sa


revision = "7c91e4b2a6f0"
down_revision = "0450d94d7367"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("email_verification_nonce", sa.String(length=64), nullable=True),
    )

    # Existing accounts predate mandatory email verification.
    # Preserve their access when the new login check is deployed.
    op.execute(
        sa.text(
            "UPDATE users "
            "SET email_verified_at = CURRENT_TIMESTAMP "
            "WHERE email_verified_at IS NULL"
        )
    )


def downgrade():
    # Do not reverse the verification backfill: those accounts were
    # deliberately grandfathered in and should remain verified.
    op.drop_column("users", "email_verification_nonce")
