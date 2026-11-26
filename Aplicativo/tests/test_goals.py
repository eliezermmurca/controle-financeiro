from datetime import date, datetime

import pytest

from financas.db import connect, migrate
from financas.repositories import assets as asset_repo
from financas.services import goals

NOW = datetime(2026, 1, 15)


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "f.db")
    migrate(c, tmp_path / "bk")
    return c


def test_create_goal_and_needed_monthly(conn):
    form = {"name": "Viagem", "icon": "✈️", "target_milli": "6.000,00", "saved_milli": "1.200,00",
            "target_date": "2027-01-15", "monthly_plan_milli": "500,00"}  # fmt: skip
    assert goals.save(conn, None, form, NOW) == []
    (g,) = goals.list_goals(conn, date(2026, 1, 15), None)
    assert g.months_left == 12 and g.needed_milli == 400_000
    assert g.on_track and g.eta_months == 10 and g.progress == 0.2


def test_goal_linked_to_asset_uses_its_balance(conn):
    asset_id = asset_repo.insert_asset(conn, {
        "name": "Caixa X", "institution": "", "kind": "rdb", "asset_class": "Reserva",
        "is_reserve": 1, "daily_liquidity": 1, "maturity_date": None, "rate_note": None,
        "quantity": None, "cost_basis_milli": None, "opened_on": None, "active": 1, "notes": None,
    })  # fmt: skip
    asset_repo.upsert_snapshot(conn, asset_id, "2026-01-01", 3_000_000, "x")
    goals.save(
        conn, None, {"name": "Carro", "target_milli": "30.000", "asset_id": str(asset_id)}, NOW
    )
    (g,) = goals.list_goals(conn, date(2026, 1, 15), None)
    assert g.current_milli == 3_000_000 and g.needed_milli is None and g.eta_months is None


def test_validation_done_and_delete(conn):
    assert goals.save(conn, None, {"name": "", "target_milli": "0"}, NOW)
    goals.save(conn, None, {"name": "Notebook", "target_milli": "4.000"}, NOW)
    (g,) = goals.list_goals(conn, date(2026, 1, 15), None)
    goals.set_done(conn, g.row["id"], True, NOW)
    assert goals.get(conn, g.row["id"])["done_at"]
    goals.delete(conn, g.row["id"])
    assert goals.list_goals(conn, date(2026, 1, 15), None) == []
