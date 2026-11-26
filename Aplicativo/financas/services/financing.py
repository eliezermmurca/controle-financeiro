"""Financing simulator for the main Brazilian credit types, with impact on the user's finances.

Rules modelled (defaults are editable examples; always confirm with the lender's CET):
- Imobiliário: SAC or Price, rate + TR on the balance, MIP insurance on the balance,
  DFI insurance on the property value, monthly admin fee. Housing credit has no IOF.
- Veículo (CDC), pessoal, consignado: Price; IOF 0,38% + 0,0082%/day (≤365 days) financed;
  opening fees may be paid upfront or financed; optional credit-life insurance (prestamista).
- Consignado INSS: rate capped by the CNPS (1,85% a.m. as of 2026).
- Consórcio: no interest; administration fee and reserve fund spread over the term,
  installments and credit adjusted yearly by an index; credit arrives on contemplation.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from financas.services import finance_math as fm


@dataclass(frozen=True)
class Product:
    key: str
    label: str
    system: str  # price | sac | consorcio
    monthly_rate: Decimal
    months: int
    down_share: Decimal  # suggested down payment as a share of the price
    iof: bool
    housing: bool
    note: str


PRODUCTS = {
    p.key: p
    for p in [
        Product("imovel_sac", "🏠 Imobiliário (SAC)", "sac", Decimal("0.00888"), 360,
                Decimal("0.2"), False, True,
                "Parcela começa maior e cai; paga menos juros no total. Sem IOF (habitacional)."),
        Product("imovel_price", "🏠 Imobiliário (Price)", "price", Decimal("0.00888"), 360,
                Decimal("0.2"), False, True,
                "Parcela fixa (sem TR); começa menor que no SAC, mas o total de juros é maior."),
        Product("veiculo", "🚗 Veículo (CDC)", "price", Decimal("0.018"), 48, Decimal("0.3"),
                True, False, "Price com IOF financiado; confira tarifas de cadastro/registro."),
        Product("pessoal", "💸 Empréstimo pessoal", "price", Decimal("0.045"), 24, Decimal(0),
                True, False, "Juros altos: só em emergência ou para trocar dívida mais cara."),
        Product("consignado", "🏛️ Consignado (INSS/servidor)", "price", Decimal("0.0185"), 84,
                Decimal(0), True, False, "Teto INSS 1,85% a.m. (CNPS, 2026); desconto em folha."),
        Product("consorcio", "🤝 Consórcio", "consorcio", Decimal(0), 80, Decimal(0), False,
                False, "Sem juros, mas com taxa de administração, fundo de reserva e reajuste; "
                "você só recebe a carta quando for contemplado."),
    ]
}  # fmt: skip


@dataclass(frozen=True)
class FinancingInput:
    product: str
    price_milli: int
    down_milli: int
    months: int
    monthly_rate: Decimal
    monthly_index: Decimal = Decimal(0)  # TR (housing)
    mip_rate: Decimal = Decimal("0.00025")  # % of balance per month (example)
    dfi_rate: Decimal = Decimal("0.00007")  # % of property value per month (example)
    monthly_fee_milli: int = 0  # admin fee charged with each installment
    upfront_fees_milli: int = 0  # TAC, registro, avaliação…
    finance_fees: bool = False
    credit_insurance: Decimal = Decimal(0)  # prestamista, % of credit, financed
    admin_fee: Decimal = Decimal("0.15")  # consórcio: total over the term
    reserve_fund: Decimal = Decimal("0.02")  # consórcio
    yearly_adjust: Decimal = Decimal("0.045")  # consórcio: yearly index (e.g. IPCA/INCC)
    contemplation_month: int = 40  # consórcio


@dataclass
class FinancingResult:
    credit_milli: int  # amount financed (incl. financed IOF/fees/insurance)
    iof_milli: int
    fees_milli: int
    first_milli: int
    last_milli: int
    max_milli: int
    total_paid_milli: int
    interest_milli: int
    extras_milli: int  # insurance + monthly fees
    cet_monthly: Decimal | None
    cet_annual: Decimal | None
    rows: list[fm.Row] = field(default_factory=list)
    yearly: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def simulate(i: FinancingInput) -> FinancingResult:
    product = PRODUCTS[i.product]
    if i.price_milli <= 0 or i.months <= 0:
        raise ValueError("informe valor e prazo maiores que zero")
    if not 0 <= i.down_milli < i.price_milli:
        raise ValueError("a entrada precisa ser menor que o valor do bem")
    if product.system == "consorcio":
        return _consortium(i)
    base = i.price_milli - i.down_milli
    fees_financed = i.upfront_fees_milli if i.finance_fees else 0
    insurance = fm.milli(Decimal(base) * i.credit_insurance)
    credit, iof = base + fees_financed + insurance, 0
    if product.iof:  # IOF is financed too: gross it up until it stabilizes
        for _ in range(6):
            rows = fm.schedule(product.system, credit + iof, i.monthly_rate, i.months)
            iof = fm.credit_iof(rows, credit + iof)
    credit += iof
    rows = fm.schedule(product.system, credit, i.monthly_rate, i.months, i.monthly_index)
    if product.housing:
        rows = [
            fm.Row(r.month, r.installment, r.interest, r.amortization, r.balance,
                   fm.milli(Decimal(r.balance + r.amortization) * i.mip_rate
                            + Decimal(i.price_milli) * i.dfi_rate) + i.monthly_fee_milli)
            for r in rows
        ]  # fmt: skip
    elif i.monthly_fee_milli:
        rows = [
            fm.Row(r.month, r.installment, r.interest, r.amortization, r.balance,
                   i.monthly_fee_milli)
            for r in rows
        ]  # fmt: skip
    received = base - (0 if i.finance_fees else i.upfront_fees_milli)
    cet = fm.irr(received, [r.total for r in rows])
    totals = [r.total for r in rows]
    result = FinancingResult(
        credit_milli=credit,
        iof_milli=iof,
        fees_milli=i.upfront_fees_milli + insurance,
        first_milli=totals[0],
        last_milli=totals[-1],
        max_milli=max(totals),
        total_paid_milli=sum(totals),
        interest_milli=sum(r.interest for r in rows),
        extras_milli=sum(r.extras for r in rows),
        cet_monthly=cet,
        cet_annual=fm.annual_from_monthly(cet) if cet is not None else None,
        rows=rows,
        yearly=_yearly(rows),
    )
    result.notes.append(product.note)
    if product.iof:
        result.notes.append(
            "IOF: 0,38% + 0,0082% ao dia (até 365 dias), embutido no valor financiado."
        )
    return result


def _yearly(rows: list[fm.Row]) -> list[dict]:
    out = []
    for start in range(0, len(rows), 12):
        chunk = rows[start : start + 12]
        out.append({
            "year": start // 12 + 1,
            "paid": sum(r.total for r in chunk),
            "interest": sum(r.interest for r in chunk),
            "amortization": sum(r.amortization for r in chunk),
            "extras": sum(r.extras for r in chunk),
            "balance": chunk[-1].balance,
        })  # fmt: skip
    return out


def _consortium(i: FinancingInput) -> FinancingResult:
    credit = Decimal(i.price_milli - i.down_milli)
    base = credit * (1 + i.admin_fee + i.reserve_fund) / i.months
    rows = []
    contemplation = min(max(i.contemplation_month, 1), i.months)
    received = 0
    for month in range(1, i.months + 1):
        factor = (1 + i.yearly_adjust) ** ((month - 1) // 12)
        payment = fm.milli(base * factor)
        rows.append(fm.Row(month, payment, 0, payment, 0))
        if month == contemplation:
            received = fm.milli(credit * factor)
    # Equivalent loan: the credit minus what was already paid before contemplation,
    # repaid by the installments from contemplation on.
    paid_before = sum(r.installment for r in rows[: contemplation - 1])
    rate = fm.irr(received - paid_before, [r.installment for r in rows[contemplation - 1 :]])
    total = sum(r.installment for r in rows)
    result = FinancingResult(
        credit_milli=received, iof_milli=0,
        fees_milli=fm.milli(credit * (i.admin_fee + i.reserve_fund)),
        first_milli=rows[0].installment, last_milli=rows[-1].installment,
        max_milli=max(r.installment for r in rows), total_paid_milli=total,
        interest_milli=0, extras_milli=0, cet_monthly=rate,
        cet_annual=fm.annual_from_monthly(rate) if rate is not None else None,
        rows=rows, yearly=_yearly(rows),
    )  # fmt: skip
    result.notes.append(PRODUCTS["consorcio"].note)
    result.notes.append(
        f"Custo efetivo considerando contemplação no mês {contemplation}; "
        "o fundo de reserva pode ser devolvido no fim."
    )
    return result


# ------------------------------------------------------------------ impact on the user's finances
@dataclass(frozen=True)
class FinanceContext:
    income_milli: int  # average monthly income (last 6 months)
    expense_milli: int  # average monthly spending (positive)
    reserve_milli: int
    reserve_goal_milli: int
    invest_rate: Decimal | None  # monthly, from CDI of the last 12 months


@dataclass(frozen=True)
class Impact:
    share_of_income: Decimal | None
    result_before: int
    result_after: int
    reserve_after: int
    reserve_months_after: Decimal | None
    opportunity_milli: int | None  # value if the installments were invested instead
    months_to_save: int | None  # saving the first installment each month, to pay cash
    warnings: list[str]


def impact(
    result: FinancingResult,
    down_milli: int,
    price_milli: int,
    ctx: FinanceContext,
    trade_in_milli: int = 0,
) -> Impact:
    """`trade_in_milli`: part of the down payment paid with a good (e.g. the current car),
    which does not come out of the reserve."""
    before = ctx.income_milli - ctx.expense_milli
    after = before - result.first_milli
    share = (
        Decimal(result.first_milli) / Decimal(ctx.income_milli) if ctx.income_milli > 0 else None
    )
    reserve_after = ctx.reserve_milli - (down_milli - trade_in_milli)
    months = (
        Decimal(reserve_after) / Decimal(ctx.expense_milli + result.first_milli)
        if ctx.expense_milli + result.first_milli > 0 else None
    )  # fmt: skip
    opportunity = to_save = None
    if ctx.invest_rate is not None:
        rate = ctx.invest_rate
        future = Decimal(0)
        for row in result.rows:
            future = future * (1 + rate) + row.total
        opportunity = fm.milli(future)
        saved, target, n = Decimal(down_milli), Decimal(price_milli), 0
        while saved < target and n < 600:
            saved = saved * (1 + rate) + result.first_milli
            n += 1
        to_save = n if saved >= target else None
    warnings = []
    if share is not None and share > Decimal("0.3"):
        warnings.append(
            "Parcela acima de 30% da renda: bancos costumam recusar e o orçamento fica apertado."
        )
    if after < 0:
        warnings.append("Com essa parcela, seu resultado mensal fica negativo.")
    if reserve_after < ctx.reserve_goal_milli:
        warnings.append("A entrada deixa sua reserva de emergência abaixo da meta.")
    if (
        result.cet_monthly is not None
        and ctx.invest_rate is not None
        and result.cet_monthly > ctx.invest_rate * 2
    ):
        warnings.append("O custo efetivo é mais que o dobro do que seu dinheiro rende investido.")
    return Impact(share, before, after, reserve_after, months, opportunity, to_save, warnings)
