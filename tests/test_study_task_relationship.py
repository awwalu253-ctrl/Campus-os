
"""Database tests for linking Tasks to Study courses."""

import uuid

from app.auth import services as auth_services
from app.extensions import db
from app.models import University
from app.study.models import StudyCourse
from app.tasks.models import Task


def _make_student_and_course():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"study-task-{suffix}",
        name=f"Study Task University {suffix}",
        short_name=f"STU{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"study-task-{suffix}@example.com",
        password="testpass1234",
        display_name="Study Task Student",
    )

    course = StudyCourse(
        user_id=user.id,
        university_id=university.id,
        title="Introduction to Computing",
        course_code="CSC101",
    )

    db.session.add(course)
    db.session.commit()

    return user, course


def test_task_can_be_linked_to_study_course(app):
    with app.app_context():
        user, course = _make_student_and_course()

        task = Task(
            user_id=user.id,
            course_id=course.id,
            title="Complete CSC101 assignment",
        )
        db.session.add(task)
        db.session.commit()

        saved = db.session.get(Task, task.id)

        assert saved is not None
        assert saved.course_id == course.id
        assert saved.course.title == "Introduction to Computing"
        assert saved.user_id == user.id


def test_personal_task_can_exist_without_course(app):
    with app.app_context():
        user, _ = _make_student_and_course()

        task = Task(
            user_id=user.id,
            title="Buy a notebook",
        )
        db.session.add(task)
        db.session.commit()

        saved = db.session.get(Task, task.id)

        assert saved is not None
        assert saved.course_id is None
        assert saved.course is None


def test_deleting_course_preserves_linked_tasks(app):
    with app.app_context():
        user, course = _make_student_and_course()

        task = Task(
            user_id=user.id,
            course_id=course.id,
            title="Finish assignment",
        )
        db.session.add(task)
        db.session.commit()

        task_id = task.id
        course_id = course.id

        db.session.delete(course)
        db.session.commit()

        saved_task = db.session.get(Task, task_id)

        assert saved_task is not None
        assert saved_task.title == "Finish assignment"
        assert saved_task.course_id is None
        assert db.session.get(StudyCourse, course_id) is None
