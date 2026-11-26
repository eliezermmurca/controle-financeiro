"""Retirement and purchase simulators (pure). All assumptions are explicit inputs.

Money in milli-reais; rates as Decimal fractions (0.045 = 4,5%). Retirement values are in
today's money, so returns are *real* (above inflation).
"""

from dataclasses import dataclass
from decimal import Decimal

TWELVE = Decimal(12)


@dataclass(frozen=True)
class RetirementInput:
    current_age: int
    target_age: int
    net_worth_milli: int
    monthly_contribution_milli: int
    yearly_contribution_growth: Decimal
    real_return: Decimal  # yearly
    target_income_milli: int  # monthly, today's money
    withdrawal_rate: Decimal  # yearly, e.g. 0.04


@dataclass(frozen=True)
class RetirementResult:
    required_capital_milli: int
    projection: list[tuple[int, int]]  # (age, net worth milli) at each birthday
    age_reached: int | None
    capital_at_target_milli: int
    contributions: list[tuple[int, int]]  # (age, monthly contribution during that year)
    total_contributed_milli: int


def monthly_rate(yearly: Decimal) -> Decimal:
    """Equivalent monthly rate: (1 + y)^(1/12) − 1."""
    return Decimal(float(1 + yearly) ** (1 / 12) - 1)


def retirement(i: RetirementInput, horizon_age: int = 80) -> RetirementResult:
    required = int(Decimal(i.target_income_milli) * TWELVE / i.withdrawal_rate)
    rate = monthly_rate(i.real_return)
    balance = Decimal(i.net_worth_milli)
    contribution = Decimal(i.monthly_contribution_milli)
    projection = [(i.current_age, int(balance))]
    contributions: list[tuple[int, int]] = []
    total = Decimal(0)
    reached = i.current_age if balance >= required else None
    for age in range(i.current_age + 1, max(horizon_age, i.target_age) + 1):
        contributions.append((age - 1, int(contribution)))
        if age <= i.target_age:
            total += contribution * 12
        for _ in range(12):
            balance = balance * (1 + rate) + contribution
        contribution *= 1 + i.yearly_contribution_growth
        projection.append((age, int(balance)))
        if reached is None and balance >= required:
            reached = age
    at_target = dict(projection)[i.target_age]
    return RetirementResult(required, projection, reached, at_target, contributions, int(total))


@dataclass(frozen=True)
class PurchaseInput:
    monthly_costs_milli: dict[str, int]  # e.g. parcela, IPVA/12, seguro, manutenção, combustível
    down_payment_milli: int
    net_income_milli: int  # average monthly income
    monthly_expense_milli: int  # average monthly spending (positive number)
    reserve_milli: int
    reserve_goal_milli: int
    warn_share: Decimal = Decimal("0.15")
    danger_share: Decimal = Decimal("0.20")


@dataclass(frozen=True)
class PurchaseResult:
    monthly_cost_milli: int
    result_before_milli: int
    result_after_milli: int
    savings_rate_before: Decimal | None
    savings_rate_after: Decimal | None
    share_of_income: Decimal | None
    reserve_after_milli: int
    warnings: list[str]


def purchase(i: PurchaseInput) -> PurchaseResult:
    cost = sum(i.monthly_costs_milli.values())
    before = i.net_income_milli - i.monthly_expense_milli
    after = before - cost
    income = Decimal(i.net_income_milli)
    rate = (lambda v: Decimal(v) / income) if income > 0 else (lambda v: None)
    share = rate(cost)
    reserve_after = i.reserve_milli - i.down_payment_milli
    warnings = []
    if share is not None and share > i.danger_share:
        warnings.append(f"Custo mensal acima de {i.danger_share * 100:.0f}% da renda líquida.")
    elif share is not None and share > i.warn_share:
        warnings.append(f"Custo mensal acima de {i.warn_share * 100:.0f}% da renda líquida.")
    if reserve_after < i.reserve_goal_milli:
        warnings.append("A reserva de emergência fica abaixo da meta depois da entrada.")
    if after < 0:
        warnings.append("O resultado mensal fica negativo.")
    return PurchaseResult(
        cost, before, after, rate(before), rate(after), share, reserve_after, warnings
    )
