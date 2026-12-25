import pytest

from app.security.email import normalize_email_address


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (" User.Name+tag@Example.COM ", "user.name+tag@example.com"),
        ("first_last@sub.example.de", "first_last@sub.example.de"),
        ("büro@xn--bcher-kva.example", "büro@xn--bcher-kva.example"),
    ],
)
def test_normalize_email_address_accepts_and_normalizes_valid_addresses(value, expected):
    assert normalize_email_address(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "missing-at.example",
        "@example.com",
        "user@",
        "user@@example.com",
        "user@example",
        "user..name@example.com",
        ".user@example.com",
        "user.@example.com",
        "user name@example.com",
        "user@-example.com",
        "user@example-.com",
        "user@example..com",
        "x" * 321,
    ],
)
def test_normalize_email_address_rejects_invalid_addresses(value):
    assert normalize_email_address(value) is None


def test_normalize_email_address_rejects_long_adversarial_input_before_parsing():
    assert normalize_email_address("!" * 1_000_000) is None
