from datetime import date
from decimal import Decimal

from financas.services.yields import Flow, Snapshot, passive_income_by_month, periods


def snap(m, d, value):
    return Snapshot(date(2026, m, d), value)


def test_plain_growth():
    (p,) = periods([snap(1, 31, 1_000_000), snap(2, 28, 1_010_000)], [])
    assert p.gain_milli == 10_000 and p.rate == Decimal("0.01") and p.is_monthly


def test_deposit_is_not_income():
    flows = [Flow(date(2026, 2, 10), 500_000)]
    (p,) = periods([snap(1, 31, 1_000_000), snap(2, 28, 1_512_500)], flows)
    assert (p.deposits_milli, p.gain_milli) == (500_000, 12_500)
    assert p.rate == Decimal(12_500) / Decimal(1_250_000)


def test_withdrawal_is_not_a_loss():
    flows = [Flow(date(2026, 2, 10), -400_000)]
    (p,) = periods([snap(1, 31, 1_000_000), snap(2, 28, 608_000)], flows)
    assert (p.withdrawals_milli, p.gain_milli) == (400_000, 8_000)
    assert p.rate == Decimal(8_000) / Decimal(800_000)


def test_flow_on_start_date_belongs_to_previous_period():
    flows = [Flow(date(2026, 1, 31), 999_000), Flow(date(2026, 2, 28), 100_000)]
    (p,) = periods([snap(1, 31, 1_000_000), snap(2, 28, 1_105_000)], flows)
    assert (p.deposits_milli, p.gain_milli) == (100_000, 5_000)


def test_missing_month_gives_gain_over_gap_without_monthly_rate():
    (p,) = periods([snap(1, 31, 1_000_000), snap(3, 31, 1_020_000)], [])
    assert p.months == 2 and not p.is_monthly and p.gain_milli == 20_000


def test_zero_start_balance():
    flows = [Flow(date(2026, 2, 5), 300_000)]
    (p,) = periods([snap(1, 31, 0), snap(2, 28, 303_000)], flows)
    assert p.gain_milli == 3_000 and p.rate == Decimal("0.02")
    (q,) = periods([snap(1, 31, 0), snap(2, 28, 0)], [])
    assert q.gain_milli == 0 and q.rate is None


def test_full_withdrawal_with_negative_base_has_no_rate():
    flows = [Flow(date(2026, 2, 1), -1_000_000), Flow(date(2026, 2, 2), -1_000_000)]
    (p,) = periods([snap(1, 31, 1_000_000), snap(2, 28, 5_000)], flows)
    assert p.gain_milli == 1_005_000 and p.rate is None


def test_passive_income_sums_gains_by_end_month():
    a = periods([snap(1, 31, 1_000_000), snap(2, 28, 1_010_000), snap(3, 31, 1_005_000)], [])
    b = periods([snap(1, 31, 500_000), snap(2, 28, 505_000)], [])
    assert passive_income_by_month({1: a, 2: b}) == {"2026-02": 15_000, "2026-03": -5_000}
