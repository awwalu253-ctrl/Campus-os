"""Route tests for the student Marketplace."""

import uuid
from decimal import Decimal

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.marketplace import services
from app.marketplace.models import Product
from app.models import StudentProfile, University


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student(*, role="student", with_profile=True, university=None):
    suffix = uuid.uuid4().hex[:8]

    if university is None:
        university = University(
            slug=f"market-route-{suffix}",
            name=f"Marketplace University {suffix}",
            short_name=f"MU{suffix}",
        )
        db.session.add(university)
        db.session.flush()

    user = auth_services.create_user(
        email=f"market-route-{suffix}@example.com",
        password="testpass1234",
        display_name="Marketplace Test Student",
    )
    user.role = role

    if with_profile:
        user.profile = StudentProfile(university_id=university.id)

    db.session.commit()
    return user, university


def _make_product(user, **overrides):
    values = {
        "title": "Calculus textbook",
        "description": "A gently used textbook.",
        "category": "books",
        "price": Decimal("4500.00"),
        "stock_quantity": 3,
    }
    values.update(overrides)

    product = services.create_product(user=user, **values)
    db.session.commit()
    return product


@pytest.mark.parametrize("path", [
    "/marketplace/",
    "/marketplace/new",
    "/marketplace/mine",
    "/marketplace/not-real",
    "/marketplace/not-real/edit",
])
def test_marketplace_requires_login(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_marketplace_index_renders(app, client):
    with app.app_context():
        student, _ = _make_student()
        _make_product(student)
        student_id = student.id

    _login(client, student_id)
    response = client.get("/marketplace/")

    assert response.status_code == 200
    assert b"Calculus textbook" in response.data
    assert b"4,500.00" in response.data


def test_marketplace_new_form_renders(app, client):
    with app.app_context():
        student, _ = _make_student()
        student_id = student.id

    _login(client, student_id)
    response = client.get("/marketplace/new")

    assert response.status_code == 200
    assert b"Create a listing" in response.data
    assert b"Product name" in response.data


def test_marketplace_mine_renders(app, client):
    with app.app_context():
        student, _ = _make_student()
        _make_product(student, title="My own listing")
        student_id = student.id

    _login(client, student_id)
    response = client.get("/marketplace/mine")

    assert response.status_code == 200
    assert b"My own listing" in response.data


def test_marketplace_detail_renders(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)
        product = _make_product(seller)
        buyer_id = buyer.id
        product_id = product.id

    _login(client, buyer_id)
    response = client.get(f"/marketplace/{product_id}")

    assert response.status_code == 200
    assert b"Calculus textbook" in response.data


def test_marketplace_edit_form_renders_for_owner(app, client):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller, title="Editable textbook")
        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)
    response = client.get(f"/marketplace/{product_id}/edit")

    assert response.status_code == 200
    assert b"Edit listing" in response.data
    assert b"Editable textbook" in response.data


def test_marketplace_browse_is_university_scoped(app, client):
    with app.app_context():
        student_a, _ = _make_student()
        student_b, _ = _make_student()
        _make_product(student_a, title="University A item")
        _make_product(student_b, title="University B item")
        student_id = student_a.id

    _login(client, student_id)
    response = client.get("/marketplace/")

    assert response.status_code == 200
    assert b"University A item" in response.data
    assert b"University B item" not in response.data


def test_marketplace_detail_hides_other_university_listing(app, client):
    with app.app_context():
        seller, _ = _make_student()
        other_student, _ = _make_student()
        product = _make_product(seller)
        student_id = other_student.id
        product_id = product.id

    _login(client, student_id)
    response = client.get(f"/marketplace/{product_id}")

    assert response.status_code == 404


def test_marketplace_create_persists_listing(app, client):
    with app.app_context():
        student, university = _make_student()
        student_id = student.id
        university_id = university.id

    _login(client, student_id)
    response = client.post("/marketplace/new", data={
        "title": "Scientific calculator",
        "description": "A working scientific calculator.",
        "category": "electronics",
        "price": "12500.00",
        "stock_quantity": "2",
        "submit": "Save listing",
    })

    assert response.status_code == 302

    with app.app_context():
        product = Product.query.filter_by(
            title="Scientific calculator"
        ).one()
        assert product.seller_id == student_id
        assert product.university_id == university_id
        assert product.price == Decimal("12500.00")
        assert product.stock_quantity == 2


def test_marketplace_create_rejects_invalid_form(app, client):
    with app.app_context():
        student, _ = _make_student()
        student_id = student.id

    _login(client, student_id)
    response = client.post("/marketplace/new", data={
        "title": "",
        "description": "Description",
        "category": "books",
        "price": "100.00",
        "stock_quantity": "1",
    })

    assert response.status_code == 200
    assert b"Enter a product name." in response.data

    with app.app_context():
        assert Product.query.count() == 0


def test_marketplace_edit_rejects_non_owner(app, client):
    with app.app_context():
        seller, university = _make_student()
        another_student, _ = _make_student(university=university)
        product = _make_product(seller)
        student_id = another_student.id
        product_id = product.id

    _login(client, student_id)
    response = client.get(f"/marketplace/{product_id}/edit")

    assert response.status_code == 404


@pytest.mark.parametrize("path", [
    "/marketplace/",
    "/marketplace/new",
    "/marketplace/mine",
])
def test_marketplace_rejects_non_student_roles(app, client, path):
    with app.app_context():
        moderator, _ = _make_student(role="moderator")
        moderator_id = moderator.id

    _login(client, moderator_id)
    response = client.get(path)

    assert response.status_code == 403


def test_marketplace_redirects_student_without_profile(app, client):
    with app.app_context():
        student, _ = _make_student(with_profile=False)
        student_id = student.id

    _login(client, student_id)
    response = client.get("/marketplace/")

    assert response.status_code == 302
    assert "/onboarding/" in response.headers["Location"]


def test_marketplace_detail_hides_seller_phone_by_default(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        seller.phone = "08012345678"
        seller.marketplace_phone_public = False

        product = _make_product(seller)
        buyer_id = buyer.id
        product_id = product.id
        db.session.commit()

    _login(client, buyer_id)
    response = client.get(f"/marketplace/{product_id}")

    assert response.status_code == 200
    assert b"08012345678" not in response.data
    assert b"wa.me/" not in response.data


def test_marketplace_detail_shows_whatsapp_when_seller_opts_in(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        seller.phone = "08012345678"
        seller.marketplace_phone_public = True

        product = _make_product(seller)
        buyer_id = buyer.id
        product_id = product.id
        db.session.commit()

    _login(client, buyer_id)
    response = client.get(f"/marketplace/{product_id}")

    assert response.status_code == 200
    assert b"https://wa.me/2348012345678" in response.data
    assert b"Contact seller on WhatsApp" in response.data


def test_marketplace_detail_rejects_invalid_public_phone(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        seller.phone = "not-a-valid-number"
        seller.marketplace_phone_public = True

        product = _make_product(seller)
        buyer_id = buyer.id
        product_id = product.id
        db.session.commit()

    _login(client, buyer_id)
    response = client.get(f"/marketplace/{product_id}")

    assert response.status_code == 200
    assert b"wa.me/" not in response.data
    assert b"supported WhatsApp format" in response.data