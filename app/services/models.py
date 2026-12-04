"""Campus service providers, listings, requests and reviews."""

from app.extensions import db
from app.models.mixins import UUIDMixin, TimestampMixin


PROVIDER_STATUSES = ("active", "inactive")
LISTING_STATUSES = ("active", "paused", "archived")
PRICING_TYPES = ("fixed", "from", "quote")
REQUEST_STATUSES = (
    "pending",
    "accepted",
    "declined",
    "cancelled",
    "completed",
)


class ServiceProvider(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "service_providers"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    business_name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(2000), nullable=False)
    contact_phone = db.Column(db.String(32), nullable=True)
    status = db.Column(db.String(16), nullable=False, default="active")

    user = db.relationship("User")
    university = db.relationship("University")
    listings = db.relationship(
        "ServiceListing",
        back_populates="provider",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('active', 'inactive')",
            name="ck_service_provider_status",
        ),
        db.CheckConstraint(
            "length(trim(business_name)) > 0",
            name="ck_service_provider_business_name",
        ),
    )


class ServiceListing(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "service_listings"

    provider_id = db.Column(
        db.String(36),
        db.ForeignKey("service_providers.id", ondelete="CASCADE"),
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
    pricing_type = db.Column(db.String(16), nullable=False, default="quote")
    price = db.Column(db.Numeric(12, 2), nullable=True)
    currency = db.Column(db.String(3), nullable=False, default="NGN")
    status = db.Column(db.String(16), nullable=False, default="active")
    is_available = db.Column(db.Boolean, nullable=False, default=True)

    provider = db.relationship("ServiceProvider", back_populates="listings")
    university = db.relationship("University")

    __table_args__ = (
        db.CheckConstraint(
            "pricing_type IN ('fixed', 'from', 'quote')",
            name="ck_service_listing_pricing_type",
        ),
        db.CheckConstraint(
            "(pricing_type = 'quote' AND price IS NULL) OR "
            "(pricing_type IN ('fixed', 'from') AND price IS NOT NULL AND price >= 0)",
            name="ck_service_listing_price",
        ),
        db.CheckConstraint(
            "currency = 'NGN'",
            name="ck_service_listing_currency",
        ),
        db.CheckConstraint(
            "status IN ('active', 'paused', 'archived')",
            name="ck_service_listing_status",
        ),
        db.CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_service_listing_title",
        ),
        db.Index(
            "ix_service_listings_university_status_category",
            "university_id",
            "status",
            "category",
        ),
    )


class ServiceRequest(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "service_requests"

    listing_id = db.Column(
        db.String(36),
        db.ForeignKey("service_listings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    provider_id = db.Column(
        db.String(36),
        db.ForeignKey("service_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id = db.Column(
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

    # Snapshots preserve the request if the original listing changes or is removed.
    listing_title = db.Column(db.String(160), nullable=False)
    request_details = db.Column(db.String(2000), nullable=False)
    quoted_price = db.Column(db.Numeric(12, 2), nullable=True)
    currency = db.Column(db.String(3), nullable=False, default="NGN")
    status = db.Column(db.String(16), nullable=False, default="pending")
    preferred_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    listing = db.relationship("ServiceListing")
    provider = db.relationship("ServiceProvider")
    customer = db.relationship("User")
    review = db.relationship(
        "ServiceReview",
        back_populates="service_request",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'cancelled', 'completed')",
            name="ck_service_request_status",
        ),
        db.CheckConstraint(
            "quoted_price IS NULL OR quoted_price >= 0",
            name="ck_service_request_quoted_price",
        ),
        db.CheckConstraint(
            "currency = 'NGN'",
            name="ck_service_request_currency",
        ),
        db.CheckConstraint(
            "length(trim(listing_title)) > 0",
            name="ck_service_request_listing_title",
        ),
        db.Index(
            "ix_service_requests_provider_status_created",
            "provider_id",
            "status",
            "created_at",
        ),
        db.Index(
            "ix_service_requests_customer_status_created",
            "customer_id",
            "status",
            "created_at",
        ),
    )


class ServiceReview(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "service_reviews"

    request_id = db.Column(
        db.String(36),
        db.ForeignKey("service_requests.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    provider_id = db.Column(
        db.String(36),
        db.ForeignKey("service_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id = db.Column(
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

    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(1500), nullable=True)

    service_request = db.relationship("ServiceRequest", back_populates="review")
    provider = db.relationship("ServiceProvider")
    customer = db.relationship("User")

    __table_args__ = (
        db.CheckConstraint(
            "rating BETWEEN 1 AND 5",
            name="ck_service_review_rating",
        ),
        db.Index(
            "ix_service_reviews_provider_created",
            "provider_id",
            "created_at",
        ),
    )
