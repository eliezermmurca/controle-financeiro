"""View models for the dashboard (Painel), budget (Orçamento) and goals (Metas) pages.

Every number comes from a function in `repositories.dashboard` (cash flow, transfers
excluded) or `services.patrimony` (balances); the templates name the source of each KPI.
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from financas.db import transaction
from financas.money import format_brl, parse_brl
from financas.repositories import dashboard as q
from financas.services import patrimony, recurring, settings
from financas.services import periods as per
from financas.services.periods import Period
from financas.services.simulators import (
    PurchaseInput,
    PurchaseResult,
    RetirementInput,
    RetirementResult,
    purchase,
    retirement,
)

RANGE_LABELS = {
    "atual": "Período atual",
    "3": "Últimos 3",
    "6": "Últimos 6",
    "12": "Últimos 12",
    "ano": "Este ano",
    "custom": "Personalizado",
}


@dataclass(frozen=True)
class Selection:
    mode: str
    preset: str
    periods: list[Period]
    custom_start: date | None = None
    custom_end: date | None = None

    @property
    def start(self) -> date:
        return self.periods[0].start

    @property
    def end(self) -> date:
        return self.periods[-1].end

    @property
    def current(self) -> Period:
        return self.periods[-1]

    def query(self) -> dict[str, str]:
        args = {"modo": self.mode, "intervalo": self.preset}
        if self.preset == "custom":
            args |= {"inicio": self.start.isoformat(), "fim": self.end.isoformat()}
        return args


def _iso(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def parse_selection(conn: sqlite3.Connection, args, today: date, fallback_day: int) -> Selection:
    mode = args.get("modo") if args.get("modo") in ("mes", "ciclo") else "mes"
    preset = args.get("intervalo") if args.get("intervalo") in RANGE_LABELS else "atual"
    salaries = q.salary_dates(conn) if mode == "ciclo" else []
    start, end = _iso(args.get("inicio")), _iso(args.get("fim"))
    if preset == "custom" and start and end and start <= end:
        return Selection(mode, preset, per.custom_months(start, end), start, end)
    if preset == "ano":
        return Selection(mode, preset, per.year_to_date(mode, today, salaries, fallback_day))
    preset = preset if preset in per.PRESETS else "atual"
    return Selection(
        mode, preset, per.series(mode, today, per.PRESETS[preset], salaries, fallback_day)
    )


def previous_range(conn, sel: Selection, fallback_day: int) -> tuple[date, date]:
    salaries = q.salary_dates(conn) if sel.mode == "ciclo" else []
    if sel.preset == "custom":
        length = (sel.end - sel.start).days + 1
        return sel.start - timedelta(days=length), sel.start - timedelta(days=1)
    before = per.series(
        sel.mode, sel.start - timedelta(days=1), len(sel.periods), salaries, fallback_day
    )
    return before[0].start, before[-1].end


@dataclass
class Kpi:
    label: str
    value: int | Decimal | None
    previous: int | Decimal | None
    source: str
    kind: str = "money"  # money | percent | expense | months
    spark: str | None = None  # SVG path of the last periods
    hint: str | None = None

    @property
    def delta(self):
        if self.value is None or self.previous is None:
            return None
        return self.value - self.previous

    @property
    def change(self) -> Decimal | None:
        """Relative change of the magnitude (spending growth is positive)."""
        if self.delta is None or not self.previous:
            return None
        return Decimal(abs(self.value) - abs(self.previous)) / Decimal(abs(self.previous))


def sparkline(values: list[int], width: int = 120, height: int = 30) -> str | None:
    """SVG path for a tiny trend line (display only)."""
    if len(values) < 2:
        return None
    low, high = min(values), max(values)
    span = high - low or 1
    step = width / (len(values) - 1)
    points = [
        f"{i * step:.1f} {height - 2 - (v - low) / span * (height - 4):.1f}"
        for i, v in enumerate(values)
    ]
    return "M" + " L".join(points)


def _rate(result: int, income: int) -> Decimal | None:
    return Decimal(result) / Decimal(income) if income > 0 else None


def _reais(milli: int) -> float:
    """Chart values only (display); stored money is never float."""
    return round(milli / 1000, 2)


@dataclass
class Dashboard:
    selection: Selection
    greeting: str
    phrase: str | None
    kpis: list[Kpi]
    reserve_milli: int
    reserve_goal_milli: int
    charts: dict
    alerts: list = field(default_factory=list)


def build_dashboard(conn: sqlite3.Connection, args, today: date) -> Dashboard:
    cfg = settings.typed(settings.load(conn))
    sel = parse_selection(conn, args, today, cfg["cycle_fallback_day"])
    income, expense = q.totals(conn, sel.start, sel.end)
    p_start, p_end = previous_range(conn, sel, cfg["cycle_fallback_day"])
    p_income, p_expense = q.totals(conn, p_start, p_end)
    overview = patrimony.build_overview(conn, today)
    worth = patrimony.net_worth_by_month(conn, today)
    months = {p.start.strftime("%Y-%m") for p in sel.periods} | {
        p.end.strftime("%Y-%m") for p in sel.periods
    }
    passive = sum(v for k, v in overview.passive_income.items() if k in months)
    worth_before = patrimony.net_worth_at(conn, p_end)
    history = per.series(
        sel.mode, today, 6, q.salary_dates(conn) if sel.mode == "ciclo" else [],
        cfg["cycle_fallback_day"],
    )  # fmt: skip
    sums = [q.totals(conn, p.start, p.end) for p in history]
    kpis = [
        Kpi(
            "Receitas", income, p_income, "dashboard.totals", spark=sparkline([i for i, _ in sums])
        ),
        Kpi(
            "Gastos",
            expense,
            p_expense,
            "dashboard.totals",
            "expense",
            spark=sparkline([-e for _, e in sums]),
        ),
        Kpi(
            "Resultado",
            income + expense,
            p_income + p_expense,
            "dashboard.totals",
            spark=sparkline([i + e for i, e in sums]),
        ),
        Kpi(
            "Taxa de poupança",
            _rate(income + expense, income),
            _rate(p_income + p_expense, p_income),
            "dashboard.totals",
            "percent",
        ),
        Kpi("Patrimônio total", overview.total_milli, worth_before, "patrimony.net_worth_at"),
        Kpi("Rendimento no período", passive, None, "patrimony.passive_income"),
        *_extra_kpis(conn, sel, today, expense, income, overview),
    ]
    rate = _rate(income + expense, income)
    phrase = None
    if rate is not None:
        verb = "guardou" if rate >= 0 else "gastou além da renda:"
        phrase = f"Você {verb} {abs(rate) * 100:.0f}% da renda neste período."
    name = cfg["user_name"]
    dash = Dashboard(
        selection=sel,
        greeting=f"Olá, {name}" if name else "Olá",
        phrase=phrase,
        kpis=kpis,
        reserve_milli=overview.reserve_milli,
        reserve_goal_milli=cfg["reserve_goal"],
        charts=_charts(conn, sel, today, cfg, worth),
    )
    dash.alerts = _alerts(conn, sel, overview, today)
    return dash


def _extra_kpis(conn, sel: Selection, today: date, expense: int, income: int, overview) -> list:
    elapsed = (min(today, sel.end) - sel.start).days + 1
    per_day = expense // elapsed if elapsed > 0 else None
    last6 = per.series("mes", today.replace(day=1) - timedelta(days=1), 6, [])
    avg_expense = -sum(q.totals(conn, p.start, p.end)[1] for p in last6) // 6
    months = Decimal(overview.reserve_milli) / Decimal(avg_expense) if avg_expense > 0 else None
    start = (today.replace(day=1) - timedelta(days=100)).replace(day=1)
    subs = recurring.detect(q.item_month_charges(conn, start, today), today.strftime("%Y-%m"))
    monthly_subs = sum(s.monthly_milli for s in subs)
    share = Decimal(-monthly_subs) / Decimal(income) if income > 0 else None
    return [
        Kpi("Gasto médio por dia", per_day, None, "dashboard.totals ÷ dias", "expense",
            hint=f"{elapsed} dia(s) contados"),
        Kpi("Reserva cobre", months, None, "reserva ÷ gasto médio de 6 meses", "months",
            hint=f"gasto médio: {format_brl(avg_expense)}/mês"),
        Kpi("Recorrentes por mês", monthly_subs, None, "recurring.detect", "expense",
            hint=f"{share * 100:.0f}% da renda do período" if share is not None else None),
    ]  # fmt: skip


def _charts(conn, sel: Selection, today: date, cfg: dict, worth) -> dict:
    salaries = q.salary_dates(conn) if sel.mode == "ciclo" else []
    trend = (
        sel.periods
        if len(sel.periods) > 1
        else per.series(sel.mode, today, 12, salaries, cfg["cycle_fallback_day"])
    )
    monthly = []
    for p in trend:
        inc, exp = q.totals(conn, p.start, p.end)
        monthly.append(
            {
                "label": p.label,
                "income": _reais(inc),
                "expense": _reais(-exp),
                "result": _reais(inc + exp),
            }
        )
    current = sel.current
    daily = q.daily_expense(conn, current.start, current.end)
    limit = sum(q.budget(conn).values())
    pace, cumulative, running = [], [], 0
    for i in range(current.days):
        day = current.start + timedelta(days=i)
        running += daily.get(day.isoformat(), 0)
        cumulative.append(_reais(-running) if day <= today else None)
        pace.append(_reais(-limit * (i + 1) // current.days) if limit else None)
    return {
        "monthly": monthly,
        "categories": [
            {"name": n, "value": _reais(-v)}
            for n, v in q.expense_by(conn, "category", sel.start, sel.end)
        ],
        "top_items": [
            {"name": n, "value": _reais(-v)}
            for n, v in q.expense_by(conn, "item", sel.start, sel.end, 10)
        ],
        "motives": [
            {"name": n, "value": _reais(-v)}
            for n, v in q.expense_by(conn, "motive", sel.start, sel.end)
        ],
        "weekday": [
            {"name": n, "value": _reais(-v)}
            for n, v in q.expense_by_weekday(conn, sel.start, sel.end)
        ],
        "pace": {
            "days": [
                (current.start + timedelta(days=i)).strftime("%d/%m") for i in range(current.days)
            ],
            "spent": cumulative,
            "budget": pace,
        },
        "calendar": _calendar(conn, today),
        "net_worth": {
            "months": [m for m, _ in worth],
            "classes": sorted({c for _, by in worth for c in by}),
            "values": [{c: _reais(v) for c, v in by.items()} for _, by in worth],
        },
    }


def _calendar(conn, today: date) -> dict:
    """Daily spending of the last ~4 months for a calendar heatmap."""
    start = (today - timedelta(days=120)).replace(day=1)
    daily = q.daily_expense(conn, start, today)
    return {
        "start": start.isoformat(),
        "end": today.isoformat(),
        "data": [[day, _reais(-value)] for day, value in sorted(daily.items())],
    }


@dataclass(frozen=True)
class Alert:
    kind: str  # over_budget | duplicate | imports | unlinked | quality | stale
    text: str
    category: str | None = None


def _alerts(conn, sel: Selection, overview, today: date) -> list[Alert]:
    alerts = []
    current = sel.current
    actual = dict(q.expense_by(conn, "category", current.start, current.end))
    for category, limit in q.budget(conn).items():
        spent = actual.get(category, 0)
        if limit < 0 and spent < limit:
            text = (
                f"{category}: gasto acima do orçamento "
                f"({format_brl(-spent)} de {format_brl(-limit)})"
            )
            alerts.append(Alert("over_budget", text, category))
    start = (today.replace(day=1) - timedelta(days=100)).replace(day=1)
    charges = q.item_month_charges(conn, start, today)
    for r in recurring.detect(charges, today.strftime("%Y-%m")):
        if r.duplicated and r.last_month == today.strftime("%Y-%m"):
            text = f"Assinatura cobrada {r.charges_last_month}x este mês: {r.item}"
            alerts.append(Alert("duplicate", text))
    pending = q.pending_counts(conn)
    if pending["imports"]:
        alerts.append(Alert("imports", f"{pending['imports']} importação(ões) aguardando revisão"))
    if pending["unlinked"]:
        alerts.append(Alert("unlinked", f"{pending['unlinked']} transferência(s) sem ativo ligado"))
    if pending["alerts"]:
        text = f"{pending['alerts']} alerta(s) de qualidade dos dados em aberto"
        alerts.append(Alert("quality", text))
    if overview.stale:
        names = ", ".join(v.row["name"] for v in overview.stale)
        alerts.append(Alert("stale", f"Sem saldo do último mês: {names}"))
    return alerts


# ------------------------------------------------------------------ budget page
@dataclass
class BudgetLine:
    category: str
    limit_milli: int | None
    actual_milli: int

    @property
    def used(self) -> float | None:
        if not self.limit_milli:
            return None
        return self.actual_milli / self.limit_milli


def build_budget(conn: sqlite3.Connection, args, today: date) -> dict:
    cfg = settings.typed(settings.load(conn))
    sel = parse_selection(conn, args, today, cfg["cycle_fallback_day"])
    limits = q.budget(conn)
    factor = len(sel.periods)
    actual = dict(q.expense_by(conn, "category", sel.start, sel.end))
    names = sorted(set(limits) | set(actual))
    lines = [
        BudgetLine(n, limits[n] * factor if n in limits else None, actual.get(n, 0)) for n in names
    ]
    months = per.series("mes", today, 12, [])
    by_month = q.category_by_month(conn, months[0].start, months[-1].end)
    trend = {
        n: [by_month.get((n, m.start.strftime("%Y-%m")), 0) for m in months]
        for n in sorted({c for c, _ in by_month})
    }
    charges = q.item_month_charges(conn, months[0].start, today)
    subs = recurring.detect(charges, today.strftime("%Y-%m"))
    return {
        "selection": sel,
        "lines": lines,
        "factor": factor,
        "limits": limits,
        "categories": q.categories(conn),
        "trend_months": [m.label for m in months],
        "trend": trend,
        "subscriptions": subs,
        "chart": [
            {
                "name": line.category,
                "limit": _reais(-(line.limit_milli or 0)),
                "actual": _reais(-line.actual_milli),
            }
            for line in lines
            if line.limit_milli
        ],
        "subs_monthly": sum(s.monthly_milli for s in subs),
    }


def save_budget(conn: sqlite3.Connection, form: dict[str, str], now: str) -> list[str]:
    known = set(q.categories(conn))
    limits, errors = {}, []
    for key, text in form.items():
        if not key.startswith("limite-"):
            continue
        category = key[len("limite-") :]
        if category not in known:
            errors.append(f"categoria desconhecida: {category}")
            continue
        text = text.strip()
        if not text:
            limits[category] = None
            continue
        try:
            value = parse_brl(text)
        except ValueError as exc:
            errors.append(f"{category}: {exc}")
            continue
        limits[category] = -abs(value)
    if errors:
        return errors
    with transaction(conn):
        q.save_budget(conn, limits, now)
    return []


# ------------------------------------------------------------------ goals page
@dataclass
class Goals:
    cfg: dict
    raw: dict[str, str]
    reserve_milli: int
    net_worth_milli: int
    savings: list[tuple[str, int]]
    retirement: RetirementResult | None
    retirement_input: RetirementInput
    purchase: PurchaseResult
    purchase_input: PurchaseInput
    averages_note: str


def build_goals(conn: sqlite3.Connection, today: date) -> Goals:
    raw = settings.load(conn)
    cfg = settings.typed(raw)
    overview = patrimony.build_overview(conn, today)
    last6 = per.series("mes", today.replace(day=1) - timedelta(days=1), 6, [])
    sums = [q.totals(conn, p.start, p.end) for p in last6]
    savings = [(p.label, inc + exp) for p, (inc, exp) in zip(last6, sums, strict=True)]
    avg_income = sum(i for i, _ in sums) // len(sums)
    avg_expense = -sum(e for _, e in sums) // len(sums)
    ret_in = RetirementInput(
        current_age=cfg["ret_current_age"],
        target_age=max(cfg["ret_target_age"], cfg["ret_current_age"]),
        net_worth_milli=overview.total_milli,
        monthly_contribution_milli=cfg["ret_contribution"],
        yearly_contribution_growth=cfg["ret_contribution_growth"],
        real_return=cfg["ret_real_return"],
        target_income_milli=cfg["ret_target_income"],
        withdrawal_rate=cfg["ret_withdrawal_rate"],
    )
    ret = retirement(ret_in) if cfg["ret_withdrawal_rate"] > 0 else None
    buy_in = PurchaseInput(
        monthly_costs_milli={
            "Parcela": cfg["buy_installment"],
            "IPVA (÷12)": cfg["buy_ipva"] // 12,
            "Seguro (÷12)": cfg["buy_insurance"] // 12,
            "Manutenção": cfg["buy_maintenance"],
            "Combustível": cfg["buy_fuel"],
        },
        down_payment_milli=cfg["buy_down_payment"],
        net_income_milli=avg_income,
        monthly_expense_milli=avg_expense,
        reserve_milli=overview.reserve_milli,
        reserve_goal_milli=cfg["reserve_goal"],
    )
    note = f"média de {last6[0].label} a {last6[-1].label}"
    return Goals(
        cfg,
        raw,
        overview.reserve_milli,
        overview.total_milli,
        savings,
        ret,
        ret_in,
        purchase(buy_in),
        buy_in,
        note,
    )
