import re


def normalize_whatsapp_phone(phone):
    """Return a WhatsApp-compatible international number, or None."""
    if not phone:
        return None

    value = re.sub(r"[\s()\-]", "", str(phone))

    if not re.fullmatch(r"\+?\d+", value):
        return None

    # Explicit international format, e.g. +442071838750.
    if value.startswith("+"):
        digits = value[1:]
        if 8 <= len(digits) <= 15 and not digits.startswith("0"):
            return digits
        return None

    # Nigerian international format without the plus sign.
    if value.startswith("234"):
        return value if len(value) == 13 else None

    # Nigerian local format, e.g. 08012345678.
    if value.startswith("0") and len(value) == 11:
        return "234" + value[1:]

    return None
