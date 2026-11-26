import json
import re
from datetime import date
from urllib.error import URLError

import pytest

from financas.config import Paths
from financas.db import connect, migrate
from financas.repositories import assets as asset_repo
from financas.services import fipe, patrimony
from financas.web import create_app

VALUE = {
    "Valor": "R$ 52.300,00", "Marca": "Marca X", "Modelo": "Modelo Y", "AnoModelo": 2020,
    "Combustivel": "Flex", "CodigoFipe": "000000-0", "MesReferencia": "novembro de 2026",
}  # fmt: skip


class FakeFipe:
    def __init__(self):
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        if path.endswith("/marcas"):
            return json.dumps([{"codigo": "1", "nome": "Marca X"}]).encode()
        if path.endswith("/modelos"):
            return json.dumps({"modelos": [{"codigo": 10, "nome": "Modelo Y"}]}).encode()
        if path.endswith("/anos"):
            return json.dumps([{"codigo": "2020-1", "nome": "2020 Gasolina"}]).encode()
        return json.dumps(VALUE).encode()


def offline(path):
    raise URLError("sem internet")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    return c


def add_car(conn):
    form = {"name": "Meu carro", "kind": "vehicle", "asset_class": "Reserva",
            "is_reserve": "1", "cost_basis_milli": "60.000"}  # fmt: skip
    assert patrimony.save_asset(conn, None, form) == []
    return next(a for a in asset_repo.list_assets(conn) if a["name"] == "Meu carro")


def test_goods_are_forced_into_bens_and_not_reserve(conn):
    car = add_car(conn)
    assert (car["asset_class"], car["is_reserve"], car["daily_liquidity"]) == ("Bens", 0, 0)
    errors = patrimony.save_asset(conn, None, {"name": "X", "kind": "rdb", "asset_class": "Bens"})
    assert any("classe Bens" in e for e in errors)


def test_lists_are_cached_and_fall_back_offline(conn):
    fake = FakeFipe()
    assert fipe.brands(conn, "carros", fake)[0]["nome"] == "Marca X"
    fipe.brands(conn, "carros", fake)
    assert len(fake.calls) == 1  # second call served from the local cache
    assert fipe.models(conn, "carros", "1", fake)[0]["codigo"] == 10
    with pytest.raises(fipe.FipeError):
        fipe.years(conn, "carros", "1", "10", offline)  # nothing cached and offline
    with pytest.raises(fipe.FipeError):
        fipe.brands(conn, "avioes", fake)
    with pytest.raises(fipe.FipeError):
        fipe.models(conn, "carros", "1/../x", fake)


def test_value_becomes_snapshot_and_counts_in_net_worth_not_income(conn):
    car = add_car(conn)
    found = fipe.link_and_update(
        conn, car["id"], "carros", "1", "10", "2020-1", date(2026, 11, 25), FakeFipe()
    )
    assert found.value_milli == 52_300_000 and found.reference == "novembro de 2026"
    o = patrimony.build_overview(conn, date(2026, 11, 25))
    view = next(v for v in o.assets if v.row["id"] == car["id"])
    assert view.balance_milli == 52_300_000 and view.profit_milli == -7_700_000
    assert o.goods_milli == 52_300_000 and o.financial_milli == 0
    assert view.periods == [] and o.passive_income == {}
    assert o.stale == []


def test_refresh_all_skips_recent_and_reports_errors(conn):
    car = add_car(conn)
    fipe.link_and_update(
        conn, car["id"], "carros", "1", "10", "2020-1", date(2026, 11, 25), FakeFipe()
    )
    fake = FakeFipe()
    assert fipe.refresh_all(conn, date(2026, 11, 26), fake) == [] and fake.calls == []
    conn.execute("DELETE FROM fipe_cache")
    errors = fipe.refresh_all(conn, date(2027, 1, 30), offline)
    assert len(errors) == 1 and "Modelo Y" in errors[0]


def test_web_fipe_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(fipe, "http_fetch", FakeFipe())
    paths = Paths(tmp_path / "w.db", tmp_path / "bk", tmp_path / "p.xlsx", tmp_path / "r")
    client = create_app(paths).test_client()
    c = connect(paths.db)
    migrate(c, paths.backups)
    car = add_car(c)
    assert client.get("/fipe/marcas?tipo=carros").get_json() == [{"codigo": "1", "nome": "Marca X"}]
    assert client.get("/fipe/modelos?tipo=avioes&marca=1").status_code == 502
    page = client.get(f"/patrimonio/ativos/{car['id']}").get_data(as_text=True)
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page)[1]
    data = {"csrf": token, "tipo": "carros", "marca": "1", "modelo": "10", "ano": "2020-1"}
    client.post(f"/patrimonio/ativos/{car['id']}/fipe", data=data)
    html = client.get("/patrimonio").get_data(as_text=True)
    assert "R$ 52.300,00" in html and "FIPE novembro de 2026" in html and "Sem os bens" in html
    sim = client.get(f"/simuladores?produto=veiculo&simular=1&bem_entrada={car['id']}").get_data(
        as_text=True
    )
    assert "Usar um bem na entrada" in sim and "selected>🚗 Meu carro" in sim
