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
