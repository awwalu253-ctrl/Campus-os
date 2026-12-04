
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.study.forms import CourseForm, MaterialForm, SessionForm
from app.study.models import StudyCourse, StudyMaterial, StudySession

bp = Blueprint("study", __name__, url_prefix="/study")


@bp.before_request
@login_required
def require_student_profile():
    if not current_user.is_active or current_user.role != "student":
        abort(403)

    if not current_user.profile or not current_user.profile.university_id:
        flash("Complete your university profile to use Study.", "info")
        return redirect(url_for("universities.onboarding"))


def _university_id():
    return current_user.profile.university_id


def _course(course_id):
    course = StudyCourse.query.filter_by(
        id=course_id,
        user_id=current_user.id,
        university_id=_university_id(),
        is_archived=False,
    ).first()

    if course is None:
        abort(404)

    return course


@bp.get("/")
def index():
    courses = StudyCourse.query.filter_by(
        user_id=current_user.id,
        university_id=_university_id(),
        is_archived=False,
    ).order_by(StudyCourse.title.asc()).all()

    # Only show upcoming, incomplete sessions on the dashboard.
    sessions = StudySession.query.filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.scheduled_at >= datetime.now(timezone.utc),
        StudySession.completed_at.is_(None),
    ).order_by(
        StudySession.scheduled_at.asc()
    ).limit(8).all()

    completed = StudySession.query.filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
    ).count()

    total_minutes = db.session.query(
        db.func.coalesce(db.func.sum(StudySession.duration_minutes), 0)
    ).filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
    ).scalar() or 0

    return render_template(
        "pages/study/index.html",
        courses=courses,
        sessions=sessions,
        completed=completed,
        total_minutes=total_minutes,
        form=CourseForm(),
    )


@bp.post("/courses/new")
def new_course():
    form = CourseForm()

    if form.validate_on_submit():
        course = StudyCourse(
            user_id=current_user.id,
            university_id=_university_id(),
            title=form.title.data.strip(),
            course_code=(form.course_code.data or "").strip() or None,
            description=(form.description.data or "").strip() or None,
        )

        db.session.add(course)
        db.session.commit()
        flash("Course added.", "success")
    else:
        flash("Please check the course details and try again.", "error")

    return redirect(url_for("study.index"))


@bp.get("/courses/<course_id>")
def course_detail(course_id):
    course = _course(course_id)

    materials = StudyMaterial.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).order_by(StudyMaterial.created_at.desc()).all()

    sessions = StudySession.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).order_by(StudySession.scheduled_at.desc()).all()

    return render_template(
        "pages/study/course.html",
        course=course,
        materials=materials,
        sessions=sessions,
        material_form=MaterialForm(),
        session_form=SessionForm(),
    )


@bp.post("/courses/<course_id>/materials/new")
def new_material(course_id):
    course = _course(course_id)
    form = MaterialForm()

    if form.validate_on_submit():
        material = StudyMaterial(
            user_id=current_user.id,
            university_id=_university_id(),
            course_id=course.id,
            title=form.title.data.strip(),
            content=form.content.data.strip(),
        )

        db.session.add(material)
        db.session.commit()
        flash("Study note saved.", "success")
    else:
        flash("Please check your note and try again.", "error")

    return redirect(url_for("study.course_detail", course_id=course.id))


@bp.post("/courses/<course_id>/sessions/new")
def new_session(course_id):
    course = _course(course_id)
    form = SessionForm()

    if form.validate_on_submit():
        try:
            scheduled = datetime.fromisoformat(form.scheduled_at.data)

            if scheduled.tzinfo is None:
                scheduled = scheduled.replace(
                    tzinfo=ZoneInfo("Africa/Lagos")
                )

            scheduled = scheduled.astimezone(timezone.utc)

            if scheduled <= datetime.now(timezone.utc):
                flash("Choose a future date and time for your session.", "error")
                return redirect(
                    url_for("study.course_detail", course_id=course.id)
                )

        except ValueError:
            flash("Enter a valid session date and time.", "error")
            return redirect(
                url_for("study.course_detail", course_id=course.id)
            )

        session = StudySession(
            user_id=current_user.id,
            university_id=_university_id(),
            course_id=course.id,
            title=form.title.data.strip(),
            scheduled_at=scheduled,
            duration_minutes=form.duration_minutes.data,
        )

        db.session.add(session)
        db.session.commit()
        flash("Study session scheduled.", "success")
    else:
        flash("Please check the session details and try again.", "error")

    return redirect(url_for("study.course_detail", course_id=course.id))


@bp.post("/sessions/<session_id>/complete")
def complete_session(session_id):
    session = StudySession.query.filter_by(
        id=session_id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first()

    if session is None:
        abort(404)

    if session.completed_at is None:
        session.completed_at = datetime.now(timezone.utc)
        db.session.commit()
        flash("Study session completed.", "success")

    return redirect(
        url_for("study.course_detail", course_id=session.course_id)
    )


@bp.post("/sessions/<session_id>/reopen")
def reopen_session(session_id):
    session = StudySession.query.filter_by(
        id=session_id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first()

    if session is None:
        abort(404)

    if session.completed_at is not None:
        session.completed_at = None
        db.session.commit()
        flash("Study session reopened.", "info")

    return redirect(
        url_for("study.course_detail", course_id=session.course_id)
    )
