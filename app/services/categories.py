"""Categories for campus service providers."""

CATEGORIES = (
    ("tutoring", "Tutoring"),
    ("design", "Graphics and design"),
    ("photography", "Photography and video"),
    ("printing", "Printing and typing"),
    ("repairs", "Repairs and maintenance"),
    ("laundry", "Laundry and cleaning"),
    ("beauty", "Beauty and personal care"),
    ("technology", "Technology and IT"),
    ("transport", "Transport"),
    ("food", "Food and catering"),
    ("other", "Other services"),
)

CATEGORY_KEYS = frozenset(key for key, _label in CATEGORIES)


def is_valid(category: str) -> bool:
    return category in CATEGORY_KEYS
