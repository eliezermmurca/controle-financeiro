"""Builds the Simuladores page: reads form values, runs simulations against the user's finances."""

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from financas.money import format_input, parse_brl
from financas.repositories import dashboard as q
from financas.services import calculators, financing, market, patrimony, settings
from financas.services import finance_math as fm
from financas.services import periods as per


def parse_percent(text: str | None, default: Decimal = Decimal(0)) -> Decimal:
    """'1,85' or '1,85%' → 0.0185."""
    text = (text or "").strip().replace("%", "").replace(" ", "")
    if "," in text:  # pt-BR: dots are thousand separators
        text = text.replace(".", "").replace(",", ".")
    if not text:
        return default
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"percentual inválido: {text!r}") from exc
    if not value.is_finite() or not -100 < value < 1000:
        raise ValueError(f"percentual inválido: {text!r}")
    return value / 100


def _money(args, key: str, default: int = 0) -> int:
    text = (args.get(key) or "").strip()
    return parse_brl(text) if text else default


def _int(args, key: str, default: int) -> int:
    text = (args.get(key) or "").strip()
    if not text:
        return default
    if not text.isdigit():
        raise ValueError(f"número inválido em {key}: {text!r}")
    return int(text)


def finance_context(conn: sqlite3.Connection, today: date) -> financing.FinanceContext:
    last6 = per.series("mes", today.replace(day=1) - timedelta(days=1), 6, [])
    sums = [q.totals(conn, p.start, p.end) for p in last6]
    cfg = settings.typed(settings.load(conn))
    overview = patrimony.build_overview(conn, today)
    cdi = market.cdi_return(conn, today - timedelta(days=365), today)
    rate = fm.monthly_from_annual(cdi) if cdi is not None else None
    return financing.FinanceContext(
        income_milli=sum(i for i, _ in sums) // 6,
        expense_milli=-sum(e for _, e in sums) // 6,
        reserve_milli=overview.reserve_milli,
        reserve_goal_milli=cfg["reserve_goal"],
        invest_rate=rate,
    )


@dataclass
class Page:
    ctx: financing.FinanceContext
    form: dict
    product: financing.Product
    result: financing.FinancingResult | None = None
    impact: financing.Impact | None = None
    calc: str | None = None
    calc_result: object = None
    errors: list[str] = field(default_factory=list)
    goods: list[tuple[int, str, int]] = field(default_factory=list)  # (id, name, value)
    trade_in_milli: int = 0


def _defaults(product: financing.Product, ctx: financing.FinanceContext) -> dict:
    price = 400_000_000 if product.housing else 60_000_000
    return {
        "produto": product.key,
        "valor": format_input(price),
        "entrada": format_input(int(Decimal(price) * product.down_share)),
        "prazo": str(product.months),
        "taxa": format((product.monthly_rate * 100).normalize(), "f").replace(".", ","),
        "tr": "0", "mip": "0,025", "dfi": "0,007",
        "tarifa_mensal": "25,00" if product.housing else "0",
        "tarifas": "0", "financiar_tarifas": "", "prestamista": "0",
        "adm": "15", "fundo": "2", "reajuste": "4,5", "contemplacao": str(product.months // 2),
        "bem_entrada": "",
    }  # fmt: skip


def build(conn: sqlite3.Connection, args, today: date) -> Page:
    ctx = finance_context(conn, today)
    key = args.get("produto") if args.get("produto") in financing.PRODUCTS else "veiculo"
    product = financing.PRODUCTS[key]
    form = _defaults(product, ctx)
    if args.get("simular") and args.get("produto") == key:
        form |= {k: v for k, v in args.items() if k in form}
    page = Page(ctx, form, product)
    overview = patrimony.build_overview(conn, today)
    page.goods = [
        (v.row["id"], v.row["name"], v.balance_milli)
        for v in overview.assets
        if v.row["kind"] in patrimony.GOODS and v.balance_milli
    ]
    page.trade_in_milli = next(
        (value for gid, _, value in page.goods if str(gid) == form.get("bem_entrada")), 0
    )
    try:
        inputs = financing.FinancingInput(
            product=key,
            price_milli=_money(form, "valor"),
            down_milli=_money(form, "entrada") + page.trade_in_milli,
            months=_int(form, "prazo", product.months),
            monthly_rate=parse_percent(form["taxa"]),
            monthly_index=parse_percent(form["tr"]),
            mip_rate=parse_percent(form["mip"]),
            dfi_rate=parse_percent(form["dfi"]),
            monthly_fee_milli=_money(form, "tarifa_mensal"),
            upfront_fees_milli=_money(form, "tarifas"),
            finance_fees=bool(form.get("financiar_tarifas")),
            credit_insurance=parse_percent(form["prestamista"]),
            admin_fee=parse_percent(form["adm"]),
            reserve_fund=parse_percent(form["fundo"]),
            yearly_adjust=parse_percent(form["reajuste"]),
            contemplation_month=_int(form, "contemplacao", product.months // 2),
        )
        page.result = financing.simulate(inputs)
        page.impact = financing.impact(
            page.result, inputs.down_milli, inputs.price_milli, ctx, page.trade_in_milli
        )
    except ValueError as exc:
        page.errors.append(str(exc))
    page.calc = args.get("calc")
    if page.calc:
        try:
            page.calc_result = _run_calc(page.calc, args, ctx)
        except (ValueError, StopIteration) as exc:
            page.errors.append(str(exc) or "valores inválidos")
    return page


def _run_calc(name: str, args, ctx: financing.FinanceContext):
    if name == "avista":
        return calculators.cash_vs_installments(
            _money(args, "preco_avista"), _int(args, "n_parcelas", 1), _money(args, "parcela"),
            bool(args.get("entrada_agora")), ctx.invest_rate,
        )  # fmt: skip
    if name == "oferta":
        return calculators.offer_rate(
            _money(args, "recebe"), _money(args, "parcela"), _int(args, "n_parcelas", 1),
            _money(args, "tarifas_oferta"),
        )  # fmt: skip
    if name == "quitar":
        return calculators.early_payoff(
            _money(args, "parcela"),
            _int(args, "restantes", 1),
            parse_percent(args.get("taxa_contrato")),
        )
    if name == "amortizar":
        return calculators.extra_amortization(
            _money(args, "saldo"), parse_percent(args.get("taxa_contrato")),
            _int(args, "restantes", 1), _money(args, "extra"),
        )  # fmt: skip
    if name == "juntar":
        target, already, monthly = (
            _money(args, "alvo"),
            _money(args, "ja_tenho"),
            _money(args, "por_mes"),
        )
        return {
            "months": calculators.months_to_save(target, already, monthly, ctx.invest_rate),
            "without_yield": calculators.months_to_save(target, already, monthly, None),
        }
    raise ValueError("calculadora desconhecida")
