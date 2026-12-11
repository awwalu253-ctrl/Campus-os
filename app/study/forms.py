from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    TextAreaField,
    IntegerField,
    SelectField,
    SubmitField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class CourseForm(FlaskForm):
    title = StringField("Course name", validators=[DataRequired(), Length(max=120)])
    course_code = StringField("Course code", validators=[Optional(), Length(max=32)])
    description = TextAreaField("Description", validators=[Optional(), Length(max=1000)])
    submit = SubmitField("Add course")


class MaterialForm(FlaskForm):
    title = StringField("Note title", validators=[DataRequired(), Length(max=160)])
    content = TextAreaField("Your notes", validators=[DataRequired(), Length(max=20000)])
    submit = SubmitField("Save note")


class SessionForm(FlaskForm):
    title = StringField(
        "Study session",
        validators=[DataRequired(), Length(max=160)],
    )
    scheduled_at = StringField(
        "Date and time",
        validators=[DataRequired(), Length(max=16)],
    )
    duration_minutes = IntegerField(
        "Duration (minutes)",
        default=30,
        validators=[DataRequired(), NumberRange(min=5, max=600)],
    )
    reminder_minutes = SelectField(
        "Reminder",
        choices=[
            (0, "No reminder"),
            (5, "5 minutes before"),
            (15, "15 minutes before"),
            (30, "30 minutes before"),
            (60, "1 hour before"),
        ],
        coerce=int,
        default=15,
    )
    submit = SubmitField("Schedule session")

class FlashcardDeckForm(FlaskForm):
    title = StringField(
        "Deck name",
        validators=[DataRequired(), Length(max=120)],
    )
    description = TextAreaField(
        "Description",
        validators=[Optional(), Length(max=1000)],
    )
    submit = SubmitField("Create deck")

class FlashcardForm(FlaskForm):
    question = TextAreaField(
        "Question",
        validators=[DataRequired(), Length(max=2000)],
    )
    answer = TextAreaField(
        "Answer",
        validators=[DataRequired(), Length(max=5000)],
    )
    submit = SubmitField("Save card")


class CBTGenerateForm(FlaskForm):
    title = StringField(
        "Test title",
        validators=[DataRequired(), Length(max=160)],
    )
    instructions = TextAreaField(
        "Instructions",
        validators=[Optional(), Length(max=2000)],
    )
    source_text = TextAreaField(
        "Course outline or study material",
        validators=[DataRequired(), Length(min=80, max=12000)],
    )
    question_count = SelectField(
        "Number of questions",
        choices=[(5, "5 questions"), (10, "10 questions"), (15, "15 questions"), (20, "20 questions")],
        coerce=int,
        default=10,
    )
    difficulty = SelectField(
        "Difficulty",
        choices=[
            ("Easy", "Easy"),
            ("Medium", "Medium"),
            ("Hard", "Hard"),
            ("Mixed", "Mixed"),
        ],
        default="Mixed",
    )
    duration_minutes = IntegerField(
        "Test duration (minutes)",
        default=30,
        validators=[DataRequired(), NumberRange(min=5, max=180)],
    )
    submit = SubmitField("Generate questions")
