from decimal import Decimal

from financas.services.simulators import (
    PurchaseInput,
    RetirementInput,
    monthly_rate,
    purchase,
    retirement,
)


def base(**over):
    values = dict(
        current_age=30, target_age=50, net_worth_milli=10_000_000,
        monthly_contribution_milli=1_000_000, yearly_contribution_growth=Decimal(0),
        real_return=Decimal("0.04"), target_income_milli=4_000_000, withdrawal_rate=Decimal("0.04"),
    )  # fmt: skip
    values.update(over)
    return RetirementInput(**values)


def test_monthly_rate_compounds_to_yearly():
    r = monthly_rate(Decimal("0.04"))
    assert abs((1 + r) ** 12 - Decimal("1.04")) < Decimal("1e-9")


def test_required_capital_from_withdrawal_rate():
    assert retirement(base()).required_capital_milli == 1_200_000_000


def test_zero_return_is_plain_sum():
    result = retirement(base(real_return=Decimal(0)))
    assert result.capital_at_target_milli == 10_000_000 + 20 * 12 * 1_000_000


def test_age_reached_and_growth_help():
    slow = retirement(base())
    fast = retirement(base(yearly_contribution_growth=Decimal("0.05")))
    assert slow.age_reached is not None and fast.age_reached < slow.age_reached
    assert slow.projection[0] == (30, 10_000_000)
    never = retirement(base(monthly_contribution_milli=0, real_return=Decimal(0)), horizon_age=60)
    assert never.age_reached is None


def test_purchase_impact_and_warnings():
    r = purchase(
        PurchaseInput(
            monthly_costs_milli={"parcela": 600_000, "seguro": 150_000, "combustível": 250_000},
            down_payment_milli=10_000_000,
            net_income_milli=5_000_000,
            monthly_expense_milli=3_500_000,
            reserve_milli=19_000_000,
            reserve_goal_milli=18_000_000,
        )  # fmt: skip
    )
    assert r.monthly_cost_milli == 1_000_000
    assert (r.result_before_milli, r.result_after_milli) == (1_500_000, 500_000)
    assert r.share_of_income == Decimal("0.2") and r.savings_rate_after == Decimal("0.1")
    assert r.reserve_after_milli == 9_000_000
    assert len(r.warnings) == 2  # >15% of income, reserve below goal


def test_purchase_without_income_has_no_rates():
    r = purchase(PurchaseInput({}, 0, 0, 0, 0, 0))
    assert r.share_of_income is None and r.warnings == []


def test_contributions_grow_yearly():
    r = retirement(base(yearly_contribution_growth=Decimal("0.10")))
    ages = dict(r.contributions)
    assert ages[30] == 1_000_000 and ages[31] == 1_100_000
    assert r.total_contributed_milli > 20 * 12 * 1_000_000
