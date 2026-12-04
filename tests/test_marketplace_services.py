"""Tests for Marketplace listing services."""

import uuid
from decimal import Decimal

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.marketplace import services
from app.marketplace.models import Product
from app.models import StudentProfile, University


def _make_student(*, role="student", with_profile=True):
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"market-{suffix}",
        name=f"Marketplace University {suffix}",
        short_name=f"MU{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"market-{suffix}@example.com",
        password="testpass1234",
        display_name="Marketplace Test Student",
    )
    user.role = role

    if with_profile:
        # campus_id is intentionally omitted: it is optional.
        user.profile = StudentProfile(university_id=university.id)

    db.session.commit()
    return user, university


def _create_listing(user, **overrides):
    values = {
        "title": "Calculus textbook",
        "description": "A gently used textbook.",
        "category": "books",
        "price": Decimal("4500.00"),
        "stock_quantity": 3,
    }
    values.update(overrides)
    return services.create_product(user=user, **values)


def test_create_product_allows_student_without_campus(app):
    with app.app_context():
        student, university = _make_student()

        assert student.profile.campus_id is None

        product = _create_listing(
            student,
            title="  Calculus textbook  ",
            description="  A gently used textbook.  ",
        )
        db.session.commit()

        assert product.seller_id == student.id
        assert product.university_id == university.id
        assert product.title == "Calculus textbook"
        assert product.description == "A gently used textbook."
        assert product.price == Decimal("4500.00")
        assert product.status == "active"
        assert product.image_keys == []


def test_zero_stock_product_starts_sold_out(app):
    with app.app_context():
        student, _university = _make_student()

        product = _create_listing(student, stock_quantity=0)

        assert product.status == "sold_out"


def test_marketplace_listing_is_scoped_to_students_university(app):
    with app.app_context():
        seller, _university_a = _make_student()
        buyer, _university_b = _make_student()

        product = _create_listing(seller)
        db.session.commit()

        assert product in services.list_products(user=seller)
        assert product not in services.list_products(user=buyer)
        assert (
            services.get_product_for_university(
                product_id=product.id,
                user=buyer,
            )
            is None
        )


def test_only_listing_owner_can_update_product(app):
    with app.app_context():
        seller, _university = _make_student()
        another_student, _same_university = _make_student()

        # Put both students in the same university.
        another_student.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller)

        with pytest.raises(PermissionError):
            services.update_product(
                user=another_student,
                product=product,
                title="Changed title",
                description="Changed description",
                category="books",
                price=Decimal("1000.00"),
                stock_quantity=2,
            )


@pytest.mark.parametrize(
    "overrides",
    [
        {"category": "not-a-category"},
        {"price": Decimal("-1.00")},
        {"price": Decimal("10.999")},
        {"stock_quantity": -1},
        {"stock_quantity": 10001},
        {"title": "   "},
        {"description": "   "},
    ],
)
def test_create_product_rejects_invalid_listing_fields(app, overrides):
    with app.app_context():
        student, _university = _make_student()

        with pytest.raises(ValueError):
            _create_listing(student, **overrides)


def test_non_student_cannot_create_listing(app):
    with app.app_context():
        moderator, _university = _make_student(role="moderator")

        with pytest.raises(ValueError, match="Only students"):
            _create_listing(moderator)


def test_student_without_university_profile_cannot_create_listing(app):
    with app.app_context():
        student, _university = _make_student(with_profile=False)

        with pytest.raises(ValueError, match="university profile"):
            _create_listing(student)


def test_seller_can_list_own_products(app):
    with app.app_context():
        seller, _university = _make_student()
        product = _create_listing(seller)
        db.session.commit()

        products = services.list_seller_products(user=seller)

        assert len(products) == 1
        assert products[0].id == product.id
