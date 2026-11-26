from decimal import Decimal

import pytest

from financas.money import format_brl, milli_to_decimal, to_milli


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2481, 2_481_000),
        (-17.43, -17_430),
        (21.35, 21_350),
        (-38.615, -38_615),
        (0, 0),
        (Decimal("-0.001"), -1),
        ("1234.5", 1_234_500),
    ],
)
def test_to_milli_is_exact(value, expected):
    assert to_milli(value) == expected


@pytest.mark.parametrize("value", [0.1 + 0.2, Decimal("1.0005"), "abc", None, float("nan"), True])
def test_to_milli_rejects_values_that_are_not_exact_thousandths(value):
    with pytest.raises(ValueError):
        to_milli(value)


def test_sum_of_floats_does_not_drift_when_summed_in_milli():
    values = [0.1] * 10 + [-38.615, 21.35]
    assert sum(to_milli(v) for v in values) == 1000 - 38_615 + 21_350


@pytest.mark.parametrize(
    ("milli", "expected"),
    [
        (0, "R$ 0,00"),
        (1_234_567, "R$ 1.234,57"),
        (-38_615, "-R$ 38,62"),
        (-38_614, "-R$ 38,61"),
        (2_481_000, "R$ 2.481,00"),
        (1_000_000_000, "R$ 1.000.000,00"),
    ],
)
def test_format_brl_rounds_half_up_to_cents(milli, expected):
    assert format_brl(milli) == expected


def test_milli_to_decimal():
    assert milli_to_decimal(-38_615) == Decimal("-38.615")
