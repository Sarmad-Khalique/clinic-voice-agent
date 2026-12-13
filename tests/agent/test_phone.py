import pytest

from clinic_agent.phone import normalize_phone


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("+92 300 1234567", "+923001234567"),
        ("0300-1234567", "03001234567"),
        # 555-01xx numbers are reserved for fiction, so nobody real gets called
        ("(212) 555-0142", "2125550142"),
        ("+1 212.555.0142", "+12125550142"),
    ],
)
def test_accepts_common_formats(spoken, expected):
    assert normalize_phone(spoken) == expected


@pytest.mark.parametrize(
    "not_a_phone",
    [
        "2001-01-25",  # a date of birth: the bug seen in a real call
        "25/01/2001",
        "12345",  # too short
        "+1234567890123456",  # too long
        "call me",
        "",
        "+92 300 12x4567",
    ],
)
def test_rejects_things_that_are_not_phone_numbers(not_a_phone):
    assert normalize_phone(not_a_phone) is None
