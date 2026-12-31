"""Route tests for the student Marketplace."""

import uuid
from decimal import Decimal

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.marketplace import services
from app.marketplace.models import BusinessProfile, Product
from app.models import StudentProfile, University
from datetime import datetime, timezone
from io import BytesIO

def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True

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
    else:
        business.status = "approved"

    db.session.commit()
    return business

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

    business = _approved_business(user)

    product = services.create_product(
        user=user,
        business=business,
        **values,
    )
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
        _approved_business(student)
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
        _approved_business(student)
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
        _approved_business(student)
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

def test_marketplace_owner_can_permanently_delete_listing(
    app, client, monkeypatch
):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(
            seller,
            title="Listing to delete",
        )
        product.image_keys = [
            "marketplace/test/photo-one.webp",
            "marketplace/test/photo-two.webp",
        ]
        db.session.commit()

        seller_id = seller.id
        product_id = product.id
        image_keys = list(product.image_keys)

    deleted_keys = []

    def fake_delete_images(keys):
        # Verify the database deletion has already committed.
        assert Product.query.filter_by(id=product_id).one_or_none() is None
        deleted_keys.extend(keys)

    monkeypatch.setattr(
        "app.marketplace.routes.storage.delete_images",
        fake_delete_images,
    )

    _login(client, seller_id)
    response = client.post(
        f"/marketplace/{product_id}/delete",
        data={"submit": "Delete listing"},
    )

    assert response.status_code == 302
    assert "/marketplace/mine" in response.headers["Location"]
    assert deleted_keys == image_keys

    with app.app_context():
        assert Product.query.filter_by(id=product_id).one_or_none() is None


def test_marketplace_non_owner_cannot_delete_listing(app, client):
    with app.app_context():
        seller, university = _make_student()
        another_student, _ = _make_student(university=university)
        product = _make_product(seller)

        student_id = another_student.id
        product_id = product.id

    _login(client, student_id)
    response = client.post(
        f"/marketplace/{product_id}/delete",
        data={"submit": "Delete listing"},
    )

    assert response.status_code == 404

    with app.app_context():
        assert Product.query.filter_by(id=product_id).one_or_none() is not None


def test_marketplace_cannot_delete_another_university_listing(app, client):
    with app.app_context():
        seller, _ = _make_student()
        another_student, _ = _make_student()
        product = _make_product(seller)

        student_id = another_student.id
        product_id = product.id

    _login(client, student_id)
    response = client.post(
        f"/marketplace/{product_id}/delete",
        data={"submit": "Delete listing"},
    )

    assert response.status_code == 404

    with app.app_context():
        assert Product.query.filter_by(id=product_id).one_or_none() is not None


def test_marketplace_delete_rejects_get_request(app, client):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller)
        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)
    response = client.get(f"/marketplace/{product_id}/delete")

    assert response.status_code == 405

    with app.app_context():
        assert Product.query.filter_by(id=product_id).one_or_none() is not None


def test_marketplace_owner_can_delete_listing_without_photos(
    app, client, monkeypatch
):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller)
        seller_id = seller.id
        product_id = product.id

    deleted_keys = []

    monkeypatch.setattr(
        "app.marketplace.routes.storage.delete_images",
        lambda keys: deleted_keys.extend(keys),
    )

    _login(client, seller_id)
    response = client.post(
        f"/marketplace/{product_id}/delete",
        data={"submit": "Delete listing"},
    )

    assert response.status_code == 302
    assert deleted_keys == []

    with app.app_context():
        assert Product.query.filter_by(id=product_id).one_or_none() is None

@pytest.mark.parametrize(
    ("action", "initial_status", "expected_status", "extra_data"),
    [
        ("pause", "active", "paused", {}),
        ("resume", "paused", "active", {}),
        ("mark-sold", "active", "sold_out", {}),
        ("archive", "active", "archived", {}),
        ("restock", "sold_out", "active", {"quantity": "7"}),
    ],
)
def test_marketplace_seller_status_actions(
    app,
    client,
    action,
    initial_status,
    expected_status,
    extra_data,
):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller)
        product.status = initial_status
        if initial_status == "sold_out":
            product.stock_quantity = 0
        db.session.commit()

        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)

    response = client.post(
        f"/marketplace/{product_id}/{action}",
        data={"submit": "Confirm", **extra_data},
    )

    assert response.status_code == 302

    with app.app_context():
        updated = db.session.get(Product, product_id)
        assert updated.status == expected_status

        if action == "mark-sold":
            assert updated.stock_quantity == 0
        elif action == "restock":
            assert updated.stock_quantity == 7


def test_marketplace_non_owner_cannot_pause_listing(app, client):
    with app.app_context():
        seller, university = _make_student()
        another_student, _ = _make_student(university=university)
        product = _make_product(seller)

        student_id = another_student.id
        product_id = product.id

    _login(client, student_id)

    response = client.post(
        f"/marketplace/{product_id}/pause",
        data={"submit": "Confirm"},
    )

    assert response.status_code == 404

    with app.app_context():
        product = db.session.get(Product, product_id)
        assert product.status == "active"


@pytest.mark.parametrize(
    "action",
    ["pause", "resume", "mark-sold", "archive", "restock"],
)
def test_marketplace_status_actions_reject_get(app, client, action):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller)
        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)

    response = client.get(
        f"/marketplace/{product_id}/{action}"
    )

    assert response.status_code == 405

def test_marketplace_saved_page_renders_saved_listing(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)
        product = _make_product(seller, title="Saved physics textbook")

        services.save_product(user=buyer, product=product)
        db.session.commit()

        buyer_id = buyer.id

    _login(client, buyer_id)
    response = client.get("/marketplace/saved")

    assert response.status_code == 200
    assert b"Saved physics textbook" in response.data


def test_marketplace_student_can_save_and_unsave_listing(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)
        product = _make_product(seller, title="Book to save")

        buyer_id = buyer.id
        product_id = product.id

    _login(client, buyer_id)

    save_response = client.post(
        f"/marketplace/{product_id}/save",
        data={"submit": "Save listing"},
    )
    assert save_response.status_code == 302

    saved_response = client.get("/marketplace/saved")
    assert saved_response.status_code == 200
    assert b"Book to save" in saved_response.data

    unsave_response = client.post(
        f"/marketplace/{product_id}/unsave",
        data={"submit": "Remove saved"},
    )
    assert unsave_response.status_code == 302

    saved_response = client.get("/marketplace/saved")
    assert saved_response.status_code == 200
    assert b"Book to save" not in saved_response.data


def test_marketplace_student_cannot_save_own_listing(app, client):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller, title="Seller's own book")
        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)

    response = client.post(
        f"/marketplace/{product_id}/save",
        data={"submit": "Save listing"},
    )

    assert response.status_code == 302

    with app.app_context():
        assert db.session.query(
            services.MarketplaceSavedItem
        ).filter_by(
            user_id=seller_id,
            product_id=product_id,
        ).count() == 0

def test_marketplace_student_cannot_save_other_university_listing(app, client):
    with app.app_context():
        seller, _ = _make_student()
        buyer, _ = _make_student()
        product = _make_product(seller)

        buyer_id = buyer.id
        product_id = product.id

    _login(client, buyer_id)

    response = client.post(
        f"/marketplace/{product_id}/save",
        data={"submit": "Save listing"},
    )

    assert response.status_code == 404


def test_marketplace_saved_page_rejects_non_student_roles(app, client):
    with app.app_context():
        moderator, _ = _make_student(role="moderator")
        moderator_id = moderator.id

    _login(client, moderator_id)
    response = client.get("/marketplace/saved")

    assert response.status_code == 403


def test_marketplace_save_and_unsave_reject_get_requests(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)
        product = _make_product(seller)

        buyer_id = buyer.id
        product_id = product.id

    _login(client, buyer_id)

    save_response = client.get(
        f"/marketplace/{product_id}/save"
    )
    unsave_response = client.get(
        f"/marketplace/{product_id}/unsave"
    )

    assert save_response.status_code == 405
    assert unsave_response.status_code == 405


@pytest.mark.parametrize(
    ("stock_quantity", "expected_status"),
    [
        (3, "active"),
        (0, "sold_out"),
    ],
)
def test_marketplace_owner_can_unarchive_listing(
    app,
    client,
    stock_quantity,
    expected_status,
):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(
            seller,
            stock_quantity=stock_quantity,
        )
        product.status = "archived"
        db.session.commit()

        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)

    response = client.post(
        f"/marketplace/{product_id}/unarchive",
        data={"submit": "Restore listing"},
    )

    assert response.status_code == 302

    with app.app_context():
        updated = db.session.get(Product, product_id)
        assert updated.status == expected_status


def test_marketplace_non_owner_cannot_unarchive_listing(app, client):
    with app.app_context():
        seller, university = _make_student()
        another_student, _ = _make_student(university=university)
        product = _make_product(seller)
        product.status = "archived"
        db.session.commit()

        student_id = another_student.id
        product_id = product.id

    _login(client, student_id)

    response = client.post(
        f"/marketplace/{product_id}/unarchive",
        data={"submit": "Restore listing"},
    )

    assert response.status_code == 404

    with app.app_context():
        updated = db.session.get(Product, product_id)
        assert updated.status == "archived"


def test_marketplace_unarchive_rejects_get_request(app, client):
    with app.app_context():
        seller, _ = _make_student()
        product = _make_product(seller)
        product.status = "archived"
        db.session.commit()

        seller_id = seller.id
        product_id = product.id

    _login(client, seller_id)

    response = client.get(
        f"/marketplace/{product_id}/unarchive"
    )

    assert response.status_code == 405

    with app.app_context():
        updated = db.session.get(Product, product_id)
        assert updated.status == "archived"

def test_marketplace_business_storefront_renders(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        business = _approved_business(seller)

        _make_product(
            seller,
            title="Storefront physics textbook",
        )

        buyer_id = buyer.id
        business_id = business.id

    _login(client, buyer_id)

    response = client.get(
        f"/marketplace/business/{business_id}"
    )

    assert response.status_code == 200
    assert b"Test Campus Store" in response.data
    assert b"Storefront physics textbook" in response.data
    assert b"Products" in response.data


def test_marketplace_business_storefront_hides_other_university(app, client):
    with app.app_context():
        seller, _ = _make_student()
        another_student, _ = _make_student()

        business = _approved_business(seller)

        student_id = another_student.id
        business_id = business.id

    _login(client, student_id)

    response = client.get(
        f"/marketplace/business/{business_id}"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "status",
    ["pending", "rejected", "suspended"],
)
def test_marketplace_business_storefront_hides_unapproved_business(
    app, client, status
):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        business = _approved_business(seller)
        business.status = status
        db.session.commit()

        buyer_id = buyer.id
        business_id = business.id

    _login(client, buyer_id)

    response = client.get(
        f"/marketplace/business/{business_id}"
    )

    assert response.status_code == 404


def test_marketplace_business_storefront_only_shows_public_active_products(
    app, client
):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        business = _approved_business(seller)

        _make_product(
            seller,
            title="Visible storefront product",
        )

        paused_product = _make_product(
            seller,
            title="Paused storefront product",
        )
        paused_product.status = "paused"

        hidden_product = _make_product(
            seller,
            title="Hidden storefront product",
        )
        hidden_product.moderation_status = "hidden"

        db.session.commit()

        buyer_id = buyer.id
        business_id = business.id

    _login(client, buyer_id)

    response = client.get(
        f"/marketplace/business/{business_id}"
    )

    assert response.status_code == 200
    assert b"Visible storefront product" in response.data
    assert b"Paused storefront product" not in response.data
    assert b"Hidden storefront product" not in response.data


def test_marketplace_business_storefront_renders_when_empty(app, client):
    with app.app_context():
        seller, university = _make_student()
        buyer, _ = _make_student(university=university)

        business = _approved_business(seller)

        buyer_id = buyer.id
        business_id = business.id

    _login(client, buyer_id)

    response = client.get(
        f"/marketplace/business/{business_id}"
    )

    assert response.status_code == 200
    assert b"Test Campus Store" in response.data
    assert b"No active listings yet" in response.data


def test_marketplace_business_dashboard_renders(app, client):
    with app.app_context():
        seller, _ = _make_student()
        business = _approved_business(seller)
        seller_id = seller.id

    _login(client, seller_id)

    response = client.get("/marketplace/business")

    assert response.status_code == 200
    assert b"My business" in response.data
    assert b"Test Campus Store" in response.data
    assert b"Business logo" in response.data
    assert b"Edit details" in response.data


def test_marketplace_business_edit_get_prefills_existing_details(
    app, client
):
    with app.app_context():
        seller, _ = _make_student()
        business = _approved_business(seller)
        business.description = "Existing business description"
        business.location = "Main campus"
        db.session.commit()

        seller_id = seller.id

    _login(client, seller_id)

    response = client.get("/marketplace/business/edit")

    assert response.status_code == 200
    assert b"Edit business profile" in response.data
    assert b"Test Campus Store" in response.data
    assert b"Existing business description" in response.data
    assert b"Main campus" in response.data


def test_marketplace_business_edit_updates_profile(app, client):
    with app.app_context():
        seller, _ = _make_student()
        _approved_business(seller)
        seller_id = seller.id

    _login(client, seller_id)

    response = client.post(
        "/marketplace/business/edit",
        data={
            "name": "Updated Campus Shop",
            "category": "books_and_stationery",
            "phone_number": "08087654321",
            "whatsapp_number": "08087654321",
            "description": "Books and stationery for students",
            "location": "Student centre",
            "campus_id": "",
        },
    )

    assert response.status_code == 302

    with app.app_context():
        business = BusinessProfile.query.filter_by(
            owner_id=seller_id
        ).first()

        assert business.name == "Updated Campus Shop"
        assert business.category == "books_and_stationery"
        assert business.phone_number == "08087654321"
        assert business.whatsapp_number == "08087654321"
        assert business.description == "Books and stationery for students"
        assert business.location == "Student centre"
        assert business.status == "approved"


def test_marketplace_business_rejected_edit_resubmits_for_review(
    app, client
):
    with app.app_context():
        seller, _ = _make_student()
        business = _approved_business(seller)

        business.status = "rejected"
        business.rejection_reason = "Please update your business details."
        business.reviewed_by = seller.id
        business.reviewed_at = datetime.now(timezone.utc)
        db.session.commit()

        seller_id = seller.id

    _login(client, seller_id)

    response = client.post(
        "/marketplace/business/edit",
        data={
            "name": "Corrected Campus Store",
            "category": "other",
            "phone_number": "08012345678",
            "whatsapp_number": "",
            "description": "",
            "location": "",
            "campus_id": "",
        },
    )

    assert response.status_code == 302

    with app.app_context():
        business = BusinessProfile.query.filter_by(
            owner_id=seller_id
        ).first()

        assert business.name == "Corrected Campus Store"
        assert business.status == "pending"
        assert business.reviewed_by is None
        assert business.reviewed_at is None
        assert business.rejection_reason is None
        assert business.submitted_at is not None


def test_marketplace_business_logo_upload_replaces_old_logo(
    app, client, monkeypatch
):
    with app.app_context():
        seller, _ = _make_student()
        business = _approved_business(seller)
        business.logo_key = "old/business-logo.webp"
        db.session.commit()

        seller_id = seller.id
        business_id = business.id

    _login(client, seller_id)

    monkeypatch.setattr(
        "app.marketplace.routes.storage.prepare_uploads",
        lambda files: [b"prepared-logo"],
    )

    monkeypatch.setattr(
        "app.marketplace.routes.storage.upload_business_logo",
        lambda image, university_id, business_id: (
            "new/business-logo.webp"
        ),
    )

    deleted_keys = []

    monkeypatch.setattr(
        "app.marketplace.routes.storage.delete_images",
        lambda keys: deleted_keys.extend(keys),
    )

    response = client.post(
        "/marketplace/business/logo",
        data={
            "logo": (BytesIO(b"fake image data"), "logo.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    assert deleted_keys == ["old/business-logo.webp"]

    with app.app_context():
        updated = db.session.get(BusinessProfile, business_id)
        assert updated.logo_key == "new/business-logo.webp"
