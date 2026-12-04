from flask import Blueprint, render_template, redirect, url_for, flash
from flask_login import login_required, current_user

from app.extensions import db
from app.users.forms import ProfileForm

bp = Blueprint("users", __name__, url_prefix="/me")



@bp.get("/profile")
@login_required
def profile():
    """Display personal and academic profile information."""
    from app.models import (
        University, Campus, Faculty, Department, Programme, Level,
    )

    profile = current_user.profile

    academic_details = []

    if profile:
        academic_models = [
            ("University", University, "university_id"),
            ("Campus", Campus, "campus_id"),
            ("Faculty", Faculty, "faculty_id"),
            ("Department", Department, "department_id"),
            ("Programme", Programme, "programme_id"),
            ("Level", Level, "level_id"),
        ]

        for label, model, field in academic_models:
            record_id = getattr(profile, field, None)
            record = db.session.get(model, record_id) if record_id else None

            value = record.name if record else "Not provided"

            if label == "University" and record and record.state:
                value = f"{value} · {record.state}"

            academic_details.append({
                "label": label,
                "value": value,
            })

    return render_template(
        "pages/users/profile.html",
        academic_details=academic_details,
        email_verified=bool(current_user.email_verified_at),
    )



@bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    form = ProfileForm(obj=current_user)
    if form.validate_on_submit():
        current_user.display_name = form.display_name.data.strip()
        current_user.phone = form.phone.data or None
        current_user.marketplace_phone_public = bool(
            form.marketplace_phone_public.data
        )

        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("users.profile"))

    return render_template("pages/users/edit_profile.html", form=form)