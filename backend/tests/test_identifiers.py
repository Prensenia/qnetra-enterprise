"""Identifier checks accept a real format and refuse a wrong one.

Each set below has a published valid sample and a sample that differs by one
character or one format rule, so a check that only looks at the prefix fails.
"""

import pytest

from app.identifiers import _keccak256, validate


def test_keccak256_matches_the_published_vectors():
    assert _keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert _keccak256(b"abc").hex() == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"


@pytest.mark.parametrize(
    "value",
    [
        "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
        "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
        "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
        "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed",
    ],
)
def test_evm_addresses_that_are_valid(value):
    result = validate("evm", value)
    assert result["valid"] is True, result
    assert result["reason"] is None


@pytest.mark.parametrize(
    "value, reason",
    [
        ("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD", "checksum"),
        ("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beae", "40 hex"),
        ("5aaeb6053f3e94c9b9a09f33669435e7ef1beaed", "0x"),
        ("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaeg", "40 hex"),
    ],
)
def test_evm_addresses_that_are_invalid(value, reason):
    result = validate("evm", value)
    assert result["valid"] is False
    assert reason.lower() in result["reason"].lower()


@pytest.mark.parametrize(
    "value",
    [
        "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
        "TLa2f6VPqDgRE67v1736s7bJ8Ray5wYjU7",
    ],
)
def test_tron_addresses_that_are_valid(value):
    result = validate("tron", value)
    assert result["valid"] is True, result
    assert result["checksum_verified"] is True


@pytest.mark.parametrize(
    "value",
    [
        "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6u",
        "0x7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
        "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6",
    ],
)
def test_tron_addresses_that_are_invalid(value):
    assert validate("tron", value)["valid"] is False


@pytest.mark.parametrize(
    "value",
    [
        "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2",
        "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy",
        "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
    ],
)
def test_bitcoin_addresses_that_are_valid(value):
    result = validate("btc", value)
    assert result["valid"] is True, result
    assert result["checksum_verified"] is True


@pytest.mark.parametrize(
    "value",
    [
        "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN3",
        "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLz",
        "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5",
        "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t",
        "2BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2",
    ],
)
def test_bitcoin_addresses_that_are_invalid(value):
    assert validate("btc", value)["valid"] is False


@pytest.mark.parametrize("value", ["desk.settlement99@okicici", "a.b-c_1@ybl", "victim@upi"])
def test_upi_handles_that_are_valid(value):
    assert validate("upi", value)["valid"] is True


@pytest.mark.parametrize("value", ["desk.settlement99", "@okicici", "a@upi", "user@123", "user@@bank", "user name@bank"])
def test_upi_handles_that_are_invalid(value):
    result = validate("upi", value)
    assert result["valid"] is False
    assert result["reason"]


@pytest.mark.parametrize("value", ["HDFC0001234", "SBIN0009012", "ICIC0005678"])
def test_ifsc_codes_that_are_valid(value):
    assert validate("ifsc", value)["valid"] is True


@pytest.mark.parametrize("value", ["hdfc0001234", "HDFC1001234", "HDFC000123", "HDF00001234", "HDFC00012345"])
def test_ifsc_codes_that_are_invalid(value):
    assert validate("ifsc", value)["valid"] is False


def test_an_unknown_identifier_kind_is_refused_not_guessed():
    result = validate("iban", "DE89370400440532013000")
    assert result["valid"] is False
    assert "no validation rule" in result["reason"]
