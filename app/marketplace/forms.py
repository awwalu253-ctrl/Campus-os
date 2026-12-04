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
    Length,
    NumberRange,
    Optional,
)

from app.marketplace.categories import CATEGORIES


class ProductForm(FlaskForm):
    title = StringField(
        "Product name",
        validators=[
            DataRequired(message="Enter a product name."),
            Length(max=160, message="Product name must be 160 characters or fewer."),
        ],
    )

    description = TextAreaField(
        "Description",
        validators=[
            DataRequired(message="Add a product description."),
            Length(max=3000, message="Description must be 3000 characters or fewer."),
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
            DataRequired(message="Enter a price."),
            NumberRange(min=0, message="Price cannot be negative."),
        ],
    )

    stock_quantity = IntegerField(
        "Quantity available",
        validators=[
            DataRequired(message="Enter the available quantity."),
            NumberRange(
                min=0,
                max=10000,
                message="Quantity must be between 0 and 10,000.",
            ),
        ],
    )

    submit = SubmitField("Save listing")
