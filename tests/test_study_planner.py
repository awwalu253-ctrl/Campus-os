
"""Tests for the Study Planner."""

import uuid

from datetime import date, datetime, time, timedelta, timezone

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.study.models import StudyCourse, StudySession
from app.tasks.models import Task
from zoneinfo import ZoneInfo


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"planner-{suffix}",
        name=f"Planner University {suffix}",
        short_name=f"PU{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"planner-{suffix}@example.com",
        password="testpass1234",
        display_name="Planner Student",
    )
    user.role = "student"
    user.profile = StudentProfile(university_id=university.id)

    course = StudyCourse(
        user_id=user.id,
        university_id=university.id,
        title="Introduction to Computing",
        course_code="CSC101",
    )

    db.session.add(course)
    db.session.commit()

    return user, university, course


def test_planner_requires_login(client):
    response = client.get("/study/planner")

    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_planner_displays_sessions_and_deadlines(app, client):
    with app.app_context():
        student, university, course = _make_student()
        student_id = student.id
        

        session = StudySession(
            user_id=student.id,
            university_id=university.id,
            course_id=course.id,
            title="Revise programming fundamentals",
            scheduled_at=datetime(
                2026, 12, 7, 8, 30, tzinfo=timezone.utc
            ),
            duration_minutes=60,
        )

        completed_session = StudySession(
            user_id=student.id,
            university_id=university.id,
            course_id=course.id,
            title="Completed mathematics revision",
            scheduled_at=datetime(
                2026, 12, 8, 9, 0, tzinfo=timezone.utc
            ),
            duration_minutes=45,
            completed_at=datetime(
                2026, 12, 8, 10, 0, tzinfo=timezone.utc
            ),
        )

        course_task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Submit CSC101 assignment",
            due_at=date(2026, 12, 8),
            due_time=time(14, 30),
            category="assignment",
            priority="high",
        )

        personal_task = Task(
            user_id=student.id,
            title="Prepare study materials",
            due_at=date(2026, 12, 9),
            category="personal",
            priority="medium",
        )

        db.session.add_all([
            session,
            completed_session,
            course_task,
            personal_task,
        ])
        db.session.commit()

    _login(client, student_id)

    response = client.get("/study/planner?week=2026-12-07")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Study Planner" in html
    assert "Weekly schedule" in html
    assert "Revise programming fundamentals" in html
    assert "Completed mathematics revision" in html
    assert "Submit CSC101 assignment" in html
    assert "Prepare study materials" in html
    assert "Introduction to Computing" in html
    assert "Personal task" in html
    assert "Completed" in html
    assert "02:30 PM" in html


def test_planner_shows_overdue_incomplete_tasks_only(app, client):
    with app.app_context():
        student, university, course = _make_student()
        student_id = student.id

        yesterday = (
            datetime.now(ZoneInfo("Africa/Lagos")).date()
            - timedelta(days=1)
        )

        overdue_task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Overdue incomplete assignment",
            due_at=yesterday,
            category="assignment",
        )

        completed_task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Completed past assignment",
            due_at=yesterday,
            category="assignment",
            completed_at=datetime.now(timezone.utc),
        )

        db.session.add_all([overdue_task, completed_task])
        db.session.commit()

    _login(client, student_id)

    response = client.get("/study/planner")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Overdue tasks" in html
    assert "Overdue incomplete assignment" in html

    # Completed tasks must not appear in the overdue section.
    overdue_section = html.split(
        '<section class="card card--pad-lg planner-calendar">',
        1,
    )[0]

    assert "Overdue incomplete assignment" in overdue_section
    assert "Completed past assignment" not in overdue_section


def test_planner_week_navigation(app, client):
    with app.app_context():
        student, university, course = _make_student()
        student_id = student.id

    _login(client, student_id)

    response = client.get("/study/planner?week=2026-12-07")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    # Monday, 30 November and Monday, 14 December.
    assert "week=2026-11-30" in html
    assert "week=2026-12-14" in html

def test_planner_converts_sessions_to_lagos_time(app, client):
    with app.app_context():
        student, university, course = _make_student()
        student_id = student.id

        session = StudySession(
            user_id=student.id,
            university_id=university.id,
            course_id=course.id,
            title="Late night study session",
            scheduled_at=datetime(
                2026, 12, 7, 23, 30,
                tzinfo=timezone.utc,
            ),
            duration_minutes=60,
        )

        db.session.add(session)
        db.session.commit()

    _login(client, student_id)

    response = client.get("/study/planner?week=2026-12-07")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Late night study session" in html
    assert "12:30 AM" in html

def test_planner_does_not_show_another_students_data(app, client):
    with app.app_context():
        student_one, university_one, course_one = _make_student()
        student_two, university_two, course_two = _make_student()

        student_one_id = student_one.id

        other_session = StudySession(
            user_id=student_two.id,
            university_id=university_two.id,
            course_id=course_two.id,
            title="Another student's private session",
            scheduled_at=datetime(
                2026, 12, 8, 9, 0,
                tzinfo=timezone.utc,
            ),
            duration_minutes=60,
        )

        other_task = Task(
            user_id=student_two.id,
            course_id=course_two.id,
            title="Another student's private assignment",
            due_at=date(2026, 12, 8),
            category="assignment",
        )

        db.session.add_all([other_session, other_task])
        db.session.commit()

    _login(client, student_one_id)

    response = client.get("/study/planner?week=2026-12-07")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Another student's private session" not in html
    assert "Another student's private assignment" not in html