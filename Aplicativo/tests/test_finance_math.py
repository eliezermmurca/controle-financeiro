from decimal import Decimal

import pytest

from financas.services import finance_math as fm


def test_price_installment_known_value():
    # R$ 10.000 at 1% a.m. for 12 months → R$ 888,49 (classic table value)
    assert fm.price_installment(10_000_000, Decimal("0.01"), 12) == 888_488


def test_price_schedule_pays_off_exactly():
    rows = fm.schedule("price", 10_000_000, Decimal("0.01"), 12)
    assert rows[-1].balance == 0
    assert sum(r.amortization for r in rows) == 10_000_000
    assert rows[0].interest == 100_000
    assert len({r.installment for r in rows[:-1]}) <= 2  # fixed (±1 milli rounding)


def test_sac_has_constant_amortization_and_falling_installment():
    rows = fm.schedule("sac", 12_000_000, Decimal("0.01"), 12)
    assert {r.amortization for r in rows} == {1_000_000}
    assert rows[0].installment == 1_120_000 and rows[-1].installment == 1_010_000
    assert rows[-1].balance == 0


def test_monthly_index_corrects_balance():
    rows = fm.schedule("sac", 12_000_000, Decimal(0), 12, Decimal("0.01"))
    assert sum(r.amortization for r in rows) > 12_000_000
    assert rows[-1].balance == 0


def test_rate_conversion_round_trip():
    monthly = fm.monthly_from_annual(Decimal("0.12"))
    assert abs(fm.annual_from_monthly(monthly) - Decimal("0.12")) < Decimal("1e-9")


def test_credit_iof_fixed_plus_daily_capped():
    rows = fm.schedule("sac", 12_000_000, Decimal(0), 24)
    iof = fm.credit_iof(rows, 12_000_000)
    fixed = 12_000_000 * Decimal("0.0038")
    daily = sum(Decimal(500_000) * Decimal("0.000082") * min(30 * m, 365) for m in range(1, 25))
    assert iof == fm.milli(fixed + daily)
    assert iof < fm.milli(Decimal(12_000_000) * Decimal("0.0338"))  # never above 3,38%


def test_irr_recovers_contract_rate_and_rejects_impossible():
    rows = fm.schedule("price", 10_000_000, Decimal("0.02"), 24)
    rate = fm.irr(10_000_000, [r.installment for r in rows])
    assert abs(rate - Decimal("0.02")) < Decimal("1e-6")
    assert fm.irr(10_000_000, [100]) is None


def test_payoff_discounts_remaining_interest():
    rows = fm.schedule("price", 10_000_000, Decimal("0.02"), 24)
    remaining = [r.installment for r in rows[12:]]
    payoff = fm.payoff_amount(remaining, Decimal("0.02"))
    assert abs(payoff - rows[11].balance) <= 12  # PV at contract rate == outstanding balance
    assert payoff < sum(remaining)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        fm.schedule("xyz", 1, Decimal(0), 1)
    with pytest.raises(ValueError):
        fm.price_installment(1_000, Decimal("0.01"), 0)
