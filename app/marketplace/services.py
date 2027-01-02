"""Marketplace listing business logic.

Services do not depend on Flask request state and never commit.
The caller owns transaction commit and rollback.
"""

from decimal import Decimal, InvalidOperation
from app.marketplace.models import (
    BusinessProfile,
    MarketplaceSavedItem,
    MarketplaceCart,
    MarketplaceCartItem,
    Product,
)
from sqlalchemy.orm import selectinload
from sqlalchemy import or_, select

from app.extensions import db
from app.marketplace import categories
from app.models.university import Campus


def _require_student(user):
    if not user or not user.is_active:
        raise ValueError("An active account is required.")

    if user.role != "student":
        raise ValueError("Only students can use the Marketplace.")

    profile = user.profile
    if not profile or not profile.university_id:
        raise ValueError(
            "Complete your university profile before using Marketplace."
        )

    return profile.university_id

def _require_approved_business_for_listing(product):
    """Require an approved business for business-linked listings.

    Legacy listings without a business profile remain supported.
    """
    if product.business_id is None:
        return

    business = db.session.execute(
        select(BusinessProfile)
        .where(BusinessProfile.id == product.business_id)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if (
        business is None
        or business.status != "approved"
        or business.owner_id != product.seller_id
        or business.university_id != product.university_id
    ):
        raise PermissionError(
            "Your business must be approved to manage this listing."
        )

def _validate_listing_fields(
    *,
    title,
    description,
    category,
    price,
    stock_quantity,
    condition="good",
    campus_id=None,
    pickup_area=None,
    university_id,
):
    title = (title or "").strip()
    description = (description or "").strip()
    category = (category or "").strip()
    condition = (condition or "good").strip()
    pickup_area = (pickup_area or "").strip() or None
    campus_id = (campus_id or "").strip() or None

    if not title or len(title) > 160:
        raise ValueError(
            "Product name is required and must be at most 160 characters."
        )

    if not description or len(description) > 3000:
        raise ValueError(
            "Description is required and must be at most 3000 characters."
        )

    if not categories.is_valid(category):
        raise ValueError("Choose a valid product category.")

    if condition not in ("new", "like_new", "good", "fair"):
        raise ValueError("Choose a valid product condition.")

    if pickup_area and len(pickup_area) > 120:
        raise ValueError("Pickup area must be 120 characters or fewer.")

    if campus_id:
        campus = db.session.execute(
            select(Campus).where(
                Campus.id == campus_id,
                Campus.university_id == university_id,
            )
        ).scalar_one_or_none()

        if campus is None:
            raise ValueError("Choose a valid campus for your university.")

    try:
        price = Decimal(str(price))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid price.") from None

    if (
        not price.is_finite()
        or price < 0
        or price > Decimal("9999999999.99")
    ):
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
        "condition": condition,
        "campus_id": campus_id,
        "pickup_area": pickup_area,
    }


def create_product(
    *,
    user,
    business,
    title,
    description,
    category,
    price,
    stock_quantity,
    condition="good",
    campus_id=None,
    pickup_area=None,
) -> Product:
    """Create a listing for the seller's university."""
    university_id = _require_student(user)

    if not isinstance(business, BusinessProfile):
        raise ValueError("An approved business profile is required.")

    if business.owner_id != user.id:
        raise PermissionError("You cannot list products for another student's business.")

    if business.university_id != university_id:
        raise PermissionError("This business does not belong to your university.")

    if business.status != "approved":
        raise ValueError("Your business must be approved before you can sell.")

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
        condition=condition,
        campus_id=campus_id,
        pickup_area=pickup_area,
        university_id=university_id,
    )

    product = Product(
        seller_id=user.id,
        business_id=business.id,
        university_id=university_id,
        currency="NGN",
        status="active" if fields["stock_quantity"] > 0 else "sold_out",
        moderation_status="visible",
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
    condition="good",
    campus_id=None,
    pickup_area=None,
) -> Product:
    """Update listing details without silently changing availability."""
    university_id = _require_student(user)

    _require_product_owner(user=user, product=product)

    if product.status == "archived":
        raise ValueError("Archived listings cannot be edited.")

    fields = _validate_listing_fields(
        title=title,
        description=description,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
        condition=condition,
        campus_id=campus_id,
        pickup_area=pickup_area,
        university_id=university_id,
    )

    previous_status = product.status

    for field, value in fields.items():
        setattr(product, field, value)

    # Availability changes must use the dedicated seller actions.
    if previous_status == "paused":
        product.status = "paused"
    elif previous_status == "sold_out":
        product.status = "sold_out"
    elif previous_status == "draft":
        product.status = "draft"
    else:
        product.status = (
            "sold_out" if fields["stock_quantity"] == 0 else "active"
        )

    db.session.flush()
    return product


def get_product_for_university(*, product_id: str, user) -> Product | None:
    """Return a public listing or a listing owned by the current seller."""
    university_id = _require_student(user)

    stmt = (
        select(Product)
        .outerjoin(
            BusinessProfile,
            Product.business_id == BusinessProfile.id,
        )
        .where(
            Product.id == product_id,
            Product.university_id == university_id,
        )
        .where(
            or_(
                (
                    Product.status.in_(("active", "sold_out"))
                    & (Product.moderation_status == "visible")
                    & (
                        (Product.business_id.is_(None))
                        | (BusinessProfile.status == "approved")
                    )
                ),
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
    campus_id: str | None = None,
    min_price=None,
    max_price=None,
    sort: str = "newest",
    limit: int = 60,
) -> list[Product]:
    """List visible, active products belonging to the user's university."""
    university_id = _require_student(user)

    stmt = (
        select(Product)
        .outerjoin(
            BusinessProfile,
            Product.business_id == BusinessProfile.id,
        )
        .where(
            Product.university_id == university_id,
            Product.status == "active",
            Product.stock_quantity > 0,
            Product.moderation_status == "visible",
            or_(
                Product.business_id.is_(None),
                BusinessProfile.status == "approved",
            ),
        )
    )

    if category and categories.is_valid(category):
        stmt = stmt.where(Product.category == category)

    if campus_id:
        campus_exists = db.session.execute(
            select(Campus.id).where(
                Campus.id == campus_id,
                Campus.university_id == university_id,
            )
        ).scalar_one_or_none()

        if campus_exists:
            stmt = stmt.where(Product.campus_id == campus_id)

    search = (search or "").strip()[:100]
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(
            or_(
                Product.title.ilike(pattern),
                Product.description.ilike(pattern),
            )
        )

    try:
        if min_price not in (None, ""):
            value = Decimal(str(min_price))
            if value.is_finite() and value >= 0:
                stmt = stmt.where(Product.price >= value)
    except (InvalidOperation, TypeError, ValueError):
        pass

    try:
        if max_price not in (None, ""):
            value = Decimal(str(max_price))
            if value.is_finite() and value >= 0:
                stmt = stmt.where(Product.price <= value)
    except (InvalidOperation, TypeError, ValueError):
        pass

    sort_options = {
        "newest": (Product.created_at.desc(), Product.id.desc()),
        "price_low": (Product.price.asc(), Product.created_at.desc()),
        "price_high": (Product.price.desc(), Product.created_at.desc()),
    }

    stmt = stmt.order_by(*sort_options.get(sort, sort_options["newest"]))
    stmt = stmt.limit(min(max(limit, 1), 100))

    return list(db.session.execute(stmt).scalars().all())

def get_public_business(*, business_id: str, user) -> BusinessProfile | None:
    """Return an approved business belonging to the user's university."""
    university_id = _require_student(user)

    stmt = select(BusinessProfile).where(
        BusinessProfile.id == business_id,
        BusinessProfile.university_id == university_id,
        BusinessProfile.status == "approved",
    )

    return db.session.execute(stmt).scalar_one_or_none()


def list_business_products(
    *,
    business,
    user,
    limit: int = 60,
) -> list[Product]:
    """Return public active listings belonging to an approved business."""
    university_id = _require_student(user)

    if (
        not isinstance(business, BusinessProfile)
        or business.status != "approved"
        or business.university_id != university_id
    ):
        return []

    stmt = (
        select(Product)
        .where(
            Product.business_id == business.id,
            Product.university_id == university_id,
            Product.status == "active",
            Product.stock_quantity > 0,
            Product.moderation_status == "visible",
        )
        .order_by(Product.created_at.desc(), Product.id.desc())
        .limit(min(max(limit, 1), 100))
    )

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

def get_saved_product_ids(*, user) -> set[str]:
    """Return the IDs saved by the current student."""
    _require_student(user)

    stmt = select(MarketplaceSavedItem.product_id).where(
        MarketplaceSavedItem.user_id == user.id
    )
    return set(db.session.execute(stmt).scalars().all())


def is_product_saved(*, user, product_id: str) -> bool:
    """Check whether the current student saved a listing."""
    _require_student(user)

    stmt = select(MarketplaceSavedItem.id).where(
        MarketplaceSavedItem.user_id == user.id,
        MarketplaceSavedItem.product_id == product_id,
    )
    return db.session.execute(stmt).scalar_one_or_none() is not None


def save_product(*, user, product) -> MarketplaceSavedItem:
    """Save an available listing belonging to the student's university."""
    university_id = _require_student(user)

    if product.university_id != university_id:
        raise PermissionError("This listing does not belong to your university.")

    _require_approved_business_for_listing(product)

    if product.seller_id == user.id:
        raise ValueError("You cannot save your own listing.")

    if (
        product.status != "active"
        or product.moderation_status != "visible"
        or product.stock_quantity <= 0
    ):
        raise ValueError("This listing is not currently available.")

    stmt = select(MarketplaceSavedItem).where(
        MarketplaceSavedItem.user_id == user.id,
        MarketplaceSavedItem.product_id == product.id,
    )
    saved_item = db.session.execute(stmt).scalar_one_or_none()

    if saved_item is None:
        saved_item = MarketplaceSavedItem(
            user_id=user.id,
            product_id=product.id,
        )
        db.session.add(saved_item)
        db.session.flush()

    return saved_item


def unsave_product(*, user, product_id: str) -> None:
    """Remove a listing from the current student's saved items."""
    _require_student(user)

    stmt = select(MarketplaceSavedItem).where(
        MarketplaceSavedItem.user_id == user.id,
        MarketplaceSavedItem.product_id == product_id,
    )
    saved_item = db.session.execute(stmt).scalar_one_or_none()

    if saved_item is not None:
        db.session.delete(saved_item)
        db.session.flush()


def list_saved_products(*, user) -> list[Product]:
    """List saved products that are still publicly available."""
    university_id = _require_student(user)

    stmt = (
        select(Product)
        .join(
            MarketplaceSavedItem,
            MarketplaceSavedItem.product_id == Product.id,
        )
        .outerjoin(
            BusinessProfile,
            Product.business_id == BusinessProfile.id,
        )
        .where(
            Product.university_id == university_id,
            Product.status == "active",
            Product.moderation_status == "visible",
            Product.stock_quantity > 0,
            or_(
                Product.business_id.is_(None),
                BusinessProfile.status == "approved",
            ),
        )
        .order_by(
            MarketplaceSavedItem.created_at.desc(),
            Product.id.desc(),
        )
    )

    return list(db.session.execute(stmt).scalars().all())

def _require_product_owner(*, user, product):
    """Validate ownership and business approval for seller actions."""
    university_id = _require_student(user)

    if product.seller_id != user.id:
        raise PermissionError(
            "You cannot manage another student's listing."
        )

    if product.university_id != university_id:
        raise PermissionError(
            "This listing does not belong to your university."
        )

    _require_approved_business_for_listing(product)


def pause_product(*, user, product) -> Product:
    """Pause an active listing."""
    _require_product_owner(user=user, product=product)

    if product.status != "active":
        raise ValueError("Only active listings can be paused.")

    product.status = "paused"
    db.session.flush()
    return product


def resume_product(*, user, product) -> Product:
    """Resume a paused listing with available stock."""
    _require_product_owner(user=user, product=product)

    if product.status != "paused":
        raise ValueError("Only paused listings can be resumed.")

    if product.stock_quantity <= 0:
        raise ValueError("Add available stock before resuming this listing.")

    product.status = "active"
    db.session.flush()
    return product


def mark_product_sold(*, user, product) -> Product:
    """Mark an active or paused listing as sold."""
    _require_product_owner(user=user, product=product)

    if product.status not in ("active", "paused"):
        raise ValueError("Only active or paused listings can be marked as sold.")

    product.stock_quantity = 0
    product.status = "sold_out"
    db.session.flush()
    return product


def restock_product(*, user, product, quantity) -> Product:
    """Restock a sold-out listing with an explicit quantity."""
    _require_product_owner(user=user, product=product)

    if product.status != "sold_out":
        raise ValueError("Only sold-out listings can be restocked.")

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValueError("Quantity must be a whole number.")

    if quantity < 1 or quantity > 10000:
        raise ValueError("Restock quantity must be between 1 and 10,000.")

    product.stock_quantity = quantity
    product.status = "active"
    db.session.flush()
    return product


def archive_product(*, user, product) -> Product:
    """Archive a listing without permanently deleting it."""
    _require_product_owner(user=user, product=product)

    if product.status == "archived":
        raise ValueError("This listing is already archived.")

    product.status = "archived"
    db.session.flush()
    return product

def unarchive_product(*, user, product) -> Product:
    """Restore an archived listing without bypassing moderation."""
    _require_product_owner(user=user, product=product)

    if product.status != "archived":
        raise ValueError("Only archived listings can be restored.")

    product.status = (
        "active" if product.stock_quantity > 0 else "sold_out"
    )

    db.session.flush()
    return product

def delete_product(*, user, product) -> None:
    """Permanently delete a listing owned by the current seller."""
    university_id = _require_student(user)

    if product.seller_id != user.id:
        raise PermissionError("You cannot delete another student's listing.")

    if product.university_id != university_id:
        raise PermissionError("This listing does not belong to your university.")

    db.session.delete(product)
    db.session.flush()


# ---------------------------------------------------------------------
# Shopping cart
# ---------------------------------------------------------------------

def get_or_create_cart(*, user) -> MarketplaceCart:
    """Return the student's persistent cart, creating it if necessary."""
    _require_student(user)

    cart = db.session.execute(
        select(MarketplaceCart).where(
            MarketplaceCart.user_id == user.id
        )
    ).scalar_one_or_none()

    if cart is None:
        cart = MarketplaceCart(user_id=user.id)
        db.session.add(cart)
        db.session.flush()

    return cart


def _get_available_cart_product(*, user, product_id):
    """Lock and validate a product before adding or updating cart quantity."""
    university_id = _require_student(user)

    product = db.session.execute(
        select(Product)
        .where(
            Product.id == product_id,
            Product.university_id == university_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if product is None:
        raise ValueError("This product is unavailable.")

    if product.seller_id == user.id:
        raise ValueError("You cannot add your own listing to your cart.")

    if not product.seller or not product.seller.is_active:
        raise ValueError("This seller is currently unavailable.")

    if (
        product.status != "active"
        or product.moderation_status != "visible"
        or product.stock_quantity <= 0
    ):
        raise ValueError("This product is no longer available.")

    if product.business_id is not None:
        business = db.session.get(
            BusinessProfile,
            product.business_id,
        )

        if (
            business is None
            or business.status != "approved"
            or business.university_id != university_id
            or business.owner_id != product.seller_id
        ):
            raise ValueError("This product is no longer available.")

    return product


def add_to_cart(*, user, product_id, quantity=1) -> MarketplaceCartItem:
    """Add a product or increase its existing cart quantity."""
    cart = get_or_create_cart(user=user)

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValueError("Quantity must be a whole number.")

    if quantity < 1:
        raise ValueError("Quantity must be at least 1.")

    product = _get_available_cart_product(
        user=user,
        product_id=product_id,
    )

    item = db.session.execute(
        select(MarketplaceCartItem).where(
            MarketplaceCartItem.cart_id == cart.id,
            MarketplaceCartItem.product_id == product.id,
        )
    ).scalar_one_or_none()

    new_quantity = quantity + (item.quantity if item else 0)

    if new_quantity > product.stock_quantity:
        raise ValueError(
            f"Only {product.stock_quantity} item(s) are currently available."
        )

    if item is None:
        item = MarketplaceCartItem(
            cart_id=cart.id,
            product_id=product.id,
            quantity=quantity,
        )
        db.session.add(item)
    else:
        item.quantity = new_quantity

    db.session.flush()
    return item


def update_cart_quantity(
    *,
    user,
    product_id,
    quantity,
) -> MarketplaceCartItem:
    """Set an existing cart item's quantity."""
    cart = get_or_create_cart(user=user)

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValueError("Quantity must be a whole number.")

    if quantity < 1:
        raise ValueError("Quantity must be at least 1.")

    product = _get_available_cart_product(
        user=user,
        product_id=product_id,
    )

    item = db.session.execute(
        select(MarketplaceCartItem).where(
            MarketplaceCartItem.cart_id == cart.id,
            MarketplaceCartItem.product_id == product.id,
        )
    ).scalar_one_or_none()

    if item is None:
        raise ValueError("This item is not in your cart.")

    if quantity > product.stock_quantity:
        raise ValueError(
            f"Only {product.stock_quantity} item(s) are currently available."
        )

    item.quantity = quantity
    db.session.flush()
    return item


def remove_from_cart(*, user, product_id) -> None:
    """Remove a product from the student's cart."""
    cart = get_or_create_cart(user=user)

    item = db.session.execute(
        select(MarketplaceCartItem).where(
            MarketplaceCartItem.cart_id == cart.id,
            MarketplaceCartItem.product_id == product_id,
        )
    ).scalar_one_or_none()

    if item is not None:
        db.session.delete(item)
        db.session.flush()


def get_cart_contents(*, user):
    """Return the student's cart and its items with current product data."""
    cart = get_or_create_cart(user=user)

    items = list(
        db.session.execute(
            select(MarketplaceCartItem)
            .where(MarketplaceCartItem.cart_id == cart.id)
            .options(
                selectinload(MarketplaceCartItem.product)
                .selectinload(Product.seller),
                selectinload(MarketplaceCartItem.product)
                .selectinload(Product.business),
            )
            .order_by(
                MarketplaceCartItem.created_at.asc(),
                MarketplaceCartItem.id.asc(),
            )
            .execution_options(populate_existing=True)
        ).scalars().all()
    )

    return cart, items



def validate_cart_for_checkout(*, user, seller_id=None):
    """Revalidate cart items against current listing and stock data."""
    cart, items = get_cart_contents(user=user)

    if not items:
        raise ValueError("Your cart is empty.")

    if seller_id is not None:
        items = [
            item for item in items
            if item.product
            and item.product.seller_id == seller_id
        ]

        if not items:
            raise ValueError("Your cart has no items from this seller.")

    validated_items = []

    for item in items:
        product = _get_available_cart_product(
            user=user,
            product_id=item.product_id,
        )

        if item.quantity > product.stock_quantity:
            raise ValueError(
                f"{product.title} only has "
                f"{product.stock_quantity} item(s) available. "
                "Update your cart quantity before checkout."
            )

        validated_items.append(item)

    return cart, validated_items


