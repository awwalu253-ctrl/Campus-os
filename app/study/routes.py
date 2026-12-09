
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    abort,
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
)
from app.tasks.forms import TaskForm
from app.tasks.models import Task
from app.study.models import (
    StudyCourse,
    StudyMaterial,
    StudySession,
    FlashcardDeck,
    Flashcard,
    FlashcardReview,
)
from sqlalchemy import or_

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
        material_form=MaterialForm(),
        session_form=SessionForm(),
        assignment_summary=assignment_summary,
        today=today,
    )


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