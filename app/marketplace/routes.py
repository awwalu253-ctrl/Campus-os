"""Student Marketplace pages."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.marketplace.forms import ProductForm
from app.marketplace import services
from app.marketplace.contacts import normalize_whatsapp_phone

bp = Blueprint("marketplace", __name__, url_prefix="/marketplace")


def _require_marketplace_student():
    if not current_user.is_active or current_user.role != "student":
        abort(403)

    profile = current_user.profile
    if not profile or not profile.university_id:
        return redirect(url_for("universities.onboarding"))

    return None


@bp.get("/")
@login_required
def index():
    redirect_response = _require_marketplace_student()
    if redirect_response:
        return redirect_response

    products = services.list_products(
        user=current_user,
        category=request.args.get("category", ""),
        search=request.args.get("q", ""),
    )
    from app.marketplace.categories import CATEGORIES

    return render_template(
        "pages/marketplace/index.html",
        products=products,
        categories=CATEGORIES,
        selected_category=request.args.get("category", ""),
        search_query=request.args.get("q", ""),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    redirect_response = _require_marketplace_student()
    if redirect_response:
        return redirect_response

    form = ProductForm()
    if form.validate_on_submit():
        try:
            product = services.create_product(
                user=current_user,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                price=form.price.data,
                stock_quantity=form.stock_quantity.data,
            )
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        except Exception:
            db.session.rollback()
            raise
        else:
            flash("Your listing has been published.", "success")
            return redirect(url_for("marketplace.detail", product_id=product.id))

    return render_template("pages/marketplace/form.html", form=form, heading="Create a listing")


@bp.get("/mine")
@login_required
def mine():
    redirect_response = _require_marketplace_student()
    if redirect_response:
        return redirect_response

    products = services.list_seller_products(user=current_user)
    return render_template("pages/marketplace/mine.html", products=products)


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
        whatsapp_phone = normalize_whatsapp_phone(product.seller.phone)

    return render_template(
        "pages/marketplace/detail.html",
        product=product,
        whatsapp_phone=whatsapp_phone,
    )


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
    if product is None or product.seller_id != current_user.id:
        abort(404)

    form = ProductForm(obj=product)
    if form.validate_on_submit():
        try:
            services.update_product(
                user=current_user,
                product=product,
                title=form.title.data,
                description=form.description.data,
                category=form.category.data,
                price=form.price.data,
                stock_quantity=form.stock_quantity.data,
            )
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")
        except PermissionError:
            db.session.rollback()
            abort(403)
        except Exception:
            db.session.rollback()
            raise
        else:
            flash("Your listing has been updated.", "success")
            return redirect(url_for("marketplace.detail", product_id=product.id))

    return render_template("pages/marketplace/form.html", form=form, heading="Edit listing")
