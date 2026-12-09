from app.extensions import db
from app.models.mixins import UUIDMixin, TimestampMixin


class StudyCourse(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_courses"

    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    university_id = db.Column(db.String(36), db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    course_code = db.Column(db.String(32), nullable=True)
    description = db.Column(db.String(1000), nullable=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, server_default="false")

    materials = db.relationship("StudyMaterial", back_populates="course", cascade="all, delete-orphan")
    sessions = db.relationship("StudySession", back_populates="course", cascade="all, delete-orphan")
    tasks = db.relationship(
        "Task",
        back_populates="course",
        passive_deletes="all",
    )

    flashcard_decks = db.relationship(
        "FlashcardDeck",
        back_populates="course",
        cascade="all, delete-orphan",
    )



class StudyMaterial(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_materials"

    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    university_id = db.Column(db.String(36), db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = db.Column(db.String(36), db.ForeignKey("study_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    content = db.Column(db.Text, nullable=False)

    course = db.relationship("StudyCourse", back_populates="materials")


class StudySession(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_sessions"

    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    university_id = db.Column(db.String(36), db.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = db.Column(db.String(36), db.ForeignKey("study_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    scheduled_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    duration_minutes = db.Column(db.Integer, nullable=False, default=30)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    course = db.relationship("StudyCourse", back_populates="sessions")

    __table_args__ = (
        db.CheckConstraint("duration_minutes >= 5 AND duration_minutes <= 600", name="ck_study_session_duration"),
    )


class FlashcardDeck(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_flashcard_decks"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    university_id = db.Column(
        db.String(36),
        db.ForeignKey("universities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    course_id = db.Column(
        db.String(36),
        db.ForeignKey("study_courses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(1000), nullable=True)

    course = db.relationship("StudyCourse", back_populates="flashcard_decks")
    cards = db.relationship(
        "Flashcard",
        back_populates="deck",
        cascade="all, delete-orphan",
        order_by="Flashcard.created_at",
    )


class Flashcard(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_flashcards"

    deck_id = db.Column(
        db.String(36),
        db.ForeignKey("study_flashcard_decks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)

    deck = db.relationship("FlashcardDeck", back_populates="cards")
    review_records = db.relationship(
        "FlashcardReview",
        back_populates="flashcard",
        cascade="all, delete-orphan",
    )

class FlashcardReview(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_flashcard_reviews"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    flashcard_id = db.Column(
        db.String(36),
        db.ForeignKey("study_flashcards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    review_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    known_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    missed_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    last_result = db.Column(db.String(10), nullable=True)
    last_reviewed_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True,
    )

    flashcard = db.relationship(
        "Flashcard",
        back_populates="review_records",
    )

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "flashcard_id",
            name="uq_study_flashcard_review_user_card",
        ),
        db.CheckConstraint(
            "review_count = known_count + missed_count "
            "AND review_count >= 0 "
            "AND known_count >= 0 "
            "AND missed_count >= 0",
            name="ck_study_flashcard_review_counts",
        ),
        db.CheckConstraint(
            "last_result IS NULL OR last_result IN ('known', 'missed')",
            name="ck_study_flashcard_review_result",
        ),
    )