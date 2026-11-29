"""Add task time reminders and categories

Revision ID: 32f601ebadb9
Revises: 932de31176b3
"""
from alembic import op
import sqlalchemy as sa


revision = "32f601ebadb9"
down_revision = "932de31176b3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.add_column(sa.Column("due_time", sa.Time(), nullable=True))
        batch_op.add_column(sa.Column("reminder_minutes", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("category", sa.String(length=24), nullable=True))

    op.execute(
        "UPDATE tasks "
        "SET reminder_minutes = 15 WHERE reminder_minutes IS NULL"
    )
    op.execute(
        "UPDATE tasks "
        "SET category = 'other' WHERE category IS NULL"
    )

    with op.batch_alter_table("tasks") as batch_op:
        batch_op.alter_column(
            "reminder_minutes",
            existing_type=sa.Integer(),
            nullable=False,
        )
        batch_op.alter_column(
            "category",
            existing_type=sa.String(length=24),
            nullable=False,
        )


def downgrade():
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.drop_column("category")
        batch_op.drop_column("reminder_minutes")
        batch_op.drop_column("due_time")
