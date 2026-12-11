
"""Tests for scheduled study session reminders."""

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.notifications import types as ntypes
from app.notifications.models import Notification
from app.study.models import StudyCourse, StudySession
from app.study.services import send_study_session_reminders


LAGOS = ZoneInfo("Africa/Lagos")
UTC = timezone.utc


def _make_student():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"study-reminder-{suffix}",
        name=f"Study Reminder University {suffix}",
        short_name=f"SRU{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"study-reminder-{suffix}@example.com",
        password="testpass1234",
        display_name="Study Reminder Student",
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


def _make_session(
    user,
    university,
    course,
    *,
    scheduled_at,
    reminder_minutes=15,
    completed_at=None,
):
    session = StudySession(
        user_id=user.id,
        university_id=university.id,
        course_id=course.id,
        title="Revise programming fundamentals",
        scheduled_at=scheduled_at,
        duration_minutes=60,
        reminder_minutes=reminder_minutes,
        completed_at=completed_at,
    )
    db.session.add(session)
    db.session.commit()
    return session


def _count(user_id):
    return Notification.query.filter_by(
        recipient_id=user_id,
        type=ntypes.STUDY_SESSION_REMINDER,
    ).count()


@pytest.mark.parametrize("reminder_minutes", [5, 15, 30, 60])
def test_study_reminder_sends_at_configured_time(app, reminder_minutes):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        session = _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=reminder_minutes),
            reminder_minutes=reminder_minutes,
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 1
        assert result["candidates"] == 1
        assert _count(user.id) == 1

        notification = Notification.query.filter_by(
            recipient_id=user.id,
            type=ntypes.STUDY_SESSION_REMINDER,
        ).one()

        assert notification.related_entity_id == session.id
        assert notification.related_entity_type == "study_session"
        assert notification.action_url == f"/study/courses/{course.id}"
        assert "Study session coming up" in notification.title
        expected_time = session.scheduled_at.astimezone(LAGOS).strftime("%I:%M %p")
        assert expected_time in notification.body


def test_study_reminder_does_not_send_too_early(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=30),
            reminder_minutes=15,
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 0
        assert result["candidates"] == 0
        assert _count(user.id) == 0


def test_study_reminder_catches_up_inside_delivery_window(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 10, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=5),
            reminder_minutes=15,
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 1
        assert _count(user.id) == 1


def test_study_reminder_is_idempotent(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=15),
        )

        first = send_study_session_reminders(now=now)
        second = send_study_session_reminders(now=now)

        assert first["sent"] == 1
        assert second["sent"] == 0
        assert second["skipped"] == 1
        assert _count(user.id) == 1


def test_study_reminder_skips_disabled_reminder(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=15),
            reminder_minutes=0,
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 0
        assert _count(user.id) == 0


def test_study_reminder_skips_completed_session(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=15),
            completed_at=now - timedelta(minutes=5),
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 0
        assert _count(user.id) == 0


def test_study_reminder_skips_started_session(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now - timedelta(minutes=1),
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 0
        assert _count(user.id) == 0


def test_study_reminder_skips_sessions_outside_delivery_window(app):
    with app.app_context():
        user, university, course = _make_student()
        now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

        _make_session(
            user,
            university,
            course,
            scheduled_at=now + timedelta(minutes=76),
            reminder_minutes=60,
        )

        result = send_study_session_reminders(now=now)

        assert result["sent"] == 0
        assert _count(user.id) == 0
