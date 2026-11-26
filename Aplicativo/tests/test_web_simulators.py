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
    rows = [history_row(datetime(today.year, today.month, 1), "Empresa", "Trabalho", 5000, "PIX")]
    paths = Paths(
        tmp_path / "f.db", tmp_path / "bk", build(tmp_path / "p.xlsx", rows), tmp_path / "r"
    )
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    migrate_history(conn, paths.master_sheet, paths.backups, datetime.now())
    conn.close()
    return create_app(paths).test_client()


@pytest.mark.parametrize(
    "product", ["imovel_sac", "imovel_price", "veiculo", "pessoal", "consignado", "consorcio"]
)
def test_every_product_simulates(client, product):
    html = client.get(f"/simuladores?produto={product}").get_data(as_text=True)
    assert "CET (custo efetivo)" in html and "Impacto nas suas finanças" in html


def test_custom_simulation_and_bad_input(client):
    html = client.get(
        "/simuladores?produto=veiculo&simular=1&valor=50.000&entrada=10.000&prazo=36&taxa=1,5&tarifas=800"
    ).get_data(as_text=True)
    assert "inclui IOF" in html and "Parcela / renda" in html
    bad = client.get("/simuladores?produto=veiculo&simular=1&valor=abc").get_data(as_text=True)
    assert "inválido" in bad


def test_calculators_render_results(client):
    html = client.get(
        "/simuladores?calc=avista&preco_avista=1.000&n_parcelas=10&parcela=105"
    ).get_data(as_text=True)
    assert "Juros escondidos" in html
    html = client.get(
        "/simuladores?calc=quitar&parcela=1.000&restantes=12&taxa_contrato=2"
    ).get_data(as_text=True)
    assert "Valor para quitar hoje" in html
    html = client.get(
        "/simuladores?calc=amortizar&saldo=50.000&taxa_contrato=1&restantes=60&extra=10.000"
    ).get_data(as_text=True)
    assert "Reduzindo o <strong>prazo</strong>" in html


def test_goal_crud(client):
    token = re.search(
        r'name="csrf" value="([0-9a-f]+)"', client.get("/metas").get_data(as_text=True)
    )[1]
    client.post(
        "/metas/objetivos",
        data={"csrf": token, "name": "Viagem", "target_milli": "6.000", "icon": "✈️"},
    )
    html = client.get("/metas").get_data(as_text=True)
    assert "Viagem" in html and "Total aportado" in html
    goal_id = re.search(r"/metas/objetivos/(\d+)", html)[1]
    client.post(f"/metas/objetivos/{goal_id}", data={"csrf": token, "acao": "concluir"})
    assert "concluída" in client.get("/metas").get_data(as_text=True)
    client.post(f"/metas/objetivos/{goal_id}", data={"csrf": token, "acao": "excluir"})
    assert "Nenhuma meta ainda" in client.get("/metas").get_data(as_text=True)
