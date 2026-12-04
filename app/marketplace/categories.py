"""Marketplace product categories."""

CATEGORIES = (
    ("electronics", "Electronics"),
    ("fashion", "Fashion"),
    ("books", "Books"),
    ("food", "Food"),
    ("beauty", "Beauty"),
    ("accessories", "Accessories"),
    ("home", "Home and living"),
    ("services", "Services"),
    ("other", "Other"),
)

CATEGORY_KEYS = frozenset(key for key, _label in CATEGORIES)


def is_valid(category: str) -> bool:
    return category in CATEGORY_KEYS
