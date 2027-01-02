"""Smoke tests for the campus directory page.

This test does NOT prove clustering works in the browser. It only verifies
that the server renders the script tag pointing at the vendored file.
Browser behavior (clusters, expansion, popups, keyboard) must be verified
manually per the acceptance checklist.
"""
import uuid

import pytest

from app.extensions import db
from app.models import Campus, University, StudentProfile
from app.auth import services as auth_services


def _make_campus_and_user(app):
    with app.app_context():
        suffix = uuid.uuid4().hex[:8]
        uni = University(
            slug=f"uni-{suffix}", name=f"Uni {suffix}",
            short_name="TU", state="Test",
        )
        db.session.add(uni); db.session.flush()
        campus = Campus(
            university_id=uni.id, slug=f"main-{suffix}",
            name=f"Campus {suffix}", lat=8.4920, lng=4.6736,
        )
        db.session.add(campus); db.session.flush()
        user = auth_services.create_user(
            email=f"map-smoke-{suffix}@example.com",
            password="testpass1234",
            display_name="Smoke Tester",
        )
        db.session.flush()
        profile = StudentProfile.query.filter_by(user_id=user.id).first()
        if profile is None:
            profile = StudentProfile(user_id=user.id)
            db.session.add(profile)
        profile.campus_id = campus.id
        profile.university_id = uni.id
        db.session.commit()
        return user.id


def _login(client, user_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = user_id
        sess["_fresh"] = True



def test_map_page_renders_campus_directory(app, client):
    with app.app_context():
        user_id = _make_campus_and_user(app)
        _login(client, user_id)

        response = client.get("/map/")
        assert response.status_code == 200

        body = response.get_data(as_text=True)

        assert "Campus Directory" in body
        assert 'id="map-search"' in body
        assert 'id="map-category"' in body
        assert 'id="location-results"' in body
        assert 'id="pulse-results"' in body
        assert "map.js" in body

        # The directory must not load the retired clustering library.
        assert "supercluster.min.js" not in body
        assert "mapbox" not in body.lower()



def test_api_locations_returns_all_locations_without_clustering(app, client):
    """Server-side is clustering-agnostic: it returns all matching locations."""
    from app.maps.services import create_location
    with app.app_context():
        uid = _make_campus_and_user(app)
        _login(client, uid)
        # Look up user's campus to seed a handful of locations.
        profile = StudentProfile.query.filter_by(user_id=uid).first()
        campus_id = profile.campus_id
        for i in range(5):
            create_location(
                campus_id=campus_id,
                name=f"Test Loc {i}",
                category="library",
                lat=8.4920 + i * 0.0001,
                lng=4.6736 + i * 0.0001,
                source="admin",
                status="approved",
            )
        db.session.commit()

        rv = client.get("/map/api/locations")
        assert rv.status_code == 200
        data = rv.get_json()
        names = {loc["name"] for loc in data.get("locations", [])}
        for i in range(5):
            assert f"Test Loc {i}" in names