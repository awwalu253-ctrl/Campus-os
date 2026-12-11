
"""Route tests for assignments linked to Study courses."""

import re
import uuid

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.study.models import StudyCourse
from app.tasks.models import Task


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student_and_course(*, university=None):
    suffix = uuid.uuid4().hex[:8]

    if university is None:
        university = University(
            slug=f"study-assignment-{suffix}",
            name=f"Study Assignment University {suffix}",
            short_name=f"SAU{suffix}",
        )
        db.session.add(university)
        db.session.flush()

    user = auth_services.create_user(
        email=f"study-assignment-{suffix}@example.com",
        password="testpass1234",
        display_name="Study Assignment Student",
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

    return user, course


def test_assignment_form_requires_login(client):
    response = client.get(
        "/study/courses/not-real/assignments/new"
    )

    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_assignment_form_renders(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(
        f"/study/courses/{course_id}/assignments/new"
    )

    assert response.status_code == 200
    assert b"Add assignment" in response.data
    assert b"Introduction to Computing" in response.data


def test_assignment_creation_persists_course_relationship(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.post(
        f"/study/courses/{course_id}/assignments/new",
        data={
            "title": "Complete CSC101 assignment",
            "description": "Finish chapters one and two.",
            "due_at": "2026-12-20",
            "due_time": "14:30",
            "reminder_minutes": "15",
            "category": "assignment",
            "priority": "high",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        task = Task.query.filter_by(
            title="Complete CSC101 assignment"
        ).one()

        assert task.user_id == student_id
        assert task.course_id == course_id
        assert task.description == "Finish chapters one and two."
        assert task.due_at is not None
        assert task.due_time is not None
        assert task.reminder_minutes == 15
        assert task.category == "assignment"
        assert task.priority == "high"
        assert task.completed_at is None


def test_assignment_creation_rejects_empty_title(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.post(
        f"/study/courses/{course_id}/assignments/new",
        data={
            "title": "",
            "category": "assignment",
            "priority": "medium",
        },
    )

    assert response.status_code == 200

    with app.app_context():
        assert Task.query.count() == 0


def test_student_cannot_access_another_students_assignment_form(
    app, client
):
    with app.app_context():
        owner, course = _make_student_and_course()
        university = db.session.get(University, course.university_id)

        other_student, _ = _make_student_and_course(
            university=university
        )

        other_student_id = other_student.id
        course_id = course.id

    _login(client, other_student_id)

    response = client.get(
        f"/study/courses/{course_id}/assignments/new"
    )

    assert response.status_code == 404


def test_student_cannot_create_assignment_for_another_students_course(
    app, client
):
    with app.app_context():
        owner, course = _make_student_and_course()
        university = db.session.get(University, course.university_id)

        other_student, _ = _make_student_and_course(
            university=university
        )

        other_student_id = other_student.id
        course_id = course.id

    _login(client, other_student_id)

    response = client.post(
        f"/study/courses/{course_id}/assignments/new",
        data={
            "title": "Unauthorized assignment",
            "category": "assignment",
            "priority": "medium",
        },
    )

    assert response.status_code == 404

    with app.app_context():
        assert Task.query.filter_by(
            title="Unauthorized assignment"
        ).count() == 0


def test_course_detail_displays_its_assignments(app, client):
    with app.app_context():
        student, course = _make_student_and_course()

        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="CSC101 coursework",
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(f"/study/courses/{course_id}")

    assert response.status_code == 200
    assert b"Assignments and deadlines" in response.data
    assert b"CSC101 coursework" in response.data
    assert b"Add assignment" in response.data


def test_personal_tasks_remain_unlinked_to_courses(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        student_id = student.id

        task = Task(
            user_id=student.id,
            title="Buy a notebook",
        )
        db.session.add(task)
        db.session.commit()

        task_id = task.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(f"/study/courses/{course_id}")

    assert response.status_code == 200
    assert b"Buy a notebook" not in response.data

    with app.app_context():
        saved_task = db.session.get(Task, task_id)
        assert saved_task is not None
        assert saved_task.course_id is None


def test_editing_assignment_redirects_to_course(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Original assignment",
            category="assignment",
            priority="medium",
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id
        task_id = task.id

    _login(client, student_id)

    response = client.post(
        f"/tasks/{task_id}/edit",
        data={
            "title": "Updated assignment",
            "description": "Updated instructions",
            "due_at": "2026-12-20",
            "due_time": "14:30",
            "reminder_minutes": "15",
            "category": "assignment",
            "priority": "high",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        task = db.session.get(Task, task_id)
        assert task.title == "Updated assignment"
        assert task.course_id == course_id


def test_completing_assignment_redirects_to_course(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Assignment to complete",
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id
        task_id = task.id

    _login(client, student_id)

    response = client.post(f"/tasks/{task_id}/complete")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        task = db.session.get(Task, task_id)
        assert task.completed_at is not None


def test_reopening_assignment_redirects_to_course(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Assignment to reopen",
            completed_at=datetime.now(timezone.utc),
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id
        task_id = task.id

    _login(client, student_id)

    response = client.post(f"/tasks/{task_id}/uncomplete")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        task = db.session.get(Task, task_id)
        assert task.completed_at is None


def test_deleting_assignment_redirects_to_course(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Assignment to delete",
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id
        task_id = task.id

    _login(client, student_id)

    response = client.post(f"/tasks/{task_id}/delete")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        assert db.session.get(Task, task_id) is None



def test_course_assignment_summary_counts_correctly(app, client):
    with app.app_context():
        student, course = _make_student_and_course()

        today = datetime.now(ZoneInfo("Africa/Lagos")).date()

        tasks = [
            Task(
                user_id=student.id,
                course_id=course.id,
                title="Pending assignment",
                due_at=today + timedelta(days=3),
            ),
            Task(
                user_id=student.id,
                course_id=course.id,
                title="Completed assignment",
                due_at=today - timedelta(days=2),
                completed_at=datetime.now(timezone.utc),
            ),
            Task(
                user_id=student.id,
                course_id=course.id,
                title="Overdue assignment",
                due_at=today - timedelta(days=1),
            ),
            Task(
                user_id=student.id,
                course_id=course.id,
                title="Assignment without deadline",
            ),
        ]

        db.session.add_all(tasks)
        db.session.commit()

        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(f"/study/courses/{course_id}")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    expected_counts = {
        "Total assignments": 4,
        "Pending": 3,
        "Completed": 1,
        "Overdue": 1,
    }

    for label, count in expected_counts.items():
        pattern = (
            rf"<span>\s*{re.escape(label)}\s*</span>"
            rf"\s*<strong>\s*{count}\s*</strong>"
        )
        assert re.search(pattern, html, re.IGNORECASE), (
            f"Expected {label} to display {count}"
        )



def test_assignment_due_today_is_not_overdue(app, client):
    with app.app_context():
        student, course = _make_student_and_course()

        today = datetime.now(ZoneInfo("Africa/Lagos")).date()

        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Due today assignment",
            due_at=today,
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(f"/study/courses/{course_id}")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Due today assignment" in html
    assert 'class="tasks-status--overdue"' not in html
    assert re.search(
        r"<span>\s*Overdue\s*</span>\s*<strong>\s*0\s*</strong>",
        html,
        re.IGNORECASE,
    )


def test_completed_overdue_assignment_is_not_marked_overdue(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        today = datetime.now(ZoneInfo("Africa/Lagos")).date()

        task = Task(
            user_id=student.id,
            course_id=course.id,
            title="Completed late assignment",
            due_at=today - timedelta(days=3),
            completed_at=datetime.now(timezone.utc),
        )
        db.session.add(task)
        db.session.commit()

        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(f"/study/courses/{course_id}")

    assert response.status_code == 200
    assert b"Completed late assignment" in response.data
    assert b"Completed" in response.data
