"""Credit math used by the simulators (pure, Decimal-based; money in milli-reais).

Conventions (Brazilian market):
- Rates are monthly fractions (0.015 = 1,5% a.m.); annual ↔ monthly by compounding.
- Price (Tabela Price/PMT): fixed installment. SAC: fixed amortization, falling installment.
- IOF on credit to individuals: 0,38% fixed on the amount + 0,0082% per day (capped at 365
  days) on each amortized part, counted until its due date. Housing finance is exempt.
- CET: monthly internal rate of return of what the borrower actually receives vs. every
  payment (installments, insurance, fees), annualized by compounding.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ONE = Decimal(1)
IOF_FIXED = Decimal("0.0038")
IOF_DAILY = Decimal("0.000082")
IOF_MAX_DAYS = 365


def milli(value: Decimal) -> int:
    return int(value.quantize(ONE, rounding=ROUND_HALF_UP))


def monthly_from_annual(annual: Decimal) -> Decimal:
    return Decimal(float(ONE + annual) ** (1 / 12)) - ONE


def annual_from_monthly(monthly: Decimal) -> Decimal:
    return (ONE + monthly) ** 12 - ONE


def price_installment(principal: int, rate: Decimal, months: int) -> int:
    if months <= 0:
        raise ValueError("prazo precisa ser maior que zero")
    if rate == 0:
        return milli(Decimal(principal) / months)
    factor = (ONE + rate) ** months
    return milli(Decimal(principal) * rate * factor / (factor - ONE))


@dataclass(frozen=True)
class Row:
    month: int
    installment: int  # amortization + interest
    interest: int
    amortization: int
    balance: int  # after this payment
    extras: int = 0  # insurance and monthly fees paid with the installment

    @property
    def total(self) -> int:
        return self.installment + self.extras


def schedule(
    system: str, principal: int, rate: Decimal, months: int, monthly_index: Decimal = Decimal(0)
) -> list[Row]:
    """Amortization table for 'price' or 'sac'. `monthly_index` (e.g. TR) corrects the
    balance before each month's interest."""
    if system not in ("price", "sac"):
        raise ValueError("sistema deve ser price ou sac")
    if principal <= 0 or months <= 0:
        raise ValueError("valor financiado e prazo precisam ser positivos")
    rows, balance = [], Decimal(principal)
    for month in range(1, months + 1):
        balance *= ONE + monthly_index
        remaining = months - month + 1
        interest = milli(balance * rate)
        if system == "sac":
            amortization = milli(balance / remaining)
        else:
            amortization = price_installment(milli(balance), rate, remaining) - interest
        if month == months:
            amortization = milli(balance)
        balance -= amortization
        rows.append(Row(month, amortization + interest, interest, amortization, milli(balance)))
    return rows


def credit_iof(rows: list[Row], principal: int, days_per_month: int = 30) -> int:
    """IOF on a loan to an individual, from its amortization schedule."""
    daily = sum(
        Decimal(r.amortization) * IOF_DAILY * min(r.month * days_per_month, IOF_MAX_DAYS)
        for r in rows
    )
    return milli(Decimal(principal) * IOF_FIXED + daily)


def present_value(payments: list[int], rate: Decimal) -> Decimal:
    """PV of payments due at months 1..n."""
    pv, factor = Decimal(0), ONE
    for payment in payments:
        factor *= ONE + rate
        pv += Decimal(payment) / factor
    return pv


def irr(received: int, payments: list[int], high: Decimal = Decimal(2)) -> Decimal | None:
    """Monthly rate r where PV(payments, r) == received (bisection). None if no root ≥ 0."""
    if received <= 0 or not payments or sum(payments) < received:
        return None
    if sum(payments) == received:
        return Decimal(0)
    low = Decimal(0)
    for _ in range(100):
        mid = (low + high) / 2
        if present_value(payments, mid) > received:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def payoff_amount(remaining_installments: list[int], rate: Decimal) -> int:
    """Early settlement: remaining installments discounted at the contract rate
    (CDC art. 52 §2: proportional reduction of interest)."""
    return milli(present_value(remaining_installments, rate))
