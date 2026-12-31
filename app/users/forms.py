from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, BooleanField
from wtforms.validators import DataRequired, Length, Regexp


class ProfileForm(FlaskForm):
    display_name = StringField(
        "Full name",
        validators=[DataRequired(), Length(min=2, max=80)],
    )

    phone = StringField(
        "Phone",
        validators=[
            Length(max=32),
            Regexp(
                r"^$|^\+?[0-9\s\-()]{7,20}$",
                message="Enter a valid phone number.",
            ),
        ],
    )

    matric_no = StringField(
        "Matriculation number",
        validators=[Length(max=32)],
    )

    marketplace_business_name = StringField(
        "Marketplace business name",
        validators=[Length(max=100)],
    )

    marketplace_phone_public = BooleanField(
        "Show my phone number on my Marketplace listings"
    )

    submit = SubmitField("Save changes")