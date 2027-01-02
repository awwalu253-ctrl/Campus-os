
"""Marketplace business profile review route tests."""

import uuid
from datetime import datetime, timezone

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.marketplace.models import BusinessProfile
from app.models import Campus, University
from app.models.staff import StaffCampusAssignment
from app.marketplace import admin_services
from app.models import Campus, University, User


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_user(role="student"):
    suffix = uuid.uuid4().hex[:8]

    user = auth_services.create_user(
        email=f"market-admin-{suffix}@example.com",
        password="testpass1234",
        display_name="Marketplace Admin Test",
    )
    user.role = role
    db.session.commit()

    return user.id


def _make_campus():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"market-admin-{suffix}",
        name="Marketplace Admin University",
        short_name="MAU",
    )
    db.session.add(university)
    db.session.flush()

    campus = Campus(
        university_id=university.id,
        slug=f"campus-{suffix}",
        name="Main Campus",
    )
    db.session.add(campus)
    db.session.commit()

    return campus


def _make_business(owner_id, campus=None):
    business = BusinessProfile(
        owner_id=owner_id,
        university_id=campus.university_id if campus else _make_campus().university_id,
        campus_id=campus.id if campus else None,
        name="Test Student Business",
        description="A student-owned business.",
        category="fashion",
        phone_number="08012345678",
        location="Main area",
        status="pending",
        submitted_at=datetime.now(timezone.utc),
    )
    db.session.add(business)
    db.session.commit()

    return business.id


def _assign_staff(user_id, campus_id, active=True):
    assignment = StaffCampusAssignment(
        user_id=user_id,
        campus_id=campus_id,
        is_active=active,
    )
    db.session.add(assignment)
    db.session.commit()


@pytest.fixture
def marketplace_admin_template_stub(monkeypatch):
    captured = {}

    def fake_render_template(template_name, **context):
        captured.update(context)
        return f"Rendered: {template_name}"

    monkeypatch.setattr(
        "app.marketplace.admin_routes.render_template",
        fake_render_template,
    )

    return captured


def test_student_cannot_access_business_review_queue(app, client):
    with app.app_context():
        user_id = _make_user("student")

    _login(client, user_id)

    response = client.get("/admin/marketplace/businesses/")

    assert response.status_code == 403


def test_moderator_cannot_access_business_review_queue(app, client):
    with app.app_context():
        user_id = _make_user("moderator")

    _login(client, user_id)

    response = client.get("/admin/marketplace/businesses/")

    assert response.status_code == 403


def test_platform_admin_can_view_pending_businesses(
    app, client, marketplace_admin_template_stub
):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        _make_business(owner_id, campus)

    _login(client, admin_id)

    response = client.get("/admin/marketplace/businesses/")

    assert response.status_code == 200
    assert b"marketplace_businesses_review.html" in response.data


def test_campus_admin_only_sees_assigned_campus_businesses(
    app, client, marketplace_admin_template_stub
):
    with app.app_context():
        campus = _make_campus()
        other_campus = _make_campus()

        owner_id = _make_user()
        other_owner_id = _make_user()
        admin_id = _make_user("campus_admin")

        _assign_staff(admin_id, campus.id)

        visible_id = _make_business(owner_id, campus)
        hidden_id = _make_business(other_owner_id, other_campus)

    _login(client, admin_id)

    response = client.get("/admin/marketplace/businesses/")

    assert response.status_code == 200

    businesses = marketplace_admin_template_stub["businesses"]
    returned_ids = {business.id for business in businesses}

    assert visible_id in returned_ids
    assert hidden_id not in returned_ids

def test_campus_admin_cannot_review_business_without_campus(
    app, client, marketplace_admin_template_stub
):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("campus_admin")

        _assign_staff(admin_id, campus.id)
        business_id = _make_business(owner_id)

    _login(client, admin_id)

    response = client.get(
        f"/admin/marketplace/businesses/{business_id}"
    )

    assert response.status_code == 404


def test_inactive_assignment_does_not_grant_business_review_access(
    app, client
):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("campus_admin")

        _assign_staff(admin_id, campus.id, active=False)
        business_id = _make_business(owner_id, campus)

    _login(client, admin_id)

    response = client.get(
        f"/admin/marketplace/businesses/{business_id}"
    )

    assert response.status_code == 404


def test_platform_admin_can_approve_business(app, client):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        business_id = _make_business(owner_id, campus)

    _login(client, admin_id)

    response = client.post(
        f"/admin/marketplace/businesses/{business_id}/approve"
    )

    assert response.status_code == 302

    with app.app_context():
        business = db.session.get(BusinessProfile, business_id)

        assert business.status == "approved"
        assert business.reviewed_by == admin_id
        assert business.reviewed_at is not None


def test_platform_admin_can_approve_business_without_campus(app, client):
    with app.app_context():
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        business_id = _make_business(owner_id)

    _login(client, admin_id)

    response = client.post(
        f"/admin/marketplace/businesses/{business_id}/approve"
    )

    assert response.status_code == 302

    with app.app_context():
        business = db.session.get(BusinessProfile, business_id)
        assert business.status == "approved"


def test_rejection_requires_reason(app, client):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        business_id = _make_business(owner_id, campus)

    _login(client, admin_id)

    response = client.post(
        f"/admin/marketplace/businesses/{business_id}/reject",
        data={"reason": "   "},
    )

    assert response.status_code == 302

    with app.app_context():
        business = db.session.get(BusinessProfile, business_id)

        assert business.status == "pending"
        assert business.rejection_reason is None


def test_platform_admin_can_reject_business_with_reason(app, client):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        business_id = _make_business(owner_id, campus)

    _login(client, admin_id)

    reason = "Please provide a clearer business description."

    response = client.post(
        f"/admin/marketplace/businesses/{business_id}/reject",
        data={"reason": reason},
    )

    assert response.status_code == 302

    with app.app_context():
        business = db.session.get(BusinessProfile, business_id)

        assert business.status == "rejected"
        assert business.rejection_reason == reason
        assert business.reviewed_by == admin_id
        assert business.reviewed_at is not None


def test_already_reviewed_business_cannot_be_approved_again(app, client):
    with app.app_context():
        campus = _make_campus()
        owner_id = _make_user()
        admin_id = _make_user("platform_admin")
        business_id = _make_business(owner_id, campus)

        business = db.session.get(BusinessProfile, business_id)
        business.status = "approved"
        db.session.commit()

    _login(client, admin_id)

    response = client.post(
        f"/admin/marketplace/businesses/{business_id}/approve"
    )

    assert response.status_code == 404

def test_campus_admin_cannot_reject_business_outside_assigned_campus(app):
    with app.app_context():
        assigned_campus = _make_campus()
        other_campus = _make_campus()

        owner_id = _make_user()
        admin_id = _make_user("campus_admin")

        _assign_staff(admin_id, assigned_campus.id)

        business_id = _make_business(owner_id, other_campus)

        reviewer = db.session.get(User, admin_id)
        business = db.session.get(BusinessProfile, business_id)

        with pytest.raises(PermissionError):
            admin_services.reject_business(
                business=business,
                reviewer=reviewer,
                reason="Test rejection.",
            )

        db.session.refresh(business)
        assert business.status == "pending"
        assert business.rejection_reason is None