"""Marketplace listing business logic.

Services do not depend on Flask request state and never commit.
The caller owns transaction commit and rollback.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select

from app.extensions import db
from app.marketplace import categories
from app.marketplace.models import Product


def _require_student(user):
    if not user or not user.is_active:
        raise ValueError("An active account is required.")

    if user.role != "student":
        raise ValueError("Only students can use the Marketplace.")

    profile = user.profile
    if not profile or not profile.university_id:
        raise ValueError("Complete your university profile before using Marketplace.")

    return profile.university_id


def _validate_listing_fields(*, title, description, category, price, stock_quantity):
    title = (title or "").strip()
    description = (description or "").strip()
    category = (category or "").strip()

    if not title or len(title) > 160:
        raise ValueError("Product name is required and must be at most 160 characters.")

    if not description or len(description) > 3000:
        raise ValueError("Description is required and must be at most 3000 characters.")

    if not categories.is_valid(category):
        raise ValueError("Choose a valid product category.")

    try:
        price = Decimal(str(price))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid price.") from None

    if not price.is_finite() or price < 0 or price > Decimal("9999999999.99"):
        raise ValueError("Price must be between 0 and 9,999,999,999.99.")

    if price.as_tuple().exponent < -2:
        raise ValueError("Price can have at most two decimal places.")

    if isinstance(stock_quantity, bool) or not isinstance(stock_quantity, int):
        raise ValueError("Quantity must be a whole number.")

    if stock_quantity < 0 or stock_quantity > 10000:
        raise ValueError("Quantity must be between 0 and 10,000.")

    return {
        "title": title,
        "description": description,
        "category": category,
        "price": price.quantize(Decimal("0.01")),
        "stock_quantity": stock_quantity,
    }


def create_product(
    *,
    user,
    title,
    description,
    category,
    price,
    stock_quantity,
) -> Product:
    """Create a listing for the seller's university."""
    university_id = _require_student(user)

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
    )

    product = Product(
        seller_id=user.id,
        university_id=university_id,
        currency="NGN",
        status="active" if fields["stock_quantity"] > 0 else "sold_out",
        image_keys=[],
        **fields,
    )
    db.session.add(product)
    db.session.flush()
    return product


def update_product(
    *,
    user,
    product,
    title,
    description,
    category,
    price,
    stock_quantity,
) -> Product:
    """Update a listing, enforcing seller and university ownership."""
    university_id = _require_student(user)

    if product.seller_id != user.id:
        raise PermissionError("You cannot edit another student's listing.")

    if product.university_id != university_id:
        raise PermissionError("This listing does not belong to your university.")

    if product.status == "archived":
        raise ValueError("Archived listings cannot be edited.")

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
    )

    for field, value in fields.items():
        setattr(product, field, value)

    product.status = "active" if stock_quantity > 0 else "sold_out"

    db.session.flush()
    return product


def get_product_for_university(*, product_id: str, user) -> Product | None:
    """Return an active listing in the user's university.

    Sellers may also view their own draft, sold-out, or archived listing.
    """
    university_id = _require_student(user)

    stmt = (
        select(Product)
        .where(Product.id == product_id)
        .where(Product.university_id == university_id)
        .where(
            or_(
                Product.status.in_(("active", "sold_out")),
                Product.seller_id == user.id,
            )
        )
    )
    return db.session.execute(stmt).scalar_one_or_none()


def list_products(
    *,
    user,
    category: str | None = None,
    search: str | None = None,
    limit: int = 60,
) -> list[Product]:
    """List active products belonging to the user's university."""
    university_id = _require_student(user)

    stmt = (
        select(Product)
        .where(Product.university_id == university_id)
        .where(Product.status == "active")
    )

    if category and categories.is_valid(category):
        stmt = stmt.where(Product.category == category)

    search = (search or "").strip()[:100]
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                Product.title.ilike(pattern),
                Product.description.ilike(pattern),
            )
        )

    stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc())
    stmt = stmt.limit(min(max(limit, 1), 100))

    return list(db.session.execute(stmt).scalars().all())


def list_seller_products(*, user) -> list[Product]:
    """List all listings owned by the current seller."""
    _require_student(user)

    stmt = (
        select(Product)
        .where(Product.seller_id == user.id)
        .order_by(Product.created_at.desc(), Product.id.desc())
    )
    return list(db.session.execute(stmt).scalars().all())
