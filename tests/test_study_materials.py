
"""Route tests for Study materials management."""

import uuid

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.study.models import StudyCourse, StudyMaterial


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student_and_course():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"study-material-{suffix}",
        name=f"Study Material University {suffix}",
        short_name=f"SMU{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"study-material-{suffix}@example.com",
        password="testpass1234",
        display_name="Study Material Student",
    )
    user.role = "student"
    user.profile = StudentProfile(university_id=university.id)

    course = StudyCourse(
        user_id=user.id,
        university_id=university.id,
        title="Introduction to Computing",
        course_code="CSC101",
    )

    db.session.add(course)
    db.session.commit()

    return user, course


def _make_material(user, course, title="Introduction to Python",
                   content="Variables, functions, and data types."):
    material = StudyMaterial(
        user_id=user.id,
        university_id=course.university_id,
        course_id=course.id,
        title=title,
        content=content,
    )
    db.session.add(material)
    db.session.commit()
    return material


def test_course_page_searches_material_title(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        _make_material(
            student,
            course,
            title="Python Variables",
            content="A note about programming.",
        )
        _make_material(
            student,
            course,
            title="Database Basics",
            content="Relational database concepts.",
        )
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(
        f"/study/courses/{course_id}?q=Python"
    )

    assert response.status_code == 200
    assert b"Python Variables" in response.data
    assert b"Database Basics" not in response.data


def test_course_page_searches_material_content(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        _make_material(
            student,
            course,
            title="Week One",
            content="Understanding relational databases.",
        )
        _make_material(
            student,
            course,
            title="Week Two",
            content="Introduction to networking.",
        )
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(
        f"/study/courses/{course_id}?q=relational"
    )

    assert response.status_code == 200
    assert b"Week One" in response.data
    assert b"Week Two" not in response.data


def test_course_search_with_no_matches_shows_empty_state(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        _make_material(student, course)
        student_id = student.id
        course_id = course.id

    _login(client, student_id)

    response = client.get(
        f"/study/courses/{course_id}?q=nonexistent-search-term"
    )

    assert response.status_code == 200
    assert b"No matching notes" in response.data


def test_material_detail_renders_note(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        material = _make_material(
            student,
            course,
            title="Python Fundamentals",
            content="Variables store values in a program.",
        )
        student_id = student.id
        course_id = course.id
        material_id = material.id

    _login(client, student_id)

    response = client.get(
        f"/study/courses/{course_id}/materials/{material_id}"
    )

    assert response.status_code == 200
    assert b"Python Fundamentals" in response.data
    assert b"Variables store values" in response.data
    assert b"Edit note" in response.data
    assert b"Delete note" in response.data


def test_edit_material_updates_note(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        material = _make_material(student, course)
        student_id = student.id
        course_id = course.id
        material_id = material.id

    _login(client, student_id)

    response = client.post(
        f"/study/courses/{course_id}/materials/{material_id}/edit",
        data={
            "title": "Updated Python Notes",
            "content": "Updated content about Python functions.",
            "submit": "Save changes",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Updated Python Notes" in response.data

    with app.app_context():
        updated = db.session.get(StudyMaterial, material_id)
        assert updated.title == "Updated Python Notes"
        assert updated.content == "Updated content about Python functions."


def test_delete_material_removes_note(app, client):
    with app.app_context():
        student, course = _make_student_and_course()
        material = _make_material(student, course)
        student_id = student.id
        course_id = course.id
        material_id = material.id

    _login(client, student_id)

    response = client.post(
        f"/study/courses/{course_id}/materials/{material_id}/delete"
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        f"/study/courses/{course_id}"
    )

    with app.app_context():
        assert db.session.get(StudyMaterial, material_id) is None


def test_material_routes_require_login(client):
    paths = [
        "/study/courses/not-real/materials/not-real",
        "/study/courses/not-real/materials/not-real/edit",
        "/study/courses/not-real/materials/not-real/delete",
    ]

    for path in paths:
        response = client.get(path) if not path.endswith("/delete") else (
            client.post(path)
        )
        assert response.status_code == 302
        assert "/auth/login" in response.headers["Location"]


def test_student_cannot_view_another_students_material(app, client):
    with app.app_context():
        owner, owner_course = _make_student_and_course()
        material = _make_material(owner, owner_course)
        material_id = material.id

        other_student, other_course = _make_student_and_course()
        other_student_id = other_student.id
        other_course_id = other_course.id

    _login(client, other_student_id)

    response = client.get(
        f"/study/courses/{other_course_id}/materials/{material_id}"
    )

    assert response.status_code == 404


def test_student_cannot_edit_another_students_material(app, client):
    with app.app_context():
        owner, owner_course = _make_student_and_course()
        material = _make_material(owner, owner_course)
        material_id = material.id

        other_student, other_course = _make_student_and_course()
        other_student_id = other_student.id
        other_course_id = other_course.id

    _login(client, other_student_id)

    response = client.post(
        f"/study/courses/{other_course_id}/materials/{material_id}/edit",
        data={
            "title": "Unauthorized edit",
            "content": "This should never be saved.",
        },
    )

    assert response.status_code == 404

    with app.app_context():
        unchanged = db.session.get(StudyMaterial, material_id)
        assert unchanged.title == "Introduction to Python"


def test_student_cannot_delete_another_students_material(app, client):
    with app.app_context():
        owner, owner_course = _make_student_and_course()
        material = _make_material(owner, owner_course)
        material_id = material.id

        other_student, other_course = _make_student_and_course()
        other_student_id = other_student.id
        other_course_id = other_course.id

    _login(client, other_student_id)

    response = client.post(
        f"/study/courses/{other_course_id}/materials/{material_id}/delete"
    )

    assert response.status_code == 404

    with app.app_context():
        assert db.session.get(StudyMaterial, material_id) is not None
