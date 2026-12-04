"""Marketplace listings and orders."""

from app.extensions import db
from app.models.mixins import UUIDMixin, TimestampMixin


PRODUCT_STATUSES = ("draft", "active", "sold_out", "archived")
ORDER_STATUSES = (
    "pending",
    "accepted",
    "rejected",
    "cancelled",
    "completed",
)
PAYMENT_STATUSES = ("unpaid", "paid")


class Product(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_products"

    seller_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(3000), nullable=False)
    category = db.Column(db.String(32), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="NGN")
    stock_quantity = db.Column(db.Integer, nullable=False, default=1)

    # Store Cloudflare R2 object keys, never uploaded file contents.
    image_keys = db.Column(db.JSON, nullable=False, default=list)

    status = db.Column(
        db.String(16),
        nullable=False,
        default="active",
        index=True,
    )

    __table_args__ = (
        db.CheckConstraint("price >= 0", name="ck_marketplace_product_price"),
        db.CheckConstraint(
            "stock_quantity >= 0",
            name="ck_marketplace_product_stock",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'active', 'sold_out', 'archived')",
            name="ck_marketplace_product_status",
        ),
        db.CheckConstraint(
            "currency = 'NGN'",
            name="ck_marketplace_product_currency",
        ),
        db.Index(
            "ix_marketplace_products_university_status_created",
            "university_id",
            "status",
            "created_at",
        ),
    )

    seller = db.relationship("User", foreign_keys=[seller_id])
    university = db.relationship("University")


class MarketplaceOrder(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_orders"

    buyer_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seller_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    status = db.Column(
        db.String(16),
        nullable=False,
        default="pending",
        index=True,
    )
    payment_status = db.Column(
        db.String(16),
        nullable=False,
        default="unpaid",
    )
    total_amount = db.Column(db.Numeric(12, 2), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="NGN")

    payment_confirmed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    payment_confirmed_by = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    buyer = db.relationship("User", foreign_keys=[buyer_id])
    seller = db.relationship("User", foreign_keys=[seller_id])
    university = db.relationship("University")
    payment_confirmer = db.relationship("User", foreign_keys=[payment_confirmed_by])
    items = db.relationship(
        "MarketplaceOrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        db.CheckConstraint(
            "buyer_id != seller_id",
            name="ck_marketplace_order_different_buyer_seller",
        ),
        db.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'cancelled', 'completed')",
            name="ck_marketplace_order_status",
        ),
        db.CheckConstraint(
            "payment_status IN ('unpaid', 'paid')",
            name="ck_marketplace_order_payment_status",
        ),
        db.CheckConstraint(
            "(payment_status = 'paid' AND payment_confirmed_at IS NOT NULL) OR "
            "(payment_status = 'unpaid' AND payment_confirmed_at IS NULL "
            "AND payment_confirmed_by IS NULL)",
            name="ck_marketplace_order_payment_confirmation",
        ),
        db.CheckConstraint(
            "total_amount >= 0",
            name="ck_marketplace_order_total",
        ),
        db.CheckConstraint(
            "currency = 'NGN'",
            name="ck_marketplace_order_currency",
        ),
        db.Index(
            "ix_marketplace_orders_buyer_created",
            "buyer_id",
            "created_at",
        ),
        db.Index(
            "ix_marketplace_orders_seller_status_created",
            "seller_id",
            "status",
            "created_at",
        ),
    )


class MarketplaceOrderItem(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_order_items"

    order_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Snapshots preserve the order even if the listing changes later.
    product_title = db.Column(db.String(160), nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    line_total = db.Column(db.Numeric(12, 2), nullable=False)

    order = db.relationship("MarketplaceOrder", back_populates="items")
    product = db.relationship("Product")

    __table_args__ = (
        db.CheckConstraint("unit_price >= 0", name="ck_marketplace_item_price"),
        db.CheckConstraint("quantity > 0", name="ck_marketplace_item_quantity"),
        db.CheckConstraint("line_total >= 0", name="ck_marketplace_item_total"),
    )
