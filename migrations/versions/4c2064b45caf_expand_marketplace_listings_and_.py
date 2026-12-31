
"""Expand marketplace listings and moderation

Revision ID: 4c2064b45caf
Revises: d8ace030651b
Create Date: 2026-12-25 22:42:23.895292
"""

from alembic import op
import sqlalchemy as sa


revision = "4c2064b45caf"
down_revision = "d8ace030651b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "marketplace_reports",
        sa.Column("reporter_id", sa.String(36), nullable=False),
        sa.Column("reported_user_id", sa.String(36), nullable=True),
        sa.Column("product_id", sa.String(36), nullable=True),
        sa.Column("university_id", sa.String(36), nullable=False),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("details", sa.String(1500), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.String(1000), nullable=True),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "reason IN ('prohibited_item', 'misleading_listing', "
            "'suspected_scam', 'inappropriate_content', "
            "'seller_conduct', 'other')",
            name="ck_marketplace_report_reason",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'reviewed', 'dismissed', 'actioned')",
            name="ck_marketplace_report_status",
        ),
        sa.CheckConstraint(
            "product_id IS NOT NULL OR reported_user_id IS NOT NULL",
            name="ck_marketplace_report_target",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["marketplace_products.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["reported_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["reporter_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["university_id"], ["universities.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_marketplace_reports_product_id",
        "marketplace_reports",
        ["product_id"],
    )
    op.create_index(
        "ix_marketplace_reports_reported_user_id",
        "marketplace_reports",
        ["reported_user_id"],
    )
    op.create_index(
        "ix_marketplace_reports_reporter_id",
        "marketplace_reports",
        ["reporter_id"],
    )
    op.create_index(
        "ix_marketplace_reports_status",
        "marketplace_reports",
        ["status"],
    )
    op.create_index(
        "ix_marketplace_reports_university_id",
        "marketplace_reports",
        ["university_id"],
    )
    op.create_index(
        "ix_marketplace_reports_university_status_created",
        "marketplace_reports",
        ["university_id", "status", "created_at"],
    )

    op.create_table(
        "marketplace_saved_items",
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("product_id", sa.String(36), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"], ["marketplace_products.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "product_id",
            name="uq_marketplace_saved_user_product",
        ),
    )

    op.create_index(
        "ix_marketplace_saved_items_product_id",
        "marketplace_saved_items",
        ["product_id"],
    )
    op.create_index(
        "ix_marketplace_saved_items_user_id",
        "marketplace_saved_items",
        ["user_id"],
    )
    op.create_index(
        "ix_marketplace_saved_user_created",
        "marketplace_saved_items",
        ["user_id", "created_at"],
    )

    # Add nullable/defaulted columns first so existing listings remain valid.
    with op.batch_alter_table("marketplace_products") as batch_op:
        batch_op.drop_constraint(
            "ck_marketplace_product_status",
            type_="check",
        )
        batch_op.add_column(
            sa.Column(
                "campus_id",
                sa.String(36),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "condition",
                sa.String(16),
                nullable=False,
                server_default="good",
            )
        )
        batch_op.add_column(
            sa.Column(
                "pickup_area",
                sa.String(120),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "moderation_status",
                sa.String(16),
                nullable=False,
                server_default="visible",
            )
        )

        # Remove temporary defaults after existing rows are populated.
        batch_op.alter_column(
            "condition",
            server_default=None,
        )
        batch_op.alter_column(
            "moderation_status",
            server_default=None,
        )

        batch_op.create_check_constraint(
            "ck_marketplace_product_status",
            "status IN ('draft', 'active', 'sold_out', 'paused', 'archived')",
        )
        batch_op.create_check_constraint(
            "ck_marketplace_product_condition",
            "condition IN ('new', 'like_new', 'good', 'fair')",
        )
        batch_op.create_check_constraint(
            "ck_marketplace_product_moderation_status",
            "moderation_status IN ('visible', 'hidden', 'removed')",
        )

        batch_op.create_foreign_key(
            "fk_marketplace_products_campus_id_campuses",
            "campuses",
            ["campus_id"],
            ["id"],
            ondelete="SET NULL",
        )

        batch_op.create_index(
            "ix_marketplace_products_campus_id",
            ["campus_id"],
        )
        batch_op.create_index(
            "ix_marketplace_products_moderation_status",
            ["moderation_status"],
        )
        batch_op.create_index(
            "ix_marketplace_products_university_moderation",
            ["university_id", "moderation_status"],
        )


def downgrade():
    with op.batch_alter_table("marketplace_products") as batch_op:
        batch_op.drop_index(
            "ix_marketplace_products_university_moderation"
        )
        batch_op.drop_index(
            "ix_marketplace_products_moderation_status"
        )
        batch_op.drop_index(
            "ix_marketplace_products_campus_id"
        )

        batch_op.drop_constraint(
            "fk_marketplace_products_campus_id_campuses",
            type_="foreignkey",
        )
        batch_op.drop_constraint(
            "ck_marketplace_product_moderation_status",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_marketplace_product_condition",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_marketplace_product_status",
            type_="check",
        )

        batch_op.create_check_constraint(
            "ck_marketplace_product_status",
            "status IN ('draft', 'active', 'sold_out', 'archived')",
        )

        batch_op.drop_column("moderation_status")
        batch_op.drop_column("pickup_area")
        batch_op.drop_column("condition")
        batch_op.drop_column("campus_id")

    op.drop_index(
        "ix_marketplace_saved_user_created",
        table_name="marketplace_saved_items",
    )
    op.drop_index(
        "ix_marketplace_saved_items_user_id",
        table_name="marketplace_saved_items",
    )
    op.drop_index(
        "ix_marketplace_saved_items_product_id",
        table_name="marketplace_saved_items",
    )
    op.drop_table("marketplace_saved_items")

    op.drop_index(
        "ix_marketplace_reports_university_status_created",
        table_name="marketplace_reports",
    )
    op.drop_index(
        "ix_marketplace_reports_university_id",
        table_name="marketplace_reports",
    )
    op.drop_index(
        "ix_marketplace_reports_status",
        table_name="marketplace_reports",
    )
    op.drop_index(
        "ix_marketplace_reports_reporter_id",
        table_name="marketplace_reports",
    )
    op.drop_index(
        "ix_marketplace_reports_reported_user_id",
        table_name="marketplace_reports",
    )
    op.drop_index(
        "ix_marketplace_reports_product_id",
        table_name="marketplace_reports",
    )
    op.drop_table("marketplace_reports")
