"""WTForms for Marketplace listings."""

from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    TextAreaField,
    SelectField,
    DecimalField,
    IntegerField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    InputRequired,
    Length,
    NumberRange,
    Optional,
    Regexp,
)

from app.marketplace.categories import CATEGORIES
from app.marketplace.categories import BUSINESS_CATEGORIES


CONDITIONS = (
    ("new", "New"),
    ("like_new", "Like New"),
    ("good", "Good"),
    ("fair", "Fair"),
)


class ProductForm(FlaskForm):
    title = StringField(
        "Product name",
        validators=[
            DataRequired(message="Enter a product name."),
            Length(max=160),
        ],
    )

    description = TextAreaField(
        "Description",
        validators=[
            DataRequired(message="Add a product description."),
            Length(max=3000),
        ],
    )

    category = SelectField(
        "Category",
        choices=list(CATEGORIES),
        validators=[DataRequired(message="Choose a category.")],
    )

    price = DecimalField(
        "Price (NGN)",
        places=2,
        validators=[
            InputRequired(message="Enter a price."),
            NumberRange(min=0, message="Price cannot be negative."),
        ],
    )

    condition = SelectField(
        "Condition",
        choices=list(CONDITIONS),
        default="good",
        validators=[DataRequired(message="Choose the item's condition.")],
    )

    campus_id = SelectField(
        "Campus",
        choices=[("", "Any campus")],
        coerce=str,
        validators=[Optional()],
    )

    pickup_area = StringField(
        "Pickup area (optional)",
        validators=[
            Optional(),
            Length(max=120),
        ],
    )

    stock_quantity = IntegerField(
        "Quantity available",
        validators=[
            InputRequired(message="Enter the available quantity."),
            NumberRange(
                min=0,
                max=10000,
                message="Quantity must be between 0 and 10,000.",
            ),
        ],
    )

    submit = SubmitField("Publish listing")

class ProductDeleteForm(FlaskForm):
    submit = SubmitField("Delete listing")

class ProductActionForm(FlaskForm):
    submit = SubmitField("Confirm")


class ProductRestockForm(FlaskForm):
    quantity = IntegerField(
        "New available quantity",
        validators=[
            DataRequired(message="Enter a quantity."),
            NumberRange(
                min=1,
                max=10000,
                message="Quantity must be between 1 and 10,000.",
            ),
        ],
    )
    submit = SubmitField("Restock listing")

class BusinessProfileForm(FlaskForm):
    name = StringField(
        "Business name",
        validators=[
            DataRequired(message="Enter your business name."),
            Length(min=2, max=120),
        ],
    )

    category = SelectField(
        "Business category",
        choices=list(BUSINESS_CATEGORIES),
        validators=[
            DataRequired(message="Choose a business category."),
        ],
    )

    phone_number = StringField(
        "Business phone number",
        validators=[
            DataRequired(message="Enter your business phone number."),
            Length(min=8, max=24),
            Regexp(
                r"^\+?[0-9\s().-]+$",
                message="Enter a valid phone number.",
            ),
        ],
    )

    whatsapp_number = StringField(
        "WhatsApp number (optional)",
        validators=[
            Optional(),
            Length(max=24),
            Regexp(
                r"^\+?[0-9\s().-]*$",
                message="Enter a valid WhatsApp number.",
            ),
        ],
    )

    description = TextAreaField(
        "About your business",
        validators=[
            Optional(),
            Length(max=1500),
        ],
    )

    location = StringField(
        "Business location or pickup area",
        validators=[
            Optional(),
            Length(max=160),
        ],
    )

    campus_id = SelectField(
        "Campus",
        choices=[("", "Select a campus")],
        coerce=str,
        validators=[Optional()],
    )

    submit = SubmitField("Submit business for review")