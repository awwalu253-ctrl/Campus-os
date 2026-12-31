from flask import Blueprint, render_template, redirect, url_for, request, jsonify, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.models import (
    University, Campus, Faculty, Department, Programme, Level, StudentProfile,
)

bp = Blueprint("universities", __name__, url_prefix="/onboarding")

ADMIN_ROLES = ("platform_admin", "campus_admin", "moderator")


def _kick_admins_to_dashboard():
    if current_user.is_authenticated and current_user.role in (
        "platform_admin", "campus_admin", "moderator"
    ):
        return redirect(url_for("admin.dashboard"))
    return None


# ── Step 1: University ────────────────────────────────────
@bp.get("/")
@login_required
def onboarding():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick
    if current_user.has_onboarded:
        return redirect(url_for("web.home"))
    universities = University.query.filter_by(is_active=True).order_by(University.name).all()
    return render_template("pages/onboarding/step1_university.html", universities=universities)


@bp.post("/university")
@login_required
def choose_university():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick
    uni_id = request.form.get("university_id")
    uni = University.query.get_or_404(uni_id)
    profile = current_user.profile or StudentProfile(
        user_id=current_user.id, university_id=uni.id
    )
    profile.university_id = uni.id
    if not current_user.profile:
        db.session.add(profile)
    db.session.commit()
    return redirect(url_for("universities.choose_campus"))


# ── Step 2: Campus ────────────────────────────────────────
@bp.get("/campus")
@login_required
def choose_campus():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick
    profile = current_user.profile
    if not profile:
        return redirect(url_for("universities.onboarding"))
    campuses = (Campus.query
                .filter_by(university_id=profile.university_id)
                .order_by(Campus.name).all())
    return render_template("pages/onboarding/step2_campus.html", campuses=campuses)


@bp.post("/campus")
@login_required
def set_campus():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile
    if not profile:
        return redirect(url_for("universities.onboarding"))

    campus = db.session.get(Campus, request.form.get("campus_id"))
    if not campus or campus.university_id != profile.university_id:
        abort(400, description="Invalid campus selection.")

    profile.campus_id = campus.id
    profile.faculty_id = None
    profile.department_id = None
    profile.programme_id = None
    profile.level_id = None

    db.session.commit()
    return redirect(url_for("universities.choose_faculty"))

# ── Step 3: Faculty ───────────────────────────────────────
@bp.get("/faculty")
@login_required
def choose_faculty():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick
    profile = current_user.profile
    faculties = (Faculty.query
                 .filter_by(campus_id=profile.campus_id)
                 .order_by(Faculty.name).all())
    return render_template("pages/onboarding/step3_faculty.html", faculties=faculties)


@bp.post("/faculty")
@login_required
def set_faculty():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile
    if not profile or not profile.campus_id:
        return redirect(url_for("universities.choose_campus"))

    faculty = db.session.get(Faculty, request.form.get("faculty_id"))
    if not faculty or faculty.campus_id != profile.campus_id:
        abort(400, description="Invalid faculty selection.")

    profile.faculty_id = faculty.id
    profile.department_id = None
    profile.programme_id = None
    profile.level_id = None

    db.session.commit()
    return redirect(url_for("universities.choose_department"))


# ── Step 4: Department ────────────────────────────────────
@bp.get("/department")
@login_required
def choose_department():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick
    profile = current_user.profile
    depts = (Department.query
             .filter_by(faculty_id=profile.faculty_id)
             .order_by(Department.name).all())
    return render_template("pages/onboarding/step4_department.html", departments=depts)


@bp.post("/department")
@login_required
def set_department():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile
    if not profile or not profile.faculty_id:
        return redirect(url_for("universities.choose_faculty"))

    department = db.session.get(
        Department, request.form.get("department_id")
    )
    if not department or department.faculty_id != profile.faculty_id:
        abort(400, description="Invalid department selection.")

    profile.department_id = department.id
    profile.programme_id = None
    profile.level_id = None

    db.session.commit()
    return redirect(url_for("universities.choose_programme"))


# ── Step 5: Programme ─────────────────────────────────────
@bp.get("/programme")
@login_required
def choose_programme():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile

    progs = (
        Programme.query
        .filter_by(department_id=profile.department_id)
        .order_by(Programme.name)
        .all()
    ) if profile.department_id else []

    return render_template(
        "pages/onboarding/step5_programme.html",
        programmes=progs,
    )


@bp.post("/programme")
@login_required
def set_programme():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile
    if not profile or not profile.department_id:
        return redirect(url_for("universities.choose_department"))

    programme_id = (request.form.get("programme_id") or "").strip()

    if not programme_id:
        profile.programme_id = None
        profile.level_id = None
        db.session.commit()
        return redirect(url_for("universities.choose_level"))

    programme = db.session.get(Programme, programme_id)
    if not programme or programme.department_id != profile.department_id:
        abort(400, description="Invalid programme selection.")

    profile.programme_id = programme.id
    profile.level_id = None

    db.session.commit()
    return redirect(url_for("universities.choose_level"))

# ── Step 6: Level ─────────────────────────────────────────
@bp.get("/level")
@login_required
def choose_level():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile

    levels = (
        Level.query
        .filter_by(programme_id=profile.programme_id)
        .order_by(Level.rank)
        .all()
    ) if profile.programme_id else []

    return render_template(
        "pages/onboarding/step6_level.html",
        levels=levels,
    )


@bp.post("/level")
@login_required
def set_level():
    kick = _kick_admins_to_dashboard()
    if kick:
        return kick

    profile = current_user.profile
    if not profile:
        return redirect(url_for("universities.onboarding"))

    level_id = (request.form.get("level_id") or "").strip()

    if level_id:
        if not profile.programme_id:
            abort(400, description="Select a programme before selecting a level.")

        level = db.session.get(Level, level_id)

        if not level:
            abort(404, description="Level not found.")

        if level.programme_id != profile.programme_id:
            abort(400, description="Invalid level selection.")

        profile.level_id = level.id

    db.session.commit()
    return redirect(url_for("web.home"))


# ── JSON endpoints (used by the onboarding UI later) ──────
@bp.get("/api/campuses/<university_id>")
def api_campuses(university_id):
    rows = Campus.query.filter_by(university_id=university_id).order_by(Campus.name).all()
    return jsonify([{"id": c.id, "name": c.name} for c in rows])


@bp.get("/api/faculties/<campus_id>")
def api_faculties(campus_id):
    rows = Faculty.query.filter_by(campus_id=campus_id).order_by(Faculty.name).all()
    return jsonify([{"id": f.id, "name": f.name} for f in rows])