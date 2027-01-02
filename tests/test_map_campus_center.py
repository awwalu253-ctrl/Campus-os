
"""Tests for the campus directory page and campus-specific map APIs."""

import uuid

import pytest

from app.auth import services as auth_services
from app.extensions import db
from app.models import University, Campus, StudentProfile
from app.maps.models import Location


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student_with_campus(
    *, uni_slug, uni_name, campus_slug, campus_name, lat, lng
):
    """Create a university, campus and student profile."""
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"{uni_slug}-{suffix}",
        name=f"{uni_name} {suffix}",
        short_name=uni_slug.upper(),
        state="Test",
        is_active=True,
    )
    db.session.add(university)
    db.session.flush()

    campus = Campus(
        university_id=university.id,
        slug=campus_slug,
        name=campus_name,
        lat=lat,
        lng=lng,
    )
    db.session.add(campus)
    db.session.flush()

    user = auth_services.create_user(
        email=f"student-{suffix}@example.com",
        password="testpass1234",
        display_name="Directory Test",
    )
    user.profile = StudentProfile(
        user_id=user.id,
        university_id=university.id,
        campus_id=campus.id,
    )
    db.session.add(user.profile)
    db.session.commit()

    return user.id


@pytest.fixture
def unilag_student(app):
    with app.app_context():
        return _make_student_with_campus(
            uni_slug="unilag",
            uni_name="University of Lagos",
            campus_slug="akoka",
            campus_name="Akoka Campus",
            lat=6.51821,
            lng=3.39556,
        )


@pytest.fixture
def unilorin_student(app):
    with app.app_context():
        return _make_student_with_campus(
            uni_slug="unilorin",
            uni_name="University of Ilorin",
            campus_slug="main",
            campus_name="Main Campus",
            lat=8.4826,
            lng=4.6736,
        )


@pytest.fixture
def no_coords_student(app):
    with app.app_context():
        return _make_student_with_campus(
            uni_slug="unn",
            uni_name="University of Nigeria",
            campus_slug="nsukka",
            campus_name="Nsukka Campus",
            lat=None,
            lng=None,
        )


def _assert_directory_rendered(response):
    """Assert the new directory interface is present."""
    assert response.status_code == 200

    body = response.data
    assert b"Campus Directory" in body
    assert b'id="map-search"' in body
    assert b'id="map-category"' in body
    assert b'id="location-results"' in body
    assert b'id="location-count"' in body
    assert b'id="pulse-results"' in body
    assert b"Suggest a location" in body
    assert b"js/map.js" in body

    return body


def test_map_page_for_unilag_student_shows_unilag_campus(
    client, unilag_student
):
    _login(client, unilag_student)

    response = client.get("/map/")
    body = _assert_directory_rendered(response)

    assert b"Akoka Campus" in body
    assert b"University of Lagos" in body


def test_map_page_for_unilorin_student_shows_unilorin_campus(
    client, unilorin_student
):
    _login(client, unilorin_student)

    response = client.get("/map/")
    body = _assert_directory_rendered(response)

    assert b"Main Campus" in body
    assert b"University of Ilorin" in body


def test_map_page_without_campus_coordinates_still_renders_directory(
    client, no_coords_student
):
    _login(client, no_coords_student)

    response = client.get("/map/")
    body = _assert_directory_rendered(response)

    assert b"Nsukka Campus" in body
    assert b"University of Nigeria" in body


def test_map_page_requires_auth(client):
    response = client.get("/map/")

    assert response.status_code == 302


def _add_location_to_campus(
    campus_id,
    name="Test Location",
    category="building",
    lat=8.5,
    lng=4.7,
    status="approved",
):
    """Insert a location using the project's WKT point convention."""
    wkt_point = f"SRID=4326;POINT({lng} {lat})"

    location = Location(
        campus_id=campus_id,
        name=name,
        category=category,
        point=wkt_point,
        source="admin",
        status=status,
    )
    db.session.add(location)
    db.session.flush()

    return location


def _make_student_with_scenario(
    app,
    *,
    uni_slug,
    campus_slug,
    lat,
    lng,
    with_location,
):
    """Create a student and campus for a directory rendering scenario."""
    with app.app_context():
        suffix = uuid.uuid4().hex[:8]

        university = University(
            slug=f"{uni_slug}-{suffix}",
            name=f"Test {uni_slug.upper()} {suffix}",
            short_name=uni_slug.upper(),
            state="Test",
            is_active=True,
        )
        db.session.add(university)
        db.session.flush()

        campus = Campus(
            university_id=university.id,
            slug=campus_slug,
            name=f"Test Campus {suffix}",
            lat=lat,
            lng=lng,
        )
        db.session.add(campus)
        db.session.flush()

        if with_location:
            _add_location_to_campus(campus.id)

        user = auth_services.create_user(
            email=f"scenario-{suffix}@example.com",
            password="testpass1234",
            display_name="Scenario Test",
        )
        user.profile = StudentProfile(
            user_id=user.id,
            university_id=university.id,
            campus_id=campus.id,
        )
        db.session.add(user.profile)
        db.session.commit()

        return {
            "user_id": user.id,
            "campus_id": campus.id,
            "campus_name": campus.name,
        }


def test_campus_with_coordinates_and_no_locations_shows_directory(
    app, client
):
    context = _make_student_with_scenario(
        app,
        uni_slug="scenario-b",
        campus_slug="main",
        lat=8.5,
        lng=4.7,
        with_location=False,
    )
    _login(client, context["user_id"])

    body = _assert_directory_rendered(client.get("/map/"))
    assert context["campus_name"].encode() in body


def test_campus_without_coordinates_but_with_locations_shows_directory(
    app, client
):
    context = _make_student_with_scenario(
        app,
        uni_slug="scenario-c",
        campus_slug="main",
        lat=None,
        lng=None,
        with_location=True,
    )
    _login(client, context["user_id"])

    body = _assert_directory_rendered(client.get("/map/"))
    assert context["campus_name"].encode() in body


def test_campus_without_coordinates_or_locations_shows_directory(
    app, client
):
    context = _make_student_with_scenario(
        app,
        uni_slug="scenario-d",
        campus_slug="main",
        lat=None,
        lng=None,
        with_location=False,
    )
    _login(client, context["user_id"])

    body = _assert_directory_rendered(client.get("/map/"))
    assert context["campus_name"].encode() in body


def test_directory_suggestion_link_points_to_suggestion_page(
    app, client
):
    context = _make_student_with_scenario(
        app,
        uni_slug="scenario-link",
        campus_slug="main",
        lat=None,
        lng=None,
        with_location=False,
    )
    _login(client, context["user_id"])

    body = _assert_directory_rendered(client.get("/map/"))

    assert b'href="/map/suggest"' in body


def test_campus_isolation_preserved(app, client):
    """A student must not see another campus's locations through the API."""
    with app.app_context():
        suffix = uuid.uuid4().hex[:8]

        university_a = University(
            slug=f"iso-a-{suffix}",
            name=f"Iso A {suffix}",
            short_name="ISOA",
            state="Test",
            is_active=True,
        )
        university_b = University(
            slug=f"iso-b-{suffix}",
            name=f"Iso B {suffix}",
            short_name="ISOB",
            state="Test",
            is_active=True,
        )
        db.session.add_all([university_a, university_b])
        db.session.flush()

        campus_a = Campus(
            university_id=university_a.id,
            slug="main",
            name="Campus A",
            lat=8.5,
            lng=4.7,
        )
        campus_b = Campus(
            university_id=university_b.id,
            slug="main",
            name="Campus B",
            lat=6.5,
            lng=3.4,
        )
        db.session.add_all([campus_a, campus_b])
        db.session.flush()

        _add_location_to_campus(campus_a.id, name="Location On A")
        _add_location_to_campus(campus_b.id, name="Location On B")

        user = auth_services.create_user(
            email=f"iso-{suffix}@example.com",
            password="testpass1234",
            display_name="Isolation Test",
        )
        user.profile = StudentProfile(
            user_id=user.id,
            university_id=university_a.id,
            campus_id=campus_a.id,
        )
        db.session.add(user.profile)
        db.session.commit()

        user_id = user.id

    _login(client, user_id)

    response = client.get("/map/api/locations")
    assert response.status_code == 200

    data = response.get_json()
    names = [location["name"] for location in data["locations"]]

    assert "Location On A" in names
    assert "Location On B" not in names


def test_map_status_element_present(client, unilag_student):
    _login(client, unilag_student)

    body = _assert_directory_rendered(client.get("/map/"))

    assert b'id="map-status"' in body
    assert b'class="map-status"' in body


def test_map_status_has_aria_attributes(client, unilag_student):
    _login(client, unilag_student)

    body = _assert_directory_rendered(client.get("/map/"))

    assert b'role="status"' in body
    assert b'aria-live="polite"' in body


def test_map_status_visible_on_initial_render(client, unilag_student):
    _login(client, unilag_student)

    body = _assert_directory_rendered(client.get("/map/"))

    marker = b'id="map-status"'
    start = body.index(marker)
    end = body.index(b">", start)
    opening_tag = body[start:end]

    assert b"hidden" not in opening_tag
    assert b'role="status"' in opening_tag
    assert b'aria-live="polite"' in opening_tag