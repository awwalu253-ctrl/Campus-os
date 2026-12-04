"""Routes for the Campus Services feature."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.services import services
from app.services.categories import CATEGORIES
from app.services.forms import (
    ProviderForm,
    ServiceListingForm,
    ServiceRequestForm,
    ServiceReviewForm,
)
from app.services.models import (
    ServiceProvider,
    ServiceListing,
    ServiceRequest,
)

bp = Blueprint("services", __name__, url_prefix="/services")


@bp.before_request
@login_required
def require_services_student():
    """Restrict Services to active students with a university."""
    if not current_user.is_active or current_user.role != "student":
        abort(403)

    if not current_user.profile or not current_user.profile.university_id:
        flash("Complete your university profile to use Campus Services.", "info")
        return redirect(url_for("universities.onboarding"))


def _university_id():
    return current_user.profile.university_id


def _get_provider():
    return services.get_provider_for_user(user=current_user)


def _commit_or_rollback():
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def _handle_service_error(exc):
    db.session.rollback()
    if isinstance(exc, PermissionError):
        abort(403)
    flash(str(exc), "error")


def _parse_preferred_at(value):
    value = (value or "").strip()
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Enter a valid preferred date and time.") from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Africa/Lagos"))

    return parsed


@bp.get("/")
def index():
    category = request.args.get("category", "").strip() or None
    search = request.args.get("q", "").strip() or None

    listings = services.list_listings(
        user=current_user,
        category=category,
        search=search,
    )

    return render_template(
        "pages/services/index.html",
        listings=listings,
        categories=CATEGORIES,
        selected_category=category,
        search_query=search or "",
        provider=_get_provider(),
    )


@bp.route("/provider/register", methods=["GET", "POST"])
def register_provider():
    if _get_provider():
        return redirect(url_for("services.manage_provider"))

    form = ProviderForm()
    if form.validate_on_submit():
        try:
            services.register_provider(
                user=current_user,
                business_name=form.business_name.data,
                description=form.description.data,
                contact_phone=form.contact_phone.data,
            )
            _commit_or_rollback()
            flash("Your service provider profile has been created.", "success")
            return redirect(url_for("services.manage_provider"))
        except (ValueError, PermissionError) as exc:
            _handle_service_error(exc)

    return render_template("pages/services/provider_form.html", form=form)


@bp.route("/provider/manage", methods=["GET"])
def manage_provider():
    provider = _get_provider()
    if not provider:
        return redirect(url_for("services.register_provider"))

    listings = services.list_provider_listings(user=current_user)

    incoming_requests = db.session.scalars(
        select(ServiceRequest)
        .where(
            ServiceRequest.provider_id == provider.id,
            ServiceRequest.university_id == _university_id(),
        )
        .order_by(ServiceRequest.created_at.desc())
    ).all()

    return render_template(
        "pages/services/provider_manage.html",
        provider=provider,
        listings=listings,
        incoming_requests=incoming_requests,
    )


@bp.route("/provider/edit", methods=["GET", "POST"])
def edit_provider():
    provider = _get_provider()
    if not provider:
        return redirect(url_for("services.register_provider"))

    form = ProviderForm(obj=provider)
    if form.validate_on_submit():
        try:
            services.update_provider(
                user=current_user,
                provider=provider,
                business_name=form.business_name.data,
                description=form.description.data,
                contact_phone=form.contact_phone.data,
            )
            _commit_or_rollback()
            flash("Provider profile updated.", "success")
            return redirect(url_for("services.manage_provider"))
        except (ValueError, PermissionError) as exc:
            _handle_service_error(exc)

    return render_template("pages/services/provider_form.html", form=form)


@bp.route("/provider/listings/new", methods=["GET", "POST"])
def create_listing():
    if not _get_provider():
        flash("Create a provider profile before publishing a service.", "info")
        return redirect(url_for("services.register_provider"))

    form = ServiceListingForm()
    if form.validate_on_submit():
        try:
            services.create_listing(
                user=current_user,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                pricing_type=form.pricing_type.data,
                price=form.price.data,
            )
            _commit_or_rollback()
            flash("Your service has been published.", "success")
            return redirect(url_for("services.manage_provider"))
        except (ValueError, PermissionError) as exc:
            _handle_service_error(exc)

    return render_template(
        "pages/services/listing_form.html",
        form=form,
        page_title="Publish a service",
    )


@bp.route("/provider/listings/<listing_id>/edit", methods=["GET", "POST"])
def edit_listing(listing_id):
    provider = _get_provider()
    if not provider:
        abort(403)

    listing = db.session.scalar(
        select(ServiceListing).where(
            ServiceListing.id == listing_id,
            ServiceListing.provider_id == provider.id,
            ServiceListing.university_id == _university_id(),
        )
    )
    if not listing:
        abort(404)

    form = ServiceListingForm(obj=listing)
    if form.validate_on_submit():
        try:
            services.update_listing(
                user=current_user,
                listing=listing,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                pricing_type=form.pricing_type.data,
                price=form.price.data,
            )
            _commit_or_rollback()
            flash("Service listing updated.", "success")
            return redirect(url_for("services.manage_provider"))
        except (ValueError, PermissionError) as exc:
            _handle_service_error(exc)

    return render_template(
        "pages/services/listing_form.html",
        form=form,
        page_title="Edit service",
    )


@bp.post("/provider/listings/<listing_id>/status")
def update_listing_status(listing_id):
    provider = _get_provider()
    if not provider:
        abort(403)

    listing = db.session.scalar(
        select(ServiceListing).where(
            ServiceListing.id == listing_id,
            ServiceListing.provider_id == provider.id,
            ServiceListing.university_id == _university_id(),
        )
    )
    if not listing:
        abort(404)

    try:
        services.set_listing_status(
            user=current_user,
            listing=listing,
            status=request.form.get("status", ""),
        )
        _commit_or_rollback()
        flash("Listing status updated.", "success")
    except (ValueError, PermissionError) as exc:
        _handle_service_error(exc)

    return redirect(url_for("services.manage_provider"))


@bp.get("/provider/requests")
def provider_requests():
    provider = _get_provider()
    if not provider:
        return redirect(url_for("services.register_provider"))

    requests_received = db.session.scalars(
        select(ServiceRequest)
        .where(
            ServiceRequest.provider_id == provider.id,
            ServiceRequest.university_id == _university_id(),
        )
        .order_by(ServiceRequest.created_at.desc())
    ).all()

    return render_template(
        "pages/services/requests.html",
        requests_list=requests_received,
        page_title="Requests received",
        request_mode="received",
    )


@bp.get("/requests")
def customer_requests():
    requests_sent = db.session.scalars(
        select(ServiceRequest)
        .where(
            ServiceRequest.customer_id == current_user.id,
            ServiceRequest.university_id == _university_id(),
        )
        .order_by(ServiceRequest.created_at.desc())
    ).all()

    return render_template(
        "pages/services/requests.html",
        requests_list=requests_sent,
        page_title="My service requests",
        request_mode="sent",
    )


@bp.get("/requests/<request_id>")
def request_detail(request_id):
    service_request = services.get_request_for_user(
        request_id=request_id,
        user=current_user,
    )
    if not service_request:
        abort(404)

    review_form = ServiceReviewForm()
    return render_template(
        "pages/services/request_detail.html",
        service_request=service_request,
        review_form=review_form,
    )


@bp.post("/requests/<request_id>/status")
def update_request_status(request_id):
    service_request = services.get_request_for_user(
        request_id=request_id,
        user=current_user,
    )
    if not service_request:
        abort(404)

    raw_price = request.form.get("quoted_price", "").strip()
    quoted_price = None

    if raw_price:
        try:
            quoted_price = Decimal(raw_price)
        except (InvalidOperation, ValueError):
            flash("Enter a valid quote amount.", "error")
            return redirect(
                url_for("services.request_detail", request_id=request_id)
            )

    try:
        services.update_request_status(
            user=current_user,
            service_request=service_request,
            status=request.form.get("status", ""),
            quoted_price=quoted_price,
        )
        _commit_or_rollback()
        flash("Request status updated.", "success")
    except (ValueError, PermissionError) as exc:
        _handle_service_error(exc)

    return redirect(url_for("services.request_detail", request_id=request_id))


@bp.post("/requests/<request_id>/review")
def create_review(request_id):
    service_request = services.get_request_for_user(
        request_id=request_id,
        user=current_user,
    )
    if not service_request:
        abort(404)

    form = ServiceReviewForm()
    if form.validate_on_submit():
        try:
            services.create_review(
                user=current_user,
                service_request=service_request,
                rating=form.rating.data,
                comment=form.comment.data,
            )
            _commit_or_rollback()
            flash("Your review has been submitted.", "success")
        except (ValueError, PermissionError) as exc:
            _handle_service_error(exc)
    else:
        flash("Please check your review and try again.", "error")

    return redirect(url_for("services.request_detail", request_id=request_id))


@bp.route("/listing/<listing_id>", methods=["GET", "POST"])
def listing_detail(listing_id):
    listing = services.get_listing_for_university(
        listing_id=listing_id,
        user=current_user,
    )
    if not listing:
        abort(404)

    provider = listing.provider
    is_owner = provider.user_id == current_user.id
    is_public = (
        provider.status == "active"
        and listing.status == "active"
        and listing.is_available
    )

    if not is_public and not is_owner:
        abort(404)

    form = ServiceRequestForm()

    if request.method == "POST":
        if is_owner:
            abort(403)

        if not is_public:
            abort(404)

        if form.validate_on_submit():
            try:
                preferred_at = _parse_preferred_at(form.preferred_at.data)

                services.create_request(
                    user=current_user,
                    listing=listing,
                    request_details=form.request_details.data,
                    preferred_at=preferred_at,
                )
                _commit_or_rollback()
                flash("Your service request has been sent.", "success")
                return redirect(url_for("services.customer_requests"))
            except (ValueError, PermissionError) as exc:
                _handle_service_error(exc)

    return render_template(
        "pages/services/listing_detail.html",
        listing=listing,
        provider=provider,
        is_owner=is_owner,
        request_form=form,
    )


@bp.get("/provider/<provider_id>")
def provider_detail(provider_id):
    provider = db.session.scalar(
        select(ServiceProvider).where(
            ServiceProvider.id == provider_id,
            ServiceProvider.university_id == _university_id(),
            ServiceProvider.status == "active",
        )
    )
    if not provider:
        abort(404)

    listings = db.session.scalars(
        select(ServiceListing)
        .where(
            ServiceListing.provider_id == provider.id,
            ServiceListing.university_id == _university_id(),
            ServiceListing.status == "active",
            ServiceListing.is_available.is_(True),
        )
        .order_by(ServiceListing.created_at.desc())
    ).all()

    rating = services.get_provider_rating(
        provider_id=provider.id,
        user=current_user,
    )
    reviews = services.list_provider_reviews(
        provider_id=provider.id,
        user=current_user,
    )

    return render_template(
        "pages/services/provider_detail.html",
        provider=provider,
        listings=listings,
        average_rating=rating["average"],
        review_count=rating["count"],
        reviews=reviews,
    )
