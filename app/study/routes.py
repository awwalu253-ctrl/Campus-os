
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from flask import jsonify

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required

from app.extensions import db
from app.study.forms import (
    CourseForm,
    MaterialForm,
    SessionForm,
    FlashcardDeckForm,
    FlashcardForm,
    CBTGenerateForm,
)
from app.tasks.forms import TaskForm
from app.tasks.models import Task
from app.study.ai import generate_questions, QuestionGenerationError
from app.study.models import (
    StudyCourse,
    StudyMaterial,
    StudySession,
    FlashcardDeck,
    Flashcard,
    FlashcardReview,
    CBTTest,
    CBTQuestion,
    CBTOption,
    CBTAttempt,
    CBTAttemptAnswer,
)
from sqlalchemy import func, or_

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

def _material(course, material_id):
    material = StudyMaterial.query.filter_by(
        id=material_id,
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first_or_404()

    return material

def _deck(deck_id):
    deck = FlashcardDeck.query.filter_by(
        id=deck_id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first_or_404()

    # Also verifies that the parent course belongs to this student
    # and has not been archived.
    _course(deck.course_id)

    return deck


def _flashcard(deck, card_id):
    return Flashcard.query.filter_by(
        id=card_id,
        deck_id=deck.id,
    ).first_or_404()

@bp.get("/courses/<course_id>/flashcards")
def flashcard_decks(course_id):
    course = _course(course_id)

    decks = FlashcardDeck.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).order_by(
        FlashcardDeck.updated_at.desc()
    ).all()

    return render_template(
        "pages/study/flashcard_decks.html",
        course=course,
        decks=decks,
        form=FlashcardDeckForm(),
    )


@bp.post("/courses/<course_id>/flashcards/new")
def new_flashcard_deck(course_id):
    course = _course(course_id)
    form = FlashcardDeckForm()

    if form.validate_on_submit():
        deck = FlashcardDeck(
            user_id=current_user.id,
            university_id=_university_id(),
            course_id=course.id,
            title=form.title.data.strip(),
            description=(form.description.data or "").strip() or None,
        )

        db.session.add(deck)
        db.session.commit()

        flash("Flashcard deck created.", "success")

        return redirect(
            url_for(
                "study.flashcard_decks",
                course_id=course.id,
            )
        )

    flash("Please check the deck details and try again.", "error")

    return redirect(
        url_for(
            "study.flashcard_decks",
            course_id=course.id,
        )
    )

@bp.get("/")
def index():
    lagos = ZoneInfo("Africa/Lagos")
    now = datetime.now(lagos)
    today = now.date()

    courses = StudyCourse.query.filter_by(
        user_id=current_user.id,
        university_id=_university_id(),
        is_archived=False,
    ).order_by(StudyCourse.title.asc()).all()

    course_ids = [course.id for course in courses]

    # Upcoming, incomplete sessions.
    sessions = StudySession.query.filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.scheduled_at >= datetime.now(timezone.utc),
        StudySession.completed_at.is_(None),
    ).order_by(
        StudySession.scheduled_at.asc()
    ).limit(8).all()

    # All-time completed study sessions and study time.
    completed = StudySession.query.filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
    ).count()

    total_minutes = db.session.query(
        db.func.coalesce(
            db.func.sum(StudySession.duration_minutes), 0
        )
    ).filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
    ).scalar() or 0

    # Initialise per-course progress.
    course_progress = {
        course.id: {
            "course": course,
            "sessions_total": 0,
            "sessions_completed": 0,
            "tasks_total": 0,
            "tasks_completed": 0,
        }
        for course in courses
    }

    if course_ids:
        session_rows = StudySession.query.with_entities(
            StudySession.course_id,
            StudySession.completed_at,
        ).filter(
            StudySession.user_id == current_user.id,
            StudySession.university_id == _university_id(),
            StudySession.course_id.in_(course_ids),
        ).all()

        for course_id, completed_at in session_rows:
            progress = course_progress[course_id]
            progress["sessions_total"] += 1

            if completed_at is not None:
                progress["sessions_completed"] += 1

        task_rows = Task.query.with_entities(
            Task.course_id,
            Task.completed_at,
        ).filter(
            Task.user_id == current_user.id,
            Task.course_id.in_(course_ids),
        ).all()

        for course_id, completed_at in task_rows:
            progress = course_progress[course_id]
            progress["tasks_total"] += 1

            if completed_at is not None:
                progress["tasks_completed"] += 1

    progress_list = []

    for progress in course_progress.values():
        sessions_total = progress["sessions_total"]
        tasks_total = progress["tasks_total"]

        progress["session_percent"] = (
            round(progress["sessions_completed"] / sessions_total * 100)
            if sessions_total else 0
        )
        progress["task_percent"] = (
            round(progress["tasks_completed"] / tasks_total * 100)
            if tasks_total else 0
        )

        progress_list.append(progress)

    # All-time course-task summary.
    assignment_completed = sum(
        item["tasks_completed"] for item in progress_list
    )
    assignment_pending = sum(
        item["tasks_total"] - item["tasks_completed"]
        for item in progress_list
    )

    # Weekly activity uses the time a session was completed,
    # converted to Africa/Lagos.
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=7)

    start_utc = datetime.combine(
        week_start, time.min, tzinfo=lagos
    ).astimezone(timezone.utc)

    end_utc = datetime.combine(
        week_end, time.min, tzinfo=lagos
    ).astimezone(timezone.utc)

    weekly_rows = StudySession.query.with_entities(
        StudySession.completed_at,
        StudySession.duration_minutes,
    ).filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
        StudySession.completed_at >= start_utc,
        StudySession.completed_at < end_utc,
    ).all()

    activity_by_day = {
        week_start + timedelta(days=i): 0
        for i in range(7)
    }

    for completed_at, duration in weekly_rows:
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(
                tzinfo=timezone.utc
            )

        local_date = completed_at.astimezone(lagos).date()

        if local_date in activity_by_day:
            activity_by_day[local_date] += duration

    weekly_activity = [
        {
            "date": day,
            "label": day.strftime("%a"),
            "minutes": minutes,
        }
        for day, minutes in activity_by_day.items()
    ]

    weekly_total_minutes = sum(
        day["minutes"] for day in weekly_activity
    )

    return render_template(
        "pages/study/index.html",
        courses=courses,
        sessions=sessions,
        completed=completed,
        total_minutes=total_minutes,
        form=CourseForm(),
        course_progress=progress_list,
        assignment_completed=assignment_completed,
        assignment_pending=assignment_pending,
        weekly_activity=weekly_activity,
        weekly_total_minutes=weekly_total_minutes,
        today=today,
    )


@bp.get("/insights")
def insights():
    lagos = ZoneInfo("Africa/Lagos")
    now = datetime.now(lagos)
    today = now.date()

    user_filter = (
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.completed_at.isnot(None),
    )

    # Week boundaries: Monday to Monday, in Lagos time.
    this_week_start = today - timedelta(days=today.weekday())
    last_week_start = this_week_start - timedelta(days=7)
    next_week_start = this_week_start + timedelta(days=7)

    def local_midnight_utc(day):
        return datetime.combine(
            day, time.min, tzinfo=lagos
        ).astimezone(timezone.utc)

    last_week_utc = local_midnight_utc(last_week_start)
    this_week_utc = local_midnight_utc(this_week_start)
    next_week_utc = local_midnight_utc(next_week_start)

    # Fetch completed sessions once for streak calculations.
    completed_sessions = StudySession.query.with_entities(
        StudySession.completed_at,
        StudySession.duration_minutes,
        StudySession.course_id,
    ).filter(*user_filter).all()

    completed_dates = set()

    for completed_at, _, _ in completed_sessions:
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(
                tzinfo=timezone.utc
            )

        completed_dates.add(
            completed_at.astimezone(lagos).date()
        )

    # Current and longest study streak.
    current_streak = 0

    streak_day = (
        today if today in completed_dates
        else today - timedelta(days=1)
    )

    if streak_day in completed_dates:
        while streak_day in completed_dates:
            current_streak += 1
            streak_day -= timedelta(days=1)

    longest_streak = 0
    running_streak = 0
    previous_day = None

    for day in sorted(completed_dates):
        if previous_day and day == previous_day + timedelta(days=1):
            running_streak += 1
        else:
            running_streak = 1

        longest_streak = max(longest_streak, running_streak)
        previous_day = day

    # This week versus last week.
    this_week_minutes = 0
    last_week_minutes = 0

    for completed_at, duration, _ in completed_sessions:
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(
                tzinfo=timezone.utc
            )

        if this_week_utc <= completed_at < next_week_utc:
            this_week_minutes += duration
        elif last_week_utc <= completed_at < this_week_utc:
            last_week_minutes += duration

    if last_week_minutes:
        weekly_change_percent = round(
            (this_week_minutes - last_week_minutes)
            / last_week_minutes * 100
        )
    else:
        weekly_change_percent = (
            100 if this_week_minutes else 0
        )

    # Study time by course.
    courses = StudyCourse.query.filter_by(
        user_id=current_user.id,
        university_id=_university_id(),
    ).all()

    course_names = {
        course.id: course.title for course in courses
    }

    minutes_by_course = {}

    for _, duration, course_id in completed_sessions:
        label = course_names.get(course_id, "Unassigned")
        minutes_by_course[label] = (
            minutes_by_course.get(label, 0) + duration
        )

    course_time_breakdown = [
        {"course": name, "minutes": minutes}
        for name, minutes in sorted(
            minutes_by_course.items(),
            key=lambda item: item[1],
            reverse=True,
        )
    ]

    # Flashcard review performance.
    review_totals = db.session.query(
        db.func.coalesce(
            db.func.sum(FlashcardReview.review_count), 0
        ),
        db.func.coalesce(
            db.func.sum(FlashcardReview.known_count), 0
        ),
        db.func.coalesce(
            db.func.sum(FlashcardReview.missed_count), 0
        ),
    ).join(
        Flashcard,
        Flashcard.id == FlashcardReview.flashcard_id,
    ).join(
        FlashcardDeck,
        FlashcardDeck.id == Flashcard.deck_id,
    ).filter(
        FlashcardReview.user_id == current_user.id,
        FlashcardDeck.user_id == current_user.id,
        FlashcardDeck.university_id == _university_id(),
    ).first()

    review_count, known_count, missed_count = review_totals

    total_ratings = known_count + missed_count

    flashcard_accuracy = (
        round(known_count / total_ratings * 100)
        if total_ratings else 0
    )

    return render_template(
        "pages/study/insights.html",
        current_streak=current_streak,
        longest_streak=longest_streak,
        this_week_minutes=this_week_minutes,
        last_week_minutes=last_week_minutes,
        weekly_change_percent=weekly_change_percent,
        course_time_breakdown=course_time_breakdown,
        review_count=review_count,
        known_count=known_count,
        missed_count=missed_count,
        flashcard_accuracy=flashcard_accuracy,
    )


@bp.get("/planner")
def planner():
    lagos = ZoneInfo("Africa/Lagos")
    today = datetime.now(lagos).date()

    # Accept any date in the requested week; weeks begin on Monday.
    requested_week = request.args.get("week", "")
    try:
        selected_date = date.fromisoformat(requested_week)
    except (TypeError, ValueError):
        selected_date = today

    week_start = selected_date - timedelta(days=selected_date.weekday())
    week_end = week_start + timedelta(days=7)

    # Convert local week boundaries to UTC for session queries.
    start_utc = datetime.combine(
        week_start, time.min, tzinfo=lagos
    ).astimezone(timezone.utc)
    end_utc = datetime.combine(
        week_end, time.min, tzinfo=lagos
    ).astimezone(timezone.utc)

    sessions = StudySession.query.filter(
        StudySession.user_id == current_user.id,
        StudySession.university_id == _university_id(),
        StudySession.scheduled_at >= start_utc,
        StudySession.scheduled_at < end_utc,
    ).all()

    tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.due_at >= week_start,
        Task.due_at < week_end,
    ).all()

    overdue_tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.completed_at.is_(None),
        Task.due_at < today,
    ).order_by(Task.due_at.asc()).all()

    days = []
    events_by_day = {week_start + timedelta(days=i): [] for i in range(7)}

    for session in sessions:
        scheduled = session.scheduled_at
        if scheduled.tzinfo is None:
            scheduled = scheduled.replace(tzinfo=timezone.utc)

        local_time = scheduled.astimezone(lagos)
        event_date = local_time.date()

        events_by_day[event_date].append({
            "kind": "session",
            "title": session.title,
            "course": session.course.title,
            "time": local_time.strftime("%I:%M %p"),
            "sort_at": local_time,
            "completed": session.completed_at is not None,
            "duration": session.duration_minutes,
            "url": url_for(
                "study.course_detail",
                course_id=session.course_id,
            ),
        })

    for task in tasks:
        task_time = task.due_time or time.min
        local_time = datetime.combine(
            task.due_at, task_time
        ).replace(tzinfo=lagos)

        course = task.course
        course_name = (
            course.title
            if course
            and course.user_id == current_user.id
            and course.university_id == _university_id()
            else "Personal task"
        )

        events_by_day[task.due_at].append({
            "kind": "task",
            "title": task.title,
            "course": course_name,
            "time": (
                task.due_time.strftime("%I:%M %p")
                if task.due_time else "All day"
            ),
            "sort_at": local_time,
            "completed": task.completed_at is not None,
            "category": task.category,
            "priority": task.priority,
            "url": url_for("tasks.edit", task_id=task.id),
        })

    for day_date, events in events_by_day.items():
        events.sort(key=lambda event: event["sort_at"])
        days.append({
            "date": day_date,
            "events": events,
            "is_today": day_date == today,
        })

    return render_template(
        "pages/study/planner.html",
        days=days,
        today=today,
        week_start=week_start,
        week_end=week_end - timedelta(days=1),
        previous_week=week_start - timedelta(days=7),
        next_week=week_start + timedelta(days=7),
        overdue_tasks=overdue_tasks,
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
    today = datetime.now(ZoneInfo("Africa/Lagos")).date()

    material_query = request.args.get("q", "").strip()[:100]

    materials_query = StudyMaterial.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    )

    if material_query:
        search_term = f"%{material_query}%"
        materials_query = materials_query.filter(
            or_(
                StudyMaterial.title.ilike(search_term),
                StudyMaterial.content.ilike(search_term),
            )
        )

    materials = materials_query.order_by(
        StudyMaterial.created_at.desc()
    ).all()

    sessions = StudySession.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).order_by(StudySession.scheduled_at.desc()).all()

    assignments = Task.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
    ).order_by(
        Task.completed_at.is_(None).desc(),
        Task.due_at.is_(None).asc(),
        Task.due_at.asc(),
        Task.created_at.desc(),
    ).all()

    own_cbt_tests = CBTTest.query.filter_by(
        course_id=course.id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).all()

    published_cbt_tests = []
    course_code = (course.course_code or "").strip().lower()

    if course_code:
        published_cbt_tests = (
            CBTTest.query
            .join(StudyCourse, CBTTest.course_id == StudyCourse.id)
            .filter(
                CBTTest.university_id == _university_id(),
                CBTTest.status == "published",
                StudyCourse.university_id == _university_id(),
                func.lower(func.trim(StudyCourse.course_code)) == course_code,
                StudyCourse.is_archived.is_(False),
            )
            .order_by(CBTTest.created_at.desc())
            .all()
        )

    cbt_tests_by_id = {
        test.id: test for test in own_cbt_tests
    }
    cbt_tests_by_id.update({
        test.id: test for test in published_cbt_tests
    })

    cbt_tests = sorted(
        cbt_tests_by_id.values(),
        key=lambda test: test.created_at,
        reverse=True,
    )

    assignment_summary = {
        "total": len(assignments),
        "completed": sum(
            1 for task in assignments
            if task.completed_at is not None
        ),
        "pending": sum(
            1 for task in assignments
            if task.completed_at is None
        ),
        "overdue": sum(
            1 for task in assignments
            if (
                task.completed_at is None
                and task.due_at is not None
                and task.due_at < today
            )
        ),
    }

    return render_template(
        "pages/study/course.html",
        course=course,
        materials=materials,
        material_query=material_query,
        sessions=sessions,
        assignments=assignments,
        cbt_tests=cbt_tests,
        material_form=MaterialForm(),
        session_form=SessionForm(),
        assignment_summary=assignment_summary,
        today=today,
    )

def _accessible_published_cbt_test(test_id):
    test = (
        CBTTest.query
        .join(StudyCourse, CBTTest.course_id == StudyCourse.id)
        .filter(
            CBTTest.id == test_id,
            CBTTest.university_id == _university_id(),
            CBTTest.status == "published",
            StudyCourse.university_id == _university_id(),
            StudyCourse.is_archived.is_(False),
        )
        .first_or_404()
    )

    # The creator can access their own published test.
    if test.user_id == current_user.id:
        return test

    test_course_code = (
        test.course.course_code or ""
    ).strip().casefold()

    if not test_course_code:
        abort(404)

    student_courses = StudyCourse.query.filter_by(
        user_id=current_user.id,
        university_id=_university_id(),
        is_archived=False,
    ).filter(
        StudyCourse.course_code.isnot(None)
    ).all()

    has_matching_course = any(
        (course.course_code or "").strip().casefold()
        == test_course_code
        for course in student_courses
    )

    if not has_matching_course:
        abort(404)

    return test

@bp.route("/courses/<course_id>/assignments/new", methods=["GET", "POST"])
def new_assignment(course_id):
    course = _course(course_id)
    form = TaskForm()

    if form.validate_on_submit():
        task = Task(
            user_id=current_user.id,
            course_id=course.id,
            title=form.title.data.strip(),
            description=(form.description.data or "").strip() or None,
            due_at=form.due_at.data,
            due_time=form.due_time.data if form.due_at.data else None,
            reminder_minutes=form.reminder_minutes.data,
            category=form.category.data,
            priority=form.priority.data,
        )

        db.session.add(task)
        db.session.commit()

        flash("Assignment added to this course.", "success")
        return redirect(
            url_for("study.course_detail", course_id=course.id)
        )

    return render_template(
        "pages/study/assignment_form.html",
        course=course,
        form=form,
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

@bp.get("/courses/<course_id>/materials/<material_id>")
def material_detail(course_id, material_id):
    course = _course(course_id)
    material = _material(course, material_id)

    return render_template(
        "pages/study/material_detail.html",
        course=course,
        material=material,
    )


@bp.route(
    "/courses/<course_id>/materials/<material_id>/edit",
    methods=["GET", "POST"],
)
def edit_material(course_id, material_id):
    course = _course(course_id)
    material = _material(course, material_id)

    form = MaterialForm(obj=material)

    if form.validate_on_submit():
        material.title = form.title.data.strip()
        material.content = form.content.data.strip()

        db.session.commit()

        flash("Study note updated.", "success")

        return redirect(
            url_for(
                "study.material_detail",
                course_id=course.id,
                material_id=material.id,
            )
        )

    return render_template(
        "pages/study/material_form.html",
        course=course,
        material=material,
        form=form,
    )


@bp.post(
    "/courses/<course_id>/materials/<material_id>/delete"
)
def delete_material(course_id, material_id):
    course = _course(course_id)
    material = _material(course, material_id)

    db.session.delete(material)
    db.session.commit()

    flash("Study note deleted.", "success")

    return redirect(
        url_for("study.course_detail", course_id=course.id)
    )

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
            reminder_minutes=form.reminder_minutes.data,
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

@bp.get("/flashcards/<deck_id>")
def flashcard_detail(deck_id):
    deck = _deck(deck_id)

    return render_template(
        "pages/study/flashcard_detail.html",
        deck=deck,
        form=FlashcardForm(),
    )


def _flashcard_review_session_key(deck):
    return f"study_flashcard_review:{current_user.id}:{deck.id}"

@bp.get("/flashcards/<deck_id>/review")
def review_flashcards(deck_id):
    deck = _deck(deck_id)
    cards = list(deck.cards)
    session_key = _flashcard_review_session_key(deck)

    if not cards:
        return render_template(
            "pages/study/flashcard_review.html",
            deck=deck,
            card=None,
            index=0,
            total=0,
            finished=True,
            known_count=0,
            missed_count=0,
        )

    raw_index = request.args.get("index")

    if raw_index is None:
        review_state = {
            "index": 0,
            "known": 0,
            "missed": 0,
        }
        session[session_key] = review_state
        index = 0
    else:
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            abort(400)

        review_state = session.get(session_key)

        if review_state is None:
            return redirect(
                url_for("study.review_flashcards", deck_id=deck.id)
            )

        expected_index = review_state["index"]

        if index != expected_index:
            return redirect(
                url_for(
                    "study.review_flashcards",
                    deck_id=deck.id,
                    index=expected_index,
                )
            )

    if index >= len(cards):
        return render_template(
            "pages/study/flashcard_review.html",
            deck=deck,
            card=None,
            index=index,
            total=len(cards),
            finished=True,
            known_count=review_state["known"],
            missed_count=review_state["missed"],
        )

    return render_template(
        "pages/study/flashcard_review.html",
        deck=deck,
        card=cards[index],
        index=index,
        total=len(cards),
        finished=False,
        known_count=review_state["known"],
        missed_count=review_state["missed"],
    )

@bp.post("/flashcards/<deck_id>/review/<card_id>")
def submit_flashcard_review(deck_id, card_id):
    deck = _deck(deck_id)
    card = _flashcard(deck, card_id)
    cards = list(deck.cards)

    session_key = _flashcard_review_session_key(deck)
    review_state = session.get(session_key)

    if review_state is None:
        return redirect(
            url_for("study.review_flashcards", deck_id=deck.id)
        )

    try:
        index = int(request.form.get("index", ""))
    except (TypeError, ValueError):
        abort(400)

    if (
        index != review_state["index"]
        or index >= len(cards)
        or cards[index].id != card.id
    ):
        return redirect(
            url_for(
                "study.review_flashcards",
                deck_id=deck.id,
                index=review_state["index"],
            )
        )

    result = request.form.get("result")

    if result not in ("known", "missed"):
        abort(400)

    review = FlashcardReview.query.filter_by(
        user_id=current_user.id,
        flashcard_id=card.id,
    ).first()

    if review is None:
        review = FlashcardReview(
            user_id=current_user.id,
            flashcard_id=card.id,
            review_count=0,
            known_count=0,
            missed_count=0,
        )
        db.session.add(review)

    review.review_count += 1

    if result == "known":
        review.known_count += 1
        review_state["known"] += 1
    else:
        review.missed_count += 1
        review_state["missed"] += 1

    review.last_result = result
    review.last_reviewed_at = datetime.now(timezone.utc)

    review_state["index"] = index + 1
    session[session_key] = review_state
    session.modified = True

    db.session.commit()

    return redirect(
        url_for(
            "study.review_flashcards",
            deck_id=deck.id,
            index=index + 1,
        )
    )

@bp.post("/flashcards/<deck_id>/cards/new")
def new_flashcard(deck_id):
    deck = _deck(deck_id)
    form = FlashcardForm()

    if form.validate_on_submit():
        card = Flashcard(
            deck_id=deck.id,
            question=form.question.data.strip(),
            answer=form.answer.data.strip(),
        )

        db.session.add(card)
        db.session.commit()

        flash("Flashcard added.", "success")

        return redirect(
            url_for("study.flashcard_detail", deck_id=deck.id)
        )

    return render_template(
        "pages/study/flashcard_detail.html",
        deck=deck,
        form=form,
    )


@bp.route(
    "/flashcards/<deck_id>/cards/<card_id>/edit",
    methods=["GET", "POST"],
)
def edit_flashcard(deck_id, card_id):
    deck = _deck(deck_id)
    card = _flashcard(deck, card_id)
    form = FlashcardForm()

    if form.validate_on_submit():
        card.question = form.question.data.strip()
        card.answer = form.answer.data.strip()

        db.session.commit()

        flash("Flashcard updated.", "success")

        return redirect(
            url_for("study.flashcard_detail", deck_id=deck.id)
        )

    if request.method == "GET":
        form.question.data = card.question
        form.answer.data = card.answer

    return render_template(
        "pages/study/flashcard_edit.html",
        deck=deck,
        card=card,
        form=form,
    )


@bp.post(
    "/flashcards/<deck_id>/cards/<card_id>/delete"
)
def delete_flashcard(deck_id, card_id):
    deck = _deck(deck_id)
    card = _flashcard(deck, card_id)

    db.session.delete(card)
    db.session.commit()

    flash("Flashcard deleted.", "success")

    return redirect(
        url_for("study.flashcard_detail", deck_id=deck.id)
    )


def _cbt_test(test_id):
    test = CBTTest.query.filter_by(
        id=test_id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first_or_404()

    return test


@bp.route("/courses/<course_id>/cbt/new", methods=["GET", "POST"])
def new_cbt_test(course_id):
    course = _course(course_id)
    form = CBTGenerateForm()

    if form.validate_on_submit():
        try:
            generated = generate_questions(
                source_text=form.source_text.data,
                question_count=form.question_count.data,
                difficulty=form.difficulty.data,
            )

            test = CBTTest(
                user_id=current_user.id,
                university_id=_university_id(),
                course_id=course.id,
                title=form.title.data.strip(),
                instructions=form.instructions.data.strip() if form.instructions.data else None,
                duration_minutes=form.duration_minutes.data,
                status="draft",
            )

            db.session.add(test)
            db.session.flush()

            for position, item in enumerate(generated):
                question = CBTQuestion(
                    test_id=test.id,
                    question_text=item["question"],
                    explanation=item["explanation"],
                    position=position,
                    marks=1,
                )

                for option_position, option_text in enumerate(item["options"]):
                    question.options.append(
                        CBTOption(
                            option_text=option_text,
                            position=option_position,
                            is_correct=(option_position == item["correct_option"]),
                        )
                    )

                test.questions.append(question)

            db.session.commit()

            flash(
                "Questions generated. Review and edit them before publishing.",
                "success",
            )
            return redirect(url_for("study.review_cbt_test", test_id=test.id))

        except QuestionGenerationError as exc:
            db.session.rollback()
            flash(str(exc), "error")

        except Exception:
            db.session.rollback()
            current_app.logger.exception("Failed to create CBT test")
            flash("Something went wrong while creating the test. Please try again.", "error")

    return render_template(
        "pages/study/cbt_generate.html",
        course=course,
        form=form,
    )



@bp.route("/cbt/<test_id>/review", methods=["GET", "POST"])
def review_cbt_test(test_id):
    test = _cbt_test(test_id)


    if test.status != "draft":
        flash("Only draft tests can be edited.", "error")
        return redirect(
            url_for("study.course_detail", course_id=test.course_id)
        )

    if request.method == "POST":
        try:
            for question in test.questions:
                question_text = request.form.get(
                    f"question_{question.id}", ""
                ).strip()

                explanation = request.form.get(
                    f"explanation_{question.id}", ""
                ).strip()

                correct_field = request.form.get(
                    f"correct_{question.id}", ""
                )

                if not question_text or not explanation:
                    raise ValueError(
                        "Every question needs question text and an explanation."
                    )

                if len(question_text) > 10000 or len(explanation) > 10000:
                    raise ValueError(
                        "Question text and explanations must not exceed 10,000 characters."
                    )

                if correct_field not in {"0", "1", "2", "3"}:
                    raise ValueError(
                        "Choose one correct answer for every question."
                    )

                if len(question.options) != 4:
                    raise ValueError(
                        "Every question must have exactly four options."
                    )

                question.question_text = question_text
                question.explanation = explanation

                for index, option in enumerate(question.options):
                    option_text = request.form.get(
                        f"option_{question.id}_{index}", ""
                    ).strip()

                    if not option_text:
                        raise ValueError(
                            "All four answer options are required."
                        )

                    if len(option_text) > 2000:
                        raise ValueError(
                            "Answer options must not exceed 2,000 characters."
                        )

                    option.option_text = option_text
                    option.is_correct = index == int(correct_field)

            db.session.commit()
            flash("Your draft has been saved.", "success")

            return redirect(
                url_for("study.review_cbt_test", test_id=test.id)
            )

        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "error")

        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "Failed to save CBT draft"
            )
            flash(
                "Could not save your changes. Please try again.",
                "error",
            )

    return render_template(
        "pages/study/cbt_review.html",
        test=test,
    )



@bp.route("/cbt/<test_id>/questions/<question_id>/delete", methods=["POST"])
def delete_cbt_question(test_id, question_id):
    test = _cbt_test(test_id)

    if test.status != "draft":
        abort(403)

    question = CBTQuestion.query.filter_by(
        id=question_id,
        test_id=test.id,
    ).first_or_404()

    db.session.delete(question)
    db.session.commit()

    flash("Question removed from the draft.", "success")
    return redirect(url_for("study.review_cbt_test", test_id=test.id))


def _cbt_attempt(attempt_id):
    return CBTAttempt.query.filter_by(
        id=attempt_id,
        user_id=current_user.id,
        university_id=_university_id(),
    ).first_or_404()


def _finish_cbt_attempt(attempt, expired=False):
    """Calculate and finalize an attempt using server-side answer snapshots."""
    if attempt.status != "in_progress":
        return

    score = Decimal("0")

    for answer in attempt.answers:
        if (
            answer.selected_option_index is not None
            and answer.selected_option_index == answer.correct_option_index
        ):
            score += answer.marks

    attempt.score = score
    attempt.submitted_at = datetime.now(timezone.utc)
    attempt.status = "expired" if expired else "submitted"


@bp.post("/cbt/<test_id>/publish")
def publish_cbt_test(test_id):
    test = _cbt_test(test_id)

    if test.status != "draft":
        abort(403)

    if not test.questions:
        flash("Add at least one question before publishing.", "error")
        return redirect(url_for("study.review_cbt_test", test_id=test.id))

    for question in test.questions:
        if len(question.options) != 4:
            flash("Every question must have exactly four options.", "error")
            return redirect(url_for("study.review_cbt_test", test_id=test.id))

        if sum(1 for option in question.options if option.is_correct) != 1:
            flash("Every question must have exactly one correct answer.", "error")
            return redirect(url_for("study.review_cbt_test", test_id=test.id))

        if not question.question_text.strip() or any(
            not option.option_text.strip() for option in question.options
        ):
            flash("Questions and all four options must contain text.", "error")
            return redirect(url_for("study.review_cbt_test", test_id=test.id))

    test.status = "published"
    db.session.commit()

    flash("Test published. You can now take it.", "success")
    return redirect(url_for("study.course_detail", course_id=test.course_id))


@bp.post("/cbt/<test_id>/start")
def start_cbt_attempt(test_id):
    test = _accessible_published_cbt_test(test_id)

    if test.status != "published":
        abort(403)

    now = datetime.now(timezone.utc)

    # Resume an existing attempt instead of creating duplicates.
    active_attempt = CBTAttempt.query.filter_by(
        test_id=test.id,
        user_id=current_user.id,
        university_id=_university_id(),
        status="in_progress",
    ).order_by(CBTAttempt.started_at.desc()).first()

    if active_attempt:
        deadline = active_attempt.deadline_at

        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)

        if now < deadline:
            return redirect(
                url_for("study.take_cbt_test", attempt_id=active_attempt.id)
            )

        _finish_cbt_attempt(active_attempt, expired=True)
        db.session.commit()

    questions = list(test.questions)

    if not questions:
        flash("This test has no questions.", "error")
        return redirect(url_for("study.course_detail", course_id=test.course_id))

    total_marks = Decimal("0")

    for question in questions:
        options = sorted(question.options, key=lambda option: option.position)

        if len(options) != 4:
            abort(400)

        correct_indexes = [
            index for index, option in enumerate(options)
            if option.is_correct
        ]

        if len(correct_indexes) != 1:
            abort(400)

        total_marks += question.marks

    attempt = CBTAttempt(
        test_id=test.id,
        user_id=current_user.id,
        university_id=_university_id(),
        started_at=now,
        deadline_at=now + timedelta(minutes=test.duration_minutes),
        status="in_progress",
        total_marks=total_marks,
    )

    db.session.add(attempt)
    db.session.flush()

    for position, question in enumerate(questions):
        options = sorted(question.options, key=lambda option: option.position)

        correct_index = next(
            index for index, option in enumerate(options)
            if option.is_correct
        )

        attempt.answers.append(
            CBTAttemptAnswer(
                question_id=question.id,
                question_text=question.question_text,
                options_snapshot=[
                    option.option_text for option in options
                ],
                correct_option_index=correct_index,
                explanation_snapshot=question.explanation,
                selected_option_index=None,
                position=position,
                marks=question.marks,
            )
        )

    db.session.commit()

    return redirect(
        url_for("study.take_cbt_test", attempt_id=attempt.id)
    )


@bp.get("/cbt/attempts/<attempt_id>")
def take_cbt_test(attempt_id):
    attempt = _cbt_attempt(attempt_id)

    if attempt.status != "in_progress":
        return redirect(
            url_for("study.cbt_attempt_result", attempt_id=attempt.id)
        )

    now = datetime.now(timezone.utc)
    deadline = attempt.deadline_at

    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    if now >= deadline:
        _finish_cbt_attempt(attempt, expired=True)
        db.session.commit()

        return redirect(
            url_for("study.cbt_attempt_result", attempt_id=attempt.id)
        )

    remaining_seconds = max(
        0, int((deadline - now).total_seconds())
    )

    return render_template(
        "pages/study/cbt_take.html",
        attempt=attempt,
        remaining_seconds=remaining_seconds,
    )


@bp.post("/cbt/attempts/<attempt_id>/submit")
def submit_cbt_attempt(attempt_id):
    attempt = _cbt_attempt(attempt_id)

    if attempt.status != "in_progress":
        return redirect(
            url_for("study.cbt_attempt_result", attempt_id=attempt.id)
        )

    now = datetime.now(timezone.utc)
    deadline = attempt.deadline_at

    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    # The server, not the browser timer, decides whether time has expired.
    if now >= deadline:
        _finish_cbt_attempt(attempt, expired=True)
        db.session.commit()

        flash("Time is up. Your saved answers have been submitted.", "info")
        return redirect(
            url_for("study.cbt_attempt_result", attempt_id=attempt.id)
        )

    for answer in attempt.answers:
        raw_value = request.form.get(f"answer_{answer.id}", "").strip()

        if not raw_value:
            answer.selected_option_index = None
            continue

        if raw_value not in {"0", "1", "2", "3"}:
            abort(400)

        answer.selected_option_index = int(raw_value)

    _finish_cbt_attempt(attempt)
    db.session.commit()

    return redirect(
        url_for("study.cbt_attempt_result", attempt_id=attempt.id)
    )


@bp.get("/cbt/attempts/<attempt_id>/result")
def cbt_attempt_result(attempt_id):
    attempt = _cbt_attempt(attempt_id)

    if attempt.status == "in_progress":
        return redirect(
            url_for("study.take_cbt_test", attempt_id=attempt.id)
        )

    answers = list(attempt.answers)
    correct_count = sum(
        1 for answer in answers
        if (
            answer.selected_option_index is not None
            and answer.selected_option_index == answer.correct_option_index
        )
    )

    percentage = (
        round(float(attempt.score / attempt.total_marks) * 100)
        if attempt.total_marks else 0
    )

    return render_template(
        "pages/study/cbt_result.html",
        attempt=attempt,
        answers=answers,
        correct_count=correct_count,
        incorrect_count=len(answers) - correct_count,
        percentage=percentage,
    )

@bp.post("/cbt/attempts/<attempt_id>/answers/<answer_id>")
def save_cbt_answer(attempt_id, answer_id):
    attempt = _cbt_attempt(attempt_id)

    if attempt.status != "in_progress":
        return jsonify({"error": "This attempt is no longer active."}), 409

    now = datetime.now(timezone.utc)
    deadline = attempt.deadline_at

    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    if now >= deadline:
        _finish_cbt_attempt(attempt, expired=True)
        db.session.commit()

        return jsonify({
            "error": "Time is up.",
            "result_url": url_for(
                "study.cbt_attempt_result",
                attempt_id=attempt.id,
            ),
        }), 409

    answer = CBTAttemptAnswer.query.filter_by(
        id=answer_id,
        attempt_id=attempt.id,
    ).first_or_404()

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid request."}), 400

    selected = data.get("selected_option_index")

    if selected is not None:
        if type(selected) is not int or selected not in (0, 1, 2, 3):
            return jsonify({"error": "Invalid answer selection."}), 400

    answer.selected_option_index = selected
    db.session.commit()

    return jsonify({"saved": True})