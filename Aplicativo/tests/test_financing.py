from decimal import Decimal

import pytest

from financas.services import calculators as calc
from financas.services import financing as fin

CTX = fin.FinanceContext(
    income_milli=5_000_000, expense_milli=3_500_000, reserve_milli=20_000_000,
    reserve_goal_milli=18_000_000, invest_rate=Decimal("0.009"),
)  # fmt: skip


def run(**over):
    values = dict(product="veiculo", price_milli=60_000_000, down_milli=20_000_000, months=48,
                  monthly_rate=Decimal("0.018"))  # fmt: skip
    values.update(over)
    return fin.simulate(fin.FinancingInput(**values))


def test_vehicle_finances_iof_and_cet_above_rate():
    r = run()
    assert 0 < r.iof_milli < 40_000_000 * Decimal("0.034")
    assert r.credit_milli == 40_000_000 + r.iof_milli
    assert r.rows[-1].balance == 0 and r.first_milli == r.last_milli
    assert r.cet_monthly > Decimal("0.018")  # IOF makes CET higher than the nominal rate


def test_upfront_fees_raise_cet_when_paid_in_cash():
    plain = run()
    with_fee = run(upfront_fees_milli=1_000_000)
    assert with_fee.cet_monthly > plain.cet_monthly
    assert with_fee.credit_milli == plain.credit_milli


def test_housing_sac_has_no_iof_and_adds_insurance():
    r = run(product="imovel_sac", price_milli=400_000_000, down_milli=80_000_000, months=360,
            monthly_rate=Decimal("0.009"), monthly_fee_milli=25_000)  # fmt: skip
    assert r.iof_milli == 0
    assert r.first_milli > r.last_milli and r.extras_milli > 0
    assert r.yearly[0]["year"] == 1 and len(r.yearly) == 30


def test_consortium_has_no_interest_and_admin_cost():
    r = run(product="consorcio", down_milli=0, months=60, monthly_rate=Decimal(0),
            admin_fee=Decimal("0.15"), reserve_fund=Decimal("0.02"), yearly_adjust=Decimal(0),
            contemplation_month=30)  # fmt: skip
    assert r.interest_milli == 0
    assert r.total_paid_milli == pytest.approx(60_000_000 * 1.17, abs=100)
    assert r.cet_monthly is not None and r.cet_monthly > 0


def test_invalid_simulation_inputs():
    with pytest.raises(ValueError):
        run(down_milli=60_000_000)
    with pytest.raises(ValueError):
        run(months=0)


def test_impact_on_finances_and_warnings():
    r = run()
    imp = fin.impact(r, 20_000_000, 60_000_000, CTX)
    assert imp.result_before == 1_500_000 and imp.result_after == 1_500_000 - r.first_milli
    assert imp.reserve_after == 0
    assert any("reserva" in w for w in imp.warnings)
    assert imp.opportunity_milli > r.total_paid_milli and imp.months_to_save is not None


def test_cash_vs_installments():
    # R$ 1.000 cash or 10x R$ 105: hidden interest ~0,89% a.m.
    c = calc.cash_vs_installments(1_000_000, 10, 105_000, False, Decimal("0.009"))
    assert Decimal("0.008") < c.implied_rate < Decimal("0.0095")
    assert c.best in ("parcelado", "empate")
    no_discount = calc.cash_vs_installments(1_000_000, 10, 100_000, False, Decimal("0.009"))
    assert no_discount.best == "parcelado" and no_discount.implied_rate == 0


def test_offer_rate_and_payoff_and_extra_amortization():
    o = calc.offer_rate(10_000_000, 1_000_000, 12)
    assert Decimal("0.029") < o.monthly < Decimal("0.03") and o.total_interest == 2_000_000
    p = calc.early_payoff(1_000_000, 12, Decimal("0.02"))
    assert p.payoff_milli < p.nominal_milli and p.discount_milli > 0
    e = calc.extra_amortization(50_000_000, Decimal("0.01"), 60, 10_000_000)
    assert e.new_months_same_installment < 60
    assert e.saved_by_term_milli > e.saved_by_installment_milli > 0


def test_saving_helpers():
    assert calc.months_to_save(1_200_000, 0, 100_000, None) == 12
    assert calc.months_to_save(1_000_000, 0, 0, None) is None
    assert calc.required_monthly(1_200_000, 0, 12, None) == 100_000
    assert calc.required_monthly(1_000_000, 2_000_000, 12, None) == 0
    assert calc.required_monthly(1_200_000, 0, 12, Decimal("0.01")) < 100_000


def test_trade_in_does_not_reduce_reserve():
    r = run(down_milli=30_000_000)
    plain = fin.impact(r, 30_000_000, 60_000_000, CTX)
    traded = fin.impact(r, 30_000_000, 60_000_000, CTX, trade_in_milli=25_000_000)
    assert plain.reserve_after == -10_000_000 and traded.reserve_after == 15_000_000
