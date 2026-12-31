
"""Student Marketplace pages."""

from datetime import datetime, timezone
from urllib.parse import quote
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from flask_wtf import FlaskForm

from app.extensions import db
from app.marketplace.forms import (
    ProductForm,
    ProductDeleteForm,
    ProductActionForm,
    ProductRestockForm,
    BusinessProfileForm,
)
from app.marketplace import services, storage
from app.marketplace.categories import CATEGORIES
from app.marketplace.contacts import normalize_whatsapp_phone
from app.marketplace.models import (
    BusinessProfile,
    Product,
    MarketplaceCart,
    MarketplaceCartItem,
)
from app.models.university import Campus


bp = Blueprint("marketplace", __name__, url_prefix="/marketplace")


# ---------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------

def _require_marketplace_student():
    """Require an active student with a university profile."""
    if not current_user.is_active or current_user.role != "student":
        abort(403)

    profile = current_user.profile

    if not profile or not profile.university_id:
        return redirect(url_for("universities.onboarding"))

    return None


def _prepare_form(form):
    """Restrict product campus choices to the student's university."""
    university_id = current_user.profile.university_id

    campuses = (
        Campus.query
        .filter_by(university_id=university_id)
        .order_by(Campus.name.asc())
        .all()
    )

    form.campus_id.choices = [("", "Any campus")] + [
        (str(campus.id), campus.name) for campus in campuses
    ]

    return campuses


def _business_form_campuses(form, university_id):
    """Populate business form campus choices."""
    campuses = (
        Campus.query
        .filter_by(university_id=university_id)
        .order_by(Campus.name.asc())
        .all()
    )

    form.campus_id.choices = [("", "Select a campus")] + [
        (str(campus.id), campus.name) for campus in campuses
    ]

    return campuses


def _get_owned_business():
    """Return the current student's business profile."""
    return db.session.scalar(
        db.select(BusinessProfile).filter_by(
            owner_id=current_user.id
        )
    )


def _is_ajax_request():
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


# ---------------------------------------------------------------------
# Shopping cart
# ---------------------------------------------------------------------

def _cart_action_error(message, status=400):
    """Return a consistent cart action error."""
    if _is_ajax_request():
        return jsonify(
            success=False,
            message=message,
        ), status

    flash(message, "error")
    return redirect(url_for("marketplace.cart"))


def _cart_action_success(message, **extra):
    """Return a consistent cart action success."""
    if _is_ajax_request():
        return jsonify(
            success=True,
            message=message,
            **extra,
        )

    flash(message, "success")
    return redirect(url_for("marketplace.cart"))


def _get_cart_quantity():
    """Parse a positive whole-number quantity from the request."""
    raw_quantity = request.form.get("quantity", "1")

    try:
        quantity = int(raw_quantity)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid whole-number quantity.")

    if quantity < 1:
        raise ValueError("Quantity must be at least 1.")

    return quantity


@bp.get("/cart")
@login_required
def cart():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    shopping_cart, cart_items = services.get_cart_contents(
        user=current_user
    )

    db.session.commit()

    groups = {}

    for item in cart_items:
        product = item.product

        if product is None:
            continue

        seller = product.seller
        business = product.business

        approved_business = (
            business is not None
            and business.status == "approved"
            and business.owner_id == seller.id
            and business.university_id == product.university_id
        )

        seller_name = (
            business.name
            if approved_business
            else seller.display_name or "Campus seller"
        )

        group = groups.setdefault(
            seller.id,
            {
                "seller_id": seller.id,
                "seller_name": seller_name,
                "items": [],
                "subtotal": 0,
                "contact_available": False,
            },
        )

        # A product may become unavailable after being added.
        available = (
            seller.is_active
            and product.status == "active"
            and product.moderation_status == "visible"
            and product.stock_quantity > 0
            and item.quantity <= product.stock_quantity
            and (
                product.business_id is None
                or approved_business
            )
        )

        line_total = product.price * item.quantity

        group["items"].append(
            {
                "cart_item": item,
                "product": product,
                "line_total": line_total,
                "available": available,
            }
        )

        group["subtotal"] += line_total

    # Only show checkout when every item in that seller's group
    # is available and the seller has a usable WhatsApp number.
    for group in groups.values():
        first_product = group["items"][0]["product"]
        seller = first_product.seller
        business = first_product.business

        whatsapp_phone = None

        if (
            business is not None
            and business.status == "approved"
            and business.owner_id == seller.id
            and business.university_id == first_product.university_id
        ):
            whatsapp_phone = normalize_whatsapp_phone(
                business.whatsapp_number
            )

        if not whatsapp_phone and seller.marketplace_phone_public:
            whatsapp_phone = normalize_whatsapp_phone(seller.phone)

        group["contact_available"] = bool(whatsapp_phone)

        group["can_checkout"] = (
            group["contact_available"]
            and all(entry["available"] for entry in group["items"])
        )

    return render_template(
        "pages/marketplace/cart.html",
        shopping_cart=shopping_cart,
        groups=list(groups.values()),
        cart_count=sum(item.quantity for item in cart_items),
        action_form=ProductActionForm(),
        image_url=storage.public_url,
    )


@bp.post("/cart/add/<string:product_id>")
@login_required
def cart_add(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        return _cart_action_error(
            "Invalid request. Refresh and try again."
        )

    try:
        quantity = _get_cart_quantity()

        item = services.add_to_cart(
            user=current_user,
            product_id=product_id,
            quantity=quantity,
        )

        db.session.commit()

        cart = db.session.scalar(
            db.select(MarketplaceCart).filter_by(user_id=current_user.id)
        )

        cart_count = 0

        if cart:
            cart_count = db.session.scalar(
                db.select(
                    db.func.coalesce(
                        db.func.sum(MarketplaceCartItem.quantity),
                        0,
                    )
                ).where(
                    MarketplaceCartItem.cart_id == cart.id
                )
            )

        return _cart_action_success(
            "Added to your cart.",
            quantity=item.quantity,
            cart_count=cart_count,
        )

    except ValueError as exc:
        db.session.rollback()
        return _cart_action_error(str(exc))

    except PermissionError:
        db.session.rollback()
        abort(403)

    except Exception:
        db.session.rollback()
        raise


@bp.post("/cart/update/<string:product_id>")
@login_required
def cart_update(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        return _cart_action_error(
            "Invalid request. Refresh and try again."
        )

    try:
        quantity = _get_cart_quantity()

        item = services.update_cart_quantity(
            user=current_user,
            product_id=product_id,
            quantity=quantity,
        )

        db.session.commit()

        return _cart_action_success(
            "Cart quantity updated.",
            quantity=item.quantity,
        )

    except ValueError as exc:
        db.session.rollback()
        return _cart_action_error(str(exc))

    except PermissionError:
        db.session.rollback()
        abort(403)

    except Exception:
        db.session.rollback()
        raise


@bp.post("/cart/remove/<string:product_id>")
@login_required
def cart_remove(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        return _cart_action_error(
            "Invalid request. Refresh and try again."
        )

    try:
        services.remove_from_cart(
            user=current_user,
            product_id=product_id,
        )

        db.session.commit()

        return _cart_action_success(
            "Item removed from your cart."
        )

    except Exception:
        db.session.rollback()
        raise


@bp.post("/cart/checkout/<string:seller_id>")
@login_required
def cart_checkout(seller_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        flash(
            "Invalid request. Refresh and try again.",
            "error",
        )
        return redirect(url_for("marketplace.cart"))

    try:
        shopping_cart, items = services.validate_cart_for_checkout(
            user=current_user,
            seller_id=seller_id,
        )

        first_product = items[0].product
        seller = first_product.seller
        business = first_product.business

        # Confirm that every item belongs to this seller.
        if any(
            item.product.seller_id != seller_id
            for item in items
        ):
            abort(400)

        if not seller or not seller.is_active:
            raise ValueError("This seller is currently unavailable.")

        approved_business = (
            business is not None
            and business.status == "approved"
            and business.owner_id == seller.id
            and business.university_id == first_product.university_id
        )

        whatsapp_phone = None

        if approved_business:
            whatsapp_phone = normalize_whatsapp_phone(
                business.whatsapp_number
            )

        if not whatsapp_phone and seller.marketplace_phone_public:
            whatsapp_phone = normalize_whatsapp_phone(seller.phone)

        if not whatsapp_phone:
            raise ValueError(
                "This seller has no available WhatsApp contact."
            )

        seller_name = (
            business.name
            if approved_business
            else seller.display_name or "Campus seller"
        )

        message_lines = [
            f"Hello {seller_name},",
            "",
            "I'd like to order these items through Campus OS:",
            "",
        ]

        total = 0

        for item in items:
            product = item.product
            line_total = product.price * item.quantity
            total += line_total

            message_lines.extend(
                [
                    product.title,
                    f"Quantity: {item.quantity}",
                    f"Unit price: NGN {product.price:,.2f}",
                    f"Subtotal: NGN {line_total:,.2f}",
                    "",
                ]
            )

        message_lines.extend(
            [
                f"Total: NGN {total:,.2f}",
                "",
                "Please confirm availability and pickup details.",
                "This is an order enquiry. No payment has been made.",
            ]
        )

        message = "\n".join(message_lines)

        whatsapp_url = (
            f"https://wa.me/{whatsapp_phone}"
            f"?text={quote(message, safe='')}"
        )

        # Do not clear the cart. Opening WhatsApp does not mean
        # that the seller accepted or completed the order.
        return redirect(whatsapp_url)

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("marketplace.cart"))

    except Exception:
        db.session.rollback()
        raise

# ---------------------------------------------------------------------
# Marketplace homepage
# ---------------------------------------------------------------------

@bp.get("/")
@login_required
def index():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    campuses = _prepare_form(ProductForm())

    filters = {
        "category": request.args.get("category", ""),
        "search": request.args.get("q", ""),
        "campus_id": request.args.get("campus_id", ""),
        "min_price": request.args.get("min_price", ""),
        "max_price": request.args.get("max_price", ""),
        "sort": request.args.get("sort", "newest"),
    }

    products = services.list_products(
        user=current_user,
        category=filters["category"],
        search=filters["search"],
        campus_id=filters["campus_id"],
        min_price=filters["min_price"],
        max_price=filters["max_price"],
        sort=filters["sort"],
    )

    saved_product_ids = services.get_saved_product_ids(
        user=current_user
    )

    owned_business = _get_owned_business()

    return render_template(
        "pages/marketplace/index.html",
        products=products,
        categories=CATEGORIES,
        campuses=campuses,
        selected_category=filters["category"],
        search_query=filters["search"],
        selected_campus=filters["campus_id"],
        min_price=filters["min_price"],
        max_price=filters["max_price"],
        selected_sort=filters["sort"],
        image_url=storage.public_url,
        saved_product_ids=saved_product_ids,
        action_form=ProductActionForm(),
        owned_business=owned_business,
    )


# ---------------------------------------------------------------------
# Business profile registration and dashboard
# ---------------------------------------------------------------------

@bp.route("/business", methods=["GET", "POST"])
@login_required
def business_profile():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    business = _get_owned_business()

    # Existing sellers use the business dashboard.
    if business:
        if request.method == "POST":
            return redirect(
                url_for("marketplace.business_edit")
            )

        products = (
            services.list_seller_products(user=current_user)
            if business.status == "approved"
            else []
        )

        return render_template(
            "pages/marketplace/business_dashboard.html",
            business=business,
            products=products,
            logo_form=FlaskForm(),
            delete_form=ProductDeleteForm(),
            action_form=ProductActionForm(),
            restock_form=ProductRestockForm(),
            unarchive_form=ProductActionForm(),
            image_url=storage.public_url,
        )

    # New business registration.
    form = BusinessProfileForm()

    _business_form_campuses(
        form,
        current_user.profile.university_id,
    )

    if form.validate_on_submit():
        business = BusinessProfile(
            owner_id=current_user.id,
            university_id=current_user.profile.university_id,
            status="pending",
            submitted_at=datetime.now(timezone.utc),
            name=form.name.data.strip(),
            category=form.category.data,
            phone_number=form.phone_number.data.strip(),
            whatsapp_number=(
                form.whatsapp_number.data.strip()
                if form.whatsapp_number.data
                else None
            ),
            description=form.description.data.strip() or None,
            location=form.location.data.strip() or None,
            campus_id=form.campus_id.data or None,
        )

        try:
            db.session.add(business)
            db.session.commit()

            flash(
                "Your business profile has been submitted for review.",
                "success",
            )

            return redirect(
                url_for("marketplace.business_profile")
            )

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Failed to create marketplace business profile"
            )

            flash(
                "We couldn't save your business profile. Please try again.",
                "danger",
            )

    return render_template(
        "pages/marketplace/business_form.html",
        form=form,
        business=None,
    )


# ---------------------------------------------------------------------
# Business profile editing
# ---------------------------------------------------------------------

@bp.route("/business/edit", methods=["GET", "POST"])
@login_required
def business_edit():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    business = _get_owned_business()

    if business is None:
        return redirect(
            url_for("marketplace.business_profile")
        )

    # Suspended businesses are view-only.
    if business.status == "suspended":
        flash(
            "Suspended business profiles cannot be edited.",
            "error",
        )

        return redirect(
            url_for("marketplace.business_profile")
        )

    form = BusinessProfileForm()

    _business_form_campuses(
        form,
        current_user.profile.university_id,
    )

    if request.method == "GET":
        form.name.data = business.name
        form.category.data = business.category
        form.phone_number.data = business.phone_number
        form.whatsapp_number.data = business.whatsapp_number
        form.description.data = business.description
        form.location.data = business.location
        form.campus_id.data = str(business.campus_id or "")

    if form.validate_on_submit():
        submitted_campus_id = form.campus_id.data or None

        # An approved business cannot change its campus directly.
        if (
            business.status == "approved"
            and submitted_campus_id != (
                str(business.campus_id)
                if business.campus_id is not None
                else None
            )
        ):
            flash(
                "Contact an administrator if your business needs to change campus.",
                "error",
            )

            return render_template(
                "pages/marketplace/business_form.html",
                form=form,
                business=business,
            ), 400

        business.name = form.name.data.strip()
        business.category = form.category.data
        business.phone_number = form.phone_number.data.strip()

        business.whatsapp_number = (
            form.whatsapp_number.data.strip()
            if form.whatsapp_number.data
            else None
        )

        business.description = (
            form.description.data.strip() or None
        )

        business.location = (
            form.location.data.strip() or None
        )

        if business.status != "approved":
            business.campus_id = submitted_campus_id

        # Rejected applications must be reviewed again.
        if business.status == "rejected":
            business.status = "pending"
            business.submitted_at = datetime.now(timezone.utc)
            business.reviewed_by = None
            business.reviewed_at = None
            business.rejection_reason = None

        try:
            db.session.commit()

            if business.status == "pending":
                flash(
                    "Your updated business profile has been submitted for review.",
                    "success",
                )
            else:
                flash(
                    "Your business profile has been updated.",
                    "success",
                )

            return redirect(
                url_for("marketplace.business_profile")
            )

        except Exception:
            db.session.rollback()

            current_app.logger.exception(
                "Failed to update marketplace business profile"
            )

            flash(
                "We couldn't update your business profile. Please try again.",
                "danger",
            )

    return render_template(
        "pages/marketplace/business_form.html",
        form=form,
        business=business,
    )


@bp.app_context_processor
def inject_marketplace_cart_count():
    cart_count = 0

    if current_user.is_authenticated:
        cart = db.session.scalar(
            db.select(MarketplaceCart).filter_by(
                user_id=current_user.id
            )
        )

        if cart:
            cart_count = db.session.scalar(
                db.select(
                    db.func.coalesce(
                        db.func.sum(MarketplaceCartItem.quantity),
                        0,
                    )
                ).where(
                    MarketplaceCartItem.cart_id == cart.id
                )
            )

    return {"cart_count": cart_count}

# ---------------------------------------------------------------------
# Business logo upload
# ---------------------------------------------------------------------

@bp.post("/business/logo")
@login_required
def business_logo_upload():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    business = _get_owned_business()

    if business is None:
        abort(404)

    if business.status == "suspended":
        flash(
            "Suspended business profiles cannot be changed.",
            "error",
        )

        return redirect(
            url_for("marketplace.business_profile")
        )

    form = FlaskForm()

    if not form.validate_on_submit():
        abort(400)

    uploaded_file = request.files.get("logo")
    new_logo_key = None

    if not uploaded_file or not uploaded_file.filename:
        flash(
            "Choose an image for your business logo.",
            "error",
        )

        return redirect(
            url_for("marketplace.business_profile")
        )

    old_logo_key = business.logo_key

    try:
        prepared_images = storage.prepare_uploads(
            [uploaded_file]
        )

        if len(prepared_images) != 1:
            raise storage.ImageValidationError(
                "Choose exactly one business logo."
            )

        new_logo_key = storage.upload_business_logo(
            prepared_images[0],
            university_id=business.university_id,
            business_id=business.id,
        )

        business.logo_key = new_logo_key

        # Save the new reference before deleting the old image.
        db.session.commit()

    except (storage.ImageValidationError, storage.ImageStorageError) as exc:
        db.session.rollback()

        if new_logo_key:
            storage.delete_images([new_logo_key])

        flash(str(exc), "error")

        return redirect(
            url_for("marketplace.business_profile")
        )

    except Exception:
        db.session.rollback()

        if new_logo_key:
            storage.delete_images([new_logo_key])

        current_app.logger.exception(
            "Failed to update marketplace business logo"
        )

        flash(
            "We couldn't update your business logo. Please try again.",
            "error",
        )

        return redirect(
            url_for("marketplace.business_profile")
        )

    # Only remove the previous logo after a successful database commit.
    if old_logo_key:
        storage.delete_images([old_logo_key])

    flash(
        "Your business logo has been updated.",
        "success",
    )

    return redirect(
        url_for("marketplace.business_profile")
    )


# ---------------------------------------------------------------------
# Public business storefront
# ---------------------------------------------------------------------

@bp.get("/business/<string:business_id>")
@login_required
def business_storefront(business_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    business = services.get_public_business(
        business_id=business_id,
        user=current_user,
    )

    if not business:
        abort(404)

    products = services.list_business_products(
        business=business,
        user=current_user,
    )

    return render_template(
        "pages/marketplace/business_storefront.html",
        business=business,
        products=products,
        image_url=storage.public_url,
    )


# ---------------------------------------------------------------------
# Create listing
# ---------------------------------------------------------------------

@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    business = _get_owned_business()

    if not business or business.status != "approved":
        if business and business.status == "suspended":
            flash(
                "Your business account is suspended. Selling is currently unavailable.",
                "error",
            )

            return redirect(
                url_for("marketplace.index")
            )

        flash(
            "You need an approved business profile before you can sell.",
            "info",
        )

        return redirect(
            url_for("marketplace.business_profile")
        )

    form = ProductForm()
    _prepare_form(form)

    if (
        request.method == "GET"
        and current_user.profile.campus_id
    ):
        form.campus_id.data = str(
            current_user.profile.campus_id
        )

    if form.validate_on_submit():
        uploaded_keys = []

        try:
            prepared_images = storage.prepare_uploads(
                request.files.getlist("images")
            )

            product = services.create_product(
                user=current_user,
                business=business,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                price=form.price.data,
                stock_quantity=form.stock_quantity.data,
                condition=form.condition.data,
                campus_id=form.campus_id.data,
                pickup_area=form.pickup_area.data,
            )

            db.session.flush()

            uploaded_keys = storage.upload_images(
                prepared_images,
                university_id=product.university_id,
                product_id=product.id,
            )

            product.image_keys = uploaded_keys

            db.session.commit()

        except (
            ValueError,
            PermissionError,
            storage.ImageStorageError,
        ) as exc:
            db.session.rollback()
            storage.delete_images(uploaded_keys)

            flash(str(exc), "error")

        except Exception:
            db.session.rollback()
            storage.delete_images(uploaded_keys)
            raise

        else:
            flash(
                "Your listing has been published.",
                "success",
            )

            return redirect(
                url_for(
                    "marketplace.detail",
                    product_id=product.id,
                )
            )

    return render_template(
        "pages/marketplace/form.html",
        form=form,
        heading="Create a listing",
        image_url=storage.public_url,
        existing_images=[],
        max_images=storage.MAX_IMAGES,
    )


# ---------------------------------------------------------------------
# Seller listings
# ---------------------------------------------------------------------

@bp.get("/mine")
@login_required
def mine():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    products = services.list_seller_products(
        user=current_user
    )

    return render_template(
        "pages/marketplace/mine.html",
        products=products,
        delete_form=ProductDeleteForm(),
        action_form=ProductActionForm(),
        restock_form=ProductRestockForm(),
        image_url=storage.public_url,
        unarchive_form=ProductActionForm(),
    )


# ---------------------------------------------------------------------
# Listing status changes
# ---------------------------------------------------------------------

def _change_listing_status(
    product_id,
    action,
    success_message,
):
    """Apply a seller status action and commit it."""
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        abort(400)

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if (
        product is None
        or product.seller_id != current_user.id
    ):
        abort(404)

    try:
        action(
            user=current_user,
            product=product,
        )

        db.session.commit()

    except PermissionError:
        db.session.rollback()
        abort(404)

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")

        return redirect(
            url_for("marketplace.mine")
        )

    except Exception:
        db.session.rollback()
        raise

    flash(success_message, "success")

    return redirect(
        url_for("marketplace.mine")
    )


@bp.post("/<string:product_id>/pause")
@login_required
def pause(product_id):
    return _change_listing_status(
        product_id,
        services.pause_product,
        "Your listing has been paused.",
    )


@bp.post("/<string:product_id>/resume")
@login_required
def resume(product_id):
    return _change_listing_status(
        product_id,
        services.resume_product,
        "Your listing is now active.",
    )


@bp.post("/<string:product_id>/mark-sold")
@login_required
def mark_sold(product_id):
    return _change_listing_status(
        product_id,
        services.mark_product_sold,
        "Your listing has been marked as sold.",
    )


@bp.post("/<string:product_id>/archive")
@login_required
def archive(product_id):
    return _change_listing_status(
        product_id,
        services.archive_product,
        "Your listing has been archived.",
    )


@bp.post("/<string:product_id>/unarchive")
@login_required
def unarchive(product_id):
    return _change_listing_status(
        product_id,
        services.unarchive_product,
        "Your listing has been restored.",
    )


# ---------------------------------------------------------------------
# Restock listing
# ---------------------------------------------------------------------

@bp.post("/<string:product_id>/restock")
@login_required
def restock(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductRestockForm()

    if not form.validate_on_submit():
        flash(
            "Enter a valid restock quantity.",
            "error",
        )

        return redirect(
            url_for("marketplace.mine")
        )

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if (
        product is None
        or product.seller_id != current_user.id
    ):
        abort(404)

    try:
        services.restock_product(
            user=current_user,
            product=product,
            quantity=form.quantity.data,
        )

        db.session.commit()

    except PermissionError:
        db.session.rollback()
        abort(404)

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")

        return redirect(
            url_for("marketplace.mine")
        )

    except Exception:
        db.session.rollback()
        raise

    flash(
        "Your listing has been restocked and is now active.",
        "success",
    )

    return redirect(
        url_for("marketplace.mine")
    )


# ---------------------------------------------------------------------
# Delete listing
# ---------------------------------------------------------------------

@bp.post("/<string:product_id>/delete")
@login_required
def delete(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductDeleteForm()

    if not form.validate_on_submit():
        abort(400)

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if (
        product is None
        or product.seller_id != current_user.id
    ):
        abort(404)

    image_keys = list(product.image_keys or [])

    try:
        services.delete_product(
            user=current_user,
            product=product,
        )

        db.session.commit()

    except PermissionError:
        db.session.rollback()
        abort(404)

    except Exception:
        db.session.rollback()
        raise

    # Delete storage objects only after the database transaction succeeds.
    storage.delete_images(image_keys)

    flash(
        "Your listing has been permanently deleted.",
        "success",
    )

    return redirect(
        url_for("marketplace.mine")
    )


# ---------------------------------------------------------------------
# Saved listings
# ---------------------------------------------------------------------

@bp.get("/saved")
@login_required
def saved():
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    products = services.list_saved_products(
        user=current_user
    )

    return render_template(
        "pages/marketplace/saved.html",
        products=products,
        action_form=ProductActionForm(),
        image_url=storage.public_url,
    )


@bp.post("/<string:product_id>/save")
@login_required
def save(product_id):
    is_ajax = _is_ajax_request()

    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        if is_ajax:
            return jsonify(
                success=False,
                message="Invalid request. Refresh and try again.",
            ), 400

        abort(400)

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if product is None:
        if is_ajax:
            return jsonify(
                success=False,
                message="This listing is unavailable.",
            ), 404

        abort(404)

    try:
        services.save_product(
            user=current_user,
            product=product,
        )

        db.session.commit()

    except PermissionError:
        db.session.rollback()

        if is_ajax:
            return jsonify(
                success=False,
                message="This listing is unavailable.",
            ), 404

        abort(404)

    except ValueError as exc:
        db.session.rollback()

        if is_ajax:
            return jsonify(
                success=False,
                message=str(exc),
            ), 400

        flash(str(exc), "error")

        return redirect(
            url_for(
                "marketplace.detail",
                product_id=product_id,
            )
        )

    except Exception:
        db.session.rollback()
        raise

    if is_ajax:
        return jsonify(
            success=True,
            saved=True,
            message="Listing saved.",
        )

    flash("Listing saved.", "success")

    if request.form.get("source") == "index":
        return redirect(
            url_for("marketplace.index")
        )

    return redirect(
        url_for(
            "marketplace.detail",
            product_id=product_id,
        )
    )


@bp.post("/<string:product_id>/unsave")
@login_required
def unsave(product_id):
    is_ajax = _is_ajax_request()

    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    form = ProductActionForm()

    if not form.validate_on_submit():
        if is_ajax:
            return jsonify(
                success=False,
                message="Invalid request. Refresh and try again.",
            ), 400

        abort(400)

    try:
        services.unsave_product(
            user=current_user,
            product_id=product_id,
        )

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    if is_ajax:
        return jsonify(
            success=True,
            saved=False,
            message="Listing removed from your saved items.",
        )

    flash(
        "Listing removed from your saved items.",
        "success",
    )

    if request.form.get("source") == "index":
        return redirect(
            url_for("marketplace.index")
        )

    return redirect(
        url_for("marketplace.saved")
    )


# ---------------------------------------------------------------------
# Listing detail
# ---------------------------------------------------------------------

@bp.get("/<string:product_id>")
@login_required
def detail(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if product is None:
        abort(404)

    whatsapp_phone = None

    if product.seller.marketplace_phone_public:
        whatsapp_phone = normalize_whatsapp_phone(
            product.seller.phone
        )

    return render_template(
        "pages/marketplace/detail.html",
        product=product,
        whatsapp_phone=whatsapp_phone,
        delete_form=ProductDeleteForm(),
        image_url=storage.public_url,
        action_form=ProductActionForm(),
        is_saved=services.is_product_saved(
            user=current_user,
            product_id=product.id,
        ),
    )


# ---------------------------------------------------------------------
# Edit listing
# ---------------------------------------------------------------------

@bp.route("/<string:product_id>/edit", methods=["GET", "POST"])
@login_required
def edit(product_id):
    redirect_response = _require_marketplace_student()

    if redirect_response:
        return redirect_response

    product = services.get_product_for_university(
        product_id=product_id,
        user=current_user,
    )

    if (
        product is None
        or product.seller_id != current_user.id
    ):
        abort(404)

    form = ProductForm(obj=product)
    _prepare_form(form)

    if form.validate_on_submit():
        existing_keys = list(product.image_keys or [])
        remove_keys = request.form.getlist("remove_images")

        # Only allow removal of keys already attached to this listing.
        if not set(remove_keys).issubset(set(existing_keys)):
            abort(400)

        remaining_keys = [
            key for key in existing_keys
            if key not in remove_keys
        ]

        uploaded_keys = []

        try:
            prepared_images = storage.prepare_uploads(
                request.files.getlist("images")
            )

            if (
                len(remaining_keys) + len(prepared_images)
                > storage.MAX_IMAGES
            ):
                raise storage.ImageValidationError(
                    f"A listing can have a maximum of "
                    f"{storage.MAX_IMAGES} photos."
                )

            services.update_product(
                user=current_user,
                product=product,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                price=form.price.data,
                stock_quantity=form.stock_quantity.data,
                condition=form.condition.data,
                campus_id=form.campus_id.data,
                pickup_area=form.pickup_area.data,
            )

            uploaded_keys = storage.upload_images(
                prepared_images,
                university_id=product.university_id,
                product_id=product.id,
            )

            product.image_keys = (
                remaining_keys + uploaded_keys
            )

            db.session.commit()

        except (
            ValueError,
            storage.ImageStorageError,
        ) as exc:
            db.session.rollback()
            storage.delete_images(uploaded_keys)

            flash(str(exc), "error")

        except PermissionError:
            db.session.rollback()
            storage.delete_images(uploaded_keys)
            abort(403)

        except Exception:
            db.session.rollback()
            storage.delete_images(uploaded_keys)
            raise

        else:
            # Delete removed photos only after the DB update succeeds.
            storage.delete_images(remove_keys)

            flash(
                "Your listing has been updated.",
                "success",
            )

            return redirect(
                url_for(
                    "marketplace.detail",
                    product_id=product.id,
                )
            )

    return render_template(
        "pages/marketplace/form.html",
        form=form,
        heading="Edit listing",
        image_url=storage.public_url,
        existing_images=list(product.image_keys or []),
        max_images=storage.MAX_IMAGES,
    )
