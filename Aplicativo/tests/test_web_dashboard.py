import re
from datetime import date, datetime

import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.services.migration import migrate_history
from financas.web import create_app
from tests.synthetic_workbook import build, history_row


@pytest.fixture
def client(tmp_path):
    today = date.today()
    rows = [
        history_row(datetime(today.year, today.month, 1), "Empresa", "Trabalho", 3000, "PIX"),
        history_row(datetime(today.year, today.month, 1), "Mercado", "Alimentação", -500),
    ]
    paths = Paths(
        tmp_path / "f.db", tmp_path / "bk", build(tmp_path / "p.xlsx", rows), tmp_path / "r"
    )
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    migrate_history(conn, paths.master_sheet, paths.backups, datetime.now())
    conn.close()
    return create_app(paths).test_client()


def csrf(client, url):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', client.get(url).get_data(as_text=True))[1]


def test_dashboard_renders_kpis_and_chart_data(client):
    html = client.get("/painel?modo=mes&intervalo=atual").get_data(as_text=True)
    assert "R$ 3.000,00" in html and "-R$ 500,00" in html and "83,33%" in html
    assert 'id="chart-data"' in html and "echarts.min.js" in html
    assert "Fonte: dashboard.totals" in html


def test_cycle_mode_and_custom_range_render(client):
    assert client.get("/painel?modo=ciclo&intervalo=6").status_code == 200
    html = client.get("/painel?intervalo=custom&inicio=2026-01-01&fim=2026-02-15").get_data(
        as_text=True
    )
    assert "01/01/2026 a 15/02/2026" in html


def test_budget_save_and_render(client):
    token = csrf(client, "/orcamento")
    response = client.post("/orcamento", data={"csrf": token, "limite-Alimentação": "400,00"})
    assert response.status_code == 302
    html = client.get("/orcamento").get_data(as_text=True)
    assert "125%" in html and 'value="400,00"' in html


def test_goals_save_assumptions(client):
    token = csrf(client, "/metas")
    data = {
        "csrf": token,
        "ret_target_income": "5.000,00",
        "ret_withdrawal_rate": "4",
        "user_name": "Fulano",
    }
    assert client.post("/metas", data=data).status_code == 302
    html = client.get("/metas").get_data(as_text=True)
    assert "R$ 1.500.000,00" in html and 'value="4"' in html
    assert "Olá, Fulano" in client.get("/painel").get_data(as_text=True)
    bad = client.post("/metas", data={"csrf": token, "ret_current_age": "x"}, follow_redirects=True)
    assert "número inteiro" in bad.get_data(as_text=True)


def test_money_is_marked_for_privacy_mode(client):
    html = client.get("/painel").get_data(as_text=True)
    assert '<span class="money">R$ 3.000,00</span>' in html and 'id="privacy-toggle"' in html
