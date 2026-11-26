from datetime import date, datetime
from decimal import Decimal

import pytest

from financas.db import connect, migrate
from financas.repositories import dashboard as q
from financas.services import dashboard, settings
from financas.services.migration import migrate_history
from tests.synthetic_workbook import build, history_row

NOW = datetime(2026, 3, 20)
ROWS = [
    history_row(datetime(2026, 1, 6), "Empresa", "Trabalho", 3000, "Transferência"),
    history_row(datetime(2026, 1, 10), "Mercado", "Alimentação", -500),
    history_row(datetime(2026, 1, 12), "Streaming", "Lazer", -40),
    history_row(datetime(2026, 2, 6), "Empresa", "Trabalho", 3000, "Transferência"),
    history_row(datetime(2026, 2, 10), "Mercado", "Alimentação", -900),
    history_row(datetime(2026, 2, 12), "Streaming", "Lazer", -40),
    history_row(datetime(2026, 3, 5), "Empresa", "Trabalho", 3200, "Transferência"),
    history_row(datetime(2026, 3, 9), "Mercado", "Alimentação", -300),
    history_row(datetime(2026, 3, 12), "Streaming", "Lazer", -40),
    history_row(datetime(2026, 3, 13), "Streaming", "Lazer", -40),
]
for row in ROWS:
    if row[1] == "Empresa":
        row[3] = "Salário Completo"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    migrate_history(c, build(tmp_path / "p.xlsx", ROWS), tmp_path / "bk", NOW)
    return c


def test_totals_exclude_transfers(conn):
    before = q.totals(conn, date(2026, 3, 1), date(2026, 3, 31))
    conn.execute(
        "UPDATE entry SET kind = 'transfer' WHERE item = 'Mercado' AND date = '2026-03-09'"
    )
    after = q.totals(conn, date(2026, 3, 1), date(2026, 3, 31))
    assert before == (3_200_000, -380_000) and after == (3_200_000, -80_000)


def test_dashboard_kpis_and_previous_period(conn):
    d = dashboard.build_dashboard(conn, {"modo": "mes"}, date(2026, 3, 20))
    k = {x.label: x for x in d.kpis}
    assert (k["Receitas"].value, k["Receitas"].previous) == (3_200_000, 3_000_000)
    assert (k["Gastos"].value, k["Gastos"].previous) == (-380_000, -940_000)
    assert k["Resultado"].delta == 2_820_000 - 2_060_000
    assert k["Taxa de poupança"].value == Decimal(2_820_000) / Decimal(3_200_000)
    assert "Assinatura cobrada 2x este mês: Streaming · Desc" in [a.text for a in d.alerts]
    assert d.charts["categories"][0] == {"name": "Alimentação", "value": 300.0}


def test_salary_cycle_mode_uses_salary_dates(conn):
    d = dashboard.build_dashboard(conn, {"modo": "ciclo", "intervalo": "3"}, date(2026, 3, 20))
    starts = [p.start for p in d.selection.periods]
    assert starts == [date(2026, 1, 6), date(2026, 2, 6), date(2026, 3, 5)]
    assert d.selection.periods[1].end == date(2026, 3, 4)


def test_budget_page_and_over_budget_alert(conn):
    assert (
        dashboard.save_budget(conn, {"limite-Alimentação": "200,00", "limite-Lazer": ""}, "t") == []
    )
    budget = q.budget(conn)
    assert budget["Alimentação"] == -200_000 and "Lazer" not in budget
    d = dashboard.build_dashboard(conn, {}, date(2026, 3, 20))
    assert any(a.text.startswith("Alimentação: gasto acima") for a in d.alerts)
    b = dashboard.build_budget(conn, {"intervalo": "3"}, date(2026, 3, 20))
    line = next(x for x in b["lines"] if x.category == "Alimentação")
    assert (line.limit_milli, line.actual_milli) == (-600_000, -1_700_000)
    assert {s.item for s in b["subscriptions"]} == {
        "Streaming · Desc"
    }  # groceries vary: not recurring
    assert dashboard.save_budget(conn, {"limite-Inexistente": "1"}, "t")


def test_settings_round_trip_and_validation(conn):
    form = {"user_name": "Fulano", "reserve_goal": "18.000,00", "ret_real_return": "4,5"}
    assert settings.save(conn, form, NOW) == []
    cfg = settings.typed(settings.load(conn))
    assert cfg["reserve_goal"] == 18_000_000 and cfg["ret_real_return"] == Decimal("0.045")
    field = settings.BY_KEY["ret_real_return"]
    assert settings.display_value(field, settings.load(conn)["ret_real_return"]) == "4,5"
    assert settings.save(conn, {"ret_current_age": "abc", "reserve_goal": "-1"}, NOW)


def test_goals_use_db_values(conn):
    settings.save(
        conn, {"ret_target_income": "5.000", "ret_contribution": "600", "buy_fuel": "300"}, NOW
    )
    g = dashboard.build_goals(conn, date(2026, 3, 20))
    assert g.retirement.required_capital_milli == 1_500_000_000
    assert g.purchase.monthly_cost_milli == 300_000
    assert [label for label, _ in g.savings][-1] == "fev/2026"


def test_sparkline_and_extra_kpis(conn):
    assert dashboard.sparkline([1]) is None
    path = dashboard.sparkline([0, 10, 5], width=100, height=30)
    assert path.startswith("M0.0 28.0") and path.endswith("100.0 15.0")
    d = dashboard.build_dashboard(conn, {}, date(2026, 3, 20))
    k = {x.label: x for x in d.kpis}
    assert k["Gasto médio por dia"].value == -380_000 // 20
    assert k["Gastos"].change == Decimal(380_000 - 940_000) / Decimal(940_000)
    assert k["Receitas"].spark and d.charts["calendar"]["data"]
