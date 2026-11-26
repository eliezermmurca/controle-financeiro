"""Everyday decision calculators (pure). Rates are monthly fractions; money in milli-reais."""

from dataclasses import dataclass
from decimal import Decimal

from financas.services import finance_math as fm


@dataclass(frozen=True)
class CashVsInstallments:
    implied_rate: Decimal | None  # interest hidden in the installment plan (monthly)
    pv_installments: int | None  # installments in today's money at your investment rate
    best: str  # "à vista" | "parcelado" | "empate"
    advantage_milli: int | None  # how much better the best option is, in today's money


def cash_vs_installments(
    cash_price: int, installments: int, installment: int, first_now: bool, my_rate: Decimal | None
) -> CashVsInstallments:
    """Compare paying cash (with discount) against N installments."""
    if cash_price <= 0 or installments <= 0 or installment <= 0:
        raise ValueError("preencha preço à vista, número e valor das parcelas")
    payments = [installment] * installments
    received = cash_price
    if first_now:
        received -= installment
        payments = payments[1:]
    implied = fm.irr(received, payments) if payments else None
    if implied is None and sum(payments) <= received:
        implied = Decimal(0)
    pv = None
    if my_rate is not None:
        pv = fm.milli(fm.present_value(payments, my_rate)) + (installment if first_now else 0)
    if pv is None:
        best = "à vista" if installment * installments > cash_price else "parcelado"
        return CashVsInstallments(implied, None, best, None)
    diff = pv - cash_price
    best = "empate" if abs(diff) < 1000 else ("à vista" if diff > 0 else "parcelado")
    return CashVsInstallments(implied, pv, best, abs(diff))


@dataclass(frozen=True)
class OfferRate:
    monthly: Decimal | None
    annual: Decimal | None
    total_paid: int
    total_interest: int


def offer_rate(
    amount_received: int, installment: int, months: int, upfront_fees: int = 0
) -> OfferRate:
    """Real cost (CET) of an offer: what you actually get vs. what you will pay."""
    if amount_received <= 0 or installment <= 0 or months <= 0:
        raise ValueError("preencha valor recebido, parcela e prazo")
    payments = [installment] * months
    rate = fm.irr(amount_received - upfront_fees, payments)
    total = installment * months
    annual = fm.annual_from_monthly(rate) if rate is not None else None
    return OfferRate(rate, annual, total, total - amount_received)


@dataclass(frozen=True)
class Payoff:
    payoff_milli: int
    nominal_milli: int
    discount_milli: int


def early_payoff(installment: int, remaining: int, contract_rate: Decimal) -> Payoff:
    """Settle a loan now: remaining installments discounted at the contract rate."""
    if installment <= 0 or remaining <= 0:
        raise ValueError("preencha parcela e quantidade restante")
    nominal = installment * remaining
    payoff = fm.payoff_amount([installment] * remaining, contract_rate)
    return Payoff(payoff, nominal, nominal - payoff)


@dataclass(frozen=True)
class ExtraAmortization:
    new_months_same_installment: int  # option A: keep installment, shorten term
    saved_by_term_milli: int
    new_installment_same_term: int  # option B: keep term, lower installment
    saved_by_installment_milli: int


def extra_amortization(
    balance: int, contract_rate: Decimal, remaining: int, extra: int
) -> ExtraAmortization:
    """Price loan: pay `extra` now and compare reducing the term vs. the installment."""
    if not 0 < extra < balance or remaining <= 0:
        raise ValueError("o valor extra precisa ser maior que zero e menor que o saldo")
    current = fm.price_installment(balance, contract_rate, remaining)
    new_balance = balance - extra
    term = next(
        n for n in range(1, remaining + 1)
        if fm.price_installment(new_balance, contract_rate, n) <= current
    )  # fmt: skip
    last = fm.price_installment(new_balance, contract_rate, term)
    paid_a = last * term + extra
    lower = fm.price_installment(new_balance, contract_rate, remaining)
    paid_b = lower * remaining + extra
    original = current * remaining
    return ExtraAmortization(term, original - paid_a, lower, original - paid_b)


def months_to_save(target: int, already: int, monthly: int, rate: Decimal | None) -> int | None:
    """Months saving `monthly` (earning `rate`) to reach `target`; None if it never does."""
    if monthly <= 0 and already < target:
        return None
    saved, months = Decimal(already), 0
    while saved < target and months < 1200:
        saved = saved * (1 + (rate or 0)) + monthly
        months += 1
    return months if saved >= target else None


def required_monthly(target: int, already: int, months: int, rate: Decimal | None) -> int:
    """Monthly saving needed to reach `target` in `months` (deposits at month end)."""
    if months <= 0:
        return max(target - already, 0)
    r = rate or Decimal(0)
    grown = Decimal(already) * (1 + r) ** months
    missing = Decimal(target) - grown
    if missing <= 0:
        return 0
    if r == 0:
        return fm.milli(missing / months)
    return fm.milli(missing * r / ((1 + r) ** months - 1))
