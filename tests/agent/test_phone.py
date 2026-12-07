import pytest

from clinic_agent.phone import normalize_phone


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("+92 300 1234567", "+923001234567"),
        ("0300-1234567", "03001234567"),
        ("(240) 212-3404", "2402123404"),
        ("+1 240.212.3404", "+12402123404"),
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
