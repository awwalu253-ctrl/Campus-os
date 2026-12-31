"""Tests for Marketplace listing services."""

import uuid
from decimal import Decimal

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.marketplace import services
from app.marketplace.models import BusinessProfile, Product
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

def _approved_business(user):
    business = BusinessProfile.query.filter_by(
        owner_id=user.id
    ).first()

    if business is None:
        business = BusinessProfile(
            owner_id=user.id,
            university_id=user.profile.university_id,
            name="Test Campus Store",
            category="other",
            phone_number="08012345678",
            status="approved",
        )
        db.session.add(business)
        db.session.flush()
    else:
        business.status = "approved"

    return business

def _create_listing(user, **overrides):
    values = {
        "title": "Calculus textbook",
        "description": "A gently used textbook.",
        "category": "books",
        "price": Decimal("4500.00"),
        "stock_quantity": 3,
    }
    values.update(overrides)

    business = None
    if user.profile is not None:
        business = _approved_business(user)

    return services.create_product(
        user=user,
        business=business,
        **values,
    )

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

def test_pause_product(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller)

        services.pause_product(user=seller, product=product)

        assert product.status == "paused"


def test_resume_paused_product(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller)
        product.status = "paused"

        services.resume_product(user=seller, product=product)

        assert product.status == "active"


def test_cannot_resume_paused_product_without_stock(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller, stock_quantity=0)
        product.status = "paused"

        with pytest.raises(ValueError, match="available stock"):
            services.resume_product(user=seller, product=product)


def test_mark_product_sold(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller)

        services.mark_product_sold(user=seller, product=product)

        assert product.status == "sold_out"
        assert product.stock_quantity == 0


def test_restock_product(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller, stock_quantity=0)

        services.restock_product(
            user=seller,
            product=product,
            quantity=5,
        )

        assert product.status == "active"
        assert product.stock_quantity == 5


@pytest.mark.parametrize("quantity", [0, -1, 10001, True, 1.5])
def test_restock_product_rejects_invalid_quantity(app, quantity):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller, stock_quantity=0)

        with pytest.raises(ValueError):
            services.restock_product(
                user=seller,
                product=product,
                quantity=quantity,
            )


def test_archive_product(app):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller)

        services.archive_product(user=seller, product=product)

        assert product.status == "archived"


def test_only_owner_can_pause_product(app):
    with app.app_context():
        seller, _ = _make_student()
        another_student, _ = _make_student()
        product = _create_listing(seller)

        with pytest.raises(PermissionError):
            services.pause_product(
                user=another_student,
                product=product,
            )


@pytest.mark.parametrize(
    ("initial_status", "expected_status"),
    [
        ("paused", "paused"),
        ("sold_out", "sold_out"),
        ("active", "sold_out"),
    ],
)
def test_update_product_preserves_availability_rules(
    app,
    initial_status,
    expected_status,
):
    with app.app_context():
        seller, _ = _make_student()
        product = _create_listing(seller, stock_quantity=3)
        product.status = initial_status

        services.update_product(
            user=seller,
            product=product,
            title="Updated textbook",
            description="Updated description.",
            category="books",
            price=Decimal("5000.00"),
            stock_quantity=0 if initial_status == "active" else 5,
        )

        assert product.status == expected_status

def test_student_can_save_and_unsave_product(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller)
        db.session.commit()

        services.save_product(user=buyer, product=product)
        db.session.commit()

        saved_products = services.list_saved_products(user=buyer)
        assert [item.id for item in saved_products] == [product.id]

        # Saving twice should not create duplicate saved records.
        services.save_product(user=buyer, product=product)
        db.session.commit()

        saved_products = services.list_saved_products(user=buyer)
        assert [item.id for item in saved_products] == [product.id]

        services.unsave_product(user=buyer, product_id=product.id)
        db.session.commit()

        assert services.list_saved_products(user=buyer) == []


def test_student_cannot_save_own_product(app):
    with app.app_context():
        seller, _university = _make_student()
        product = _create_listing(seller)

        with pytest.raises(ValueError, match="cannot save your own listing"):
            services.save_product(user=seller, product=product)


@pytest.mark.parametrize(
    ("stock_quantity", "moderation_status"),
    [
        (0, "visible"),
        (3, "hidden"),
        (3, "removed"),
    ],
)
def test_student_cannot_save_unavailable_or_moderated_product(
    app,
    stock_quantity,
    moderation_status,
):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=stock_quantity)
        product.moderation_status = moderation_status
        db.session.commit()

        with pytest.raises(ValueError):
            services.save_product(user=buyer, product=product)


def test_saved_products_are_scoped_to_users_university(app):
    with app.app_context():
        seller, _university_a = _make_student()
        buyer, _university_b = _make_student()

        product = _create_listing(seller)
        db.session.commit()

        with pytest.raises(
            PermissionError,
            match="does not belong to your university",
        ):
            services.save_product(user=buyer, product=product)

        assert services.list_saved_products(user=buyer) == []


@pytest.mark.parametrize(
    ("stock_quantity", "expected_status"),
    [
        (3, "active"),
        (0, "sold_out"),
    ],
)
def test_unarchive_product_restores_status_based_on_stock(
    app,
    stock_quantity,
    expected_status,
):
    with app.app_context():
        seller, _university = _make_student()
        product = _create_listing(seller, stock_quantity=stock_quantity)
        product.status = "archived"

        services.unarchive_product(user=seller, product=product)

        assert product.status == expected_status


@pytest.mark.parametrize("moderation_status", ["hidden", "removed"])
def test_unarchive_does_not_override_moderation_status(
    app,
    moderation_status,
):
    with app.app_context():
        seller, _university = _make_student()
        product = _create_listing(seller)
        product.status = "archived"
        product.moderation_status = moderation_status

        services.unarchive_product(user=seller, product=product)

        assert product.status == "active"
        assert product.moderation_status == moderation_status


def test_only_owner_can_unarchive_product(app):
    with app.app_context():
        seller, _university = _make_student()
        another_student, _other_university = _make_student()

        product = _create_listing(seller)
        product.status = "archived"

        with pytest.raises(PermissionError):
            services.unarchive_product(
                user=another_student,
                product=product,
            )


# ---------------------------------------------------------------------
# Shopping cart
# ---------------------------------------------------------------------

def test_get_or_create_cart_persists_for_student(app):
    with app.app_context():
        student, _university = _make_student()

        first_cart = services.get_or_create_cart(user=student)
        db.session.commit()

        second_cart = services.get_or_create_cart(user=student)

        assert first_cart.id == second_cart.id
        assert second_cart.user_id == student.id


def test_add_to_cart_and_increase_quantity(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=5)
        db.session.commit()

        first_item = services.add_to_cart(
            user=buyer,
            product_id=product.id,
            quantity=1,
        )
        db.session.commit()

        second_item = services.add_to_cart(
            user=buyer,
            product_id=product.id,
            quantity=2,
        )
        db.session.commit()

        assert first_item.id == second_item.id
        assert second_item.quantity == 3


def test_student_cannot_add_own_listing_to_cart(app):
    with app.app_context():
        seller, _university = _make_student()
        product = _create_listing(seller)
        db.session.commit()

        with pytest.raises(ValueError, match="own listing"):
            services.add_to_cart(
                user=seller,
                product_id=product.id,
            )


def test_student_cannot_add_another_university_product_to_cart(app):
    with app.app_context():
        seller, _university_a = _make_student()
        buyer, _university_b = _make_student()

        product = _create_listing(seller)
        db.session.commit()

        with pytest.raises(ValueError, match="unavailable"):
            services.add_to_cart(
                user=buyer,
                product_id=product.id,
            )


@pytest.mark.parametrize(
    ("stock_quantity", "status", "moderation_status"),
    [
        (0, "sold_out", "visible"),
        (3, "paused", "visible"),
        (3, "active", "hidden"),
        (3, "active", "removed"),
    ],
)
def test_student_cannot_add_unavailable_product_to_cart(
    app,
    stock_quantity,
    status,
    moderation_status,
):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=stock_quantity)
        product.status = status
        product.moderation_status = moderation_status
        db.session.commit()

        with pytest.raises(ValueError):
            services.add_to_cart(
                user=buyer,
                product_id=product.id,
            )


def test_cart_quantity_cannot_exceed_available_stock(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=3)
        db.session.commit()

        with pytest.raises(ValueError, match="Only 3"):
            services.add_to_cart(
                user=buyer,
                product_id=product.id,
                quantity=4,
            )


def test_student_can_update_cart_quantity(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=5)
        db.session.commit()

        services.add_to_cart(
            user=buyer,
            product_id=product.id,
            quantity=1,
        )
        db.session.commit()

        item = services.update_cart_quantity(
            user=buyer,
            product_id=product.id,
            quantity=4,
        )
        db.session.commit()

        assert item.quantity == 4


def test_student_cannot_update_cart_quantity_above_stock(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=2)
        db.session.commit()

        services.add_to_cart(
            user=buyer,
            product_id=product.id,
        )
        db.session.commit()

        with pytest.raises(ValueError, match="Only 2"):
            services.update_cart_quantity(
                user=buyer,
                product_id=product.id,
                quantity=3,
            )


def test_student_can_remove_cart_item(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller)
        db.session.commit()

        services.add_to_cart(
            user=buyer,
            product_id=product.id,
        )
        db.session.commit()

        services.remove_from_cart(
            user=buyer,
            product_id=product.id,
        )
        db.session.commit()

        _cart, items = services.get_cart_contents(user=buyer)

        assert items == []


def test_checkout_rejects_empty_cart(app):
    with app.app_context():
        student, _university = _make_student()

        with pytest.raises(ValueError, match="cart is empty"):
            services.validate_cart_for_checkout(user=student)


def test_checkout_revalidates_product_stock(app):
    with app.app_context():
        seller, _university = _make_student()
        buyer, _other_university = _make_student()

        buyer.profile.university_id = seller.profile.university_id
        db.session.commit()

        product = _create_listing(seller, stock_quantity=3)
        db.session.commit()

        services.add_to_cart(
            user=buyer,
            product_id=product.id,
            quantity=3,
        )
        db.session.commit()

        product.stock_quantity = 1
        db.session.commit()

        with pytest.raises(ValueError, match="only has"):
            services.validate_cart_for_checkout(user=buyer)
