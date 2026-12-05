
"""Link tasks to study courses

Revision ID: 1880815dcf8b
Revises: 6e00ea95b1d5
"""

from alembic import op
import sqlalchemy as sa


revision = "1880815dcf8b"
down_revision = "6e00ea95b1d5"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.add_column(
            sa.Column("course_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_index(
            "ix_tasks_course_id",
            ["course_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            "fk_tasks_course_id_study_courses",
            "study_courses",
            ["course_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade():
    with op.batch_alter_table("tasks") as batch_op:
        batch_op.drop_constraint(
            "fk_tasks_course_id_study_courses",
            type_="foreignkey",
        )
        batch_op.drop_index("ix_tasks_course_id")
        batch_op.drop_column("course_id")
