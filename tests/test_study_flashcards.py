
import uuid

from app.auth import services as auth_services
from app.extensions import db
from app.models import StudentProfile, University
from app.study.models import StudyCourse, FlashcardDeck, Flashcard


def _login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True


def _make_student_and_deck():
    suffix = uuid.uuid4().hex[:8]

    university = University(
        slug=f"flashcards-{suffix}",
        name=f"Flashcard University {suffix}",
        short_name=f"FC{suffix}",
    )
    db.session.add(university)
    db.session.flush()

    user = auth_services.create_user(
        email=f"flashcards-{suffix}@example.com",
        password="testpass1234",
        display_name="Flashcard Student",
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
    db.session.flush()

    deck = FlashcardDeck(
        user_id=user.id,
        university_id=university.id,
        course_id=course.id,
        title="Computer Basics",
    )
    db.session.add(deck)
    db.session.commit()

    return user, course, deck


def test_flashcard_deck_page_requires_login(app, client):
    _, _, deck = _make_student_and_deck()

    response = client.get(
        f"/study/flashcards/{deck.id}"
    )

    assert response.status_code == 302


def test_student_can_open_own_deck(app, client):
    user, _, deck = _make_student_and_deck()
    _login(client, user.id)

    response = client.get(
        f"/study/flashcards/{deck.id}"
    )

    assert response.status_code == 200
    assert b"Computer Basics" in response.data


def test_student_cannot_open_another_students_deck(app, client):
    owner, _, deck = _make_student_and_deck()
    other, _, _ = _make_student_and_deck()
    _login(client, other.id)

    response = client.get(
        f"/study/flashcards/{deck.id}"
    )

    assert response.status_code == 404


def test_student_can_add_flashcard(app, client):
    user, _, deck = _make_student_and_deck()
    _login(client, user.id)

    response = client.post(
        f"/study/flashcards/{deck.id}/cards/new",
        data={
            "question": "What is a computer?",
            "answer": "An electronic device that processes data.",
            "submit": "Save card",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    card = Flashcard.query.filter_by(
        deck_id=deck.id
    ).first()

    assert card is not None
    assert card.question == "What is a computer?"
    assert card.answer == "An electronic device that processes data."


def test_student_can_edit_flashcard(app, client):
    user, _, deck = _make_student_and_deck()
    card = Flashcard(
        deck_id=deck.id,
        question="Old question",
        answer="Old answer",
    )
    db.session.add(card)
    db.session.commit()

    _login(client, user.id)

    response = client.post(
        f"/study/flashcards/{deck.id}/cards/{card.id}/edit",
        data={
            "question": "Updated question",
            "answer": "Updated answer",
            "submit": "Save card",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    updated = db.session.get(Flashcard, card.id)
    assert updated.question == "Updated question"
    assert updated.answer == "Updated answer"


def test_student_can_delete_flashcard(app, client):
    user, _, deck = _make_student_and_deck()
    card = Flashcard(
        deck_id=deck.id,
        question="Question",
        answer="Answer",
    )
    db.session.add(card)
    db.session.commit()

    _login(client, user.id)

    response = client.post(
        f"/study/flashcards/{deck.id}/cards/{card.id}/delete",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert db.session.get(Flashcard, card.id) is None


def test_student_cannot_delete_another_students_card(app, client):
    owner, _, deck = _make_student_and_deck()
    card = Flashcard(
        deck_id=deck.id,
        question="Private question",
        answer="Private answer",
    )
    db.session.add(card)
    db.session.commit()

    other, _, _ = _make_student_and_deck()
    _login(client, other.id)

    response = client.post(
        f"/study/flashcards/{deck.id}/cards/{card.id}/delete"
    )

    assert response.status_code == 404
    assert db.session.get(Flashcard, card.id) is not None
