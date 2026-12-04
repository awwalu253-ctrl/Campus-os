"""Campus Services business logic.

Functions do not depend on Flask request state and never commit.
The caller owns transaction commit and rollback.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select

from app.extensions import db
from app.services import categories
from app.services.models import (
    ServiceProvider,
    ServiceListing,
    ServiceRequest,
    ServiceReview,
)


MAX_PRICE = Decimal("9999999999.99")


def _require_student(user):
    if not user or not user.is_active:
        raise ValueError("An active account is required.")

    if user.role != "student":
        raise ValueError("Only students can use Campus Services.")

    profile = user.profile
    if not profile or not profile.university_id:
        raise ValueError("Complete your university profile before using Services.")

    return profile.university_id


def _clean_text(value, field, maximum, *, required=True):
    value = (value or "").strip()

    if required and not value:
        raise ValueError(f"{field} is required.")

    if len(value) > maximum:
        raise ValueError(f"{field} must be at most {maximum} characters.")

    return value or None


def _validate_price(value):
    try:
        price = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid price.") from None

    if not price.is_finite() or price < 0 or price > MAX_PRICE:
        raise ValueError("Price must be between 0 and 9,999,999,999.99.")

    if price.as_tuple().exponent < -2:
        raise ValueError("Price can have at most two decimal places.")

    return price.quantize(Decimal("0.01"))


def _validate_provider_fields(*, business_name, description, contact_phone):
    return {
        "business_name": _clean_text(business_name, "Business name", 100),
        "description": _clean_text(description, "Business description", 2000),
        "contact_phone": _clean_text(
            contact_phone, "Contact phone", 32, required=False
        ),
    }


def register_provider(
    *,
    user,
    business_name,
    description,
    contact_phone=None,
) -> ServiceProvider:
    """Register one service-provider profile for a student."""
    university_id = _require_student(user)

    existing = db.session.execute(
        select(ServiceProvider).where(ServiceProvider.user_id == user.id)
    ).scalar_one_or_none()

    if existing:
        raise ValueError("You already have a Services provider profile.")

    fields = _validate_provider_fields(
        business_name=business_name,
        description=description,
        contact_phone=contact_phone,
    )

    provider = ServiceProvider(
        user_id=user.id,
        university_id=university_id,
        status="active",
        **fields,
    )
    db.session.add(provider)
    db.session.flush()
    return provider


def update_provider(
    *,
    user,
    provider,
    business_name,
    description,
    contact_phone=None,
) -> ServiceProvider:
    """Update the current student's provider profile."""
    university_id = _require_student(user)

    if provider.user_id != user.id or provider.university_id != university_id:
        raise PermissionError("You cannot edit this provider profile.")

    fields = _validate_provider_fields(
        business_name=business_name,
        description=description,
        contact_phone=contact_phone,
    )

    for field, value in fields.items():
        setattr(provider, field, value)

    db.session.flush()
    return provider


def get_provider_for_user(*, user) -> ServiceProvider | None:
    university_id = _require_student(user)

    return db.session.execute(
        select(ServiceProvider).where(
            ServiceProvider.user_id == user.id,
            ServiceProvider.university_id == university_id,
        )
    ).scalar_one_or_none()


def set_provider_status(*, user, provider, status) -> ServiceProvider:
    """Activate or deactivate the current provider profile."""
    university_id = _require_student(user)

    if provider.user_id != user.id or provider.university_id != university_id:
        raise PermissionError("You cannot manage this provider profile.")

    if status not in ("active", "inactive"):
        raise ValueError("Invalid provider status.")

    provider.status = status
    db.session.flush()
    return provider


def _validate_listing_fields(
    *,
    title,
    description,
    category,
    pricing_type,
    price,
):
    title = _clean_text(title, "Service title", 160)
    description = _clean_text(description, "Service description", 3000)
    category = (category or "").strip()

    if not categories.is_valid(category):
        raise ValueError("Choose a valid service category.")

    if pricing_type not in ("fixed", "from", "quote"):
        raise ValueError("Choose a valid pricing option.")

    if pricing_type == "quote":
        if price not in (None, ""):
            raise ValueError("Quote-based services must not have a fixed price.")
        price = None
    else:
        if price in (None, ""):
            raise ValueError("Enter a price for this service.")
        price = _validate_price(price)

    return {
        "title": title,
        "description": description,
        "category": category,
        "pricing_type": pricing_type,
        "price": price,
    }


def create_listing(
    *,
    user,
    title,
    description,
    category,
    pricing_type,
    price=None,
) -> ServiceListing:
    """Publish a service under the student's provider profile."""
    university_id = _require_student(user)
    provider = get_provider_for_user(user=user)

    if not provider or provider.status != "active":
        raise ValueError("Register or activate your provider profile first.")

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        pricing_type=pricing_type,
        price=price,
    )

    listing = ServiceListing(
        provider_id=provider.id,
        university_id=university_id,
        status="active",
        is_available=True,
        currency="NGN",
        **fields,
    )
    db.session.add(listing)
    db.session.flush()
    return listing


def update_listing(
    *,
    user,
    listing,
    title,
    description,
    category,
    pricing_type,
    price=None,
) -> ServiceListing:
    university_id = _require_student(user)

    provider = db.session.get(ServiceProvider, listing.provider_id)

    if (
        not provider
        or provider.user_id != user.id
        or listing.university_id != university_id
        or provider.university_id != university_id
    ):
        raise PermissionError("You cannot edit this service listing.")

    if listing.status == "archived":
        raise ValueError("Archived listings cannot be edited.")

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        pricing_type=pricing_type,
        price=price,
    )

    for field, value in fields.items():
        setattr(listing, field, value)

    db.session.flush()
    return listing


def set_listing_status(*, user, listing, status) -> ServiceListing:
    """Pause, reactivate or archive an owned listing."""
    university_id = _require_student(user)
    provider = db.session.get(ServiceProvider, listing.provider_id)

    if (
        not provider
        or provider.user_id != user.id
        or listing.university_id != university_id
    ):
        raise PermissionError("You cannot manage this service listing.")

    if status not in ("active", "paused", "archived"):
        raise ValueError("Invalid listing status.")

    if listing.status == "archived" and status != "archived":
        raise ValueError("Archived listings cannot be reactivated.")

    if status == "active" and provider.status != "active":
        raise ValueError("Activate your provider profile before publishing listings.")

    listing.status = status
    db.session.flush()
    return listing


def get_listing_for_university(*, listing_id, user):
    university_id = _require_student(user)

    stmt = (
        select(ServiceListing)
        .join(ServiceProvider, ServiceListing.provider_id == ServiceProvider.id)
        .where(
            ServiceListing.id == listing_id,
            ServiceListing.university_id == university_id,
            ServiceProvider.university_id == university_id,
            ServiceProvider.status == "active",
        )
    )

    return db.session.execute(stmt).scalar_one_or_none()


def list_listings(
    *,
    user,
    category=None,
    search=None,
    limit=60,
):
    """Discover available services within the student's university."""
    university_id = _require_student(user)

    stmt = (
        select(ServiceListing)
        .join(ServiceProvider, ServiceListing.provider_id == ServiceProvider.id)
        .where(
            ServiceListing.university_id == university_id,
            ServiceProvider.university_id == university_id,
            ServiceProvider.status == "active",
            ServiceListing.status == "active",
            ServiceListing.is_available.is_(True),
        )
    )

    if category and categories.is_valid(category):
        stmt = stmt.where(ServiceListing.category == category)

    search = (search or "").strip()[:100]
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                ServiceListing.title.ilike(pattern),
                ServiceListing.description.ilike(pattern),
                ServiceProvider.business_name.ilike(pattern),
            )
        )

    stmt = stmt.order_by(
        ServiceListing.created_at.desc(),
        ServiceListing.id.desc(),
    ).limit(min(max(limit, 1), 100))

    return list(db.session.execute(stmt).scalars().all())


def list_provider_listings(*, user):
    """List every listing belonging to the current provider."""
    provider = get_provider_for_user(user=user)

    if not provider:
        return []

    stmt = (
        select(ServiceListing)
        .where(ServiceListing.provider_id == provider.id)
        .order_by(ServiceListing.created_at.desc(), ServiceListing.id.desc())
    )
    return list(db.session.execute(stmt).scalars().all())


def create_request(
    *,
    user,
    listing,
    request_details,
    preferred_at=None,
):
    """Create a request for another student's active service."""
    university_id = _require_student(user)

    provider = db.session.get(ServiceProvider, listing.provider_id)

    if (
        not provider
        or listing.university_id != university_id
        or provider.university_id != university_id
        or provider.status != "active"
        or listing.status != "active"
        or not listing.is_available
    ):
        raise ValueError("This service is not currently available.")

    if provider.user_id == user.id:
        raise ValueError("You cannot request your own service.")

    request_details = _clean_text(
        request_details, "Request details", 2000
    )

    service_request = ServiceRequest(
        listing_id=listing.id,
        provider_id=provider.id,
        customer_id=user.id,
        university_id=university_id,
        listing_title=listing.title,
        request_details=request_details,
        quoted_price=listing.price if listing.pricing_type == "fixed" else None,
        currency="NGN",
        status="pending",
        preferred_at=preferred_at,
    )

    db.session.add(service_request)
    db.session.flush()
    return service_request


def get_request_for_user(*, request_id, user):
    university_id = _require_student(user)

    stmt = (
        select(ServiceRequest)
        .join(ServiceProvider, ServiceRequest.provider_id == ServiceProvider.id)
        .where(
            ServiceRequest.id == request_id,
            ServiceRequest.university_id == university_id,
            ServiceProvider.university_id == university_id,
            or_(
                ServiceRequest.customer_id == user.id,
                ServiceProvider.user_id == user.id,
            ),
        )
    )

    return db.session.execute(stmt).scalar_one_or_none()


def update_request_status(
    *,
    user,
    service_request,
    status,
    quoted_price=None,
):
    """Apply an allowed customer/provider request status transition."""
    university_id = _require_student(user)

    provider = db.session.get(ServiceProvider, service_request.provider_id)

    if (
        not provider
        or service_request.university_id != university_id
        or provider.university_id != university_id
    ):
        raise PermissionError("You cannot manage this request.")

    is_provider = provider.user_id == user.id
    is_customer = service_request.customer_id == user.id

    if status == "cancelled":
        if not is_customer or service_request.status not in ("pending", "accepted"):
            raise PermissionError("You cannot cancel this request.")
    elif status in ("accepted", "declined"):
        if not is_provider or service_request.status != "pending":
            raise PermissionError("You cannot make that request status change.")
    elif status == "completed":
        if not is_provider or service_request.status != "accepted":
            raise PermissionError("Only the provider can complete an accepted request.")
    else:
        raise ValueError("Invalid request status change.")

    if status == "accepted" and quoted_price is not None:
        service_request.quoted_price = _validate_price(quoted_price)

    if status == "accepted" and service_request.quoted_price is None:
        if service_request.listing_id:
            listing = db.session.get(ServiceListing, service_request.listing_id)
            if listing and listing.pricing_type == "fixed":
                service_request.quoted_price = listing.price

    service_request.status = status

    if status == "completed":
        from datetime import datetime, timezone
        service_request.completed_at = datetime.now(timezone.utc)

    db.session.flush()
    return service_request


def create_review(
    *,
    user,
    service_request,
    rating,
    comment=None,
) -> ServiceReview:
    """Review a completed service request as its customer."""
    university_id = _require_student(user)

    provider = db.session.get(ServiceProvider, service_request.provider_id)

    if (
        not provider
        or service_request.customer_id != user.id
        or service_request.university_id != university_id
        or provider.university_id != university_id
    ):
        raise PermissionError("You cannot review this service request.")

    if service_request.status != "completed":
        raise ValueError("Only completed service requests can be reviewed.")

    if service_request.review is not None:
        raise ValueError("You have already reviewed this service request.")

    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("Choose a rating between 1 and 5.")

    comment = _clean_text(
        comment, "Review", 1500, required=False
    )

    review = ServiceReview(
        request_id=service_request.id,
        provider_id=provider.id,
        customer_id=user.id,
        university_id=university_id,
        rating=rating,
        comment=comment,
    )

    db.session.add(review)
    db.session.flush()
    return review


def list_provider_reviews(*, provider_id, user):
    """List reviews for a provider in the student's university."""
    university_id = _require_student(user)

    provider = db.session.execute(
        select(ServiceProvider).where(
            ServiceProvider.id == provider_id,
            ServiceProvider.university_id == university_id,
        )
    ).scalar_one_or_none()

    if not provider:
        return []

    stmt = (
        select(ServiceReview)
        .where(
            ServiceReview.provider_id == provider.id,
            ServiceReview.university_id == university_id,
        )
        .order_by(ServiceReview.created_at.desc(), ServiceReview.id.desc())
    )

    return list(db.session.execute(stmt).scalars().all())


def get_provider_rating(*, provider_id, user):
    """Return average rating and review count for a provider."""
    university_id = _require_student(user)

    result = db.session.execute(
        select(
            func.avg(ServiceReview.rating),
            func.count(ServiceReview.id),
        ).where(
            ServiceReview.provider_id == provider_id,
            ServiceReview.university_id == university_id,
        )
    ).one()

    average, count = result
    return {
        "average": round(float(average), 2) if average is not None else None,
        "count": count,
    }
