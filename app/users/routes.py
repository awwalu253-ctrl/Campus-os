from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
)
from flask_login import login_required, current_user

from app.extensions import db
from app.models import (
    User,
    University,
    Campus,
    Faculty,
    Department,
    Programme,
    Level,
)
from app.users.forms import ProfileForm

bp = Blueprint("users", __name__, url_prefix="/me")


def _academic_options_are_valid(data, profile):
    """Validate that every selected academic record belongs to its parent."""

    university_id = (data.get("university_id") or "").strip()
    campus_id = (data.get("campus_id") or "").strip()
    faculty_id = (data.get("faculty_id") or "").strip()
    department_id = (data.get("department_id") or "").strip()
    programme_id = (data.get("programme_id") or "").strip()
    level_id = (data.get("level_id") or "").strip()

    if not university_id:
        return None, "Please select your university."

    university = db.session.get(University, university_id)
    if not university:
        return None, "The selected university is invalid."

    if not university.is_active and university.id != profile.university_id:
        return None, "That university is currently unavailable."

    campus = None
    faculty = None
    department = None
    programme = None
    level = None

    if campus_id:
        campus = db.session.get(Campus, campus_id)
        if not campus or campus.university_id != university.id:
            return None, "The selected campus does not belong to that university."

    if faculty_id:
        if not campus:
            return None, "Select a campus before selecting a faculty."

        faculty = db.session.get(Faculty, faculty_id)
        if not faculty or faculty.campus_id != campus.id:
            return None, "The selected faculty does not belong to that campus."

    if department_id:
        if not faculty:
            return None, "Select a faculty before selecting a department."

        department = db.session.get(Department, department_id)
        if not department or department.faculty_id != faculty.id:
            return None, "The selected department does not belong to that faculty."

    if programme_id:
        if not department:
            return None, "Select a department before selecting a programme."

        programme = db.session.get(Programme, programme_id)
        if not programme or programme.department_id != department.id:
            return None, "The selected programme does not belong to that department."

    if level_id:
        if not programme:
            return None, "Select a programme before selecting a level."

        level = db.session.get(Level, level_id)
        if not level or level.programme_id != programme.id:
            return None, "The selected level does not belong to that programme."

    return {
        "university_id": university.id,
        "campus_id": campus.id if campus else None,
        "faculty_id": faculty.id if faculty else None,
        "department_id": department.id if department else None,
        "programme_id": programme.id if programme else None,
        "level_id": level.id if level else None,
    }, None


@bp.get("/profile")
@login_required
def profile():
    """Display the current user's personal, academic and account details."""

    profile = current_user.profile

    academic_details = []
    university = None
    campus = None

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

            value = record.name if record else (
                "—" if label == "Campus" else "Not provided"
            )

            if label == "University" and record and record.state:
                value = f"{record.name} · {record.state}"

            academic_details.append({
                "label": label,
                "value": value,
            })

        university = (
            db.session.get(University, profile.university_id)
            if profile.university_id else None
        )
        campus = (
            db.session.get(Campus, profile.campus_id)
            if profile.campus_id else None
        )

    return render_template(
        "pages/users/profile.html",
        academic_details=academic_details,
        university=university,
        campus=campus,
        email_verified=bool(current_user.email_verified_at),
    )

def _get_profile_universities(profile):
    universities = (
        University.query
        .filter_by(is_active=True)
        .order_by(University.name)
        .all()
    )

    if profile and profile.university_id:
        current = db.session.get(University, profile.university_id)

        if current and all(item.id != current.id for item in universities):
            universities.append(current)

    return universities
@bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    profile = current_user.profile

    if not profile and request.method == "GET":
        flash("Complete your academic setup to edit your academic details.", "info")
        return redirect(url_for("universities.onboarding"))

    form = ProfileForm(obj=current_user)

    if request.method == "GET":
        form.matric_no.data = profile.matric_no or ""
        form.marketplace_business_name.data = (
            profile.marketplace_business_name or ""
        )

    if form.validate_on_submit():
        phone = (form.phone.data or "").strip() or None

        if phone:
            duplicate_phone = User.query.filter(
                User.phone == phone,
                User.id != current_user.id,
            ).first()

            if duplicate_phone:
                form.phone.errors.append(
                    "This phone number is already associated with another account."
                )
                return render_template(
                    "pages/users/edit_profile.html",
                    form=form,
                    profile=profile,
                    universities=University.query.filter_by(
                        is_active=True
                    ).order_by(University.name).all(),
                )

        # Account-level settings can be edited without a StudentProfile.
        current_user.display_name = form.display_name.data.strip()
        current_user.phone = phone
        current_user.marketplace_phone_public = bool(
            form.marketplace_phone_public.data
        )

        if profile is None:
            db.session.commit()
            flash("Profile updated successfully.", "success")
            return redirect(url_for("users.profile"))

        academic_data, error = _academic_options_are_valid(
            request.form,
            profile,
        )

        if error:
            flash(error, "error")
            return render_template(
                "pages/users/edit_profile.html",
                form=form,
                profile=profile,
                universities=University.query.filter_by(
                    is_active=True
                ).order_by(University.name).all(),
            )

        current_user.display_name = form.display_name.data.strip()
        current_user.phone = phone
        current_user.marketplace_phone_public = bool(
            form.marketplace_phone_public.data
        )

        profile.matric_no = (form.matric_no.data or "").strip() or None
        profile.marketplace_business_name = (
            (form.marketplace_business_name.data or "").strip() or None
        )

        for field, value in academic_data.items():
            setattr(profile, field, value)

        db.session.commit()
        flash("Your profile has been updated.", "success")
        return redirect(url_for("users.profile"))

    universities = University.query.filter_by(
        is_active=True
    ).order_by(University.name).all()

    return render_template(
        "pages/users/edit_profile.html",
        form=form,
        profile=profile,
        universities=universities,
    )


# Academic dropdown data endpoints.
# These are authenticated because they are used by the profile editor.

@bp.get("/profile/options/campuses/<university_id>")
@login_required
def profile_campuses(university_id):
    rows = (
        Campus.query
        .filter_by(university_id=university_id)
        .order_by(Campus.name)
        .all()
    )
    return jsonify([{"id": row.id, "name": row.name} for row in rows])


@bp.get("/profile/options/faculties/<campus_id>")
@login_required
def profile_faculties(campus_id):
    rows = (
        Faculty.query
        .filter_by(campus_id=campus_id)
        .order_by(Faculty.name)
        .all()
    )
    return jsonify([{"id": row.id, "name": row.name} for row in rows])


@bp.get("/profile/options/departments/<faculty_id>")
@login_required
def profile_departments(faculty_id):
    rows = (
        Department.query
        .filter_by(faculty_id=faculty_id)
        .order_by(Department.name)
        .all()
    )
    return jsonify([{"id": row.id, "name": row.name} for row in rows])


@bp.get("/profile/options/programmes/<department_id>")
@login_required
def profile_programmes(department_id):
    rows = (
        Programme.query
        .filter_by(department_id=department_id)
        .order_by(Programme.name)
        .all()
    )
    return jsonify([{"id": row.id, "name": row.name} for row in rows])


@bp.get("/profile/options/levels/<programme_id>")
@login_required
def profile_levels(programme_id):
    rows = (
        Level.query
        .filter_by(programme_id=programme_id)
        .order_by(Level.rank)
        .all()
    )
    return jsonify([{"id": row.id, "name": row.name} for row in rows])