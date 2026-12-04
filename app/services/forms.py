"""Forms for the Campus Services feature."""

from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    TextAreaField,
    SelectField,
    DecimalField,
    SubmitField,
    IntegerField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    Optional,
    NumberRange,
)

from app.services.categories import CATEGORIES


class ProviderForm(FlaskForm):
    business_name = StringField(
        "Business or provider name",
        validators=[DataRequired(), Length(max=100)],
    )
    description = TextAreaField(
        "About your services",
        validators=[DataRequired(), Length(max=2000)],
    )
    contact_phone = StringField(
        "Contact phone (optional)",
        validators=[Optional(), Length(max=32)],
    )
    submit = SubmitField("Save provider profile")


class ServiceListingForm(FlaskForm):
    title = StringField(
        "Service title",
        validators=[DataRequired(), Length(max=160)],
    )
    description = TextAreaField(
        "Description",
        validators=[DataRequired(), Length(max=3000)],
    )
    category = SelectField(
        "Category",
        choices=list(CATEGORIES),
        validators=[DataRequired()],
    )
    pricing_type = SelectField(
        "Pricing type",
        choices=[
            ("fixed", "Fixed price"),
            ("from", "Starting from"),
            ("quote", "Request a quote"),
        ],
        validators=[DataRequired()],
    )
    price = DecimalField(
        "Price (NGN)",
        places=2,
        validators=[Optional(), NumberRange(min=0)],
    )
    submit = SubmitField("Publish service")


class ServiceRequestForm(FlaskForm):
    request_details = TextAreaField(
        "What do you need?",
        validators=[DataRequired(), Length(max=2000)],
    )
    preferred_at = StringField(
        "Preferred date and time (optional)",
        validators=[Optional(), Length(max=32)],
    )
    submit = SubmitField("Send request")


class ServiceReviewForm(FlaskForm):
    rating = SelectField(
        "Your rating",
        choices=[
            (5, "5 — Excellent"),
            (4, "4 — Very good"),
            (3, "3 — Good"),
            (2, "2 — Fair"),
            (1, "1 — Poor"),
        ],
        coerce=int,
        validators=[DataRequired(), NumberRange(min=1, max=5)],
    )
    comment = TextAreaField(
        "Your review (optional)",
        validators=[Optional(), Length(max=1500)],
    )
    submit = SubmitField("Submit review")
