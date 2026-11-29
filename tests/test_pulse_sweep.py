from datetime import datetime, timedelta, timezone
import uuid

from app.extensions import db
from app.models import Campus, University
from app.auth import services as auth_services
from app.notifications.models import Notification
from app.notifications import types as ntypes
from app.pulse.models import CampusReport
from app.pulse.services import sweep_expired


def _create_test_context():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"sweep-uni-{suffix}",
        name=f"Sweep University {suffix}",
        short_name="SU",
        state="Test",
    )
    db.session.add(university)
    db.session.flush()

    campus = Campus(
        university_id=university.id,
        slug=f"sweep-campus-{suffix}",
        name=f"Sweep Campus {suffix}",
        lat=8.4920,
        lng=4.6736,
    )
    db.session.add(campus)
    db.session.flush()

    user = auth_services.create_user(
        email=f"sweep-{suffix}@example.com",
        password="testpass1234",
        display_name="Sweep Tester",
    )
    db.session.flush()

    return campus, user


def test_sweep_expires_reports_and_notifies_only_unconfirmed_reporters(app):
    with app.app_context():
        campus, user = _create_test_context()
        now = datetime.now(timezone.utc)

        stale_report = CampusReport(
            campus_id=campus.id,
            category="power_outage",
            reported_by=user.id,
            status="active",
            expires_at=now - timedelta(minutes=5),
            confirmation_count=0,
        )

        confirmed_report = CampusReport(
            campus_id=campus.id,
            category="water_outage",
            reported_by=user.id,
            status="active",
            expires_at=now - timedelta(minutes=5),
            confirmation_count=1,
        )

        active_report = CampusReport(
            campus_id=campus.id,
            category="network_down",
            reported_by=user.id,
            status="active",
            expires_at=now + timedelta(hours=1),
            confirmation_count=6,
            disagreement_count=0,
            flag_count=0,
            confidence="low",
        )

        db.session.add_all([
            stale_report,
            confirmed_report,
            active_report,
        ])
        db.session.commit()

        stale_id = stale_report.id
        confirmed_id = confirmed_report.id
        active_id = active_report.id

        result = sweep_expired()

        assert result == {"expired": 2, "recomputed": 1}

        assert db.session.get(CampusReport, stale_id).status == "expired"
        assert db.session.get(CampusReport, confirmed_id).status == "expired"
        assert db.session.get(CampusReport, active_id).status == "active"
        assert db.session.get(CampusReport, active_id).confidence == "high"

        notifications = Notification.query.filter_by(
            recipient_id=user.id,
            type=ntypes.REPORT_EXPIRED_STALE,
        ).all()

        assert len(notifications) == 1
        assert notifications[0].related_entity_id == stale_id
        assert notifications[0].action_url == f"/pulse/report/{stale_id}"
        assert notifications[0].dedupe_key == f"report-expired-stale:{stale_id}"


def test_sweep_is_idempotent_and_does_not_duplicate_stale_notifications(app):
    with app.app_context():
        campus, user = _create_test_context()
        now = datetime.now(timezone.utc)

        report = CampusReport(
            campus_id=campus.id,
            category="power_outage",
            reported_by=user.id,
            status="active",
            expires_at=now - timedelta(minutes=5),
            confirmation_count=0,
        )
        db.session.add(report)
        db.session.commit()

        first_result = sweep_expired()
        second_result = sweep_expired()

        assert first_result == {"expired": 1, "recomputed": 0}
        assert second_result == {"expired": 0, "recomputed": 0}

        notifications = Notification.query.filter_by(
            recipient_id=user.id,
            type=ntypes.REPORT_EXPIRED_STALE,
            related_entity_id=report.id,
        ).all()

        assert len(notifications) == 1
