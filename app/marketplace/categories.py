"""Marketplace product categories."""

CATEGORIES = (
    ("books_and_materials", "Books & Materials"),
    ("electronics", "Electronics"),
    ("fashion", "Fashion"),
    ("hostel_essentials", "Hostel Essentials"),
    ("food_and_snacks", "Food & Snacks"),
    ("personal_care", "Personal Care"),
    ("accessories", "Accessories"),
    ("other", "Others"),

    # Legacy values retained for existing listings.
    ("books", "Books (Legacy)"),
    ("food", "Food (Legacy)"),
    ("beauty", "Beauty (Legacy)"),
    ("home", "Home and living (Legacy)"),
    ("services", "Services (Legacy)"),
)

CATEGORY_KEYS = frozenset(key for key, _label in CATEGORIES)


def is_valid(category: str) -> bool:
    return category in CATEGORY_KEYS

BUSINESS_CATEGORIES = (
    ("food_and_drinks", "Food & Drinks"),
    ("fashion", "Fashion & Clothing"),
    ("electronics", "Electronics"),
    ("beauty_and_personal_care", "Beauty & Personal Care"),
    ("books_and_stationery", "Books & Stationery"),
    ("hostel_and_home", "Hostel & Home Essentials"),
    ("accessories", "Accessories"),
    ("groceries", "Groceries"),
    ("other", "Other"),
)

BUSINESS_CATEGORY_KEYS = frozenset(
    key for key, _label in BUSINESS_CATEGORIES
)


def is_valid_business_category(category: str) -> bool:
    return category in BUSINESS_CATEGORY_KEYS