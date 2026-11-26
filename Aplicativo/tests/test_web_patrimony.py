import re
from datetime import datetime

import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.repositories import assets as repo
from financas.services import patrimony
from financas.web import create_app
from tests.test_patrimony import SEED


@pytest.fixture
def client(tmp_path):
    seed = tmp_path / "seed.csv"
    seed.write_text(SEED, encoding="utf-8")
    paths = Paths(tmp_path / "f.db", tmp_path / "bk", tmp_path / "p.xlsx", tmp_path / "r", seed)
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    patrimony.seed_assets(conn, seed, paths.backups, datetime(2026, 1, 10))
    conn.close()
    c = create_app(paths).test_client()
    c.db_path = paths.db
    return c


def csrf(client, url):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', client.get(url).get_data(as_text=True))[1]


def test_overview_page(client):
    html = client.get("/patrimonio").get_data(as_text=True)
    assert "R$ 8.600,00" in html and "LCA X" in html and "28/04/2028" in html
    assert "-R$ 200,00" in html  # stock at a loss


def test_save_balances_page(client):
    conn = connect(client.db_path)
    a = next(x["id"] for x in repo.list_assets(conn) if x["name"] == "Caixinha A")
    data = {
        "csrf": csrf(client, "/patrimonio/saldos"),
        "data": "2026-01-31",
        f"saldo-{a}": "2.010,00",
    }
    response = client.post("/patrimonio/saldos", data=data)
    assert response.status_code == 302
    html = client.get("/patrimonio").get_data(as_text=True)
    assert "R$ 10,00" in html and "0,50%" in html


def test_bad_balance_shows_error(client):
    conn = connect(client.db_path)
    a = repo.list_assets(conn)[0]["id"]
    data = {"csrf": csrf(client, "/patrimonio/saldos"), "data": "2026-01-31", f"saldo-{a}": "x"}
    assert "inválido" in client.post("/patrimonio/saldos", data=data).get_data(as_text=True)


def test_create_asset(client):
    data = {
        "csrf": csrf(client, "/patrimonio/ativos/novo"), "name": "Tesouro Z", "institution": "TD",
        "kind": "treasury", "asset_class": "Renda fixa com prazo", "maturity_date": "2032-08-15",
    }  # fmt: skip
    assert client.post("/patrimonio/ativos/novo", data=data).status_code == 302
    assert "Tesouro Z" in client.get("/patrimonio").get_data(as_text=True)
