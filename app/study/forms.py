from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, IntegerField, SubmitField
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
    title = StringField("Study session", validators=[DataRequired(), Length(max=160)])
    scheduled_at = StringField("Date and time", validators=[DataRequired(), Length(max=16)])
    duration_minutes = IntegerField("Duration (minutes)", default=30, validators=[DataRequired(), NumberRange(min=5, max=600)])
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