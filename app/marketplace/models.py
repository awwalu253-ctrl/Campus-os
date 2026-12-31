
"""Marketplace listings, saved items, reports, and legacy orders."""

from app.extensions import db
from app.models.mixins import UUIDMixin, TimestampMixin


PRODUCT_STATUSES = ("draft", "active", "sold_out", "paused", "archived")
MODERATION_STATUSES = ("visible", "hidden", "removed")

ORDER_STATUSES = (
    "pending",
    "accepted",
    "rejected",
    "cancelled",
    "completed",
)
PAYMENT_STATUSES = ("unpaid", "paid")

PRODUCT_CONDITIONS = ("new", "like_new", "good", "fair")

REPORT_REASONS = (
    "prohibited_item",
    "misleading_listing",
    "suspected_scam",
    "inappropriate_content",
    "seller_conduct",
    "other",
)

REPORT_STATUSES = ("open", "reviewed", "dismissed", "actioned")


class Product(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_products"

    seller_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id = db.Column(
        db.String(36),
        db.ForeignKey(
            "marketplace_business_profiles.id",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )

    business = db.relationship(
        "BusinessProfile",
        back_populates="products",
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    campus_id = db.Column(
        db.String(36),
        db.ForeignKey("campuses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(3000), nullable=False)
    category = db.Column(db.String(32), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="NGN")
    stock_quantity = db.Column(db.Integer, nullable=False, default=1)

    condition = db.Column(
        db.String(16),
        nullable=False,
        default="good",
    )
    pickup_area = db.Column(db.String(120), nullable=True)

    # Store Supabase Storage object keys, never uploaded file contents.
    image_keys = db.Column(db.JSON, nullable=False, default=list)

    # Seller-controlled availability.
    status = db.Column(
        db.String(16),
        nullable=False,
        default="active",
        index=True,
    )

    # Admin-controlled visibility, independent of seller availability.
    moderation_status = db.Column(
        db.String(16),
        nullable=False,
        default="visible",
        index=True,
    )

    __table_args__ = (
        db.CheckConstraint(
            "price >= 0",
            name="ck_marketplace_product_price",
        ),
        db.CheckConstraint(
            "stock_quantity >= 0",
            name="ck_marketplace_product_stock",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'active', 'sold_out', 'paused', 'archived')",
            name="ck_marketplace_product_status",
        ),
        db.CheckConstraint(
            "moderation_status IN ('visible', 'hidden', 'removed')",
            name="ck_marketplace_product_moderation_status",
        ),
        db.CheckConstraint(
            "condition IN ('new', 'like_new', 'good', 'fair')",
            name="ck_marketplace_product_condition",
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
        db.Index(
            "ix_marketplace_products_university_moderation",
            "university_id",
            "moderation_status",
        ),
    )

    seller = db.relationship("User", foreign_keys=[seller_id])
    university = db.relationship("University")
    campus = db.relationship("Campus")


class MarketplaceSavedItem(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_saved_items"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user = db.relationship("User")
    product = db.relationship("Product")

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "product_id",
            name="uq_marketplace_saved_user_product",
        ),
        db.Index(
            "ix_marketplace_saved_user_created",
            "user_id",
            "created_at",
        ),
    )


class MarketplaceReport(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "marketplace_reports"

    reporter_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reported_user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    product_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    reason = db.Column(db.String(32), nullable=False)
    details = db.Column(db.String(1500), nullable=True)
    status = db.Column(
        db.String(16),
        nullable=False,
        default="open",
        index=True,
    )

    reviewed_by = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    resolution_note = db.Column(db.String(1000), nullable=True)

    reporter = db.relationship("User", foreign_keys=[reporter_id])
    reported_user = db.relationship("User", foreign_keys=[reported_user_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])
    product = db.relationship("Product")
    university = db.relationship("University")

    __table_args__ = (
        db.CheckConstraint(
            "reason IN ('prohibited_item', 'misleading_listing', "
            "'suspected_scam', 'inappropriate_content', "
            "'seller_conduct', 'other')",
            name="ck_marketplace_report_reason",
        ),
        db.CheckConstraint(
            "status IN ('open', 'reviewed', 'dismissed', 'actioned')",
            name="ck_marketplace_report_status",
        ),
        db.CheckConstraint(
            "product_id IS NOT NULL OR reported_user_id IS NOT NULL",
            name="ck_marketplace_report_target",
        ),
        db.Index(
            "ix_marketplace_reports_university_status_created",
            "university_id",
            "status",
            "created_at",
        ),
    )


# Existing order models are retained for compatibility.
# They are not part of the initial Marketplace buying flow.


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

    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    payment_status = db.Column(db.String(16), nullable=False, default="unpaid")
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
        db.CheckConstraint("buyer_id != seller_id", name="ck_marketplace_order_different_buyer_seller"),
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
        db.CheckConstraint("total_amount >= 0", name="ck_marketplace_order_total"),
        db.CheckConstraint("currency = 'NGN'", name="ck_marketplace_order_currency"),
        db.Index("ix_marketplace_orders_buyer_created", "buyer_id", "created_at"),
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

class BusinessProfile(UUIDMixin, TimestampMixin, db.Model):
    """A student's marketplace business identity and approval record."""

    __tablename__ = "marketplace_business_profiles"

    owner_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    campus_id = db.Column(
        db.String(36),
        db.ForeignKey("campuses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(1500), nullable=True)
    category = db.Column(db.String(48), nullable=False)

    phone_number = db.Column(db.String(32), nullable=False)
    whatsapp_number = db.Column(db.String(32), nullable=True)

    location = db.Column(db.String(160), nullable=True)
    logo_key = db.Column(db.String(512), nullable=True)

    status = db.Column(
        db.String(16),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )

    submitted_at = db.Column(db.DateTime(timezone=True), nullable=True)

    reviewed_by = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    rejection_reason = db.Column(db.String(1000), nullable=True)

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'suspended')",
            name="ck_marketplace_business_status",
        ),
    )

    owner = db.relationship("User", foreign_keys=[owner_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

    university = db.relationship("University")
    campus = db.relationship("Campus")

    products = db.relationship(
        "Product",
        back_populates="business",
    )


class MarketplaceCart(UUIDMixin, TimestampMixin, db.Model):
    """A persistent shopping cart belonging to one student."""

    __tablename__ = "marketplace_carts"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    user = db.relationship("User")

    items = db.relationship(
        "MarketplaceCartItem",
        back_populates="cart",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class MarketplaceCartItem(UUIDMixin, TimestampMixin, db.Model):
    """A product and requested quantity inside a student's cart."""

    __tablename__ = "marketplace_cart_items"

    cart_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_carts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    product_id = db.Column(
        db.String(36),
        db.ForeignKey("marketplace_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    quantity = db.Column(
        db.Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    cart = db.relationship(
        "MarketplaceCart",
        back_populates="items",
    )

    product = db.relationship("Product")

    __table_args__ = (
        db.UniqueConstraint(
            "cart_id",
            "product_id",
            name="uq_marketplace_cart_item_product",
        ),
        db.CheckConstraint(
            "quantity > 0",
            name="ck_marketplace_cart_item_quantity",
        ),
        db.Index(
            "ix_marketplace_cart_items_cart_created",
            "cart_id",
            "created_at",
        ),
    )
