import pytest

from financas.money import parse_bank_amount, parse_brl, parse_dot_decimal


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("21,40", 21_400),
        ("- 1.234,56", -1_234_560),
        ("1.234", 1_234_000),
        ("1234,5", 1_234_500),
        ("R$ -38,615", -38_615),
        ("0,01", 10),
        ("10", 10_000),
    ],
)
def test_parse_brl(text, expected):
    assert parse_brl(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "1,2345", "12.34", "1.23,4", "--5", "1,2,3"])
def test_parse_brl_rejects_garbage(text):
    with pytest.raises(ValueError):
        parse_brl(text)


@pytest.mark.parametrize(
    ("text", "expected"), [("-240.00", -240_000), ("150.37", 150_370), ("1650", 1_650_000)]
)
def test_parse_dot_decimal(text, expected):
    assert parse_dot_decimal(text) == expected


@pytest.mark.parametrize("text", ["1,00", "", "1.2345", "1e3"])
def test_parse_dot_decimal_rejects_garbage(text):
    with pytest.raises(ValueError):
        parse_dot_decimal(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("-1.234,56", -1_234_560), ("1.234,56", 1_234_560), ("-50.00", -50_000),
        ("R$ -38,615", -38_615), ("1,234.56", 1_234_560), ("1.500", 1_500_000),
        ("12.5", 12_500), ("100,00 D", -100_000), ("100,00 C", 100_000),
        ("(45,90)", -45_900), ("45,90-", -45_900), ("+10", 10_000), ("R$ 1.000,00", 1_000_000),
    ],
)  # fmt: skip
def test_parse_bank_amount_accepts_common_bank_styles(text, expected):
    assert parse_bank_amount(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "1,2345", "1.2.3,4,5", "--5", "R$"])
def test_parse_bank_amount_rejects_garbage(text):
    with pytest.raises(ValueError):
        parse_bank_amount(text)
