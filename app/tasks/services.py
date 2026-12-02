"""Task reminder services for date-only and timed deadlines."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.extensions import db
from app.notifications import services as notifications
from app.notifications import types as ntypes
from app.tasks.models import Task


TASK_REMINDERS_START_DATE = date(2026, 10, 27)
TASK_TIMEZONE = ZoneInfo("Africa/Lagos")
TIMED_REMINDER_WINDOW_MINUTES = 15


def _created_cutoff():
    return datetime(
        TASK_REMINDERS_START_DATE.year,
        TASK_REMINDERS_START_DATE.month,
        TASK_REMINDERS_START_DATE.day,
        tzinfo=timezone.utc,
    )


def send_task_reminders() -> dict:
    """Send the existing daily reminder for date-only tasks.

    Timed tasks are handled separately by send_timed_task_reminders().
    """
    now = datetime.now(timezone.utc)
    today = now.date()
    tomorrow = today + timedelta(days=1)

    candidates = (
        Task.query
        .filter(Task.due_at.isnot(None))
        .filter(Task.due_time.is_(None))
        .filter(Task.completed_at.is_(None))
        .filter(Task.due_at >= today)
        .filter(Task.due_at <= tomorrow)
        .filter(Task.created_at >= _created_cutoff())
        .all()
    )

    sent = 0
    skipped = 0

    for task in candidates:
        dedupe_key = f"task-reminder:{task.id}:{task.due_at.isoformat()}"

        result = notifications.create_notification_if_new(
            recipient_id=task.user_id,
            type=ntypes.TASK_REMINDER,
            title=f"Task due soon: {task.title}",
            body=(
                f"Your task '{task.title}' is due on "
                f"{task.due_at.strftime('%A, %B %d')}."
            ),
            action_url=f"/tasks/{task.id}/edit",
            related_entity_type="task",
            related_entity_id=task.id,
            dedupe_key=dedupe_key,
        )

        if result is not None:
            sent += 1
        else:
            skipped += 1

    db.session.commit()

    return {
        "sent": sent,
        "skipped": skipped,
        "candidates": len(candidates),
    }


def send_timed_task_reminders(
    *,
    now: datetime | None = None,
    delivery_window_minutes: int = TIMED_REMINDER_WINDOW_MINUTES,
) -> dict:
    """Send reminders shortly after each configured reminder time.

    Deadlines are interpreted in Africa/Lagos time. The delivery window
    allows GitHub Actions scheduling delays without sending duplicates.
    """
    now = now or datetime.now(TASK_TIMEZONE)

    if now.tzinfo is None:
        now = now.replace(tzinfo=TASK_TIMEZONE)
    else:
        now = now.astimezone(TASK_TIMEZONE)

    window_start = now - timedelta(minutes=delivery_window_minutes)

    candidates = (
        Task.query
        .filter(Task.due_at.isnot(None))
        .filter(Task.due_time.isnot(None))
        .filter(Task.reminder_minutes > 0)
        .filter(Task.completed_at.is_(None))
        .filter(Task.due_at >= now.date())
        .filter(Task.due_at <= (now.date() + timedelta(days=1)))
        .filter(Task.created_at >= _created_cutoff())
        .all()
    )

    sent = 0
    skipped = 0
    eligible = 0

    for task in candidates:
        deadline = datetime.combine(
            task.due_at,
            task.due_time,
            tzinfo=TASK_TIMEZONE,
        )
        # Never send a reminder after its task deadline has passed.
        if deadline <= now:
            continue

        reminder_at = deadline - timedelta(minutes=task.reminder_minutes)

        # Only send during the catch-up window after the reminder time.
        if not (window_start <= reminder_at <= now):
            continue

        eligible += 1

        dedupe_key = (
            f"task-timed-reminder:{task.id}:"
            f"{task.due_at.isoformat()}:"
            f"{task.due_time.strftime('%H:%M')}:"
            f"{task.reminder_minutes}"
        )

        result = notifications.create_notification_if_new(
            recipient_id=task.user_id,
            type=ntypes.TASK_REMINDER,
            title=f"Task due soon: {task.title}",
            body=(
                f"Your task '{task.title}' is due at "
                f"{deadline.strftime('%I:%M %p')} today."
                if deadline.date() == now.date()
                else (
                    f"Your task '{task.title}' is due on "
                    f"{deadline.strftime('%b %d at %I:%M %p')}."
                )
            ),
            action_url=f"/tasks/{task.id}/edit",
            related_entity_type="task",
            related_entity_id=task.id,
            dedupe_key=dedupe_key,
        )

        if result is not None:
            sent += 1
        else:
            skipped += 1

    db.session.commit()

    return {
        "sent": sent,
        "skipped": skipped,
        "candidates": eligible,
        "scanned": len(candidates),
    }
