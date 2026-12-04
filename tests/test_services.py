"""Tests for Campus Services business logic."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.services import services


def _make_student(*, university=None, role="student", with_profile=True):
    suffix = uuid.uuid4().hex[:8]

    if university is None:
        university = University(
            slug=f"services-{suffix}",
            name=f"Services University {suffix}",
            short_name="SU",
        )
        db.session.add(university)
        db.session.flush()

    user = auth_services.create_user(
        email=f"services-{suffix}@example.com",
        password="testpass1234",
        display_name="Services Test Student",
    )
    user.role = role

    if with_profile:
        user.profile = StudentProfile(university_id=university.id)

    db.session.commit()
    return user, university


def _register_provider(user, **overrides):
    values = {
        "business_name": "Campus Tech Solutions",
        "description": "Student technology services.",
        "contact_phone": "08012345678",
    }
    values.update(overrides)
    return services.register_provider(user=user, **values)


def _create_listing(user, **overrides):
    values = {
        "title": "Laptop repair",
        "description": "Laptop diagnosis and repair.",
        "category": "repairs",
        "pricing_type": "fixed",
        "price": Decimal("5000.00"),
    }
    values.update(overrides)
    return services.create_listing(user=user, **values)


def _make_request(provider_user, customer_user, **listing_overrides):
    _register_provider(provider_user)
    listing = _create_listing(provider_user, **listing_overrides)
    service_request = services.create_request(
        user=customer_user,
        listing=listing,
        request_details="Please check my laptop.",
    )
    return listing, service_request


# Provider profiles


def test_student_can_register_provider_profile(app):
    with app.app_context():
        student, university = _make_student()

        provider = _register_provider(student)
        db.session.commit()

        assert provider.user_id == student.id
        assert provider.university_id == university.id
        assert provider.business_name == "Campus Tech Solutions"
        assert provider.status == "active"


def test_provider_registration_trims_text(app):
    with app.app_context():
        student, _ = _make_student()

        provider = _register_provider(
            student,
            business_name="  My Services  ",
            description="  Reliable student services.  ",
        )

        assert provider.business_name == "My Services"
        assert provider.description == "Reliable student services."


def test_student_cannot_register_two_provider_profiles(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)

        with pytest.raises(ValueError, match="already have"):
            _register_provider(student)


def test_non_student_cannot_register_provider(app):
    with app.app_context():
        moderator, _ = _make_student(role="moderator")

        with pytest.raises(ValueError, match="Only students"):
            _register_provider(moderator)


def test_student_without_university_profile_cannot_register_provider(app):
    with app.app_context():
        student, _ = _make_student(with_profile=False)

        with pytest.raises(ValueError, match="university profile"):
            _register_provider(student)


def test_provider_owner_can_update_profile(app):
    with app.app_context():
        student, _ = _make_student()
        provider = _register_provider(student)

        updated = services.update_provider(
            user=student,
            provider=provider,
            business_name="Updated Services",
            description="Updated description.",
            contact_phone="08099999999",
        )

        assert updated.business_name == "Updated Services"
        assert updated.description == "Updated description."
        assert updated.contact_phone == "08099999999"


def test_another_student_cannot_update_provider_profile(app):
    with app.app_context():
        owner, university = _make_student()
        another_student, _ = _make_student(university=university)
        provider = _register_provider(owner)

        with pytest.raises(PermissionError):
            services.update_provider(
                user=another_student,
                provider=provider,
                business_name="Hijacked profile",
                description="Not allowed.",
            )


# Service listings


def test_provider_can_create_fixed_price_listing(app):
    with app.app_context():
        student, university = _make_student()
        provider = _register_provider(student)

        listing = _create_listing(student)
        db.session.commit()

        assert listing.provider_id == provider.id
        assert listing.university_id == university.id
        assert listing.price == Decimal("5000.00")
        assert listing.currency == "NGN"
        assert listing.status == "active"
        assert listing.is_available is True


def test_provider_can_create_quote_based_listing(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)

        listing = _create_listing(
            student,
            pricing_type="quote",
            price=None,
        )

        assert listing.pricing_type == "quote"
        assert listing.price is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"category": "invalid-category"},
        {"pricing_type": "unknown"},
        {"pricing_type": "fixed", "price": None},
        {"pricing_type": "quote", "price": Decimal("1000.00")},
        {"pricing_type": "fixed", "price": Decimal("-1.00")},
        {"pricing_type": "fixed", "price": Decimal("10.999")},
        {"title": "   "},
        {"description": "   "},
    ],
)
def test_create_listing_rejects_invalid_fields(app, overrides):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)

        with pytest.raises(ValueError):
            _create_listing(student, **overrides)


def test_student_must_register_provider_before_creating_listing(app):
    with app.app_context():
        student, _ = _make_student()

        with pytest.raises(ValueError, match="provider profile"):
            _create_listing(student)


def test_listing_discovery_is_limited_to_students_university(app):
    with app.app_context():
        seller, university_a = _make_student()
        buyer, university_b = _make_student()

        _register_provider(seller)
        listing = _create_listing(seller)
        db.session.commit()

        assert university_a.id != university_b.id
        assert listing in services.list_listings(user=seller)
        assert listing not in services.list_listings(user=buyer)
        assert (
            services.get_listing_for_university(
                listing_id=listing.id,
                user=buyer,
            )
            is None
        )


def test_listing_search_and_category_filter(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)

        repair = _create_listing(student)
        design = _create_listing(
            student,
            title="Logo design",
            category="design",
            pricing_type="from",
            price=Decimal("3000.00"),
        )

        assert services.list_listings(
            user=student,
            category="repairs",
        ) == [repair]

        assert services.list_listings(
            user=student,
            search="Logo",
        ) == [design]


def test_provider_can_pause_and_reactivate_listing(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)
        listing = _create_listing(student)

        services.set_listing_status(
            user=student,
            listing=listing,
            status="paused",
        )
        assert listing.status == "paused"

        services.set_listing_status(
            user=student,
            listing=listing,
            status="active",
        )
        assert listing.status == "active"


def test_archived_listing_cannot_be_reactivated(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)
        listing = _create_listing(student)

        services.set_listing_status(
            user=student,
            listing=listing,
            status="archived",
        )

        with pytest.raises(ValueError, match="cannot be reactivated"):
            services.set_listing_status(
                user=student,
                listing=listing,
                status="active",
            )


def test_inactive_provider_cannot_reactivate_listing(app):
    with app.app_context():
        student, _ = _make_student()
        provider = _register_provider(student)
        listing = _create_listing(student)

        services.set_provider_status(
            user=student,
            provider=provider,
            status="inactive",
        )

        with pytest.raises(ValueError, match="Activate your provider"):
            services.set_listing_status(
                user=student,
                listing=listing,
                status="active",
            )


# Service requests


def test_student_can_request_another_students_service(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        listing, service_request = _make_request(
            provider_user,
            customer,
        )
        db.session.commit()

        assert service_request.listing_id == listing.id
        assert service_request.provider_id == listing.provider_id
        assert service_request.customer_id == customer.id
        assert service_request.university_id == university.id
        assert service_request.status == "pending"
        assert service_request.quoted_price == Decimal("5000.00")
        assert service_request.currency == "NGN"


def test_student_cannot_request_own_service(app):
    with app.app_context():
        student, _ = _make_student()
        _register_provider(student)
        listing = _create_listing(student)

        with pytest.raises(ValueError, match="own service"):
            services.create_request(
                user=student,
                listing=listing,
                request_details="I want my own service.",
            )


def test_student_cannot_request_service_from_another_university(app):
    with app.app_context():
        provider_user, _ = _make_student()
        customer, _ = _make_student()

        _register_provider(provider_user)
        listing = _create_listing(provider_user)

        with pytest.raises(ValueError, match="not currently available"):
            services.create_request(
                user=customer,
                listing=listing,
                request_details="Please help me.",
            )


def test_provider_can_accept_and_complete_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="accepted",
        )
        assert service_request.status == "accepted"

        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="completed",
        )

        assert service_request.status == "completed"
        assert service_request.completed_at is not None


def test_customer_can_cancel_pending_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        services.update_request_status(
            user=customer,
            service_request=service_request,
            status="cancelled",
        )

        assert service_request.status == "cancelled"


def test_customer_cannot_accept_own_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        with pytest.raises(PermissionError):
            services.update_request_status(
                user=customer,
                service_request=service_request,
                status="accepted",
            )


def test_unrelated_student_cannot_manage_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)
        stranger, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        with pytest.raises(PermissionError):
            services.update_request_status(
                user=stranger,
                service_request=service_request,
                status="cancelled",
            )


def test_request_lookup_is_limited_to_participants(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)
        stranger, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        assert services.get_request_for_user(
            request_id=service_request.id,
            user=customer,
        ) is not None

        assert services.get_request_for_user(
            request_id=service_request.id,
            user=provider_user,
        ) is not None

        assert services.get_request_for_user(
            request_id=service_request.id,
            user=stranger,
        ) is None


# Reviews and ratings


def test_customer_can_review_completed_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="accepted",
        )
        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="completed",
        )

        review = services.create_review(
            user=customer,
            service_request=service_request,
            rating=5,
            comment="Excellent service.",
        )
        db.session.commit()

        assert review.provider_id == service_request.provider_id
        assert review.customer_id == customer.id
        assert review.rating == 5
        assert review.comment == "Excellent service."


def test_customer_cannot_review_pending_request(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        with pytest.raises(ValueError, match="completed"):
            services.create_review(
                user=customer,
                service_request=service_request,
                rating=5,
            )


@pytest.mark.parametrize("rating", [0, 6, True, 3.5, "5"])
def test_review_rejects_invalid_rating(app, rating):
    with app.app_context():
        provider_user, university = _make_student()
        customer, _ = _make_student(university=university)

        _listing, service_request = _make_request(
            provider_user,
            customer,
        )

        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="accepted",
        )
        services.update_request_status(
            user=provider_user,
            service_request=service_request,
            status="completed",
        )

        with pytest.raises(ValueError, match="rating"):
            services.create_review(
                user=customer,
                service_request=service_request,
                rating=rating,
            )


def test_provider_rating_returns_average_and_count(app):
    with app.app_context():
        provider_user, university = _make_student()
        customer_one, _ = _make_student(university=university)
        customer_two, _ = _make_student(university=university)

        _register_provider(provider_user)
        listing = _create_listing(provider_user)

        for customer, rating in (
            (customer_one, 5),
            (customer_two, 3),
        ):
            service_request = services.create_request(
                user=customer,
                listing=listing,
                request_details="Please help.",
            )
            services.update_request_status(
                user=provider_user,
                service_request=service_request,
                status="accepted",
            )
            services.update_request_status(
                user=provider_user,
                service_request=service_request,
                status="completed",
            )
            services.create_review(
                user=customer,
                service_request=service_request,
                rating=rating,
            )

        result = services.get_provider_rating(
            provider_id=listing.provider_id,
            user=customer_one,
        )

        assert result == {"average": 4.0, "count": 2}
