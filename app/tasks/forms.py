"""WTForms for the Tasks feature."""

from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    TextAreaField,
    DateField,
    TimeField,
    SelectField,
    SubmitField,
)
from wtforms.validators import DataRequired, Length, Optional, ValidationError

from app.tasks.models import (
    TASK_PRIORITIES,
    TASK_CATEGORIES,
    TASK_REMINDER_OPTIONS,
)


class TaskForm(FlaskForm):
    title = StringField(
        "Title",
        validators=[
            DataRequired(message="Title is required."),
            Length(max=160, message="Title must be 160 characters or fewer."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[
            Optional(),
            Length(max=1000, message="Description must be 1000 characters or fewer."),
        ],
    )
    due_at = DateField(
        "Due date",
        validators=[Optional()],
        format="%Y-%m-%d",
    )
    due_time = TimeField(
        "Due time",
        validators=[Optional()],
        format="%H:%M",
    )
    reminder_minutes = SelectField(
        "Remind me",
        coerce=int,
        choices=[
            (0, "No reminder"),
            (5, "5 minutes before"),
            (15, "15 minutes before"),
            (30, "30 minutes before"),
            (60, "1 hour before"),
            (1440, "1 day before"),
        ],
        default=15,
        validators=[DataRequired()],
    )
    category = SelectField(
        "Category",
        choices=[
            ("assignment", "Assignment"),
            ("reading", "Reading"),
            ("exam", "Exam"),
            ("project", "Project"),
            ("personal", "Personal"),
            ("other", "Other"),
        ],
        default="other",
        validators=[DataRequired()],
    )
    priority = SelectField(
        "Priority",
        choices=[(p, p.capitalize()) for p in TASK_PRIORITIES],
        default="medium",
        validators=[DataRequired()],
    )
    submit = SubmitField("Save")

    def validate_due_time(self, field):
        if field.data and not self.due_at.data:
            raise ValidationError("Choose a due date before setting a due time.")
