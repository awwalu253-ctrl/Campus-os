
"""Add study session reminders

Revision ID: d5179929cd91
Revises: a1b9a299ae01
Create Date: 2026-12-09 14:04:22.932298

"""
from alembic import op
import sqlalchemy as sa


revision = "d5179929cd91"
down_revision = "a1b9a299ae01"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("study_sessions", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "reminder_minutes",
                sa.Integer(),
                server_default="15",
                nullable=False,
            )
        )
        batch_op.create_check_constraint(
            "ck_study_session_reminder_minutes",
            "reminder_minutes IN (0, 5, 15, 30, 60)",
        )


def downgrade():
    with op.batch_alter_table("study_sessions", schema=None) as batch_op:
        batch_op.drop_constraint(
            "ck_study_session_reminder_minutes",
            type_="check",
        )
        batch_op.drop_column("reminder_minutes")
