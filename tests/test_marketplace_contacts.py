from app.marketplace.contacts import normalize_whatsapp_phone


def test_normalizes_nigerian_local_number():
    assert normalize_whatsapp_phone("08012345678") == "2348012345678"


def test_normalizes_nigerian_number_with_formatting():
    assert normalize_whatsapp_phone("+234 801 234 5678") == "2348012345678"


def test_accepts_nigerian_number_without_plus():
    assert normalize_whatsapp_phone("2348012345678") == "2348012345678"


def test_accepts_explicit_other_international_number():
    assert normalize_whatsapp_phone("+442071838750") == "442071838750"


def test_rejects_ambiguous_local_number():
    assert normalize_whatsapp_phone("8012345678") is None


def test_rejects_invalid_number():
    assert normalize_whatsapp_phone("not-a-number") is None


def test_rejects_empty_number():
    assert normalize_whatsapp_phone("") is None
