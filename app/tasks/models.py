
"""Private, user-owned student tasks."""

from app.extensions import db
from app.models.mixins import UUIDMixin, TimestampMixin

TASK_PRIORITIES = ("low", "medium", "high")
TASK_CATEGORIES = ("assignment", "reading", "exam", "project", "personal", "other")
TASK_REMINDER_OPTIONS = (0, 5, 15, 30, 60, 1440)


class Task(UUIDMixin, TimestampMixin, db.Model):
    __tablename__ = "tasks"

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    course_id = db.Column(
        db.String(36),
        db.ForeignKey("study_courses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(1000), nullable=True)
    due_at = db.Column(db.Date, nullable=True, index=True)
    due_time = db.Column(db.Time, nullable=True)
    reminder_minutes = db.Column(db.Integer, nullable=False, default=15)
    category = db.Column(db.String(24), nullable=False, default="other")
    priority = db.Column(db.String(16), nullable=False, default="medium")
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)

    course = db.relationship("StudyCourse", back_populates="tasks")

    __table_args__ = (
        db.Index(
            "ix_tasks_user_completed_due",
            "user_id",
            "completed_at",
            "due_at",
        ),
    )

    def __repr__(self):
        return f"<Task {self.title!r} -> {self.user_id}>"
