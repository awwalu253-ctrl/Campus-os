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

    cbt_tests = db.relationship(
        "CBTTest",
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

    reminder_minutes = db.Column(
        db.Integer,
        nullable=False,
        default=15,
        server_default="15",
    )

    __table_args__ = (
        db.CheckConstraint(
            "duration_minutes >= 5 AND duration_minutes <= 600",
            name="ck_study_session_duration",
        ),
        db.CheckConstraint(
            "reminder_minutes IN (0, 5, 15, 30, 60)",
            name="ck_study_session_reminder_minutes",
        ),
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


class CBTTest(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_cbt_tests"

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

    title = db.Column(db.String(160), nullable=False)
    instructions = db.Column(db.Text, nullable=True)
    duration_minutes = db.Column(
        db.Integer,
        nullable=False,
        default=30,
        server_default="30",
    )
    status = db.Column(
        db.String(20),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )

    course = db.relationship("StudyCourse", back_populates="cbt_tests")
    questions = db.relationship(
        "CBTQuestion",
        back_populates="test",
        cascade="all, delete-orphan",
        order_by="CBTQuestion.position",
    )
    attempts = db.relationship(
        "CBTAttempt",
        back_populates="test",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        db.CheckConstraint(
            "duration_minutes >= 5 AND duration_minutes <= 180",
            name="ck_study_cbt_test_duration",
        ),
        db.CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_study_cbt_test_status",
        ),
    )

class CBTQuestion(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_cbt_questions"

    test_id = db.Column(
        db.String(36),
        db.ForeignKey("study_cbt_tests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_text = db.Column(db.Text, nullable=False)
    explanation = db.Column(db.Text, nullable=False)
    position = db.Column(db.Integer, nullable=False)
    marks = db.Column(
        db.Numeric(8, 2),
        nullable=False,
        default=1,
        server_default="1",
    )

    test = db.relationship("CBTTest", back_populates="questions")
    options = db.relationship(
        "CBTOption",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="CBTOption.position",
    )

    __table_args__ = (
        db.UniqueConstraint(
            "test_id",
            "position",
            name="uq_study_cbt_question_position",
        ),
        db.CheckConstraint(
            "position >= 0",
            name="ck_study_cbt_question_position",
        ),
        db.CheckConstraint(
            "marks > 0",
            name="ck_study_cbt_question_marks",
        ),
    )

class CBTOption(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_cbt_options"

    question_id = db.Column(
        db.String(36),
        db.ForeignKey("study_cbt_questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    option_text = db.Column(db.Text, nullable=False)
    position = db.Column(db.Integer, nullable=False)
    is_correct = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    question = db.relationship("CBTQuestion", back_populates="options")

    __table_args__ = (
        db.UniqueConstraint(
            "question_id",
            "position",
            name="uq_study_cbt_option_position",
        ),
        db.CheckConstraint(
            "position >= 0 AND position <= 3",
            name="ck_study_cbt_option_position",
        ),
    )

class CBTAttempt(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_cbt_attempts"

    test_id = db.Column(
        db.String(36),
        db.ForeignKey("study_cbt_tests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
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

    started_at = db.Column(db.DateTime(timezone=True), nullable=False)
    deadline_at = db.Column(db.DateTime(timezone=True), nullable=False)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=True)

    status = db.Column(
        db.String(20),
        nullable=False,
        default="in_progress",
        server_default="in_progress",
        index=True,
    )
    score = db.Column(
        db.Numeric(8, 2),
        nullable=True,
    )
    total_marks = db.Column(
        db.Numeric(8, 2),
        nullable=False,
        default=0,
        server_default="0",
    )

    test = db.relationship("CBTTest", back_populates="attempts")
    answers = db.relationship(
        "CBTAttemptAnswer",
        back_populates="attempt",
        cascade="all, delete-orphan",
        order_by="CBTAttemptAnswer.position",
    )

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('in_progress', 'submitted', 'expired')",
            name="ck_study_cbt_attempt_status",
        ),
        db.CheckConstraint(
            "score IS NULL OR score >= 0",
            name="ck_study_cbt_attempt_score",
        ),
        db.CheckConstraint(
            "total_marks >= 0",
            name="ck_study_cbt_attempt_total_marks",
        ),
    )

class CBTAttemptAnswer(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "study_cbt_attempt_answers"

    attempt_id = db.Column(
        db.String(36),
        db.ForeignKey("study_cbt_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id = db.Column(
        db.String(36),
        db.ForeignKey("study_cbt_questions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Immutable snapshot used for historical attempts.
    question_text = db.Column(db.Text, nullable=False)
    options_snapshot = db.Column(db.JSON, nullable=False)
    correct_option_index = db.Column(db.Integer, nullable=False)
    explanation_snapshot = db.Column(db.Text, nullable=False)

    selected_option_index = db.Column(db.Integer, nullable=True)
    position = db.Column(db.Integer, nullable=False)
    marks = db.Column(db.Numeric(8, 2), nullable=False)

    attempt = db.relationship("CBTAttempt", back_populates="answers")

    __table_args__ = (
        db.UniqueConstraint(
            "attempt_id",
            "position",
            name="uq_study_cbt_attempt_answer_position",
        ),
        db.CheckConstraint(
            "correct_option_index >= 0 AND correct_option_index <= 3",
            name="ck_study_cbt_answer_correct_index",
        ),
        db.CheckConstraint(
            "selected_option_index IS NULL OR "
            "(selected_option_index >= 0 AND selected_option_index <= 3)",
            name="ck_study_cbt_answer_selected_index",
        ),
        db.CheckConstraint(
            "position >= 0 AND marks > 0",
            name="ck_study_cbt_answer_position_marks",
        ),
    )