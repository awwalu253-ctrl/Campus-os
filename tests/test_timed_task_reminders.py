"""Tests for timed task reminders."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.auth import services as auth_services
from app.extensions import db
from app.models import User
from app.notifications.models import Notification
from app.notifications import types as ntypes
from app.tasks.models import Task
from app.tasks.services import send_timed_task_reminders


LAGOS = ZoneInfo("Africa/Lagos")


def _user():
    suffix = uuid.uuid4().hex[:8]
    user = auth_services.create_user(
        email=f"timed-task-{suffix}@example.com",
        password="testpass1234",
        display_name="Timed Task Test",
    )
    db.session.commit()
    return user.id


def _task(user_id, *, deadline, reminder_minutes=15, completed_at=None):
    task = Task(
        user_id=user_id,
        title="Timed assignment",
        due_at=deadline.date(),
        due_time=deadline.time().replace(second=0, microsecond=0),
        reminder_minutes=reminder_minutes,
        category="assignment",
        priority="medium",
        completed_at=completed_at,
    )
    db.session.add(task)
    db.session.commit()
    return task


def _count(user_id):
    return Notification.query.filter_by(
        recipient_id=user_id,
        type=ntypes.TASK_REMINDER,
    ).count()


def test_timed_reminder_sends_at_configured_reminder_time(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=15)
        task = _task(uid, deadline=deadline)

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 1
        assert result["candidates"] == 1
        assert _count(uid) == 1

        notification = Notification.query.filter_by(
            recipient_id=uid,
            type=ntypes.TASK_REMINDER,
        ).one()

        assert notification.related_entity_id == task.id
        assert notification.action_url == f"/tasks/{task.id}/edit"
        assert "due at" in notification.body


def test_timed_reminder_does_not_send_too_early(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=30)
        _task(uid, deadline=deadline, reminder_minutes=15)

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 0
        assert result["candidates"] == 0
        assert _count(uid) == 0


def test_timed_reminder_is_idempotent(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=15)
        _task(uid, deadline=deadline)

        first = send_timed_task_reminders(now=now)
        second = send_timed_task_reminders(now=now)

        assert first["sent"] == 1
        assert second["sent"] == 0
        assert second["skipped"] == 1
        assert _count(uid) == 1


def test_timed_reminder_skips_completed_task(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=15)
        _task(
            uid,
            deadline=deadline,
            completed_at=now,
        )

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 0
        assert _count(uid) == 0


def test_timed_reminder_skips_disabled_reminder(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=15)
        _task(uid, deadline=deadline, reminder_minutes=0)

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 0
        assert _count(uid) == 0


def test_timed_reminder_catches_up_inside_delivery_window(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now + timedelta(minutes=10)
        _task(uid, deadline=deadline, reminder_minutes=15)

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 1
        assert _count(uid) == 1


def test_timed_reminder_skips_task_after_deadline(app):
    with app.app_context():
        uid = _user()
        now = datetime.now(LAGOS).replace(second=0, microsecond=0)
        deadline = now - timedelta(minutes=1)
        _task(uid, deadline=deadline, reminder_minutes=5)

        result = send_timed_task_reminders(now=now)

        assert result["sent"] == 0
        assert result["candidates"] == 0
        assert _count(uid) == 0

