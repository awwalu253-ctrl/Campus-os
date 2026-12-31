
"""Admin routes for marketplace business profile review."""

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.core.permissions import Perm, requires
from app.extensions import db
from app.marketplace import admin_services


admin_bp = Blueprint(
    "marketplace_admin",
    __name__,
    url_prefix="/admin/marketplace/businesses",
)


@admin_bp.get("/")
@login_required
@requires(Perm.ADMIN_REVIEW_BUSINESSES)
def review_queue():
    campus_id = request.args.get("campus_id") or None

    try:
        businesses = admin_services.review_queue(
            current_user,
            campus_id=campus_id,
        )
    except PermissionError:
        abort(404)

    return render_template(
        "pages/admin/marketplace_businesses_review.html",
        businesses=businesses,
        campus_id=campus_id,
    )


@admin_bp.get("/<business_id>")
@login_required
@requires(Perm.ADMIN_REVIEW_BUSINESSES)
def detail(business_id):
    try:
        business = admin_services.get_business_for_review(
            business_id=business_id,
            reviewer=current_user,
        )
    except PermissionError:
        abort(404)

    if business is None:
        abort(404)

    return render_template(
        "pages/admin/marketplace_business_review_detail.html",
        business=business,
    )



@admin_bp.post("/<business_id>/approve")
@login_required
@requires(Perm.ADMIN_REVIEW_BUSINESSES)
def approve(business_id):
    try:
        business = admin_services.get_business_for_review(
            business_id=business_id,
            reviewer=current_user,
        )
    except PermissionError:
        abort(404)

    if business is None:
        abort(404)

    try:
        admin_services.approve_business(
            business=business,
            reviewer=current_user,
        )
        db.session.commit()

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("marketplace_admin.review_queue"))
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Marketplace business approval failed."
        )
        flash("Could not approve this business. Please try again.", "error")
        return redirect(url_for("marketplace_admin.review_queue"))

    flash("Business profile approved.", "success")
    return redirect(url_for("marketplace_admin.review_queue"))


@admin_bp.post("/<business_id>/reject")
@login_required
@requires(Perm.ADMIN_REVIEW_BUSINESSES)
def reject(business_id):
    try:
        business = admin_services.get_business_for_review(
            business_id=business_id,
            reviewer=current_user,
        )
    except PermissionError:
        abort(404)

    if business is None:
        abort(404)

    reason = request.form.get("reason", "")

    try:
        admin_services.reject_business(
            business=business,
            reviewer=current_user,
            reason=reason,
        )
        db.session.commit()

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(
            url_for(
                "marketplace_admin.detail",
                business_id=business_id,
            )
        )
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Marketplace business rejection failed."
        )
        flash("Could not reject this business. Please try again.", "error")
        return redirect(
            url_for(
                "marketplace_admin.detail",
                business_id=business_id,
            )
        )

    flash("Business profile rejected.", "success")
    return redirect(url_for("marketplace_admin.review_queue"))
