"""Study session reminder services."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.extensions import db
from app.notifications import services as notifications
from app.notifications import types as ntypes
from app.study.models import StudySession

STUDY_TIMEZONE = ZoneInfo("Africa/Lagos")
REMINDER_DELIVERY_WINDOW_MINUTES = 15
MAX_REMINDER_MINUTES = 60

def send_study_session_reminders(
    *,
    now: datetime | None = None,
    delivery_window_minutes: int = REMINDER_DELIVERY_WINDOW_MINUTES,
) -> dict:
    """Send configured reminders for upcoming study sessions.

    The delivery window allows the five-minute scheduler to catch
    reminders without creating duplicates.
    """
    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    window_start = now - timedelta(minutes=delivery_window_minutes)

    candidates = (
        StudySession.query
        .filter(StudySession.reminder_minutes > 0)
        .filter(StudySession.completed_at.is_(None))
        .filter(StudySession.scheduled_at > now)
        .filter(
            StudySession.scheduled_at
            <= now + timedelta(
                minutes=MAX_REMINDER_MINUTES + delivery_window_minutes
            )
        )
        .all()
    )

    sent = 0
    skipped = 0
    eligible = 0

    for study_session in candidates:
        scheduled = study_session.scheduled_at

        # Older SQLite-based tests may return naive datetimes.
        # Stored session datetimes are UTC.
        if scheduled.tzinfo is None:
            scheduled = scheduled.replace(tzinfo=timezone.utc)
        else:
            scheduled = scheduled.astimezone(timezone.utc)

        reminder_at = scheduled - timedelta(
            minutes=study_session.reminder_minutes
        )

        if not (window_start <= reminder_at <= now):
            continue

        eligible += 1
        local_scheduled = scheduled.astimezone(STUDY_TIMEZONE)

        dedupe_key = (
            f"study-session-reminder:{study_session.id}:"
            f"{scheduled.isoformat()}:"
            f"{study_session.reminder_minutes}"
        )

        result = notifications.create_notification_if_new(
            recipient_id=study_session.user_id,
            type=ntypes.STUDY_SESSION_REMINDER,
            title=f"Study session coming up: {study_session.title}",
            body=(
                f"Your study session starts at "
                f"{local_scheduled.strftime('%I:%M %p')}."
            ),
            action_url=f"/study/courses/{study_session.course_id}",
            related_entity_type="study_session",
            related_entity_id=study_session.id,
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